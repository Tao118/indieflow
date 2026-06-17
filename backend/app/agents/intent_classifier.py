"""意图分类器：对评论/私信进行意图分类。

IntentClassifier 调用 LLM 将评论分类为 5 种意图：
- routine_question: 常规提问（购买/价格/链接等）
- business_inquiry: 商务合作（推广/代言/测评/直播）
- negative_feedback: 负面反馈（差评/失望等）
- spam: 骚扰（加微信/QQ 等引流）
- deep_engagement: 深度互动（其他高互动评论）

LLM 失败时降级为关键词匹配。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)


class IntentClassifier:
    """评论意图分类器。

    优先调用 LLM 进行语义级意图分类；LLM 不可用或返回异常时，
    降级为关键词匹配（_keyword_fallback）。
    """

    # 支持的意图类别
    INTENTS: list[str] = [
        "routine_question",
        "business_inquiry",
        "negative_feedback",
        "spam",
        "deep_engagement",
    ]

    # 关键词降级规则（顺序敏感：先匹配先返回）
    KEYWORD_RULES: list[tuple[list[str], str]] = [
        (["买", "价格", "链接", "多少钱", "在哪买", "怎么买", "求链接"], "routine_question"),
        (["合作", "商务", "推广", "代言", "赞助", "广告", "商单"], "business_inquiry"),
        (["差", "难看", "失望", "垃圾", "退款", "吐槽", "差评", "太差"], "negative_feedback"),
        (["加微信", "加QQ", "加V", "私聊", "引流", "互粉", "刷粉"], "spam"),
    ]

    async def classify(self, comment: str, llm_router: Any) -> dict[str, Any]:
        """分类单条评论意图。

        Args:
            comment: 评论文本。
            llm_router: LLM 路由器，需提供 async ainvoke(prompt) -> str 方法，
                        或兼容 BaseAgent 的 LLM 客户端。None 时直接走关键词降级。

        Returns:
            {"intent": str, "confidence": float, "extracted_info": dict}
            intent 必为 INTENTS 之一；confidence 为 0-1；
            LLM 失败降级时 confidence 较低（0.5）。
        """
        if not comment or not comment.strip():
            return {
                "intent": "deep_engagement",
                "confidence": 0.3,
                "extracted_info": {},
            }

        # 尝试 LLM 分类
        if llm_router is not None:
            try:
                raw = await self._call_llm(llm_router, comment)
                parsed = self._parse_llm_response(raw)
                if parsed is not None:
                    return parsed
                logger.warning("LLM 意图分类返回不可解析，降级关键词匹配")
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM 意图分类失败，降级关键词匹配: %s", exc)

        # 降级：关键词匹配
        intent = self._keyword_fallback(comment)
        return {
            "intent": intent,
            "confidence": 0.5,
            "extracted_info": {"fallback": "keyword"},
        }

    def _keyword_fallback(self, comment: str) -> str:
        """关键词匹配降级分类。

        规则（按顺序匹配，先命中先返回）：
        - 含"买/价格/链接"等 → routine_question
        - 含"合作/商务/推广"等 → business_inquiry
        - 含"差/难看/失望"等 → negative_feedback
        - 含"加微信/QQ"等 → spam
        - 其余 → deep_engagement

        Args:
            comment: 评论文本。

        Returns:
            意图字符串（INTENTS 之一）。
        """
        if not comment:
            return "deep_engagement"

        for keywords, intent in self.KEYWORD_RULES:
            for kw in keywords:
                if kw in comment:
                    return intent
        return "deep_engagement"

    async def classify_batch(
        self,
        comments: list[str],
        llm_router: Any,
    ) -> list[dict[str, Any]]:
        """批量分类评论意图。

        逐条调用 classify（保证 LLM 失败时单条降级不影响其他条目）。

        Args:
            comments: 评论文本列表。
            llm_router: LLM 路由器。

        Returns:
            分类结果列表，与输入等长。
        """
        if not comments:
            return []
        results: list[dict[str, Any]] = []
        for comment in comments:
            result = await self.classify(comment, llm_router)
            results.append(result)
        return results

    # ------------------------------------------------------------------
    # 内部：LLM 调用与解析
    # ------------------------------------------------------------------
    def _build_prompt(self, comment: str) -> str:
        """构建意图分类 prompt。"""
        return (
            "你是一位社交媒体评论意图分类专家。请将以下评论分类为唯一一个意图类别。\n\n"
            "意图类别：\n"
            "- routine_question: 常规提问（购买渠道/价格/链接/使用方法等）\n"
            "- business_inquiry: 商务合作（推广/代言/测评/直播/赞助等）\n"
            "- negative_feedback: 负面反馈（差评/失望/吐槽/退款等）\n"
            "- spam: 骚扰引流（加微信/QQ/私聊/互粉/刷粉等）\n"
            "- deep_engagement: 深度互动（其他高质量互动评论）\n\n"
            f"【待分类评论】\n{comment}\n\n"
            "请严格按以下 JSON 格式返回（仅返回 JSON，不要其他文字）：\n"
            "{\n"
            '  "intent": "routine_question" | "business_inquiry" | "negative_feedback" | "spam" | "deep_engagement",\n'
            '  "confidence": 0.0-1.0,\n'
            '  "extracted_info": {"brand_name": "", "contact_info": "", "budget_hint": ""}\n'
            "}\n"
            "extracted_info 用于提取商务合作的品牌名/联系方式/预算线索，"
            "非商务合作时留空对象。"
        )

    async def _call_llm(self, llm_router: Any, comment: str) -> Optional[str]:
        """调用 LLM，兼容 ainvoke / invoke / callable 接口。

        Args:
            llm_router: LLM 路由器或客户端。
            comment: 评论文本。

        Returns:
            LLM 响应文本；失败时返回 None。
        """
        prompt = self._build_prompt(comment)

        # 1. ainvoke（langchain 风格）
        if hasattr(llm_router, "ainvoke"):
            response = await llm_router.ainvoke(prompt)
            return _extract_content(response)

        # 2. agenerate（langchain 风格）
        if hasattr(llm_router, "agenerate"):
            result = await llm_router.agenerate([prompt])
            try:
                return result.generations[0][0].text
            except (AttributeError, IndexError, KeyError) as exc:
                logger.warning("agenerate 响应解析失败: %s", exc)
                return None

        # 3. invoke（同步）
        if hasattr(llm_router, "invoke"):
            response = llm_router.invoke(prompt)
            return _extract_content(response)

        # 4. 可调用对象
        if callable(llm_router):
            response = llm_router(prompt)
            return _extract_content(response)

        logger.warning("llm_router 不支持任何已知调用接口")
        return None

    def _parse_llm_response(self, raw: Optional[str]) -> Optional[dict[str, Any]]:
        """解析 LLM 返回的 JSON 为意图分类结果。

        Args:
            raw: LLM 响应文本。

        Returns:
            {"intent": str, "confidence": float, "extracted_info": dict}
            解析失败或意图非法时返回 None（触发降级）。
        """
        if not raw:
            return None

        text = raw.strip()
        # 去除 markdown 代码块标记
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

        # 尝试直接解析
        data: Any = None
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            # 降级：提取首个 JSON 对象
            match = re.search(r"\{[\s\S]*\}", text)
            if not match:
                return None
            try:
                data = json.loads(match.group(0))
            except (json.JSONDecodeError, ValueError):
                logger.warning("LLM 意图分类响应非 JSON: %s", raw[:200])
                return None

        if not isinstance(data, dict):
            return None

        intent = str(data.get("intent", "")).strip()
        if intent not in self.INTENTS:
            logger.warning("LLM 返回未知意图: %s", intent)
            return None

        try:
            confidence = float(data.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        # 截断到 0-1
        confidence = max(0.0, min(1.0, confidence))

        extracted_info = data.get("extracted_info", {})
        if not isinstance(extracted_info, dict):
            extracted_info = {}

        return {
            "intent": intent,
            "confidence": confidence,
            "extracted_info": extracted_info,
        }


def _extract_content(response: Any) -> str:
    """从 LLM 响应中提取文本内容。

    兼容 langchain AIMessage（.content）、字符串、其他对象（str()）。
    """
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


__all__ = ["IntentClassifier"]
