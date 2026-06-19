"""多平台 RPA 数据采集器。

通过 Playwright 模拟真人操作各平台创作者中心，采集视频/笔记统计数据，
统一映射为标准格式输出。覆盖抖音、小红书、B站三个平台。

设计要点：
- 统一接口：collect_video_stats(platform, account_credentials) 返回标准格式列表。
- 真人模拟：复用 RPAController 的节流与人类模拟方法，叠加随机延迟。
- 登录态检测：各平台检测登录失效特征（重定向、错误码、错误文件），失效时通知。
- 下载校验：抖音导出 Excel 文件以 PK 头部魔数校验，区分真实数据与错误 JSON。
- 错误降级：单条/单平台失败不阻塞整体流程，返回空列表或部分结果。

标准数据格式：
    {
        "platform": "douyin",
        "title": "视频标题",
        "publish_date": "2024-01-01",
        "plays": 10000,
        "likes": 500,
        "comments": 100,
        "shares": 50,
        "favorites": 200,
        "ctr": 5.2,
        "avg_duration": 30,
        "finish_rate": 45.0,
    }

Playwright / openpyxl 在开发环境可能未安装，导入失败时优雅降级。
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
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

# openpyxl 优雅导入：用于解析抖音导出的 Excel
try:
    from openpyxl import load_workbook

    _OPENPYXL_AVAILABLE = True
except Exception:  # noqa: BLE001 - 降级
    load_workbook = None  # type: ignore[assignment]
    _OPENPYXL_AVAILABLE = False


# 标准数据格式字段
STANDARD_FIELDS: tuple[str, ...] = (
    "platform",
    "title",
    "publish_date",
    "plays",
    "likes",
    "comments",
    "shares",
    "favorites",
    "ctr",
    "avg_duration",
    "finish_rate",
)

# Excel 文件 PK 头部魔数（xlsx 本质是 ZIP，以 PK\x03\x04 开头）
EXCEL_PK_HEADER: bytes = b"PK\x03\x04"

# 抖音登录失效错误码（BaseResp.StatusCode == 8 表示登录态过期）
DOUYIN_LOGIN_EXPIRED_CODE: int = 8

# 登录态失效通知回调列表（外部可注册通知器，如邮件/钉钉/数据库标记）
_LOGIN_EXPIRED_NOTIFIERS: list = []


class LoginExpiredError(Exception):
    """登录态失效异常。

    各平台检测到登录态失效时抛出，由上层捕获并触发通知。
    """

    def __init__(self, platform: str, detail: str = "") -> None:
        self.platform = platform
        self.detail = detail
        super().__init__(f"平台 {platform} 登录态失效: {detail}")


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def validate_excel_file(file_path: str) -> bool:
    """校验文件是否为有效的 Excel 文件（PK 头部校验）。

    xlsx 文件本质是 ZIP 压缩包，文件头前 4 字节为 PK\\x03\\x04。
    通过头部魔数校验可区分真实 Excel 与登录失效返回的 JSON 错误文件。

    Args:
        file_path: 下载文件路径。

    Returns:
        True 表示是有效 Excel 文件；False 表示文件不存在或头部不匹配。
    """
    try:
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            return False
        with open(path, "rb") as fh:
            header = fh.read(4)
        return header == EXCEL_PK_HEADER
    except Exception as exc:  # noqa: BLE001 - 校验失败统一返回 False
        logger.debug("validate_excel_file 校验异常 path=%s: %s", file_path, exc)
        return False


def detect_douyin_login_expired(file_path: str) -> bool:
    """检测抖音下载文件是否为登录失效错误 JSON。

    抖音数据中心的"导出数据"在登录态失效时会下载一个 JSON 错误文件，
    内容形如 {"BaseResp":{"StatusCode":8}}。StatusCode 为 8 表示登录过期。

    Args:
        file_path: 下载文件路径。

    Returns:
        True 表示检测到登录失效；False 表示文件不存在或非登录失效错误。
    """
    try:
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            return False
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read().strip()
        if not content or not content.startswith("{"):
            return False
        data = json.loads(content)
        # 检查 BaseResp.StatusCode 是否为登录失效错误码
        base_resp = data.get("BaseResp") or {}
        status_code = base_resp.get("StatusCode")
        if status_code == DOUYIN_LOGIN_EXPIRED_CODE:
            return True
        # 兜底：响应文本包含未登录/登录失效关键词
        # 注意：json.dumps 默认转义非 ASCII，content 中中文可能为 \uXXXX 形式，
        # 因此对解析后的 data 取 str() 进行关键词匹配
        text = str(data).lower()
        if "login" in text or "未登录" in text or "登录失效" in text:
            return True
        return False
    except (json.JSONDecodeError, OSError) as exc:
        logger.debug(
            "detect_douyin_login_expired 解析异常 path=%s: %s", file_path, exc
        )
        return False
    except Exception as exc:  # noqa: BLE001 - 其他异常视为非登录失效
        logger.debug(
            "detect_douyin_login_expired 未知异常 path=%s: %s", file_path, exc
        )
        return False


def register_login_expired_notifier(notifier) -> None:
    """注册登录态失效通知器。

    外部模块可注册回调函数，签名形如 async def notifier(platform, detail) 或
    def notifier(platform, detail)。检测到登录失效时会被调用。

    Args:
        notifier: 通知回调函数（同步或异步均可）。
    """
    _LOGIN_EXPIRED_NOTIFIERS.append(notifier)


async def _fire_login_expired_notification(
    platform: str, detail: str = "", account_id: str = ""
) -> None:
    """触发登录态失效通知。

    Args:
        platform: 平台名称。
        detail: 失效详情。
        account_id: 账号标识（可选）。
    """
    message = (
        f"平台 {platform} 登录态失效（账号: {account_id or '未知'}）: {detail}。"
        f"请重新登录并更新 cookies/credentials。"
    )
    logger.warning("登录态失效通知: %s", message)
    for notifier in _LOGIN_EXPIRED_NOTIFIERS:
        try:
            result = notifier(platform=platform, detail=detail, account_id=account_id)
            if asyncio.iscoroutine(result):
                await result
        except Exception as exc:  # noqa: BLE001 - 通知失败不阻塞主流程
            logger.warning("登录态失效通知器执行异常: %s", exc)


# ---------------------------------------------------------------------------
# 采集器抽象基类
# ---------------------------------------------------------------------------
class BaseRPACollector(ABC):
    """RPA 采集器抽象基类。

    子类需实现 collect 方法，完成平台特定的页面操作与数据采集。
    基类提供浏览器生命周期管理、随机延迟、登录态检测、标准格式构造等通用能力。
    """

    platform_name: str = "base"

    def __init__(
        self,
        browser: Any = None,
        rpa_controller: Optional[RPAController] = None,
        download_dir: Optional[str] = None,
        headless: bool = False,
    ) -> None:
        """初始化采集器。

        Args:
            browser: 已构造的 Playwright Browser 实例（测试注入用）；
                为 None 时由采集器自行启动浏览器。
            rpa_controller: RPA 频率控制器；未注入时使用默认实例。
            download_dir: 下载文件目录；未指定时使用临时目录。
            headless: 是否无头模式（自行启动浏览器时生效）。
        """
        self._browser = browser
        self._playwright_ctx = None
        self._rpa_controller = rpa_controller or RPAController()
        self._headless = headless
        # 下载目录：优先使用注入路径，否则用临时目录
        if download_dir:
            self._download_dir = download_dir
            Path(self._download_dir).mkdir(parents=True, exist_ok=True)
        else:
            self._download_dir = tempfile.mkdtemp(prefix="rpa_collect_")

    @abstractmethod
    async def collect(self, account_credentials: dict) -> list[dict]:
        """采集视频/笔记统计数据。

        Args:
            account_credentials: 账号凭据，含 cookies / access_token 等。

        Returns:
            标准格式 dict 列表；失败时返回空列表。
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # 浏览器生命周期
    # ------------------------------------------------------------------
    async def _ensure_browser(self):
        """确保浏览器实例可用，返回 Page 创建用的 browser。

        若注入了 browser 则直接复用；否则启动 Playwright 并打开 chromium。
        """
        if self._browser is not None:
            return self._browser
        if not _PLAYWRIGHT_AVAILABLE:
            raise RuntimeError("playwright 不可用，无法启动浏览器")
        self._playwright_ctx = await async_playwright().start()
        self._browser = await self._playwright_ctx.chromium.launch(
            headless=self._headless
        )
        return self._browser

    async def _close_browser(self) -> None:
        """关闭浏览器与 Playwright 上下文（仅清理自行启动的实例）。"""
        if self._playwright_ctx is not None:
            try:
                if self._browser is not None:
                    await self._browser.close()
            except Exception as exc:  # noqa: BLE001
                logger.debug("关闭浏览器异常: %s", exc)
            try:
                await self._playwright_ctx.stop()
            except Exception as exc:  # noqa: BLE001
                logger.debug("停止 playwright 异常: %s", exc)
            self._playwright_ctx = None
            self._browser = None

    async def _new_context_with_cookies(
        self, browser, account_credentials: dict
    ):
        """创建带 cookies 的浏览器上下文。

        Args:
            browser: Playwright Browser 实例。
            account_credentials: 含 cookies 列表或 cookie_string 的凭据 dict。

        Returns:
            BrowserContext 实例。
        """
        cookies = self._normalize_cookies(account_credentials)
        context = await browser.new_context(
            accept_downloads=True,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
        )
        if cookies:
            await context.add_cookies(cookies)
        return context

    @staticmethod
    def _normalize_cookies(account_credentials: dict) -> list[dict]:
        """将凭据中的 cookies 统一为 Playwright cookie 列表格式。

        支持两种输入：
        - cookies: list[dict]（Playwright 格式，含 name/value/domain/path）
        - cookie_string: str（"k1=v1; k2=v2" 格式，需推断 domain）

        Args:
            account_credentials: 账号凭据 dict。

        Returns:
            Playwright cookie 列表；无 cookies 时返回空列表。
        """
        cookies = account_credentials.get("cookies")
        if isinstance(cookies, list):
            return cookies
        cookie_string = account_credentials.get("cookie_string") or account_credentials.get(
            "cookies_str"
        )
        if not cookie_string:
            return []
        domain = account_credentials.get("domain", ".douyin.com")
        result: list[dict] = []
        for item in str(cookie_string).split(";"):
            item = item.strip()
            if not item or "=" not in item:
                continue
            name, _, value = item.partition("=")
            result.append(
                {
                    "name": name.strip(),
                    "value": value.strip(),
                    "domain": domain,
                    "path": "/",
                }
            )
        return result

    # ------------------------------------------------------------------
    # 真人模拟辅助
    # ------------------------------------------------------------------
    async def _random_delay(
        self, min_sec: float = 2.0, max_sec: float = 8.0
    ) -> float:
        """随机延迟，模拟真人操作频率。

        Args:
            min_sec: 最小延迟秒数。
            max_sec: 最大延迟秒数。

        Returns:
            实际等待秒数。
        """
        delay = random.uniform(min_sec, max_sec)
        await asyncio.sleep(delay)
        return delay

    async def _human_scroll(self, page, distance: int = 300) -> None:
        """模拟人类滚动页面（委托 RPAController）。"""
        try:
            await self._rpa_controller.human_like_scroll(page, distance)
        except Exception as exc:  # noqa: BLE001 - 滚动失败不阻塞
            logger.debug("human_scroll 失败: %s", exc)

    async def _safe_click(self, page, selector: str) -> bool:
        """安全点击元素，失败返回 False 不抛异常。

        Args:
            page: Playwright Page 对象。
            selector: CSS 选择器。

        Returns:
            True 表示点击成功；False 表示元素不存在或点击失败。
        """
        try:
            element = await page.query_selector(selector)
            if element is None:
                return False
            await element.click()
            return True
        except Exception as exc:  # noqa: BLE001 - 点击失败不阻塞
            logger.debug("safe_click 失败 selector=%s: %s", selector, exc)
            return False

    # ------------------------------------------------------------------
    # 登录态检测
    # ------------------------------------------------------------------
    async def _check_login_state(self, page) -> bool:
        """检测当前页面登录态是否有效。

        默认实现：检查 URL 是否包含 login/passport，或页面是否存在登录二维码。
        子类可覆盖以实现平台特定检测逻辑。

        Args:
            page: Playwright Page 对象。

        Returns:
            True 表示登录态有效；False 表示已失效。
        """
        try:
            url = page.url or ""
            url_lower = url.lower()
            # URL 包含登录/护照关键词视为失效
            if any(kw in url_lower for kw in ("login", "passport", "signin")):
                return False
            # 页面存在登录二维码/登录按钮视为失效
            login_selectors = [
                "img[src*='qrcode']",
                "div[class*='login']",
                "button:has-text('登录')",
                "div:has-text('扫码登录')",
            ]
            for selector in login_selectors:
                try:
                    element = await page.query_selector(selector)
                    if element is not None:
                        return False
                except Exception:  # noqa: BLE001
                    continue
            return True
        except Exception as exc:  # noqa: BLE001 - 检测异常视为失效
            logger.debug("check_login_state 异常: %s", exc)
            return False

    async def _verify_login_or_notify(
        self, page, account_id: str = ""
    ) -> bool:
        """校验登录态，失效时触发通知并抛出异常。

        Args:
            page: Playwright Page 对象。
            account_id: 账号标识（用于通知）。

        Returns:
            True 表示登录态有效。

        Raises:
            LoginExpiredError: 登录态失效时抛出。
        """
        if await self._check_login_state(page):
            return True
        await _fire_login_expired_notification(
            platform=self.platform_name,
            detail="页面检测到登录态失效",
            account_id=account_id,
        )
        raise LoginExpiredError(
            platform=self.platform_name, detail="页面登录态失效"
        )

    # ------------------------------------------------------------------
    # 标准格式构造
    # ------------------------------------------------------------------
    @staticmethod
    def _build_standard_record(
        platform: str,
        title: str = "",
        publish_date: str = "",
        plays: int = 0,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
        favorites: int = 0,
        ctr: float = 0.0,
        avg_duration: int = 0,
        finish_rate: float = 0.0,
    ) -> dict:
        """构造标准格式数据记录。

        Args:
            platform: 平台名称。
            title: 视频/笔记标题。
            publish_date: 发布日期（YYYY-MM-DD）。
            plays: 播放量。
            likes: 点赞数。
            comments: 评论数。
            shares: 分享数。
            favorites: 收藏数。
            ctr: 5s 完播率（%）。
            avg_duration: 平均播放时长（秒）。
            finish_rate: 完播率（%）。

        Returns:
            标准格式 dict。
        """
        return {
            "platform": platform,
            "title": title,
            "publish_date": publish_date,
            "plays": int(plays) if plays else 0,
            "likes": int(likes) if likes else 0,
            "comments": int(comments) if comments else 0,
            "shares": int(shares) if shares else 0,
            "favorites": int(favorites) if favorites else 0,
            "ctr": float(ctr) if ctr else 0.0,
            "avg_duration": int(avg_duration) if avg_duration else 0,
            "finish_rate": float(finish_rate) if finish_rate else 0.0,
        }

    @staticmethod
    def _parse_int(value: Any) -> int:
        """安全解析整数值，支持字符串、带单位（万/亿）的数字。

        Args:
            value: 原始值。

        Returns:
            解析后的整数；失败返回 0。
        """
        if value is None:
            return 0
        if isinstance(value, (int, float)):
            return int(value)
        text = str(value).strip()
        if not text:
            return 0
        # 处理"1.2万"、"3.5亿"等中文单位
        # 先提取数字部分，再根据单位换算（兼容"播放 1.2万"等带前缀文本）
        try:
            has_yi = "亿" in text
            has_wan = "万" in text
            cleaned = "".join(c for c in text if c.isdigit() or c in ".-")
            if not cleaned or cleaned in (".", "-", ".-"):
                return 0
            num = float(cleaned)
            if has_yi:
                return int(num * 100_000_000)
            if has_wan:
                return int(num * 10_000)
            return int(num)
        except (ValueError, TypeError):
            return 0

    @staticmethod
    def _parse_float(value: Any) -> float:
        """安全解析浮点数（百分比等），支持去除 % 后缀。

        Args:
            value: 原始值。

        Returns:
            解析后的浮点数；失败返回 0.0。
        """
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().replace("%", "").replace("％", "")
        if not text:
            return 0.0
        try:
            cleaned = "".join(c for c in text if c.isdigit() or c in ".-")
            return float(cleaned) if cleaned else 0.0
        except (ValueError, TypeError):
            return 0.0


