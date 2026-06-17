"""佣金追踪器。

对接各平台电商 API 拉取 GMV 与佣金数据，汇总周期内总佣金，
并将商单写入 BrandDealRepository。
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from uuid import UUID

from app.memory.repositories import BrandDealRepository

logger = logging.getLogger(__name__)


class CommissionTracker:
    """佣金追踪器。

    Phase 1 平台电商 API 为占位实现，返回模拟数据；
    后续接入真实 API 时仅需替换 _fetch_platform_commission。
    """

    # 各平台默认佣金比例
    DEFAULT_COMMISSION_RATE: dict[str, float] = {
        "douyin": 0.10,
        "xiaohongshu": 0.08,
        "wechat": 0.05,
        "bilibili": 0.06,
        "weibo": 0.05,
    }

    def __init__(
        self,
        repository: Optional[BrandDealRepository] = None,
        platform_clients: Optional[dict[str, Any]] = None,
    ) -> None:
        """初始化佣金追踪器。

        Args:
            repository: BrandDealRepository 实例，用于持久化商单。
            platform_clients: 各平台电商 API 客户端字典 {platform: client}。
                None 时使用占位 mock 数据。
        """
        self.repository = repository
        self.platform_clients = platform_clients or {}

    async def track(
        self,
        user_id: str,
        platforms: list[str],
    ) -> list[dict]:
        """对接各平台电商 API 拉取 GMV 与佣金。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            platforms: 需追踪的平台列表。

        Returns:
            [{"platform": str, "product": str, "gmv": float,
              "commission": float, "orders": int}]
        """
        results: list[dict] = []
        for platform in platforms:
            try:
                platform_data = await self._fetch_platform_commission(
                    user_id=user_id, platform=platform
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "拉取平台 %s 佣金失败 user_id=%s: %s", platform, user_id, exc
                )
                platform_data = []
            results.extend(platform_data)
        return results

    async def get_total_commission(
        self,
        user_id: str,
        period: str = "month",
    ) -> dict:
        """汇总周期内总佣金。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            period: 周期，"day" / "week" / "month" / "year"。

        Returns:
            {
                "user_id": str,
                "period": str,
                "total_gmv": float,
                "total_commission": float,
                "total_orders": int,
                "platform_breakdown": {platform: {...}},
            }
        """
        # 默认追踪所有支持的平台
        platforms = list(self.DEFAULT_COMMISSION_RATE.keys())
        commission_data = await self.track(user_id, platforms)

        total_gmv = 0.0
        total_commission = 0.0
        total_orders = 0
        platform_breakdown: dict[str, dict[str, float]] = {}

        for item in commission_data:
            platform = item.get("platform", "unknown")
            gmv = float(item.get("gmv", 0.0) or 0.0)
            commission = float(item.get("commission", 0.0) or 0.0)
            orders = int(item.get("orders", 0) or 0)

            total_gmv += gmv
            total_commission += commission
            total_orders += orders

            bucket = platform_breakdown.setdefault(
                platform, {"gmv": 0.0, "commission": 0.0, "orders": 0}
            )
            bucket["gmv"] += gmv
            bucket["commission"] += commission
            bucket["orders"] += orders

        return {
            "user_id": user_id,
            "period": period,
            "total_gmv": round(total_gmv, 2),
            "total_commission": round(total_commission, 2),
            "total_orders": total_orders,
            "platform_breakdown": platform_breakdown,
            "recorded_at": datetime.utcnow().isoformat(),
        }

    async def save_to_brand_deals(
        self,
        user_id: str,
        commission_data: list[dict],
    ) -> list[dict]:
        """将佣金数据写入 BrandDealRepository。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            commission_data: track 返回的佣金数据列表。

        Returns:
            已写入的商单列表（含 brand_name / deal_type / price）。
        """
        if self.repository is None:
            logger.debug("CommissionTracker.repository 为空，跳过持久化")
            return []

        try:
            uid = UUID(str(user_id))
        except (ValueError, AttributeError, TypeError):
            logger.warning("invalid user_id %r，跳过持久化", user_id)
            return []

        saved: list[dict] = []
        for item in commission_data:
            platform = item.get("platform", "unknown")
            product = item.get("product", "")
            commission = int(round(float(item.get("commission", 0.0) or 0.0)))
            brand_name = product or f"{platform}_电商带货"
            deal_type = "affiliate"
            try:
                await self.repository.create(
                    user_id=uid,
                    brand_name=brand_name,
                    deal_type=deal_type,
                    price=commission,
                    status="completed",
                )
                saved.append(
                    {
                        "brand_name": brand_name,
                        "deal_type": deal_type,
                        "price": commission,
                        "platform": platform,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("写入 BrandDeal 失败 %s: %s", brand_name, exc)
        return saved

    # ------------------------------------------------------------------
    # 内部：平台 API 调用
    # ------------------------------------------------------------------
    async def _fetch_platform_commission(
        self,
        user_id: str,
        platform: str,
    ) -> list[dict]:
        """对接单个平台电商 API 拉取佣金数据。

        优先使用注入的 platform_clients；未注入时返回占位模拟数据。

        Args:
            user_id: 博主 ID。
            platform: 平台名称。

        Returns:
            佣金数据列表。
        """
        client = self.platform_clients.get(platform)
        if client is not None:
            # 约定 client 提供 async fetch_commission(user_id) -> list[dict]
            fetch = getattr(client, "fetch_commission", None)
            if fetch is None:
                logger.warning("platform client %s 未实现 fetch_commission", platform)
                return []
            return await fetch(user_id)

        # 占位模拟数据
        rate = self.DEFAULT_COMMISSION_RATE.get(platform, 0.05)
        mock_gmv = 10000.0
        mock_orders = 50
        return [
            {
                "platform": platform,
                "product": f"{platform}_热门商品A",
                "gmv": mock_gmv,
                "commission": round(mock_gmv * rate, 2),
                "orders": mock_orders,
            },
            {
                "platform": platform,
                "product": f"{platform}_热门商品B",
                "gmv": mock_gmv * 0.5,
                "commission": round(mock_gmv * 0.5 * rate, 2),
                "orders": mock_orders // 2,
            },
        ]


__all__ = ["CommissionTracker"]
