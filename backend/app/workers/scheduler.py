"""Celery Beat 定时调度配置。

定义复盘 Agent 相关的定时任务：
- 每小时整点采集平台数据
- 每 30 分钟检测爆款
- 每周一 09:00 生成周报
- 每月 1 号 09:00 生成月报
- 每日凌晨 03:00 清理过期数据（隐私合规）
- 每周一 02:00 重训风格 Profile（Task 14）
- 每小时整点刷新即将过期的 OAuth Token（Task 8）
"""
from celery.schedules import crontab

from app.workers.celery_app import celery_app

# 默认博主 ID（占位，后续从 users 表批量调度）
DEFAULT_USER_ID = 1

# 默认采集平台
DEFAULT_PLATFORMS = ["douyin", "bilibili", "wechat", "xiaohongshu"]


celery_app.conf.beat_schedule = {
    "collect-data-hourly": {
        "task": "app.workers.tasks.collect_platform_data",
        "schedule": crontab(minute=0),
        "args": (DEFAULT_USER_ID, DEFAULT_PLATFORMS),
    },
    "detect-viral-every-30min": {
        "task": "app.workers.tasks.detect_viral",
        "schedule": crontab(minute="*/30"),
        "args": (DEFAULT_USER_ID,),
    },
    "generate-weekly-report": {
        "task": "app.workers.tasks.generate_report",
        "schedule": crontab(hour=9, minute=0, day_of_week=1),
        "args": ("weekly", DEFAULT_USER_ID),
    },
    "generate-monthly-report": {
        "task": "app.workers.tasks.generate_report",
        "schedule": crontab(hour=9, minute=0, day_of_month=1),
        "args": ("monthly", DEFAULT_USER_ID),
    },
    "cleanup-data-daily": {
        "task": "app.workers.tasks.cleanup_expired_data",
        "schedule": crontab(hour=3, minute=0),
    },
    # Task 14：每周一 02:00 重训风格 Profile
    "retrain-style-weekly": {
        "task": "app.workers.style_tasks.retrain_style_profile",
        "schedule": crontab(hour=2, minute=0, day_of_week=1),
        "args": (str(DEFAULT_USER_ID),),
    },
    # Task 8：每小时整点刷新即将过期的 OAuth Token
    "refresh-expired-tokens": {
        "task": "workers.token_refresh.refresh_expired_tokens",
        "schedule": crontab(minute=0),
    },
}


__all__ = ["celery_app"]
