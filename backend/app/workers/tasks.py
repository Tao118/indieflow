"""Celery 任务：定时发布、平台数据采集、评论轮询。

所有任务为同步函数（Celery 要求），内部通过 asyncio.run 调用平台适配器的
异步方法。失败时按三通道降级（API → RPA → 手动），并记录需手动处理项。
"""
import asyncio
import logging
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _run_async(coro: Any) -> Any:
    """在同步 Celery 任务中运行协程。

    复用事件循环，避免 Windows 上重复创建 loop 的限制。
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("loop closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _get_adapter(platform: str):
    """从 PlatformRegistry 获取适配器。"""
    from app.platforms.registry import registry

    return registry.get(platform)


def _get_db_session():
    """获取数据库 Session 上下文。"""
    from app.database import async_session_factory

    return async_session_factory()


# ----------------------------------------------------------------------
# 定时发布
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.tasks.scheduled_publish")
def scheduled_publish(
    task_id: str,
    platform: str,
    content: dict,
    scheduled_time: str,
    access_token: str = "",
) -> dict:
    """到点调用平台适配器发布内容。

    三通道降级：API → RPA → 手动。失败时记录需手动处理。

    Args:
        task_id: 工作流任务 ID。
        platform: 平台名称。
        content: 标准内容 dict。
        scheduled_time: 计划发布时间（ISO 8601）。
        access_token: 平台访问令牌。

    Returns:
        发布结果 dict。
    """
    logger.info(
        "scheduled_publish: task_id=%s platform=%s scheduled_time=%s",
        task_id,
        platform,
        scheduled_time,
    )

    adapter = _get_adapter(platform)
    if adapter is None:
        logger.error("platform %s 未注册", platform)
        return _manual_fallback(task_id, platform, content, f"platform {platform} not registered")

    try:
        result = _run_async(adapter.create_post(content, access_token))
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.exception("scheduled_publish error: %s", exc)
        return _manual_fallback(task_id, platform, content, str(exc))

    status = result.get("status", "error")
    if status in ("published", "scheduled"):
        # 更新 Task 状态为 published
        _update_task_status(task_id, "published", result)
        return {
            "task_id": task_id,
            "platform": platform,
            "status": status,
            "post_id": result.get("post_id", ""),
            "url": result.get("url", ""),
        }

    # 通道降级：API/RPA 均失败，转手动
    return _manual_fallback(
        task_id, platform, content, result.get("detail", "unknown error")
    )


def _manual_fallback(
    task_id: str, platform: str, content: dict, reason: str
) -> dict:
    """三通道降级最终兜底：记录需手动处理。"""
    logger.warning(
        "scheduled_publish 降级至手动: task_id=%s platform=%s reason=%s",
        task_id,
        platform,
        reason,
    )
    _update_task_status(
        task_id,
        "manual_required",
        {"platform": platform, "reason": reason, "content_preview": {
            "title": content.get("title", ""),
        }},
    )
    return {
        "task_id": task_id,
        "platform": platform,
        "status": "manual_required",
        "detail": reason,
        "message": f"API 与 RPA 均失败，请博主手动在 {platform} 发布",
    }


def _update_task_status(task_id: str, status: str, result: Optional[dict] = None) -> None:
    """更新 Task 状态（best-effort，失败不影响主流程）。"""
    try:
        from app.memory.repositories import TaskRepository

        async def _update() -> None:
            async with _get_db_session() as session:
                repo = TaskRepository(session)
                await repo.update_status(UUID(task_id), status)
                if result is not None:
                    await repo.update_result(UUID(task_id), result)
                await session.commit()

        _run_async(_update())
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.warning("update_task_status failed (best-effort): %s", exc)


# ----------------------------------------------------------------------
# 平台数据采集
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.tasks.collect_platform_data")
def collect_platform_data(task_id: str, platform: str, access_token: str = "") -> dict:
    """采集平台数据：调用 get_post_status 拉取指标并写入 ContentMetricRepository。

    Args:
        task_id: 工作流任务 ID（关联内容）。
        platform: 平台名称。
        access_token: 平台访问令牌。

    Returns:
        采集结果 dict。
    """
    logger.info("collect_platform_data: task_id=%s platform=%s", task_id, platform)

    adapter = _get_adapter(platform)
    if adapter is None:
        return {"task_id": task_id, "platform": platform, "status": "error",
                "detail": f"platform {platform} not registered"}

    # 取 post_id：从 Task.result 中读取
    post_id = _get_post_id_from_task(task_id)
    if not post_id:
        return {"task_id": task_id, "platform": platform, "status": "error",
                "detail": "post_id not found in task result"}

    try:
        status_resp = _run_async(adapter.get_post_status(post_id, access_token))
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.exception("collect_platform_data error: %s", exc)
        return {"task_id": task_id, "platform": platform, "status": "error",
                "detail": str(exc)}

    metrics = status_resp.get("metrics", {})
    # 写入 ContentMetricRepository
    try:
        _persist_metrics(task_id, platform, post_id, metrics)
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.warning("persist metrics failed (best-effort): %s", exc)

    return {
        "task_id": task_id,
        "platform": platform,
        "post_id": post_id,
        "status": status_resp.get("status", "unknown"),
        "metrics": metrics,
    }


def _get_post_id_from_task(task_id: str) -> str:
    """从 Task.result 中读取 post_id（best-effort）。"""
    try:
        from app.memory.repositories import TaskRepository

        async def _fetch() -> str:
            async with _get_db_session() as session:
                repo = TaskRepository(session)
                task = await repo.get_by_id(UUID(task_id))
                if task is None or not task.result:
                    return ""
                result = task.result if isinstance(task.result, dict) else {}
                return str(result.get("post_id", ""))

        return _run_async(_fetch())
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.warning("get_post_id_from_task failed: %s", exc)
        return ""


def _persist_metrics(
    task_id: str, platform: str, post_id: str, metrics: dict
) -> None:
    """将指标写入 ContentMetricRepository。"""
    from app.memory.repositories import ContentMetricRepository

    async def _write() -> None:
        async with _get_db_session() as session:
            repo = ContentMetricRepository(session)
            await repo.create(
                task_id=UUID(task_id),
                platform=platform,
                content_url=post_id,
                views=int(metrics.get("views", 0)),
                likes=int(metrics.get("likes", 0)),
                comments=int(metrics.get("comments", 0)),
                shares=int(metrics.get("shares", 0)),
                retention_rate=float(metrics.get("retention_rate", 0.0)),
                fan_growth=int(metrics.get("fan_growth", 0)),
                recorded_at=datetime.utcnow(),
            )
            await session.commit()

    _run_async(_write())


# ----------------------------------------------------------------------
# 评论轮询
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.tasks.poll_comments")
def poll_comments(platform: str, post_id: str, access_token: str = "") -> dict:
    """轮询评论并触发互动 Agent 处理。

    Args:
        platform: 平台名称。
        post_id: 平台内容 ID。
        access_token: 平台访问令牌。

    Returns:
        轮询结果 dict。
    """
    logger.info("poll_comments: platform=%s post_id=%s", platform, post_id)

    adapter = _get_adapter(platform)
    if adapter is None:
        return {"platform": platform, "post_id": post_id, "status": "error",
                "detail": f"platform {platform} not registered"}

    try:
        comments = _run_async(adapter.get_comments(post_id, access_token))
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.exception("poll_comments error: %s", exc)
        return {"platform": platform, "post_id": post_id, "status": "error",
                "detail": str(exc)}

    # 触发互动 Agent 处理（best-effort）
    try:
        _trigger_interaction_agent(platform, post_id, comments)
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.warning("trigger interaction agent failed (best-effort): %s", exc)

    return {
        "platform": platform,
        "post_id": post_id,
        "status": "done",
        "comment_count": len(comments),
    }


def _trigger_interaction_agent(platform: str, post_id: str, comments: list[dict]) -> None:
    """触发互动 Agent 处理评论（best-effort，避免循环导入）。"""
    try:
        from app.agents.interaction_agent import InteractionAgent

        async def _process() -> dict:
            agent = InteractionAgent()
            state = {
                "interaction_output": {
                    "platform": platform,
                    "post_id": post_id,
                    "comments": comments,
                }
            }
            # 互动 Agent 当前为占位实现，这里仅传递评论
            try:
                return await agent.run(state)  # type: ignore[arg-type]
            except NotImplementedError:
                return {"status": "interaction_agent_not_implemented"}

        _run_async(_process())
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.warning("interaction agent trigger failed: %s", exc)


# ----------------------------------------------------------------------
# 数据留存清理（隐私合规）
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.tasks.cleanup_expired_data")
def cleanup_expired_data() -> dict:
    """每日清理过期数据（调用 RetentionPolicy.cleanup_expired）。

    按 RETENTION_DAYS 留存期限物理删除过期数据：
    - content_metrics: 365 天
    - fan_profiles: 730 天
    - comments: 180 天
    - logs: 90 天

    Returns:
        清理结果 dict，含 {deleted: {table: count}}。
    """
    logger.info("cleanup_expired_data: start")

    try:
        from app.workers.retention import RetentionPolicy

        async def _cleanup() -> dict:
            async with _get_db_session() as session:
                policy = RetentionPolicy(session=session)
                result = await policy.cleanup_expired()
                await session.commit()
                return result

        return _run_async(_cleanup())
    except Exception as exc:  # noqa: BLE001 - 降级
        logger.exception("cleanup_expired_data error: %s", exc)
        return {"status": "error", "detail": str(exc)}
