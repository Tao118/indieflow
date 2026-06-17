"""爆款因子归因分析器（升级版）。

AttributionAnalyzer 对比爆款 vs 非爆款内容的多维因子（选题/标题/开头/发布时间/
配乐/封面/时长/标签），输出结构化归因与行动建议，并将建议写入 Redis 供下轮
选题 Agent 读取。

设计要点：
- LLM 调用失败时优雅降级为基于字段对比的基础归因
- 单因子深度分析支持任意 factor
- 行动建议带 expected_impact（high/medium/low）
- feed_to_topic_agent 写入 Redis key: review:topic_suggestions
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app.memory.redis_client import RedisCache

logger = logging.getLogger(__name__)

# Redis 缓存 key：供选题 Agent 读取的复盘建议
TOPIC_SUGGESTIONS_KEY = "review:topic_suggestions"

# 默认缓存有效期（秒）：1 天
DEFAULT_SUGGESTIONS_TTL = 86400


class AttributionAnalyzer:
    """爆款因子归因分析器。

    通过 LLM 对比爆款 vs 非爆款内容的多维因子，输出结构化归因与行动建议。
    """

    # 八大归因因子
    FACTORS: list[str] = [
        "topic",
        "title",
        "opening",
        "publish_time",
        "bgm",
        "thumbnail",
        "length",
        "tags",
    ]

    # 因子中文名映射（用于 prompt 与可读性）
    FACTOR_LABELS: dict[str, str] = {
        "topic": "选题",
        "title": "标题",
        "opening": "开头",
        "publish_time": "发布时间",
        "bgm": "配乐",
        "thumbnail": "封面",
        "length": "时长",
        "tags": "标签",
    }

    def __init__(
        self,
        redis_cache: Optional[RedisCache] = None,
        suggestions_ttl: int = DEFAULT_SUGGESTIONS_TTL,
    ) -> None:
        """初始化归因分析器。

        Args:
            redis_cache: Redis 缓存实例，用于馈入选题 Agent。None 时使用全局单例。
            suggestions_ttl: 建议缓存有效期（秒）。
        """
        self.redis_cache = redis_cache or RedisCache()
        self.suggestions_ttl = suggestions_ttl

    # ------------------------------------------------------------------
    # 核心方法
    # ------------------------------------------------------------------
    async def analyze(
        self,
        viral_contents: list[dict],
        normal_contents: list[dict],
        llm_router: Any,
    ) -> dict:
        """LLM 对比爆款 vs 非爆款内容的多维因子，返回结构化归因。

        Args:
            viral_contents: 爆款内容列表，每项为内容字典。
            normal_contents: 非爆款内容列表，每项为内容字典。
            llm_router: LLM 调用器，需提供 async call_llm(prompt) -> str 或
                        async ainvoke(prompt) -> str 接口。

        Returns:
            {
                "factors": [
                    {"factor": str, "viral_pattern": str, "normal_pattern": str,
                     "impact_score": float, "analysis": str},
                    ...
                ],
                "conclusion": str,
                "confidence": float
            }
        """
        if not viral_contents or not normal_contents:
            logger.info(
                "analyze: 爆款或非爆款内容为空，返回空归因 viral=%d normal=%d",
                len(viral_contents),
                len(normal_contents),
            )
            return self._empty_attribution()

        prompt = self._build_analyze_prompt(viral_contents, normal_contents)
        text = await self._safe_llm_call(llm_router, prompt)
        if not text:
            logger.warning("analyze: LLM 调用失败，降级为基础归因")
            return self._fallback_analyze(viral_contents, normal_contents)
        parsed = self._parse_analyze(text)
        if parsed is None:
            logger.warning("analyze: LLM 响应解析失败，降级为基础归因")
            return self._fallback_analyze(viral_contents, normal_contents)
        return parsed

    async def analyze_single_factor(
        self,
        factor: str,
        viral: list[dict],
        normal: list[dict],
        llm_router: Any,
    ) -> dict:
        """单因子深度分析。

        Args:
            factor: 因子名称（应为 FACTORS 之一）。
            viral: 爆款内容列表。
            normal: 非爆款内容列表。
            llm_router: LLM 调用器。

        Returns:
            {
                "factor": str,
                "viral_pattern": str,
                "normal_pattern": str,
                "impact_score": float,
                "analysis": str
            }
        """
        label = self.FACTOR_LABELS.get(factor, factor)
        if not viral or not normal:
            return {
                "factor": factor,
                "viral_pattern": "",
                "normal_pattern": "",
                "impact_score": 0.0,
                "analysis": f"无足够数据对比 {label} 因子",
            }

        viral_values = [self._extract_factor_value(c, factor) for c in viral]
        normal_values = [self._extract_factor_value(c, factor) for c in normal]

        prompt = self._build_single_factor_prompt(
            factor, label, viral_values, normal_values
        )
        text = await self._safe_llm_call(llm_router, prompt)
        if not text:
            return self._fallback_single_factor(factor, viral_values, normal_values)
        parsed = self._parse_single_factor(text, factor)
        if parsed is None:
            return self._fallback_single_factor(factor, viral_values, normal_values)
        return parsed

    def _extract_factor_value(self, content: dict, factor: str) -> str:
        """从内容字典中提取指定因子的值。

        映射：
        - topic → 选题（content.topic / content.选题）
        - title → 标题（content.title / content.标题）
        - opening → 开头 100 字（content.opening / content.开头，截取前 100 字符）
        - publish_time → 发布时间（content.publish_time / content.发布时间）
        - bgm → 配乐（content.bgm / content.配乐 / content.music）
        - thumbnail → 封面（content.thumbnail / content.cover / content.封面）
        - length → 时长（content.length / content.duration / content.时长）
        - tags → 标签（content.tags，列表用顿号连接）

        Args:
            content: 内容字典。
            factor: 因子名称。

        Returns:
            因子值的字符串表示，未找到时返回空字符串。
        """
        if not isinstance(content, dict):
            return ""

        # 因子候选字段名（中英文）
        candidates: dict[str, list[str]] = {
            "topic": ["topic", "选题", "theme", "category"],
            "title": ["title", "标题", "headline"],
            "opening": ["opening", "开头", "intro", "lead"],
            "publish_time": ["publish_time", "发布时间", "published_at", "publish_at"],
            "bgm": ["bgm", "配乐", "music", "background_music"],
            "thumbnail": ["thumbnail", "封面", "cover", "cover_url"],
            "length": ["length", "时长", "duration", "video_length"],
            "tags": ["tags", "标签", "keywords"],
        }

        keys = candidates.get(factor, [factor])
        value: Any = None
        for key in keys:
            if key in content:
                value = content[key]
                break

        if value is None:
            return ""

        # opening 截取前 100 字
        if factor == "opening":
            text = str(value)
            return text[:100] if len(text) > 100 else text

        # tags 列表用顿号连接
        if factor == "tags" and isinstance(value, (list, tuple)):
            return "、".join(str(t) for t in value)

        return str(value)

    async def generate_action_plan(
        self,
        attribution: dict,
        llm_router: Any,
    ) -> list[dict]:
        """基于归因生成行动建议。

        Args:
            attribution: analyze 返回的归因结果。
            llm_router: LLM 调用器。

        Returns:
            [{"action": "多做X", "reason": "...", "expected_impact": "high"|"medium"|"low"},
             {"action": "少做Y", "reason": "...", "expected_impact": "..."}]
        """
        if not attribution or not attribution.get("factors"):
            return []

        prompt = self._build_action_plan_prompt(attribution)
        text = await self._safe_llm_call(llm_router, prompt)
        if not text:
            logger.warning("generate_action_plan: LLM 调用失败，降级为基础建议")
            return self._fallback_action_plan(attribution)
        parsed = self._parse_action_plan(text)
        if not parsed:
            return self._fallback_action_plan(attribution)
        return parsed

    async def feed_to_topic_agent(self, action_plan: list[dict]) -> None:
        """将行动建议写入 Redis 缓存，供下轮选题 Agent 读取。

        Args:
            action_plan: generate_action_plan 返回的建议列表。
        """
        if not action_plan:
            logger.debug("feed_to_topic_agent: 建议为空，跳过写入")
            return

        # 仅写入 action 字段，便于选题 prompt 注入
        suggestions = [item.get("action", "") for item in action_plan if item.get("action")]
        payload = json.dumps(suggestions, ensure_ascii=False)
        try:
            await self.redis_cache._set(
                TOPIC_SUGGESTIONS_KEY, payload, ttl=self.suggestions_ttl
            )
            logger.info(
                "feed_to_topic_agent: 已写入 %d 条建议到 %s",
                len(suggestions),
                TOPIC_SUGGESTIONS_KEY,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("feed_to_topic_agent 写入失败: %s", exc)

    # ------------------------------------------------------------------
    # Prompt 构建
    # ------------------------------------------------------------------
    def _build_analyze_prompt(
        self,
        viral_contents: list[dict],
        normal_contents: list[dict],
    ) -> str:
        """构建多维归因分析 prompt。"""
        factors_desc = "、".join(
            f"{f}({self.FACTOR_LABELS[f]})" for f in self.FACTORS
        )
        viral_brief = self._brief_contents(viral_contents, limit=5)
        normal_brief = self._brief_contents(normal_contents, limit=5)
        return (
            "你是内容复盘专家。请对比以下爆款与非爆款内容，从以下多维因子分析"
            "爆款成因：\n"
            f"因子列表：{factors_desc}\n\n"
            f"爆款内容（共 {len(viral_contents)} 条，取前 5 条展示）：\n{viral_brief}\n\n"
            f"非爆款内容（共 {len(normal_contents)} 条，取前 5 条展示）：\n{normal_brief}\n\n"
            "请严格按以下 JSON 格式返回（不要包含 markdown 代码块标记）：\n"
            "{\n"
            '  "factors": [\n'
            '    {"factor": "topic", "viral_pattern": "爆款中该因子的共性特征", '
            '"normal_pattern": "非爆款中该因子的共性特征", '
            '"impact_score": 0.0-1.0 的浮点数, '
            '"analysis": "该因子对爆款的影响分析"},\n'
            "    ...\n"
            "  ],\n"
            '  "conclusion": "整体归因结论",\n'
            '  "confidence": 0.0-1.0 的浮点数\n'
            "}"
        )

    def _build_single_factor_prompt(
        self,
        factor: str,
        label: str,
        viral_values: list[str],
        normal_values: list[str],
    ) -> str:
        """构建单因子深度分析 prompt。"""
        viral_str = "\n".join(f"- {v}" for v in viral_values if v) or "（无数据）"
        normal_str = "\n".join(f"- {v}" for v in normal_values if v) or "（无数据）"
        return (
            f"你是内容复盘专家。请深度分析「{label}」因子对爆款的影响。\n\n"
            f"爆款内容的 {label} 取值：\n{viral_str}\n\n"
            f"非爆款内容的 {label} 取值：\n{normal_str}\n\n"
            "请严格按以下 JSON 格式返回（不要包含 markdown 代码块标记）：\n"
            "{\n"
            f'  "factor": "{factor}",\n'
            '  "viral_pattern": "爆款中该因子的共性模式",\n'
            '  "normal_pattern": "非爆款中该因子的共性模式",\n'
            '  "impact_score": 0.0-1.0 的浮点数,\n'
            '  "analysis": "该因子对爆款的深度影响分析"\n'
            "}"
        )

    def _build_action_plan_prompt(self, attribution: dict) -> str:
        """构建行动建议 prompt。"""
        return (
            "基于以下爆款归因分析，生成 3-5 条具体的行动建议，"
            '每条建议为"多做 X"或"少做 Y"形式，并标注预期影响等级。\n\n'
            f"{json.dumps(attribution, ensure_ascii=False)}\n\n"
            "请严格按以下 JSON 数组格式返回（不要包含 markdown 代码块标记）：\n"
            "[\n"
            '  {"action": "多做 X", "reason": "原因说明", '
            '"expected_impact": "high|medium|low"},\n'
            "  ...\n"
            "]"
        )

    # ------------------------------------------------------------------
    # 解析与降级
    # ------------------------------------------------------------------
    def _parse_analyze(self, text: str) -> Optional[dict]:
        """解析 analyze 的 LLM 响应。"""
        try:
            data = json.loads(self._strip_code_block(text))
        except (json.JSONDecodeError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        factors = data.get("factors")
        if not isinstance(factors, list):
            return None
        # 规范化每个因子
        normalized: list[dict] = []
        for item in factors:
            if not isinstance(item, dict):
                continue
            normalized.append(self._normalize_factor(item))
        if not normalized:
            return None
        return {
            "factors": normalized,
            "conclusion": str(data.get("conclusion", "")),
            "confidence": self._clamp_float(data.get("confidence", 0.5), 0.0, 1.0),
        }

    def _parse_single_factor(self, text: str, factor: str) -> Optional[dict]:
        """解析单因子分析的 LLM 响应。"""
        try:
            data = json.loads(self._strip_code_block(text))
        except (json.JSONDecodeError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        return {
            "factor": str(data.get("factor", factor)),
            "viral_pattern": str(data.get("viral_pattern", "")),
            "normal_pattern": str(data.get("normal_pattern", "")),
            "impact_score": self._clamp_float(data.get("impact_score", 0.5), 0.0, 1.0),
            "analysis": str(data.get("analysis", "")),
        }

    def _parse_action_plan(self, text: str) -> list[dict]:
        """解析行动建议的 LLM 响应。"""
        try:
            data = json.loads(self._strip_code_block(text))
        except (json.JSONDecodeError, TypeError):
            return []
        if not isinstance(data, list):
            return []
        plan: list[dict] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            action = item.get("action")
            if not action:
                continue
            impact = str(item.get("expected_impact", "medium")).lower()
            if impact not in ("high", "medium", "low"):
                impact = "medium"
            plan.append(
                {
                    "action": str(action),
                    "reason": str(item.get("reason", "")),
                    "expected_impact": impact,
                }
            )
        return plan

    def _normalize_factor(self, item: dict) -> dict:
        """规范化单个因子字典。"""
        return {
            "factor": str(item.get("factor", "")),
            "viral_pattern": str(item.get("viral_pattern", item.get("viral", ""))),
            "normal_pattern": str(item.get("normal_pattern", item.get("normal", ""))),
            "impact_score": self._clamp_float(item.get("impact_score", 0.5), 0.0, 1.0),
            "analysis": str(item.get("analysis", "")),
        }

    def _fallback_analyze(
        self,
        viral_contents: list[dict],
        normal_contents: list[dict],
    ) -> dict:
        """LLM 不可用时的降级归因（基于字段对比）。"""
        factors: list[dict] = []
        for factor in self.FACTORS:
            viral_values = [self._extract_factor_value(c, factor) for c in viral_contents]
            normal_values = [self._extract_factor_value(c, factor) for c in normal_contents]
            viral_pattern = "、".join(v for v in viral_values if v)[:200]
            normal_pattern = "、".join(v for v in normal_values if v)[:200]
            # 简单影响评分：爆款与普通内容字段差异越大，影响越高
            impact = 0.5 if viral_pattern != normal_pattern else 0.2
            factors.append(
                {
                    "factor": factor,
                    "viral_pattern": viral_pattern,
                    "normal_pattern": normal_pattern,
                    "impact_score": impact,
                    "analysis": (
                        f"{self.FACTOR_LABELS.get(factor, factor)} 因子"
                        f"在爆款与非爆款间存在差异（降级分析）"
                    ),
                }
            )
        return {
            "factors": factors,
            "conclusion": "LLM 不可用，已生成基础归因（基于字段对比）。",
            "confidence": 0.3,
        }

    def _fallback_single_factor(
        self,
        factor: str,
        viral_values: list[str],
        normal_values: list[str],
    ) -> dict:
        """单因子分析的降级返回。"""
        viral_pattern = "、".join(v for v in viral_values if v)[:200]
        normal_pattern = "、".join(v for v in normal_values if v)[:200]
        impact = 0.5 if viral_pattern != normal_pattern else 0.2
        return {
            "factor": factor,
            "viral_pattern": viral_pattern,
            "normal_pattern": normal_pattern,
            "impact_score": impact,
            "analysis": (
                f"{self.FACTOR_LABELS.get(factor, factor)} 因子降级分析"
                "（LLM 不可用，基于字段对比）"
            ),
        }

    def _fallback_action_plan(self, attribution: dict) -> list[dict]:
        """行动建议的降级返回。"""
        plan: list[dict] = []
        for factor in attribution.get("factors", []):
            impact_score = float(factor.get("impact_score", 0.0) or 0.0)
            if impact_score < 0.5:
                continue
            viral_pattern = factor.get("viral_pattern", "")
            normal_pattern = factor.get("normal_pattern", "")
            factor_name = self.FACTOR_LABELS.get(factor.get("factor", ""), factor.get("factor", ""))
            if viral_pattern:
                plan.append(
                    {
                        "action": f"多做 {viral_pattern} 类{factor_name}",
                        "reason": f"爆款内容中 {factor_name} 共性：{viral_pattern}",
                        "expected_impact": "high" if impact_score >= 0.7 else "medium",
                    }
                )
            if normal_pattern:
                plan.append(
                    {
                        "action": f"少做 {normal_pattern} 类{factor_name}",
                        "reason": f"非爆款内容中 {factor_name} 共性：{normal_pattern}",
                        "expected_impact": "medium" if impact_score >= 0.7 else "low",
                    }
                )
        if not plan:
            plan.append(
                {
                    "action": "保持当前内容节奏，重点优化高互动率选题方向",
                    "reason": "无显著差异因子",
                    "expected_impact": "medium",
                }
            )
        return plan

    def _empty_attribution(self) -> dict:
        """空归因返回。"""
        return {
            "factors": [],
            "conclusion": "无足够爆款或非爆款内容，无法归因。",
            "confidence": 0.0,
        }

    # ------------------------------------------------------------------
    # 辅助
    # ------------------------------------------------------------------
    def _brief_contents(self, contents: list[dict], limit: int = 5) -> str:
        """生成内容列表的简报字符串。"""
        brief_items: list[str] = []
        for idx, content in enumerate(contents[:limit], start=1):
            factor_briefs: list[str] = []
            for factor in self.FACTORS:
                value = self._extract_factor_value(content, factor)
                if value:
                    label = self.FACTOR_LABELS.get(factor, factor)
                    factor_briefs.append(f"{label}: {value}")
            brief_items.append(f"  {idx}. " + "；".join(factor_briefs))
        return "\n".join(brief_items) if brief_items else "（无数据）"

    async def _safe_llm_call(self, llm_router: Any, prompt: str) -> str:
        """安全调用 LLM，失败时返回空字符串。"""
        if llm_router is None:
            return ""
        try:
            if hasattr(llm_router, "call_llm"):
                result = await llm_router.call_llm(prompt)
                return self._extract_content(result)
            if hasattr(llm_router, "ainvoke"):
                result = await llm_router.ainvoke(prompt)
                return self._extract_content(result)
            if hasattr(llm_router, "invoke"):
                result = llm_router.invoke(prompt)
                return self._extract_content(result)
            if callable(llm_router):
                result = llm_router(prompt)
                return self._extract_content(result)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 调用失败，降级处理: %s", exc)
        return ""

    @staticmethod
    def _extract_content(response: Any) -> str:
        """从 LLM 响应中提取文本内容。"""
        if response is None:
            return ""
        if isinstance(response, str):
            return response
        content = getattr(response, "content", None)
        if isinstance(content, str):
            return content
        if content is not None:
            return str(content)
        return str(response)

    @staticmethod
    def _strip_code_block(text: str) -> str:
        """去除 markdown 代码块标记。"""
        if not text:
            return text
        stripped = text.strip()
        if stripped.startswith("```"):
            # 去除首行 ```json 或 ```
            lines = stripped.splitlines()
            if lines:
                lines = lines[1:]
            if lines and lines[-1].strip().endswith("```"):
                lines = lines[:-1]
            stripped = "\n".join(lines).strip()
        return stripped

    @staticmethod
    def _clamp_float(value: Any, low: float = 0.0, high: float = 1.0) -> float:
        """将值钳制到 [low, high] 区间。"""
        try:
            v = float(value)
        except (TypeError, ValueError):
            return low
        return max(low, min(high, v))


__all__ = ["AttributionAnalyzer", "TOPIC_SUGGESTIONS_KEY"]
