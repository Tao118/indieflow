"""CookieImporter Cookie 引导导入服务单元测试。

覆盖：
- test_parse_cookie_string_basic：`key1=value1; key2=value2` 解析
- test_parse_cookie_string_with_spaces：带空格的 key/value
- test_parse_cookie_string_comma_separated：逗号分隔
- test_parse_cookie_string_empty：空字符串返回 {}
- test_parse_cookie_string_with_comments：忽略 # 注释行
- test_cookies_to_string：dict 转字符串
- test_cookies_to_string_roundtrip：parse → to_string → parse 往返一致
- test_validate_cookies_success：mock 适配器，验证返回 valid=True
- test_validate_cookies_platform_not_registered：未注册平台返回 valid=False
- test_validate_cookies_adapter_error：mock 适配器抛异常，返回 valid=False
- test_detect_cookie_expiry_401：401 状态码 → 过期
- test_detect_cookie_expiry_403：403 状态码 → 过期
- test_detect_cookie_expiry_login_redirect：响应含 "login" → 过期
- test_detect_cookie_expiry_xiaohongshu：小红书 -100 错误码 → 过期
- test_detect_cookie_expiry_bilibili：B站 -101 → 过期
- test_detect_cookie_expiry_normal：正常响应 → 未过期
- test_get_login_url：各平台返回正确 URL
- test_get_extraction_guide：返回包含 login_url、steps、key_cookies
- test_check_required_cookies_all_present：所有必须键存在 → True
- test_check_required_cookies_missing：缺少必须键 → False + missing_keys

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.platforms.registry import PlatformRegistry
from app.services.cookie_importer import CookieImporter


# ---------------------------------------------------------------------------
# parse_cookie_string
# ---------------------------------------------------------------------------
def test_parse_cookie_string_basic() -> None:
    """`key1=value1; key2=value2` 应正确解析为 dict。"""
    result = CookieImporter.parse_cookie_string("key1=value1; key2=value2")
    assert result == {"key1": "value1", "key2": "value2"}


def test_parse_cookie_string_with_spaces() -> None:
    """带空格的 key/value 应被 strip 处理。"""
    result = CookieImporter.parse_cookie_string(
        " key1 = value1 ; key2 = value2 "
    )
    assert result == {"key1": "value1", "key2": "value2"}


def test_parse_cookie_string_comma_separated() -> None:
    """逗号分隔的 cookie 应正确解析。"""
    result = CookieImporter.parse_cookie_string("key1=value1, key2=value2")
    assert result == {"key1": "value1", "key2": "value2"}


def test_parse_cookie_string_empty() -> None:
    """空字符串应返回空 dict。"""
    assert CookieImporter.parse_cookie_string("") == {}
    assert CookieImporter.parse_cookie_string("   ") == {}


def test_parse_cookie_string_with_comments() -> None:
    """以 # 开头的注释行与空行应被忽略。"""
    cookie_str = (
        "# 这是注释行，应被忽略\n"
        "\n"
        "key1=value1\n"
        "# 另一行注释\n"
        "key2=value2; key3=value3"
    )
    result = CookieImporter.parse_cookie_string(cookie_str)
    assert result == {"key1": "value1", "key2": "value2", "key3": "value3"}


def test_parse_cookie_string_mixed_separators() -> None:
    """混合分隔符（分号 + 逗号 + 换行）应正确解析。"""
    cookie_str = "key1=value1; key2=value2, key3=value3\nkey4=value4"
    result = CookieImporter.parse_cookie_string(cookie_str)
    assert result == {
        "key1": "value1",
        "key2": "value2",
        "key3": "value3",
        "key4": "value4",
    }


# ---------------------------------------------------------------------------
# cookies_to_string
# ---------------------------------------------------------------------------
def test_cookies_to_string() -> None:
    """dict 应正确序列化为 `key=value; key2=value2` 格式。"""
    result = CookieImporter.cookies_to_string({"key1": "value1", "key2": "value2"})
    assert result == "key1=value1; key2=value2"


def test_cookies_to_string_empty() -> None:
    """空 dict 应返回空字符串。"""
    assert CookieImporter.cookies_to_string({}) == ""


def test_cookies_to_string_roundtrip() -> None:
    """parse → to_string → parse 往返应保持一致。"""
    original_str = "web_session=abc123; customer-sso-sid=xyz789"
    cookies = CookieImporter.parse_cookie_string(original_str)
    rebuilt_str = CookieImporter.cookies_to_string(cookies)
    reparsed = CookieImporter.parse_cookie_string(rebuilt_str)
    assert reparsed == cookies
    assert reparsed == {"web_session": "abc123", "customer-sso-sid": "xyz789"}


