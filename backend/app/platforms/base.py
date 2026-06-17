"""平台适配器抽象基类：定义统一接口。

所有平台适配器实现同一套抽象方法，分发 Agent 与 Celery 任务通过该统一抽象层
对接 6 大平台（Phase 1：公众号 + 小红书）。

统一约定：
- access_token 由调用方（Agent / Worker）传入，适配器不持久化令牌。
- content 为标准 dict，含 title / body / media_urls / tags 等字段。
- 失败时返回错误 dict（含 status="error" 与 detail），不抛异常打断流程。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional


class BasePlatformAdapter(ABC):
    """所有平台适配器的抽象基类。

    统一接口：create_post / schedule_post / get_post_status / get_comments /
    reply_comment。每个方法接收标准参数，返回标准响应 dict。
    """

    platform_name: str = "base"

    def __init__(self, access_token: str = "", extra_config: Optional[dict] = None) -> None:
        """初始化平台适配器。

        Args:
            access_token: 平台访问令牌（已解密）。运行时方法也接受 access_token
                参数，二者任一非空即可；方法参数优先。
            extra_config: 平台特定配置（app_id / app_secret 等）。
        """
        self.access_token = access_token
        self.extra_config = extra_config or {}

    @abstractmethod
    async def create_post(self, content: dict, access_token: str) -> dict:
        """发布内容。

        Args:
            content: 标准内容 dict，含 title / body / media_urls / tags 等。
            access_token: 平台访问令牌。

        Returns:
            {"post_id": str, "status": "published"|"scheduled", "url": str}
            失败时返回 {"post_id": "", "status": "error", "url": "", "detail": str}
        """
        raise NotImplementedError

    @abstractmethod
    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """定时发布内容。

        Args:
            content: 标准内容 dict。
            scheduled_time: 定时发布时间（ISO 8601）。
            access_token: 平台访问令牌。

        Returns:
            {"post_id": str, "status": "scheduled", "scheduled_time": str}
            失败时返回 {"post_id": "", "status": "error", "scheduled_time": str, "detail": str}
        """
        raise NotImplementedError

    @abstractmethod
    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """查询发布状态与指标。

        Args:
            post_id: 平台内容 ID。
            access_token: 平台访问令牌。

        Returns:
            {"post_id": str, "status": str, "metrics": dict}
            失败时返回 {"post_id": str, "status": "error", "metrics": {}, "detail": str}
        """
        raise NotImplementedError

    @abstractmethod
    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """获取内容评论列表。

        Args:
            post_id: 平台内容 ID。
            access_token: 平台访问令牌。

        Returns:
            评论 dict 列表，每条形如
            {"comment_id": str, "user": str, "text": str, "created_at": str}。
            失败时返回 [{"status": "error", "detail": str}]。
        """
        raise NotImplementedError

    @abstractmethod
    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """回复评论。

        Args:
            post_id: 平台内容 ID。
            comment_id: 评论 ID。
            reply: 回复内容。
            access_token: 平台访问令牌。

        Returns:
            {"post_id": str, "comment_id": str, "reply_id": str, "status": str}
            失败时返回 {"status": "error", "detail": str}。
        """
        raise NotImplementedError
