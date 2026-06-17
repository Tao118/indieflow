"""变现 Agent：商单匹配、Media Kit 生成、报价建议与佣金追踪。

工作流：
1. 调用 BrandMatcher 匹配品牌
2. 调用 MediaKitGenerator 生成 Media Kit
3. 调用 PricingAdvisor 给出报价建议
4. 调用 CommissionTracker 追踪佣金
5. 更新 state.monetization_output
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.agents.base import BaseAgent
from app.agents.brand_matcher import BrandMatcher
from app.agents.commission_tracker import CommissionTracker
from app.agents.media_kit_generator import MediaKitGenerator
from app.agents.pricing_advisor import PricingAdvisor
from app.orchestrator.state import WorkflowState

logger = logging.getLogger(__name__)


class MonetizationAgent(BaseAgent):
    """变现 Agent。

    编排品牌匹配、Media Kit 生成、报价建议与佣金追踪，
    输出综合变现建议（state.monetization_output）。
    """

    name = "monetization"
    description = "变现 Agent：商单匹配与报价"

    # 默认追踪佣金的平台
    DEFAULT_COMMISSION_PLATFORMS: list[str] = ["douyin", "xiaohongshu", "wechat"]

    def __init__(
        self,
        user_id: Optional[int] = None,
        brand_matcher: Optional[BrandMatcher] = None,
        media_kit_generator: Optional[MediaKitGenerator] = None,
        pricing_advisor: Optional[PricingAdvisor] = None,
        commission_tracker: Optional[CommissionTracker] = None,
        commission_platforms: Optional[list[str]] = None,
    ) -> None:
        """初始化变现 Agent。

        Args:
            user_id: 博主 ID。
            brand_matcher: 品牌匹配器（可注入便于测试）。
            media_kit_generator: Media Kit 生成器（可注入）。
            pricing_advisor: 报价建议器（可注入）。
            commission_tracker: 佣金追踪器（可注入）。
            commission_platforms: 佣金追踪平台列表，None 时使用默认列表。
        """
        super().__init__(user_id=user_id)
        self.brand_matcher = brand_matcher or BrandMatcher()
        self.media_kit_generator = media_kit_generator or MediaKitGenerator()
        self.pricing_advisor = pricing_advisor or PricingAdvisor()
        self.commission_tracker = commission_tracker or CommissionTracker()
        self.commission_platforms = (
            list(commission_platforms)
            if commission_platforms is not None
            else list(self.DEFAULT_COMMISSION_PLATFORMS)
        )

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行变现逻辑。

        Args:
            state: 工作流状态，需含 user_id。

        Returns:
            更新后的工作流状态（写入 monetization_output 字段）。
        """
        # 浅拷贝避免修改入参（与 CreationAgent 保持一致）
        state = dict(state) if not isinstance(state, dict) else dict(state)
        errors: list[str] = list(state.get("errors", []) or [])

        user_id = str(state.get("user_id", self.user_id or ""))
        if not user_id or user_id == "None":
            msg = "MonetizationAgent: state.user_id 为空，无法执行变现"
            logger.warning(msg)
            errors.append(msg)
            state["errors"] = errors
            state["monetization_output"] = {
                "brand_matches": [],
                "media_kit": {},
                "pricing_advice": [],
                "commission": [],
                "status": "failed",
            }
            return state

        # 1. 品牌匹配
        brand_matches: list[dict] = []
        try:
            brand_matches = await self.brand_matcher.match(user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("BrandMatcher.match 失败: %s", exc)
            errors.append(f"brand_matcher: {exc}")

        # 2. Media Kit 生成
        media_kit: dict = {}
        try:
            media_kit = await self.media_kit_generator.generate(user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("MediaKitGenerator.generate 失败: %s", exc)
            errors.append(f"media_kit_generator: {exc}")

        # 3. 报价建议（针对 Top-3 匹配品牌）
        pricing_advice: list[dict] = []
        try:
            top_brands = brand_matches[:3] if brand_matches else []
            for brand in top_brands:
                try:
                    advice = await self.pricing_advisor.advise(
                        user_id=user_id, brand=brand
                    )
                    pricing_advice.append(advice)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "PricingAdvisor.advise 失败 brand=%s: %s",
                        brand.get("brand_name", ""),
                        exc,
                    )
                    errors.append(
                        f"pricing_advisor[{brand.get('brand_name', '')}]: {exc}"
                    )
        except Exception as exc:  # noqa: BLE001
            logger.warning("PricingAdvisor 编排失败: %s", exc)
            errors.append(f"pricing_advisor: {exc}")

        # 4. 佣金追踪
        commission: list[dict] = []
        commission_summary: dict = {}
        try:
            commission = await self.commission_tracker.track(
                user_id=user_id, platforms=self.commission_platforms
            )
            commission_summary = await self.commission_tracker.get_total_commission(
                user_id=user_id, period="month"
            )
            # 持久化到 BrandDealRepository（若 repository 已注入）
            try:
                await self.commission_tracker.save_to_brand_deals(
                    user_id=user_id, commission_data=commission
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("save_to_brand_deals 失败: %s", exc)
                errors.append(f"save_to_brand_deals: {exc}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("CommissionTracker.track 失败: %s", exc)
            errors.append(f"commission_tracker: {exc}")

        # 5. 更新 state.monetization_output
        state["monetization_output"] = {
            "user_id": user_id,
            "brand_matches": brand_matches,
            "media_kit": media_kit,
            "pricing_advice": pricing_advice,
            "commission": commission,
            "commission_summary": commission_summary,
            "status": "completed" if not errors else "partial",
            "message": "变现建议已生成，等待博主确认商单",
        }
        state["stage"] = "monetization"
        state["current_stage"] = "monetization"
        if errors:
            state["errors"] = errors
        return state


__all__ = ["MonetizationAgent"]
