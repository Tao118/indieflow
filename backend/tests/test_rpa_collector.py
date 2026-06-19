"""多平台 RPA 数据采集器单元测试。

覆盖：
- validate_excel_file：PK 头部校验（有效 xlsx / JSON 错误文件 / 不存在文件）
- detect_douyin_login_expired：登录失效 JSON 检测（StatusCode 8 / login 关键词 / 非 JSON）
- RPACollectorFactory：工厂创建与支持平台
- collect_video_stats：统一采集接口（不支持平台 / 空凭据 / 正常路径）
- DouyinRPACollector：mock Playwright，测试采集/导出/Excel 解析/登录失效
- XiaohongshuRPACollector：mock Playwright，测试笔记数据采集
- BilibiliRPACollector：mock Playwright，测试视频数据采集
- BaseRPACollector 辅助方法：_parse_int / _parse_float / _build_standard_record /
  _normalize_cookies / _check_login_state
- 登录态失效通知机制：register_login_expired_notifier / _fire_login_expired_notification

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.rpa_collector import (
    DOUYIN_LOGIN_EXPIRED_CODE,
    EXCEL_PK_HEADER,
    STANDARD_FIELDS,
    BaseRPACollector,
    BilibiliRPACollector,
    DouyinRPACollector,
    LoginExpiredError,
    RPACollectorFactory,
    XiaohongshuRPACollector,
    _fire_login_expired_notification,
    collect_video_stats,
    detect_douyin_login_expired,
    register_login_expired_notifier,
    validate_excel_file,
)


# ---------------------------------------------------------------------------
# 辅助：构造 mock Playwright 对象
# ---------------------------------------------------------------------------
def _build_mock_element(text: str = "") -> Any:
    """构造 mock Playwright ElementHandle。"""
    element = AsyncMock()
    element.inner_text = AsyncMock(return_value=text)
    element.query_selector = AsyncMock(return_value=None)
    element.click = AsyncMock()
    element.bounding_box = AsyncMock(return_value=None)
    return element


def _build_mock_page(
    url: str = "https://creator.douyin.com/creator-micro/data-center/content",
    query_selector_result: Any = None,
    query_selector_all_result: list | None = None,
) -> Any:
    """构造 mock Playwright Page 对象。"""
    page = AsyncMock()
    page.url = url
    page.goto = AsyncMock()
    page.close = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.query_selector = AsyncMock(return_value=query_selector_result)
    if query_selector_all_result is not None:
        page.query_selector_all = AsyncMock(return_value=query_selector_all_result)
    else:
        page.query_selector_all = AsyncMock(return_value=[])
    page.keyboard = AsyncMock()
    page.mouse = MagicMock()
    page.mouse.wheel = AsyncMock()
    page.mouse.move = AsyncMock()
    page.evaluate = AsyncMock()
    return page


def _build_mock_browser(page: Any = None) -> Any:
    """构造 mock Playwright Browser 与 Context。"""
    if page is None:
        page = _build_mock_page()
    context = AsyncMock()
    context.new_page = AsyncMock(return_value=page)
    context.close = AsyncMock()
    context.add_cookies = AsyncMock()
    browser = AsyncMock()
    browser.new_context = AsyncMock(return_value=context)
    browser.close = AsyncMock()
    return browser


def _no_delay_patch(target_cls: type) -> Any:
    """返回 patch 对象，将 _random_delay 与 _human_scroll 替换为无延迟 mock。"""
    return patch.multiple(
        target_cls,
        _random_delay=AsyncMock(return_value=0.0),
        _human_scroll=AsyncMock(return_value=None),
    )


# ---------------------------------------------------------------------------
# validate_excel_file：PK 头部校验
# ---------------------------------------------------------------------------
def test_validate_excel_file_valid_xlsx(tmp_path: Path) -> None:
    """有效 xlsx 文件（PK 头部）应返回 True。"""
    file_path = tmp_path / "valid.xlsx"
    file_path.write_bytes(EXCEL_PK_HEADER + b"\x00" * 100)
    assert validate_excel_file(str(file_path)) is True


def test_validate_excel_file_json_error_file(tmp_path: Path) -> None:
    """JSON 错误文件（非 PK 头部）应返回 False。"""
    file_path = tmp_path / "error.json"
    file_path.write_text(
        json.dumps({"BaseResp": {"StatusCode": 8}}), encoding="utf-8"
    )
    assert validate_excel_file(str(file_path)) is False


def test_validate_excel_file_nonexistent(tmp_path: Path) -> None:
    """不存在的文件应返回 False。"""
    assert validate_excel_file(str(tmp_path / "nonexistent.xlsx")) is False


def test_validate_excel_file_empty_file(tmp_path: Path) -> None:
    """空文件应返回 False（头部不匹配）。"""
    file_path = tmp_path / "empty.xlsx"
    file_path.write_bytes(b"")
    assert validate_excel_file(str(file_path)) is False


def test_validate_excel_file_text_file(tmp_path: Path) -> None:
    """纯文本文件应返回 False。"""
    file_path = tmp_path / "text.txt"
    file_path.write_text("hello world", encoding="utf-8")
    assert validate_excel_file(str(file_path)) is False


# ---------------------------------------------------------------------------
# detect_douyin_login_expired：登录失效 JSON 检测
# ---------------------------------------------------------------------------
def test_detect_douyin_login_expired_status_code_8(tmp_path: Path) -> None:
    """BaseResp.StatusCode 为 8 应判定为登录失效。"""
    file_path = tmp_path / "error.json"
    file_path.write_text(
        json.dumps({"BaseResp": {"StatusCode": DOUYIN_LOGIN_EXPIRED_CODE}}),
        encoding="utf-8",
    )
    assert detect_douyin_login_expired(str(file_path)) is True


def test_detect_douyin_login_expired_login_keyword(tmp_path: Path) -> None:
    """响应包含 login 关键词应判定为登录失效。"""
    file_path = tmp_path / "error.json"
    file_path.write_text(
        json.dumps({"message": "please login first"}), encoding="utf-8"
    )
    assert detect_douyin_login_expired(str(file_path)) is True


def test_detect_douyin_login_expired_chinese_keyword(tmp_path: Path) -> None:
    """响应包含'未登录'中文关键词应判定为登录失效。"""
    file_path = tmp_path / "error.json"
    file_path.write_text(
        json.dumps({"msg": "用户未登录"}), encoding="utf-8"
    )
    assert detect_douyin_login_expired(str(file_path)) is True


def test_detect_douyin_login_expired_normal_json(tmp_path: Path) -> None:
    """正常 JSON（无登录失效特征）应返回 False。"""
    file_path = tmp_path / "data.json"
    file_path.write_text(
        json.dumps({"data": {"list": [{"title": "视频1"}]}}),
        encoding="utf-8",
    )
    assert detect_douyin_login_expired(str(file_path)) is False


def test_detect_douyin_login_expired_non_json(tmp_path: Path) -> None:
    """非 JSON 文件应返回 False。"""
    file_path = tmp_path / "data.xlsx"
    file_path.write_bytes(EXCEL_PK_HEADER + b"\x00" * 50)
    assert detect_douyin_login_expired(str(file_path)) is False


def test_detect_douyin_login_expired_nonexistent(tmp_path: Path) -> None:
    """不存在的文件应返回 False。"""
    assert detect_douyin_login_expired(str(tmp_path / "no.json")) is False


def test_detect_douyin_login_expired_other_status_code(tmp_path: Path) -> None:
    """StatusCode 非 8 应返回 False。"""
    file_path = tmp_path / "error.json"
    file_path.write_text(
        json.dumps({"BaseResp": {"StatusCode": 0}}), encoding="utf-8"
    )
    assert detect_douyin_login_expired(str(file_path)) is False


# ---------------------------------------------------------------------------
# RPACollectorFactory：工厂
# ---------------------------------------------------------------------------
def test_factory_create_douyin() -> None:
    """工厂应返回 DouyinRPACollector 实例。"""
    collector = RPACollectorFactory.create("douyin")
    assert isinstance(collector, DouyinRPACollector)
    assert collector.platform_name == "douyin"


def test_factory_create_xiaohongshu() -> None:
    """工厂应返回 XiaohongshuRPACollector 实例。"""
    collector = RPACollectorFactory.create("xiaohongshu")
    assert isinstance(collector, XiaohongshuRPACollector)
    assert collector.platform_name == "xiaohongshu"


def test_factory_create_bilibili() -> None:
    """工厂应返回 BilibiliRPACollector 实例。"""
    collector = RPACollectorFactory.create("bilibili")
    assert isinstance(collector, BilibiliRPACollector)
    assert collector.platform_name == "bilibili"


def test_factory_create_unknown_platform() -> None:
    """未知平台应返回 None。"""
    assert RPACollectorFactory.create("unknown") is None
    assert RPACollectorFactory.create("") is None


def test_factory_supported_platforms() -> None:
    """supported_platforms 应返回三个平台。"""
    platforms = RPACollectorFactory.supported_platforms()
    assert "douyin" in platforms
    assert "xiaohongshu" in platforms
    assert "bilibili" in platforms
    assert len(platforms) == 3


def test_factory_is_supported() -> None:
    """is_supported 应正确判断平台支持情况。"""
    assert RPACollectorFactory.is_supported("douyin") is True
    assert RPACollectorFactory.is_supported("xiaohongshu") is True
    assert RPACollectorFactory.is_supported("bilibili") is True
    assert RPACollectorFactory.is_supported("wechat") is False
    assert RPACollectorFactory.is_supported("") is False


def test_factory_create_with_kwargs() -> None:
    """工厂应透传 kwargs 给采集器构造函数。"""
    mock_browser = AsyncMock()
    collector = RPACollectorFactory.create(
        "douyin", browser=mock_browser, headless=True
    )
    assert isinstance(collector, DouyinRPACollector)
    assert collector._browser is mock_browser
    assert collector._headless is True


# ---------------------------------------------------------------------------
# collect_video_stats：统一采集接口
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_collect_video_stats_unsupported_platform() -> None:
    """不支持的平台应返回空列表。"""
    result = await collect_video_stats("unknown", {"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_collect_video_stats_empty_credentials() -> None:
    """空凭据应返回空列表。"""
    result = await collect_video_stats("douyin", {})
    assert result == []


@pytest.mark.asyncio
async def test_collect_video_stats_none_credentials() -> None:
    """None 凭据应返回空列表。"""
    result = await collect_video_stats("douyin", None)  # type: ignore[arg-type]
    assert result == []


@pytest.mark.asyncio
async def test_collect_video_stats_delegates_to_collector() -> None:
    """统一接口应委托给对应采集器的 collect 方法。"""
    expected = [
        {
            "platform": "douyin",
            "title": "测试视频",
            "publish_date": "2024-01-01",
            "plays": 1000,
            "likes": 100,
            "comments": 10,
            "shares": 5,
            "favorites": 20,
            "ctr": 5.0,
            "avg_duration": 30,
            "finish_rate": 45.0,
        }
    ]
    with patch.object(
        DouyinRPACollector, "collect", new_callable=AsyncMock
    ) as mock_collect:
        mock_collect.return_value = expected
        result = await collect_video_stats(
            "douyin", {"cookies": [], "account_id": "test"}
        )
    assert result == expected
    mock_collect.assert_awaited_once()


@pytest.mark.asyncio
async def test_collect_video_stats_collector_exception_returns_empty() -> None:
    """采集器抛异常时应降级返回空列表。"""
    with patch.object(
        DouyinRPACollector, "collect", new_callable=AsyncMock
    ) as mock_collect:
        mock_collect.side_effect = RuntimeError("browser crashed")
        result = await collect_video_stats("douyin", {"cookies": []})
    assert result == []


# ---------------------------------------------------------------------------
# BaseRPACollector 辅助方法
# ---------------------------------------------------------------------------
def test_parse_int_plain_number() -> None:
    """纯数字字符串应正确解析。"""
    assert BaseRPACollector._parse_int("123") == 123
    assert BaseRPACollector._parse_int(456) == 456
    assert BaseRPACollector._parse_int(78.9) == 78


def test_parse_int_with_wan_unit() -> None:
    """带'万'单位应正确换算。"""
    assert BaseRPACollector._parse_int("1.2万") == 12000
    assert BaseRPACollector._parse_int("3万") == 30000


def test_parse_int_with_yi_unit() -> None:
    """带'亿'单位应正确换算。"""
    assert BaseRPACollector._parse_int("1.5亿") == 150000000
    assert BaseRPACollector._parse_int("2亿") == 200000000


def test_parse_int_with_suffix() -> None:
    """带后缀（点赞数、+等）应提取数字部分。"""
    assert BaseRPACollector._parse_int("点赞数 123") == 123
    assert BaseRPACollector._parse_int("123次") == 123


def test_parse_int_empty_or_invalid() -> None:
    """空值或无效值应返回 0。"""
    assert BaseRPACollector._parse_int("") == 0
    assert BaseRPACollector._parse_int(None) == 0
    assert BaseRPACollector._parse_int("abc") == 0


def test_parse_float_plain_number() -> None:
    """纯数字应正确解析为浮点数。"""
    assert BaseRPACollector._parse_float("5.2") == 5.2
    assert BaseRPACollector._parse_float(45) == 45.0


def test_parse_float_with_percent() -> None:
    """带 % 后缀应去除后解析。"""
    assert BaseRPACollector._parse_float("45.0%") == 45.0
    assert BaseRPACollector._parse_float("5.2％") == 5.2


def test_parse_float_empty_or_invalid() -> None:
    """空值或无效值应返回 0.0。"""
    assert BaseRPACollector._parse_float("") == 0.0
    assert BaseRPACollector._parse_float(None) == 0.0
    assert BaseRPACollector._parse_float("abc") == 0.0


def test_build_standard_record_full() -> None:
    """构造标准记录应包含所有字段且类型正确。"""
    record = BaseRPACollector._build_standard_record(
        platform="douyin",
        title="测试视频",
        publish_date="2024-01-01",
        plays=10000,
        likes=500,
        comments=100,
        shares=50,
        favorites=200,
        ctr=5.2,
        avg_duration=30,
        finish_rate=45.0,
    )
    assert record["platform"] == "douyin"
    assert record["title"] == "测试视频"
    assert record["publish_date"] == "2024-01-01"
    assert record["plays"] == 10000
    assert record["likes"] == 500
    assert record["comments"] == 100
    assert record["shares"] == 50
    assert record["favorites"] == 200
    assert record["ctr"] == 5.2
    assert record["avg_duration"] == 30
    assert record["finish_rate"] == 45.0
    for field in STANDARD_FIELDS:
        assert field in record


def test_build_standard_record_defaults() -> None:
    """未提供参数时应使用默认值。"""
    record = BaseRPACollector._build_standard_record(platform="bilibili")
    assert record["platform"] == "bilibili"
    assert record["title"] == ""
    assert record["publish_date"] == ""
    assert record["plays"] == 0
    assert record["likes"] == 0
    assert record["ctr"] == 0.0
    assert record["finish_rate"] == 0.0


def test_normalize_cookies_list_format() -> None:
    """Playwright cookie 列表格式应原样返回。"""
    cookies = [
        {"name": "k1", "value": "v1", "domain": ".douyin.com", "path": "/"}
    ]
    result = BaseRPACollector._normalize_cookies({"cookies": cookies})
    assert result == cookies


def test_normalize_cookies_string_format() -> None:
    """cookie_string 格式应转换为 Playwright 列表。"""
    result = BaseRPACollector._normalize_cookies(
        {
            "cookie_string": "k1=v1; k2=v2",
            "domain": ".xiaohongshu.com",
        }
    )
    assert len(result) == 2
    assert result[0]["name"] == "k1"
    assert result[0]["value"] == "v1"
    assert result[0]["domain"] == ".xiaohongshu.com"
    assert result[1]["name"] == "k2"


def test_normalize_cookies_empty() -> None:
    """无 cookies 应返回空列表。"""
    assert BaseRPACollector._normalize_cookies({}) == []
    assert BaseRPACollector._normalize_cookies({"other": "x"}) == []


def test_normalize_cookies_default_domain() -> None:
    """未指定 domain 时应使用默认 .douyin.com。"""
    result = BaseRPACollector._normalize_cookies({"cookie_string": "k1=v1"})
    assert result[0]["domain"] == ".douyin.com"


# ---------------------------------------------------------------------------
# BaseRPACollector 登录态检测
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_check_login_state_url_with_login_keyword() -> None:
    """URL 含 login 关键词应判定为失效。"""
    collector = DouyinRPACollector()
    page = _build_mock_page(url="https://creator.douyin.com/login")
    result = await collector._check_login_state(page)
    assert result is False


@pytest.mark.asyncio
async def test_check_login_state_url_with_passport() -> None:
    """URL 含 passport 关键词应判定为失效。"""
    collector = DouyinRPACollector()
    page = _build_mock_page(url="https://passport.douyin.com/login")
    result = await collector._check_login_state(page)
    assert result is False


@pytest.mark.asyncio
async def test_check_login_state_normal_url() -> None:
    """正常 URL 且无登录元素应判定为有效。"""
    collector = DouyinRPACollector()
    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/data-center/content",
        query_selector_result=None,
    )
    result = await collector._check_login_state(page)
    assert result is True


@pytest.mark.asyncio
async def test_check_login_state_with_login_element() -> None:
    """页面存在登录元素应判定为失效。"""
    collector = DouyinRPACollector()
    login_element = _build_mock_element("扫码登录")
    page = _build_mock_page(
        url="https://creator.douyin.com/home",
        query_selector_result=login_element,
    )
    result = await collector._check_login_state(page)
    assert result is False


@pytest.mark.asyncio
async def test_verify_login_or_notify_raises_on_expired() -> None:
    """登录态失效时应抛出 LoginExpiredError。"""
    collector = DouyinRPACollector()
    page = _build_mock_page(url="https://creator.douyin.com/login")
    with pytest.raises(LoginExpiredError):
        await collector._verify_login_or_notify(page, "acct_001")


@pytest.mark.asyncio
async def test_verify_login_or_notify_returns_true_when_valid() -> None:
    """登录态有效时应返回 True。"""
    collector = DouyinRPACollector()
    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/home",
        query_selector_result=None,
    )
    result = await collector._verify_login_or_notify(page, "acct_001")
    assert result is True


# ---------------------------------------------------------------------------
# 登录态失效通知机制
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_register_and_fire_login_expired_notifier_sync() -> None:
    """同步通知器应被调用。"""
    calls: list[tuple] = []
    notifier_id = id(calls)

    def notifier(platform: str, detail: str, account_id: str = "") -> None:
        calls.append((platform, detail, account_id))

    register_login_expired_notifier(notifier)
    try:
        await _fire_login_expired_notification(
            platform="douyin", detail="测试失效", account_id="acct_001"
        )
    finally:
        from app.services import rpa_collector

        if notifier in rpa_collector._LOGIN_EXPIRED_NOTIFIERS:
            rpa_collector._LOGIN_EXPIRED_NOTIFIERS.remove(notifier)
    _ = notifier_id

    assert len(calls) == 1
    assert calls[0] == ("douyin", "测试失效", "acct_001")


@pytest.mark.asyncio
async def test_register_and_fire_login_expired_notifier_async() -> None:
    """异步通知器应被 await 调用。"""
    calls: list[tuple] = []

    async def notifier(platform: str, detail: str, account_id: str = "") -> None:
        calls.append((platform, detail, account_id))

    register_login_expired_notifier(notifier)
    try:
        await _fire_login_expired_notification(
            platform="xiaohongshu", detail="异步通知"
        )
    finally:
        from app.services import rpa_collector

        if notifier in rpa_collector._LOGIN_EXPIRED_NOTIFIERS:
            rpa_collector._LOGIN_EXPIRED_NOTIFIERS.remove(notifier)

    assert len(calls) == 1
    assert calls[0][0] == "xiaohongshu"


@pytest.mark.asyncio
async def test_fire_login_expired_notification_notifier_exception_no_block() -> None:
    """通知器抛异常时不应阻塞主流程。"""
    def bad_notifier(platform: str, detail: str, account_id: str = "") -> None:
        raise RuntimeError("通知器内部错误")

    register_login_expired_notifier(bad_notifier)
    try:
        await _fire_login_expired_notification(
            platform="bilibili", detail="测试"
        )
    finally:
        from app.services import rpa_collector

        if bad_notifier in rpa_collector._LOGIN_EXPIRED_NOTIFIERS:
            rpa_collector._LOGIN_EXPIRED_NOTIFIERS.remove(bad_notifier)


# ---------------------------------------------------------------------------
# DouyinRPACollector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_douyin_collect_playwright_unavailable() -> None:
    """playwright 不可用时应返回空列表。"""
    collector = DouyinRPACollector()
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", False):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_douyin_collect_openpyxl_unavailable() -> None:
    """openpyxl 不可用时应返回空列表。"""
    collector = DouyinRPACollector()
    with patch(
        "app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True
    ), patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", False):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_douyin_collect_no_download_returns_empty(tmp_path: Path) -> None:
    """导出数据无文件下载时应返回空列表并触发登录失效通知。"""
    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/data-center/content",
        query_selector_result=None,
    )
    browser = _build_mock_browser(page)
    collector = DouyinRPACollector(browser=browser, download_dir=str(tmp_path))

    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True), \
         _no_delay_patch(DouyinRPACollector):
        result = await collector.collect(
            {"cookies": [], "account_id": "acct_001"}
        )
    assert result == []


@pytest.mark.asyncio
async def test_douyin_collect_login_expired_json_file(tmp_path: Path) -> None:
    """下载到登录失效 JSON 文件时应返回空列表。"""
    error_file = tmp_path / "error.json"
    error_file.write_text(
        json.dumps({"BaseResp": {"StatusCode": DOUYIN_LOGIN_EXPIRED_CODE}}),
        encoding="utf-8",
    )

    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/data-center/content",
        query_selector_result=None,
    )
    browser = _build_mock_browser(page)
    collector = DouyinRPACollector(browser=browser, download_dir=str(tmp_path))

    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True), \
         _no_delay_patch(DouyinRPACollector), \
         patch.object(
             collector,
             "_export_and_wait_download",
             new_callable=AsyncMock,
             return_value=str(error_file),
         ):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_douyin_collect_success(tmp_path: Path) -> None:
    """完整采集流程应返回解析后的标准记录列表。"""
    xlsx_file = tmp_path / "export.xlsx"
    xlsx_file.write_bytes(EXCEL_PK_HEADER + b"\x00" * 100)

    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/data-center/content",
        query_selector_result=None,
    )
    browser = _build_mock_browser(page)
    collector = DouyinRPACollector(browser=browser, download_dir=str(tmp_path))

    expected_records = [
        BaseRPACollector._build_standard_record(
            platform="douyin",
            title="测试视频",
            publish_date="2024-01-01",
            plays=10000,
            likes=500,
        )
    ]
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True), \
         _no_delay_patch(DouyinRPACollector), \
         patch.object(
             collector,
             "_export_and_wait_download",
             new_callable=AsyncMock,
             return_value=str(xlsx_file),
         ), \
         patch.object(
             collector, "_parse_excel", return_value=expected_records
         ):
        result = await collector.collect({"cookies": []})

    assert result == expected_records
    assert len(result) == 1
    assert result[0]["platform"] == "douyin"


@pytest.mark.asyncio
async def test_douyin_collect_invalid_excel_returns_empty(tmp_path: Path) -> None:
    """下载文件 PK 头部校验失败时应返回空列表。"""
    invalid_file = tmp_path / "invalid.xlsx"
    invalid_file.write_bytes(b"NOT_EXCEL" + b"\x00" * 50)

    page = _build_mock_page(
        url="https://creator.douyin.com/creator-micro/data-center/content",
        query_selector_result=None,
    )
    browser = _build_mock_browser(page)
    collector = DouyinRPACollector(browser=browser, download_dir=str(tmp_path))

    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True), \
         _no_delay_patch(DouyinRPACollector), \
         patch.object(
             collector,
             "_export_and_wait_download",
             new_callable=AsyncMock,
             return_value=str(invalid_file),
         ):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_douyin_collect_login_expired_redirect(tmp_path: Path) -> None:
    """页面重定向到登录页时应返回空列表。"""
    page = _build_mock_page(url="https://creator.douyin.com/login")
    browser = _build_mock_browser(page)
    collector = DouyinRPACollector(browser=browser, download_dir=str(tmp_path))

    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True), \
         _no_delay_patch(DouyinRPACollector):
        result = await collector.collect(
            {"cookies": [], "account_id": "acct_002"}
        )
    assert result == []


def test_douyin_parse_excel_with_mock_workbook() -> None:
    """_parse_excel 应正确解析 mock workbook 数据。"""
    collector = DouyinRPACollector()

    mock_ws = MagicMock()
    mock_ws.iter_rows.return_value = [
        ("标题", "发布时间", "播放量", "点赞数", "评论数", "分享数", "收藏数", "完播率", "5秒完播率", "平均播放时长"),
        ("测试视频1", "2024-01-01 10:00:00", 10000, 500, 100, 50, 200, "45.0%", "5.2%", 30),
        ("测试视频2", "2024-01-02", "1.2万", "1万", 200, 30, 100, "50.0%", "6.0%", 25),
    ]
    mock_wb = MagicMock()
    mock_wb.active = mock_ws
    mock_wb.close = MagicMock()

    with patch(
        "app.services.rpa_collector.load_workbook", return_value=mock_wb
    ), patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True):
        records = collector._parse_excel("/fake/path.xlsx")

    assert len(records) == 2
    assert records[0]["title"] == "测试视频1"
    assert records[0]["publish_date"] == "2024-01-01"
    assert records[0]["plays"] == 10000
    assert records[0]["likes"] == 500
    assert records[0]["comments"] == 100
    assert records[0]["shares"] == 50
    assert records[0]["favorites"] == 200
    assert records[0]["finish_rate"] == 45.0
    assert records[0]["ctr"] == 5.2
    assert records[0]["avg_duration"] == 30
    assert records[1]["plays"] == 12000
    assert records[1]["likes"] == 10000


def test_douyin_parse_excel_empty_file() -> None:
    """空 Excel 应返回空列表。"""
    collector = DouyinRPACollector()
    mock_ws = MagicMock()
    mock_ws.iter_rows.return_value = []
    mock_wb = MagicMock()
    mock_wb.active = mock_ws

    with patch(
        "app.services.rpa_collector.load_workbook", return_value=mock_wb
    ), patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True):
        records = collector._parse_excel("/fake/path.xlsx")
    assert records == []


def test_douyin_parse_excel_skips_empty_rows() -> None:
    """空行（标题与指标均为空）应被跳过。"""
    collector = DouyinRPACollector()
    mock_ws = MagicMock()
    mock_ws.iter_rows.return_value = [
        ("标题", "播放量", "点赞数"),
        ("有效视频", 100, 10),
        (None, None, None),  # 空行
        ("", 0, 0),  # 标题空且指标为 0
    ]
    mock_wb = MagicMock()
    mock_wb.active = mock_ws

    with patch(
        "app.services.rpa_collector.load_workbook", return_value=mock_wb
    ), patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True):
        records = collector._parse_excel("/fake/path.xlsx")
    assert len(records) == 1
    assert records[0]["title"] == "有效视频"


def test_douyin_parse_excel_exception_returns_empty() -> None:
    """解析异常时应返回空列表。"""
    collector = DouyinRPACollector()
    with patch(
        "app.services.rpa_collector.load_workbook",
        side_effect=RuntimeError("parse error"),
    ), patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", True):
        records = collector._parse_excel("/fake/path.xlsx")
    assert records == []


def test_douyin_parse_excel_openpyxl_unavailable() -> None:
    """openpyxl 不可用时 _parse_excel 应返回空列表。"""
    collector = DouyinRPACollector()
    with patch("app.services.rpa_collector._OPENPYXL_AVAILABLE", False):
        records = collector._parse_excel("/fake/path.xlsx")
    assert records == []


def test_douyin_format_date_datetime() -> None:
    """_format_date 应正确格式化 datetime 对象。"""
    import datetime

    dt = datetime.datetime(2024, 1, 15, 10, 30, 0)
    assert DouyinRPACollector._format_date(dt) == "2024-01-15"


def test_douyin_format_date_string() -> None:
    """_format_date 应截取字符串前 10 位日期。"""
    assert DouyinRPACollector._format_date("2024-01-15 10:30:00") == "2024-01-15"
    assert DouyinRPACollector._format_date("2024-01-15") == "2024-01-15"


def test_douyin_format_date_empty() -> None:
    """空值应返回空串。"""
    assert DouyinRPACollector._format_date("") == ""
    assert DouyinRPACollector._format_date(None) == ""


# ---------------------------------------------------------------------------
# XiaohongshuRPACollector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_xiaohongshu_collect_playwright_unavailable() -> None:
    """playwright 不可用时应返回空列表。"""
    collector = XiaohongshuRPACollector()
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", False):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_xiaohongshu_collect_success() -> None:
    """完整采集流程应返回解析后的标准记录列表。"""
    note_card_1 = AsyncMock()
    note_card_1.inner_text = AsyncMock(
        return_value="测试笔记1\n2024-01-01\n播放 1000\n点赞 100\n收藏 50\n评论 20\n分享 10"
    )
    note_card_1.query_selector = AsyncMock(return_value=None)

    note_card_2 = AsyncMock()
    note_card_2.inner_text = AsyncMock(
        return_value="测试笔记2\n2024-01-02\n播放 2000\n点赞 200\n收藏 100\n评论 40\n分享 20"
    )
    note_card_2.query_selector = AsyncMock(return_value=None)

    page = _build_mock_page(
        url="https://creator.xiaohongshu.com/creator/notes",
        query_selector_result=None,
        query_selector_all_result=[note_card_1, note_card_2],
    )
    browser = _build_mock_browser(page)

    collector = XiaohongshuRPACollector(browser=browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(XiaohongshuRPACollector):
        result = await collector.collect({"cookies": []})

    assert len(result) == 2
    assert result[0]["platform"] == "xiaohongshu"
    assert result[0]["title"] == "测试笔记1"
    assert result[0]["plays"] == 1000
    assert result[0]["likes"] == 100
    assert result[0]["favorites"] == 50
    assert result[0]["comments"] == 20
    assert result[0]["shares"] == 10
    assert result[1]["title"] == "测试笔记2"
    assert result[1]["plays"] == 2000


@pytest.mark.asyncio
async def test_xiaohongshu_collect_login_expired() -> None:
    """登录态失效时应返回空列表。"""
    page = _build_mock_page(url="https://creator.xiaohongshu.com/login")
    browser = _build_mock_browser(page)

    collector = XiaohongshuRPACollector(browser=browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(XiaohongshuRPACollector):
        result = await collector.collect(
            {"cookies": [], "account_id": "xhs_001"}
        )
    assert result == []


@pytest.mark.asyncio
async def test_xiaohongshu_collect_exception_returns_empty() -> None:
    """采集异常时应返回空列表。"""
    mock_browser = AsyncMock()
    mock_browser.new_context = AsyncMock(
        side_effect=RuntimeError("browser init failed")
    )
    collector = XiaohongshuRPACollector(browser=mock_browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(XiaohongshuRPACollector):
        result = await collector.collect({"cookies": []})
    assert result == []


def test_xiaohongshu_format_date_dash() -> None:
    """_format_date 应正确处理 YYYY-MM-DD 格式。"""
    assert XiaohongshuRPACollector._format_date("2024-01-15 10:00:00") == "2024-01-15"
    assert XiaohongshuRPACollector._format_date("2024-01-15") == "2024-01-15"


def test_xiaohongshu_format_date_slash() -> None:
    """_format_date 应正确处理 YYYY/MM/DD 格式。"""
    assert XiaohongshuRPACollector._format_date("2024/1/5") == "2024-01-05"
    assert XiaohongshuRPACollector._format_date("2024/01/15 10:00") == "2024-01-15"


def test_xiaohongshu_format_date_empty() -> None:
    """空值应返回空串。"""
    assert XiaohongshuRPACollector._format_date("") == ""


# ---------------------------------------------------------------------------
# BilibiliRPACollector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_bilibili_collect_playwright_unavailable() -> None:
    """playwright 不可用时应返回空列表。"""
    collector = BilibiliRPACollector()
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", False):
        result = await collector.collect({"cookies": []})
    assert result == []


@pytest.mark.asyncio
async def test_bilibili_collect_success() -> None:
    """完整采集流程应返回解析后的标准记录列表。"""
    video_card_1 = AsyncMock()
    video_card_1.inner_text = AsyncMock(
        return_value="测试视频1\n2024-01-01\n播放 5000\n点赞 300\n投币 50\n收藏 100\n评论 80\n分享 30"
    )
    video_card_1.query_selector = AsyncMock(return_value=None)

    video_card_2 = AsyncMock()
    video_card_2.inner_text = AsyncMock(
        return_value="测试视频2\n2024-01-02\n播放 1.2万\n点赞 1万\n投币 200\n收藏 500\n评论 100\n分享 50"
    )
    video_card_2.query_selector = AsyncMock(return_value=None)

    page = _build_mock_page(
        url="https://member.bilibili.com/platform/upload-manager",
        query_selector_result=None,
        query_selector_all_result=[video_card_1, video_card_2],
    )
    browser = _build_mock_browser(page)

    collector = BilibiliRPACollector(browser=browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(BilibiliRPACollector):
        result = await collector.collect({"cookies": []})

    assert len(result) == 2
    assert result[0]["platform"] == "bilibili"
    assert result[0]["title"] == "测试视频1"
    assert result[0]["plays"] == 5000
    assert result[0]["likes"] == 300
    # 投币 50 + 收藏 100 = 150（投币合并到 favorites）
    assert result[0]["favorites"] == 150
    assert result[0]["comments"] == 80
    assert result[0]["shares"] == 30
    assert result[1]["plays"] == 12000
    assert result[1]["likes"] == 10000
    assert result[1]["favorites"] == 700  # 200 + 500


@pytest.mark.asyncio
async def test_bilibili_collect_login_expired() -> None:
    """登录态失效时应返回空列表。"""
    page = _build_mock_page(url="https://passport.bilibili.com/login")
    browser = _build_mock_browser(page)

    collector = BilibiliRPACollector(browser=browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(BilibiliRPACollector):
        result = await collector.collect(
            {"cookies": [], "account_id": "bili_001"}
        )
    assert result == []


@pytest.mark.asyncio
async def test_bilibili_collect_exception_returns_empty() -> None:
    """采集异常时应返回空列表。"""
    mock_browser = AsyncMock()
    mock_browser.new_context = AsyncMock(
        side_effect=RuntimeError("context creation failed")
    )
    collector = BilibiliRPACollector(browser=mock_browser)
    with patch("app.services.rpa_collector._PLAYWRIGHT_AVAILABLE", True), \
         _no_delay_patch(BilibiliRPACollector):
        result = await collector.collect({"cookies": []})
    assert result == []


def test_bilibili_format_date_dash() -> None:
    """_format_date 应正确处理 YYYY-MM-DD 格式。"""
    assert BilibiliRPACollector._format_date("2024-01-15 10:00:00") == "2024-01-15"
    assert BilibiliRPACollector._format_date("2024-01-15") == "2024-01-15"


def test_bilibili_format_date_slash() -> None:
    """_format_date 应正确处理 YYYY/MM/DD 格式。"""
    assert BilibiliRPACollector._format_date("2024/1/5") == "2024-01-05"


def test_bilibili_format_date_empty() -> None:
    """空值应返回空串。"""
    assert BilibiliRPACollector._format_date("") == ""


# ---------------------------------------------------------------------------
# 标准格式与常量
# ---------------------------------------------------------------------------
def test_standard_fields_contains_all_required() -> None:
    """STANDARD_FIELDS 应包含所有标准字段。"""
    required = {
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
    }
    assert required.issubset(set(STANDARD_FIELDS))


def test_excel_pk_header_value() -> None:
    """EXCEL_PK_HEADER 应为 PK\\x03\\x04。"""
    assert EXCEL_PK_HEADER == b"PK\x03\x04"


def test_douyin_login_expired_code_value() -> None:
    """DOUYIN_LOGIN_EXPIRED_CODE 应为 8。"""
    assert DOUYIN_LOGIN_EXPIRED_CODE == 8


def test_login_expired_error_message() -> None:
    """LoginExpiredError 应携带平台与详情信息。"""
    err = LoginExpiredError(platform="douyin", detail="cookies 过期")
    assert err.platform == "douyin"
    assert err.detail == "cookies 过期"
    assert "douyin" in str(err)
    assert "cookies 过期" in str(err)
