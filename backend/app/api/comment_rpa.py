"""评论 RPA 路由。

提供评论 RPA 导出、批量回复与评论列表查询 API：
- POST /comments/rpa/export — 通过 RPA 导出指定平台视频的评论
- POST /comments/rpa/reply — 通过 RPA 批量回复评论
- GET /comments/list — 查询已导出的评论列表（支持平台与视频标题筛选）

评论导出结果缓存于 Redis，供 /comments/list 查询。
账号凭据解析优先级：请求体 account_credentials > 数据库（user_id + platform）。
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.memory.redis_client import redis_client
from app.memory.repositories import AccountRepository
from app.services.comment_rpa import export_comments, reply_comments
from app.services.credential_manager import get_credential_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/comments", tags=["comments"])

# 评论缓存 TTL（秒）
COMMENT_CACHE_TTL = 3600


# ---------------------------------------------------------------------------
# 请求体模型
# ---------------------------------------------------------------------------
class CommentExportRequest(BaseModel):
    """评论导出请求体。"""

    platform: str  # douyin / xiaohongshu / bilibili
    video_title: str
    user_id: Optional[str] = None  # 用于从数据库查找账号凭据
    account_credentials: Optional[dict] = None  # 直接传入凭据（可选，优先于 user_id）


class CommentReplyRequest(BaseModel):
    """批量回复请求体。"""

    platform: str
    replies: list[dict]  # [{username, comment_text, reply_message}, ...]
    user_id: Optional[str] = None
    account_credentials: Optional[dict] = None


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------
def _cache_key(platform: str, video_title: str) -> str:
    """构造评论缓存键。

    Args:
        platform: 平台名称。
        video_title: 视频标题。

    Returns:
        缓存键字符串，格式为 comments:{platform}:{title_hash}。
    """
    title_hash = hashlib.md5(video_title.encode("utf-8")).hexdigest()[:12]
    return f"comments:{platform}:{title_hash}"


async def _resolve_credentials(
    req_credentials: Optional[dict],
    user_id: Optional[str],
    platform: str,
    session: AsyncSession,
) -> dict:
    """解析账号凭据：优先使用请求体传入的，其次从数据库查询。

    Args:
        req_credentials: 请求体直接传入的凭据。
        user_id: 博主 ID。
        platform: 平台名称。
        session: 数据库会话。

    Returns:
        账号凭据 dict；无可用凭据时返回空 dict。
    """
    if req_credentials:
        return req_credentials
    if not user_id:
        return {}
    try:
        uid = UUID(user_id)
    except (ValueError, TypeError):
        logger.warning("无效的 user_id: %s", user_id)
        return {}
    repo = AccountRepository(session)
    account = await repo.get_by_user_platform(uid, platform)
    if account is None:
        return {}
    cred_manager = get_credential_manager()
    encrypted = account.credentials_encrypted or account.access_token_encrypted or ""
    if not encrypted:
        return {}
    return cred_manager.decrypt_credentials(encrypted)


async def _scan_comment_keys(pattern: str) -> list[str]:
    """扫描匹配模式的评论缓存键。

    Args:
        pattern: Redis KEY 模式（如 "comments:*"）。

    Returns:
        匹配的键列表；Redis 不可用时返回空列表。
    """
    if not redis_client.is_connected() or redis_client._client is None:
        return []
    try:
        return await redis_client._client.keys(pattern)
    except Exception as exc:  # noqa: BLE001
        logger.warning("扫描评论缓存键失败 pattern=%s: %s", pattern, exc)
        return []


# ---------------------------------------------------------------------------
# 1. POST /comments/rpa/export — 导出评论
# ---------------------------------------------------------------------------
@router.post("/rpa/export")
async def export_comments_api(
    req: CommentExportRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """通过 RPA 导出指定平台视频的评论。

    Args (body):
        platform: 平台名称（douyin / xiaohongshu / bilibili）。
        video_title: 视频标题。
        user_id: 博主 ID（用于从数据库查找账号凭据）。
        account_credentials: 直接传入账号凭据（可选，优先于 user_id）。

    Returns:
        导出的评论列表与汇总信息。
    """
    credentials = await _resolve_credentials(
        req.account_credentials, req.user_id, req.platform, session
    )
    if not credentials:
        raise HTTPException(
            status_code=400,
            detail=(
                f"未找到平台 {req.platform} 的账号凭据，"
                "请提供 account_credentials 或有效的 user_id。"
            ),
        )

    try:
        comments = await export_comments(
            platform=req.platform,
            video_title=req.video_title,
            account_credentials=credentials,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("RPA 导出评论异常: %s", exc)
        raise HTTPException(
            status_code=500, detail=f"RPA 导出评论失败: {exc}"
        ) from exc

    # 过滤错误条目
    valid_comments = [
        c for c in comments
        if isinstance(c, dict) and c.get("status") != "error"
    ]

    # 缓存到 Redis 供 /comments/list 查询
    try:
        cache_key = _cache_key(req.platform, req.video_title)
        await redis_client._set(
            cache_key,
            json.dumps(valid_comments, ensure_ascii=False),
            COMMENT_CACHE_TTL,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("缓存评论到 Redis 失败: %s", exc)

    return {
        "platform": req.platform,
        "video_title": req.video_title,
        "total": len(valid_comments),
        "comments": valid_comments,
    }


# ---------------------------------------------------------------------------
# 2. POST /comments/rpa/reply — 批量回复
# ---------------------------------------------------------------------------
@router.post("/rpa/reply")
async def reply_comments_api(
    req: CommentReplyRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """通过 RPA 批量回复评论。

    Args (body):
        platform: 平台名称。
        replies: 回复列表，每条含 username / comment_text / reply_message。
        user_id: 博主 ID（用于查找账号凭据）。
        account_credentials: 直接传入账号凭据（可选）。

    Returns:
        批量回复汇总结果 {total, replied, failed, details}。
    """
    if not req.replies:
        raise HTTPException(status_code=400, detail="replies 不能为空")

    credentials = await _resolve_credentials(
        req.account_credentials, req.user_id, req.platform, session
    )
    if not credentials:
        raise HTTPException(
            status_code=400,
            detail=(
                f"未找到平台 {req.platform} 的账号凭据，"
                "请提供 account_credentials 或有效的 user_id。"
            ),
        )

    try:
        result = await reply_comments(
            platform=req.platform,
            replies=req.replies,
            account_credentials=credentials,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("RPA 批量回复异常: %s", exc)
        raise HTTPException(
            status_code=500, detail=f"RPA 批量回复失败: {exc}"
        ) from exc

    return {
        "platform": req.platform,
        "result": result,
    }


# ---------------------------------------------------------------------------
# 3. GET /comments/list — 查询评论列表
# ---------------------------------------------------------------------------
@router.get("/list")
async def list_comments(
    platform: Optional[str] = Query(None, description="平台名称筛选"),
    video_title: Optional[str] = Query(None, description="视频标题筛选"),
) -> dict:
    """查询已导出的评论列表。

    支持按 platform 和 video_title 筛选。评论数据来源于
    /comments/rpa/export 导出时缓存的 Redis 数据。

    Args:
        platform: 平台名称（可选）。
        video_title: 视频标题（可选）。

    Returns:
        评论列表与汇总信息。
    """
    # 精确匹配：同时提供 platform 和 video_title 时直接查缓存键
    if platform and video_title:
        cache_key = _cache_key(platform, video_title)
        raw = await redis_client._get(cache_key)
        comments: list[dict] = json.loads(raw) if raw else []
        return {
            "platform": platform,
            "video_title": video_title,
            "total": len(comments),
            "comments": comments,
        }

    # 模糊查询：扫描缓存键并筛选
    if platform:
        keys = await _scan_comment_keys(f"comments:{platform}:*")
    else:
        keys = await _scan_comment_keys("comments:*")

    all_comments: list[dict] = []
    for key in keys:
        # 解析键：comments:{platform}:{title_hash}
        key_str = key if isinstance(key, str) else key.decode()
        parts = key_str.split(":", 2)
        key_platform = parts[1] if len(parts) >= 3 else ""

        raw = await redis_client._get(key_str)
        if not raw:
            continue
        try:
            cached = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as exc:  # noqa: BLE001
            logger.debug("解析缓存键 %s 内容失败: %s", key_str, exc)
            continue

        for c in cached:
            if isinstance(c, dict):
                c.setdefault("platform", key_platform)
                all_comments.append(c)

    # 按视频标题筛选
    if video_title:
        all_comments = [
            c for c in all_comments
            if isinstance(c, dict)
            and video_title in c.get("video_title", "")
        ]

    return {
        "platform": platform,
        "video_title": video_title,
        "total": len(all_comments),
        "comments": all_comments,
    }


__all__ = ["router"]
