"""哔哩哔哩平台适配器。

B站官方 API 较为完善，支持视频投稿与图文动态发布。

主要接口：
- 视频投稿：上传封面 → 创建投稿 → 提交
- 图文动态：动态发布 API
- 定时投稿：投稿 API 设置 scheduled_time
- 视频状态查询：审核中 / 已通过 / 未通过
- 评论：评论列表 / 回复评论

所有 API 调用使用 httpx，携带 cookies（B站登录态以 cookies 为主），
失败时降级返回错误 dict，不抛异常打断工作流。
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

import httpx

from app.platforms.base import BasePlatformAdapter

logger = logging.getLogger(__name__)


class BilibiliAdapter(BasePlatformAdapter):
    """哔哩哔哩适配器。"""

    platform_name = "bilibili"
    BASE_URL = "https://api.bilibili.com"

    def __init__(
        self,
        access_token: str = "",
        extra_config: Optional[dict] = None,
        client: Optional[httpx.AsyncClient] = None,
        cookies: Optional[dict] = None,
    ) -> None:
        super().__init__(access_token=access_token, extra_config=extra_config)
        # B站登录态以 cookies 为主（含 SESSDATA / bili_jct 等）
        self.cookies = cookies or {}
        self._client = client

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0, cookies=self.cookies)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # B站特有辅助方法
    # ------------------------------------------------------------------
    async def get_access_token(self, cookies: dict) -> str:
        """从 cookies 提取 CSRF token（bili_jct）。

        B站登录态以 cookies 为主，access_token 实际为 CSRF token（bili_jct），
        用于 POST 请求的 csrf 校验。

        Args:
            cookies: B站登录 cookies。

        Returns:
            bili_jct 字符串；缺失时返回空串。
        """
        if not cookies:
            return ""
        return str(cookies.get("bili_jct", ""))

    async def _upload_cover(self, cover_path: str, csrf: str) -> str:
        """上传视频封面，返回 cover_url。"""
        url = f"{self.BASE_URL}/x/cover/up"
        params = {"csrf": csrf}
        try:
            client = await self._get_client()
            with open(cover_path, "rb") as fh:
                files = {"cover": fh}
                resp = await client.post(url, params=params, files=files)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code", -1) != 0:
                logger.warning("bilibili upload_cover failed: %s", data)
                return ""
            return data.get("data", {}).get("url", "")
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili upload_cover error: %s", exc)
            return ""

    async def _create_video_submit(
        self, content: dict, cover_url: str, csrf: str
    ) -> dict:
        """创建视频投稿并提交。

        Args:
            content: 标准内容 dict，含 video_url / title / body / tags 等。
            cover_url: 封面 URL。
            csrf: bili_jct。

        Returns:
            投稿响应 dict。
        """
        url = f"{self.BASE_URL}/x/vu/web/add/v3"
        payload = {
            "cover": cover_url,
            "title": content.get("title", "")[:80],
            "desc": content.get("body", content.get("content", ""))[:250],
            "tag": ",".join(content.get("tags", []))[:120],
            "videos": [
                {
                    "filename": content.get("video_filename", "video"),
                    "title": content.get("title", ""),
                    "desc": content.get("body", ""),
                }
            ],
            "csrf": csrf,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili create_video_submit error: %s", exc)
            return {"code": -1, "message": str(exc)}

    async def _create_dynamic(self, content: dict, csrf: str) -> dict:
        """发布图文动态。"""
        url = f"{self.BASE_URL}/x/dynamic/feed/create/dyn"
        body = content.get("body", content.get("content", ""))
        payload = {
            "dyn_str": body,
            "csrf": csrf,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili create_dynamic error: %s", exc)
            return {"code": -1, "message": str(exc)}

    # ------------------------------------------------------------------
    # 统一抽象层实现
    # ------------------------------------------------------------------
    async def create_post(self, content: dict, access_token: str) -> dict:
        """发布内容。

        根据内容类型分发：
        - 视频投稿：上传封面 → 创建投稿 → 提交
        - 图文：动态发布 API

        Args:
            content: {"title": str, "body": str, "media_urls": list[str],
                      "tags": list[str], "video_url": str (可选),
                      "cover_path": str (可选)}
            access_token: B站 bili_jct（CSRF token）。

        Returns:
            {"post_id": str, "status": "published", "url": str}
        """
        csrf = access_token or self.access_token
        if not csrf:
            return self._error("missing csrf token (bili_jct)")

        # 视频投稿
        if content.get("video_url") or content.get("video_filename"):
            cover_url = ""
            if content.get("cover_path"):
                cover_url = await self._upload_cover(content["cover_path"], csrf)

            submit_resp = await self._create_video_submit(content, cover_url, csrf)
            if submit_resp.get("code", -1) != 0:
                return self._error(
                    f"video submit failed: {submit_resp.get('message', 'unknown')}"
                )
            bvid = submit_resp.get("data", {}).get("bvid", "")
            aid = submit_resp.get("data", {}).get("aid", "")
            post_id = bvid or str(aid) or f"bili_{uuid.uuid4().hex[:8]}"
            return {
                "post_id": post_id,
                "status": "published",
                "url": f"https://www.bilibili.com/video/{post_id}",
            }

        # 图文动态
        dyn_resp = await self._create_dynamic(content, csrf)
        if dyn_resp.get("code", -1) != 0:
            return self._error(
                f"dynamic create failed: {dyn_resp.get('message', 'unknown')}"
            )
        dyn_id = str(dyn_resp.get("data", {}).get("dyn_id_str", "")) or (
            f"dyn_{uuid.uuid4().hex[:8]}"
        )
        return {
            "post_id": dyn_id,
            "status": "published",
            "url": f"https://t.bilibili.com/{dyn_id}",
        }

    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """定时投稿。

        B站支持定时投稿，调用投稿 API 设置 scheduled_time（定时发布时间戳）。
        """
        csrf = access_token or self.access_token
        if not csrf:
            return self._error(
                "missing csrf token (bili_jct)", scheduled_time=scheduled_time
            )

        # 在 content 中注入定时发布时间，复用 create_post 流程
        scheduled_content = dict(content)
        scheduled_content["scheduled_time"] = scheduled_time

        url = f"{self.BASE_URL}/x/vu/web/add/v3"
        payload = {
            "cover": content.get("cover_url", ""),
            "title": content.get("title", "")[:80],
            "desc": content.get("body", content.get("content", ""))[:250],
            "tag": ",".join(content.get("tags", []))[:120],
            "videos": [
                {
                    "filename": content.get("video_filename", "video"),
                    "title": content.get("title", ""),
                    "desc": content.get("body", ""),
                }
            ],
            "scheduled_time": scheduled_time,
            "csrf": csrf,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code", -1) != 0:
                return self._error(
                    f"schedule submit failed: {data.get('message', 'unknown')}",
                    scheduled_time=scheduled_time,
                )
            bvid = data.get("data", {}).get("bvid", "")
            post_id = bvid or f"bili_pending_{uuid.uuid4().hex[:8]}"
            return {
                "post_id": post_id,
                "status": "scheduled",
                "scheduled_time": scheduled_time,
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili schedule_post error: %s", exc)
            return self._error(str(exc), scheduled_time=scheduled_time)

    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """查询视频状态（审核中 / 已通过 / 未通过）与指标。"""
        csrf = access_token or self.access_token
        if not csrf:
            return self._error_status(post_id, "missing csrf token (bili_jct)")

        url = f"{self.BASE_URL}/x/web-interface/view"
        params = {"bvid": post_id}
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code", -1) != 0:
                return self._error_status(
                    post_id, f"view failed: {data.get('message', 'unknown')}"
                )
            view_data = data.get("data", {})
            # state: 0=正常 1=审核中 2=审核未通过
            state = view_data.get("state", 0)
            state_map = {0: "published", 1: "reviewing", 2: "rejected"}
            status = state_map.get(state, "unknown")
            metrics = {
                "views": int(view_data.get("stat", {}).get("view", 0)),
                "likes": int(view_data.get("stat", {}).get("like", 0)),
                "comments": int(view_data.get("stat", {}).get("reply", 0)),
                "shares": int(view_data.get("stat", {}).get("share", 0)),
            }
            return {"post_id": post_id, "status": status, "metrics": metrics}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili get_post_status error: %s", exc)
            return self._error_status(post_id, str(exc))

    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """获取视频评论列表。"""
        csrf = access_token or self.access_token
        if not csrf:
            return [{"status": "error", "detail": "missing csrf token (bili_jct)"}]

        url = f"{self.BASE_URL}/x/v2/reply/main"
        params = {"type": 1, "oid": post_id, "mode": 3, "next": 0}
        try:
            client = await self._get_client()
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code", -1) != 0:
                return [
                    {
                        "status": "error",
                        "detail": data.get("message", "unknown"),
                    }
                ]
            comments: list[dict] = []
            for item in data.get("data", {}).get("replies", []) or []:
                member = item.get("member", {}) or {}
                content = item.get("content", {}) or {}
                comments.append(
                    {
                        "comment_id": str(item.get("rpid", "")),
                        "user": member.get("uname", ""),
                        "text": content.get("message", ""),
                        "created_at": str(item.get("ctime", "")),
                    }
                )
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili get_comments error: %s", exc)
            return [{"status": "error", "detail": str(exc)}]

    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """回复评论。"""
        csrf = access_token or self.access_token
        if not csrf:
            return {"status": "error", "detail": "missing csrf token (bili_jct)"}

        url = f"{self.BASE_URL}/x/v2/reply/add"
        payload = {
            "type": 1,
            "oid": post_id,
            "root": comment_id,
            "parent": comment_id,
            "message": reply,
            "csrf": csrf,
        }
        try:
            client = await self._get_client()
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if data.get("code", -1) != 0:
                return {
                    "status": "error",
                    "detail": data.get("message", "unknown"),
                }
            reply_id = str(data.get("data", {}).get("rpid", ""))
            return {
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_id": reply_id,
                "status": "replied",
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("bilibili reply_comment error: %s", exc)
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
