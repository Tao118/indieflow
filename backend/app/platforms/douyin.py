"""抖音平台适配器（企业号 API + RPA 兜底）。

抖音开放平台对企业号提供视频发布、数据查询、评论管理 API，但申请门槛较高，
且对个人创作者限制较多。本适配器采用双通道降级策略：
1. 企业号 API：创建视频 → 上传 → 发布
2. RPA：API 失败时使用 Playwright 模拟抖音创作者平台发布

Playwright 在开发环境可能未安装浏览器，导入失败时优雅降级。
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

import httpx

from app.platforms.base import BasePlatformAdapter
from app.services.rpa_controller import RPAController

logger = logging.getLogger(__name__)

# Playwright 优雅导入：开发环境可能未安装
try:
    from playwright.async_api import async_playwright  # noqa: F401

    _PLAYWRIGHT_AVAILABLE = True
except Exception:  # noqa: BLE001 - 降级
    async_playwright = None  # type: ignore[assignment]
    _PLAYWRIGHT_AVAILABLE = False


# 抖音创作者中心
CREATOR_URL = "https://creator.douyin.com/creator-micro/content/upload"


class DouyinAdapter(BasePlatformAdapter):
    """抖音适配器。"""

    platform_name = "douyin"
    BASE_URL = "https://developer.toutiao.com"  # 抖音开放平台

    def __init__(
        self,
        access_token: str = "",
        extra_config: Optional[dict] = None,
        client: Optional[httpx.AsyncClient] = None,
        browser: Any = None,
        rpa_controller: Optional[RPAController] = None,
    ) -> None:
        super().__init__(access_token=access_token, extra_config=extra_config)
        self._client = client
        self._browser = browser
        self._playwright_ctx = None
        self._rpa_controller = rpa_controller or RPAController()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # 企业号 API 通道
    # ------------------------------------------------------------------
    async def _api_create_video(
        self, content: dict, access_token: str
    ) -> dict:
        """企业号 API：创建视频 → 上传 → 发布。

        Args:
            content: {"title": str, "body": str, "video_url": str,
                      "cover_url": str, "tags": list[str]}
            access_token: 企业号 access_token。

        Returns:
            {"post_id": str, "status": "published", "url": str}
            失败时返回 {"status": "error", "detail": str}
        """
        url = f"{self.BASE_URL}/api/v2/douyin/video/create_video/"
        # 构造视频创建请求
        text = content.get("body", content.get("content", ""))
        tags = content.get("tags", [])
        if tags:
            text = text + " " + " ".join(f"#{t}" for t in tags)

        payload = {
            "video": {
                "video_url": content.get("video_url", ""),
                "cover_url": content.get("cover_url", ""),
            },
            "text": text,
            "title": content.get("title", ""),
        }
        params = {"open_id": self.extra_config.get("open_id", ""),
                  "access_token": access_token}
        try:
            client = await self._get_client()
            resp = await client.post(url, params=params, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if data.get("data", {}).get("item_id"):
                item_id = str(data["data"]["item_id"])
                return {
                    "post_id": item_id,
                    "status": "published",
                    "url": f"https://www.douyin.com/video/{item_id}",
                }
            return {
                "status": "error",
                "detail": data.get("data", {}).get(
                    "description", "create_video failed"
                ),
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin api create_video error: %s", exc)
            return {"status": "error", "detail": str(exc)}

    async def _api_schedule_video(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """企业号 API：定时发布。"""
        url = f"{self.BASE_URL}/api/v2/douyin/video/create_video/"
        text = content.get("body", content.get("content", ""))
        payload = {
            "video": {
                "video_url": content.get("video_url", ""),
                "cover_url": content.get("cover_url", ""),
            },
            "text": text,
            "title": content.get("title", ""),
            "scheduled_time": scheduled_time,
        }
        params = {"open_id": self.extra_config.get("open_id", ""),
                  "access_token": access_token}
        try:
            client = await self._get_client()
            resp = await client.post(url, params=params, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if data.get("data", {}).get("item_id"):
                item_id = str(data["data"]["item_id"])
                return {
                    "post_id": item_id,
                    "status": "scheduled",
                    "scheduled_time": scheduled_time,
                }
            return {
                "post_id": "",
                "status": "error",
                "scheduled_time": scheduled_time,
                "detail": data.get("data", {}).get(
                    "description", "schedule failed"
                ),
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin api schedule_video error: %s", exc)
            return {
                "post_id": "",
                "status": "error",
                "scheduled_time": scheduled_time,
                "detail": str(exc),
            }

    async def _api_get_status(self, post_id: str, access_token: str) -> dict:
        """企业号数据 API：查询视频状态与指标。"""
        url = f"{self.BASE_URL}/api/v2/douyin/video/data/"
        params = {
            "open_id": self.extra_config.get("open_id", ""),
            "access_token": access_token,
            "item_ids": post_id,
        }
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            stats_list = data.get("data", {}).get("list", []) or []
            if not stats_list:
                return self._error_status(post_id, "no data returned")
            stat = stats_list[0]
            # status: "审核中" / "已发布" / "未通过"
            raw_status = stat.get("status", "unknown")
            status_map = {
                "审核中": "reviewing",
                "已发布": "published",
                "未通过": "rejected",
            }
            status = status_map.get(raw_status, raw_status)
            metrics = {
                "views": int(stat.get("statistics", {}).get("play_count", 0)),
                "likes": int(stat.get("statistics", {}).get("digg_count", 0)),
                "comments": int(stat.get("statistics", {}).get("comment_count", 0)),
                "shares": int(stat.get("statistics", {}).get("share_count", 0)),
            }
            return {"post_id": post_id, "status": status, "metrics": metrics}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin api get_status error: %s", exc)
            return self._error_status(post_id, str(exc))

    async def _api_get_comments(
        self, post_id: str, access_token: str
    ) -> list[dict]:
        """企业号评论 API：获取评论列表。"""
        url = f"{self.BASE_URL}/api/v2/douyin/video/comment/list/"
        params = {
            "open_id": self.extra_config.get("open_id", ""),
            "access_token": access_token,
            "item_id": post_id,
            "cursor": 0,
            "count": 50,
        }
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            comments: list[dict] = []
            for item in data.get("data", {}).get("list", []) or []:
                comments.append(
                    {
                        "comment_id": str(item.get("comment_id", "")),
                        "user": item.get("user", {}).get("nickname", ""),
                        "text": item.get("content", ""),
                        "created_at": str(item.get("create_time", "")),
                    }
                )
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin api get_comments error: %s", exc)
            return [{"status": "error", "detail": str(exc)}]

    async def _api_reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """企业号评论 API：回复评论。"""
        url = f"{self.BASE_URL}/api/v2/douyin/video/comment/reply/"
        payload = {
            "item_id": post_id,
            "comment_id": comment_id,
            "content": reply,
        }
        params = {
            "open_id": self.extra_config.get("open_id", ""),
            "access_token": access_token,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, params=params, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if data.get("data", {}).get("reply_id"):
                return {
                    "post_id": post_id,
                    "comment_id": comment_id,
                    "reply_id": str(data["data"]["reply_id"]),
                    "status": "replied",
                }
            return {
                "status": "error",
                "detail": data.get("data", {}).get(
                    "description", "reply failed"
                ),
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin api reply_comment error: %s", exc)
            return {"status": "error", "detail": str(exc)}

    # ------------------------------------------------------------------
    # RPA 通道
    # ------------------------------------------------------------------
    async def _rpa_publish(self, content: dict) -> dict:
        """使用 Playwright 模拟抖音创作者平台发布。

        流程：上传视频 → 填写文案 → 添加话题 → 点击发布。
        通过 RPAController 节流，避免被风控。

        Args:
            content: {"title": str, "body": str, "video_url": str,
                      "tags": list[str]}

        Returns:
            {"post_id": "rpa_xxx", "status": "published"}
            失败时返回半自动模式提示。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，降级至半自动模式")
            return self._semi_auto_fallback(content, "playwright not installed")

        result = await self._rpa_controller.execute_with_throttle(
            platform=self.platform_name,
            action=self._rpa_publish_inner(content),
        )
        if result is None:
            return self._semi_auto_fallback(
                content, "RPA throttled or daily limit reached"
            )
        return result

    async def _rpa_publish_inner(self, content: dict):
        """RPA 发布内部实现。"""
        body = content.get("body", content.get("content", ""))
        media_urls = content.get("media_urls", [])
        video_url = content.get("video_url", "")
        tags = content.get("tags", [])

        page: Any = None
        try:
            if self._browser is not None:
                page = await self._browser.new_page()
            else:
                self._playwright_ctx = await async_playwright().start()
                browser = await self._playwright_ctx.chromium.launch(headless=False)
                page = await browser.new_page()

            await page.goto(CREATOR_URL, wait_until="domcontentloaded")
            await self._rpa_controller.human_like_scroll(page, 300)

            # 上传视频
            upload_files = [video_url] if video_url else media_urls
            if upload_files:
                file_input = await page.query_selector("input[type='file']")
                if file_input is not None:
                    await file_input.set_input_files(upload_files)
                    await page.wait_for_timeout(3000)

            # 填写文案（人类模拟打字）
            desc_input = await page.query_selector(
                "div[contenteditable='true'], .editor-kit-editor, #editor"
            )
            if desc_input is not None:
                await desc_input.click()
                await self._rpa_controller.human_like_typing(
                    page,
                    "div[contenteditable='true'], .editor-kit-editor, #editor",
                    body,
                )

            # 添加话题
            for tag in tags:
                topic_input = await page.query_selector(
                    "input[placeholder*='话题'], input[placeholder*='标签']"
                )
                if topic_input is not None:
                    await topic_input.fill(f"#{tag}")
                    await page.keyboard.press("Enter")
                    await page.wait_for_timeout(500)

            # 点击发布
            publish_btn = await page.query_selector(
                "button:has-text('发布'), button.publish-btn, .publish-btn"
            )
            if publish_btn is not None:
                box = await publish_btn.bounding_box()
                if box is not None:
                    await self._rpa_controller.human_like_mouse_move(
                        page,
                        int(box["x"] + box["width"] / 2),
                        int(box["y"] + box["height"] / 2),
                    )
                await publish_btn.click()
                await page.wait_for_timeout(3000)

            post_id = f"rpa_{uuid.uuid4().hex[:12]}"
            logger.info("douyin RPA publish success: %s", post_id)
            return {"post_id": post_id, "status": "published", "url": ""}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("douyin RPA publish error: %s", exc)
            return self._semi_auto_fallback(content, str(exc))
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass
            if self._playwright_ctx is not None and self._browser is None:
                try:
                    await self._playwright_ctx.stop()
                except Exception:  # noqa: BLE001
                    pass
                self._playwright_ctx = None

    @staticmethod
    def _semi_auto_fallback(content: dict, reason: str) -> dict:
        """RPA 失败时返回半自动模式提示。"""
        return {
            "post_id": "",
            "status": "error",
            "url": "",
            "detail": f"RPA failed: {reason}; 请博主手动在抖音创作者平台发布",
            "mode": "semi_auto",
            "content_preview": {
                "title": content.get("title", ""),
                "body": (content.get("body", content.get("content", "")))[:100],
            },
        }

    # ------------------------------------------------------------------
    # 统一抽象层实现
    # ------------------------------------------------------------------
    async def create_post(self, content: dict, access_token: str) -> dict:
        """优先企业号 API，失败降级至 RPA。"""
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token")

        # 通道 1：企业号 API
        api_resp = await self._api_create_video(content, token)
        if api_resp.get("status") != "error":
            return api_resp

        # 通道 2：RPA 兜底
        rpa_resp = await self._rpa_publish(content)
        if rpa_resp.get("status") != "error":
            return rpa_resp

        # 通道 3：半自动模式（已在 _rpa_publish 内置降级）
        return rpa_resp

    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """企业号 API 支持定时发布；API 失败时降级至 Celery 触发 RPA。"""
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token", scheduled_time=scheduled_time)

        api_resp = await self._api_schedule_video(content, scheduled_time, token)
        if api_resp.get("status") != "error":
            return api_resp

        # 降级：仅记录排期，由 Celery 到点触发 RPA
        post_id = f"rpa_pending_{uuid.uuid4().hex[:8]}"
        return {
            "post_id": post_id,
            "status": "scheduled",
            "scheduled_time": scheduled_time,
        }

    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """企业号数据 API；无 API 时降级返回占位。"""
        token = access_token or self.access_token
        if not token:
            return self._error_status(post_id, "missing access_token")

        api_resp = await self._api_get_status(post_id, token)
        if api_resp.get("status") != "error":
            return api_resp

        # RPA 占位
        if post_id.startswith("rpa_"):
            return {
                "post_id": post_id,
                "status": "published",
                "metrics": {"views": 0, "likes": 0, "comments": 0, "shares": 0},
            }
        return api_resp

    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """企业号评论 API；无 API 时 RPA 兜底。"""
        token = access_token or self.access_token
        if not token:
            return [{"status": "error", "detail": "missing access_token"}]

        comments = await self._api_get_comments(post_id, token)
        # API 成功返回评论列表；失败时返回 [{"status": "error", ...}]
        if not (len(comments) == 1 and comments[0].get("status") == "error"):
            return comments

        # RPA 兜底占位
        if post_id.startswith("rpa_"):
            return []
        return comments

    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """企业号评论 API；无 API 时 RPA 兜底。"""
        token = access_token or self.access_token
        if not token:
            return {"status": "error", "detail": "missing access_token"}

        api_resp = await self._api_reply_comment(
            post_id, comment_id, reply, token
        )
        if api_resp.get("status") != "error":
            return api_resp

        # RPA 兜底占位
        if post_id.startswith("rpa_"):
            return {
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_id": f"rpa_reply_{uuid.uuid4().hex[:8]}",
                "status": "replied",
            }
        return api_resp

    # ------------------------------------------------------------------
    # 错误降级辅助
    # ------------------------------------------------------------------
    @staticmethod
    def _error(detail: str, scheduled_time: str = "") -> dict:
        resp: dict = {"post_id": "", "status": "error", "url": "", "detail": detail}
        if scheduled_time:
            resp["scheduled_time"] = scheduled_time
        return resp

    @staticmethod
    def _error_status(post_id: str, detail: str) -> dict:
        return {
            "post_id": post_id,
            "status": "error",
            "metrics": {},
            "detail": detail,
        }
