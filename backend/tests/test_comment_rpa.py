"""多平台评论 RPA 模块单元测试。

覆盖：
- test_factory_create_douyin：工厂创建抖音 RPA 实例
- test_factory_create_xiaohongshu：工厂创建小红书 RPA 实例
- test_factory_create_bilibili：工厂创建B站 RPA 实例
- test_factory_create_unknown：未知平台返回 None
- test_factory_supported_platforms：支持平台列表
- test_factory_register：注册新平台
- test_truncate_batch_under_limit：批次未超限不截断
- test_truncate_batch_over_limit：批次超限截断至 30
- test_random_reply_delay：随机延迟在 3-8 秒范围内
- test_build_reply_result：汇总结果构造
- test_export_comments_douyin_success：mock Playwright，抖音导出成功
- test_export_comments_playwright_unavailable：Playwright 不可用时返回错误
- test_export_comments_douyin_exception：异常时返回错误列表
- test_reply_comments_douyin_success：mock Playwright，抖音批量回复成功
- test_reply_comments_batch_limit：批次超 30 截断
- test_reply_comments_playwright_unavailable：Playwright 不可用时全部失败
- test_reply_comments_single_failure：单条失败不影响整批
- test_export_comments_xiaohongshu_success：小红书导出成功
- test_reply_comments_xiaohongshu_success：小红书回复成功
- test_export_comments_bilibili_success：B站导出成功
- test_reply_comments_bilibili_success：B站回复成功
- test_export_comments_unified_unknown_platform：统一接口未知平台
- test_reply_comments_unified_unknown_platform：统一接口未知平台
- test_export_comments_unified_dispatch：统一接口分发到具体平台
- test_reply_comments_unified_dispatch：统一接口分发到具体平台

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.comment_rpa import (
    BATCH_REPLY_LIMIT,
    BaseCommentRPA,
    BilibiliCommentRPA,
    CommentRPAFactory,
    DouyinCommentRPA,
    REPLY_DELAY_MAX,
    REPLY_DELAY_MIN,
    XiaohongshuCommentRPA,
    export_comments,
    reply_comments,
)
from app.services.rpa_controller import RPAController


# ----------------------------------------------------------------------
# 辅助：构造 mock Playwright 调用链
# ----------------------------------------------------------------------
def _build_mock_page(
    evaluate_side_effects: list[Any] | None = None,
    query_selector_returns: dict[str, Any] | None = None,
) -> Any:
    """构造 mock Playwright Page 对象。

    Args:
        evaluate_side_effects: page.evaluate 的副作用列表（按调用顺序返回）。
            单个值时作为 return_value；列表时作为 side_effect。
        query_selector_returns: selector → element 的映射，
            用于 page.query_selector(selector) 返回指定 mock 元素。
    """
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.keyboard = AsyncMock()
    mock_page.keyboard.press = AsyncMock()
    mock_page.keyboard.type = AsyncMock()

    # evaluate 默认返回空列表
    if evaluate_side_effects is not None:
        if len(evaluate_side_effects) == 1:
            mock_page.evaluate = AsyncMock(return_value=evaluate_side_effects[0])
        else:
            mock_page.evaluate = AsyncMock(side_effect=evaluate_side_effects)
    else:
        mock_page.evaluate = AsyncMock(return_value=[])

    # query_selector 按选择器返回不同 mock 元素
    if query_selector_returns:

        async def _query_selector(selector: str) -> Any:
            return query_selector_returns.get(selector)

        mock_page.query_selector = _query_selector
    else:
        mock_page.query_selector = AsyncMock(return_value=None)

    # context.add_cookies
    mock_context = MagicMock()
    mock_context.add_cookies = AsyncMock()
    mock_page.context = mock_context

    return mock_page


def _build_mock_browser(mock_page: Any) -> Any:
    """构造 mock Playwright Browser，new_page 返回 mock_page。"""
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    return mock_browser


def _build_mock_element(click_return: bool = True) -> Any:
    """构造 mock DOM 元素。"""
    mock_el = AsyncMock()
    mock_el.click = AsyncMock()
    return mock_el


# ----------------------------------------------------------------------
# CommentRPAFactory
# ----------------------------------------------------------------------
def test_factory_create_douyin() -> None:
    """工厂应创建 DouyinCommentRPA 实例。"""
    rpa = CommentRPAFactory.create("douyin")
    assert isinstance(rpa, DouyinCommentRPA)
    assert rpa.platform_name == "douyin"
    assert "creator.douyin.com" in rpa.CREATOR_URL


def test_factory_create_xiaohongshu() -> None:
    """工厂应创建 XiaohongshuCommentRPA 实例。"""
    rpa = CommentRPAFactory.create("xiaohongshu")
    assert isinstance(rpa, XiaohongshuCommentRPA)
    assert rpa.platform_name == "xiaohongshu"
    assert "creator.xiaohongshu.com" in rpa.CREATOR_URL


def test_factory_create_bilibili() -> None:
    """工厂应创建 BilibiliCommentRPA 实例。"""
    rpa = CommentRPAFactory.create("bilibili")
    assert isinstance(rpa, BilibiliCommentRPA)
    assert rpa.platform_name == "bilibili"
    assert "member.bilibili.com" in rpa.CREATOR_URL


def test_factory_create_unknown() -> None:
    """未知平台应返回 None。"""
    assert CommentRPAFactory.create("unknown") is None
    assert CommentRPAFactory.create("") is None


def test_factory_supported_platforms() -> None:
    """支持平台列表应包含 douyin / xiaohongshu / bilibili。"""
    platforms = CommentRPAFactory.supported_platforms()
    assert "douyin" in platforms
    assert "xiaohongshu" in platforms
    assert "bilibili" in platforms
    assert len(platforms) == 3


def test_factory_register() -> None:
    """注册新平台后应能通过工厂创建。"""

    class FakeRPA(BaseCommentRPA):
        platform_name = "fake"
        CREATOR_URL = "https://fake.com"

        async def export_comments(self, video_title: str, account_credentials: dict) -> list[dict]:
            return []

        async def reply_comments(self, replies: list[dict], account_credentials: dict) -> dict:
            return {"total": 0, "replied": 0, "failed": 0, "details": []}

    CommentRPAFactory.register("fake", FakeRPA)
    try:
        rpa = CommentRPAFactory.create("fake")
        assert isinstance(rpa, FakeRPA)
        assert "fake" in CommentRPAFactory.supported_platforms()
    finally:
        # 清理：恢复原始注册表
        CommentRPAFactory._registry.pop("fake", None)


def test_factory_inject_browser_and_controller() -> None:
    """工厂应正确透传 browser 与 rpa_controller。"""
    mock_browser = AsyncMock()
    mock_controller = MagicMock(spec=RPAController)
    rpa = CommentRPAFactory.create("douyin", browser=mock_browser, rpa_controller=mock_controller)
    assert isinstance(rpa, DouyinCommentRPA)
    assert rpa._browser is mock_browser
    assert rpa._rpa_controller is mock_controller


# ----------------------------------------------------------------------
# BaseCommentRPA 辅助方法
# ----------------------------------------------------------------------
def test_truncate_batch_under_limit() -> None:
    """批次未超限时应原样返回。"""
    replies = [{"username": f"用户{i}", "comment_text": f"评论{i}", "reply_message": "回复"} for i in range(10)]
    result = BaseCommentRPA._truncate_batch(replies)
    assert len(result) == 10


def test_truncate_batch_over_limit() -> None:
    """批次超限时应截断至 BATCH_REPLY_LIMIT。"""
    replies = [{"username": f"用户{i}", "comment_text": f"评论{i}", "reply_message": "回复"} for i in range(50)]
    result = BaseCommentRPA._truncate_batch(replies)
    assert len(result) == BATCH_REPLY_LIMIT
    assert BATCH_REPLY_LIMIT == 30


@pytest.mark.asyncio
async def test_random_reply_delay_range() -> None:
    """随机延迟应在 3-8 秒范围内。"""
    rpa = DouyinCommentRPA()
    with patch("app.services.comment_rpa.asyncio.sleep", new=AsyncMock()) as mock_sleep:
        delay = await rpa._random_reply_delay()
    assert REPLY_DELAY_MIN <= delay <= REPLY_DELAY_MAX
    mock_sleep.assert_awaited_once()


def test_build_reply_result_all_success() -> None:
    """全部成功时 replied 应等于 total。"""
    rpa = DouyinCommentRPA()
    details = [
        {"username": "A", "status": "replied"},
        {"username": "B", "status": "replied"},
    ]
    result = rpa._build_reply_result(2, details)
    assert result["total"] == 2
    assert result["replied"] == 2
    assert result["failed"] == 0
    assert result["details"] == details


def test_build_reply_result_mixed() -> None:
    """部分失败时 replied + failed 应等于 total。"""
    rpa = DouyinCommentRPA()
    details = [
        {"username": "A", "status": "replied"},
        {"username": "B", "status": "failed"},
        {"username": "C", "status": "error"},
    ]
    result = rpa._build_reply_result(3, details)
    assert result["total"] == 3
    assert result["replied"] == 1
    assert result["failed"] == 2


# ----------------------------------------------------------------------
# DouyinCommentRPA.export_comments
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_export_comments_douyin_success() -> None:
    """mock Playwright，抖音导出评论成功路径。"""
    mock_comments = [
        {
            "username": "用户A",
            "comment_text": "好看",
            "comment_id": "111",
            "video_title": "测试视频",
            "publish_time": "2024-01-01 12:00:00",
        },
        {
            "username": "用户B",
            "comment_text": "不错",
            "comment_id": "222",
            "video_title": "测试视频",
            "publish_time": "2024-01-02 13:00:00",
        },
    ]
    # evaluate 第一次返回评论列表，后续滚动高度不变（停止）
    # scrollHeight 调用顺序：before, after, before, after...
    mock_page = _build_mock_page(
        evaluate_side_effects=[
            mock_comments,  # 第一次提取
            1000,  # before_height
            1000,  # after_height（不变，停止）
        ],
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = DouyinCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.export_comments(
            "测试视频", {"cookies": {"sessionid": "abc"}}
        )

    assert len(result) == 2
    assert result[0]["username"] == "用户A"
    assert result[0]["comment_text"] == "好看"
    assert result[0]["video_title"] == "测试视频"
    mock_page.goto.assert_awaited()
    mock_browser.new_page.assert_awaited_once()


@pytest.mark.asyncio
async def test_export_comments_playwright_unavailable() -> None:
    """Playwright 不可用时应返回错误列表。"""
    rpa = DouyinCommentRPA()
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", False):
        result = await rpa.export_comments("测试视频", {"cookies": {}})

    assert len(result) == 1
    assert result[0]["status"] == "error"
    assert "playwright" in result[0]["detail"]


@pytest.mark.asyncio
async def test_export_comments_douyin_exception() -> None:
    """浏览器启动异常时应返回错误列表。"""
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(side_effect=RuntimeError("browser crash"))

    rpa = DouyinCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.export_comments("测试视频", {"cookies": {}})

    assert len(result) == 1
    assert result[0]["status"] == "error"
    assert "browser crash" in result[0]["detail"]


@pytest.mark.asyncio
async def test_export_comments_douyin_empty() -> None:
    """无评论时应返回空列表。"""
    mock_page = _build_mock_page(
        evaluate_side_effects=[
            [],  # 第一次提取
            500,  # before_height
            500,  # after_height（不变，停止）
        ],
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = DouyinCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.export_comments("无评论视频", {"cookies": {}})

    assert result == []


# ----------------------------------------------------------------------
# DouyinCommentRPA.reply_comments
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reply_comments_douyin_success() -> None:
    """mock Playwright，抖音批量回复成功路径。"""
    replies = [
        {"username": "用户A", "comment_text": "好看", "reply_message": "谢谢"},
        {"username": "用户B", "comment_text": "不错", "reply_message": "感谢"},
    ]
    # evaluate 返回 True（匹配并点击回复成功）
    mock_reply_input = _build_mock_element()
    mock_send_btn = _build_mock_element()
    mock_page = _build_mock_page(
        evaluate_side_effects=[True, True],  # 两次 _reply_single 的 match_js
        query_selector_returns={
            "textarea[placeholder*='回复']": mock_reply_input,
            "button:has-text('发送')": mock_send_btn,
        },
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = DouyinCommentRPA(browser=mock_browser)
    # 跳过随机延迟
    rpa._random_reply_delay = AsyncMock(return_value=0.0)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    assert result["total"] == 2
    assert result["replied"] == 2
    assert result["failed"] == 0
    assert len(result["details"]) == 2
    assert result["details"][0]["status"] == "replied"


@pytest.mark.asyncio
async def test_reply_comments_batch_limit() -> None:
    """回复批次超过 30 条应截断。"""
    replies = [
        {"username": f"用户{i}", "comment_text": f"评论{i}", "reply_message": "回复"}
        for i in range(50)
    ]
    mock_page = _build_mock_page(evaluate_side_effects=[True])
    mock_browser = _build_mock_browser(mock_page)

    rpa = DouyinCommentRPA(browser=mock_browser)
    rpa._random_reply_delay = AsyncMock(return_value=0.0)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    # 应只处理 30 条
    assert result["total"] == BATCH_REPLY_LIMIT


@pytest.mark.asyncio
async def test_reply_comments_playwright_unavailable() -> None:
    """Playwright 不可用时应全部失败。"""
    replies = [
        {"username": "用户A", "comment_text": "好看", "reply_message": "谢谢"},
    ]
    rpa = DouyinCommentRPA()
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", False):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    assert result["total"] == 1
    assert result["replied"] == 0
    assert result["failed"] == 1
    assert result["details"][0]["status"] == "error"


@pytest.mark.asyncio
async def test_reply_comments_single_failure() -> None:
    """单条匹配失败不影响整批。"""
    replies = [
        {"username": "用户A", "comment_text": "好看", "reply_message": "谢谢"},
        {"username": "用户B", "comment_text": "不错", "reply_message": "感谢"},
    ]
    # 第一条匹配失败（False），第二条成功（True）
    mock_reply_input = _build_mock_element()
    mock_send_btn = _build_mock_element()
    mock_page = _build_mock_page(
        evaluate_side_effects=[False, True],
        query_selector_returns={
            "textarea[placeholder*='回复']": mock_reply_input,
            "button:has-text('发送')": mock_send_btn,
        },
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = DouyinCommentRPA(browser=mock_browser)
    rpa._random_reply_delay = AsyncMock(return_value=0.0)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    assert result["total"] == 2
    assert result["replied"] == 1
    assert result["failed"] == 1
    assert result["details"][0]["status"] == "failed"
    assert result["details"][1]["status"] == "replied"


@pytest.mark.asyncio
async def test_reply_comments_empty_list() -> None:
    """空回复列表应返回 total=0。"""
    rpa = DouyinCommentRPA()
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments([], {"cookies": {}})

    assert result["total"] == 0
    assert result["replied"] == 0
    assert result["failed"] == 0
    assert result["details"] == []


# ----------------------------------------------------------------------
# XiaohongshuCommentRPA
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_export_comments_xiaohongshu_success() -> None:
    """mock Playwright，小红书导出评论成功路径。"""
    mock_comments = [
        {
            "username": "小红书用户",
            "comment_text": "种草了",
            "comment_id": "xhs_001",
            "video_title": "好物推荐",
            "publish_time": "2024-03-01 10:00:00",
        },
    ]
    mock_page = _build_mock_page(
        evaluate_side_effects=[mock_comments, 800, 800],
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = XiaohongshuCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.export_comments("好物推荐", {"cookies": {"web_session": "abc"}})

    assert len(result) == 1
    assert result[0]["username"] == "小红书用户"
    assert result[0]["comment_id"] == "xhs_001"
    mock_page.goto.assert_awaited()


@pytest.mark.asyncio
async def test_reply_comments_xiaohongshu_success() -> None:
    """mock Playwright，小红书批量回复成功路径。"""
    replies = [
        {"username": "用户A", "comment_text": "种草", "reply_message": "感谢支持"},
    ]
    mock_reply_input = _build_mock_element()
    mock_send_btn = _build_mock_element()
    mock_page = _build_mock_page(
        evaluate_side_effects=[True],
        query_selector_returns={
            "textarea[placeholder*='回复']": mock_reply_input,
            "button:has-text('发送')": mock_send_btn,
        },
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = XiaohongshuCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    assert result["total"] == 1
    assert result["replied"] == 1


# ----------------------------------------------------------------------
# BilibiliCommentRPA
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_export_comments_bilibili_success() -> None:
    """mock Playwright，B站导出评论成功路径。"""
    mock_comments = [
        {
            "username": "B站用户",
            "comment_text": "投币了",
            "comment_id": "bili_001",
            "video_title": "技术分享",
            "publish_time": "2024-05-01 14:00:00",
        },
    ]
    mock_page = _build_mock_page(
        evaluate_side_effects=[mock_comments, 1200, 1200],
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = BilibiliCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.export_comments("技术分享", {"cookies": {"SESSDATA": "abc"}})

    assert len(result) == 1
    assert result[0]["username"] == "B站用户"
    assert result[0]["comment_id"] == "bili_001"
    mock_page.goto.assert_awaited()


@pytest.mark.asyncio
async def test_reply_comments_bilibili_success() -> None:
    """mock Playwright，B站批量回复成功路径。"""
    replies = [
        {"username": "用户A", "comment_text": "投币", "reply_message": "谢谢投币"},
    ]
    mock_reply_input = _build_mock_element()
    mock_send_btn = _build_mock_element()
    mock_page = _build_mock_page(
        evaluate_side_effects=[True],
        query_selector_returns={
            "textarea[placeholder*='回复']": mock_reply_input,
            "button:has-text('发送')": mock_send_btn,
        },
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa = BilibiliCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True):
        result = await rpa.reply_comments(replies, {"cookies": {}})

    assert result["total"] == 1
    assert result["replied"] == 1


# ----------------------------------------------------------------------
# 统一接口函数
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_export_comments_unified_unknown_platform() -> None:
    """统一接口对未知平台应返回错误列表。"""
    result = await export_comments("unknown_platform", "视频", {"cookies": {}})
    assert len(result) == 1
    assert result[0]["status"] == "error"
    assert "不支持的平台" in result[0]["detail"]


@pytest.mark.asyncio
async def test_reply_comments_unified_unknown_platform() -> None:
    """统一接口对未知平台应返回全部失败。"""
    replies = [
        {"username": "A", "comment_text": "评论", "reply_message": "回复"},
    ]
    result = await reply_comments("unknown_platform", replies, {"cookies": {}})
    assert result["total"] == 1
    assert result["replied"] == 0
    assert result["failed"] == 1
    assert "不支持的平台" in result["details"][0]["detail"]


@pytest.mark.asyncio
async def test_export_comments_unified_dispatch_douyin() -> None:
    """统一接口应通过工厂分发到抖音 RPA 实例。"""
    mock_comments = [
        {
            "username": "用户X",
            "comment_text": "评论X",
            "comment_id": "x1",
            "video_title": "视频X",
            "publish_time": "2024-07-01 08:00:00",
        },
    ]
    mock_page = _build_mock_page(
        evaluate_side_effects=[mock_comments, 600, 600],
    )
    mock_browser = _build_mock_browser(mock_page)

    # 通过工厂创建带 mock browser 的 RPA 实例，patch 工厂 create 方法
    rpa_instance = DouyinCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True), patch.object(
        CommentRPAFactory, "create", return_value=rpa_instance
    ):
        result = await export_comments("douyin", "视频X", {"cookies": {}})

    assert len(result) == 1
    assert result[0]["username"] == "用户X"


@pytest.mark.asyncio
async def test_reply_comments_unified_dispatch_douyin() -> None:
    """统一接口应通过工厂分发到抖音 RPA 实例进行回复。"""
    replies = [
        {"username": "用户Y", "comment_text": "评论Y", "reply_message": "回复Y"},
    ]
    mock_reply_input = _build_mock_element()
    mock_send_btn = _build_mock_element()
    mock_page = _build_mock_page(
        evaluate_side_effects=[True],
        query_selector_returns={
            "textarea[placeholder*='回复']": mock_reply_input,
            "button:has-text('发送')": mock_send_btn,
        },
    )
    mock_browser = _build_mock_browser(mock_page)

    rpa_instance = DouyinCommentRPA(browser=mock_browser)
    with patch("app.services.comment_rpa._PLAYWRIGHT_AVAILABLE", True), patch.object(
        CommentRPAFactory, "create", return_value=rpa_instance
    ):
        result = await reply_comments("douyin", replies, {"cookies": {}})

    assert result["total"] == 1
    assert result["replied"] == 1


# ----------------------------------------------------------------------
# cookie 注入
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_inject_cookies_dict() -> None:
    """应将 cookies dict 注入浏览器上下文。"""
    mock_page = _build_mock_page()
    rpa = DouyinCommentRPA()

    await rpa._inject_cookies(mock_page, {"cookies": {"sessionid": "abc", "ttwid": "xyz"}})

    mock_page.context.add_cookies.assert_awaited_once()
    added_cookies = mock_page.context.add_cookies.call_args.args[0]
    assert len(added_cookies) == 2
    names = {c["name"] for c in added_cookies}
    assert names == {"sessionid", "ttwid"}


@pytest.mark.asyncio
async def test_inject_cookies_list() -> None:
    """应支持 cookie_list 格式（Playwright 原生格式）。"""
    mock_page = _build_mock_page()
    rpa = DouyinCommentRPA()

    cookie_list = [
        {"name": "sessionid", "value": "abc", "domain": ".douyin.com", "path": "/"},
    ]
    await rpa._inject_cookies(mock_page, {"cookie_list": cookie_list})

    mock_page.context.add_cookies.assert_awaited_once_with(cookie_list)


@pytest.mark.asyncio
async def test_inject_cookies_empty() -> None:
    """无 cookies 时不应调用 add_cookies。"""
    mock_page = _build_mock_page()
    rpa = DouyinCommentRPA()

    await rpa._inject_cookies(mock_page, {})

    mock_page.context.add_cookies.assert_not_awaited()


# ----------------------------------------------------------------------
# cookie domain
# ----------------------------------------------------------------------
def test_cookie_domain_douyin() -> None:
    """抖音 cookie domain 应为 .douyin.com。"""
    assert DouyinCommentRPA()._cookie_domain() == ".douyin.com"


def test_cookie_domain_xiaohongshu() -> None:
    """小红书 cookie domain 应为 .xiaohongshu.com。"""
    assert XiaohongshuCommentRPA()._cookie_domain() == ".xiaohongshu.com"


def test_cookie_domain_bilibili() -> None:
    """B站 cookie domain 应为 .bilibili.com。"""
    assert BilibiliCommentRPA()._cookie_domain() == ".bilibili.com"
