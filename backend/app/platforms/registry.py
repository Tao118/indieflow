"""平台注册表：统一管理各平台适配器实例。

通过 registry 按平台名获取适配器，分发 Agent 与 Celery 任务无需关心具体实现。
模块加载时自动注册全部 6 个平台：
- wechat（公众号）
- xiaohongshu（小红书）
- bilibili（哔哩哔哩）
- douyin（抖音）
- weibo（微博）
- shipinhao（视频号）
"""
from __future__ import annotations

from typing import Optional

from app.platforms.base import BasePlatformAdapter
from app.platforms.bilibili import BilibiliAdapter
from app.platforms.douyin import DouyinAdapter
from app.platforms.shipinhao import ShipinhaoAdapter
from app.platforms.wechat import WechatAdapter
from app.platforms.weibo import WeiboAdapter
from app.platforms.xiaohongshu import XiaohongshuAdapter


class PlatformRegistry:
    """平台适配器注册表。"""

    _adapters: dict[str, BasePlatformAdapter] = {}

    @classmethod
    def register(cls, platform: str, adapter: BasePlatformAdapter) -> None:
        """注册平台适配器。

        Args:
            platform: 平台名称（wechat / xiaohongshu / ...）。
            adapter: 适配器实例。
        """
        cls._adapters[platform] = adapter

    @classmethod
    def get(cls, platform: str) -> Optional[BasePlatformAdapter]:
        """获取平台适配器。

        Args:
            platform: 平台名称。

        Returns:
            适配器实例；未注册时返回 None。
        """
        return cls._adapters.get(platform)

    @classmethod
    def list_platforms(cls) -> list[str]:
        """列出已注册的平台名。"""
        return list(cls._adapters.keys())

    @classmethod
    def unregister(cls, platform: str) -> None:
        """注销平台适配器。"""
        cls._adapters.pop(platform, None)

    @classmethod
    def clear(cls) -> None:
        """清空所有注册项（主要用于测试）。"""
        cls._adapters.clear()


# 全局 registry 实例并注册全部 6 个平台
registry = PlatformRegistry
registry.register("wechat", WechatAdapter())
registry.register("xiaohongshu", XiaohongshuAdapter())
registry.register("bilibili", BilibiliAdapter())
registry.register("douyin", DouyinAdapter())
registry.register("weibo", WeiboAdapter())
registry.register("shipinhao", ShipinhaoAdapter())
