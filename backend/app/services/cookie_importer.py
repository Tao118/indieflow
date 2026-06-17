"""Cookie 引导导入服务。

为无公开 API 的平台（小红书、B站个人号）提供 Cookie 导入：
1. 解析用户粘贴的 cookie 字符串
2. 验证 cookies 有效性（调用适配器只读 API）
3. 检测 cookies 过期（根据平台响应判断）

设计要点：
- parse_cookie_string / cookies_to_string 为纯函数，便于单元测试。
- validate_cookies 通过 PlatformRegistry 获取适配器，调用 get_post_status
  这一只读 API 验证 cookies 是否有效，不产生写入副作用。
- detect_cookie_expiry 综合状态码与平台特定响应字段判断过期。
"""
from __future__ import annotations

import logging
from typing import Optional

from app.platforms.registry import PlatformRegistry

logger = logging.getLogger(__name__)


# 各平台登录页 URL
_LOGIN_URLS: dict[str, str] = {
    "xiaohongshu": "https://creator.xiaohongshu.com",
    "bilibili": "https://passport.bilibili.com/login",
    "weibo": "https://weibo.com/login.php",
    "douyin": "https://creator.douyin.com",
    "shipinhao": "https://channels.weixin.qq.com",
    "wechat": "https://mp.weixin.qq.com",
}

# 各平台必须的 cookie 键名
_REQUIRED_COOKIES: dict[str, list[str]] = {
    "xiaohongshu": ["web_session", "customer-sso-sid"],
    "bilibili": ["SESSDATA", "bili_jct"],
    "weibo": ["SUB", "SUBP"],
    "douyin": ["sessionid", "ttwid"],
    "shipinhao": ["sessionid"],
    "wechat": ["sess_data"],
}

# 各平台 Cookie 提取步骤指引
_EXTRACTION_STEPS: dict[str, list[str]] = {
    "xiaohongshu": [
        "在浏览器中打开 https://creator.xiaohongshu.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://creator.xiaohongshu.com 下查看",
        "复制 web_session 与 customer-sso-sid 两个键的值",
        "按 key=value; key2=value2 格式粘贴到系统",
    ],
    "bilibili": [
        "在浏览器中打开 https://www.bilibili.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://www.bilibili.com 下查看",
        "复制 SESSDATA 与 bili_jct 两个键的值",
        "按 key=value; key2=value2 格式粘贴到系统",
    ],
    "weibo": [
        "在浏览器中打开 https://weibo.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://weibo.com 下查看",
        "复制 SUB 与 SUBP 两个键的值",
        "按 key=value; key2=value2 格式粘贴到系统",
    ],
    "douyin": [
        "在浏览器中打开 https://creator.douyin.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://creator.douyin.com 下查看",
        "复制 sessionid 与 ttwid 两个键的值",
        "按 key=value; key2=value2 格式粘贴到系统",
    ],
    "shipinhao": [
        "在浏览器中打开 https://channels.weixin.qq.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://channels.weixin.qq.com 下查看",
        "复制 sessionid 键的值",
        "按 key=value 格式粘贴到系统",
    ],
    "wechat": [
        "在浏览器中打开 https://mp.weixin.qq.com 并登录",
        "按 F12 打开开发者工具，切换到 Application（应用）标签",
        "在左侧 Cookies → https://mp.weixin.qq.com 下查看",
        "复制 sess_data 键的值",
        "按 key=value 格式粘贴到系统",
    ],
}

# 过期关键词：响应中出现这些词时判定为 cookies 过期
_EXPIRY_KEYWORDS: tuple[str, ...] = ("login", "redirect", "unauthorized")


