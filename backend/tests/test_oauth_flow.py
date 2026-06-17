"""OAuth 2.0 授权码流程单元测试。

覆盖：
- test_wechat_authorize_url：微信授权 URL 含 client_id、redirect_uri、state、#wechat_redirect
- test_weibo_authorize_url：微博授权 URL 含 client_id、redirect_uri、state
- test_bilibili_authorize_url：B站授权 URL 格式
- test_douyin_authorize_url：抖音授权 URL 格式
- test_handle_callback_success：mock httpx POST，验证返回 access_token + refresh_token
- test_handle_callback_failure：mock httpx 返回错误，验证抛 ValueError
- test_refresh_token_success：mock httpx POST，验证返回新 token
- test_refresh_token_failure：mock httpx 返回错误，验证抛 ValueError
- test_state_generate_and_validate：mock Redis，验证 state 生成与校验
- test_state_invalid_returns_none：mock Redis，无效 state 返回 None
- test_state_one_time_use：state 校验后再次校验返回 None
- test_oauth_factory：各平台返回正确类型，未知平台返回 None
- test_parse_token_response_wechat：微信响应解析
- test_parse_token_response_weibo：微博响应解析

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.services.oauth_flow import (
    BilibiliOAuthFlow,
    DouyinOAuthFlow,
    OAuthFlow,
    OAuthFlowFactory,
    StateManager,
    WechatOAuthFlow,
    WeiboOAuthFlow,
)


# ----------------------------------------------------------------------
# 辅助：构造 mock httpx 响应与 AsyncClient
# ----------------------------------------------------------------------
def _mock_json_response(json_data: dict, status_code: int = 200) -> Any:
    """构造一个 mock httpx 响应对象。"""
    resp = MagicMock()
    resp.status_code = status_code
    resp.raise_for_status = MagicMock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "error", request=MagicMock(), response=resp
        )
    resp.json = MagicMock(return_value=json_data)
    return resp


def _mock_async_client(post_resp: Any = None, post_side_effect: Any = None) -> Any:
    """构造一个 mock httpx.AsyncClient。"""
    client = AsyncMock()
    if post_side_effect is not None:
        client.post = AsyncMock(side_effect=post_side_effect)
    elif post_resp is not None:
        client.post = AsyncMock(return_value=post_resp)
    return client


# ----------------------------------------------------------------------
# 授权 URL 生成
# ----------------------------------------------------------------------
def test_wechat_authorize_url() -> None:
    """微信授权 URL 应包含 client_id、redirect_uri、state、#wechat_redirect。"""
    flow = WechatOAuthFlow(
        client_id="wx_test_appid",
        client_secret="wx_test_secret",
        redirect_uri="http://localhost:8000/api/platforms/oauth/callback",
    )
    url = flow.build_authorize_url("test_state_123")

    assert url.startswith(WechatOAuthFlow.authorize_url)
    assert "appid=wx_test_appid" in url
    assert "redirect_uri=" in url
    assert "state=test_state_123" in url
    assert "scope=snsapi_userinfo" in url
    assert "response_type=code" in url
    assert url.endswith("#wechat_redirect")


def test_weibo_authorize_url() -> None:
    """微博授权 URL 应包含 client_id、redirect_uri、state。"""
    flow = WeiboOAuthFlow(
        client_id="weibo_test_key",
        client_secret="weibo_test_secret",
    )
    url = flow.build_authorize_url("weibo_state_abc")

    assert url.startswith(WeiboOAuthFlow.authorize_url)
    assert "client_id=weibo_test_key" in url
    assert "redirect_uri=" in url
    assert "state=weibo_state_abc" in url
    assert "scope=all" in url
    assert "response_type=code" in url


def test_bilibili_authorize_url() -> None:
    """B站授权 URL 应包含 client_id、redirect_uri、state。"""
    flow = BilibiliOAuthFlow(
        client_id="bili_test_id",
        client_secret="bili_test_secret",
    )
    url = flow.build_authorize_url("bili_state_xyz")

    assert url.startswith(BilibiliOAuthFlow.authorize_url)
    assert "client_id=bili_test_id" in url
    assert "redirect_uri=" in url
    assert "state=bili_state_xyz" in url
    assert "scope=info" in url
    assert "response_type=code" in url


