"""Celery 应用实例与任务队列配置。"""
from celery import Celery

from app.config import settings

# 任务队列定义
TASK_QUEUES = {
    "data_collection": {
        "exchange": "data_collection",
        "routing_key": "data_collection",
    },
    "scheduled_publish": {
        "exchange": "scheduled_publish",
        "routing_key": "scheduled_publish",
    },
    "comment_polling": {
        "exchange": "comment_polling",
        "routing_key": "comment_polling",
    },
}

celery_app = Celery(
    "creatorflow",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_routes={
        "app.workers.tasks.collect_platform_data": {"queue": "data_collection"},
        "app.workers.tasks.scheduled_publish": {"queue": "scheduled_publish"},
        "app.workers.tasks.poll_comments": {"queue": "comment_polling"},
    },
    task_default_queue="default",
)
