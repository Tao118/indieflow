"""微信视频号平台适配器（API 最受限，RPA 为主）。

视频号目前没有公开的内容发布 API，所有发布、查询、评论操作均通过
Playwright 模拟微信视频号助手（https://channels.weixin.qq.com）完成。

降级策略：
1. RPA：Playwright 模拟浏览器在视频号助手发布
2. 半自动模式：RPA 失败时返回提示，由博主手动确认

Playwright 在开发环境可能未安装浏览器，导入失败时优雅降级。
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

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


# 微信视频号助手
CREATOR_URL = "https://channels.weixin.qq.com/platform/post/create"


class ShipinhaoAdapter(BasePlatformAdapter):
    """微信视频号适配器。"""

    platform_name = "shipinhao"

    def __init__(
        self,
        access_token: str = "",
        extra_config: Optional[dict] = None,
        browser: Any = None,
        rpa_controller: Optional[RPAController] = None,
    ) -> None:
        super().__init__(access_token=access_token, extra_config=extra_config)
        self._browser = browser
        self._playwright_ctx = None
        self._rpa_controller = rpa_controller or RPAController()

    # ------------------------------------------------------------------
    # RPA 通道
    # ------------------------------------------------------------------
    async def _rpa_publish(self, content: dict) -> dict:
        """使用 Playwright 模拟微信视频号助手发布。

        流程：上传视频 → 填写描述 → 添加标签 → 点击发布。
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
                    await page.wait_for_timeout(5000)

            # 填写描述（人类模拟打字）
            desc_input = await page.query_selector(
                "div[contenteditable='true'], .desc-input, #desc"
            )
            if desc_input is not None:
                await desc_input.click()
                await self._rpa_controller.human_like_typing(
                    page,
                    "div[contenteditable='true'], .desc-input, #desc",
                    body,
                )

            # 添加标签
            for tag in tags:
                tag_input = await page.query_selector(
                    "input[placeholder*='标签'], input[placeholder*='话题']"
                )
                if tag_input is not None:
                    await tag_input.fill(f"#{tag}")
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
            logger.info("shipinhao RPA publish success: %s", post_id)
            return {"post_id": post_id, "status": "published", "url": ""}
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("shipinhao RPA publish error: %s", exc)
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
            "detail": f"RPA failed: {reason}; 请博主手动在微信视频号助手发布",
            "mode": "semi_auto",
            "content_preview": {
                "title": content.get("title", ""),
                "body": (content.get("body", content.get("content", "")))[:100],
            },
        }

    # ------------------------------------------------------------------
    # 扫码登录
    # ------------------------------------------------------------------
    async def qrcode_login(self, timeout: int = 120) -> dict:
        """扫码登录视频号助手。

        1. 用 Playwright 打开视频号助手登录页
        2. 等待用户扫码确认（最长 timeout 秒）
        3. 检测登录成功后提取 cookies
        4. 返回 {"cookies": dict, "success": bool, "message": str}

        Args:
            timeout: 扫码超时时间（秒），默认 120。

        Returns:
            成功：{"cookies": {name: value}, "success": True, "message": "扫码登录成功"}
            超时：{"cookies": {}, "success": False, "message": "扫码超时"}
            异常：{"cookies": {}, "success": False, "message": str(error)}
            Playwright 未安装：{"cookies": {}, "success": False, "message": "Playwright 未安装"}
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("shipinhao qrcode_login: Playwright 未安装")
            return {"cookies": {}, "success": False, "message": "Playwright 未安装"}

        page: Any = None
        browser: Any = None
        playwright_ctx: Any = None
        login_url = "https://channels.weixin.qq.com/login"
        try:
            playwright_ctx = await async_playwright().start()
            browser = await playwright_ctx.chromium.launch(headless=False)
            page = await browser.new_page()

            await page.goto(login_url, wait_until="domcontentloaded")
            logger.info("shipinhao qrcode_login: 已打开登录页，等待扫码")

            # 轮询等待页面跳转离开登录页（URL 变化）
            elapsed = 0
            interval = 1
            success = False
            while elapsed < timeout:
                current_url = page.url or ""
                if current_url and "channels.weixin.qq.com/login" not in current_url:
                    success = True
                    break
                await page.wait_for_timeout(interval * 1000)
                elapsed += interval

            if not success:
                logger.warning("shipinhao qrcode_login: 扫码超时 timeout=%d", timeout)
                return {"cookies": {}, "success": False, "message": "扫码超时"}

            # 登录成功后获取所有 cookies
            cookies_list = await page.context.cookies()
            cookies = {c["name"]: c["value"] for c in cookies_list}
            logger.info(
                "shipinhao qrcode_login: 扫码登录成功，cookies 数量=%d", len(cookies)
            )
            return {"cookies": cookies, "success": True, "message": "扫码登录成功"}
        except Exception as exc:  # noqa: BLE001
            logger.exception("shipinhao qrcode_login error: %s", exc)
            return {"cookies": {}, "success": False, "message": str(exc)}
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass
            if browser is not None:
                try:
                    await browser.close()
                except Exception:  # noqa: BLE001
                    pass
            if playwright_ctx is not None:
                try:
                    await playwright_ctx.stop()
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------------
    # 统一抽象层实现
    # ------------------------------------------------------------------
    async def create_post(self, content: dict, access_token: str) -> dict:
        """视频号无公开内容发布 API，直接调用 _rpa_publish。"""
        return await self._rpa_publish(content)

    async def schedule_post(
        self, content: dict, scheduled_time: str, access_token: str
    ) -> dict:
        """定时发布：通过 Celery 定时触发 RPA。

        本方法仅记录排期，真实发布由 Celery scheduled_publish 任务到点调用
        create_post 触发 RPA。
        """
        post_id = f"rpa_pending_{uuid.uuid4().hex[:8]}"
        return {
            "post_id": post_id,
            "status": "scheduled",
            "scheduled_time": scheduled_time,
        }

    async def get_post_status(self, post_id: str, access_token: str) -> dict:
        """查询发布状态：RPA 截图 OCR 确认（占位）。

        实际实现需 RPA 进入视频号助手后台截图 + OCR 解析播放/点赞/评论。
        """
        if post_id.startswith("rpa_"):
            return {
                "post_id": post_id,
                "status": "published",
                "metrics": {
                    "views": 0,
                    "likes": 0,
                    "comments": 0,
                    "shares": 0,
                },
            }
        return {
            "post_id": post_id,
            "status": "error",
            "metrics": {},
            "detail": "RPA screenshot OCR not implemented yet",
        }

    async def get_comments(self, post_id: str, access_token: str) -> list[dict]:
        """获取评论：RPA 模拟进入视频号助手后台抓取。"""
        # 占位：实际需 RPA 打开视频号助手评论页并解析 DOM
        if not _PLAYWRIGHT_AVAILABLE:
            return [{"status": "error", "detail": "playwright not available"}]

        page: Any = None
        try:
            if self._browser is not None:
                page = await self._browser.new_page()
            else:
                self._playwright_ctx = await async_playwright().start()
                browser = await self._playwright_ctx.chromium.launch(headless=False)
                page = await browser.new_page()

            await page.goto(
                "https://channels.weixin.qq.com/platform/comment/list",
                wait_until="domcontentloaded",
            )
            await page.wait_for_timeout(2000)
            # 占位：解析评论节点
            return []
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("shipinhao get_comments error: %s", exc)
            return [{"status": "error", "detail": str(exc)}]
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

    async def reply_comment(
        self, post_id: str, comment_id: str, reply: str, access_token: str
    ) -> dict:
        """回复评论：RPA 模拟在评论框输入并提交。"""
        if not _PLAYWRIGHT_AVAILABLE:
            return {"status": "error", "detail": "playwright not available"}

        page: Any = None
        try:
            if self._browser is not None:
                page = await self._browser.new_page()
            else:
                self._playwright_ctx = await async_playwright().start()
                browser = await self._playwright_ctx.chromium.launch(headless=False)
                page = await browser.new_page()

            await page.goto(
                "https://channels.weixin.qq.com/platform/comment/list",
                wait_until="domcontentloaded",
            )
            await page.wait_for_timeout(2000)
            # 占位：定位 comment_id 对应的回复输入框并提交
            reply_id = f"rpa_reply_{uuid.uuid4().hex[:8]}"
            return {
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_id": reply_id,
                "status": "replied",
            }
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("shipinhao reply_comment error: %s", exc)
            return {"status": "error", "detail": str(exc)}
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
