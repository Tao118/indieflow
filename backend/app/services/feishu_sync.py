"""飞书多维表格数据同步服务。

将 CreatorFlow 三平台（抖音/B站/视频号）视频数据同步到飞书多维表格：
- 视频数据总览表：全量视频最新快照 upsert，过滤非公开状态视频
- 追踪视频时间序列表：追踪视频检查点数据 upsert

设计要点：
- 使用 httpx.AsyncClient 做 async HTTP 请求
- tenant_access_token 缓存 1 小时，临近过期自动刷新（提前 5 分钟）
- 同步失败不阻塞主流程，返回包含错误信息的 result dict
- 支持从环境变量与数据库用户配置读取飞书凭证

飞书 API 文档：
- 获取 token: POST /auth/v3/tenant_access_token/internal
- 查询记录: GET /bitable/v1/apps/{app_token}/tables/{table_id}/records
- 新增记录: POST /bitable/v1/apps/{app_token}/tables/{table_id}/records
- 更新记录: PUT /bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# 飞书 API 基础地址
_FEISHU_BASE = "https://open.feishu.cn/open-apis"
_TOKEN_URL = f"{_FEISHU_BASE}/auth/v3/tenant_access_token/internal"

# token 提前刷新时间（秒），飞书 token 有效期 2 小时，提前 5 分钟刷新
_TOKEN_REFRESH_AHEAD = 300
# 非公开状态视频：同步总览表时过滤掉
_NON_PUBLIC_STATUSES = frozenset({"自见", "私密", "未通过", "审核中", "已删除"})
# 分页每页记录数
_PAGE_SIZE = 500
# 请求间隔（秒），避免触发飞书限流
_REQUEST_INTERVAL = 0.06

# token 缓存：app_id -> (token, expiry_timestamp)
_token_cache: dict[str, tuple[str, float]] = {}
# token 获取锁（懒创建），防止并发重复请求
_token_lock: Optional[asyncio.Lock] = None

# 模块级 httpx 客户端（懒创建），便于复用连接
_default_client: Optional[httpx.AsyncClient] = None


# ===========================================================================
# httpx 客户端管理
# ===========================================================================
async def _get_client(client: Optional[httpx.AsyncClient] = None) -> httpx.AsyncClient:
    """获取 httpx.AsyncClient。

    优先使用调用方注入的 client（便于测试）；否则懒创建模块级单例。

    Args:
        client: 调用方注入的 httpx.AsyncClient，为 None 时使用模块级单例。

    Returns:
        可用的 httpx.AsyncClient 实例。
    """
    if client is not None:
        return client
    global _default_client
    if _default_client is None or _default_client.is_closed:
        _default_client = httpx.AsyncClient(timeout=30.0)
    return _default_client


async def aclose() -> None:
    """关闭模块级 httpx 客户端，释放连接资源。"""
    global _default_client
    if _default_client is not None:
        await _default_client.aclose()
        _default_client = None


async def _get_token_lock() -> asyncio.Lock:
    """获取 token 获取锁（懒创建）。"""
    global _token_lock
    if _token_lock is None:
        _token_lock = asyncio.Lock()
    return _token_lock


def _reset_token_cache() -> None:
    """清空 token 缓存（主要用于测试）。"""
    _token_cache.clear()


# ===========================================================================
# 配置管理
# ===========================================================================
def load_feishu_config(user_config: Optional[dict] = None) -> dict:
    """加载飞书同步配置。

    从环境变量（settings）读取默认配置，user_config 中的非空字段覆盖默认值。
    user_config 可来源于数据库用户配置（见 load_user_feishu_config）。

    Args:
        user_config: 用户级配置覆盖，为 None 时仅使用环境变量。

    Returns:
        包含 app_id / app_secret / base_token / table_overview / table_tracking 的 dict。
    """
    config: dict[str, str] = {
        "app_id": str(getattr(settings, "FEISHU_APP_ID", "") or ""),
        "app_secret": str(getattr(settings, "FEISHU_APP_SECRET", "") or ""),
        "base_token": str(getattr(settings, "FEISHU_BASE_TOKEN", "") or ""),
        "table_overview": str(getattr(settings, "FEISHU_TABLE_OVERVIEW", "") or ""),
        "table_tracking": str(getattr(settings, "FEISHU_TABLE_TRACKING", "") or ""),
    }
    if user_config:
        for key, value in user_config.items():
            if value:
                config[key] = str(value)
    return config


async def load_user_feishu_config(user_id: str, session: Any) -> dict:
    """从数据库读取用户飞书配置（扩展点）。

    当前返回空 dict，环境变量配置作为全局默认。未来可在 User 模型增加
    feishu_config JSON 列后，从此方法读取各用户独立的飞书凭证与表格 ID。

    Args:
        user_id: 博主用户 ID。
        session: 数据库 AsyncSession。

    Returns:
        用户飞书配置 dict；无配置时返回 {}。
    """
    # 扩展点：未来从 User.feishu_config JSON 列读取
    # user = await session.get(User, user_id)
    # return user.feishu_config if user and user.feishu_config else {}
    return {}


# ===========================================================================
# tenant_access_token 获取与缓存
# ===========================================================================
async def get_tenant_token(
    app_id: str,
    app_secret: str,
    client: Optional[httpx.AsyncClient] = None,
) -> str:
    """获取飞书 tenant_access_token，带 1 小时缓存。

    token 缓存以 app_id 为 key，有效期 = 飞书返回的 expire - 5 分钟提前量。
    临近过期时自动刷新；并发请求通过锁去重，避免重复获取。

    Args:
        app_id: 飞书应用 App ID。
        app_secret: 飞书应用 App Secret。
        client: 可注入的 httpx.AsyncClient，便于测试。

    Returns:
        tenant_access_token 字符串。

    Raises:
        ValueError: 获取 token 失败时抛出。
    """
    # 命中缓存直接返回
    cached = _token_cache.get(app_id)
    if cached and time.time() < cached[1]:
        return cached[0]

    # 加锁防止并发重复请求
    lock = await _get_token_lock()
    async with lock:
        # double-check：持锁后再次确认缓存
        cached = _token_cache.get(app_id)
        if cached and time.time() < cached[1]:
            return cached[0]

        http_client = await _get_client(client)
        payload = {"app_id": app_id, "app_secret": app_secret}
        try:
            resp = await http_client.post(_TOKEN_URL, json=payload)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("获取飞书 token 失败 app_id=%s: %s", app_id, exc)
            raise ValueError(f"获取飞书 token 请求失败: {exc}") from exc

        if data.get("code") != 0 or not data.get("tenant_access_token"):
            err = data.get("msg") or "unknown error"
            logger.warning("获取飞书 token 平台错误 app_id=%s: %s", app_id, err)
            raise ValueError(f"获取飞书 token 失败: {err}")

        token = data["tenant_access_token"]
        expire = int(data.get("expire", 7200) or 7200)
        # 提前 5 分钟刷新，避免使用过期 token
        expiry = time.time() + expire - _TOKEN_REFRESH_AHEAD
        _token_cache[app_id] = (token, expiry)
        logger.info("飞书 token 已刷新 app_id=%s expire=%ss", app_id, expire)
        return token


# ===========================================================================
# 飞书多维表格记录操作
# ===========================================================================
async def _fetch_record_map(
    token: str,
    base_token: str,
    table_id: str,
    key_field: str,
    client: Optional[httpx.AsyncClient] = None,
) -> dict[str, str]:
    """拉取表格全量记录，返回 {key_field值: record_id} 映射。

    分页遍历所有记录，按 key_field 字段值建立映射。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        key_field: 用作映射 key 的字段名。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        {字段值: record_id} dict；请求失败时返回空 dict。
    """
    url = f"{_FEISHU_BASE}/bitable/v1/apps/{base_token}/tables/{table_id}/records"
    headers = {"Authorization": f"Bearer {token}"}
    http_client = await _get_client(client)
    mapping: dict[str, str] = {}
    page_token: Optional[str] = None

    while True:
        params: dict[str, Any] = {"page_size": _PAGE_SIZE}
        if page_token:
            params["page_token"] = page_token
        try:
            resp = await http_client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("拉取飞书记录失败 table=%s: %s", table_id, exc)
            break

        if data.get("code") != 0:
            logger.warning("拉取飞书记录平台错误 table=%s: %s", table_id, data.get("msg"))
            break

        for item in data.get("data", {}).get("items", []):
            fields = item.get("fields", {})
            key_value = fields.get(key_field)
            if key_value:
                # 飞书文本字段可能返回 [{"text": "..."}] 列表，取纯文本
                if isinstance(key_value, list):
                    key_value = "".join(
                        seg.get("text", "") if isinstance(seg, dict) else str(seg)
                        for seg in key_value
                    )
                mapping[str(key_value)] = item.get("record_id", "")

        if data.get("data", {}).get("has_more"):
            page_token = data["data"].get("page_token")
            await asyncio.sleep(_REQUEST_INTERVAL)
        else:
            break

    return mapping


async def _find_record_id(
    token: str,
    base_token: str,
    table_id: str,
    filter_key: str,
    filter_value: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Optional[str]:
    """按 filter_key == filter_value 查询单条记录 ID。

    使用飞书 records API 的 filter 参数精确查询。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        filter_key: 过滤字段名。
        filter_value: 过滤字段值。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        匹配记录的 record_id；无匹配或查询失败时返回 None。
    """
    url = f"{_FEISHU_BASE}/bitable/v1/apps/{base_token}/tables/{table_id}/records"
    headers = {"Authorization": f"Bearer {token}"}
    # 飞书 filter 语法：AND(CurrentValue.[字段名]=="值")
    escaped_value = str(filter_value).replace('"', '\\"')
    params = {
        "page_size": 10,
        "filter": f'AND(CurrentValue.[{filter_key}]=="{escaped_value}")',
    }
    http_client = await _get_client(client)
    try:
        resp = await http_client.get(url, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("查询飞书记录失败 key=%s value=%s: %s", filter_key, filter_value, exc)
        return None

    if data.get("code") != 0:
        logger.warning("查询飞书记录平台错误: %s", data.get("msg"))
        return None

    items = data.get("data", {}).get("items", [])
    if items:
        return items[0].get("record_id")
    return None


async def _create_record(
    token: str,
    base_token: str,
    table_id: str,
    fields: dict,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """新增一条飞书记录。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        fields: 字段值 dict。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        飞书 API 原始响应 dict。
    """
    url = f"{_FEISHU_BASE}/bitable/v1/apps/{base_token}/tables/{table_id}/records"
    headers = {"Authorization": f"Bearer {token}"}
    http_client = await _get_client(client)
    try:
        resp = await http_client.post(url, json={"fields": fields}, headers=headers)
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPError as exc:
        logger.warning("新增飞书记录失败 table=%s: %s", table_id, exc)
        return {"code": -1, "msg": str(exc)}


async def _update_record(
    token: str,
    base_token: str,
    table_id: str,
    record_id: str,
    fields: dict,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """更新一条飞书记录。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        record_id: 待更新记录 ID。
        fields: 字段值 dict。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        飞书 API 原始响应 dict。
    """
    url = (
        f"{_FEISHU_BASE}/bitable/v1/apps/{base_token}/tables/{table_id}/records/{record_id}"
    )
    headers = {"Authorization": f"Bearer {token}"}
    http_client = await _get_client(client)
    try:
        resp = await http_client.put(url, json={"fields": fields}, headers=headers)
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPError as exc:
        logger.warning("更新飞书记录失败 record=%s: %s", record_id, exc)
        return {"code": -1, "msg": str(exc)}


async def upsert_record(
    token: str,
    base_token: str,
    table_id: str,
    fields: dict,
    filter_key: str,
    filter_value: str,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """单条记录 upsert：按 filter_key=filter_value 匹配，存在则更新，不存在则新增。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        fields: 字段值 dict（应包含 filter_key 字段）。
        filter_key: 匹配字段名。
        filter_value: 匹配字段值。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        {"action": "create"|"update"|"failed", "record_id": str, "response": dict}
    """
    existing_id = await _find_record_id(
        token, base_token, table_id, filter_key, filter_value, client
    )

    if existing_id:
        resp = await _update_record(
            token, base_token, table_id, existing_id, fields, client
        )
        if resp.get("code") == 0:
            return {
                "action": "update",
                "record_id": existing_id,
                "response": resp,
            }
        return {"action": "failed", "record_id": existing_id, "response": resp}

    resp = await _create_record(token, base_token, table_id, fields, client)
    if resp.get("code") == 0:
        record_id = resp.get("data", {}).get("record", {}).get("record_id", "")
        return {"action": "create", "record_id": record_id, "response": resp}
    return {"action": "failed", "record_id": "", "response": resp}


async def batch_upsert(
    token: str,
    base_token: str,
    table_id: str,
    records: list[dict],
    filter_key: str,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """批量 upsert：拉取一次全量记录映射后逐条 upsert。

    相比逐条调用 upsert_record，本方法只拉取一次记录列表，效率更高。

    Args:
        token: tenant_access_token。
        base_token: 多维表格 app_token。
        table_id: 数据表 ID。
        records: 字段值 dict 列表（每个 dict 应包含 filter_key 字段）。
        filter_key: 匹配字段名。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        {"created": int, "updated": int, "failed": int, "total": int}
    """
    if not records:
        return {"created": 0, "updated": 0, "failed": 0, "total": 0}

    # 拉取现有记录映射，避免逐条查询
    existing_map = await _fetch_record_map(
        token, base_token, table_id, filter_key, client
    )

    created, updated, failed = 0, 0, 0
    for fields in records:
        filter_value = fields.get(filter_key)
        if filter_value is None:
            failed += 1
            continue
        # 飞书文本字段可能返回列表，统一转字符串匹配
        filter_value_str = str(filter_value)
        existing_id = existing_map.get(filter_value_str)

        if existing_id:
            resp = await _update_record(
                token, base_token, table_id, existing_id, fields, client
            )
            if resp.get("code") == 0:
                updated += 1
            else:
                failed += 1
        else:
            resp = await _create_record(token, base_token, table_id, fields, client)
            if resp.get("code") == 0:
                new_id = resp.get("data", {}).get("record", {}).get("record_id", "")
                if new_id:
                    existing_map[filter_value_str] = new_id
                created += 1
            else:
                failed += 1
        await asyncio.sleep(_REQUEST_INTERVAL)

    return {
        "created": created,
        "updated": updated,
        "failed": failed,
        "total": len(records),
    }


# ===========================================================================
# 视频数据总览表同步
# ===========================================================================
def _build_overview_fields(stat: dict) -> dict:
    """将视频统计 dict 转换为飞书总览表字段。

    计算互动率 = (点赞 + 评论 + 分享) / max(播放量, 1) * 100。

    Args:
        stat: 视频统计数据，支持字段：title, platform, publish_date, plays,
            likes, comments, shares, favorites, ctr, finish_rate, avg_duration,
            profile_visits, follower_gain, synced_at。

    Returns:
        飞书字段 dict，key 为中文字段名。
    """
    plays = stat.get("plays", 0) or 0
    likes = stat.get("likes", 0) or 0
    comments = stat.get("comments", 0) or 0
    shares = stat.get("shares", 0) or 0
    engagement = round(
        (likes + comments + shares) / max(plays, 1) * 100, 1
    )
    return {
        "标题": stat.get("title", ""),
        "平台": stat.get("platform", ""),
        "发布时间": stat.get("publish_date", ""),
        "播放量": plays,
        "点赞": likes,
        "评论": comments,
        "分享": shares,
        "收藏": stat.get("favorites", 0) or 0,
        "5s完播率(%)": stat.get("ctr", 0) or 0,
        "完播率(%)": stat.get("finish_rate", 0) or 0,
        "均时长(s)": stat.get("avg_duration", 0) or 0,
        "互动率(%)": engagement,
        "主页访问量": stat.get("profile_visits", 0) or 0,
        "粉丝增量": stat.get("follower_gain", 0) or 0,
        "更新时间": stat.get("synced_at", ""),
    }


def _filter_public_videos(stats: list[dict]) -> tuple[list[dict], int]:
    """过滤非公开状态视频。

    排除状态为 自见/私密/未通过/审核中/已删除 的视频。

    Args:
        stats: 视频统计列表。

    Returns:
        (公开视频列表, 被过滤数量)
    """
    public: list[dict] = []
    skipped = 0
    for stat in stats:
        status = stat.get("status")
        if status and status in _NON_PUBLIC_STATUSES:
            skipped += 1
            continue
        public.append(stat)
    return public, skipped


async def sync_video_overview(
    stats: list[dict],
    config: dict,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """同步视频数据总览表：全量视频最新快照 upsert。

    流程：
    1. 过滤非公开状态视频（自见/私密/未通过/审核中/已删除）
    2. 将统计 dict 转换为飞书字段
    3. 批量 upsert，filter_key 用 "标题" 字段匹配

    支持三平台数据，通过 platform 字段区分。

    Args:
        stats: 视频统计数据列表，每个 dict 应包含 title / platform / status 等字段。
        config: 飞书配置 dict，需包含 app_id / app_secret / base_token / table_overview。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        {"success": bool, "created": int, "updated": int, "failed": int,
         "skipped": int, "total": int, "error": str}
        同步失败时 success=False 且不抛异常，避免阻塞主流程。
    """
    result = {
        "success": False,
        "created": 0,
        "updated": 0,
        "failed": 0,
        "skipped": 0,
        "total": len(stats),
        "error": "",
    }

    if not stats:
        result["success"] = True
        return result

    app_id = config.get("app_id", "")
    app_secret = config.get("app_secret", "")
    base_token = config.get("base_token", "")
    table_id = config.get("table_overview", "")

    if not all([app_id, app_secret, base_token, table_id]):
        result["error"] = "飞书配置不完整，缺少 app_id/app_secret/base_token/table_overview"
        logger.warning("sync_video_overview 配置不完整，跳过同步")
        return result

    try:
        # 过滤非公开视频
        public_stats, skipped = _filter_public_videos(stats)
        result["skipped"] = skipped

        if not public_stats:
            result["success"] = True
            logger.info("sync_video_overview 无公开视频需要同步")
            return result

        # 获取 token
        token = await get_tenant_token(app_id, app_secret, client)

        # 转换为飞书字段
        fields_list = [_build_overview_fields(stat) for stat in public_stats]

        # 批量 upsert，filter_key 用 "标题"
        upsert_result = await batch_upsert(
            token, base_token, table_id, fields_list, "标题", client
        )

        result["created"] = upsert_result["created"]
        result["updated"] = upsert_result["updated"]
        result["failed"] = upsert_result["failed"]
        result["success"] = upsert_result["failed"] == 0 or upsert_result["created"] > 0 or upsert_result["updated"] > 0
        logger.info(
            "sync_video_overview 完成: 新增 %d | 更新 %d | 失败 %d | 过滤 %d",
            result["created"], result["updated"], result["failed"], skipped,
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
        logger.warning("sync_video_overview 同步失败（不阻塞主流程）: %s", exc)

    return result


# ===========================================================================
# 追踪视频时间序列表同步
# ===========================================================================
def _build_tracking_fields(tracking: dict) -> dict:
    """将追踪检查点 dict 转换为飞书追踪表字段。

    Args:
        tracking: 追踪数据，支持字段：video_title, checkpoint_time,
            hours_since_publish, plays, plays_per_hour, likes, comments,
            ctr5s, engagement_rate, avg_duration_sec, predicted_final_plays,
            predicted_tier, confidence, platform。

    Returns:
        飞书字段 dict，key 为中文字段名。
    """
    velocity = tracking.get("plays_per_hour", 0) or 0
    # 趋势判断
    if velocity > 10000:
        trend = "🚀 爆发"
    elif velocity > 1000:
        trend = "📈 增长"
    elif velocity > 100:
        trend = "➡️ 平稳"
    else:
        trend = "⚠️ 低迷"

    confidence = tracking.get("confidence", 0) or 0
    # confidence 可能是 0~1 的小数，也可能是百分比
    if confidence <= 1:
        confidence_pct = round(confidence * 100, 0)
    else:
        confidence_pct = round(confidence, 0)

    return {
        "标题": tracking.get("video_title", ""),
        "平台": tracking.get("platform", ""),
        "检查时间": tracking.get("checkpoint_time", ""),
        "已发布小时": round(tracking.get("hours_since_publish", 0) or 0, 1),
        "播放量": tracking.get("plays", 0) or 0,
        "增量": round(velocity, 0),
        "点赞": tracking.get("likes", 0) or 0,
        "评论": tracking.get("comments", 0) or 0,
        "5s完播率(%)": tracking.get("ctr5s", 0) or 0,
        "互动率(%)": tracking.get("engagement_rate", 0) or 0,
        "均时长(s)": tracking.get("avg_duration_sec", 0) or 0,
        "预测播放": tracking.get("predicted_final_plays", 0) or 0,
        "预测等级": tracking.get("predicted_tier", ""),
        "置信度(%)": confidence_pct,
        "趋势": trend,
    }


async def sync_tracking_data(
    tracking_data: list[dict],
    config: dict,
    client: Optional[httpx.AsyncClient] = None,
) -> dict:
    """同步追踪视频时间序列表：追踪视频检查点数据 upsert。

    将每个追踪视频的最新检查点数据 upsert 到飞书追踪表，
    filter_key 用 "标题" 字段匹配（同一视频覆盖更新）。

    Args:
        tracking_data: 追踪数据列表，每个 dict 应包含 video_title / checkpoint_time 等字段。
        config: 飞书配置 dict，需包含 app_id / app_secret / base_token / table_tracking。
        client: 可注入的 httpx.AsyncClient。

    Returns:
        {"success": bool, "created": int, "updated": int, "failed": int,
         "total": int, "error": str}
        同步失败时 success=False 且不抛异常，避免阻塞主流程。
    """
    result = {
        "success": False,
        "created": 0,
        "updated": 0,
        "failed": 0,
        "total": len(tracking_data),
        "error": "",
    }

    if not tracking_data:
        result["success"] = True
        return result

    app_id = config.get("app_id", "")
    app_secret = config.get("app_secret", "")
    base_token = config.get("base_token", "")
    table_id = config.get("table_tracking", "")

    if not all([app_id, app_secret, base_token, table_id]):
        result["error"] = "飞书配置不完整，缺少 app_id/app_secret/base_token/table_tracking"
        logger.warning("sync_tracking_data 配置不完整，跳过同步")
        return result

    try:
        token = await get_tenant_token(app_id, app_secret, client)

        # 转换为飞书字段
        fields_list = [_build_tracking_fields(item) for item in tracking_data]

        # 批量 upsert，filter_key 用 "标题"
        upsert_result = await batch_upsert(
            token, base_token, table_id, fields_list, "标题", client
        )

        result["created"] = upsert_result["created"]
        result["updated"] = upsert_result["updated"]
        result["failed"] = upsert_result["failed"]
        result["success"] = upsert_result["failed"] == 0 or upsert_result["created"] > 0 or upsert_result["updated"] > 0
        logger.info(
            "sync_tracking_data 完成: 新增 %d | 更新 %d | 失败 %d",
            result["created"], result["updated"], result["failed"],
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
        logger.warning("sync_tracking_data 同步失败（不阻塞主流程）: %s", exc)

    return result


__all__ = [
    "get_tenant_token",
    "upsert_record",
    "batch_upsert",
    "sync_video_overview",
    "sync_tracking_data",
    "load_feishu_config",
    "load_user_feishu_config",
    "aclose",
]
