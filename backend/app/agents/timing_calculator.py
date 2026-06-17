"""最佳发布时间计算。

基于博主历史内容指标，按"平台 × 星期 × 时段"维度统计平均互动率，
找出互动率最高的时段，并返回从当前时刻起最近的最佳发布时间（ISO 格式）。

互动率 = (likes + comments + shares) / max(views, 1)
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from uuid import UUID

from app.memory.repositories import ContentMetricRepository

logger = logging.getLogger(__name__)

# isoweekday(1-7) -> 星期名称（用于 slot 命名）
WEEKDAY_NAMES = {
    1: "monday",
    2: "tuesday",
    3: "wednesday",
    4: "thursday",
    5: "friday",
    6: "saturday",
    7: "sunday",
}
# 星期名称 -> isoweekday（反向映射）
NAME_TO_WEEKDAY = {v: k for k, v in WEEKDAY_NAMES.items()}


class TimingCalculator:
    """最佳发布时间计算器。"""

    def __init__(self, repository: Optional[ContentMetricRepository] = None) -> None:
        """初始化。

        Args:
            repository: ContentMetricRepository 实例。None 时 calculate 会降级
                返回默认时间（1 小时后）。
        """
        self.repository = repository

    async def calculate(self, user_id: str, platform: str) -> str:
        """计算指定平台最佳发布时间。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            platform: 平台名称。

        Returns:
            最佳发布时间 ISO 8601 字符串。无历史数据时降级返回 1 小时后。
        """
        if self.repository is None:
            logger.warning("repository 未注入，降级返回 1 小时后")
            return (datetime.now() + timedelta(hours=1)).isoformat()

        try:
            uid = UUID(user_id) if isinstance(user_id, str) else user_id
        except (ValueError, AttributeError):
            logger.warning("invalid user_id %r，降级返回 1 小时后", user_id)
            return (datetime.now() + timedelta(hours=1)).isoformat()

        metrics = await self.repository.get_by_user_range(user_id=uid, limit=500)
        # 按平台过滤
        platform_metrics = [
            m for m in metrics if m.platform == platform
        ]
        if not platform_metrics:
            logger.info("用户 %s 在 %s 无历史数据，降级返回 1 小时后", user_id, platform)
            return (datetime.now() + timedelta(hours=1)).isoformat()

        slots = self._aggregate_by_slot(platform_metrics)
        if not slots:
            return (datetime.now() + timedelta(hours=1)).isoformat()

        weekday_name, hour = self._find_best_slot(slots)
        weekday = NAME_TO_WEEKDAY.get(weekday_name, 1)
        return self._next_occurrence(weekday, hour)

    def _aggregate_by_slot(self, metrics: list) -> dict:
        """将历史数据按星期(1-7)×时段(0-23)聚合。

        Args:
            metrics: ContentMetric 列表。

        Returns:
            {"monday_18": {"avg_engagement": 0.05, "count": 3}, ...}
        """
        buckets: dict[str, list[float]] = {}
        for m in metrics:
            recorded = getattr(m, "recorded_at", None)
            if recorded is None:
                continue
            weekday = recorded.isoweekday()  # 1=Mon, 7=Sun
            hour = recorded.hour
            name = WEEKDAY_NAMES.get(weekday)
            if name is None:
                continue
            slot_key = f"{name}_{hour}"

            views = max(getattr(m, "views", 0) or 0, 1)
            engagement = (
                getattr(m, "likes", 0)
                + getattr(m, "comments", 0)
                + getattr(m, "shares", 0)
            ) / views
            buckets.setdefault(slot_key, []).append(float(engagement))

        result: dict[str, dict] = {}
        for slot_key, engagements in buckets.items():
            avg = sum(engagements) / len(engagements) if engagements else 0.0
            result[slot_key] = {"avg_engagement": avg, "count": len(engagements)}
        return result

    def _find_best_slot(self, slots: dict) -> tuple[str, int]:
        """找出互动率最高的 slot。

        Args:
            slots: _aggregate_by_slot 的返回值。

        Returns:
            (weekday_name, hour)，如 ("monday", 18)。
            无数据时返回 ("monday", 18) 默认值。
        """
        if not slots:
            return ("monday", 18)

        best_slot: Optional[str] = None
        best_engagement = -1.0
        for slot_key, info in slots.items():
            avg = info.get("avg_engagement", 0.0) if isinstance(info, dict) else 0.0
            if avg > best_engagement:
                best_engagement = avg
                best_slot = slot_key

        if best_slot is None:
            return ("monday", 18)

        # 解析 "monday_18" -> ("monday", 18)
        parts = best_slot.rsplit("_", 1)
        if len(parts) != 2:
            return ("monday", 18)
        weekday_name, hour_str = parts
        try:
            hour = int(hour_str)
        except ValueError:
            return ("monday", 18)
        return (weekday_name, hour)

    def _next_occurrence(self, weekday: int, hour: int) -> str:
        """计算从现在起最近的该 weekday:hour 的 ISO 时间。

        Args:
            weekday: isoweekday（1=Monday, 7=Sunday）。
            hour: 小时（0-23）。

        Returns:
            ISO 8601 datetime 字符串。
        """
        now = datetime.now()
        current_weekday = now.isoweekday()
        days_ahead = weekday - current_weekday
        # 若已过该时段（同天但小时已过，或目标在过去），顺延到下周
        if days_ahead < 0 or (days_ahead == 0 and now.hour >= hour):
            days_ahead += 7
        target = (now + timedelta(days=days_ahead)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        return target.isoformat()