class CookieImporter:
    """Cookie 引导导入服务。

    提供从用户粘贴的 cookie 字符串到加密存储前的完整预处理流程：
    解析 → 必填校验 → 适配器验证 → 过期检测。
    """

    # ------------------------------------------------------------------
    # 解析与序列化
    # ------------------------------------------------------------------
    @staticmethod
    def parse_cookie_string(cookie_str: str) -> dict:
        """解析 cookie 字符串为 dict。

        支持 `key1=value1; key2=value2` 与 `key1=value1, key2=value2` 两种分隔符，
        允许 key/value 前后有空格；忽略空行与以 # 开头的注释行。

        Args:
            cookie_str: 用户粘贴的 cookie 字符串。

        Returns:
            {key1: value1, key2: value2, ...}；空字符串返回 {}。
        """
        if not cookie_str:
            return {}

        cookies: dict[str, str] = {}
        # 先按行拆分以处理多行粘贴与注释行
        for line in cookie_str.splitlines():
            stripped_line = line.strip()
            # 忽略空行与注释行
            if not stripped_line or stripped_line.startswith("#"):
                continue
            # 同一行内支持分号或逗号分隔多个 cookie
            # 先统一用分号切，再对每段用逗号切，以兼容混合分隔
            for seg in stripped_line.split(";"):
                for sub in seg.split(","):
                    item = sub.strip()
                    if not item or item.startswith("#"):
                        continue
                    if "=" not in item:
                        continue
                    key, _, value = item.partition("=")
                    key = key.strip()
                    value = value.strip()
                    if not key:
                        continue
                    cookies[key] = value
        return cookies

    @staticmethod
    def cookies_to_string(cookies: dict) -> str:
        """将 dict 序列化为 cookie 字符串。

        Args:
            cookies: {key: value, ...} 字典。

        Returns:
            `key=value; key2=value2` 格式字符串；空 dict 返回空串。
        """
        if not cookies:
            return ""
        return "; ".join(f"{k}={v}" for k, v in cookies.items())

    # ------------------------------------------------------------------
    # 适配器验证
    # ------------------------------------------------------------------
    async def validate_cookies(
        self, platform: str, cookies: dict
    ) -> dict:
        """调用平台适配器只读 API 验证 cookies 有效性。

        通过 PlatformRegistry 获取适配器，构造 cookies 字符串作为 access_token
        传入 adapter.get_post_status（只读 API，不产生写入副作用）。

        Args:
            platform: 平台名称（xiaohongshu / bilibili / ...）。
            cookies: 已解析的 cookies dict。

        Returns:
            {"valid": bool, "message": str, "account_info": dict | None}
            适配器不存在时返回 {"valid": False, "message": "平台未注册"}。
            调用异常时返回 {"valid": False, "message": str(error)}。
        """
        adapter = PlatformRegistry.get(platform)
        if adapter is None:
            return {
                "valid": False,
                "message": "平台未注册",
                "account_info": None,
            }

        cookie_string = self.cookies_to_string(cookies)
        try:
            response = await adapter.get_post_status(
                post_id="test", access_token=cookie_string
            )
        except Exception as exc:  # noqa: BLE001 - 适配器异常统一降级
            logger.warning(
                "validate_cookies adapter error for %s: %s", platform, exc
            )
            return {
                "valid": False,
                "message": str(exc),
                "account_info": None,
            }

        # 适配器返回 error 状态视为无效
        if isinstance(response, dict) and response.get("status") == "error":
            detail = response.get("detail", "cookies 验证失败")
            return {
                "valid": False,
                "message": str(detail),
                "account_info": None,
            }

        # 正常响应：从 metrics / post_id 中提取账号信息占位
        account_info: Optional[dict] = None
        if isinstance(response, dict):
            account_info = {
                "post_id": response.get("post_id", ""),
                "status": response.get("status", ""),
                "metrics": response.get("metrics", {}),
            }

        return {
            "valid": True,
            "message": "cookies 验证通过",
            "account_info": account_info,
        }

    # ------------------------------------------------------------------
    # 过期检测
    # ------------------------------------------------------------------
    @staticmethod
    def detect_cookie_expiry(
        platform: str, response: Optional[dict], status_code: int = 200
    ) -> bool:
        """根据平台响应判断 cookies 是否过期。

        判定规则（任一命中即视为过期）：
        - status_code 为 401 / 403
        - response 序列化文本中出现 login / redirect / unauthorized 关键词
        - 小红书特定：response 中 status_code 为 -100 或 error_code 为 -100
        - B站特定：response 中 code 为 -101（未登录）

        Args:
            platform: 平台名称。
            response: 适配器返回的响应 dict；可为 None。
            status_code: HTTP 状态码，默认 200。

        Returns:
            True 表示 cookies 已过期；False 表示未检测到过期特征。
        """
        # 1. 状态码判定
        if status_code in (401, 403):
            return True

        if not response:
            return False

        # 2. 关键词判定：将 response 整体转小写字符串匹配
        response_text = str(response).lower()
        for keyword in _EXPIRY_KEYWORDS:
            if keyword in response_text:
                return True

        # 3. 小红书特定：-100 错误码
        if platform == "xiaohongshu":
            if response.get("status_code") == -100:
                return True
            if response.get("error_code") == -100:
                return True

        # 4. B站特定：-101 未登录
        if platform == "bilibili":
            if response.get("code") == -101:
                return True

        return False

    # ------------------------------------------------------------------
    # 登录与提取指引
    # ------------------------------------------------------------------
    @staticmethod
    def get_login_url(platform: str) -> str:
        """返回平台登录页 URL。

        Args:
            platform: 平台名称。

        Returns:
            登录页 URL；未知平台返回空串。
        """
        return _LOGIN_URLS.get(platform, "")

    @staticmethod
    def get_extraction_guide(platform: str) -> dict:
        """返回各平台 Cookie 提取指引。

        Args:
            platform: 平台名称。

        Returns:
            {"login_url": str, "steps": list[str], "key_cookies": list[str]}
            未知平台返回 {"login_url": "", "steps": [], "key_cookies": []}。
        """
        return {
            "login_url": _LOGIN_URLS.get(platform, ""),
            "steps": _EXTRACTION_STEPS.get(platform, []),
            "key_cookies": _REQUIRED_COOKIES.get(platform, []),
        }

    @staticmethod
    def check_required_cookies(
        platform: str, cookies: dict
    ) -> tuple[bool, list[str]]:
        """检查 cookies 是否包含该平台必须的键。

        Args:
            platform: 平台名称。
            cookies: 已解析的 cookies dict。

        Returns:
            (all_present, missing_keys)
            - all_present: True 表示所有必须键均存在。
            - missing_keys: 缺失的键名列表；全部存在时为空列表。
        """
        required = _REQUIRED_COOKIES.get(platform, [])
        if not required:
            return True, []
        missing = [k for k in required if k not in cookies]
        return (len(missing) == 0), missing


__all__ = ["CookieImporter"]
