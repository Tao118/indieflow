"""Task 9 平台扩展单元测试。

覆盖 6 个平台适配器与注册表：
- test_bilibili_adapter：mock httpx，测试 create_post 与 get_post_status
- test_bilibili_get_access_token：测试从 cookies 提取 CSRF token
- test_douyin_api_to_rpa：mock API 失败，测试降级至 RPA
- test_douyin_api_success：mock API 成功路径
- test_weibo_adapter：mock httpx，测试 create_post
- test_weibo_build_status_text：测试微博正文构造与裁剪
- test_shipinhao_rpa：mock Playwright，测试 _rpa_publish
- test_shipinhao_schedule_post：测试 schedule_post 返回 scheduled
- test_registry_all：测试 6 个平台全部注册

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.platforms.bilibili import BilibiliAdapter
from app.platforms.douyin import DouyinAdapter
from app.platforms.registry import PlatformRegistry, registry
from app.platforms.shipinhao import ShipinhaoAdapter
from app.platforms.weibo import WeiboAdapter
from app.platforms.wechat import WechatAdapter
from app.platforms.xiaohongshu import XiaohongshuAdapter


# ----------------------------------------------------------------------
# 辅助：构造 mock httpx 响应
# ----------------------------------------------------------------------
def _mock_json_response(json_data: dict) -> Any:
    """构造一个 mock httpx 响应对象。"""
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value=json_data)
    return resp


def _mock_async_client(get_resp: Any = None, post_resp: Any = None,
                       post_side_effect: Any = None) -> Any:
    """构造一个 mock httpx.AsyncClient。"""
    client = AsyncMock()
    if post_side_effect is not None:
        client.post = AsyncMock(side_effect=post_side_effect)
    elif post_resp is not None:
        client.post = AsyncMock(return_value=post_resp)
    if get_resp is not None:
        client.get = AsyncMock(return_value=get_resp)
    return client


# ----------------------------------------------------------------------
# BilibiliAdapter
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_bilibili_adapter_create_post_dynamic() -> None:
    """mock httpx，测试 create_post 图文动态成功路径。"""
    mock_resp = _mock_json_response(
        {"code": 0, "data": {"dyn_id_str": "dyn_12345"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    content = {"title": "测试动态", "body": "测试正文", "tags": ["AI"]}
    result = await adapter.create_post(content, "csrf_xxx")

    assert result["status"] == "published"
    assert result["post_id"] == "dyn_12345"
    assert "t.bilibili.com" in result["url"]


@pytest.mark.asyncio
async def test_bilibili_adapter_create_post_video() -> None:
    """mock httpx，测试 create_post 视频投稿成功路径。"""
    mock_resp = _mock_json_response(
        {"code": 0, "data": {"bvid": "BV1xx411x", "aid": 12345}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    content = {
        "title": "测试视频",
        "body": "视频描述",
        "video_url": "https://example.com/v.mp4",
        "video_filename": "test_video",
        "tags": ["科技"],
    }
    result = await adapter.create_post(content, "csrf_xxx")

    assert result["status"] == "published"
    assert result["post_id"] == "BV1xx411x"
    assert "bilibili.com/video" in result["url"]


@pytest.mark.asyncio
async def test_bilibili_adapter_create_post_missing_csrf() -> None:
    """无 csrf 时应降级返回 error。"""
    adapter = BilibiliAdapter(access_token="", client=None)
    result = await adapter.create_post({"title": "x"}, "")
    assert result["status"] == "error"
    assert "csrf" in result["detail"]


@pytest.mark.asyncio
async def test_bilibili_adapter_create_post_api_failure() -> None:
    """API 返回非 0 code 时应降级返回 error。"""
    mock_resp = _mock_json_response(
        {"code": -101, "message": "账号未登录"}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    result = await adapter.create_post({"title": "x", "body": "y"}, "csrf_xxx")

    assert result["status"] == "error"
    assert "账号未登录" in result["detail"]


@pytest.mark.asyncio
async def test_bilibili_adapter_get_post_status_success() -> None:
    """mock httpx，测试 get_post_status 成功路径。"""
    mock_resp = _mock_json_response(
        {
            "code": 0,
            "data": {
                "state": 0,
                "stat": {
                    "view": 1000,
                    "like": 100,
                    "reply": 50,
                    "share": 20,
                },
            },
        }
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    result = await adapter.get_post_status("BV1xx411x", "csrf_xxx")

    assert result["status"] == "published"
    assert result["metrics"]["views"] == 1000
    assert result["metrics"]["likes"] == 100
    assert result["metrics"]["comments"] == 50
    assert result["metrics"]["shares"] == 20


@pytest.mark.asyncio
async def test_bilibili_adapter_get_post_status_reviewing() -> None:
    """state=1 时应返回 reviewing 状态。"""
    mock_resp = _mock_json_response(
        {"code": 0, "data": {"state": 1, "stat": {}}}
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    result = await adapter.get_post_status("BV1xx", "csrf_xxx")

    assert result["status"] == "reviewing"


@pytest.mark.asyncio
async def test_bilibili_get_access_token() -> None:
    """get_access_token 应从 cookies 提取 bili_jct。"""
    adapter = BilibiliAdapter()
    csrf = await adapter.get_access_token(
        {"SESSDATA": "sess_xxx", "bili_jct": "jct_yyy"}
    )
    assert csrf == "jct_yyy"

    # 空 cookies
    assert await adapter.get_access_token({}) == ""
    assert await adapter.get_access_token(None) == ""


@pytest.mark.asyncio
async def test_bilibili_schedule_post_success() -> None:
    """mock httpx，测试 schedule_post 定时投稿成功路径。"""
    mock_resp = _mock_json_response(
        {"code": 0, "data": {"bvid": "BV_pending"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    result = await adapter.schedule_post(
        {"title": "定时视频", "body": "描述", "video_filename": "v"},
        "2099-01-01T10:00:00",
        "csrf_xxx",
    )

    assert result["status"] == "scheduled"
    assert result["scheduled_time"] == "2099-01-01T10:00:00"
    assert result["post_id"] == "BV_pending"


@pytest.mark.asyncio
async def test_bilibili_get_comments_success() -> None:
    """mock httpx，测试 get_comments 成功路径。"""
    mock_resp = _mock_json_response(
        {
            "code": 0,
            "data": {
                "replies": [
                    {
                        "rpid": 1001,
                        "member": {"uname": "用户A"},
                        "content": {"message": "评论内容"},
                        "ctime": 1700000000,
                    }
                ]
            },
        }
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    comments = await adapter.get_comments("BV1xx", "csrf_xxx")

    assert len(comments) == 1
    assert comments[0]["comment_id"] == "1001"
    assert comments[0]["user"] == "用户A"
    assert comments[0]["text"] == "评论内容"


@pytest.mark.asyncio
async def test_bilibili_reply_comment_success() -> None:
    """mock httpx，测试 reply_comment 成功路径。"""
    mock_resp = _mock_json_response(
        {"code": 0, "data": {"rpid": 2002}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = BilibiliAdapter(access_token="csrf_xxx", client=mock_client)
    result = await adapter.reply_comment("BV1xx", "1001", "回复内容", "csrf_xxx")

    assert result["status"] == "replied"
    assert result["reply_id"] == "2002"
    assert result["comment_id"] == "1001"


# ----------------------------------------------------------------------
# DouyinAdapter
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_douyin_api_success() -> None:
    """mock httpx，测试企业号 API 成功路径。"""
    mock_resp = _mock_json_response(
        {"data": {"item_id": "dy_item_001"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        extra_config={"open_id": "open_yyy"},
        client=mock_client,
    )
    content = {
        "title": "抖音视频",
        "body": "视频描述",
        "video_url": "https://example.com/v.mp4",
        "tags": ["美食"],
    }
    result = await adapter.create_post(content, "tok_xxx")

    assert result["status"] == "published"
    assert result["post_id"] == "dy_item_001"
    assert "douyin.com/video" in result["url"]


@pytest.mark.asyncio
async def test_douyin_api_to_rpa() -> None:
    """mock API 失败，测试降级至 RPA。"""
    # API 返回失败（无 item_id）
    mock_resp = _mock_json_response(
        {"data": {"description": "create_video failed: rate limited"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    # 构造 mock browser 用于 RPA 兜底
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.query_selector = AsyncMock(return_value=AsyncMock())
    mock_page.close = AsyncMock()
    mock_page.keyboard = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        extra_config={"open_id": "open_yyy"},
        client=mock_client,
        browser=mock_browser,
    )

    with patch("app.platforms.douyin._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter.create_post(
            {"title": "x", "body": "y", "video_url": "v.mp4"}, "tok_xxx"
        )

    # API 失败 → 降级至 RPA 成功
    assert result["status"] == "published"
    assert result["post_id"].startswith("rpa_")
    # API 应被调用一次
    mock_client.post.assert_awaited()


@pytest.mark.asyncio
async def test_douyin_api_exception_to_rpa() -> None:
    """API 抛异常时应降级至 RPA。"""
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(side_effect=RuntimeError("api timeout"))

    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.query_selector = AsyncMock(return_value=AsyncMock())
    mock_page.close = AsyncMock()
    mock_page.keyboard = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        client=mock_client,
        browser=mock_browser,
    )

    with patch("app.platforms.douyin._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter.create_post(
            {"title": "x", "body": "y"}, "tok_xxx"
        )

    assert result["status"] == "published"
    assert result["post_id"].startswith("rpa_")


@pytest.mark.asyncio
async def test_douyin_create_post_missing_token() -> None:
    """无 token 时应降级返回 error。"""
    adapter = DouyinAdapter(access_token="", client=None)
    result = await adapter.create_post({"title": "x"}, "")
    assert result["status"] == "error"
    assert "access_token" in result["detail"]


@pytest.mark.asyncio
async def test_douyin_schedule_post_api_success() -> None:
    """mock httpx，测试 schedule_post API 成功路径。"""
    mock_resp = _mock_json_response(
        {"data": {"item_id": "dy_sched_001"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        extra_config={"open_id": "open_yyy"},
        client=mock_client,
    )
    result = await adapter.schedule_post(
        {"title": "x", "body": "y", "video_url": "v.mp4"},
        "2099-01-01T10:00:00",
        "tok_xxx",
    )

    assert result["status"] == "scheduled"
    assert result["post_id"] == "dy_sched_001"
    assert result["scheduled_time"] == "2099-01-01T10:00:00"


@pytest.mark.asyncio
async def test_douyin_schedule_post_api_failure_degrades() -> None:
    """API 失败时应降级返回 scheduled 状态（由 Celery 触发 RPA）。"""
    mock_resp = _mock_json_response(
        {"data": {"description": "schedule failed"}}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        client=mock_client,
    )
    result = await adapter.schedule_post(
        {"title": "x", "body": "y"},
        "2099-01-01T10:00:00",
        "tok_xxx",
    )

    assert result["status"] == "scheduled"
    assert result["post_id"].startswith("rpa_pending_")
    assert result["scheduled_time"] == "2099-01-01T10:00:00"


@pytest.mark.asyncio
async def test_douyin_get_post_status_success() -> None:
    """mock httpx，测试 get_post_status 成功路径。"""
    mock_resp = _mock_json_response(
        {
            "data": {
                "list": [
                    {
                        "status": "已发布",
                        "statistics": {
                            "play_count": 5000,
                            "digg_count": 200,
                            "comment_count": 30,
                            "share_count": 10,
                        },
                    }
                ]
            }
        }
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = DouyinAdapter(
        access_token="tok_xxx",
        client=mock_client,
    )
    result = await adapter.get_post_status("dy_item_001", "tok_xxx")

    assert result["status"] == "published"
    assert result["metrics"]["views"] == 5000
    assert result["metrics"]["likes"] == 200


# ----------------------------------------------------------------------
# WeiboAdapter
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_weibo_adapter_create_post_text() -> None:
    """mock httpx，测试 create_post 纯文本微博成功路径。"""
    mock_resp = _mock_json_response(
        {"id": 1234567890, "text": "https://weibo.com/123/1234567890"}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = WeiboAdapter(access_token="tok_xxx", client=mock_client)
    content = {"title": "测试微博", "body": "正文内容", "tags": ["话题"]}
    result = await adapter.create_post(content, "tok_xxx")

    assert result["status"] == "published"
    assert result["post_id"] == "1234567890"
    assert "weibo.com" in result["url"]


@pytest.mark.asyncio
async def test_weibo_adapter_create_post_missing_token() -> None:
    """无 token 时应降级返回 error。"""
    adapter = WeiboAdapter(access_token="", client=None)
    result = await adapter.create_post({"title": "x"}, "")
    assert result["status"] == "error"
    assert "access_token" in result["detail"]


@pytest.mark.asyncio
async def test_weibo_adapter_create_post_api_failure() -> None:
    """API 返回无 id 时应降级返回 error。"""
    mock_resp = _mock_json_response(
        {"error": "invalid access_token"}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = WeiboAdapter(access_token="tok_xxx", client=mock_client)
    result = await adapter.create_post({"title": "x", "body": "y"}, "tok_xxx")

    assert result["status"] == "error"
    assert "invalid access_token" in result["detail"]


@pytest.mark.asyncio
async def test_weibo_adapter_get_post_status_success() -> None:
    """mock httpx，测试 get_post_status 成功路径。"""
    mock_resp = _mock_json_response(
        {
            "id": 1234567890,
            "visible": 0,
            "attitudes_count": 50,
            "comments_count": 10,
            "reposts_count": 5,
            "readcount": 1000,
        }
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = WeiboAdapter(access_token="tok_xxx", client=mock_client)
    result = await adapter.get_post_status("1234567890", "tok_xxx")

    assert result["status"] == "published"
    assert result["metrics"]["views"] == 1000
    assert result["metrics"]["likes"] == 50
    assert result["metrics"]["comments"] == 10
    assert result["metrics"]["shares"] == 5


@pytest.mark.asyncio
async def test_weibo_adapter_schedule_post() -> None:
    """schedule_post 应返回 scheduled 状态。"""
    adapter = WeiboAdapter(access_token="tok_xxx")
    result = await adapter.schedule_post(
        {"title": "x", "body": "y"},
        "2099-01-01T10:00:00",
        "tok_xxx",
    )
    assert result["status"] == "scheduled"
    assert result["scheduled_time"] == "2099-01-01T10:00:00"
    assert result["post_id"].startswith("weibo_pending_")


def test_weibo_build_status_text_basic() -> None:
    """_build_status_text 应组合标题、正文与话题。"""
    adapter = WeiboAdapter()
    text = adapter._build_status_text(
        {"title": "标题", "body": "正文", "tags": ["话题1", "话题2"]}
    )
    assert "【标题】" in text
    assert "正文" in text
    assert "#话题1#" in text
    assert "#话题2#" in text


def test_weibo_build_status_text_truncates() -> None:
    """超过 140 字时应裁剪并加省略号。"""
    adapter = WeiboAdapter()
    long_body = "a" * 200
    text = adapter._build_status_text({"body": long_body})
    assert len(text) <= 140
    assert text.endswith("...")


@pytest.mark.asyncio
async def test_weibo_get_comments_success() -> None:
    """mock httpx，测试 get_comments 成功路径。"""
    mock_resp = _mock_json_response(
        {
            "comments": [
                {
                    "id": 111,
                    "user": {"screen_name": "用户A"},
                    "text": "评论内容",
                    "created_at": "Mon Jan 01 10:00:00 +0800 2024",
                }
            ]
        }
    )
    mock_client = _mock_async_client(get_resp=mock_resp)

    adapter = WeiboAdapter(access_token="tok_xxx", client=mock_client)
    comments = await adapter.get_comments("1234567890", "tok_xxx")

    assert len(comments) == 1
    assert comments[0]["comment_id"] == "111"
    assert comments[0]["user"] == "用户A"
    assert comments[0]["text"] == "评论内容"


@pytest.mark.asyncio
async def test_weibo_reply_comment_success() -> None:
    """mock httpx，测试 reply_comment 成功路径。"""
    mock_resp = _mock_json_response({"id": 222})
    mock_client = _mock_async_client(post_resp=mock_resp)

    adapter = WeiboAdapter(access_token="tok_xxx", client=mock_client)
    result = await adapter.reply_comment(
        "1234567890", "111", "回复内容", "tok_xxx"
    )

    assert result["status"] == "replied"
    assert result["reply_id"] == "222"
    assert result["comment_id"] == "111"


# ----------------------------------------------------------------------
# ShipinhaoAdapter
# ----------------------------------------------------------------------
def _build_mock_page() -> Any:
    """构造 mock Playwright Page 对象。"""
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.query_selector = AsyncMock(return_value=AsyncMock())
    mock_page.close = AsyncMock()
    mock_page.keyboard = AsyncMock()
    return mock_page


@pytest.mark.asyncio
async def test_shipinhao_rpa_publish_with_mock_browser() -> None:
    """mock Playwright browser，测试 _rpa_publish 成功路径。"""
    mock_page = _build_mock_page()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = ShipinhaoAdapter(access_token="", browser=mock_browser)
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter._rpa_publish(
            {"title": "视频号测试", "body": "正文", "tags": ["测试"],
             "video_url": "v.mp4"}
        )

    assert result["status"] == "published"
    assert result["post_id"].startswith("rpa_")


@pytest.mark.asyncio
async def test_shipinhao_create_post_calls_rpa() -> None:
    """create_post 应直接调用 _rpa_publish。"""
    mock_page = _build_mock_page()
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = ShipinhaoAdapter(access_token="", browser=mock_browser)
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter.create_post(
            {"title": "x", "body": "y", "video_url": "v.mp4"}, "token"
        )

    assert result["status"] == "published"
    assert result["post_id"].startswith("rpa_")


@pytest.mark.asyncio
async def test_shipinhao_rpa_degrades_without_playwright() -> None:
    """playwright 不可用时应降级至半自动模式。"""
    adapter = ShipinhaoAdapter(access_token="", browser=None)
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", False):
        result = await adapter._rpa_publish({"title": "x", "body": "y"})

    assert result["status"] == "error"
    assert result.get("mode") == "semi_auto"


@pytest.mark.asyncio
async def test_shipinhao_schedule_post_returns_scheduled() -> None:
    """schedule_post 应返回 scheduled 状态。"""
    adapter = ShipinhaoAdapter(access_token="t")
    result = await adapter.schedule_post(
        {"title": "x"}, "2099-01-01T10:00:00", "t"
    )
    assert result["status"] == "scheduled"
    assert result["scheduled_time"] == "2099-01-01T10:00:00"
    assert result["post_id"].startswith("rpa_pending_")


@pytest.mark.asyncio
async def test_shipinhao_get_post_status_rpa_post() -> None:
    """rpa_ 前缀的 post_id 应返回 published 占位。"""
    adapter = ShipinhaoAdapter()
    result = await adapter.get_post_status("rpa_abc123", "")
    assert result["status"] == "published"
    assert "views" in result["metrics"]
    assert result["metrics"]["views"] == 0


@pytest.mark.asyncio
async def test_shipinhao_get_post_status_unknown_post() -> None:
    """非 rpa_ 前缀的 post_id 应返回 error 占位。"""
    adapter = ShipinhaoAdapter()
    result = await adapter.get_post_status("unknown_id", "")
    assert result["status"] == "error"
    assert "OCR" in result["detail"]


# ----------------------------------------------------------------------
# Registry
# ----------------------------------------------------------------------
def test_registry_all_six_platforms_registered() -> None:
    """全局 registry 应已注册全部 6 个平台。"""
    platforms = registry.list_platforms()
    expected = {"wechat", "xiaohongshu", "bilibili", "douyin", "weibo", "shipinhao"}
    assert set(platforms) == expected
    assert len(platforms) == 6


def test_registry_all_returns_correct_adapter_types() -> None:
    """registry.get 应返回对应类型的适配器实例。"""
    assert isinstance(registry.get("wechat"), WechatAdapter)
    assert isinstance(registry.get("xiaohongshu"), XiaohongshuAdapter)
    assert isinstance(registry.get("bilibili"), BilibiliAdapter)
    assert isinstance(registry.get("douyin"), DouyinAdapter)
    assert isinstance(registry.get("weibo"), WeiboAdapter)
    assert isinstance(registry.get("shipinhao"), ShipinhaoAdapter)


def test_registry_get_unknown_returns_none() -> None:
    """未注册平台应返回 None。"""
    assert registry.get("nonexistent") is None


def test_registry_local_subclass_isolation() -> None:
    """PlatformRegistry 子类应隔离 _adapters 字典。"""
    class _LocalRegistry(PlatformRegistry):
        _adapters: dict = {}

    assert _LocalRegistry.list_platforms() == []
    adapter = BilibiliAdapter()
    _LocalRegistry.register("bilibili", adapter)
    assert _LocalRegistry.get("bilibili") is adapter
    # 全局 registry 不应被影响
    assert registry.get("bilibili") is not adapter


def test_registry_unregister_and_clear() -> None:
    """unregister 与 clear 应正确清理注册项。"""
    class _LocalRegistry(PlatformRegistry):
        _adapters: dict = {}

    _LocalRegistry.register("wechat", WechatAdapter())
    _LocalRegistry.register("bilibili", BilibiliAdapter())
    assert len(_LocalRegistry.list_platforms()) == 2

    _LocalRegistry.unregister("wechat")
    assert _LocalRegistry.get("wechat") is None
    assert _LocalRegistry.get("bilibili") is not None

    _LocalRegistry.clear()
    assert _LocalRegistry.list_platforms() == []
