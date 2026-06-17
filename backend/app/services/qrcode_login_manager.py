"""视频号扫码登录状态管理。

管理扫码登录流程的状态：
- waiting：等待扫码
- scanned：已扫码，等待确认
- success：登录成功
- timeout：超时
- error：错误

状态存储在 Redis 中，key 格式为 ``qrcode:{session_id}``，TTL 180 秒。
cookies 在 Redis 中临时存储，路由层加密存入 Account 后应调用 cleanup 清理。
"""
from __future__ import annotations

import json
import logging
from typing import Optional
from uuid import uuid4

from app.memory.redis_client import RedisCache

logger = logging.getLogger(__name__)

# Redis key 前缀
_QRCODE_KEY_PREFIX = "qrcode"
# session TTL（秒）
_SESSION_TTL = 180


class QrCodeLoginManager:
    """视频号扫码登录状态管理器。

    通过 Redis 维护扫码登录会话状态，支持状态流转与 cookies 临时存储。
    """

    def __init__(self, redis_cache: RedisCache) -> None:
        """初始化扫码登录管理器。

        Args:
            redis_cache: Redis 缓存客户端实例。
        """
        self._redis = redis_cache

    def _key(self, session_id: str) -> str:
        """构造 Redis key。"""
        return f"{_QRCODE_KEY_PREFIX}:{session_id}"

    async def start_login(self, user_id: str) -> str:
        """启动扫码登录会话。

        生成 session_id 并在 Redis 中初始化 waiting 状态。

        Args:
            user_id: 发起登录的用户 ID。

        Returns:
            session_id（uuid4 十六进制字符串）。
        """
        session_id = uuid4().hex
        data = {"user_id": user_id, "status": "waiting"}
        await self._redis._set(
            self._key(session_id),
            json.dumps(data, ensure_ascii=False),
            _SESSION_TTL,
        )
        logger.info("qrcode login session 已创建 session_id=%s user_id=%s", session_id, user_id)
        return session_id

    async def update_status(
        self, session_id: str, status: str, cookies: Optional[dict] = None
    ) -> None:
        """更新扫码登录会话状态。

        Args:
            session_id: 会话 ID。
            status: 新状态（waiting/scanned/success/timeout/error）。
            cookies: 登录成功时的 cookies，仅 status=success 时写入。
        """
        key = self._key(session_id)
        raw = await self._redis._get(key)
        if raw is None:
            logger.warning("update_status session 不存在或已过期: %s", session_id)
            return
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("update_status session 数据损坏 session_id=%s", session_id)
            data = {}
        data["status"] = status
        if status == "success" and cookies:
            data["cookies"] = cookies
        await self._redis._set(
            key,
            json.dumps(data, ensure_ascii=False),
            _SESSION_TTL,
        )
        logger.info(
            "qrcode login session 状态已更新 session_id=%s status=%s",
            session_id,
            status,
        )

    async def get_status(self, session_id: str) -> dict:
        """查询扫码登录会话状态。

        Args:
            session_id: 会话 ID。

        Returns:
            成功时：{"status": str, "user_id": str, "cookies": dict}
            其他状态：{"status": str, "user_id": str}
            不存在：{"status": "expired"}
        """
        raw = await self._redis._get(self._key(session_id))
        if raw is None:
            return {"status": "expired"}
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("get_status session 数据损坏 session_id=%s", session_id)
            return {"status": "error", "message": "invalid session data"}
        status = data.get("status", "unknown")
        result: dict = {"status": status, "user_id": data.get("user_id")}
        if status == "success":
            result["cookies"] = data.get("cookies", {})
        return result

    async def cleanup(self, session_id: str) -> None:
        """清理扫码登录会话数据。

        路由层加密存储 cookies 后应调用此方法删除 Redis 中的临时数据。

        Args:
            session_id: 会话 ID。
        """
        key = self._key(session_id)
        client = self._redis._client
        if client is None or not self._redis.is_connected:
            logger.warning("cleanup Redis 未连接，跳过删除 session_id=%s", session_id)
            return
        try:
            await client.delete(key)
            logger.info("qrcode login session 已清理 session_id=%s", session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("cleanup 删除失败 key=%s: %s", key, exc)


__all__ = ["QrCodeLoginManager"]
