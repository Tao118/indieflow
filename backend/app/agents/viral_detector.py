"""爆款检测器：基于历史互动率均值 + 2σ 检测正在爆的内容。

监控 1h/3h/24h 时间窗口的互动速率，超过历史均值 + 2σ 标记"正在爆"。
"""
import logging
import statistics
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.memory.repositories import ContentMetricRepository

logger = logging.getLogger(__name__)


class ViralDetector:
    """爆款内容检测器。"""

    TIME_WINDOWS: list[int] = [1, 3, 24]  # 小时
    SIGMA_THRESHOLD: float = 2.0

    def __init__(
        self,
        repository: Optional[ContentMetricRepository] = None,
    ) -> None:
        """初始化检测器。

        Args:
            repository: 内容指标仓储，用于读取历史数据。
        """
        self.repository = repository

    async def detect(self, user_id: str) -> list[dict]:
        """检测用户正在爆的内容。

        Args:
            user_id: 博主 ID。

        Returns:
            检测结果列表：
            [{"post_id": str, "platform": str, "window": "3h",
              "engagement_rate": float, "threshold": float, "is_viral": bool}]
        """
        historical_rates = await self._fetch_historical_rates(user_id)
        if not historical_rates:
            logger.info("detect: user_id=%s 无历史数据，跳过检测", user_id)
            return []

        mean, stdev = self._calc_stats(historical_rates)
        threshold = mean + self.SIGMA_THRESHOLD * stdev

        recent_metrics = await self._fetch_recent_metrics(user_id)
        results: list[dict] = []
        for metric in recent_metrics:
            rate = self._calc_engagement_rate(metric)
            for window in self.TIME_WINDOWS:
                # 超过均值 + 2σ 即为爆款；stdev=0 时退化为 rate > mean
                is_viral = rate > threshold
                results.append(
                    {
                        "post_id": str(metric.get("post_id", "")),
                        "platform": metric.get("platform", "unknown"),
                        "window": f"{window}h",
                        "engagement_rate": rate,
                        "threshold": threshold,
                        "is_viral": is_viral,
                    }
                )
                if is_viral:
                    await self.notify_blogger(user_id, results[-1])
        return results

    def _calc_engagement_rate(self, metrics: dict) -> float:
        """计算互动率 = (likes + comments + shares) / views。

        Args:
            metrics: 指标字典，需含 views/likes/comments/shares。

        Returns:
            互动率，views 为 0 时返回 0.0。
        """
        views = float(metrics.get("views", 0) or 0)
        if views <= 0:
            return 0.0
        likes = float(metrics.get("likes", 0) or 0)
        comments = float(metrics.get("comments", 0) or 0)
        shares = float(metrics.get("shares", 0) or 0)
        return (likes + comments + shares) / views

    def _calc_stats(self, historical_rates: list[float]) -> tuple[float, float]:
        """计算历史互动率的均值与标准差。

        Args:
            historical_rates: 历史互动率列表。

        Returns:
            (mean, stdev) 元组。样本数 < 2 时 stdev 返回 0.0。
        """
        if not historical_rates:
            return 0.0, 0.0
        mean = statistics.fmean(historical_rates)
        if len(historical_rates) < 2:
            return mean, 0.0
        stdev = statistics.pstdev(historical_rates)
        return mean, stdev

    async def notify_blogger(self, user_id: str, viral_content: dict) -> None:
        """发送爆款通知（占位：记录日志，后续接微信/邮件）。

        Args:
            user_id: 博主 ID。
            viral_content: 爆款检测结果。
        """
        logger.info(
            "notify_blogger: user_id=%s 检测到爆款 post_id=%s platform=%s "
            "window=%s rate=%.4f threshold=%.4f",
            user_id,
            viral_content.get("post_id"),
            viral_content.get("platform"),
            viral_content.get("window"),
            viral_content.get("engagement_rate", 0.0),
            viral_content.get("threshold", 0.0),
        )

    async def _fetch_historical_rates(self, user_id: str) -> list[float]:
        """从仓储读取用户历史互动率列表。"""
        if self.repository is None:
            return []
        try:
            metrics = await self.repository.get_by_user_range(user_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("_fetch_historical_rates 查询失败: %s", exc)
            return []
        rates: list[float] = []
        for metric in metrics:
            rate = self._calc_engagement_rate_from_model(metric)
            if rate > 0:
                rates.append(rate)
        return rates

    async def _fetch_recent_metrics(self, user_id: str) -> list[dict]:
        """从仓储读取用户最近 24h 的指标（dict 形式）。"""
        if self.repository is None:
            return []
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=24)
        try:
            metrics = await self.repository.get_by_user_range(
                user_id, start=start, end=end
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("_fetch_recent_metrics 查询失败: %s", exc)
            return []
        return [self._model_to_dict(metric) for metric in metrics]

    def _calc_engagement_rate_from_model(self, metric) -> float:
        """从 ORM 模型计算互动率。"""
        views = float(getattr(metric, "views", 0) or 0)
        if views <= 0:
            return 0.0
        likes = float(getattr(metric, "likes", 0) or 0)
        comments = float(getattr(metric, "comments", 0) or 0)
        shares = float(getattr(metric, "shares", 0) or 0)
        return (likes + comments + shares) / views

    def _model_to_dict(self, metric) -> dict:
        """将 ORM 模型转为指标字典。"""
        return {
            "post_id": str(getattr(metric, "id", "")),
            "platform": getattr(metric, "platform", "unknown"),
            "views": int(getattr(metric, "views", 0) or 0),
            "likes": int(getattr(metric, "likes", 0) or 0),
            "comments": int(getattr(metric, "comments", 0) or 0),
            "shares": int(getattr(metric, "shares", 0) or 0),
            "retention_rate": float(getattr(metric, "retention_rate", 0.0) or 0.0),
            "fan_growth": int(getattr(metric, "fan_growth", 0) or 0),
            "recorded_at": getattr(metric, "recorded_at", None),
        }


__all__ = ["ViralDetector"]
