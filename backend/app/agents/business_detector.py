"""商务合作识别器：识别商务合作意向并转发博主。

BusinessDetector 对 business_inquiry 意图的评论：
1. 调用 LLM 提取品牌名、合作类型、联系方式、预算线索
2. 转发至博主（占位：记录日志 + 写入 BrandDealRepository）

LLM 失败时降级为正则提取品牌名与联系方式。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# 支持的合作类型
DEAL_TYPES = ("推广", "代言", "测评", "直播", "赞助", "广告", "商单")


class BusinessDetector:
    """商务合作识别器。

    识别评论中的商务合作意向，提取品牌名/合作类型/联系方式/预算线索，
    并转发至博主（写入 BrandDealRepository）。
    """

    # 商务合作关键词（用于初步判定是否为商务合作）
    BUSINESS_KEYWORDS: list[str] = [
        "合作", "商务", "推广", "代言", "赞助", "广告", "商单",
        "品牌", "测评", "直播", "PR", "媒介", "BD",
    ]

    def __init__(self, repository: Optional[Any] = None) -> None:
        """初始化商务合作识别器。

        Args:
            repository: BrandDealRepository 实例。None 时 forward_to_blogger
                        仅记录日志（占位模式）。
        """
        self.repository = repository

    async def detect(
        self,
        comment: dict[str, Any],
        intent: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """识别商务合作意向并提取关键信息。

        Args:
            comment: 评论 dict（含 content 等）。
            intent: 意图分类结果。若 intent["intent"] 非 business_inquiry，
                    仍会基于评论内容做二次判定（关键词命中即识别）。

        Returns:
            {"brand_name": str, "deal_type": str, "contact_info": str,
             "budget_hint": str | None}
            非商务合作时返回 None。
        """
        if not isinstance(comment, dict):
            return None

        content = comment.get("content", "") or ""
        if not content.strip():
            return None

        # 意图非商务合作时，做关键词二次判定
        intent_label = ""
        if isinstance(intent, dict):
            intent_label = intent.get("intent", "")

        is_business = intent_label == "business_inquiry"
        if not is_business:
            # 关键词命中即视为商务合作
            for kw in self.BUSINESS_KEYWORDS:
                if kw in content:
                    is_business = True
                    break

        if not is_business:
            return None

        # 提取品牌名
        brand_name = ""
        try:
            brand_name = await self.extract_brand(content, llm_router=None)
        except Exception as exc:  # noqa: BLE001
            logger.warning("品牌名提取失败: %s", exc)
            brand_name = ""

        # 降级：正则提取
        if not brand_name:
            brand_name = self._regex_extract_brand(content)

        # 提取合作类型
        deal_type = self._extract_deal_type(content)

        # 提取联系方式
        contact_info = self._extract_contact_info(content)

        # 提取预算线索
        budget_hint = self._extract_budget_hint(content)

        if not brand_name and not contact_info and not deal_type:
            # 信息全空，视为非有效商务合作
            return None

        return {
            "brand_name": brand_name or "未知品牌",
            "deal_type": deal_type or "推广",
            "contact_info": contact_info,
            "budget_hint": budget_hint,
        }

    async def extract_brand(self, comment: str, llm_router: Any) -> str:
        """LLM 提取品牌名。

        Args:
            comment: 评论文本。
            llm_router: LLM 路由器。None 时直接走正则降级。

        Returns:
            品牌名字符串。提取失败返回空串。
        """
        if not comment:
            return ""

        if llm_router is not None:
            prompt = self._build_brand_prompt(comment)
            try:
                raw = await self._call_llm(llm_router, prompt)
                brand = self._parse_brand_response(raw)
                if brand:
                    return brand
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM 品牌名提取失败，降级正则: %s", exc)

        # 降级：正则
        return self._regex_extract_brand(comment)

    async def forward_to_blogger(
        self,
        user_id: str,
        inquiry: dict[str, Any],
    ) -> dict[str, Any]:
        """转发商务合作至博主。

        占位实现：记录日志 + 写入 BrandDealRepository（若注入）。
        后续可扩展为发送博主微信/邮箱通知。

        Args:
            user_id: 博主 ID。
            inquiry: detect 返回的商务合作信息 dict。

        Returns:
            {"status": "forwarded" | "logged", "inquiry": dict}
            repository 不可用时仅记录日志，status="logged"。
        """
        logger.info(
            "商务合作转发至博主 user_id=%s brand=%s deal_type=%s",
            user_id,
            inquiry.get("brand_name", ""),
            inquiry.get("deal_type", ""),
        )

        if self.repository is None:
            logger.info(
                "BrandDealRepository 未注入，仅记录日志 user_id=%s", user_id
            )
            return {"status": "logged", "inquiry": inquiry}

        # 写入 BrandDealRepository
        try:
            from uuid import UUID

            uid = UUID(str(user_id))
            await self.repository.create(
                user_id=uid,
                brand_name=inquiry.get("brand_name", "未知品牌"),
                deal_type=inquiry.get("deal_type", "推广"),
                price=0,
                status="pending",
            )
            return {"status": "forwarded", "inquiry": inquiry}
        except Exception as exc:  # noqa: BLE001
            logger.warning("写入 BrandDealRepository 失败，仅记录日志: %s", exc)
            return {"status": "logged", "inquiry": inquiry}

    # ------------------------------------------------------------------
    # 内部：LLM 调用与解析
    # ------------------------------------------------------------------
    @staticmethod
    def _build_brand_prompt(comment: str) -> str:
        """构建品牌名提取 prompt。"""
        return (
            "你是一位商务合作信息抽取专家。请从以下评论中提取品牌名称。\n\n"
            f"【评论内容】\n{comment}\n\n"
            "要求：\n"
            "1. 仅返回品牌名称（如「华为」「小米」「Nike」），不要其他文字\n"
            "2. 若无法识别品牌，返回空字符串\n"
            "3. 不要包含任何 markdown 标记或解释"
        )

    async def _call_llm(self, llm_router: Any, prompt: str) -> Optional[str]:
        """调用 LLM，兼容 ainvoke / invoke / callable 接口。"""
        # 1. ainvoke
        if hasattr(llm_router, "ainvoke"):
            try:
                response = await llm_router.ainvoke(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("ainvoke 失败: %s", exc)
                return None

        # 2. agenerate
        if hasattr(llm_router, "agenerate"):
            try:
                result = await llm_router.agenerate([prompt])
                return result.generations[0][0].text
            except Exception as exc:  # noqa: BLE001
                logger.warning("agenerate 失败: %s", exc)
                return None

        # 3. invoke（同步）
        if hasattr(llm_router, "invoke"):
            try:
                response = llm_router.invoke(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("invoke 失败: %s", exc)
                return None

        # 4. callable
        if callable(llm_router):
            try:
                response = llm_router(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("callable llm_router 失败: %s", exc)
                return None

        logger.warning("llm_router 不支持任何已知调用接口")
        return None

    @staticmethod
    def _parse_brand_response(raw: Optional[str]) -> str:
        """解析 LLM 品牌名提取响应。

        LLM 应返回纯文本品牌名，但也兼容 JSON {"brand_name": "..."}。
        """
        if not raw:
            return ""
        text = raw.strip()
        # 去除 markdown 代码块
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

        # 尝试 JSON 解析
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                brand = str(data.get("brand_name", "")).strip()
                if brand:
                    return brand
        except (json.JSONDecodeError, ValueError):
            pass

        # 纯文本：去除引号与多余空白
        brand = text.strip().strip("\"'""''")
        # 过滤掉明显的非品牌名响应
        if brand in ("", "无", "未知", "null", "None", "N/A"):
            return ""
        return brand

    @staticmethod
    def _regex_extract_brand(comment: str) -> str:
        """正则降级提取品牌名。

        匹配常见模式：
        - "我是XX品牌的"
        - "XX品牌合作"
        - "代表XX"

        Args:
            comment: 评论文本。

        Returns:
            品牌名字符串，未匹配返回空串。
        """
        if not comment:
            return ""

        patterns = [
            r"我是(.{2,10}?)品牌",
            r"(.{2,10}?)品牌合作",
            r"代表(.{2,10}?)[的\s]",
            r"我是(.{2,10}?)的",
            r"(.{2,10}?)品牌方",
        ]
        for pattern in patterns:
            match = re.search(pattern, comment)
            if match:
                brand = match.group(1).strip()
                # 过滤常见非品牌词
                if brand and brand not in ("我们", "你们", "他们"):
                    return brand
        return ""

    @staticmethod
    def _extract_deal_type(comment: str) -> str:
        """从评论中提取合作类型。

        Args:
            comment: 评论文本。

        Returns:
            合作类型字符串（DEAL_TYPES 之一），未匹配返回空串。
        """
        if not comment:
            return ""
        for deal_type in DEAL_TYPES:
            if deal_type in comment:
                return deal_type
        return ""

    @staticmethod
    def _extract_contact_info(comment: str) -> str:
        """从评论中提取联系方式。

        匹配微信号、QQ号、邮箱、手机号。

        Args:
            comment: 评论文本。

        Returns:
            联系方式字符串，未匹配返回空串。
        """
        if not comment:
            return ""

        # 微信号：字母/数字/下划线，6-20 位，常带"微信"/"V"/"vx"前缀
        wechat_match = re.search(
            r"(?:微信|wechat|vx|VX|加V|v信)[：:\s]*([A-Za-z0-9_\-]{6,20})", comment
        )
        if wechat_match:
            return f"微信:{wechat_match.group(1)}"

        # QQ号：5-12 位数字
        qq_match = re.search(r"(?:QQ|qq|扣扣)[：:\s]*([0-9]{5,12})", comment)
        if qq_match:
            return f"QQ:{qq_match.group(1)}"

        # 邮箱
        email_match = re.search(
            r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", comment
        )
        if email_match:
            return email_match.group(0)

        # 手机号：11 位数字
        phone_match = re.search(r"(?:1[3-9]\d{9})", comment)
        if phone_match:
            return f"手机:{phone_match.group(0)}"

        return ""

    @staticmethod
    def _extract_budget_hint(comment: str) -> Optional[str]:
        """从评论中提取预算线索。

        匹配"预算XX"、"XX元"、"XX万"等。

        Args:
            comment: 评论文本。

        Returns:
            预算线索字符串，未匹配返回 None。
        """
        if not comment:
            return None

        # 预算 XX 万/元
        budget_match = re.search(
            r"预算[：:\s]*([0-9]+(?:\.[0-9]+)?[万元kK]?)", comment
        )
        if budget_match:
            return f"预算{budget_match.group(1)}"

        # XX 元/万
        price_match = re.search(
            r"([0-9]+(?:\.[0-9]+)?)\s*(万元|元|万)", comment
        )
        if price_match:
            return f"{price_match.group(1)}{price_match.group(2)}"

        return None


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


__all__ = ["BusinessDetector"]
