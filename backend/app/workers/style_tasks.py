"""风格学习 Celery 任务（Task 14）。

提供两个 Celery 任务：
- learn_new_content: 新内容发布后异步追加向量库并刷新 Profile
- retrain_style_profile: 定期重训风格 Profile

所有任务为同步函数（Celery 要求），内部通过 asyncio.run 调用 StyleLearner
的异步方法。失败时记录日志，不抛异常（best-effort）。
"""
import asyncio
import logging
from typing import Any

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


def _build_style_learner():
    """构造 StyleLearner 实例（惰性导入避免循环依赖）。"""
    from app.agents.style_learner import StyleLearner

    return StyleLearner()


# ----------------------------------------------------------------------
# 新内容学习任务
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.style_tasks.learn_new_content")
def learn_new_content(user_id: str, content: str, content_id: str) -> dict:
    """新内容发布后异步追加向量库并刷新风格 Profile。

    调用 StyleLearner.learn_from_new_content。

    Args:
        user_id: 博主用户 ID。
        content: 新内容文本。
        content_id: 内容 ID。

    Returns:
        StyleLearner.learn_from_new_content 的返回值，失败时返回
        {"content_id": str, "vector_added": False, "profile_updated": False, "error": str}。
    """
    logger.info(
        "learn_new_content: user_id=%s content_id=%s content_len=%d",
        user_id,
        content_id,
        len(content) if content else 0,
    )

    try:
        learner = _build_style_learner()
        return _run_async(
            learner.learn_from_new_content(
                user_id=user_id, content=content, content_id=content_id
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("learn_new_content 失败: %s", exc)
        return {
            "content_id": str(content_id),
            "vector_added": False,
            "profile_updated": False,
            "error": str(exc),
        }


# ----------------------------------------------------------------------
# 风格 Profile 重训任务
# ----------------------------------------------------------------------
@celery_app.task(name="app.workers.style_tasks.retrain_style_profile")
def retrain_style_profile(user_id: str) -> dict:
    """定期重训风格 Profile。

    调用 StyleLearner.retrain_profile。

    Args:
        user_id: 博主用户 ID。

    Returns:
        StyleLearner.retrain_profile 的返回值，失败时返回
        {"profile": {}, "content_count": 0, "error": str}。
    """
    logger.info("retrain_style_profile: user_id=%s", user_id)

    try:
        learner = _build_style_learner()
        return _run_async(learner.retrain_profile(user_id=user_id))
    except Exception as exc:  # noqa: BLE001
        logger.exception("retrain_style_profile 失败: %s", exc)
        return {"profile": {}, "content_count": 0, "error": str(exc)}


__all__ = ["learn_new_content", "retrain_style_profile"]