# ---------------------------------------------------------------------------
# validate_cookies
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_validate_cookies_success() -> None:
    """mock 适配器返回正常响应，validate_cookies 应返回 valid=True。"""
    mock_adapter = MagicMock()
    mock_adapter.get_post_status = AsyncMock(
        return_value={
            "post_id": "test",
            "status": "published",
            "metrics": {"views": 100, "likes": 10},
        }
    )

    with patch.object(PlatformRegistry, "get", return_value=mock_adapter):
        importer = CookieImporter()
        result = await importer.validate_cookies(
            "xiaohongshu",
            {"web_session": "abc", "customer-sso-sid": "xyz"},
        )

    assert result["valid"] is True
    assert "验证通过" in result["message"]
    assert result["account_info"] is not None
    assert result["account_info"]["post_id"] == "test"
    assert result["account_info"]["status"] == "published"
    mock_adapter.get_post_status.assert_awaited_once()


@pytest.mark.asyncio
async def test_validate_cookies_platform_not_registered() -> None:
    """未注册平台应返回 valid=False 且 message 为 '平台未注册'。"""
    with patch.object(PlatformRegistry, "get", return_value=None):
        importer = CookieImporter()
        result = await importer.validate_cookies(
            "nonexistent_platform",
            {"key": "value"},
        )

    assert result["valid"] is False
    assert result["message"] == "平台未注册"
    assert result["account_info"] is None


@pytest.mark.asyncio
async def test_validate_cookies_adapter_error() -> None:
    """mock 适配器抛异常，validate_cookies 应返回 valid=False 且 message 含异常信息。"""
    mock_adapter = MagicMock()
    mock_adapter.get_post_status = AsyncMock(
        side_effect=RuntimeError("network timeout")
    )

    with patch.object(PlatformRegistry, "get", return_value=mock_adapter):
        importer = CookieImporter()
        result = await importer.validate_cookies(
            "bilibili",
            {"SESSDATA": "abc", "bili_jct": "xyz"},
        )

    assert result["valid"] is False
    assert "network timeout" in result["message"]
    assert result["account_info"] is None


@pytest.mark.asyncio
async def test_validate_cookies_adapter_returns_error_status() -> None:
    """适配器返回 status=error 时应视为 cookies 无效。"""
    mock_adapter = MagicMock()
    mock_adapter.get_post_status = AsyncMock(
        return_value={
            "post_id": "test",
            "status": "error",
            "metrics": {},
            "detail": "cookies 已失效",
        }
    )

    with patch.object(PlatformRegistry, "get", return_value=mock_adapter):
        importer = CookieImporter()
        result = await importer.validate_cookies(
            "xiaohongshu",
            {"web_session": "expired"},
        )

    assert result["valid"] is False
    assert "cookies 已失效" in result["message"]
    assert result["account_info"] is None


# ---------------------------------------------------------------------------
# detect_cookie_expiry
# ---------------------------------------------------------------------------
def test_detect_cookie_expiry_401() -> None:
    """401 状态码应判定为过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu", {"status": "ok"}, status_code=401
    ) is True


def test_detect_cookie_expiry_403() -> None:
    """403 状态码应判定为过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "bilibili", {"status": "ok"}, status_code=403
    ) is True


def test_detect_cookie_expiry_login_redirect() -> None:
    """响应文本含 'login' / 'redirect' / 'unauthorized' 应判定为过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu", {"message": "please login first"}
    ) is True
    assert CookieImporter.detect_cookie_expiry(
        "weibo", {"location": "redirect to login"}
    ) is True
    assert CookieImporter.detect_cookie_expiry(
        "douyin", {"error": "unauthorized access"}
    ) is True


def test_detect_cookie_expiry_xiaohongshu() -> None:
    """小红书 -100 错误码应判定为过期。"""
    # status_code 字段为 -100
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu", {"status_code": -100, "msg": "未登录"}
    ) is True
    # error_code 字段为 -100
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu", {"error_code": -100, "msg": "未登录"}
    ) is True


def test_detect_cookie_expiry_bilibili() -> None:
    """B站 code=-101（未登录）应判定为过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "bilibili", {"code": -101, "message": "账号未登录"}
    ) is True


