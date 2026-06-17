"""微博平台适配器（开放 API）。

微博开放平台提供完善的发布、查询、评论 API：
- 发布：statuses/share.json（带图微博，需授权）
- 查询：statuses/show.json
- 评论列表：comments/show.json
- 回复评论：comments/reply.json

微博无原生定时发布能力，schedule_post 仅记录排期，真实发布由 Celery
定时任务到点调用 create_post 触发。

所有 API 调用使用 httpx，失败时降级返回错误 dict，不抛异常打断工作流。
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

import httpx

from app.platforms.base import BasePlatformAdapter

logger = logging.getLogger(__name__)


class WeiboAdapter(BasePlatformAdapter):
    """微博适配器。"""

    platform_name = "weibo"
    BASE_URL = "https://api.weibo.com/2"

    def __init__(
        self,
        access_token: str = "",
        extra_config: Optional[dict] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(access_token=access_token, extra_config=extra_config)
        self._client = client

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # 微博特有辅助方法
    # ------------------------------------------------------------------
    async def _upload_image(self, image_path: str, token: str) -> str:
        """上传图片到微博，返回 pic_id。"""
        url = f"{self.BASE_URL}/statuses/uploadPic.json"
        params = {"access_token": token}
        try:
            client = await self._get_client()
            with open(image_path, "rb") as fh:
                files = {"pic": fh}
                resp = await client.post(url, params=params, files=files)
            resp.raise_for_status()
            data = resp.json()
            return str(data.get("pic_id", ""))
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("weibo upload_image error: %s", exc)
            return ""

    def _build_status_text(self, content: dict) -> str:
        """构造微博正文：标题 + 正文 + 话题。"""
        title = content.get("title", "")
        body = content.get("body", content.get("content", ""))
        tags = content.get("tags", [])
        parts: list[str] = []
        if title:
            parts.append(f"【{title}】")
        if body:
            parts.append(body)
        if tags:
            parts.append(" ".join(f"#{t}#" for t in tags))
        text = " ".join(parts)
        # 微博正文上限 140 字（含话题）
        if len(text) > 140:
            text = text[:137] + "..."
        return text

    # ------------------------------------------------------------------
    # 统一抽象层实现
    # ------------------------------------------------------------------
    async def create_post(self, content: dict, access_token: str) -> dict:
        """发布带图微博。

        支持纯文本、图片、视频（视频通过 statuses/share 携带 video_url）。

        Args:
            content: {"title": str, "body": str, "media_urls": list[str],
                      "tags": list[str], "pic_ids": list[str] (可选)}
            access_token: 微博 access_token。

        Returns:
            {"post_id": str, "status": "published", "url": str}
        """
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token")

        text = self._build_status_text(content)
        url = f"{self.BASE_URL}/statuses/share.json"

        # 准备 pic_ids（如未提供则尝试上传 media_urls 中的图片）
        pic_ids: list[str] = list(content.get("pic_ids", []))
        if not pic_ids and content.get("media_urls"):
            for img_path in content["media_urls"][:9]:  # 微博最多 9 图
                pic_id = await self._upload_image(img_path, token)
                if pic_id:
                    pic_ids.append(pic_id)

        payload: dict = {"access_token": token, "status": text}
        if pic_ids:
            payload["pic_ids"] = ",".join(pic_ids)
        if content.get("video_url"):
            payload["video_url"] = content["video_url"]

        try:
            client = await self._get_client()
            resp = await client.post(url, data=payload)
            resp.raise_for_status()
            data = resp.json()
            if "id" not in data:
                return self._error(
                    f"share failed: {data.get('error', 'unknown')}"
                )
            post_id = str(data["id"])
            weibo_url = data.get("text", "") or ""
            # 从返回中提取短链，否则拼接默认 URL
            if not weibo_url.startswith("http"):
                weibo_url = f"https://weibo.com/{data.get('user', {}).get('id', '')}/{post_id}"
            return {
                "post_id": post_id,
                "status": "published",
                "url": weibo_url,
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("weibo create_post error: %s", exc)
            return self._error(str(exc))

    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """定时发布。

        微博无原生定时发布能力，本方法仅记录排期，真实发布由 Celery
        定时任务到点调用 create_post 触发。
        """
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token", scheduled_time=scheduled_time)

        post_id = f"weibo_pending_{uuid.uuid4().hex[:8]}"
        return {
            "post_id": post_id,
            "status": "scheduled",
            "scheduled_time": scheduled_time,
        }

    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """调用 statuses/show.json 获取微博数据。"""
        token = access_token or self.access_token
        if not token:
            return self._error_status(post_id, "missing access_token")

        url = f"{self.BASE_URL}/statuses/show.json"
        params = {"access_token": token, "id": post_id}
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            if "id" not in data:
                return self._error_status(
                    post_id, f"show failed: {data.get('error', 'unknown')}"
                )
            # 微博状态：deleted / visible 等
            visible = data.get("visible", 0)
            status = "published" if visible == 0 else "hidden"
            metrics = {
                "views": int(data.get("readcount", 0) or 0),
                "likes": int(data.get("attitudes_count", 0)),
                "comments": int(data.get("comments_count", 0)),
                "shares": int(data.get("reposts_count", 0)),
            }
            return {"post_id": post_id, "status": status, "metrics": metrics}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("weibo get_post_status error: %s", exc)
            return self._error_status(post_id, str(exc))

    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """调用 comments/show.json 获取评论列表。"""
        token = access_token or self.access_token
        if not token:
            return [{"status": "error", "detail": "missing access_token"}]

        url = f"{self.BASE_URL}/comments/show.json"
        params = {"access_token": token, "id": post_id, "count": 50}
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            comments: list[dict] = []
            for item in data.get("comments", []) or []:
                comments.append(
                    {
                        "comment_id": str(item.get("id", "")),
                        "user": item.get("user", {}).get("screen_name", ""),
                        "text": item.get("text", ""),
                        "created_at": str(item.get("created_at", "")),
                    }
                )
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("weibo get_comments error: %s", exc)
            return [{"status": "error", "detail": str(exc)}]

    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """调用 comments/reply.json 回复评论。"""
        token = access_token or self.access_token
        if not token:
            return {"status": "error", "detail": "missing access_token"}

        url = f"{self.BASE_URL}/comments/reply.json"
        payload = {
            "access_token": token,
            "id": post_id,
            "cid": comment_id,
            "comment": reply,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, data=payload)
            resp.raise_for_status()
            data = resp.json()
            if "id" not in data:
                return {
                    "status": "error",
                    "detail": data.get("error", "reply failed"),
                }
            reply_id = str(data["id"])
            return {
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_id": reply_id,
                "status": "replied",
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("weibo reply_comment error: %s", exc)
            return {"status": "error", "detail": str(exc)}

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
