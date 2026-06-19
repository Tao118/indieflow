"""多平台评论 RPA 模块。

为抖音、小红书、B站提供统一的评论导出与批量回复能力，基于 Playwright 模拟
真人在各平台创作者中心操作评论管理页。

设计要点：
- 统一接口：export_comments / reply_comments 两个顶层函数 + 工厂类分发
- 真人频率模拟：复用 RPAController，每条回复间随机延迟 3-8 秒
- 批量上限：每批最多 30 条回复，超出截断
- 错误降级：单条失败不影响整批，最终聚合返回 {total, replied, failed, details}
- Playwright 优雅导入：开发环境未安装时返回错误而非崩溃

评论数据格式：
    {
        "username": "用户A",
        "comment_text": "评论内容",
        "comment_id": "123456",
        "video_title": "视频标题",
        "publish_time": "2024-01-01 12:00:00"
    }

回复数据格式：
    {
        "username": "用户A",
        "comment_text": "原评论内容",
        "reply_message": "AI生成的回复"
    }
"""
from __future__ import annotations

import asyncio
import logging
import random
import uuid
from abc import ABC, abstractmethod
from typing import Any, Optional

from app.services.rpa_controller import RPAController

logger = logging.getLogger(__name__)

# Playwright 优雅导入：开发环境可能未安装浏览器
try:
    from playwright.async_api import async_playwright  # noqa: F401

    _PLAYWRIGHT_AVAILABLE = True
except Exception:  # noqa: BLE001 - 降级
    async_playwright = None  # type: ignore[assignment]
    _PLAYWRIGHT_AVAILABLE = False


# 每批最多回复条数
BATCH_REPLY_LIMIT = 30
# 回复间随机延迟范围（秒），模拟人工频率
REPLY_DELAY_MIN = 3.0
REPLY_DELAY_MAX = 8.0
# 滚动加载最大轮数（防止无限滚动）
MAX_SCROLL_ROUNDS = 20
# 单轮滚动后等待加载时间（毫秒）
SCROLL_WAIT_MS = 1500


