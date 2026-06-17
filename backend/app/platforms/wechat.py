"""微信公众号平台适配器。

对接微信公众号官方 API（https://api.weixin.qq.com/cgi-bin）。

注意：公众号无原生定时群发能力，schedule_post 仅记录排期并返回 scheduled 状态，
真正的群发由 Celery 定时任务在到点后调用 create_post（群发接口）触发。

所有 API 调用使用 httpx，失败时降级返回错误 dict，不抛异常打断工作流。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from app.platforms.base import BasePlatformAdapter

logger = logging.getLogger(__name__)


class WechatAdapter(BasePlatformAdapter):
    """微信公众号适配器。"""

    platform_name = "wechat"
    BASE_URL = "https://api.weixin.qq.com/cgi-bin"

    def __init__(
        self,
        access_token: str = "",
        extra_config: Optional[dict] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(access_token=access_token, extra_config=extra_config)
        # 允许注入 client 便于测试；默认懒创建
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
    # 公众号特有辅助方法
    # ------------------------------------------------------------------
    async def get_access_token(self, app_id: str, app_secret: str) -> str:
        """获取公众号 access_token。

        Args:
            app_id: 公众号 AppID。
            app_secret: 公众号 AppSecret。

        Returns:
            access_token 字符串。失败时返回空串。
        """
        url = f"{self.BASE_URL}/token"
        params = {
            "grant_type": "client_credential",
            "appid": app_id,
            "secret": app_secret,
        }
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            token = data.get("access_token", "")
            if not token:
                logger.warning("wechat get_access_token failed: %s", data)
            return token
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat get_access_token error: %s", exc)
            return ""

    async def upload_material(self, media_path: str, token: str) -> str:
        """上传临时素材，返回 media_id。

        Args:
            media_path: 本地媒体文件路径。
            token: access_token。

        Returns:
            media_id 字符串。失败时返回空串。
        """
        url = f"{self.BASE_URL}/media/upload"
        params = {"access_token": token, "type": "image"}
        try:
            client = await self._get_client()
            with open(media_path, "rb") as fh:
                files = {"media": fh}
                resp = await client.post(url, params=params, files=files)
            resp.raise_for_status()
            data = resp.json()
            media_id = data.get("media_id", "")
            if not media_id:
                logger.warning("wechat upload_material failed: %s", data)
            return media_id
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat upload_material error: %s", exc)
            return ""

    async def _add_news_article(
        self, token: str, articles: list[dict]
    ) -> str:
        """新增永久图文素材，返回 media_id。"""
        url = f"{self.BASE_URL}/material/add_news"
        try:
            client = await self._get_client()
            resp = await client.post(
                url, params={"access_token": token}, json={"articles": articles}
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("media_id", "")
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat add_news error: %s", exc)
            return ""

    async def _mass_send(
        self, token: str, media_id: str, tag_id: int | None = None
    ) -> dict:
        """群发图文消息。"""
        url = f"{self.BASE_URL}/message/mass/sendall"
        target: dict[str, Any] = (
            {"filter": {"is_to_all": True}}
            if tag_id is None
            else {"filter": {"is_to_all": False, "tag_id": tag_id}}
        )
        payload = {**target, "mpnews": {"media_id": media_id}, "msgtype": "mpnews"}
        try:
            client = await self._get_client()
            resp = await client.post(
                url, params={"access_token": token}, json=payload
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat mass_send error: %s", exc)
            return {"errcode": -1, "errmsg": str(exc)}

    # ------------------------------------------------------------------
    # 统一抽象层实现
    # ------------------------------------------------------------------
    async def create_post(self, content: dict, access_token: str) -> dict:
        """创建图文素材并群发。

        Args:
            content: {"title": str, "body": str, "media_urls": list[str],
                      "tags": list[str], "cover_media_id": str (可选)}
            access_token: 公众号 access_token。

        Returns:
            {"post_id": str, "status": "published"|"scheduled", "url": str}
        """
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token")

        title = content.get("title", "")
        body = content.get("body", content.get("content", ""))
        cover = content.get("cover_media_id", "")
        if not cover and content.get("media_urls"):
            # 上传第一张图作为封面
            cover = await self.upload_material(content["media_urls"][0], token)

        article = {
            "title": title,
            "content": body,
            "thumb_media_id": cover,
            "author": content.get("author", ""),
            "digest": content.get("digest", body[:54]),
        }
        media_id = await self._add_news_article(token, [article])
        if not media_id:
            return self._error("add_news failed")

        send_resp = await self._mass_send(token, media_id)
        msg_id = str(send_resp.get("msg_id", media_id))
        if send_resp.get("errcode", 0) not in (0, None):
            return self._error(f"mass_send failed: {send_resp.get('errmsg')}")

        return {
            "post_id": msg_id,
            "status": "published",
            "url": f"https://mp.weixin.qq.com/mp/profile_ext?msg={msg_id}",
        }

    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """定时群发。

        公众号无原生定时群发，这里仅返回 scheduled 状态，真实群发由 Celery
        定时任务到点调用 create_post 触发。
        """
        token = access_token or self.access_token
        if not token:
            return self._error("missing access_token", scheduled_time=scheduled_time)

        # 预创建图文素材占位，便于到点直接群发
        title = content.get("title", "")
        body = content.get("body", content.get("content", ""))
        article = {
            "title": title,
            "content": body,
            "thumb_media_id": content.get("cover_media_id", ""),
            "author": content.get("author", ""),
            "digest": content.get("digest", body[:54]),
        }
        media_id = await self._add_news_article(token, [article])
        post_id = media_id or f"pending_{title[:8]}"

        return {
            "post_id": post_id,
            "status": "scheduled",
            "scheduled_time": scheduled_time,
        }

    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """查询群发状态。"""
        token = access_token or self.access_token
        if not token:
            return self._error_status(post_id, "missing access_token")

        url = f"{self.BASE_URL}/message/mass/get"
        try:
            client = await self._get_client()
            resp = await client.post(
                url, params={"access_token": token}, json={"msg_id": post_id}
            )
            resp.raise_for_status()
            data = resp.json()
            # msg_status: "SEND_SUCCESS" / "SENDING" / "SEND_FAIL"
            raw_status = data.get("msg_status", "unknown")
            status_map = {
                "SEND_SUCCESS": "published",
                "SENDING": "sending",
                "SEND_FAIL": "failed",
            }
            status = status_map.get(raw_status, raw_status.lower())
            metrics = {
                "total_count": data.get("total_count", 0),
                "filter_count": data.get("filter_count", 0),
                "sent_count": data.get("sent_count", 0),
                "error_count": data.get("error_count", 0),
            }
            return {"post_id": post_id, "status": status, "metrics": metrics}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat get_post_status error: %s", exc)
            return self._error_status(post_id, str(exc))

    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """获取图文留言。"""
        token = access_token or self.access_token
        if not token:
            return [{"status": "error", "detail": "missing access_token"}]

        url = f"{self.BASE_URL}/comment/list"
        try:
            client = await self._get_client()
            resp = await client.post(
                url,
                params={"access_token": token},
                json={"msg_data_id": post_id, "begin": 0, "count": 50, "type": 0},
            )
            resp.raise_for_status()
            data = resp.json()
            comments = []
            for item in data.get("comment", []):
                comments.append(
                    {
                        "comment_id": str(item.get("user_comment_id", "")),
                        "user": item.get("openid", ""),
                        "text": item.get("content", ""),
                        "created_at": str(item.get("create_time", "")),
                    }
                )
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat get_comments error: %s", exc)
            return [{"status": "error", "detail": str(exc)}]

    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """回复留言。"""
        token = access_token or self.access_token
        if not token:
            return {"status": "error", "detail": "missing access_token"}

        url = f"{self.BASE_URL}/comment/reply/add"
        try:
            client = await self._get_client()
            resp = await client.post(
                url,
                params={"access_token": token},
                json={
                    "msg_data_id": post_id,
                    "user_comment_id": comment_id,
                    "content": reply,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("errcode", 0) not in (0, None):
                return {"status": "error", "detail": data.get("errmsg", "unknown")}
            return {
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_id": str(data.get("reply_id", "")),
                "status": "replied",
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("wechat reply_comment error: %s", exc)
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
