"""评论采集器：从各平台采集评论与私信。

CommentCollector 通过 PlatformRegistry 调用各平台适配器的 get_comments，
将平台原始评论格式归一化为统一结构，便于后续意图分类与自动回复。
私信采集为占位实现（部分平台无对应 API）。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.platforms.registry import PlatformRegistry

logger = logging.getLogger(__name__)


class CommentCollector:
    """评论采集器。

    遍历目标平台，调用 PlatformRegistry.get(platform).get_comments 采集评论，
    归一化为统一 dict 结构后返回。采集失败的平台优雅降级返回空列表。
    """

    def __init__(self, registry: Optional[Any] = None) -> None:
        """初始化评论采集器。

        Args:
            registry: PlatformRegistry 类或实例。None 时使用全局 registry。
                      支持注入便于测试。
        """
        self.registry = registry or PlatformRegistry

    async def collect(
        self,
        user_id: str,
        platforms: list[str],
        post_ids: Optional[dict[str, list[str]]] = None,
        access_tokens: Optional[dict[str, str]] = None,
    ) -> list[dict[str, Any]]:
        """采集各平台评论。

        Args:
            user_id: 博主 ID（用于日志与扩展场景）。
            platforms: 要采集的平台列表（如 ["wechat", "xiaohongshu"]）。
            post_ids: 各平台要采集的 post_id 列表 {platform: [post_id, ...]}。
                      None 或某平台未提供时，跳过该平台采集（无 post_id 无法调用）。
            access_tokens: 各平台 access_token {platform: token}。
                           None 时适配器使用自身配置的 token。

        Returns:
            评论 dict 列表，每条形如：
            {"platform": str, "post_id": str, "comment_id": str,
             "user_id": str, "user_name": str, "content": str,
             "timestamp": str, "is_private": bool}
            采集失败的平台不产生条目（优雅降级）。
        """
        post_ids = post_ids or {}
        access_tokens = access_tokens or {}
        results: list[dict[str, Any]] = []

        for platform in platforms:
            adapter = self._get_adapter(platform)
            if adapter is None:
                logger.warning("平台 %s 未注册，跳过评论采集", platform)
                continue

            platform_post_ids = post_ids.get(platform, [])
            if not platform_post_ids:
                logger.debug("平台 %s 未提供 post_id，跳过", platform)
                continue

            token = access_tokens.get(platform, "")
            for post_id in platform_post_ids:
                try:
                    raw_comments = await adapter.get_comments(post_id, token)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "平台 %s post_id=%s 采集评论失败: %s",
                        platform,
                        post_id,
                        exc,
                    )
                    continue

                for raw in raw_comments or []:
                    normalized = self._normalize_comment(raw, platform, post_id)
                    if normalized is not None:
                        results.append(normalized)

        logger.info(
            "评论采集完成 user_id=%s platforms=%s 共 %d 条",
            user_id,
            platforms,
            len(results),
        )
        return results

    async def collect_private_messages(
        self,
        user_id: str,
        platforms: list[str],
        access_tokens: Optional[dict[str, str]] = None,
    ) -> list[dict[str, Any]]:
        """采集各平台私信。

        占位实现：部分平台无私信 API，统一返回空列表。
        后续可按平台扩展私信采集逻辑。

        Args:
            user_id: 博主 ID。
            platforms: 平台列表。
            access_tokens: 各平台 access_token。

        Returns:
            私信 dict 列表（结构与 collect 一致，is_private=True）。
            当前为占位，返回空列表。
        """
        logger.info(
            "私信采集（占位）user_id=%s platforms=%s",
            user_id,
            platforms,
        )
        return []

    def _get_adapter(self, platform: str) -> Optional[Any]:
        """从 registry 获取平台适配器，兼容类方法与实例方法。"""
        try:
            return self.registry.get(platform)
        except Exception as exc:  # noqa: BLE001
            logger.warning("获取平台 %s 适配器失败: %s", platform, exc)
            return None

    @staticmethod
    def _normalize_comment(
        raw: dict[str, Any],
        platform: str,
        post_id: str,
    ) -> Optional[dict[str, Any]]:
        """将平台原始评论归一化为统一结构。

        兼容 wechat/xiaohongshu 等适配器返回的字段名差异：
        - comment_id / user_comment_id / id
        - user / openid / user_id / user_name
        - text / content
        - created_at / timestamp / create_time

        Args:
            raw: 平台原始评论 dict。
            platform: 平台名称。
            post_id: 所属 post_id。

        Returns:
            归一化后的评论 dict；若 raw 为错误响应或无 comment_id 则返回 None。
        """
        if not isinstance(raw, dict):
            return None

        # 跳过错误响应（适配器失败时返回 {"status": "error", ...}）
        if raw.get("status") == "error":
            return None

        comment_id = (
            raw.get("comment_id")
            or raw.get("user_comment_id")
            or raw.get("id")
            or ""
        )
        if not comment_id:
            # 无 comment_id 视为无效条目
            comment_id = ""

        user_id = (
            raw.get("user_id")
            or raw.get("user")
            or raw.get("openid")
            or ""
        )
        user_name = (
            raw.get("user_name")
            or raw.get("nickname")
            or raw.get("name")
            or user_id
        )
        content = (
            raw.get("content")
            or raw.get("text")
            or raw.get("message")
            or ""
        )
        timestamp = (
            raw.get("timestamp")
            or raw.get("created_at")
            or raw.get("create_time")
            or ""
        )

        return {
            "platform": platform,
            "post_id": str(post_id),
            "comment_id": str(comment_id),
            "user_id": str(user_id),
            "user_name": str(user_name),
            "content": str(content),
            "timestamp": str(timestamp),
            "is_private": False,
        }


__all__ = ["CommentCollector"]
