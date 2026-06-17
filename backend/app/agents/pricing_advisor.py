"""报价建议器。

基于博主粉丝量 × 平均互动率 × 品类基准 CPM 计算建议报价区间，
为商单谈判提供数据参考。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from app.memory.repositories import ContentMetricRepository, FanProfileRepository

logger = logging.getLogger(__name__)


class PricingAdvisor:
    """报价建议器。

    报价公式：
        base_price = follower_count * engagement_rate * category_cpm / 1000
        suggested_price_min = base_price * 0.8
        suggested_price_max = base_price * 1.2
    """

    # 品类基准 CPM（元 / 千次曝光）
    CATEGORY_CPM: dict[str, float] = {
        "美食": 50.0,
        "美妆": 80.0,
        "知识": 60.0,
        "vlog": 40.0,
        "科技": 70.0,
    }

    # 默认品类 CPM（未匹配时使用）
    DEFAULT_CPM: float = 50.0

    def __init__(
        self,
        content_repo: Optional[ContentMetricRepository] = None,
        fan_repo: Optional[FanProfileRepository] = None,
    ) -> None:
        """初始化报价建议器。

        Args:
            content_repo: 内容指标 Repository。
            fan_repo: 粉丝画像 Repository。
        """
        self.content_repo = content_repo
        self.fan_repo = fan_repo

    async def advise(self, user_id: str, brand: dict) -> dict:
        """给出报价建议。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            brand: 品牌字典，应包含 brand_name 与可选 category / deal_type。

        Returns:
            {
                "brand_name": str,
                "suggested_price_min": int,
                "suggested_price_max": int,
                "reasoning": str,
                "market_reference": str,
            }
        """
        brand_name = brand.get("brand_name", "")
        category = brand.get("category", "")
        deal_type = brand.get("deal_type", "sponsorship")

        metrics = await self.get_blogger_metrics(user_id)
        follower_count = int(metrics.get("follower_count", 0) or 0)
        engagement_rate = float(metrics.get("avg_engagement_rate", 0.0) or 0.0)

        category_cpm = self._resolve_category_cpm(category)
        price_min, price_max = self._calc_price(
            follower_count=follower_count,
            engagement_rate=engagement_rate,
            category_cpm=category_cpm,
        )

        reasoning = (
            f"基于粉丝量 {follower_count}、平均互动率 {engagement_rate:.2f}%、"
            f"品类 {category or '默认'} CPM {category_cpm:.0f} 元/千次计算，"
            f"建议报价区间 {price_min} ~ {price_max} 元（deal_type={deal_type}）。"
        )
        market_reference = (
            f"市场参考：{category or '默认'} 品类 CPM {category_cpm:.0f} 元/千次，"
            f"互动率行业基准 3%~5%。"
        )

        return {
            "brand_name": brand_name,
            "suggested_price_min": int(price_min),
            "suggested_price_max": int(price_max),
            "reasoning": reasoning,
            "market_reference": market_reference,
        }

    def _calc_price(
        self,
        follower_count: int,
        engagement_rate: float,
        category_cpm: float,
    ) -> tuple[int, int]:
        """计算建议报价区间。

        Args:
            follower_count: 粉丝量。
            engagement_rate: 平均互动率（百分比，如 5.0 表示 5%）。
            category_cpm: 品类基准 CPM。

        Returns:
            (suggested_price_min, suggested_price_max) 整数元组。
        """
        # engagement_rate 以百分比传入，归一化为小数
        rate = max(float(engagement_rate), 0.0) / 100.0
        followers = max(int(follower_count), 0)
        cpm = max(float(category_cpm), 0.0)

        # 基础报价 = 粉丝量 × 互动率 × CPM / 1000
        base_price = followers * rate * cpm / 1000.0
        # 兜底：当粉丝量或互动率极小时，给一个保底报价
        if base_price <= 0:
            base_price = cpm

        price_min = int(round(base_price * 0.8))
        price_max = int(round(base_price * 1.2))
        if price_max < price_min:
            price_max = price_min
        return price_min, price_max

    async def get_blogger_metrics(self, user_id: str) -> dict:
        """获取博主关键指标。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。

        Returns:
            {
                "follower_count": int,
                "avg_engagement_rate": float,
                "viral_count": int,
            }
        """
        try:
            uid = UUID(str(user_id))
        except (ValueError, AttributeError, TypeError):
            logger.warning("invalid user_id %r，返回空指标", user_id)
            return {"follower_count": 0, "avg_engagement_rate": 0.0, "viral_count": 0}

        follower_count = 0
        avg_engagement_rate = 0.0
        viral_count = 0

        if self.content_repo is not None:
            try:
                metrics = await self.content_repo.get_by_user_range(uid, limit=500)
            except Exception as exc:  # noqa: BLE001
                logger.warning("读取 ContentMetric 失败: %s", exc)
                metrics = []

            if metrics:
                total_views = sum(getattr(m, "views", 0) or 0 for m in metrics)
                total_likes = sum(getattr(m, "likes", 0) or 0 for m in metrics)
                total_comments = sum(getattr(m, "comments", 0) or 0 for m in metrics)
                total_shares = sum(getattr(m, "shares", 0) or 0 for m in metrics)
                follower_count = sum(getattr(m, "fan_growth", 0) or 0 for m in metrics)
                viral_count = sum(1 for m in metrics if getattr(m, "is_viral", False))
                if total_views > 0:
                    avg_engagement_rate = (
                        (total_likes + total_comments + total_shares)
                        / total_views
                        * 100.0
                    )

        # 粉丝数兜底：使用 fan_repo 的样本数
        if follower_count <= 0 and self.fan_repo is not None:
            try:
                fans = await self.fan_repo.get_by_user(uid, limit=500)
                if fans:
                    follower_count = len(fans)
            except Exception as exc:  # noqa: BLE001
                logger.warning("读取粉丝画像失败: %s", exc)

        return {
            "follower_count": int(follower_count),
            "avg_engagement_rate": round(float(avg_engagement_rate), 4),
            "viral_count": int(viral_count),
        }

    def _resolve_category_cpm(self, category: str) -> float:
        """根据品类名解析 CPM，未匹配时返回默认 CPM。"""
        if not category:
            return self.DEFAULT_CPM
        if category in self.CATEGORY_CPM:
            return self.CATEGORY_CPM[category]
        # 模糊匹配（包含关系）
        for key, cpm in self.CATEGORY_CPM.items():
            if key in category or category in key:
                return cpm
        return self.DEFAULT_CPM


__all__ = ["PricingAdvisor"]
