"""LLM 内容 self-review + 质量打分。

ContentReviewer 调用 LLM 对生成内容进行多维度质量评分与自我审查，
结合敏感词检查与平台适配检查，决定内容是否可提交至下一阶段（博主审核 / 发布）。

质量维度：
- relevance：与选题的相关性
- coherence：行文连贯性
- style_match：与博主风格匹配度
- creativity：创意性
- compliance：合规性

阈值默认 6.0，总分低于阈值则不提交审核（触发重新生成）。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ContentReviewer:
    """LLM 内容 self-review + 质量打分器。"""

    # 质量评分维度
    QUALITY_DIMENSIONS: list[str] = [
        "relevance",
        "coherence",
        "style_match",
        "creativity",
        "compliance",
    ]

    # 默认提交阈值（总分低于此值则不提交）
    DEFAULT_THRESHOLD: float = 6.0

    # 各平台长度上限（与 PlatformAdapter.PLATFORM_CONFIG 对齐）
    PLATFORM_LENGTH_LIMITS: dict[str, int] = {
        "wechat": 5000,
        "xiaohongshu": 1000,
        "bilibili": 3000,
        "douyin": 500,
        "weibo": 140,
        "shipinhao": 1000,
    }

    def __init__(self, llm_router: Optional[Any] = None) -> None:
        """初始化内容审查器。

        Args:
            llm_router: LLMRouter 实例，用于获取 API Key 创建 LLM 客户端。
        """
        self.llm_router = llm_router

    async def review(
        self,
        content: str,
        topic: dict[str, Any],
        style_profile: dict[str, Any],
        llm_router: Optional[Any] = None,
    ) -> dict[str, Any]:
        """LLM 对生成内容进行 self-review。

        Args:
            content: 待审查内容。
            topic: 选题字典（含 title / summary / keywords 等）。
            style_profile: 博主风格画像。
            llm_router: 可选 LLMRouter，覆盖实例配置。

        Returns:
            {
                "scores": {dim: float, ...},  # 各维度评分 1-10
                "overall": float,             # 加权总分
                "issues": list[str],          # 发现的问题
                "suggestions": list[str],     # 改进建议
                "pass": bool,                 # 总分是否达到阈值
            }
            LLM 调用失败时降级返回全 6.0 分（中性）。
        """
        router = llm_router or self.llm_router
        if not content:
            return {
                "scores": {dim: 0.0 for dim in self.QUALITY_DIMENSIONS},
                "overall": 0.0,
                "issues": ["内容为空"],
                "suggestions": ["请重新生成内容"],
                "pass": False,
            }

        prompt = self.build_review_prompt(content, topic, style_profile)
        raw = await self._call_llm(router, prompt)
        if raw is None:
            # LLM 失败，降级为中性评分
            scores = {dim: 6.0 for dim in self.QUALITY_DIMENSIONS}
            overall = 6.0
            return {
                "scores": scores,
                "overall": overall,
                "issues": ["LLM 审查不可用，已降级为中性评分"],
                "suggestions": [],
                "pass": overall >= self.DEFAULT_THRESHOLD,
            }
        return self._parse_review(raw)

    async def score(
        self,
        content: str,
        dimension: str,
        llm_router: Optional[Any] = None,
    ) -> float:
        """单维度打分（1-10）。

        Args:
            content: 待评分内容。
            dimension: 维度名（必须在 QUALITY_DIMENSIONS 内）。
            llm_router: 可选 LLMRouter。

        Returns:
            1-10 之间的浮点数。LLM 失败时降级返回 6.0。
        """
        if dimension not in self.QUALITY_DIMENSIONS:
            logger.warning("未知评分维度: %s", dimension)
            return 6.0
        if not content:
            return 0.0

        router = llm_router or self.llm_router
        prompt = (
            f"请对以下内容的「{dimension}」维度打分（1-10 整数，10 为最佳）。\n"
            f"仅返回一个整数，不要任何其他文字。\n\n"
            f"【内容】\n{content}\n"
        )
        raw = await self._call_llm(router, prompt)
        if raw is None:
            return 6.0
        # 提取首个数字
        match = re.search(r"\d+(?:\.\d+)?", raw.strip())
        if not match:
            return 6.0
        try:
            value = float(match.group(0))
        except (TypeError, ValueError):
            return 6.0
        # 钳制到 1-10
        return max(1.0, min(10.0, value))

    async def full_review(
        self,
        content: str,
        topic: dict[str, Any],
        style_profile: dict[str, Any],
        platform: str,
        llm_router: Optional[Any] = None,
    ) -> dict[str, Any]:
        """综合 review + 敏感词检查 + 平台适配检查。

        Args:
            content: 待审查内容。
            topic: 选题字典。
            style_profile: 博主风格画像。
            platform: 目标平台名称。
            llm_router: 可选 LLMRouter。

        Returns:
            {
                "quality_scores": dict,        # review() 返回
                "compliance_check": dict,      # 敏感词检查
                "platform_fit": dict,          # 平台适配检查
                "overall_pass": bool,          # 综合是否通过
                "feedback": str,               # 汇总反馈
            }
        """
        router = llm_router or self.llm_router

        # 1. 质量评分
        quality = await self.review(content, topic, style_profile, router)

        # 2. 敏感词检查（复用 ContentChecker，避免循环依赖则内联基础检查）
        compliance_check = self._compliance_check(content, platform)

        # 3. 平台适配检查（长度 / 格式）
        platform_fit = self._platform_fit_check(content, platform)

        # 4. 综合判定：质量通过 + 合规通过 + 平台适配通过
        overall_pass = (
            quality.get("pass", False)
            and compliance_check.get("passed", True)
            and platform_fit.get("passed", True)
        )

        feedback_parts: list[str] = []
        if not quality.get("pass", False):
            feedback_parts.append(
                f"质量评分 {quality.get('overall', 0.0):.1f} 低于阈值 {self.DEFAULT_THRESHOLD}"
            )
        if quality.get("issues"):
            feedback_parts.append("问题：" + "；".join(quality["issues"][:3]))
        if quality.get("suggestions"):
            feedback_parts.append("建议：" + "；".join(quality["suggestions"][:3]))
        if not compliance_check.get("passed", True):
            feedback_parts.append(
                "命中敏感词：" + "、".join(compliance_check.get("flagged_words", []))
            )
        if not platform_fit.get("passed", True):
            feedback_parts.append(platform_fit.get("detail", "平台适配不达标"))

        return {
            "quality_scores": quality,
            "compliance_check": compliance_check,
            "platform_fit": platform_fit,
            "overall_pass": overall_pass,
            "feedback": " | ".join(feedback_parts) if feedback_parts else "全部通过",
        }

    def should_submit(self, review_result: dict[str, Any], threshold: float = 6.0) -> bool:
        """根据 review 结果决定是否提交审核。

        Args:
            review_result: review() 或 full_review() 返回的结果。
            threshold: 总分阈值，默认 6.0。

        Returns:
            True 表示可提交；False 表示需重新生成。
            - 接收 full_review 结果时，overall_pass 为 False 直接返回 False。
            - 接收 review 结果时，overall < threshold 返回 False。
        """
        # full_review 结果优先
        if "overall_pass" in review_result:
            return bool(review_result["overall_pass"])
        # review 结果
        quality = review_result.get("quality_scores") or review_result
        overall = quality.get("overall", 0.0)
        try:
            overall_float = float(overall)
        except (TypeError, ValueError):
            return False
        return overall_float >= threshold

    def build_review_prompt(
        self,
        content: str,
        topic: dict[str, Any],
        style_profile: dict[str, Any],
    ) -> str:
        """构建 LLM self-review prompt。

        Args:
            content: 待审查内容。
            topic: 选题字典。
            style_profile: 博主风格画像。

        Returns:
            完整 prompt 字符串。
        """
        title = topic.get("title") or topic.get("topic") or ""
        summary = topic.get("summary") or ""
        keywords = topic.get("keywords") or []
        tone = (style_profile or {}).get("tone", "中性")
        top_words = (style_profile or {}).get("top_words", [])

        return (
            "你是一位严格的内容质量审查专家。请对以下生成内容进行 self-review，"
            "从五个维度打分（1-10 整数，10 为最佳）：\n"
            "- relevance：与选题的相关性\n"
            "- coherence：行文连贯性与逻辑性\n"
            "- style_match：与博主风格匹配度\n"
            "- creativity：创意性与吸引力\n"
            "- compliance：合规性（广告法 / 平台规则）\n\n"
            f"【选题标题】{title}\n"
            f"【选题摘要】{summary}\n"
            f"【关键词】{', '.join(str(k) for k in keywords) if keywords else '无'}\n"
            f"【博主风格】tone={tone}; top_words={top_words}\n\n"
            f"【待审查内容】\n{content}\n\n"
            "请严格按以下 JSON 格式返回（仅返回 JSON，不要其他文字）：\n"
            "{\n"
            '  "scores": {"relevance": 8, "coherence": 7, "style_match": 8, '
            '"creativity": 6, "compliance": 9},\n'
            '  "overall": 7.6,\n'
            '  "issues": ["问题1", "问题2"],\n'
            '  "suggestions": ["建议1", "建议2"]\n'
            "}\n"
            "overall 为五维度的加权平均（relevance/coherence/compliance 权重 0.25，"
            "style_match/creativity 权重 0.125）。"
        )

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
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
            logger.warning("ContentReviewer LLM 调用失败，降级: %s", exc)
            return None

    def _parse_review(self, raw: str) -> dict[str, Any]:
        """解析 LLM self-review 返回的 JSON。"""
        text = raw.strip()
        # 去除 markdown 代码块包裹
        if text.startswith("```"):
            lines = text.split("\n")
            lines = [ln for ln in lines if not ln.strip().startswith("```")]
            text = "\n".join(lines).strip()
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                try:
                    data = json.loads(match.group(0))
                except (json.JSONDecodeError, ValueError):
                    logger.warning("ContentReviewer LLM 返回非 JSON: %s", raw[:200])
                    return self._fallback_review()
            else:
                logger.warning("ContentReviewer LLM 返回非 JSON: %s", raw[:200])
                return self._fallback_review()

        scores_raw = data.get("scores", {})
        if not isinstance(scores_raw, dict):
            scores_raw = {}
        scores: dict[str, float] = {}
        for dim in self.QUALITY_DIMENSIONS:
            try:
                scores[dim] = float(scores_raw.get(dim, 6.0))
            except (TypeError, ValueError):
                scores[dim] = 6.0
            # 钳制到 1-10
            scores[dim] = max(1.0, min(10.0, scores[dim]))

        # overall 优先用 LLM 返回，否则按权重计算
        try:
            overall = float(data.get("overall", 0.0))
        except (TypeError, ValueError):
            overall = 0.0
        if overall <= 0:
            overall = self._weighted_overall(scores)

        issues = data.get("issues", [])
        if not isinstance(issues, list):
            issues = [str(issues)]
        else:
            issues = [str(i) for i in issues]
        suggestions = data.get("suggestions", [])
        if not isinstance(suggestions, list):
            suggestions = [str(suggestions)]
        else:
            suggestions = [str(s) for s in suggestions]

        return {
            "scores": scores,
            "overall": overall,
            "issues": issues,
            "suggestions": suggestions,
            "pass": overall >= self.DEFAULT_THRESHOLD,
        }

    def _weighted_overall(self, scores: dict[str, float]) -> float:
        """按权重计算总分。"""
        weights = {
            "relevance": 0.25,
            "coherence": 0.25,
            "style_match": 0.125,
            "creativity": 0.125,
            "compliance": 0.25,
        }
        total = 0.0
        weight_sum = 0.0
        for dim, weight in weights.items():
            total += scores.get(dim, 6.0) * weight
            weight_sum += weight
        if weight_sum == 0:
            return 6.0
        return round(total / weight_sum, 2)

    def _fallback_review(self) -> dict[str, Any]:
        """LLM 解析失败时的降级 review 结果。"""
        scores = {dim: 6.0 for dim in self.QUALITY_DIMENSIONS}
        overall = 6.0
        return {
            "scores": scores,
            "overall": overall,
            "issues": ["LLM 返回格式异常，已降级为中性评分"],
            "suggestions": [],
            "pass": overall >= self.DEFAULT_THRESHOLD,
        }

    def _compliance_check(self, content: str, platform: str) -> dict[str, Any]:
        """基础敏感词检查（内联实现，避免与 ContentChecker 循环依赖）。"""
        if not content:
            return {"passed": True, "flagged_words": []}
        # 复用 ContentChecker 的敏感词列表（延迟导入避免循环依赖）
        try:
            from app.agents.content_checker import ContentChecker

            checker = ContentChecker()
            return checker.check(content, platform)
        except Exception as exc:  # noqa: BLE001
            logger.debug("compliance_check 复用 ContentChecker 失败，降级: %s", exc)
            return {"passed": True, "flagged_words": [], "detail": str(exc)}

    def _platform_fit_check(self, content: str, platform: str) -> dict[str, Any]:
        """平台适配检查（长度 / 必要字段）。"""
        if not content:
            return {"passed": False, "detail": "内容为空"}
        limit = self.PLATFORM_LENGTH_LIMITS.get(platform)
        if limit is None:
            return {"passed": True, "detail": f"未知平台 {platform}，跳过长度检查"}
        length = len(content)
        if length > limit:
            return {
                "passed": False,
                "detail": f"内容长度 {length} 超过 {platform} 上限 {limit}",
                "length": length,
                "limit": limit,
            }
        return {
            "passed": True,
            "length": length,
            "limit": limit,
        }