class BaseCommentRPA(ABC):
    """评论 RPA 抽象基类。

    定义统一的评论导出与批量回复接口，各平台子类实现具体 DOM 操作。
    通用能力（浏览器生命周期、cookie 注入、随机延迟、批次截断）在基类提供。
    """

    platform_name: str = "base"
    # 创作者中心评论管理页 URL，子类覆盖
    CREATOR_URL: str = ""

    def __init__(
        self,
        browser: Any = None,
        rpa_controller: Optional[RPAController] = None,
    ) -> None:
        """初始化评论 RPA。

        Args:
            browser: 可注入的 Playwright Browser 实例（便于测试）。
                为 None 时由 RPA 自行启动浏览器。
            rpa_controller: RPA 频率控制器，未注入时使用默认实例。
        """
        self._browser = browser
        self._playwright_ctx: Any = None
        self._rpa_controller = rpa_controller or RPAController()

    # ------------------------------------------------------------------
    # 抽象接口
    # ------------------------------------------------------------------
    @abstractmethod
    async def export_comments(
        self, video_title: str, account_credentials: dict
    ) -> list[dict]:
        """导出指定视频的全部评论。

        Args:
            video_title: 视频标题（用于在评论管理页搜索定位）。
            account_credentials: 账号凭据，含 cookies 等登录态。

        Returns:
            评论 dict 列表，每条形如
            {username, comment_text, comment_id, video_title, publish_time}。
        """
        raise NotImplementedError

    @abstractmethod
    async def reply_comments(
        self, replies: list[dict], account_credentials: dict
    ) -> dict:
        """批量回复评论。

        Args:
            replies: 回复 dict 列表，每条含 username / comment_text / reply_message。
            account_credentials: 账号凭据。

        Returns:
            {total, replied, failed, details} 汇总结果。
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # 通用辅助方法
    # ------------------------------------------------------------------
    async def _open_page(self, account_credentials: dict) -> Any:
        """启动浏览器、注入 cookies 并打开评论管理页。

        Args:
            account_credentials: 账号凭据，含 cookies。

        Returns:
            Playwright Page 对象。

        Raises:
            RuntimeError: Playwright 不可用或启动失败时抛出。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            raise RuntimeError("playwright not installed")

        if self._browser is not None:
            # 测试注入的 browser
            page = await self._browser.new_page()
        else:
            self._playwright_ctx = await async_playwright().start()
            browser = await self._playwright_ctx.chromium.launch(headless=False)
            page = await browser.new_page()

        # 注入 cookies
        await self._inject_cookies(page, account_credentials)

        # 打开评论管理页
        await page.goto(self.CREATOR_URL, wait_until="domcontentloaded")
        await page.wait_for_timeout(SCROLL_WAIT_MS)
        return page

    async def _inject_cookies(
        self, page: Any, account_credentials: dict
    ) -> None:
        """将 account_credentials 中的 cookies 注入浏览器上下文。

        支持两种格式：
        - account_credentials["cookies"] 为 dict 时，转为 Playwright cookie 列表
        - account_credentials["cookie_list"] 为 list 时，直接使用

        Args:
            page: Playwright Page 对象。
            account_credentials: 账号凭据。
        """
        cookies_dict = account_credentials.get("cookies", {})
        cookie_list = account_credentials.get("cookie_list", [])

        # 优先使用 cookie_list（已是 Playwright 格式）
        if cookie_list:
            try:
                await page.context.add_cookies(cookie_list)
                return
            except Exception as exc:  # noqa: BLE001
                logger.debug("注入 cookie_list 失败: %s", exc)

        # 从 dict 构造 Playwright cookie 列表
        if cookies_dict:
            play_cookies = [
                {
                    "name": name,
                    "value": str(value),
                    "domain": self._cookie_domain(),
                    "path": "/",
                }
                for name, value in cookies_dict.items()
            ]
            try:
                await page.context.add_cookies(play_cookies)
            except Exception as exc:  # noqa: BLE001
                logger.debug("注入 cookies dict 失败: %s", exc)

    def _cookie_domain(self) -> str:
        """返回该平台 cookie 的 domain，子类可覆盖。"""
        return ".com"

    async def _close_page(self, page: Any) -> None:
        """关闭页面与 playwright 上下文（如有）。"""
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

    async def _random_reply_delay(self) -> float:
        """回复间随机延迟 3-8 秒，模拟人工频率。

        Returns:
            实际等待的秒数。
        """
        delay = random.uniform(REPLY_DELAY_MIN, REPLY_DELAY_MAX)
        await asyncio.sleep(delay)
        return delay

    @staticmethod
    def _truncate_batch(replies: list[dict]) -> list[dict]:
        """截断回复批次至 BATCH_REPLY_LIMIT。

        Args:
            replies: 原始回复列表。

        Returns:
            截断后的列表（最多 BATCH_REPLY_LIMIT 条）。
        """
        if len(replies) > BATCH_REPLY_LIMIT:
            logger.warning(
                "回复批次 %d 条超过上限 %d，仅处理前 %d 条",
                len(replies),
                BATCH_REPLY_LIMIT,
                BATCH_REPLY_LIMIT,
            )
            return replies[:BATCH_REPLY_LIMIT]
        return replies

    async def _scroll_load_all(self, page: Any, extractor_js: str) -> list[dict]:
        """滚动加载全部评论直到数量稳定。

        Args:
            page: Playwright Page 对象。
            extractor_js: 提取评论的 JavaScript 表达式字符串。

        Returns:
            全部评论 dict 列表。
        """
        all_comments: list[dict] = []
        for round_idx in range(MAX_SCROLL_ROUNDS):
            # 提取当前页面评论
            try:
                current = await page.evaluate(extractor_js)
            except Exception as exc:  # noqa: BLE001
                logger.debug("提取评论失败 round=%d: %s", round_idx, exc)
                current = []

            # 去重合并（按 comment_id，无 id 时按 username+text）
            seen_ids = {c.get("comment_id") for c in all_comments if c.get("comment_id")}
            seen_keys = {
                (c.get("username", ""), c.get("comment_text", ""))
                for c in all_comments
            }
            for item in current or []:
                cid = item.get("comment_id", "")
                key = (item.get("username", ""), item.get("comment_text", ""))
                if cid and cid in seen_ids:
                    continue
                if not cid and key in seen_keys:
                    continue
                all_comments.append(item)
                if cid:
                    seen_ids.add(cid)
                seen_keys.add(key)

            # 滚动加载更多
            before_height = await page.evaluate("document.body.scrollHeight")
            await self._rpa_controller.human_like_scroll(page, 800)
            await page.wait_for_timeout(SCROLL_WAIT_MS)
            after_height = await page.evaluate("document.body.scrollHeight")

            # 高度不再增长，认为已加载完毕（首轮也允许退出：
            # 已在上方提取过评论，滚动后无新增内容即可停止）
            if after_height <= before_height:
                logger.info(
                    "%s 滚动加载完成，共 %d 条评论",
                    self.platform_name,
                    len(all_comments),
                )
                break

        return all_comments

    def _build_reply_result(
        self, total: int, details: list[dict]
    ) -> dict:
        """构造批量回复汇总结果。

        Args:
            total: 总回复条数。
            details: 每条回复的结果详情列表。

        Returns:
            {total, replied, failed, details}
        """
        replied = sum(1 for d in details if d.get("status") == "replied")
        failed = total - replied
        return {
            "total": total,
            "replied": replied,
            "failed": failed,
            "details": details,
        }