# ---------------------------------------------------------------------------
# 抖音 RPA 采集器
# ---------------------------------------------------------------------------
class DouyinRPACollector(BaseRPACollector):
    """抖音 RPA 采集器。

    流程：
        1. 打开 creator.douyin.com/creator-micro/data-center/content
        2. 切换到"投稿列表"tab
        3. 点击"导出数据"按钮
        4. 等待下载 Excel 文件（PK header 校验）
        5. 用 openpyxl 解析 Excel
        6. 检测登录态失效（JSON 错误文件 {"BaseResp":{"StatusCode":8}} 或无文件下载）
        7. 返回标准格式数据列表
    """

    platform_name = "douyin"
    DATA_CENTER_URL = (
        "https://creator.douyin.com/creator-micro/data-center/content"
    )

    # 抖音 Excel 导出列名 → 标准字段的映射（支持多种命名变体）
    COLUMN_MAPPING: dict[str, str] = {
        "标题": "title",
        "视频标题": "title",
        "作品标题": "title",
        "发布时间": "publish_date",
        "发布日期": "publish_date",
        "播放量": "plays",
        "播放数": "plays",
        "点赞": "likes",
        "点赞数": "likes",
        "评论": "comments",
        "评论数": "comments",
        "分享": "shares",
        "分享数": "shares",
        "收藏": "favorites",
        "收藏数": "favorites",
        "完播率": "finish_rate",
        "5秒完播率": "ctr",
        "平均播放时长": "avg_duration",
        "平均播放时长(秒)": "avg_duration",
    }

    async def collect(self, account_credentials: dict) -> list[dict]:
        """采集抖音视频统计数据。

        Args:
            account_credentials: 含 cookies / cookie_string 的凭据 dict。

        Returns:
            标准格式 dict 列表；登录失效或异常时返回空列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("douyin RPA 采集失败: playwright 不可用")
            return []
        if not _OPENPYXL_AVAILABLE:
            logger.warning("douyin RPA 采集失败: openpyxl 不可用")
            return []

        account_id = account_credentials.get("account_id", "")
        page = None
        context = None
        try:
            browser = await self._ensure_browser()
            context = await self._new_context_with_cookies(
                browser, account_credentials
            )
            page = await context.new_page()

            # 1. 打开数据中心
            await page.goto(self.DATA_CENTER_URL, wait_until="domcontentloaded")
            await self._random_delay(3.0, 6.0)
            await self._human_scroll(page, 200)

            # 2. 校验登录态
            await self._verify_login_or_notify(page, account_id)

            # 3. 切换到"投稿列表"tab
            await self._switch_to_post_list_tab(page)
            await self._random_delay(2.0, 4.0)

            # 4. 点击"导出数据"并等待下载
            downloaded_path = await self._export_and_wait_download(page)
            if downloaded_path is None:
                # 无文件下载 → 登录态失效
                await _fire_login_expired_notification(
                    platform=self.platform_name,
                    detail="导出数据后无文件下载，疑似登录态失效",
                    account_id=account_id,
                )
                logger.warning("douyin 导出数据无文件下载，疑似登录态失效")
                return []

            # 5. 检测是否为登录失效错误 JSON
            if detect_douyin_login_expired(downloaded_path):
                await _fire_login_expired_notification(
                    platform=self.platform_name,
                    detail="导出文件为登录失效错误 JSON",
                    account_id=account_id,
                )
                logger.warning("douyin 导出文件为登录失效错误 JSON")
                return []

            # 6. PK 头部校验
            if not validate_excel_file(downloaded_path):
                logger.warning(
                    "douyin 下载文件非有效 Excel（PK 头部校验失败）: %s",
                    downloaded_path,
                )
                return []

            # 7. 解析 Excel
            records = self._parse_excel(downloaded_path)
            logger.info("douyin RPA 采集完成，共 %d 条记录", len(records))
            return records
        except LoginExpiredError:
            return []
        except Exception as exc:  # noqa: BLE001 - 失败不阻塞，返回空列表
            logger.exception("douyin RPA 采集异常: %s", exc)
            return []
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass
            if context is not None:
                try:
                    await context.close()
                except Exception:  # noqa: BLE001
                    pass
            await self._close_browser()

    async def _switch_to_post_list_tab(self, page) -> None:
        """切换到"投稿列表"tab。

        抖音数据中心有"投稿列表"/"作品数据"等 tab，通过文本匹配点击。
        """
        tab_selectors = [
            "div:has-text('投稿列表')",
            "span:has-text('投稿列表')",
            "li:has-text('投稿列表')",
            "[role='tab']:has-text('投稿列表')",
        ]
        for selector in tab_selectors:
            if await self._safe_click(page, selector):
                logger.debug("douyin 切换到投稿列表 tab 成功: %s", selector)
                await self._random_delay(1.0, 2.5)
                return
        logger.warning("douyin 未找到投稿列表 tab，尝试继续")

    async def _export_and_wait_download(
        self, page, timeout_ms: int = 60_000
    ) -> Optional[str]:
        """点击"导出数据"按钮并等待下载完成。

        Args:
            page: Playwright Page 对象。
            timeout_ms: 下载等待超时（毫秒）。

        Returns:
            下载文件路径；无下载或超时返回 None。
        """
        export_selectors = [
            "button:has-text('导出数据')",
            "button:has-text('导出')",
            "span:has-text('导出数据')",
            "div:has-text('导出数据')",
            "[class*='export']:has-text('导出')",
        ]
        # 先尝试点击导出按钮触发下载
        download = None
        for selector in export_selectors:
            try:
                element = await page.query_selector(selector)
                if element is None:
                    continue
                # 监听下载事件并点击
                async with page.expect_download(timeout=timeout_ms) as dl_info:
                    await element.click()
                download = await dl_info.value
                logger.debug("douyin 触发下载成功: %s", selector)
                break
            except Exception as exc:  # noqa: BLE001 - 该选择器未触发下载，尝试下一个
                logger.debug("douyin 导出选择器未触发下载 %s: %s", selector, exc)
                continue

        if download is None:
            return None

        # 保存下载文件到本地
        try:
            filename = download.suggested_filename or "douyin_export.xlsx"
            save_path = str(Path(self._download_dir) / filename)
            await download.save_as(save_path)
            return save_path
        except Exception as exc:  # noqa: BLE001
            logger.exception("douyin 保存下载文件异常: %s", exc)
            return None

    def _parse_excel(self, file_path: str) -> list[dict]:
        """解析抖音导出的 Excel 文件为标准格式列表。

        Args:
            file_path: Excel 文件路径。

        Returns:
            标准格式 dict 列表；解析失败返回空列表。
        """
        if not _OPENPYXL_AVAILABLE:
            return []
        try:
            wb = load_workbook(filename=file_path, read_only=True, data_only=True)
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                return []

            # 第一行作为表头，建立列名 → 索引映射
            header_row = rows[0]
            col_index: dict[str, int] = {}
            for idx, cell in enumerate(header_row):
                if cell is None:
                    continue
                col_name = str(cell).strip()
                # 映射到标准字段名
                standard_field = self.COLUMN_MAPPING.get(col_name)
                if standard_field and standard_field not in col_index:
                    col_index[standard_field] = idx

            records: list[dict] = []
            for row in rows[1:]:
                if row is None or all(c is None for c in row):
                    continue
                # 提取各字段值
                title = self._get_cell(row, col_index, "title", "")
                publish_date = self._format_date(
                    self._get_cell(row, col_index, "publish_date", "")
                )
                plays = self._parse_int(self._get_cell(row, col_index, "plays", 0))
                likes = self._parse_int(self._get_cell(row, col_index, "likes", 0))
                comments = self._parse_int(
                    self._get_cell(row, col_index, "comments", 0)
                )
                shares = self._parse_int(self._get_cell(row, col_index, "shares", 0))
                favorites = self._parse_int(
                    self._get_cell(row, col_index, "favorites", 0)
                )
                ctr = self._parse_float(self._get_cell(row, col_index, "ctr", 0.0))
                avg_duration = self._parse_int(
                    self._get_cell(row, col_index, "avg_duration", 0)
                )
                finish_rate = self._parse_float(
                    self._get_cell(row, col_index, "finish_rate", 0.0)
                )
                # 标题为空且所有指标为 0 时跳过空行
                if not title and not any(
                    [plays, likes, comments, shares, favorites]
                ):
                    continue
                records.append(
                    self._build_standard_record(
                        platform=self.platform_name,
                        title=str(title) if title else "",
                        publish_date=publish_date,
                        plays=plays,
                        likes=likes,
                        comments=comments,
                        shares=shares,
                        favorites=favorites,
                        ctr=ctr,
                        avg_duration=avg_duration,
                        finish_rate=finish_rate,
                    )
                )
            wb.close()
            return records
        except Exception as exc:  # noqa: BLE001 - 解析失败返回空列表
            logger.exception("douyin 解析 Excel 异常: %s", exc)
            return []

    @staticmethod
    def _get_cell(row: tuple, col_index: dict, field: str, default: Any) -> Any:
        """按标准字段名从行中取单元格值。

        Args:
            row: 行数据元组。
            col_index: 标准字段 → 列索引映射。
            field: 标准字段名。
            default: 默认值。

        Returns:
            单元格值；列不存在时返回 default。
        """
        idx = col_index.get(field)
        if idx is None or idx >= len(row):
            return default
        value = row[idx]
        return value if value is not None else default

    @staticmethod
    def _format_date(value: Any) -> str:
        """格式化发布日期为 YYYY-MM-DD。

        支持datetime 对象、字符串（取前 10 位日期部分）。
        """
        if value is None:
            return ""
        # datetime 对象
        if hasattr(value, "strftime"):
            try:
                return value.strftime("%Y-%m-%d")
            except Exception:  # noqa: BLE001
                return str(value)[:10]
        text = str(value).strip()
        if not text:
            return ""
        # 取前 10 位（YYYY-MM-DD）
        return text[:10]


# ---------------------------------------------------------------------------
# 小红书 RPA 采集器
# ---------------------------------------------------------------------------
class XiaohongshuRPACollector(BaseRPACollector):
    """小红书 RPA 采集器。

    流程：
        1. 打开 creator.xiaohongshu.com
        2. 进入数据分析页
        3. 采集笔记数据（播放、点赞、收藏、评论）
        4. 返回标准格式数据列表
    """

    platform_name = "xiaohongshu"
    CREATOR_URL = "https://creator.xiaohongshu.com"
    DATA_ANALYSIS_URL = "https://creator.xiaohongshu.com/creator/notes"

    async def collect(self, account_credentials: dict) -> list[dict]:
        """采集小红书笔记统计数据。

        Args:
            account_credentials: 含 cookies / cookie_string 的凭据 dict。

        Returns:
            标准格式 dict 列表；登录失效或异常时返回空列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("xiaohongshu RPA 采集失败: playwright 不可用")
            return []

        account_id = account_credentials.get("account_id", "")
        page = None
        context = None
        try:
            browser = await self._ensure_browser()
            context = await self._new_context_with_cookies(
                browser, account_credentials
            )
            page = await context.new_page()

            # 1. 打开创作者中心
            await page.goto(self.CREATOR_URL, wait_until="domcontentloaded")
            await self._random_delay(3.0, 6.0)
            await self._human_scroll(page, 200)

            # 2. 校验登录态
            await self._verify_login_or_notify(page, account_id)

            # 3. 进入数据分析/笔记管理页
            await self._enter_data_analysis_page(page)
            await self._random_delay(2.0, 4.0)

            # 4. 采集笔记数据
            records = await self._scrape_notes_data(page)
            logger.info(
                "xiaohongshu RPA 采集完成，共 %d 条记录", len(records)
            )
            return records
        except LoginExpiredError:
            return []
        except Exception as exc:  # noqa: BLE001 - 失败不阻塞
            logger.exception("xiaohongshu RPA 采集异常: %s", exc)
            return []
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass
            if context is not None:
                try:
                    await context.close()
                except Exception:  # noqa: BLE001
                    pass
            await self._close_browser()

    async def _enter_data_analysis_page(self, page) -> None:
        """进入数据分析/笔记管理页。

        尝试直接跳转笔记管理 URL，失败时通过点击导航菜单进入。
        """
        # 直接跳转笔记管理页
        try:
            await page.goto(
                self.DATA_ANALYSIS_URL, wait_until="domcontentloaded"
            )
            await self._random_delay(2.0, 4.0)
            return
        except Exception as exc:  # noqa: BLE001 - 跳转失败尝试点击导航
            logger.debug("xiaohongshu 跳转笔记页失败，尝试导航: %s", exc)

        # 点击导航菜单
        nav_selectors = [
            "a:has-text('笔记管理')",
            "a:has-text('数据分析')",
            "div:has-text('笔记管理')",
            "li:has-text('笔记管理')",
        ]
        for selector in nav_selectors:
            if await self._safe_click(page, selector):
                await self._random_delay(2.0, 4.0)
                return
        logger.warning("xiaohongshu 未找到数据分析入口，尝试在当前页采集")

    async def _scrape_notes_data(self, page) -> list[dict]:
        """采集笔记列表数据。

        通过 DOM 选择器解析笔记卡片，提取标题、发布时间、播放、点赞、收藏、评论。
        滚动加载多页数据。
        """
        records: list[dict] = []
        max_scroll_rounds = 5
        for round_idx in range(max_scroll_rounds):
            # 解析当前页笔记卡片
            round_records = await self._parse_note_cards(page)
            if round_records:
                # 去重（按标题 + 发布日期）
                existing_keys = {
                    (r["title"], r["publish_date"]) for r in records
                }
                for rec in round_records:
                    key = (rec["title"], rec["publish_date"])
                    if key not in existing_keys:
                        records.append(rec)
                        existing_keys.add(key)
            # 滚动加载更多
            await self._human_scroll(page, 500)
            await self._random_delay(1.5, 3.0)
            # 若本轮无新增则提前结束
            if not round_records and round_idx > 0:
                break
        return records

    async def _parse_note_cards(self, page) -> list[dict]:
        """解析当前页可见的笔记卡片。

        小红书笔记卡片通常包含标题、发布时间与各项指标。
        使用 query_selector_all 获取卡片列表后逐个解析。
        """
        records: list[dict] = []
        card_selectors = [
            "div[class*='note-item']",
            "div[class*='NoteCard']",
            "tr[class*='note']",
            "div[class*='content-item']",
        ]
        cards = []
        for selector in card_selectors:
            try:
                cards = await page.query_selector_all(selector)
                if cards:
                    break
            except Exception as exc:  # noqa: BLE001
                logger.debug("xiaohongshu 选择器失败 %s: %s", selector, exc)
                continue

        for card in cards:
            try:
                record = await self._parse_single_note_card(card)
                if record and record["title"]:
                    records.append(record)
            except Exception as exc:  # noqa: BLE001 - 单条失败不阻塞
                logger.debug("xiaohongshu 解析笔记卡片失败: %s", exc)
                continue
        return records

    async def _parse_single_note_card(self, card) -> Optional[dict]:
        """解析单个笔记卡片元素。

        Args:
            card: Playwright ElementHandle。

        Returns:
            标准格式 dict；解析失败返回 None。
        """
        # 提取标题
        title = await self._extract_text(
            card,
            ["[class*='title']", "[class*='Title']", "a", "span[class*='name']"],
        )
        # 若标题含多行（回退到卡片全文时），取首行作为标题
        if title and "\n" in title:
            title = title.split("\n")[0].strip()
        # 提取发布时间
        publish_date = await self._extract_text(
            card,
            ["[class*='time']", "[class*='date']", "[class*='Time']", "time"],
        )
        publish_date = self._format_date(publish_date)
        # 提取各项指标（播放、点赞、收藏、评论）
        plays = await self._extract_metric(card, ["播放", "阅读", "浏览", "view"])
        likes = await self._extract_metric(card, ["点赞", "赞", "like"])
        favorites = await self._extract_metric(card, ["收藏", "fav", "collect"])
        comments = await self._extract_metric(card, ["评论", "comment"])
        shares = await self._extract_metric(card, ["分享", "share"])

        return self._build_standard_record(
            platform=self.platform_name,
            title=title,
            publish_date=publish_date,
            plays=plays,
            likes=likes,
            comments=comments,
            shares=shares,
            favorites=favorites,
        )

    async def _extract_text(
        self, element, selectors: list[str]
    ) -> str:
        """从元素中按选择器优先级提取文本。

        Args:
            element: Playwright ElementHandle。
            selectors: CSS 选择器列表（按优先级）。

        Returns:
            提取的文本；全部失败返回空串。
        """
        for selector in selectors:
            try:
                child = await element.query_selector(selector)
                if child is not None:
                    text = await child.inner_text()
                    if text and text.strip():
                        return text.strip()
            except Exception:  # noqa: BLE001
                continue
        # 兜底：取元素自身文本
        try:
            text = await element.inner_text()
            return text.strip() if text else ""
        except Exception:  # noqa: BLE001
            return ""

    async def _extract_metric(
        self, element, keywords: list[str]
    ) -> int:
        """从元素中按关键词提取指标数值。

        小红书指标通常以"点赞 123"或"123"形式展示，通过文本匹配关键词后解析数字。

        Args:
            element: Playwright ElementHandle。
            keywords: 指标关键词列表（中文/英文）。

        Returns:
            解析后的整数；未找到返回 0。
        """
        try:
            text = await element.inner_text()
        except Exception:  # noqa: BLE001
            return 0
        if not text:
            return 0
        # 按行拆分，查找包含关键词的行
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            for kw in keywords:
                if kw in line:
                    # 提取行内数字部分
                    return self._parse_int(line)
        return 0

    @staticmethod
    def _format_date(value: str) -> str:
        """格式化发布日期为 YYYY-MM-DD。"""
        if not value:
            return ""
        text = str(value).strip()
        # 处理"2024-01-01 12:00:00"格式
        if len(text) >= 10 and text[4] == "-":
            return text[:10]
        # 处理"2024/01/01"格式
        if "/" in text:
            parts = text.split(" ")[0].split("/")
            if len(parts) >= 3:
                return f"{parts[0]}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
        return text[:10] if len(text) >= 10 else text


