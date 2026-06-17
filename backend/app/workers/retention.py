"""数据留存策略。

按《个人信息保护法》要求实现留存期限管理：
- cleanup_expired: 按留存期限物理删除过期数据
- archive_old_data: 归档旧数据（标记为 archived，不删除）

留存期限（天）：
- content_metrics: 365
- fan_profiles: 730
- comments: 180
- logs: 90
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.models import ContentMetric, FanProfile

logger = logging.getLogger(__name__)


class RetentionPolicy:
    """数据留存策略：按期限清理或归档过期数据。"""

    RETENTION_DAYS: dict[str, int] = {
        "content_metrics": 365,
        "fan_profiles": 730,
        "comments": 180,
        "logs": 90,
    }

    def __init__(self, session: Optional[AsyncSession] = None) -> None:
        """初始化留存策略。

        Args:
            session: 可选的数据库 Session。未提供时按需创建（便于 Celery 任务调用）。
        """
        self._session = session
        self._owns_session = session is None

    async def _get_session(self) -> AsyncSession:
        """获取数据库 Session，未注入时从工厂创建。"""
        if self._session is not None:
            return self._session
        from app.database import async_session_factory

        self._session = async_session_factory()
        return self._session

    async def cleanup_expired(self) -> dict:
        """按留存期限清理过期数据。

        Returns:
            {"deleted": {table_name: deleted_count, ...}}
        """
        now = datetime.utcnow()
        deleted: dict[str, int] = {key: 0 for key in self.RETENTION_DAYS}

        session = await self._get_session()
        try:
            # content_metrics: 按 recorded_at 清理
            cutoff = now - timedelta(days=self.RETENTION_DAYS["content_metrics"])
            result = await session.execute(
                delete(ContentMetric).where(ContentMetric.recorded_at < cutoff)
            )
            deleted["content_metrics"] = int(result.rowcount or 0)

            # fan_profiles: 按 last_active 清理
            cutoff = now - timedelta(days=self.RETENTION_DAYS["fan_profiles"])
            result = await session.execute(
                delete(FanProfile).where(FanProfile.last_active < cutoff)
            )
            deleted["fan_profiles"] = int(result.rowcount or 0)

            # comments / logs: 当前无对应 ORM 表，记 0
            deleted["comments"] = 0
            deleted["logs"] = 0

            if self._owns_session:
                await session.commit()
            logger.info("留存清理完成: %s", deleted)
        except Exception:
            if self._owns_session:
                await session.rollback()
            logger.exception("留存清理失败")
            raise
        finally:
            if self._owns_session and session is not None:
                await session.close()
                self._session = None

        return {"deleted": deleted}

    async def archive_old_data(self, days: int) -> dict:
        """归档旧数据（标记为 archived，不删除）。

        当前 ORM 模型无 archived 字段，此处统计待归档数量并返回。
        后续可通过给表增加 archived 布尔字段实现物理归档。

        Args:
            days: 归档 N 天前的数据。

        Returns:
            {"archived": {table_name: count, ...}, "days": days}
        """
        now = datetime.utcnow()
        cutoff = now - timedelta(days=days)
        archived: dict[str, int] = {key: 0 for key in self.RETENTION_DAYS}

        session = await self._get_session()
        try:
            result = await session.execute(
                select(func.count()).select_from(ContentMetric).where(
                    ContentMetric.recorded_at < cutoff
                )
            )
            archived["content_metrics"] = int(result.scalar() or 0)

            result = await session.execute(
                select(func.count()).select_from(FanProfile).where(
                    FanProfile.last_active < cutoff
                )
            )
            archived["fan_profiles"] = int(result.scalar() or 0)

            archived["comments"] = 0
            archived["logs"] = 0

            if self._owns_session:
                await session.commit()
            logger.info("归档统计完成 days=%s: %s", days, archived)
        except Exception:
            if self._owns_session:
                await session.rollback()
            logger.exception("归档统计失败")
            raise
        finally:
            if self._owns_session and session is not None:
                await session.close()
                self._session = None

        return {"archived": archived, "days": days}