# ----------------------------------------------------------------------
# 抖音评论 RPA
# ----------------------------------------------------------------------
class DouyinCommentRPA(BaseCommentRPA):
    """抖音评论 RPA。

    通过 Playwright 打开 creator.douyin.com 评论管理页，搜索指定视频，
    滚动加载全部评论并导出为结构化 JSON。
    """

    platform_name = "douyin"
    CREATOR_URL = "https://creator.douyin.com/creator-micro/comment/manage"

    def _cookie_domain(self) -> str:
        return ".douyin.com"

    async def export_comments(
        self, video_title: str, account_credentials: dict
    ) -> list[dict]:
        """导出抖音指定视频的全部评论。

        流程：
        1. 启动浏览器并注入 cookies
        2. 打开评论管理页
        3. 搜索指定视频标题
        4. 滚动加载全部评论
        5. 解析为结构化 JSON 返回

        Args:
            video_title: 视频标题。
            account_credentials: 账号凭据。

        Returns:
            评论 dict 列表；Playwright 不可用时返回错误列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法导出抖音评论")
            return [{"status": "error", "detail": "playwright not installed"}]

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            # 搜索指定视频
            await self._search_video(page, video_title)

            # 滚动加载全部评论
            extractor_js = self._build_comment_extractor_js(video_title)
            comments = await self._scroll_load_all(page, extractor_js)

            logger.info("抖音导出评论 %d 条，视频: %s", len(comments), video_title)
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("抖音导出评论异常: %s", exc)
            return [{"status": "error", "detail": str(exc)}]
        finally:
            await self._close_page(page)

    async def _search_video(self, page: Any, video_title: str) -> None:
        """在评论管理页搜索指定视频。

        Args:
            page: Playwright Page 对象。
            video_title: 视频标题关键词。
        """
        # 抖音评论管理页的视频筛选/搜索框（多种选择器兜底）
        search_selectors = [
            "input[placeholder*='搜索']",
            "input[placeholder*='视频']",
            "input.search-input",
            "#search-input",
        ]
        for selector in search_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, video_title
                    )
                    await page.keyboard.press("Enter")
                    await page.wait_for_timeout(SCROLL_WAIT_MS)
                    return
            except Exception as exc:  # noqa: BLE001
                logger.debug("抖音搜索视频选择器 %s 失败: %s", selector, exc)
                continue
        logger.warning("抖音未找到视频搜索框，按默认评论列表导出")

    @staticmethod
    def _build_comment_extractor_js(video_title: str) -> str:
        """构造抖音评论提取 JavaScript。

        在浏览器上下文中执行，遍历评论 DOM 节点提取结构化数据。

        Args:
            video_title: 当前视频标题，注入到每条评论的 video_title 字段。

        Returns:
            可被 page.evaluate 执行的 JavaScript 字符串。
        """
        # 注意：video_title 需要转义单引号
        safe_title = video_title.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const comments = [];
            // 抖音评论项选择器（多种兜底）
            const selectors = [
                '.comment-item',
                '[class*="comment-list"] > div',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            items.forEach(item => {{
                const username = (
                    item.querySelector('.username, .user-name, [class*="author"], [class*="user"]')
                )?.textContent?.trim() || '';
                const text = (
                    item.querySelector('.comment-text, .content, [class*="content"], [class*="text"]')
                )?.textContent?.trim() || '';
                const cid = (
                    item.getAttribute('data-id') ||
                    item.getAttribute('data-comment-id') ||
                    item.getAttribute('id') ||
                    ''
                );
                const time = (
                    item.querySelector('.time, .date, [class*="time"], [class*="date"]')
                )?.textContent?.trim() || '';
                if (username || text) {{
                    comments.push({{
                        username: username,
                        comment_text: text,
                        comment_id: String(cid),
                        video_title: '{safe_title}',
                        publish_time: time
                    }});
                }}
            }});
            return comments;
        }}
        """

    async def reply_comments(
        self, replies: list[dict], account_credentials: dict
    ) -> dict:
        """批量回复抖音评论。

        流程：
        1. 截断批次至 30 条
        2. 打开评论管理页
        3. 逐条匹配评论（username + comment_text）
        4. 点击回复按钮 → 输入文案 → 点击发送
        5. 每条间随机延迟 3-8 秒

        Args:
            replies: 回复列表。
            account_credentials: 账号凭据。

        Returns:
            {total, replied, failed, details}
        """
        batch = self._truncate_batch(replies)
        total = len(batch)
        details: list[dict] = []

        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法回复抖音评论")
            for item in batch:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": "playwright not installed",
                    }
                )
            return self._build_reply_result(total, details)

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            for idx, item in enumerate(batch):
                username = item.get("username", "")
                comment_text = item.get("comment_text", "")
                reply_message = item.get("reply_message", "")

                try:
                    success = await self._reply_single(
                        page, username, comment_text, reply_message
                    )
                    if success:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "replied",
                                "reply_id": f"rpa_reply_{uuid.uuid4().hex[:8]}",
                            }
                        )
                    else:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "failed",
                                "detail": "未匹配到评论或回复操作失败",
                            }
                        )
                except Exception as exc:  # noqa: BLE001 - 单条失败不影响整批
                    logger.exception(
                        "抖音回复第 %d 条评论异常: %s", idx + 1, exc
                    )
                    details.append(
                        {
                            "username": username,
                            "comment_text": comment_text,
                            "status": "error",
                            "detail": str(exc),
                        }
                    )

                # 非最后一条时随机延迟 3-8 秒
                if idx < total - 1:
                    delay = await self._random_reply_delay()
                    logger.debug("抖音回复间延迟 %.2fs", delay)

            return self._build_reply_result(total, details)
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("抖音批量回复异常: %s", exc)
            # 已处理的 details 保留，剩余标记为 error
            for item in batch[len(details):]:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
            return self._build_reply_result(total, details)
        finally:
            await self._close_page(page)

    async def _reply_single(
        self,
        page: Any,
        username: str,
        comment_text: str,
        reply_message: str,
    ) -> bool:
        """回复单条评论。

        Args:
            page: Playwright Page 对象。
            username: 评论者用户名。
            comment_text: 评论原文。
            reply_message: 回复文案。

        Returns:
            True 表示回复成功；False 表示未匹配或操作失败。
        """
        # 通过 JS 定位匹配的评论项并点击其回复按钮
        match_js = self._build_match_and_click_reply_js(username, comment_text)
        clicked = await page.evaluate(match_js)
        if not clicked:
            return False

        await page.wait_for_timeout(800)

        # 在回复输入框中输入文案（人类模拟打字）
        reply_input_selectors = [
            "textarea[placeholder*='回复']",
            "div[contenteditable='true']",
            "input[placeholder*='回复']",
            ".reply-input textarea",
        ]
        typed = False
        for selector in reply_input_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, reply_message
                    )
                    typed = True
                    break
            except Exception as exc:  # noqa: BLE001
                logger.debug("抖音回复输入框 %s 失败: %s", selector, exc)
                continue

        if not typed:
            return False

        # 点击发送按钮
        send_selectors = [
            "button:has-text('发送')",
            "button:has-text('回复')",
            ".reply-btn",
            "button.send-btn",
        ]
        for selector in send_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await page.wait_for_timeout(800)
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.debug("抖音发送按钮 %s 失败: %s", selector, exc)
                continue

        # 兜底：按 Enter 发送
        try:
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(800)
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _build_match_and_click_reply_js(
        username: str, comment_text: str
    ) -> str:
        """构造匹配评论并点击回复按钮的 JavaScript。

        Args:
            username: 评论者用户名。
            comment_text: 评论原文。

        Returns:
            JavaScript 字符串，执行后返回布尔值表示是否成功点击。
        """
        safe_user = username.replace("\\", "\\\\").replace("'", "\\'")
        safe_text = comment_text.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const targetUser = '{safe_user}';
            const targetText = '{safe_text}';
            const selectors = [
                '.comment-item',
                '[class*="comment-list"] > div',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            for (const item of items) {{
                const u = (item.querySelector(
                    '.username, .user-name, [class*="author"], [class*="user"]'
                ))?.textContent?.trim() || '';
                const t = (item.querySelector(
                    '.comment-text, .content, [class*="content"], [class*="text"]'
                ))?.textContent?.trim() || '';
                // 用户名与评论内容均匹配（评论内容支持前缀匹配以兼容截断）
                if (u === targetUser && (t === targetText || t.includes(targetText) || targetText.includes(t))) {{
                    // 点击回复按钮
                    const replyBtn = item.querySelector(
                        'button:has-text("回复"), [class*="reply"], .reply-btn'
                    );
                    if (replyBtn) {{
                        replyBtn.click();
                        return true;
                    }}
                }}
            }}
            return false;
        }}
        """


# ----------------------------------------------------------------------
# 小红书评论 RPA
# ----------------------------------------------------------------------
class XiaohongshuCommentRPA(BaseCommentRPA):
    """小红书评论 RPA。

    通过 Playwright 打开 creator.xiaohongshu.com 评论管理页，
    采集评论数据并支持批量回复。
    """

    platform_name = "xiaohongshu"
    CREATOR_URL = "https://creator.xiaohongshu.com/comment"

    def _cookie_domain(self) -> str:
        return ".xiaohongshu.com"

    async def export_comments(
        self, video_title: str, account_credentials: dict
    ) -> list[dict]:
        """导出小红书指定笔记的全部评论。

        流程：
        1. 启动浏览器并注入 cookies
        2. 打开评论管理页
        3. 搜索指定笔记
        4. 滚动加载全部评论
        5. 解析为结构化 JSON 返回

        Args:
            video_title: 笔记标题。
            account_credentials: 账号凭据。

        Returns:
            评论 dict 列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法导出小红书评论")
            return [{"status": "error", "detail": "playwright not installed"}]

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            # 搜索指定笔记
            await self._search_note(page, video_title)

            # 滚动加载全部评论
            extractor_js = self._build_comment_extractor_js(video_title)
            comments = await self._scroll_load_all(page, extractor_js)

            logger.info("小红书导出评论 %d 条，笔记: %s", len(comments), video_title)
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("小红书导出评论异常: %s", exc)
            return [{"status": "error", "detail": str(exc)}]
        finally:
            await self._close_page(page)

    async def _search_note(self, page: Any, video_title: str) -> None:
        """在评论管理页搜索指定笔记。

        Args:
            page: Playwright Page 对象。
            video_title: 笔记标题关键词。
        """
        search_selectors = [
            "input[placeholder*='搜索']",
            "input[placeholder*='笔记']",
            "input.search-input",
            "#search-input",
        ]
        for selector in search_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, video_title
                    )
                    await page.keyboard.press("Enter")
                    await page.wait_for_timeout(SCROLL_WAIT_MS)
                    return
            except Exception as exc:  # noqa: BLE001
                logger.debug("小红书搜索笔记选择器 %s 失败: %s", selector, exc)
                continue
        logger.warning("小红书未找到笔记搜索框，按默认评论列表导出")

    @staticmethod
    def _build_comment_extractor_js(video_title: str) -> str:
        """构造小红书评论提取 JavaScript。"""
        safe_title = video_title.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const comments = [];
            const selectors = [
                '.comment-item',
                '[class*="comment"] > div',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            items.forEach(item => {{
                const username = (
                    item.querySelector('.username, .user-name, [class*="author"], [class*="user"]')
                )?.textContent?.trim() || '';
                const text = (
                    item.querySelector('.comment-text, .content, [class*="content"], [class*="text"]')
                )?.textContent?.trim() || '';
                const cid = (
                    item.getAttribute('data-id') ||
                    item.getAttribute('data-comment-id') ||
                    item.getAttribute('id') ||
                    ''
                );
                const time = (
                    item.querySelector('.time, .date, [class*="time"], [class*="date"]')
                )?.textContent?.trim() || '';
                if (username || text) {{
                    comments.push({{
                        username: username,
                        comment_text: text,
                        comment_id: String(cid),
                        video_title: '{safe_title}',
                        publish_time: time
                    }});
                }}
            }});
            return comments;
        }}
        """

    async def reply_comments(
        self, replies: list[dict], account_credentials: dict
    ) -> dict:
        """批量回复小红书评论。

        Args:
            replies: 回复列表。
            account_credentials: 账号凭据。

        Returns:
            {total, replied, failed, details}
        """
        batch = self._truncate_batch(replies)
        total = len(batch)
        details: list[dict] = []

        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法回复小红书评论")
            for item in batch:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": "playwright not installed",
                    }
                )
            return self._build_reply_result(total, details)

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            for idx, item in enumerate(batch):
                username = item.get("username", "")
                comment_text = item.get("comment_text", "")
                reply_message = item.get("reply_message", "")

                try:
                    success = await self._reply_single(
                        page, username, comment_text, reply_message
                    )
                    if success:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "replied",
                                "reply_id": f"rpa_reply_{uuid.uuid4().hex[:8]}",
                            }
                        )
                    else:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "failed",
                                "detail": "未匹配到评论或回复操作失败",
                            }
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.exception(
                        "小红书回复第 %d 条评论异常: %s", idx + 1, exc
                    )
                    details.append(
                        {
                            "username": username,
                            "comment_text": comment_text,
                            "status": "error",
                            "detail": str(exc),
                        }
                    )

                if idx < total - 1:
                    delay = await self._random_reply_delay()
                    logger.debug("小红书回复间延迟 %.2fs", delay)

            return self._build_reply_result(total, details)
        except Exception as exc:  # noqa: BLE001
            logger.exception("小红书批量回复异常: %s", exc)
            for item in batch[len(details):]:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
            return self._build_reply_result(total, details)
        finally:
            await self._close_page(page)

    async def _reply_single(
        self,
        page: Any,
        username: str,
        comment_text: str,
        reply_message: str,
    ) -> bool:
        """回复单条小红书评论。"""
        match_js = self._build_match_and_click_reply_js(username, comment_text)
        clicked = await page.evaluate(match_js)
        if not clicked:
            return False

        await page.wait_for_timeout(800)

        reply_input_selectors = [
            "textarea[placeholder*='回复']",
            "div[contenteditable='true']",
            "input[placeholder*='回复']",
            ".reply-input textarea",
        ]
        typed = False
        for selector in reply_input_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, reply_message
                    )
                    typed = True
                    break
            except Exception as exc:  # noqa: BLE001
                logger.debug("小红书回复输入框 %s 失败: %s", selector, exc)
                continue

        if not typed:
            return False

        send_selectors = [
            "button:has-text('发送')",
            "button:has-text('回复')",
            ".reply-btn",
            "button.send-btn",
        ]
        for selector in send_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await page.wait_for_timeout(800)
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.debug("小红书发送按钮 %s 失败: %s", selector, exc)
                continue

        try:
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(800)
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _build_match_and_click_reply_js(
        username: str, comment_text: str
    ) -> str:
        """构造匹配评论并点击回复按钮的 JavaScript。"""
        safe_user = username.replace("\\", "\\\\").replace("'", "\\'")
        safe_text = comment_text.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const targetUser = '{safe_user}';
            const targetText = '{safe_text}';
            const selectors = [
                '.comment-item',
                '[class*="comment"] > div',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            for (const item of items) {{
                const u = (item.querySelector(
                    '.username, .user-name, [class*="author"], [class*="user"]'
                ))?.textContent?.trim() || '';
                const t = (item.querySelector(
                    '.comment-text, .content, [class*="content"], [class*="text"]'
                ))?.textContent?.trim() || '';
                if (u === targetUser && (t === targetText || t.includes(targetText) || targetText.includes(t))) {{
                    const replyBtn = item.querySelector(
                        'button:has-text("回复"), [class*="reply"], .reply-btn'
                    );
                    if (replyBtn) {{
                        replyBtn.click();
                        return true;
                    }}
                }}
            }}
            return false;
        }}
        """


