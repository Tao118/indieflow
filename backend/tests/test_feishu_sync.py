"""飞书多维表格同步服务单元测试。

覆盖：
- test_get_tenant_token_success：mock httpx POST，验证返回 token
- test_get_tenant_token_cache_hit：第二次调用不发起 HTTP 请求（命中缓存）
- test_get_tenant_token_cache_refresh：缓存过期后自动刷新
- test_get_tenant_token_failure：平台返回错误时抛 ValueError
- test_get_tenant_token_http_error：HTTP 异常时抛 ValueError
- test_upsert_record_create：无匹配记录时新增
- test_upsert_record_update：有匹配记录时更新
- test_upsert_record_failure：新增失败时返回 failed
- test_batch_upsert_mixed：批量 upsert 部分新增部分更新
- test_batch_upsert_empty：空列表返回全零
- test_batch_upsert_missing_filter_key：缺少 filter_key 的记录计为 failed
- test_sync_video_overview_filters_non_public：过滤自见/私密/未通过/审核中/已删除
- test_sync_video_overview_success：正常同步三平台数据
- test_sync_video_overview_empty：空列表直接返回成功
- test_sync_video_overview_config_incomplete：配置不完整返回错误不抛异常
- test_sync_video_overview_token_error：token 获取失败不抛异常
- test_sync_tracking_data_success：追踪数据同步
- test_sync_tracking_data_empty：空列表直接返回成功
- test_sync_tracking_data_config_incomplete：配置不完整返回错误
- test_load_feishu_config_env：从环境变量读取
- test_load_feishu_config_user_override：user_config 覆盖环境变量
- test_build_overview_fields_engagement：互动率计算
- test_build_tracking_fields_trend：趋势判断
- test_filter_public_videos：过滤逻辑

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.services import feishu_sync
from app.services.feishu_sync import (
    _build_overview_fields,
    _build_tracking_fields,
    _filter_public_videos,
    batch_upsert,
    get_tenant_token,
    load_feishu_config,
    sync_tracking_data,
    sync_video_overview,
    upsert_record,
)


# ----------------------------------------------------------------------
# 辅助：构造 mock httpx 响应与 AsyncClient
# ----------------------------------------------------------------------
def _mock_response(json_data: dict, status_code: int = 200) -> Any:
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


def _mock_client(
    get_resp: Any = None,
    post_resp: Any = None,
    put_resp: Any = None,
    get_side_effect: Any = None,
    post_side_effect: Any = None,
    put_side_effect: Any = None,
) -> Any:
    """构造一个 mock httpx.AsyncClient，支持自定义各方法的返回值或副作用。"""
    client = AsyncMock()
    if get_side_effect is not None:
        client.get = AsyncMock(side_effect=get_side_effect)
    elif get_resp is not None:
        client.get = AsyncMock(return_value=get_resp)

    if post_side_effect is not None:
        client.post = AsyncMock(side_effect=post_side_effect)
    elif post_resp is not None:
        client.post = AsyncMock(return_value=post_resp)

    if put_side_effect is not None:
        client.put = AsyncMock(side_effect=put_side_effect)
    elif put_resp is not None:
        client.put = AsyncMock(return_value=put_resp)

    client.is_closed = False
    return client


@pytest.fixture(autouse=True)
def _reset_cache() -> Any:
    """每个测试前清空 token 缓存，避免测试间互相干扰。"""
    feishu_sync._reset_token_cache()
    yield
    feishu_sync._reset_token_cache()


# ----------------------------------------------------------------------
# 配置常量
# ----------------------------------------------------------------------
_APP_ID = "cli_test_app_id"
_APP_SECRET = "test_app_secret"
_BASE_TOKEN = "basetoken123"
_TABLE_OVERVIEW = "tblOverview456"
_TABLE_TRACKING = "tblTracking789"

_CONFIG_OVERVIEW = {
    "app_id": _APP_ID,
    "app_secret": _APP_SECRET,
    "base_token": _BASE_TOKEN,
    "table_overview": _TABLE_OVERVIEW,
}

_CONFIG_TRACKING = {
    "app_id": _APP_ID,
    "app_secret": _APP_SECRET,
    "base_token": _BASE_TOKEN,
    "table_tracking": _TABLE_TRACKING,
}


# ======================================================================
# get_tenant_token
# ======================================================================
@pytest.mark.asyncio
async def test_get_tenant_token_success() -> None:
    """mock httpx POST，验证返回 tenant_access_token。"""
    mock_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok_abc123", "expire": 7200}
    )
    mock_client = _mock_client(post_resp=mock_resp)

    token = await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)

    assert token == "tok_abc123"
    mock_client.post.assert_awaited_once()
    call_args = mock_client.post.call_args
    assert call_args.args[0] == feishu_sync._TOKEN_URL
    posted_json = call_args.kwargs.get("json")
    assert posted_json["app_id"] == _APP_ID
    assert posted_json["app_secret"] == _APP_SECRET


@pytest.mark.asyncio
async def test_get_tenant_token_cache_hit() -> None:
    """第二次调用不应发起 HTTP 请求（命中缓存）。"""
    mock_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok_cached", "expire": 7200}
    )
    mock_client = _mock_client(post_resp=mock_resp)

    token1 = await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)
    token2 = await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)

    assert token1 == "tok_cached"
    assert token2 == "tok_cached"
    # 只应发起一次 POST 请求
    assert mock_client.post.await_count == 1


@pytest.mark.asyncio
async def test_get_tenant_token_cache_refresh() -> None:
    """缓存过期后应自动刷新 token。"""
    import time as _time

    mock_resp1 = _mock_response(
        {"code": 0, "tenant_access_token": "tok_old", "expire": 7200}
    )
    mock_resp2 = _mock_response(
        {"code": 0, "tenant_access_token": "tok_new", "expire": 7200}
    )
    mock_client = _mock_client(post_side_effect=[mock_resp1, mock_resp2])

    token1 = await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)
    assert token1 == "tok_old"

    # 手动让缓存过期
    feishu_sync._token_cache[_APP_ID] = ("tok_old", _time.time() - 1)

    token2 = await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)
    assert token2 == "tok_new"
    assert mock_client.post.await_count == 2


@pytest.mark.asyncio
async def test_get_tenant_token_failure() -> None:
    """平台返回 code != 0 时应抛 ValueError。"""
    mock_resp = _mock_response({"code": 99991663, "msg": "app_id 无效"})
    mock_client = _mock_client(post_resp=mock_resp)

    with pytest.raises(ValueError, match="获取飞书 token 失败"):
        await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)


@pytest.mark.asyncio
async def test_get_tenant_token_http_error() -> None:
    """HTTP 异常时应抛 ValueError。"""
    mock_client = _mock_client(
        post_side_effect=httpx.ConnectError("connection refused")
    )

    with pytest.raises(ValueError, match="获取飞书 token 请求失败"):
        await get_tenant_token(_APP_ID, _APP_SECRET, client=mock_client)


# ======================================================================
# upsert_record
# ======================================================================
@pytest.mark.asyncio
async def test_upsert_record_create() -> None:
    """无匹配记录时新增。"""
    # GET 查询返回空 items
    get_resp = _mock_response({"code": 0, "data": {"items": []}})
    # POST 新增返回成功
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_new_001"}}}
    )
    mock_client = _mock_client(get_resp=get_resp, post_resp=post_resp)

    fields = {"标题": "测试视频", "播放量": 1000}
    result = await upsert_record(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        fields, "标题", "测试视频", client=mock_client,
    )

    assert result["action"] == "create"
    assert result["record_id"] == "rec_new_001"
    mock_client.get.assert_awaited_once()
    mock_client.post.assert_awaited_once()


@pytest.mark.asyncio
async def test_upsert_record_update() -> None:
    """有匹配记录时更新。"""
    # GET 查询返回已存在记录
    get_resp = _mock_response(
        {"code": 0, "data": {"items": [{"record_id": "rec_existing_001"}]}}
    )
    # PUT 更新返回成功
    put_resp = _mock_response({"code": 0, "data": {"record": {"record_id": "rec_existing_001"}}})
    mock_client = _mock_client(get_resp=get_resp, put_resp=put_resp)

    fields = {"标题": "测试视频", "播放量": 2000}
    result = await upsert_record(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        fields, "标题", "测试视频", client=mock_client,
    )

    assert result["action"] == "update"
    assert result["record_id"] == "rec_existing_001"
    mock_client.get.assert_awaited_once()
    mock_client.put.assert_awaited_once()
    # 不应调用 POST（新增）
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_upsert_record_create_failure() -> None:
    """新增失败时返回 action=failed。"""
    get_resp = _mock_response({"code": 0, "data": {"items": []}})
    post_resp = _mock_response({"code": -1, "msg": "字段格式错误"})
    mock_client = _mock_client(get_resp=get_resp, post_resp=post_resp)

    fields = {"标题": "测试视频"}
    result = await upsert_record(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        fields, "标题", "测试视频", client=mock_client,
    )

    assert result["action"] == "failed"


@pytest.mark.asyncio
async def test_upsert_record_update_failure() -> None:
    """更新失败时返回 action=failed。"""
    get_resp = _mock_response(
        {"code": 0, "data": {"items": [{"record_id": "rec_001"}]}}
    )
    put_resp = _mock_response({"code": -1, "msg": "权限不足"})
    mock_client = _mock_client(get_resp=get_resp, put_resp=put_resp)

    fields = {"标题": "测试视频"}
    result = await upsert_record(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        fields, "标题", "测试视频", client=mock_client,
    )

    assert result["action"] == "failed"


# ======================================================================
# batch_upsert
# ======================================================================
@pytest.mark.asyncio
async def test_batch_upsert_mixed() -> None:
    """批量 upsert：部分新增部分更新。"""
    # GET 拉取全量记录，返回一条已存在的
    get_resp = _mock_response(
        {
            "code": 0,
            "data": {
                "items": [{"record_id": "rec_001", "fields": {"标题": "视频A"}}],
                "has_more": False,
            },
        }
    )
    # POST 新增（视频B）
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_002"}}}
    )
    # PUT 更新（视频A）
    put_resp = _mock_response({"code": 0, "data": {"record": {"record_id": "rec_001"}}})
    mock_client = _mock_client(get_resp=get_resp, post_resp=post_resp, put_resp=put_resp)

    records = [
        {"标题": "视频A", "播放量": 2000},
        {"标题": "视频B", "播放量": 500},
    ]
    result = await batch_upsert(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        records, "标题", client=mock_client,
    )

    assert result["created"] == 1
    assert result["updated"] == 1
    assert result["failed"] == 0
    assert result["total"] == 2


@pytest.mark.asyncio
async def test_batch_upsert_empty() -> None:
    """空列表应返回全零，不发起任何请求。"""
    mock_client = _mock_client()
    result = await batch_upsert(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        [], "标题", client=mock_client,
    )

    assert result == {"created": 0, "updated": 0, "failed": 0, "total": 0}
    mock_client.get.assert_not_awaited()
    mock_client.post.assert_not_awaited()
    mock_client.put.assert_not_awaited()


@pytest.mark.asyncio
async def test_batch_upsert_missing_filter_key() -> None:
    """缺少 filter_key 的记录应计为 failed。"""
    get_resp = _mock_response({"code": 0, "data": {"items": [], "has_more": False}})
    mock_client = _mock_client(get_resp=get_resp)

    records = [{"播放量": 100}]  # 缺少 "标题" 字段
    result = await batch_upsert(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        records, "标题", client=mock_client,
    )

    assert result["failed"] == 1
    assert result["total"] == 1


@pytest.mark.asyncio
async def test_batch_upsert_all_create() -> None:
    """全部新增场景。"""
    get_resp = _mock_response({"code": 0, "data": {"items": [], "has_more": False}})
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_new"}}}
    )
    mock_client = _mock_client(get_resp=get_resp, post_resp=post_resp)

    records = [
        {"标题": "视频1", "播放量": 100},
        {"标题": "视频2", "播放量": 200},
    ]
    result = await batch_upsert(
        "tok", _BASE_TOKEN, _TABLE_OVERVIEW,
        records, "标题", client=mock_client,
    )

    assert result["created"] == 2
    assert result["updated"] == 0
    assert result["failed"] == 0


# ======================================================================
# sync_video_overview
# ======================================================================
@pytest.mark.asyncio
async def test_sync_video_overview_filters_non_public() -> None:
    """过滤非公开状态视频（自见/私密/未通过/审核中/已删除）。"""
    # token 响应
    token_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok_sync", "expire": 7200}
    )
    # GET 拉取记录返回空
    get_resp = _mock_response({"code": 0, "data": {"items": [], "has_more": False}})
    # POST 新增返回成功
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_001"}}}
    )
    mock_client = _mock_client(
        post_side_effect=[token_resp, post_resp, post_resp], get_resp=get_resp
    )

    stats = [
        {"title": "公开视频", "platform": "douyin", "status": "公开", "plays": 1000,
         "likes": 10, "comments": 5, "shares": 2},
        {"title": "私密视频", "platform": "douyin", "status": "私密", "plays": 500},
        {"title": "自见视频", "platform": "bilibili", "status": "自见", "plays": 300},
        {"title": "未通过视频", "platform": "shipinhao", "status": "未通过", "plays": 200},
        {"title": "审核中视频", "platform": "douyin", "status": "审核中", "plays": 100},
        {"title": "已删除视频", "platform": "douyin", "status": "已删除", "plays": 50},
        {"title": "无状态视频", "platform": "bilibili", "plays": 800,
         "likes": 20, "comments": 8, "shares": 3},
    ]
    result = await sync_video_overview(stats, _CONFIG_OVERVIEW, client=mock_client)

    # 过滤掉 5 条非公开，保留 2 条（公开视频 + 无状态视频）
    assert result["skipped"] == 5
    assert result["created"] == 2
    assert result["success"] is True


@pytest.mark.asyncio
async def test_sync_video_overview_success_three_platforms() -> None:
    """正常同步三平台数据。"""
    token_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok_3p", "expire": 7200}
    )
    get_resp = _mock_response({"code": 0, "data": {"items": [], "has_more": False}})
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_x"}}}
    )
    mock_client = _mock_client(
        post_side_effect=[token_resp, post_resp, post_resp, post_resp],
        get_resp=get_resp,
    )

    stats = [
        {"title": "抖音视频", "platform": "douyin", "plays": 1000,
         "likes": 100, "comments": 50, "shares": 20, "status": "公开"},
        {"title": "B站视频", "platform": "bilibili", "plays": 2000,
         "likes": 200, "comments": 80, "shares": 40, "status": "公开"},
        {"title": "视频号视频", "platform": "shipinhao", "plays": 3000,
         "likes": 300, "comments": 120, "shares": 60, "status": "公开"},
    ]
    result = await sync_video_overview(stats, _CONFIG_OVERVIEW, client=mock_client)

    assert result["success"] is True
    assert result["created"] == 3
    assert result["skipped"] == 0
    assert result["total"] == 3


@pytest.mark.asyncio
async def test_sync_video_overview_empty() -> None:
    """空列表应直接返回成功，不发起请求。"""
    mock_client = _mock_client()
    result = await sync_video_overview([], _CONFIG_OVERVIEW, client=mock_client)

    assert result["success"] is True
    assert result["total"] == 0
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_video_overview_config_incomplete() -> None:
    """配置不完整应返回错误，不抛异常。"""
    mock_client = _mock_client()
    incomplete_config = {"app_id": "", "app_secret": "", "base_token": "", "table_overview": ""}

    stats = [{"title": "视频", "plays": 100}]
    result = await sync_video_overview(stats, incomplete_config, client=mock_client)

    assert result["success"] is False
    assert "配置不完整" in result["error"]
    # 不应发起任何请求
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_video_overview_token_error_no_raise() -> None:
    """token 获取失败时不抛异常，返回 success=False。"""
    # token 接口返回错误
    token_resp = _mock_response({"code": 99991663, "msg": "invalid app_id"})
    mock_client = _mock_client(post_resp=token_resp)

    stats = [{"title": "视频", "platform": "douyin", "plays": 100, "status": "公开"}]
    result = await sync_video_overview(stats, _CONFIG_OVERVIEW, client=mock_client)

    assert result["success"] is False
    assert "token" in result["error"]


@pytest.mark.asyncio
async def test_sync_video_overview_all_filtered() -> None:
    """全部视频被过滤时返回成功，created=0。"""
    token_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok", "expire": 7200}
    )
    mock_client = _mock_client(post_resp=token_resp)

    stats = [
        {"title": "私密1", "platform": "douyin", "status": "私密", "plays": 100},
        {"title": "自见2", "platform": "douyin", "status": "自见", "plays": 200},
    ]
    result = await sync_video_overview(stats, _CONFIG_OVERVIEW, client=mock_client)

    assert result["success"] is True
    assert result["skipped"] == 2
    assert result["created"] == 0


# ======================================================================
# sync_tracking_data
# ======================================================================
@pytest.mark.asyncio
async def test_sync_tracking_data_success() -> None:
    """追踪数据同步成功。"""
    token_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok_track", "expire": 7200}
    )
    get_resp = _mock_response({"code": 0, "data": {"items": [], "has_more": False}})
    post_resp = _mock_response(
        {"code": 0, "data": {"record": {"record_id": "rec_t1"}}}
    )
    mock_client = _mock_client(
        post_side_effect=[token_resp, post_resp], get_resp=get_resp,
    )

    tracking_data = [
        {
            "video_title": "爆款视频",
            "platform": "douyin",
            "checkpoint_time": "2026-06-19 10:00:00",
            "hours_since_publish": 2.5,
            "plays": 50000,
            "plays_per_hour": 20000,
            "likes": 5000,
            "comments": 800,
            "ctr5s": 35.2,
            "engagement_rate": 12.5,
            "avg_duration_sec": 15,
            "predicted_final_plays": 200000,
            "predicted_tier": "S",
            "confidence": 0.85,
        },
    ]
    result = await sync_tracking_data(tracking_data, _CONFIG_TRACKING, client=mock_client)

    assert result["success"] is True
    assert result["created"] == 1


@pytest.mark.asyncio
async def test_sync_tracking_data_empty() -> None:
    """空列表直接返回成功。"""
    mock_client = _mock_client()
    result = await sync_tracking_data([], _CONFIG_TRACKING, client=mock_client)

    assert result["success"] is True
    assert result["total"] == 0


@pytest.mark.asyncio
async def test_sync_tracking_data_config_incomplete() -> None:
    """配置不完整返回错误，不抛异常。"""
    mock_client = _mock_client()
    incomplete_config = {"app_id": "", "app_secret": "", "base_token": "", "table_tracking": ""}

    result = await sync_tracking_data(
        [{"video_title": "x"}], incomplete_config, client=mock_client
    )

    assert result["success"] is False
    assert "配置不完整" in result["error"]


@pytest.mark.asyncio
async def test_sync_tracking_data_update_existing() -> None:
    """追踪数据更新已存在记录。"""
    token_resp = _mock_response(
        {"code": 0, "tenant_access_token": "tok", "expire": 7200}
    )
    # 已存在一条记录
    get_resp = _mock_response(
        {"code": 0, "data": {"items": [{"record_id": "rec_old", "fields": {"标题": "追踪视频"}}]}}
    )
    put_resp = _mock_response({"code": 0, "data": {"record": {"record_id": "rec_old"}}})
    mock_client = _mock_client(
        post_side_effect=[token_resp], get_resp=get_resp, put_resp=put_resp,
    )

    tracking_data = [
        {"video_title": "追踪视频", "plays": 10000, "plays_per_hour": 500,
         "checkpoint_time": "2026-06-19 12:00:00"},
    ]
    result = await sync_tracking_data(tracking_data, _CONFIG_TRACKING, client=mock_client)

    assert result["success"] is True
    assert result["updated"] == 1
    assert result["created"] == 0


# ======================================================================
# load_feishu_config
# ======================================================================
def test_load_feishu_config_env() -> None:
    """从环境变量（settings）读取配置。"""
    config = load_feishu_config()
    # settings 中默认值为空字符串
    assert "app_id" in config
    assert "app_secret" in config
    assert "base_token" in config
    assert "table_overview" in config
    assert "table_tracking" in config


def test_load_feishu_config_user_override() -> None:
    """user_config 中的非空字段覆盖环境变量。"""
    user_config = {
        "app_id": "user_app_id",
        "app_secret": "user_secret",
        "base_token": "",
        "table_overview": "user_table",
    }
    config = load_feishu_config(user_config)

    assert config["app_id"] == "user_app_id"
    assert config["app_secret"] == "user_secret"
    assert config["table_overview"] == "user_table"
    # 空值不覆盖
    assert config["base_token"] == ""


def test_load_feishu_config_none() -> None:
    """user_config 为 None 时仅使用环境变量。"""
    config = load_feishu_config(None)
    assert isinstance(config, dict)
    assert set(config.keys()) == {
        "app_id", "app_secret", "base_token", "table_overview", "table_tracking"
    }


@pytest.mark.asyncio
async def test_load_user_feishu_config_returns_empty() -> None:
    """从数据库读取用户配置，当前返回空 dict（扩展点）。"""
    result = await feishu_sync.load_user_feishu_config("user_123", session=MagicMock())
    assert result == {}


# ======================================================================
# 字段映射与过滤辅助函数
# ======================================================================
def test_build_overview_fields_engagement() -> None:
    """互动率 = (点赞+评论+分享) / max(播放量,1) * 100。"""
    stat = {
        "title": "测试视频",
        "platform": "douyin",
        "publish_date": "2026-06-19 10:00:00",
        "plays": 1000,
        "likes": 100,
        "comments": 50,
        "shares": 20,
        "favorites": 30,
        "ctr": 35.5,
        "finish_rate": 60.0,
        "avg_duration": 15,
        "profile_visits": 200,
        "follower_gain": 50,
        "synced_at": "2026-06-19 12:00:00",
    }
    fields = _build_overview_fields(stat)

    assert fields["标题"] == "测试视频"
    assert fields["平台"] == "douyin"
    assert fields["播放量"] == 1000
    assert fields["点赞"] == 100
    assert fields["评论"] == 50
    assert fields["分享"] == 20
    assert fields["收藏"] == 30
    assert fields["5s完播率(%)"] == 35.5
    assert fields["完播率(%)"] == 60.0
    assert fields["均时长(s)"] == 15
    assert fields["主页访问量"] == 200
    assert fields["粉丝增量"] == 50
    assert fields["更新时间"] == "2026-06-19 12:00:00"
    # 互动率 = (100+50+20)/1000*100 = 17.0
    assert fields["互动率(%)"] == 17.0


def test_build_overview_fields_zero_plays() -> None:
    """播放量为 0 时互动率分母用 1，避免除零。"""
    stat = {"title": "零播放", "plays": 0, "likes": 10, "comments": 5, "shares": 2}
    fields = _build_overview_fields(stat)
    # 互动率 = (10+5+2)/1*100 = 1700.0
    assert fields["互动率(%)"] == 1700.0


def test_build_overview_fields_missing_keys() -> None:
    """缺失字段时使用默认值，不报错。"""
    fields = _build_overview_fields({"title": "仅标题"})
    assert fields["标题"] == "仅标题"
    assert fields["播放量"] == 0
    assert fields["互动率(%)"] == 0.0


def test_build_tracking_fields_trend_explosive() -> None:
    """增速 > 10000 时趋势为爆发。"""
    tracking = {
        "video_title": "爆款",
        "plays_per_hour": 20000,
        "confidence": 0.9,
    }
    fields = _build_tracking_fields(tracking)
    assert fields["趋势"] == "🚀 爆发"
    assert fields["置信度(%)"] == 90.0


def test_build_tracking_fields_trend_growth() -> None:
    """增速 1000~10000 时趋势为增长。"""
    fields = _build_tracking_fields({"video_title": "x", "plays_per_hour": 5000})
    assert fields["趋势"] == "📈 增长"


def test_build_tracking_fields_trend_stable() -> None:
    """增速 100~1000 时趋势为平稳。"""
    fields = _build_tracking_fields({"video_title": "x", "plays_per_hour": 500})
    assert fields["趋势"] == "➡️ 平稳"


def test_build_tracking_fields_trend_low() -> None:
    """增速 < 100 时趋势为低迷。"""
    fields = _build_tracking_fields({"video_title": "x", "plays_per_hour": 50})
    assert fields["趋势"] == "⚠️ 低迷"


def test_build_tracking_fields_confidence_percentage() -> None:
    """confidence > 1 时视为百分比，不乘 100。"""
    fields = _build_tracking_fields({"video_title": "x", "confidence": 85})
    assert fields["置信度(%)"] == 85.0


def test_filter_public_videos() -> None:
    """过滤非公开状态视频，保留公开与无状态视频。"""
    stats = [
        {"title": "公开", "status": "公开"},
        {"title": "私密", "status": "私密"},
        {"title": "自见", "status": "自见"},
        {"title": "未通过", "status": "未通过"},
        {"title": "审核中", "status": "审核中"},
        {"title": "已删除", "status": "已删除"},
        {"title": "无状态", "status": None},
        {"title": "空状态", "status": ""},
    ]
    public, skipped = _filter_public_videos(stats)

    assert skipped == 5
    assert len(public) == 3
    titles = [s["title"] for s in public]
    assert "公开" in titles
    assert "无状态" in titles
    assert "空状态" in titles


def test_filter_public_videos_all_public() -> None:
    """全部公开时 skipped=0。"""
    stats = [
        {"title": "视频1", "status": "公开"},
        {"title": "视频2", "status": ""},
    ]
    public, skipped = _filter_public_videos(stats)
    assert skipped == 0
    assert len(public) == 2


def test_filter_public_videos_all_filtered() -> None:
    """全部非公开时返回空列表。"""
    stats = [{"title": "x", "status": "私密"}]
    public, skipped = _filter_public_videos(stats)
    assert skipped == 1
    assert public == []