# ---------------------------------------------------------------------------
# B站 RPA 采集器
# ---------------------------------------------------------------------------
class BilibiliRPACollector(BaseRPACollector):
    """B站 RPA 采集器。

    流程：
        1. 打开 member.bilibili.com
        2. 进入创作首页
        3. 采集视频数据（播放、点赞、投币、收藏、分享）
        4. 返回标准格式数据列表
    """

    platform_name = "bilibili"
    CREATOR_URL = "https://member.bilibili.com"
    HOME_URL = "https://member.bilibili.com/platform/upload-manager/article-and-video-list"

    async def collect(self, account_credentials: dict) -> list[dict]:
        """采集B站视频统计数据。

        Args:
            account_credentials: 含 cookies / cookie_string 的凭据 dict。

        Returns:
            标准格式 dict 列表；登录失效或异常时返回空列表。
        """
        if not _PLAYWRIGHT_AVAILABLE:
            logger.warning("bilibili RPA 采集失败: playwright 不可用")
            return []

        account_id = account_credentials.get("account_id", "")
        page = None
        context = None
        try:
            browser = await self._ensure_browser()
            context = await self._new_context_with_cookies(
                browser, account_credentials
            )
            page = await context.new_page()

            # 1. 打开B站创作平台
            await page.goto(self.CREATOR_URL, wait_until="domcontentloaded")
            await self._random_delay(3.0, 6.0)
            await self._human_scroll(page, 200)

            # 2. 校验登录态
            await self._verify_login_or_notify(page, account_id)

            # 3. 进入创作首页/稿件管理
            await self._enter_creation_homepage(page)
            await self._random_delay(2.0, 4.0)

            # 4. 采集视频数据
            records = await self._scrape_videos_data(page)
            logger.info("bilibili RPA 采集完成，共 %d 条记录", len(records))
            return records
        except LoginExpiredError:
            return []
        except Exception as exc:  # noqa: BLE001 - 失败不阻塞
            logger.exception("bilibili RPA 采集异常: %s", exc)
            return []
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:  # noqa: BLE001
                    pass
            if context is not None:
                try:
                    await context.close()
                except Exception:  # noqa: BLE001
                    pass
            await self._close_browser()

    async def _enter_creation_homepage(self, page) -> None:
        """进入创作首页/稿件管理页。

        尝试直接跳转稿件管理 URL，失败时通过点击导航菜单进入。
        """
        try:
            await page.goto(self.HOME_URL, wait_until="domcontentloaded")
            await self._random_delay(2.0, 4.0)
            return
        except Exception as exc:  # noqa: BLE001 - 跳转失败尝试导航
            logger.debug("bilibili 跳转稿件管理页失败，尝试导航: %s", exc)

        nav_selectors = [
            "a:has-text('稿件管理')",
            "a:has-text('创作首页')",
            "a:has-text('内容管理')",
            "div:has-text('稿件管理')",
            "li:has-text('稿件管理')",
        ]
        for selector in nav_selectors:
            if await self._safe_click(page, selector):
                await self._random_delay(2.0, 4.0)
                return
        logger.warning("bilibili 未找到稿件管理入口，尝试在当前页采集")

    async def _scrape_videos_data(self, page) -> list[dict]:
        """采集视频列表数据。

        通过 DOM 选择器解析视频卡片，提取标题、发布时间、播放、点赞、投币、收藏、分享。
        滚动加载多页数据。
        """
        records: list[dict] = []
        max_scroll_rounds = 5
        for round_idx in range(max_scroll_rounds):
            round_records = await self._parse_video_cards(page)
            if round_records:
                existing_keys = {
                    (r["title"], r["publish_date"]) for r in records
                }
                for rec in round_records:
                    key = (rec["title"], rec["publish_date"])
                    if key not in existing_keys:
                        records.append(rec)
                        existing_keys.add(key)
            await self._human_scroll(page, 500)
            await self._random_delay(1.5, 3.0)
            if not round_records and round_idx > 0:
                break
        return records

    async def _parse_video_cards(self, page) -> list[dict]:
        """解析当前页可见的视频卡片。"""
        records: list[dict] = []
        card_selectors = [
            "tr[class*='video']",
            "div[class*='video-item']",
            "div[class*='VideoCard']",
            "div[class*='content-item']",
            "div[class*='list-item']",
        ]
        cards = []
        for selector in card_selectors:
            try:
                cards = await page.query_selector_all(selector)
                if cards:
                    break
            except Exception as exc:  # noqa: BLE001
                logger.debug("bilibili 选择器失败 %s: %s", selector, exc)
                continue

        for card in cards:
            try:
                record = await self._parse_single_video_card(card)
                if record and record["title"]:
                    records.append(record)
            except Exception as exc:  # noqa: BLE001 - 单条失败不阻塞
                logger.debug("bilibili 解析视频卡片失败: %s", exc)
                continue
        return records

    async def _parse_single_video_card(self, card) -> Optional[dict]:
        """解析单个视频卡片元素。

        B站视频数据包含播放、点赞、投币、收藏、分享。投币映射到 favorites
        之外的额外字段（标准格式无投币字段，计入 favorites 兜底）。
        """
        title = await self._extract_text(
            card,
            [
                "[class*='title']",
                "[class*='Title']",
                "a[class*='title']",
                "a",
                "span[class*='name']",
            ],
        )
        # 若标题含多行（回退到卡片全文时），取首行作为标题
        if title and "\n" in title:
            title = title.split("\n")[0].strip()
        publish_date = await self._extract_text(
            card,
            ["[class*='time']", "[class*='date']", "[class*='Time']", "time"],
        )
        publish_date = self._format_date(publish_date)
        plays = await self._extract_metric(card, ["播放", "view", "play"])
        likes = await self._extract_metric(card, ["点赞", "赞", "like"])
        coins = await self._extract_metric(card, ["投币", "coin"])
        favorites = await self._extract_metric(card, ["收藏", "fav", "collect"])
        comments = await self._extract_metric(card, ["评论", "comment", "reply"])
        shares = await self._extract_metric(card, ["分享", "share", "转发"])

        # 投币数计入收藏（标准格式无独立投币字段，合并到 favorites）
        total_favorites = favorites + coins

        return self._build_standard_record(
            platform=self.platform_name,
            title=title,
            publish_date=publish_date,
            plays=plays,
            likes=likes,
            comments=comments,
            shares=shares,
            favorites=total_favorites,
        )

    async def _extract_text(
        self, element, selectors: list[str]
    ) -> str:
        """从元素中按选择器优先级提取文本。"""
        for selector in selectors:
            try:
                child = await element.query_selector(selector)
                if child is not None:
                    text = await child.inner_text()
                    if text and text.strip():
                        return text.strip()
            except Exception:  # noqa: BLE001
                continue
        try:
            text = await element.inner_text()
            return text.strip() if text else ""
        except Exception:  # noqa: BLE001
            return ""

    async def _extract_metric(
        self, element, keywords: list[str]
    ) -> int:
        """从元素中按关键词提取指标数值。"""
        try:
            text = await element.inner_text()
        except Exception:  # noqa: BLE001
            return 0
        if not text:
            return 0
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            for kw in keywords:
                if kw in line:
                    return self._parse_int(line)
        return 0

    @staticmethod
    def _format_date(value: str) -> str:
        """格式化发布日期为 YYYY-MM-DD。"""
        if not value:
            return ""
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-":
            return text[:10]
        if "/" in text:
            parts = text.split(" ")[0].split("/")
            if len(parts) >= 3:
                return f"{parts[0]}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
        return text[:10] if len(text) >= 10 else text