# ----------------------------------------------------------------------
# B站评论 RPA
# ----------------------------------------------------------------------
class BilibiliCommentRPA(BaseCommentRPA):
    """B站评论 RPA。

    通过 Playwright 打开 member.bilibili.com 评论管理页，
    采集评论数据并支持批量回复。
    """

    platform_name = "bilibili"
    CREATOR_URL = "https://member.bilibili.com/platform/upload-manager/article/comment"

    def _cookie_domain(self) -> str:
        return ".bilibili.com"

    async def export_comments(
        self, video_title: str, account_credentials: dict
    ) -> list[dict]:
        """导出B站指定视频的全部评论。

        流程：
        1. 启动浏览器并注入 cookies
        2. 打开评论管理页
        3. 搜索指定视频
        4. 滚动加载全部评论
        5. 解析为结构化 JSON 返回

        Args:
            video_title: 视频标题。
            account_credentials: 账号凭据。

        Returns:
            评论 dict 列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法导出B站评论")
            return [{"status": "error", "detail": "playwright not installed"}]

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            # 搜索指定视频
            await self._search_video(page, video_title)

            # 滚动加载全部评论
            extractor_js = self._build_comment_extractor_js(video_title)
            comments = await self._scroll_load_all(page, extractor_js)

            logger.info("B站导出评论 %d 条，视频: %s", len(comments), video_title)
            return comments
        except Exception as exc:  # noqa: BLE001 - 降级
            logger.exception("B站导出评论异常: %s", exc)
            return [{"status": "error", "detail": str(exc)}]
        finally:
            await self._close_page(page)

    async def _search_video(self, page: Any, video_title: str) -> None:
        """在评论管理页搜索指定视频。

        Args:
            page: Playwright Page 对象。
            video_title: 视频标题关键词。
        """
        search_selectors = [
            "input[placeholder*='搜索']",
            "input[placeholder*='视频']",
            "input.search-input",
            "#search-input",
        ]
        for selector in search_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, video_title
                    )
                    await page.keyboard.press("Enter")
                    await page.wait_for_timeout(SCROLL_WAIT_MS)
                    return
            except Exception as exc:  # noqa: BLE001
                logger.debug("B站搜索视频选择器 %s 失败: %s", selector, exc)
                continue
        logger.warning("B站未找到视频搜索框，按默认评论列表导出")

    @staticmethod
    def _build_comment_extractor_js(video_title: str) -> str:
        """构造B站评论提取 JavaScript。"""
        safe_title = video_title.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const comments = [];
            const selectors = [
                '.comment-item',
                '[class*="reply-item"]',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            items.forEach(item => {{
                const username = (
                    item.querySelector('.username, .user-name, [class*="author"], [class*="user"], .root-reply .user-name')
                )?.textContent?.trim() || '';
                const text = (
                    item.querySelector('.comment-text, .content, [class*="content"], [class*="text"], .reply-content')
                )?.textContent?.trim() || '';
                const cid = (
                    item.getAttribute('data-id') ||
                    item.getAttribute('data-comment-id') ||
                    item.getAttribute('id') ||
                    ''
                );
                const time = (
                    item.querySelector('.time, .date, [class*="time"], [class*="date"], .reply-time')
                )?.textContent?.trim() || '';
                if (username || text) {{
                    comments.push({{
                        username: username,
                        comment_text: text,
                        comment_id: String(cid),
                        video_title: '{safe_title}',
                        publish_time: time
                    }});
                }}
            }});
            return comments;
        }}
        """

    async def reply_comments(
        self, replies: list[dict], account_credentials: dict
    ) -> dict:
        """批量回复B站评论。

        Args:
            replies: 回复列表。
            account_credentials: 账号凭据。

        Returns:
            {total, replied, failed, details}
        """
        batch = self._truncate_batch(replies)
        total = len(batch)
        details: list[dict] = []

        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("playwright 不可用，无法回复B站评论")
            for item in batch:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": "playwright not installed",
                    }
                )
            return self._build_reply_result(total, details)

        page: Any = None
        try:
            page = await self._open_page(account_credentials)

            for idx, item in enumerate(batch):
                username = item.get("username", "")
                comment_text = item.get("comment_text", "")
                reply_message = item.get("reply_message", "")

                try:
                    success = await self._reply_single(
                        page, username, comment_text, reply_message
                    )
                    if success:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "replied",
                                "reply_id": f"rpa_reply_{uuid.uuid4().hex[:8]}",
                            }
                        )
                    else:
                        details.append(
                            {
                                "username": username,
                                "comment_text": comment_text,
                                "status": "failed",
                                "detail": "未匹配到评论或回复操作失败",
                            }
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.exception(
                        "B站回复第 %d 条评论异常: %s", idx + 1, exc
                    )
                    details.append(
                        {
                            "username": username,
                            "comment_text": comment_text,
                            "status": "error",
                            "detail": str(exc),
                        }
                    )

                if idx < total - 1:
                    delay = await self._random_reply_delay()
                    logger.debug("B站回复间延迟 %.2fs", delay)

            return self._build_reply_result(total, details)
        except Exception as exc:  # noqa: BLE001
            logger.exception("B站批量回复异常: %s", exc)
            for item in batch[len(details):]:
                details.append(
                    {
                        "username": item.get("username", ""),
                        "comment_text": item.get("comment_text", ""),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
            return self._build_reply_result(total, details)
        finally:
            await self._close_page(page)

    async def _reply_single(
        self,
        page: Any,
        username: str,
        comment_text: str,
        reply_message: str,
    ) -> bool:
        """回复单条B站评论。"""
        match_js = self._build_match_and_click_reply_js(username, comment_text)
        clicked = await page.evaluate(match_js)
        if not clicked:
            return False

        await page.wait_for_timeout(800)

        reply_input_selectors = [
            "textarea[placeholder*='回复']",
            "div[contenteditable='true']",
            "input[placeholder*='回复']",
            ".reply-input textarea",
        ]
        typed = False
        for selector in reply_input_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await self._rpa_controller.human_like_typing(
                        page, selector, reply_message
                    )
                    typed = True
                    break
            except Exception as exc:  # noqa: BLE001
                logger.debug("B站回复输入框 %s 失败: %s", selector, exc)
                continue

        if not typed:
            return False

        send_selectors = [
            "button:has-text('发送')",
            "button:has-text('回复')",
            ".reply-btn",
            "button.send-btn",
        ]
        for selector in send_selectors:
            try:
                element = await page.query_selector(selector)
                if element is not None:
                    await element.click()
                    await page.wait_for_timeout(800)
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.debug("B站发送按钮 %s 失败: %s", selector, exc)
                continue

        try:
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(800)
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _build_match_and_click_reply_js(
        username: str, comment_text: str
    ) -> str:
        """构造匹配评论并点击回复按钮的 JavaScript。"""
        safe_user = username.replace("\\", "\\\\").replace("'", "\\'")
        safe_text = comment_text.replace("\\", "\\\\").replace("'", "\\'")
        return f"""
        () => {{
            const targetUser = '{safe_user}';
            const targetText = '{safe_text}';
            const selectors = [
                '.comment-item',
                '[class*="reply-item"]',
                '[class*="CommentItem"]',
                '.list-item',
                'tr[class*="comment"]'
            ];
            let items = [];
            for (const sel of selectors) {{
                items = document.querySelectorAll(sel);
                if (items.length > 0) break;
            }}
            for (const item of items) {{
                const u = (item.querySelector(
                    '.username, .user-name, [class*="author"], [class*="user"], .root-reply .user-name'
                ))?.textContent?.trim() || '';
                const t = (item.querySelector(
                    '.comment-text, .content, [class*="content"], [class*="text"], .reply-content'
                ))?.textContent?.trim() || '';
                if (u === targetUser && (t === targetText || t.includes(targetText) || targetText.includes(t))) {{
                    const replyBtn = item.querySelector(
                        'button:has-text("回复"), [class*="reply"], .reply-btn'
                    );
                    if (replyBtn) {{
                        replyBtn.click();
                        return true;
                    }}
                }}
            }}
            return false;
        }}
        """


# ----------------------------------------------------------------------
# 工厂类
# ----------------------------------------------------------------------
class CommentRPAFactory:
    """评论 RPA 工厂类。

    按平台名称创建对应的评论 RPA 实例，调用方无需关心具体实现。
    支持的平台：douyin / xiaohongshu / bilibili。
    """

    # 平台 → RPA 类的映射
    _registry: dict[str, type[BaseCommentRPA]] = {
        "douyin": DouyinCommentRPA,
        "xiaohongshu": XiaohongshuCommentRPA,
        "bilibili": BilibiliCommentRPA,
    }

    @classmethod
    def create(
        cls,
        platform: str,
        browser: Any = None,
        rpa_controller: Optional[RPAController] = None,
    ) -> Optional[BaseCommentRPA]:
        """创建指定平台的评论 RPA 实例。

        Args:
            platform: 平台名称（douyin / xiaohongshu / bilibili）。
            browser: 可注入的 Playwright Browser 实例（便于测试）。
            rpa_controller: RPA 频率控制器。

        Returns:
            评论 RPA 实例；未知平台返回 None。
        """
        rpa_cls = cls._registry.get(platform)
        if rpa_cls is None:
            logger.warning("未知平台 %s，无法创建评论 RPA", platform)
            return None
        return rpa_cls(browser=browser, rpa_controller=rpa_controller)

    @classmethod
    def supported_platforms(cls) -> list[str]:
        """返回支持的平台列表。"""
        return list(cls._registry.keys())

    @classmethod
    def register(
        cls, platform: str, rpa_cls: type[BaseCommentRPA]
    ) -> None:
        """注册新的平台评论 RPA（扩展用）。

        Args:
            platform: 平台名称。
            rpa_cls: 评论 RPA 类。
        """
        cls._registry[platform] = rpa_cls


# ----------------------------------------------------------------------
# 统一接口函数
# ----------------------------------------------------------------------
async def export_comments(
    platform: str, video_title: str, account_credentials: dict
) -> list[dict]:
    """统一评论导出接口。

    通过工厂类按平台分发，调用对应 RPA 实例导出评论。

    Args:
        platform: 平台名称（douyin / xiaohongshu / bilibili）。
        video_title: 视频标题。
        account_credentials: 账号凭据，含 cookies 等登录态。

    Returns:
        评论 dict 列表；平台不支持时返回错误列表。
    """
    rpa = CommentRPAFactory.create(platform)
    if rpa is None:
        return [
            {
                "status": "error",
                "detail": f"不支持的平台: {platform}",
            }
        ]
    return await rpa.export_comments(video_title, account_credentials)


async def reply_comments(
    platform: str, replies: list[dict], account_credentials: dict
) -> dict:
    """统一批量回复接口。

    通过工厂类按平台分发，调用对应 RPA 实例批量回复评论。
    每批最多 30 条，超出截断；每条间随机延迟 3-8 秒。

    Args:
        platform: 平台名称。
        replies: 回复列表，每条含 username / comment_text / reply_message。
        account_credentials: 账号凭据。

    Returns:
        {total, replied, failed, details}；平台不支持时返回错误。
    """
    rpa = CommentRPAFactory.create(platform)
    if rpa is None:
        return {
            "total": len(replies),
            "replied": 0,
            "failed": len(replies),
            "details": [
                {
                    "username": r.get("username", ""),
                    "comment_text": r.get("comment_text", ""),
                    "status": "error",
                    "detail": f"不支持的平台: {platform}",
                }
                for r in replies
            ],
        }
    return await rpa.reply_comments(replies, account_credentials)


__all__ = [
    "BATCH_REPLY_LIMIT",
    "REPLY_DELAY_MIN",
    "REPLY_DELAY_MAX",
    "BaseCommentRPA",
    "DouyinCommentRPA",
    "XiaohongshuCommentRPA",
    "BilibiliCommentRPA",
    "CommentRPAFactory",
    "export_comments",
    "reply_comments",
]
