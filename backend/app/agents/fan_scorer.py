"""铁粉亲密度评分：基于评论频率/互动强度/关注时长计算粉丝亲密度。

FanScorer 从 FanProfileRepository 获取粉丝画像数据，计算 0-1 的亲密度分数：
- 评论频率（40%）：评论数 / 活跃天数
- 互动强度（30%）：平均每篇内容评论数
- 关注时长（30%）：关注天数

亲密度 ≥ 阈值的粉丝标记为铁粉，互动 Agent 优先互动。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

logger = logging.getLogger(__name__)


class FanScorer:
    """铁粉亲密度评分器。

    亲密度 = 评论频率(40%) + 互动强度(30%) + 关注时长(30%)，归一化到 0-1。
    """

    # 权重配置
    WEIGHT_COMMENT_FREQUENCY: float = 0.4
    WEIGHT_INTERACTION_INTENSITY: float = 0.3
    WEIGHT_FOLLOW_LOYALTY: float = 0.3

    # 铁粉阈值（默认）
    DEFAULT_FAN_THRESHOLD: float = 0.7

    # 评分归一化参考值
    MAX_COMMENTS_PER_DAY: float = 2.0  # 每天评论 2 条即满分
    MAX_AVG_COMMENTS_PER_POST: float = 1.0  # 每篇内容平均评论 1 条即满分
    MAX_FOLLOW_DURATION_DAYS: int = 365  # 关注 1 年即满分

    def __init__(self, repository: Optional[Any] = None) -> None:
        """初始化铁粉评分器。

        Args:
            repository: FanProfileRepository 实例。None 时 score 返回 0.0。
        """
        self.repository = repository

    async def score(self, user_id: str, fan_id: str) -> float:
        """计算单个粉丝的亲密度分数。

        从 FanProfileRepository 获取粉丝数据，计算亲密度。
        repository 不可用或粉丝不存在时返回 0.0。

        Args:
            user_id: 博主 ID。
            fan_id: 粉丝 ID（fan_id_hash）。

        Returns:
            0-1 的亲密度分数。
        """
        if self.repository is None:
            logger.debug("FanProfileRepository 未注入，返回 0.0")
            return 0.0

        try:
            uid = self._to_uuid(user_id)
        except (ValueError, TypeError) as exc:
            logger.warning("user_id 转 UUID 失败: %s", exc)
            return 0.0

        # 获取博主所有粉丝画像，找到目标粉丝
        try:
            fans = await self.repository.get_by_user(uid, limit=1000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("获取粉丝画像失败 user_id=%s: %s", user_id, exc)
            return 0.0

        target_fan = None
        for fan in fans:
            if getattr(fan, "fan_id_hash", "") == fan_id:
                target_fan = fan
                break

        if target_fan is None:
            logger.debug("未找到粉丝 fan_id=%s", fan_id)
            return 0.0

        comment_count = int(getattr(target_fan, "comment_count", 0) or 0)
        follow_duration_days = int(getattr(target_fan, "follow_duration_days", 0) or 0)
        interaction_score = float(getattr(target_fan, "interaction_score", 0.0) or 0.0)

        # 活跃天数：用 follow_duration_days 近似（至少 1 天避免除零）
        days_active = max(follow_duration_days, 1)

        # 平均每篇内容评论数：用 interaction_score 近似（已存的互动强度）
        avg_comments_per_post = interaction_score

        return self._combine_score(
            comment_count=comment_count,
            days_active=days_active,
            avg_comments_per_post=avg_comments_per_post,
            follow_duration_days=follow_duration_days,
        )

    def _calc_comment_frequency(self, comment_count: int, days_active: int) -> float:
        """计算评论频率分（0-1）。

        评论数 / 活跃天数，归一化到 MAX_COMMENTS_PER_DAY。

        Args:
            comment_count: 评论总数。
            days_active: 活跃天数。

        Returns:
            0-1 的评论频率分。
        """
        if days_active <= 0:
            days_active = 1
        freq = comment_count / days_active
        if self.MAX_COMMENTS_PER_DAY <= 0:
            return 0.0
        score = freq / self.MAX_COMMENTS_PER_DAY
        return max(0.0, min(1.0, score))

    def _calc_interaction_intensity(self, avg_comments_per_post: float) -> float:
        """计算互动强度分（0-1）。

        平均每篇内容评论数，归一化到 MAX_AVG_COMMENTS_PER_POST。

        Args:
            avg_comments_per_post: 平均每篇内容评论数。

        Returns:
            0-1 的互动强度分。
        """
        try:
            avg = float(avg_comments_per_post)
        except (TypeError, ValueError):
            avg = 0.0
        if self.MAX_AVG_COMMENTS_PER_POST <= 0:
            return 0.0
        score = avg / self.MAX_AVG_COMMENTS_PER_POST
        return max(0.0, min(1.0, score))

    def _calc_follow_loyalty(self, follow_duration_days: int) -> float:
        """计算关注时长分（0-1）。

        关注天数归一化到 MAX_FOLLOW_DURATION_DAYS。

        Args:
            follow_duration_days: 关注天数。

        Returns:
            0-1 的关注时长分。
        """
        try:
            days = int(follow_duration_days)
        except (TypeError, ValueError):
            days = 0
        if self.MAX_FOLLOW_DURATION_DAYS <= 0:
            return 0.0
        score = days / self.MAX_FOLLOW_DURATION_DAYS
        return max(0.0, min(1.0, score))

    def _combine_score(
        self,
        comment_count: int,
        days_active: int,
        avg_comments_per_post: float,
        follow_duration_days: int,
    ) -> float:
        """综合三项分数计算亲密度。

        Args:
            comment_count: 评论总数。
            days_active: 活跃天数。
            avg_comments_per_post: 平均每篇内容评论数。
            follow_duration_days: 关注天数。

        Returns:
            0-1 的亲密度分数。
        """
        freq_score = self._calc_comment_frequency(comment_count, days_active)
        intensity_score = self._calc_interaction_intensity(avg_comments_per_post)
        loyalty_score = self._calc_follow_loyalty(follow_duration_days)

        total = (
            self.WEIGHT_COMMENT_FREQUENCY * freq_score
            + self.WEIGHT_INTERACTION_INTENSITY * intensity_score
            + self.WEIGHT_FOLLOW_LOYALTY * loyalty_score
        )
        return max(0.0, min(1.0, total))

    async def get_top_fans(
        self,
        user_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """返回亲密度最高的粉丝列表。

        Args:
            user_id: 博主 ID。
            limit: 返回数量上限。

        Returns:
            粉丝列表，每项含 fan_id_hash / score / comment_count /
            follow_duration_days，按亲密度降序。
        """
        if self.repository is None:
            logger.debug("FanProfileRepository 未注入，返回空列表")
            return []

        try:
            uid = self._to_uuid(user_id)
        except (ValueError, TypeError) as exc:
            logger.warning("user_id 转 UUID 失败: %s", exc)
            return []

        try:
            fans = await self.repository.get_by_user(uid, limit=1000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("获取粉丝画像失败 user_id=%s: %s", user_id, exc)
            return []

        scored: list[dict[str, Any]] = []
        for fan in fans:
            comment_count = int(getattr(fan, "comment_count", 0) or 0)
            follow_duration_days = int(getattr(fan, "follow_duration_days", 0) or 0)
            interaction_score = float(getattr(fan, "interaction_score", 0.0) or 0.0)
            days_active = max(follow_duration_days, 1)

            score = self._combine_score(
                comment_count=comment_count,
                days_active=days_active,
                avg_comments_per_post=interaction_score,
                follow_duration_days=follow_duration_days,
            )
            scored.append(
                {
                    "fan_id_hash": getattr(fan, "fan_id_hash", ""),
                    "score": round(score, 4),
                    "comment_count": comment_count,
                    "follow_duration_days": follow_duration_days,
                    "interaction_score": interaction_score,
                }
            )

        # 按分数降序
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    async def should_priority_interact(
        self,
        fan_id: str,
        threshold: float = DEFAULT_FAN_THRESHOLD,
        user_id: str = "",
    ) -> bool:
        """判断粉丝是否为铁粉（应优先互动）。

        Args:
            fan_id: 粉丝 ID（fan_id_hash）。
            threshold: 铁粉阈值，默认 0.7。
            user_id: 博主 ID（用于查询粉丝画像）。

        Returns:
            True 表示铁粉应优先互动；False 表示普通粉丝。
            repository 不可用或粉丝不存在时返回 False。
        """
        if not user_id:
            logger.debug("user_id 为空，无法判断铁粉")
            return False
        try:
            score = await self.score(user_id, fan_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("铁粉评分失败 fan_id=%s: %s", fan_id, exc)
            return False
        return score >= threshold

    @staticmethod
    def _to_uuid(user_id: Any) -> UUID:
        """将 user_id 转为 UUID。"""
        if isinstance(user_id, UUID):
            return user_id
        return UUID(str(user_id))


__all__ = ["FanScorer"]
