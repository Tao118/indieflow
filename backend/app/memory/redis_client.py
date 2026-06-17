"""Redis 客户端封装。

实现 RedisCache：粉丝互动热度、平台热点、工作流状态缓存。
连接失败时优雅降级，所有方法在未连接状态下安全返回 None/False。
"""
import json
import logging
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger(__name__)


class RedisCache:
    """Redis 异步缓存封装。

    使用 redis.asyncio 客户端，提供粉丝热度、热点、工作流状态缓存。
    连接失败时优雅降级，所有方法在未连接状态下安全返回。
    """

    def __init__(self, url: str = "") -> None:
        """初始化 Redis 客户端。

        Args:
            url: Redis 连接 URL。空字符串使用 settings.REDIS_URL。
        """
        self.url = url or settings.REDIS_URL
        self._client: Any = None
        self._connected: bool = False
        self._connect()

    def _connect(self) -> None:
        """连接 Redis，失败时优雅降级。"""
        try:
            import redis.asyncio as aioredis  # type: ignore[import-not-found]

            self._client = aioredis.from_url(
                self.url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            # 不在此处 ping（async），延迟到首次调用时验证
            self._connected = True
            logger.info("Redis 客户端已初始化 url=%s", self.url)
        except Exception as exc:  # noqa: BLE001
            self._client = None
            self._connected = False
            logger.warning("Redis 初始化失败，缓存功能将降级运行: %s", exc)

    @property
    def is_connected(self) -> bool:
        """Redis 客户端是否已初始化。"""
        return self._connected

    async def cache_fan_heat(
        self,
        user_id: Any,
        fan_id_hash: str,
        score: float,
        ttl: int = 86400,
    ) -> bool:
        """缓存粉丝互动热度。

        Args:
            user_id: 博主用户 ID。
            fan_id_hash: 粉丝 ID 哈希。
            score: 互动热度分值。
            ttl: 缓存有效期（秒），默认 86400（1 天）。

        Returns:
            是否缓存成功。
        """
        key = f"fan_heat:{user_id}:{fan_id_hash}"
        return await self._set(key, str(score), ttl)

    async def get_fan_heat(
        self,
        user_id: Any,
        fan_id_hash: str,
    ) -> Optional[float]:
        """获取粉丝互动热度。

        Args:
            user_id: 博主用户 ID。
            fan_id_hash: 粉丝 ID 哈希。

        Returns:
            热度分值，未命中或降级时返回 None。
        """
        key = f"fan_heat:{user_id}:{fan_id_hash}"
        raw = await self._get(key)
        if raw is None:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    async def cache_trending(
        self,
        platform: str,
        keywords: list,
        ttl: int = 3600,
    ) -> bool:
        """缓存平台热点关键词。

        Args:
            platform: 平台名称。
            keywords: 热点关键词列表。
            ttl: 缓存有效期（秒），默认 3600（1 小时）。

        Returns:
            是否缓存成功。
        """
        key = f"trending:{platform}"
        return await self._set(key, json.dumps(keywords, ensure_ascii=False), ttl)

    async def get_trending(self, platform: str) -> Optional[list]:
        """获取平台热点关键词。

        Args:
            platform: 平台名称。

        Returns:
            关键词列表，未命中或降级时返回 None。
        """
        key = f"trending:{platform}"
        raw = await self._get(key)
        if raw is None:
            return None
        try:
            data = json.loads(raw)
            return list(data) if isinstance(data, list) else None
        except (TypeError, ValueError):
            return None

    async def cache_workflow_state(
        self,
        workflow_id: Any,
        state_json: str,
        ttl: int = 7200,
    ) -> bool:
        """缓存工作流状态。

        Args:
            workflow_id: 工作流 ID。
            state_json: 工作流状态 JSON 字符串。
            ttl: 缓存有效期（秒），默认 7200（2 小时）。

        Returns:
            是否缓存成功。
        """
        key = f"workflow:{workflow_id}"
        return await self._set(key, state_json, ttl)

    async def get_workflow_state(self, workflow_id: Any) -> Optional[str]:
        """获取工作流状态。

        Args:
            workflow_id: 工作流 ID。

        Returns:
            工作流状态 JSON 字符串，未命中或降级时返回 None。
        """
        key = f"workflow:{workflow_id}"
        return await self._get(key)

    async def _get(self, key: str) -> Optional[str]:
        """底层 GET，降级时返回 None。"""
        if not self._connected or self._client is None:
            return None
        try:
            return await self._client.get(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis GET 失败 key=%s: %s", key, exc)
            return None

    async def _set(self, key: str, value: str, ttl: int) -> bool:
        """底层 SET，降级时返回 False。"""
        if not self._connected or self._client is None:
            return False
        try:
            await self._client.set(key, value, ex=ttl)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis SET 失败 key=%s: %s", key, exc)
            return False

    async def _delete(self, key: str) -> bool:
        """底层 DELETE，降级时返回 False。"""
        if not self._connected or self._client is None:
            return False
        try:
            await self._client.delete(key)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis DELETE 失败 key=%s: %s", key, exc)
            return False


# 向后兼容：保留 RedisClient 别名（旧代码可能引用）
class RedisClient(RedisCache):
    """已弃用：请使用 RedisCache。保留以兼容旧代码。"""

    pass


# 全局单例
redis_client = RedisCache()