def test_douyin_authorize_url() -> None:
    """抖音授权 URL 应包含 client_key、redirect_uri、state。"""
    flow = DouyinOAuthFlow(
        client_id="dy_test_key",
        client_secret="dy_test_secret",
    )
    url = flow.build_authorize_url("dy_state_456")

    assert url.startswith(DouyinOAuthFlow.authorize_url)
    # 抖音使用 client_key 而非 client_id
    assert "client_key=dy_test_key" in url
    assert "redirect_uri=" in url
    assert "state=dy_state_456" in url
    assert "scope=" in url
    assert "response_type=code" in url


def test_authorize_url_with_empty_client_id() -> None:
    """client_id 为空时仍应生成 URL（用空字符串）。"""
    flow = WechatOAuthFlow(client_id="", client_secret="")
    url = flow.build_authorize_url("state_x")
    assert "appid=" in url
    assert "state=state_x" in url


# ----------------------------------------------------------------------
# handle_callback 成功路径
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_handle_callback_success() -> None:
    """mock httpx POST，验证 handle_callback 返回 access_token + refresh_token。"""
    mock_resp = _mock_json_response(
        {
            "access_token": "access_tok_123",
            "refresh_token": "refresh_tok_456",
            "expires_in": 7200,
            "openid": "openid_abc",
        }
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WechatOAuthFlow(
        client_id="wx_id",
        client_secret="wx_secret",
        client=mock_client,
    )
    result = await flow.handle_callback("auth_code_xyz")

    assert result["access_token"] == "access_tok_123"
    assert result["refresh_token"] == "refresh_tok_456"
    assert result["expires_in"] == 7200
    assert result["account_id"] == "openid_abc"
    # account_name 默认与 openid 一致
    assert result["account_name"] == "openid_abc"

    # 验证 POST 调用参数
    mock_client.post.assert_awaited_once()
    call_args = mock_client.post.call_args
    assert call_args.args[0] == WechatOAuthFlow.token_url
    posted_data = call_args.kwargs.get("data") or call_args.args[1]
    assert posted_data["code"] == "auth_code_xyz"
    assert posted_data["grant_type"] == "authorization_code"
    assert posted_data["client_id"] == "wx_id"


@pytest.mark.asyncio
async def test_handle_callback_bilibili_success() -> None:
    """B站 handle_callback 应正确解析 mid。"""
    mock_resp = _mock_json_response(
        {
            "access_token": "bili_access",
            "refresh_token": "bili_refresh",
            "expires_in": 2592000,
            "mid": 12345,
        }
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = BilibiliOAuthFlow(
        client_id="bili_id",
        client_secret="bili_secret",
        client=mock_client,
    )
    result = await flow.handle_callback("code_bili")

    assert result["access_token"] == "bili_access"
    assert result["refresh_token"] == "bili_refresh"
    assert result["expires_in"] == 2592000
    assert result["account_id"] == "12345"


@pytest.mark.asyncio
async def test_handle_callback_douyin_success() -> None:
    """抖音 handle_callback 应正确解析 open_id（嵌套在 data 中）。"""
    mock_resp = _mock_json_response(
        {
            "data": {
                "access_token": "dy_access",
                "refresh_token": "dy_refresh",
                "expires_in": 86400,
                "open_id": "dy_open_id",
            }
        }
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = DouyinOAuthFlow(
        client_id="dy_key",
        client_secret="dy_secret",
        client=mock_client,
    )
    result = await flow.handle_callback("code_dy")

    assert result["access_token"] == "dy_access"
    assert result["refresh_token"] == "dy_refresh"
    assert result["expires_in"] == 86400
    assert result["account_id"] == "dy_open_id"


# ----------------------------------------------------------------------
# handle_callback 失败路径
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_handle_callback_failure() -> None:
    """mock httpx 返回错误，验证抛 ValueError。"""
    mock_resp = _mock_json_response(
        {"errcode": 40029, "errmsg": "invalid code"}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WechatOAuthFlow(
        client_id="wx_id",
        client_secret="wx_secret",
        client=mock_client,
    )
    with pytest.raises(ValueError, match="授权失败"):
        await flow.handle_callback("bad_code")


@pytest.mark.asyncio
async def test_handle_callback_http_error() -> None:
    """HTTP 错误（如 500）应抛 ValueError。"""
    mock_resp = _mock_json_response({"error": "server error"}, status_code=500)
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WeiboOAuthFlow(
        client_id="weibo_id",
        client_secret="weibo_secret",
        client=mock_client,
    )
    with pytest.raises(ValueError, match="token 请求失败"):
        await flow.handle_callback("code_x")


@pytest.mark.asyncio
async def test_handle_callback_network_error() -> None:
    """网络异常（httpx.HTTPError）应抛 ValueError。"""
    mock_client = _mock_async_client(
        post_side_effect=httpx.ConnectError("connection refused")
    )

    flow = BilibiliOAuthFlow(
        client_id="bili_id",
        client_secret="bili_secret",
        client=mock_client,
    )
    with pytest.raises(ValueError, match="token 请求失败"):
        await flow.handle_callback("code_x")


# ----------------------------------------------------------------------
# refresh_token 成功路径
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_refresh_token_success() -> None:
    """mock httpx POST，验证 refresh_token 返回新 token。"""
    mock_resp = _mock_json_response(
        {
            "access_token": "new_access_tok",
            "refresh_token": "new_refresh_tok",
            "expires_in": 7200,
            "openid": "openid_abc",
        }
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WechatOAuthFlow(
        client_id="wx_id",
        client_secret="wx_secret",
        client=mock_client,
    )
    result = await flow.refresh_token("old_refresh_tok")

    assert result["access_token"] == "new_access_tok"
    assert result["refresh_token"] == "new_refresh_tok"
    assert result["expires_in"] == 7200

    # 验证 POST 调用参数
    mock_client.post.assert_awaited_once()
    call_args = mock_client.post.call_args
    assert call_args.args[0] == WechatOAuthFlow.refresh_url
    posted_data = call_args.kwargs.get("data") or call_args.args[1]
    assert posted_data["grant_type"] == "refresh_token"
    assert posted_data["refresh_token"] == "old_refresh_tok"


@pytest.mark.asyncio
async def test_refresh_token_keeps_old_when_missing() -> None:
    """平台未返回新 refresh_token 时应沿用旧值。"""
    mock_resp = _mock_json_response(
        {
            "access_token": "new_access",
            "expires_in": 3600,
            # 无 refresh_token 字段
        }
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WeiboOAuthFlow(
        client_id="weibo_id",
        client_secret="weibo_secret",
        client=mock_client,
    )
    result = await flow.refresh_token("old_refresh")
    assert result["access_token"] == "new_access"
    assert result["refresh_token"] == "old_refresh"
    assert result["expires_in"] == 3600


# ----------------------------------------------------------------------
# refresh_token 失败路径
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_refresh_token_failure() -> None:
    """mock httpx 返回错误，验证 refresh_token 抛 ValueError。"""
    mock_resp = _mock_json_response(
        {"errcode": 40030, "errmsg": "invalid refresh_token"}
    )
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = WechatOAuthFlow(
        client_id="wx_id",
        client_secret="wx_secret",
        client=mock_client,
    )
    with pytest.raises(ValueError, match="刷新失败"):
        await flow.refresh_token("bad_refresh")


@pytest.mark.asyncio
async def test_refresh_token_http_error() -> None:
    """HTTP 错误应抛 ValueError。"""
    mock_resp = _mock_json_response({"error": "server"}, status_code=500)
    mock_client = _mock_async_client(post_resp=mock_resp)

    flow = BilibiliOAuthFlow(
        client_id="bili_id",
        client_secret="bili_secret",
        client=mock_client,
    )
    with pytest.raises(ValueError, match="刷新请求失败"):
        await flow.refresh_token("old_refresh")


# ----------------------------------------------------------------------
# StateManager
# ----------------------------------------------------------------------
def _build_mock_redis(
    get_return: Any = None,
    set_return: bool = True,
    delete_return: bool = True,
) -> Any:
    """构造一个 mock RedisCache。"""
    cache = MagicMock()
    cache._get = AsyncMock(return_value=get_return)
    cache._set = AsyncMock(return_value=set_return)
    cache._delete = AsyncMock(return_value=delete_return)
    return cache


@pytest.mark.asyncio
async def test_state_generate_and_validate() -> None:
    """mock Redis，验证 state 生成与校验。"""
    stored_value: dict[str, str] = {}

    async def fake_set(key: str, value: str, ttl: int) -> bool:
        stored_value["key"] = key
        stored_value["value"] = value
        stored_value["ttl"] = ttl
        return True

    async def fake_get(key: str) -> Any:
        if key == stored_value.get("key"):
            return stored_value.get("value")
        return None

    deleted_keys: list[str] = []

    async def fake_delete(key: str) -> bool:
        deleted_keys.append(key)
        return True

    mock_cache = MagicMock()
    mock_cache._set = AsyncMock(side_effect=fake_set)
    mock_cache._get = AsyncMock(side_effect=fake_get)
    mock_cache._delete = AsyncMock(side_effect=fake_delete)

    manager = StateManager(mock_cache)
    state = await manager.generate_state("user_123", "wechat")

    assert isinstance(state, str)
    assert len(state) > 0
    # 验证 key 前缀与 TTL
    assert stored_value["key"].startswith("oauth:state:")
    assert stored_value["ttl"] == 600
    # 验证存储的值是 JSON
    parsed = json.loads(stored_value["value"])
    assert parsed["user_id"] == "user_123"
    assert parsed["platform"] == "wechat"

    # 校验 state
    result = await manager.validate_state(state)
    assert result is not None
    assert result["user_id"] == "user_123"
    assert result["platform"] == "wechat"
    # 校验后应删除
    assert stored_value["key"] in deleted_keys


@pytest.mark.asyncio
async def test_state_invalid_returns_none() -> None:
    """mock Redis，无效 state 返回 None。"""
    mock_cache = _build_mock_redis(get_return=None)
    manager = StateManager(mock_cache)

    result = await manager.validate_state("nonexistent_state")
    assert result is None
    # 不应调用 delete
    mock_cache._delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_state_one_time_use() -> None:
    """state 校验后再次校验返回 None（一次性使用）。"""
    stored: dict[str, str] = {}

    async def fake_set(key: str, value: str, ttl: int) -> bool:
        stored[key] = value
        return True

    async def fake_get(key: str) -> Any:
        return stored.get(key)

    async def fake_delete(key: str) -> bool:
        stored.pop(key, None)
        return True

    mock_cache = MagicMock()
    mock_cache._set = AsyncMock(side_effect=fake_set)
    mock_cache._get = AsyncMock(side_effect=fake_get)
    mock_cache._delete = AsyncMock(side_effect=fake_delete)

    manager = StateManager(mock_cache)
    state = await manager.generate_state("user_456", "weibo")

    # 第一次校验成功
    result1 = await manager.validate_state(state)
    assert result1 is not None
    assert result1["user_id"] == "user_456"

    # 第二次校验应返回 None（已被删除）
    result2 = await manager.validate_state(state)
    assert result2 is None


@pytest.mark.asyncio
async def test_state_validate_empty_state() -> None:
    """空 state 应返回 None。"""
    mock_cache = _build_mock_redis(get_return=None)
    manager = StateManager(mock_cache)

    assert await manager.validate_state("") is None
    mock_cache._get.assert_not_awaited()


@pytest.mark.asyncio
async def test_state_validate_corrupted_data() -> None:
    """state 对应的值反序列化失败时应返回 None。"""
    mock_cache = _build_mock_redis(get_return="not-a-valid-json")
    manager = StateManager(mock_cache)

    result = await manager.validate_state("state_with_bad_data")
    assert result is None


# ----------------------------------------------------------------------
# OAuthFlowFactory
# ----------------------------------------------------------------------
def test_oauth_factory_returns_correct_types() -> None:
    """各平台应返回正确类型的 OAuthFlow 实例。"""
    assert isinstance(OAuthFlowFactory.get_flow("wechat"), WechatOAuthFlow)
    assert isinstance(OAuthFlowFactory.get_flow("weibo"), WeiboOAuthFlow)
    assert isinstance(OAuthFlowFactory.get_flow("bilibili"), BilibiliOAuthFlow)
    assert isinstance(OAuthFlowFactory.get_flow("douyin"), DouyinOAuthFlow)


def test_oauth_factory_unknown_returns_none() -> None:
    """未知平台应返回 None。"""
    assert OAuthFlowFactory.get_flow("unknown") is None
    assert OAuthFlowFactory.get_flow("") is None
    assert OAuthFlowFactory.get_flow("xiaohongshu") is None


def test_oauth_factory_returns_instances() -> None:
    """每次调用应返回新实例。"""
    flow1 = OAuthFlowFactory.get_flow("wechat")
    flow2 = OAuthFlowFactory.get_flow("wechat")
    assert flow1 is not flow2
    assert isinstance(flow1, WechatOAuthFlow)
    assert isinstance(flow2, WechatOAuthFlow)


# ----------------------------------------------------------------------
# _parse_token_response
# ----------------------------------------------------------------------
def test_parse_token_response_wechat() -> None:
    """微信响应解析：openid → account_id。"""
    flow = WechatOAuthFlow(client_id="x", client_secret="y")
    response = {
        "access_token": "wx_access",
        "refresh_token": "wx_refresh",
        "expires_in": 7200,
        "openid": "wx_openid_abc",
        "scope": "snsapi_userinfo",
    }
    parsed = flow._parse_token_response(response)

    assert parsed["access_token"] == "wx_access"
    assert parsed["refresh_token"] == "wx_refresh"
    assert parsed["expires_in"] == 7200
    assert parsed["account_id"] == "wx_openid_abc"
    assert parsed["account_name"] == "wx_openid_abc"


def test_parse_token_response_weibo() -> None:
    """微博响应解析：uid → account_id，remind_in 兜底 expires_in。"""
    flow = WeiboOAuthFlow(client_id="x", client_secret="y")
    response = {
        "access_token": "weibo_access",
        "expires_in": 86400,
        "uid": "weibo_uid_123",
        "remind_in": 157679999,
    }
    parsed = flow._parse_token_response(response)

    assert parsed["access_token"] == "weibo_access"
    assert parsed["refresh_token"] == ""  # 微博不返回 refresh_token
    assert parsed["expires_in"] == 86400
    assert parsed["account_id"] == "weibo_uid_123"
    assert parsed["account_name"] == "weibo_uid_123"


def test_parse_token_response_bilibili() -> None:
    """B站响应解析：mid → account_id。"""
    flow = BilibiliOAuthFlow(client_id="x", client_secret="y")
    response = {
        "access_token": "bili_access",
        "refresh_token": "bili_refresh",
        "expires_in": 2592000,
        "mid": 67890,
    }
    parsed = flow._parse_token_response(response)

    assert parsed["access_token"] == "bili_access"
    assert parsed["refresh_token"] == "bili_refresh"
    assert parsed["expires_in"] == 2592000
    assert parsed["account_id"] == "67890"  # mid 转字符串


def test_parse_token_response_douyin() -> None:
    """抖音响应解析：open_id → account_id。"""
    flow = DouyinOAuthFlow(client_id="x", client_secret="y")
    response = {
        "access_token": "dy_access",
        "expires_in": 86400,
        "refresh_expires_in": 2592000,
        "open_id": "dy_open_id",
        "refresh_token": "dy_refresh",
    }
    parsed = flow._parse_token_response(response)

    assert parsed["access_token"] == "dy_access"
    assert parsed["refresh_token"] == "dy_refresh"
    assert parsed["expires_in"] == 86400
    assert parsed["account_id"] == "dy_open_id"


def test_parse_token_response_default_missing_fields() -> None:
    """默认解析器对缺失字段应返回空值/0。"""
    flow = WeiboOAuthFlow(client_id="x", client_secret="y")
    parsed = flow._parse_token_response({"access_token": "only_access"})
    assert parsed["access_token"] == "only_access"
    assert parsed["refresh_token"] == ""
    assert parsed["expires_in"] == 0
    assert parsed["account_id"] == ""