def test_detect_cookie_expiry_normal() -> None:
    """正常响应应判定为未过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu",
        {"status": "published", "metrics": {"views": 100}},
        status_code=200,
    ) is False
    assert CookieImporter.detect_cookie_expiry(
        "bilibili",
        {"code": 0, "data": {"stat": {"view": 1000}}},
        status_code=200,
    ) is False


def test_detect_cookie_expiry_none_response() -> None:
    """response 为 None 且状态码正常时应判定为未过期。"""
    assert CookieImporter.detect_cookie_expiry(
        "xiaohongshu", None, status_code=200
    ) is False


# ---------------------------------------------------------------------------
# get_login_url
# ---------------------------------------------------------------------------
def test_get_login_url() -> None:
    """各平台应返回正确的登录页 URL。"""
    assert (
        CookieImporter.get_login_url("xiaohongshu")
        == "https://creator.xiaohongshu.com"
    )
    assert (
        CookieImporter.get_login_url("bilibili")
        == "https://passport.bilibili.com/login"
    )
    assert (
        CookieImporter.get_login_url("weibo") == "https://weibo.com/login.php"
    )
    assert (
        CookieImporter.get_login_url("douyin")
        == "https://creator.douyin.com"
    )
    assert (
        CookieImporter.get_login_url("shipinhao")
        == "https://channels.weixin.qq.com"
    )
    assert (
        CookieImporter.get_login_url("wechat") == "https://mp.weixin.qq.com"
    )
    # 未知平台返回空串
    assert CookieImporter.get_login_url("unknown") == ""


# ---------------------------------------------------------------------------
# get_extraction_guide
# ---------------------------------------------------------------------------
def test_get_extraction_guide() -> None:
    """get_extraction_guide 应返回包含 login_url、steps、key_cookies 的 dict。"""
    guide = CookieImporter.get_extraction_guide("xiaohongshu")
    assert "login_url" in guide
    assert "steps" in guide
    assert "key_cookies" in guide
    assert guide["login_url"] == "https://creator.xiaohongshu.com"
    assert isinstance(guide["steps"], list)
    assert len(guide["steps"]) > 0
    assert guide["key_cookies"] == ["web_session", "customer-sso-sid"]
    # steps 应包含可读的中文指引
    assert any("web_session" in step for step in guide["steps"])

    # B站
    guide_b = CookieImporter.get_extraction_guide("bilibili")
    assert guide_b["key_cookies"] == ["SESSDATA", "bili_jct"]
    assert guide_b["login_url"] == "https://passport.bilibili.com/login"
    assert len(guide_b["steps"]) > 0

    # 未知平台返回空结构
    guide_unknown = CookieImporter.get_extraction_guide("unknown")
    assert guide_unknown == {"login_url": "", "steps": [], "key_cookies": []}


# ---------------------------------------------------------------------------
# check_required_cookies
# ---------------------------------------------------------------------------
def test_check_required_cookies_all_present() -> None:
    """所有必须键存在时应返回 (True, [])。"""
    cookies = {
        "web_session": "abc123",
        "customer-sso-sid": "xyz789",
        "extra_cookie": "ignored",
    }
    all_present, missing = CookieImporter.check_required_cookies(
        "xiaohongshu", cookies
    )
    assert all_present is True
    assert missing == []

    # B站
    cookies_b = {"SESSDATA": "sess", "bili_jct": "jct"}
    all_present_b, missing_b = CookieImporter.check_required_cookies(
        "bilibili", cookies_b
    )
    assert all_present_b is True
    assert missing_b == []


def test_check_required_cookies_missing() -> None:
    """缺少必须键时应返回 (False, missing_keys)。"""
    cookies = {"web_session": "abc123"}  # 缺少 customer-sso-sid
    all_present, missing = CookieImporter.check_required_cookies(
        "xiaohongshu", cookies
    )
    assert all_present is False
    assert "customer-sso-sid" in missing

    # B站缺少两个
    all_present_b, missing_b = CookieImporter.check_required_cookies(
        "bilibili", {}
    )
    assert all_present_b is False
    assert set(missing_b) == {"SESSDATA", "bili_jct"}


def test_check_required_cookies_unknown_platform() -> None:
    """未知平台无必须键约束时应返回 (True, [])。"""
    all_present, missing = CookieImporter.check_required_cookies(
        "unknown_platform", {}
    )
    assert all_present is True
    assert missing == []