# ---------------------------------------------------------------------------
# 采集器工厂
# ---------------------------------------------------------------------------
class RPACollectorFactory:
    """RPA 采集器工厂。

    根据 platform 参数返回对应的采集器实例，封装采集器构造细节。
    支持平台：douyin / xiaohongshu / bilibili。
    """

    # 平台 → 采集器类映射
    _COLLECTORS: dict[str, type[BaseRPACollector]] = {
        "douyin": DouyinRPACollector,
        "xiaohongshu": XiaohongshuRPACollector,
        "bilibili": BilibiliRPACollector,
    }

    @classmethod
    def create(
        cls, platform: str, **kwargs: Any
    ) -> Optional[BaseRPACollector]:
        """根据平台名称创建采集器实例。

        Args:
            platform: 平台名称（douyin / xiaohongshu / bilibili）。
            **kwargs: 传递给采集器构造函数的额外参数
                （browser / rpa_controller / download_dir / headless）。

        Returns:
            采集器实例；不支持的平台返回 None。
        """
        collector_cls = cls._COLLECTORS.get(platform)
        if collector_cls is None:
            logger.warning("不支持的 RPA 采集平台: %s", platform)
            return None
        return collector_cls(**kwargs)

    @classmethod
    def supported_platforms(cls) -> list[str]:
        """返回支持的采集平台列表。"""
        return list(cls._COLLECTORS.keys())

    @classmethod
    def is_supported(cls, platform: str) -> bool:
        """判断平台是否支持 RPA 采集。"""
        return platform in cls._COLLECTORS


