"""数据采集器：定时拉取各平台内容指标。

负责：
- 遍历平台调用适配器 get_post_status 获取最新数据
- 按时间窗口采集历史快照
- 将采集结果写入 ContentMetricRepository
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.memory.repositories import ContentMetricRepository
from app.platforms.registry import PlatformRegistry

logger = logging.getLogger(__name__)


class DataCollector:
    """平台数据采集器。"""

    def __init__(
        self,
        repository: Optional[ContentMetricRepository] = None,
        registry: type = PlatformRegistry,
    ) -> None:
        """初始化采集器。

        Args:
            repository: 内容指标仓储。None 时仅采集不持久化。
            registry: 平台注册表（类）。
        """
        self.repository = repository
        self.registry = registry

    async def collect(
        self,
        user_id: str,
        platforms: list[str],
        post_ids: Optional[dict[str, list[str]]] = None,
    ) -> list[dict]:
        """采集各平台最新数据。

        Args:
            user_id: 博主 ID。
            platforms: 平台名称列表（如 ["douyin", "bilibili"]）。
            post_ids: 可选的平台 -> post_id 列表映射。未提供时尝试从仓储查询。

        Returns:
            指标字典列表：
            [{"platform": str, "post_id": str, "views": int, "likes": int,
              "comments": int, "shares": int, "retention_rate": float,
              "fan_growth": int, "recorded_at": datetime}]
        """
        results: list[dict] = []
        for platform in platforms:
            adapter = self.registry.get(platform)
            if adapter is None:
                logger.warning("collect: 平台 %s 未注册，跳过", platform)
                continue

            target_ids: list[str] = []
            if post_ids is not None:
                target_ids = post_ids.get(platform, [])
            elif self.repository is not None:
                target_ids = await self._list_post_ids(user_id, platform)

            for post_id in target_ids:
                metric = await self._collect_one(adapter, platform, post_id)
                if metric is not None:
                    results.append(metric)
        return results

    async def collect_by_timeframe(
        self,
        user_id: str,
        hours: int,
        platforms: Optional[list[str]] = None,
    ) -> list[dict]:
        """采集最近 N 小时内的数据快照。

        Args:
            user_id: 博主 ID。
            hours: 时间窗口（小时）。
            platforms: 平台列表。None 时使用注册表全部平台。

        Returns:
            指标字典列表。
        """
        if platforms is None:
            platforms = self.registry.list_platforms()

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        all_metrics = await self.collect(user_id, platforms)

        filtered: list[dict] = []
        for metric in all_metrics:
            recorded = metric.get("recorded_at")
            if recorded is None:
                continue
            if _to_utc(recorded) >= cutoff:
                filtered.append(metric)
        return filtered

    async def save_metrics(self, task_id: str, metrics: dict) -> None:
        """将采集结果写入 ContentMetricRepository。

        Args:
            task_id: 关联任务 ID。
            metrics: 单条采集指标。
        """
        if self.repository is None:
            logger.warning("save_metrics: 未配置 repository，跳过持久化")
            return
        try:
            await self.repository.create(
                task_id=task_id,
                platform=metrics.get("platform", "unknown"),
                content_url=metrics.get("content_url", ""),
                views=int(metrics.get("views", 0)),
                likes=int(metrics.get("likes", 0)),
                comments=int(metrics.get("comments", 0)),
                shares=int(metrics.get("shares", 0)),
                retention_rate=float(metrics.get("retention_rate", 0.0)),
                fan_growth=int(metrics.get("fan_growth", 0)),
                is_viral=bool(metrics.get("is_viral", False)),
                recorded_at=metrics.get("recorded_at"),
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("save_metrics 写入失败 task_id=%s: %s", task_id, exc)

    async def _collect_one(
        self,
        adapter,
        platform: str,
        post_id: str,
    ) -> Optional[dict]:
        """调用单个适配器采集单条指标。"""
        try:
            status = await adapter.get_post_status(post_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "collect: 平台 %s post_id=%s 采集失败: %s", platform, post_id, exc
            )
            return None

        raw = status.get("raw", {}) if isinstance(status, dict) else {}
        return {
            "platform": platform,
            "post_id": str(post_id),
            "views": int(raw.get("views", status.get("views", 0) or 0)),
            "likes": int(raw.get("likes", status.get("likes", 0) or 0)),
            "comments": int(raw.get("comments", status.get("comments", 0) or 0)),
            "shares": int(raw.get("shares", status.get("shares", 0) or 0)),
            "retention_rate": float(
                raw.get("retention_rate", status.get("retention_rate", 0.0) or 0.0)
            ),
            "fan_growth": int(
                raw.get("fan_growth", status.get("fan_growth", 0) or 0)
            ),
            "recorded_at": datetime.now(timezone.utc),
        }

    async def _list_post_ids(self, user_id: str, platform: str) -> list[str]:
        """从仓储查询用户在某平台的近期 post_id 列表。"""
        if self.repository is None:
            return []
        try:
            metrics = await self.repository.get_by_user_range(user_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("_list_post_ids 查询失败: %s", exc)
            return []
        seen: list[str] = []
        for metric in metrics:
            if getattr(metric, "platform", None) != platform:
                continue
            content_url = getattr(metric, "content_url", "") or ""
            post_id = content_url or str(getattr(metric, "id", ""))
            if post_id and post_id not in seen:
                seen.append(post_id)
        return seen


def _to_utc(dt: datetime) -> datetime:
    """将 datetime 归一化为带时区的 UTC 时间。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


__all__ = ["DataCollector"]
