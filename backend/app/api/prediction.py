"""视频预测 API 路由。

提供视频追踪与播放量预测查询接口：
- GET /prediction/track/{platform}/{title} — 启动视频追踪
- GET /prediction/latest — 查询最新预测数据，支持 platform 可选筛选
- GET /prediction/growth/{id} — 查询增长曲线数据

数据来源：VideoTrackingMeta（追踪元信息）与 VideoTracking（追踪数据点）。
预测引擎：PredictionEngine 基于同期对比模型按平台独立计算。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.memory.repositories import VideoTrackingMetaRepository, VideoTrackingRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/prediction", tags=["prediction"])

# 支持的预测平台
SUPPORTED_PLATFORMS = ("douyin", "xiaohongshu", "bilibili")


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------
def _serialize_meta(meta) -> dict:
    """将 VideoTrackingMeta ORM 对象序列化为 dict。"""
    return {
        "id": meta.id,
        "platform": meta.platform,
        "video_title": meta.video_title,
        "publish_date": meta.publish_date,
        "tracking_started": meta.tracking_started.isoformat()
        if meta.tracking_started
        else None,
        "baseline_plays": meta.baseline_plays,
        "tracking_active": meta.tracking_active,
    }


def _serialize_tracking(tracking) -> dict:
    """将 VideoTracking ORM 对象序列化为 dict。"""
    return {
        "id": tracking.id,
        "platform": tracking.platform,
        "video_title": tracking.video_title,
        "publish_date": tracking.publish_date,
        "checkpoint_time": tracking.checkpoint_time.isoformat()
        if tracking.checkpoint_time
        else None,
        "hours_since_publish": tracking.hours_since_publish,
        "plays": tracking.plays,
        "likes": tracking.likes,
        "comments": tracking.comments,
        "shares": tracking.shares,
        "favorites": tracking.favorites,
        "ctr5s": tracking.ctr5s,
        "avg_duration_sec": tracking.avg_duration_sec,
        "engagement_rate": tracking.engagement_rate,
        "plays_per_hour": tracking.plays_per_hour,
        "cumulative_growth": tracking.cumulative_growth,
        "predicted_final_plays": tracking.predicted_final_plays,
        "predicted_tier": tracking.predicted_tier,
        "confidence": tracking.confidence,
    }


# ---------------------------------------------------------------------------
# 1. GET /prediction/track/{platform}/{title} — 启动视频追踪
# ---------------------------------------------------------------------------
@router.get("/track/{platform}/{title}")
async def track_video(
    platform: str,
    title: str,
    publish_date: Optional[str] = Query(
        None, description="发布日期（YYYY-MM-DD），默认当天"
    ),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """启动视频追踪。

    创建视频追踪元信息（VideoTrackingMeta），标记为活跃追踪状态。
    若该平台+标题已存在追踪记录，则重新激活。

    Args:
        platform: 平台名称（douyin / xiaohongshu / bilibili）。
        title: 视频标题。
        publish_date: 发布日期（可选，默认当天）。
        session: 数据库会话。

    Returns:
        追踪元信息与追踪状态。
    """
    if platform not in SUPPORTED_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的平台 {platform}，支持的平台: {', '.join(SUPPORTED_PLATFORMS)}",
        )

    if not title or not title.strip():
        raise HTTPException(status_code=400, detail="视频标题不能为空")

    meta_repo = VideoTrackingMetaRepository(session)

    # 检查是否已存在追踪记录
    existing = await meta_repo.get_by_video(platform, title)
    if existing is not None:
        # 已存在则重新激活追踪
        if not existing.tracking_active:
            await meta_repo.update_tracking_active(existing.id, True)
            await session.commit()
        return {
            "message": "视频追踪已存在并激活",
            "meta": _serialize_meta(existing),
            "already_tracking": True,
        }

    # 创建新追踪元信息
    today = publish_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        meta = await meta_repo.create(
            platform=platform,
            video_title=title,
            publish_date=today,
            baseline_plays=0,
            tracking_active=True,
        )
        await session.commit()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        logger.exception("创建视频追踪元信息失败: %s", exc)
        raise HTTPException(
            status_code=500, detail=f"启动视频追踪失败: {exc}"
        ) from exc

    return {
        "message": "视频追踪已启动",
        "meta": _serialize_meta(meta),
        "already_tracking": False,
    }


# ---------------------------------------------------------------------------
# 2. GET /prediction/latest — 查询最新预测数据
# ---------------------------------------------------------------------------
@router.get("/latest")
async def get_latest_predictions(
    platform: Optional[str] = Query(
        None, description="平台名称筛选（douyin / xiaohongshu / bilibili）"
    ),
    limit: int = Query(50, ge=1, le=500, description="返回条数上限"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """查询最新预测数据。

    遍历活跃追踪的视频元信息，获取每个视频最新的追踪数据点（含预测指标）。
    支持按 platform 可选筛选。

    Args:
        platform: 平台名称（可选筛选）。
        limit: 返回条数上限。
        session: 数据库会话。

    Returns:
        最新预测数据列表与汇总信息。
    """
    if platform is not None and platform not in SUPPORTED_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的平台 {platform}，支持的平台: {', '.join(SUPPORTED_PLATFORMS)}",
        )

    meta_repo = VideoTrackingMetaRepository(session)
    tracking_repo = VideoTrackingRepository(session)

    # 获取追踪元信息列表
    if platform:
        metas = await meta_repo.get_by_platform(platform, limit=limit)
    else:
        metas = await meta_repo.get_active(limit=limit)

    # 收集每个视频的最新预测数据点
    results: list[dict] = []
    for meta in metas:
        latest = await tracking_repo.get_latest(meta.platform, meta.video_title)
        if latest is None:
            continue
        item = _serialize_tracking(latest)
        item["tracking_meta"] = _serialize_meta(meta)
        results.append(item)

    return {
        "platform": platform,
        "total": len(results),
        "predictions": results,
    }


# ---------------------------------------------------------------------------
# 3. GET /prediction/growth/{id} — 查询增长曲线数据
# ---------------------------------------------------------------------------
@router.get("/growth/{id}")
async def get_growth_curve(
    id: int,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """查询视频增长曲线数据。

    根据追踪元信息 ID 查询该视频的所有追踪数据点（按检查时间升序），
    构成播放量增长曲线。

    Args:
        id: 视频追踪元信息 ID（VideoTrackingMeta.id）。
        session: 数据库会话。

    Returns:
        视频元信息与增长曲线数据点列表。
    """
    meta_repo = VideoTrackingMetaRepository(session)
    tracking_repo = VideoTrackingRepository(session)

    # 查询追踪元信息
    meta = await meta_repo.get_by_id(id)
    if meta is None:
        raise HTTPException(
            status_code=404, detail=f"未找到追踪元信息 id={id}"
        )

    # 查询该视频的所有追踪数据点（按时间升序）
    tracking_points = await tracking_repo.get_by_video(
        platform=meta.platform,
        video_title=meta.video_title,
        limit=1000,
    )

    # 序列化增长曲线数据点
    curve = [_serialize_tracking(tp) for tp in tracking_points]

    return {
        "meta": _serialize_meta(meta),
        "total": len(curve),
        "growth_curve": curve,
    }


__all__ = ["router"]