# ---------------------------------------------------------------------------
# 统一采集接口
# ---------------------------------------------------------------------------
async def collect_video_stats(
    platform: str, account_credentials: dict
) -> list[dict]:
    """统一 RPA 采集接口。

    根据 platform 参数通过工厂创建对应采集器，执行采集并返回标准格式数据列表。
    采集失败（平台不支持、playwright 不可用、登录失效、异常）时返回空列表，
    不抛异常打断调用方流程。

    Args:
        platform: 平台名称（douyin / xiaohongshu / bilibili）。
        account_credentials: 账号凭据 dict，含 cookies / cookie_string /
            account_id / domain 等字段。

    Returns:
        标准格式 dict 列表，每条形如：
        {
            "platform": "douyin",
            "title": "视频标题",
            "publish_date": "2024-01-01",
            "plays": 10000,
            "likes": 500,
            "comments": 100,
            "shares": 50,
            "favorites": 200,
            "ctr": 5.2,
            "avg_duration": 30,
            "finish_rate": 45.0,
        }
        失败时返回空列表。
    """
    if not account_credentials:
        logger.warning("collect_video_stats account_credentials 为空")
        return []

    collector = RPACollectorFactory.create(platform)
    if collector is None:
        logger.warning("collect_video_stats 不支持的平台: %s", platform)
        return []

    try:
        records = await collector.collect(account_credentials)
        if not records:
            logger.info("collect_video_stats 平台 %s 采集无数据", platform)
        return records
    except LoginExpiredError as exc:
        logger.warning("collect_video_stats 平台 %s 登录态失效: %s", platform, exc)
        return []
    except Exception as exc:  # noqa: BLE001 - 兜底降级，返回空列表
        logger.exception(
            "collect_video_stats 平台 %s 采集异常: %s", platform, exc
        )
        return []


__all__ = [
    "STANDARD_FIELDS",
    "EXCEL_PK_HEADER",
    "DOUYIN_LOGIN_EXPIRED_CODE",
    "LoginExpiredError",
    "BaseRPACollector",
    "DouyinRPACollector",
    "XiaohongshuRPACollector",
    "BilibiliRPACollector",
    "RPACollectorFactory",
    "collect_video_stats",
    "validate_excel_file",
    "detect_douyin_login_expired",
    "register_login_expired_notifier",
]
