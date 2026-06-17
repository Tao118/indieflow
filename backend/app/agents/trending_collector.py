"""平台热搜采集器。

采集 B站、公众号、小红书等平台的热门内容，用于选题 Agent 的趋势挖掘。
所有外部 HTTP 调用失败时优雅降级返回空列表。
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# B站热门视频 API
BILIBILI_POPULAR_API = "https://api.bilibili.com/x/web-interface/popular"

# 默认请求超时（秒）
DEFAULT_TIMEOUT = 10.0

# 默认采集条数
DEFAULT_LIMIT = 20


class TrendingCollector:
    """平台热搜采集器。

    采集各平台热门内容，失败时优雅降级返回空列表。
    所有方法均为 async，可并发调用。
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT) -> None:
        """初始化采集器。

        Args:
            timeout: HTTP 请求超时时间（秒）。
        """
        self.timeout = timeout

    async def collect_bilibili(self, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
        """采集 B站热门视频。

        请求 B站 popular API，返回热门视频列表。
        每条包含：title、up主、播放量、标签。

        Args:
            limit: 采集条数上限。

        Returns:
            热门视频列表，失败时返回空列表。
        """
        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.bilibili.com/",
            }
            params = {"ps": min(limit, 20), "pn": 1}
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    BILIBILI_POPULAR_API, headers=headers, params=params
                )
                resp.raise_for_status()
                data = resp.json()

            code = data.get("code", -1)
            if code != 0:
                logger.warning("B站 popular API 返回非零 code=%s", code)
                return []

            items = data.get("data", {}).get("list", []) or []
            results: list[dict[str, Any]] = []
            for item in items[:limit]:
                # 提取标签
                tags: list[str] = []
                tag_list = item.get("tname", "")
                if tag_list:
                    tags.append(tag_list)
                # desc 中可能包含标签信息
                stat = item.get("stat", {}) or {}
                results.append(
                    {
                        "title": item.get("title", ""),
                        "up主": (item.get("owner", {}) or {}).get("name", ""),
                        "播放量": stat.get("view", 0),
                        "标签": tags,
                        "platform": "bilibili",
                        "bvid": item.get("bvid", ""),
                    }
                )
            logger.info("B站热搜采集成功，共 %d 条", len(results))
            return results
        except Exception as exc:  # noqa: BLE001
            logger.warning("B站热搜采集失败，返回空列表: %s", exc)
            return []

    async def collect_wechat(self, limit: int = DEFAULT_LIMIT) -> list[dict[str, Any]]:
        """采集公众号热门内容。

        公众号无公开热搜 API，当前为占位实现，返回空列表。
        后续可通过搜狗微信或第三方数据源接入。

        Args:
            limit: 采集条数上限（占位，未使用）。

        Returns:
            空列表。
        """
        # 公众号无公开热搜 API，占位返回空列表
        logger.debug("公众号热搜为占位实现，返回空列表")
        return []

    async def collect_xiaohongshu(
        self, limit: int = DEFAULT_LIMIT
    ) -> list[dict[str, Any]]:
        """采集小红书热搜。

        小红书无公开热搜 API，当前为占位实现，返回空列表。
        后续可通过 Playwright 抓取或第三方数据源接入。

        Args:
            limit: 采集条数上限（占位，未使用）。

        Returns:
            空列表。
        """
        # 小红书无公开热搜 API，占位返回空列表
        logger.debug("小红书热搜为占位实现，返回空列表")
        return []

    async def collect_all(self, limit: int = DEFAULT_LIMIT) -> dict[str, list[dict[str, Any]]]:
        """聚合采集所有平台热搜。

        并发采集 B站、公众号、小红书热搜，返回按平台分组的字典。
        单个平台失败不影响其他平台。

        Args:
            limit: 每个平台的采集条数上限。

        Returns:
            {"bilibili": [...], "wechat": [...], "xiaohongshu": [...]}
        """
        bilibili = await self.collect_bilibili(limit=limit)
        wechat = await self.collect_wechat(limit=limit)
        xiaohongshu = await self.collect_xiaohongshu(limit=limit)
        return {
            "bilibili": bilibili,
            "wechat": wechat,
            "xiaohongshu": xiaohongshu,
        }


__all__ = ["TrendingCollector", "BILIBILI_POPULAR_API"]
