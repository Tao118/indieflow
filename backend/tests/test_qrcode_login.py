"""视频号扫码登录单元测试。

覆盖：
- test_qrcode_login_success：mock Playwright，模拟登录成功，验证返回 cookies
- test_qrcode_login_timeout：mock Playwright，模拟超时
- test_qrcode_login_playwright_unavailable：_PLAYWRIGHT_AVAILABLE=False 时返回错误
- test_qrcode_login_exception：mock Playwright 抛异常
- test_login_manager_start：mock Redis，验证生成 session_id 和初始状态
- test_login_manager_update_status：mock Redis，验证状态更新
- test_login_manager_get_status_waiting：mock Redis，返回 waiting 状态
- test_login_manager_get_status_success：mock Redis，返回 success + cookies
- test_login_manager_get_status_expired：session 不存在返回 expired
- test_login_manager_cleanup：验证删除 Redis key

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.platforms.shipinhao import ShipinhaoAdapter
from app.services.qrcode_login_manager import QrCodeLoginManager


# ----------------------------------------------------------------------
# 辅助：构造 mock Playwright 调用链
# ----------------------------------------------------------------------
def _build_mock_page(url: str = "", cookies: list | None = None) -> Any:
    """构造 mock Playwright Page 对象。

    Args:
        url: page.url 返回值。
        cookies: page.context.cookies() 返回的 cookie 列表。
    """
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.close = AsyncMock()
    mock_page.url = url
    mock_context = MagicMock()
    mock_context.cookies = AsyncMock(
        return_value=cookies if cookies is not None else []
    )
    mock_page.context = mock_context
    return mock_page


def _build_mock_playwright_chain(mock_page: Any) -> Any:
    """构造 mock async_playwright 调用链。

    返回的 mock 作为 ``async_playwright()`` 的返回值：
    ``async_playwright().start()`` -> playwright_ctx
    ``playwright_ctx.chromium.launch()`` -> browser
    ``browser.new_page()`` -> mock_page
    """
    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)
    mock_browser.close = AsyncMock()

    mock_pw_ctx = MagicMock()
    mock_pw_ctx.chromium = MagicMock()
    mock_pw_ctx.chromium.launch = AsyncMock(return_value=mock_browser)
    mock_pw_ctx.stop = AsyncMock()

    mock_ap_instance = MagicMock()
    mock_ap_instance.start = AsyncMock(return_value=mock_pw_ctx)
    return mock_ap_instance


# ----------------------------------------------------------------------
# ShipinhaoAdapter.qrcode_login
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_qrcode_login_success() -> None:
    """mock Playwright，模拟登录成功，验证返回 cookies。"""
    cookies_list = [
        {"name": "sessid", "value": "abc123", "domain": ".weixin.qq.com"},
        {"name": "csrf_token", "value": "xyz789", "domain": ".weixin.qq.com"},
    ]
    # URL 已跳转离开登录页
    mock_page = _build_mock_page(
        url="https://channels.weixin.qq.com/platform/post/create",
        cookies=cookies_list,
    )
    mock_ap = _build_mock_playwright_chain(mock_page)

    adapter = ShipinhaoAdapter(access_token="")
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", True), patch(
        "app.platforms.shipinhao.async_playwright", return_value=mock_ap
    ):
        result = await adapter.qrcode_login(timeout=5)

    assert result["success"] is True
    assert result["message"] == "扫码登录成功"
    assert result["cookies"] == {"sessid": "abc123", "csrf_token": "xyz789"}
    mock_page.goto.assert_awaited()
    mock_page.context.cookies.assert_awaited()


@pytest.mark.asyncio
async def test_qrcode_login_timeout() -> None:
    """mock Playwright，模拟超时（URL 始终停留在登录页）。"""
    mock_page = _build_mock_page(
        url="https://channels.weixin.qq.com/login",
        cookies=[],
    )
    mock_ap = _build_mock_playwright_chain(mock_page)

    adapter = ShipinhaoAdapter(access_token="")
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", True), patch(
        "app.platforms.shipinhao.async_playwright", return_value=mock_ap
    ):
        result = await adapter.qrcode_login(timeout=3)

    assert result["success"] is False
    assert result["message"] == "扫码超时"
    assert result["cookies"] == {}
    # 超时不应调用 cookies
    mock_page.context.cookies.assert_not_awaited()


@pytest.mark.asyncio
async def test_qrcode_login_playwright_unavailable() -> None:
    """_PLAYWRIGHT_AVAILABLE=False 时返回错误。"""
    adapter = ShipinhaoAdapter(access_token="")
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", False):
        result = await adapter.qrcode_login(timeout=5)

    assert result["success"] is False
    assert result["message"] == "Playwright 未安装"
    assert result["cookies"] == {}


@pytest.mark.asyncio
async def test_qrcode_login_exception() -> None:
    """mock Playwright 抛异常，验证返回错误信息。"""
    mock_ap_instance = MagicMock()
    mock_ap_instance.start = AsyncMock(side_effect=RuntimeError("browser launch failed"))

    adapter = ShipinhaoAdapter(access_token="")
    with patch("app.platforms.shipinhao._PLAYWRIGHT_AVAILABLE", True), patch(
        "app.platforms.shipinhao.async_playwright", return_value=mock_ap_instance
    ):
        result = await adapter.qrcode_login(timeout=5)

    assert result["success"] is False
    assert "browser launch failed" in result["message"]
    assert result["cookies"] == {}


# ----------------------------------------------------------------------
# 辅助：构造 mock RedisCache
# ----------------------------------------------------------------------
def _build_mock_redis(
    get_return: str | None = None,
) -> Any:
    """构造 mock RedisCache 实例。

    Args:
        get_return: _get 方法返回值。
    """
    mock_redis = MagicMock()
    mock_redis._set = AsyncMock(return_value=True)
    mock_redis._get = AsyncMock(return_value=get_return)
    mock_redis.is_connected = True
    mock_redis._client = MagicMock()
    mock_redis._client.delete = AsyncMock(return_value=1)
    return mock_redis


# ----------------------------------------------------------------------
# QrCodeLoginManager.start_login
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_login_manager_start() -> None:
    """mock Redis，验证生成 session_id 和初始状态。"""
    mock_redis = _build_mock_redis()
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    session_id = await manager.start_login("user_123")

    assert isinstance(session_id, str)
    assert len(session_id) > 0
    mock_redis._set.assert_awaited_once()
    args = mock_redis._set.call_args
    key = args.args[0]
    value = args.args[1]
    ttl = args.args[2]
    assert key.startswith("qrcode:")
    assert key == f"qrcode:{session_id}"
    data = json.loads(value)
    assert data["user_id"] == "user_123"
    assert data["status"] == "waiting"
    assert ttl == 180


# ----------------------------------------------------------------------
# QrCodeLoginManager.update_status
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_login_manager_update_status() -> None:
    """mock Redis，验证状态更新（含 cookies 写入）。"""
    initial_data = {"user_id": "user_456", "status": "waiting"}
    mock_redis = _build_mock_redis(get_return=json.dumps(initial_data))
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    cookies = {"sessid": "abc", "csrf": "xyz"}
    await manager.update_status("sess_abc", "success", cookies=cookies)

    # 应先读取再写入
    mock_redis._get.assert_awaited_once()
    mock_redis._set.assert_awaited_once()
    set_args = mock_redis._set.call_args
    updated = json.loads(set_args.args[1])
    assert updated["status"] == "success"
    assert updated["cookies"] == cookies
    assert updated["user_id"] == "user_456"


@pytest.mark.asyncio
async def test_login_manager_update_status_session_not_found() -> None:
    """session 不存在时 update_status 应跳过。"""
    mock_redis = _build_mock_redis(get_return=None)
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    await manager.update_status("missing_sess", "success", cookies={"a": "b"})

    mock_redis._get.assert_awaited_once()
    mock_redis._set.assert_not_awaited()


# ----------------------------------------------------------------------
# QrCodeLoginManager.get_status
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_login_manager_get_status_waiting() -> None:
    """mock Redis，返回 waiting 状态。"""
    data = {"user_id": "user_789", "status": "waiting"}
    mock_redis = _build_mock_redis(get_return=json.dumps(data))
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    result = await manager.get_status("sess_waiting")

    assert result["status"] == "waiting"
    assert result["user_id"] == "user_789"
    # waiting 状态不应包含 cookies
    assert "cookies" not in result


@pytest.mark.asyncio
async def test_login_manager_get_status_success() -> None:
    """mock Redis，返回 success + cookies。"""
    cookies = {"sessid": "token123", "csrf": "csrf456"}
    data = {"user_id": "user_success", "status": "success", "cookies": cookies}
    mock_redis = _build_mock_redis(get_return=json.dumps(data))
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    result = await manager.get_status("sess_success")

    assert result["status"] == "success"
    assert result["user_id"] == "user_success"
    assert result["cookies"] == cookies


@pytest.mark.asyncio
async def test_login_manager_get_status_expired() -> None:
    """session 不存在返回 expired。"""
    mock_redis = _build_mock_redis(get_return=None)
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    result = await manager.get_status("nonexistent_sess")

    assert result["status"] == "expired"


# ----------------------------------------------------------------------
# QrCodeLoginManager.cleanup
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_login_manager_cleanup() -> None:
    """验证删除 Redis key。"""
    mock_redis = _build_mock_redis()
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    await manager.cleanup("sess_to_delete")

    mock_redis._client.delete.assert_awaited_once()
    delete_args = mock_redis._client.delete.call_args
    assert delete_args.args[0] == "qrcode:sess_to_delete"


@pytest.mark.asyncio
async def test_login_manager_cleanup_not_connected() -> None:
    """Redis 未连接时 cleanup 应跳过删除。"""
    mock_redis = _build_mock_redis()
    mock_redis.is_connected = False
    mock_redis._client = None
    manager = QrCodeLoginManager(redis_cache=mock_redis)

    await manager.cleanup("sess_no_redis")

    mock_redis._client is None
