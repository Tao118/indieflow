"""敏感词检查：正则扫描 + LLM 语义审查双重把关。

ContentChecker 提供基础敏感词正则扫描（广告法违禁词等）与 LLM 语义级敏感内容检测，
两者可独立使用或组合为 full_check。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ContentChecker:
    """内容敏感词检查器。

    - check: 基于正则的敏感词扫描（同步，快速）
    - llm_review: 基于 LLM 的语义级敏感内容检测（异步）
    - full_check: 正则 + LLM 双重扫描，返回综合结果
    """

    # 基础敏感词列表（广告法违禁词等，占位示例）
    SENSITIVE_WORDS: list[str] = [
        "最",
        "第一",
        "国家级",
        "世界级",
        "最高级",
        "最佳",
        "最好",
        "最大",
        "唯一",
        "首个",
        "顶级",
        "极品",
        "万能",
        "绝对",
        "100%",
        "永久",
        "包治",
        "根治",
        "特效",
        "纯天然",
    ]

    # 各平台额外限制词
    PLATFORM_RESTRICTIONS: dict[str, list[str]] = {
        "wechat": ["诱导分享", "诱导关注", "裂变", "刷屏"],
        "xiaohongshu": ["微信", "代购", "低价出售", "加我"],
        "bilibili": ["三连", "求关注", "刷弹幕"],
        "douyin": ["口令", "加微信", "低价秒杀"],
        "weibo": ["互粉", "买粉", "刷转发"],
        "shipinhao": ["加微信", "诱导关注"],
    }

    def __init__(self, llm_router: Optional[Any] = None) -> None:
        """初始化内容检查器。

        Args:
            llm_router: LLMRouter 实例，用于 LLM 二次审查。
        """
        self.llm_router = llm_router
        # 预编译正则：对每个敏感词做 word boundary 兼容处理
        self._compiled_basic = self._compile_words(self.SENSITIVE_WORDS)

    # ------------------------------------------------------------------
    # 正则扫描
    # ------------------------------------------------------------------
    def check(self, content: str, platform: str) -> dict[str, Any]:
        """正则扫描敏感词。

        Args:
            content: 待检查内容。
            platform: 平台名称（用于加载平台额外限制词）。

        Returns:
            {
                "passed": bool,           # 是否通过（无敏感词）
                "flagged_words": list[str],  # 命中的敏感词
                "suggestions": list[str],    # 修改建议
            }
        """
        if not content:
            return {"passed": True, "flagged_words": [], "suggestions": []}

        flagged: list[str] = []

        # 基础敏感词
        for word, pattern in self._compiled_basic:
            if pattern.search(content):
                flagged.append(word)

        # 平台额外限制词
        platform_words = self.PLATFORM_RESTRICTIONS.get(platform, [])
        for word, pattern in self._compile_words(platform_words):
            if pattern.search(content) and word not in flagged:
                flagged.append(word)

        passed = len(flagged) == 0
        suggestions = self._build_suggestions(flagged, platform)
        return {
            "passed": passed,
            "flagged_words": flagged,
            "suggestions": suggestions,
        }

    # ------------------------------------------------------------------
    # LLM 语义审查
    # ------------------------------------------------------------------
    async def llm_review(
        self,
        content: str,
        platform: str,
        llm_router: Optional[Any] = None,
    ) -> dict[str, Any]:
        """LLM 二次审查（语义级敏感内容检测）。

        Args:
            content: 待检查内容。
            platform: 平台名称。
            llm_router: 可选 LLMRouter，覆盖实例配置。

        Returns:
            {
                "passed": bool,
                "risk_level": "low" | "medium" | "high",
                "reasons": list[str],
            }
            LLM 调用失败时降级为 {"passed": True, "risk_level": "low", "reasons": [...]}。
        """
        router = llm_router or self.llm_router
        if not content:
            return {"passed": True, "risk_level": "low", "reasons": ["内容为空，跳过审查"]}

        prompt = self._build_review_prompt(content, platform)
        raw = await self._call_llm(router, prompt)
        if raw is None:
            # LLM 失败，降级为通过
            return {
                "passed": True,
                "risk_level": "low",
                "reasons": ["LLM 审查不可用，已降级跳过"],
            }
        return self._parse_llm_review(raw)

    # ------------------------------------------------------------------
    # 综合扫描
    # ------------------------------------------------------------------
    async def full_check(
        self,
        content: str,
        platform: str,
        llm_router: Optional[Any] = None,
    ) -> dict[str, Any]:
        """正则 + LLM 双重扫描，返回综合结果。

        Args:
            content: 待检查内容。
            platform: 平台名称。
            llm_router: 可选 LLMRouter。

        Returns:
            {
                "passed": bool,             # 两层均通过才为 True
                "flagged_words": list[str],
                "suggestions": list[str],
                "risk_level": str,          # low/medium/high
                "reasons": list[str],
            }
        """
        regex_result = self.check(content, platform)
        llm_result = await self.llm_review(content, platform, llm_router)

        passed = regex_result["passed"] and llm_result["passed"]
        return {
            "passed": passed,
            "flagged_words": regex_result["flagged_words"],
            "suggestions": regex_result["suggestions"],
            "risk_level": llm_result.get("risk_level", "low"),
            "reasons": llm_result.get("reasons", []),
        }

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    @staticmethod
    def _compile_words(words: list[str]) -> list[tuple[str, re.Pattern[str]]]:
        """将敏感词列表编译为正则。中文直接字面匹配，英文按词边界。"""
        compiled: list[tuple[str, re.Pattern[str]]] = []
        for word in words:
            if not word:
                continue
            # 含 ASCII 字母的词使用词边界，纯中文直接 search
            if re.search(r"[A-Za-z0-9]", word):
                pattern = re.compile(r"\b" + re.escape(word) + r"\b", flags=re.IGNORECASE)
            else:
                pattern = re.compile(re.escape(word))
            compiled.append((word, pattern))
        return compiled

    @staticmethod
    def _build_suggestions(flagged_words: list[str], platform: str) -> list[str]:
        """根据命中的敏感词生成修改建议。"""
        if not flagged_words:
            return []
        suggestions: list[str] = []
        for word in flagged_words:
            suggestions.append(f"请将「{word}」替换为更客观、合规的表述")
        if platform in ("weibo", "douyin"):
            suggestions.append(f"注意 {platform} 平台对夸大宣传的管控较严，建议弱化营销话术")
        return suggestions

    @staticmethod
    def _build_review_prompt(content: str, platform: str) -> str:
        """构建 LLM 审查 prompt。"""
        return (
            "你是一位内容合规审查专家。请对以下内容进行语义级敏感内容检测，"
            "重点关注：广告法违禁词、政治敏感、低俗色情、虚假宣传、平台违规话术。\n\n"
            f"【目标平台】{platform}\n"
            f"【待审查内容】\n{content}\n\n"
            "请严格按以下 JSON 格式返回（仅返回 JSON，不要其他文字）：\n"
            "{\n"
            '  "passed": true/false,\n'
            '  "risk_level": "low" | "medium" | "high",\n'
            '  "reasons": ["原因1", "原因2"]\n'
            "}\n"
            "passed=true 表示无风险或风险可接受；risk_level 表示风险等级。"
        )

    async def _call_llm(
        self,
        llm_router: Optional[Any],
        prompt: str,
    ) -> Optional[str]:
        """调用 LLM，失败时返回 None。"""
        try:
            from langchain_anthropic import ChatAnthropic

            api_key = ""
            if llm_router is not None:
                try:
                    api_key = llm_router.get_api_key() or ""
                except Exception as exc:  # noqa: BLE001
                    logger.debug("llm_router.get_api_key 失败: %s", exc)

            llm = ChatAnthropic(
                model="claude-3-sonnet-20240229",
                anthropic_api_key=api_key,
                max_tokens=1024,
            )
            response = await llm.ainvoke(prompt)
            content = response.content if hasattr(response, "content") else str(response)
            return str(content) if content else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 审查调用失败，降级: %s", exc)
            return None

    @staticmethod
    def _parse_llm_review(raw: str) -> dict[str, Any]:
        """解析 LLM 审查返回的 JSON。"""
        # 尝试提取 JSON 块
        text = raw.strip()
        # 去除可能的 markdown 代码块包裹
        if text.startswith("```"):
            lines = text.split("\n")
            # 去掉首尾 ``` 行
            lines = [ln for ln in lines if not ln.strip().startswith("```")]
            text = "\n".join(lines).strip()
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            # 尝试提取第一个 {...} 块
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                try:
                    data = json.loads(match.group(0))
                except (json.JSONDecodeError, ValueError):
                    logger.warning("LLM 审查返回非 JSON: %s", raw[:200])
                    return {
                        "passed": True,
                        "risk_level": "low",
                        "reasons": ["LLM 返回格式异常，已降级跳过"],
                    }
            else:
                logger.warning("LLM 审查返回非 JSON: %s", raw[:200])
                return {
                    "passed": True,
                    "risk_level": "low",
                    "reasons": ["LLM 返回格式异常，已降级跳过"],
                }

        passed = bool(data.get("passed", True))
        risk_level = str(data.get("risk_level", "low")).lower()
        if risk_level not in ("low", "medium", "high"):
            risk_level = "low"
        reasons = data.get("reasons", [])
        if not isinstance(reasons, list):
            reasons = [str(reasons)]
        else:
            reasons = [str(r) for r in reasons]
        return {
            "passed": passed,
            "risk_level": risk_level,
            "reasons": reasons,
        }
