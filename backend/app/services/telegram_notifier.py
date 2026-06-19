"""Telegram 通知服务。

封装 Telegram Bot API，提供四种业务通知类型：
1. 数据采集结果（collection_result）
2. 爆款检测告警（viral_alert）
3. 登录态过期（login_expired）
4. 预测更新（prediction_update）

设计要点：
- 使用 httpx 做 async HTTP 请求
- 通知失败不阻塞主流程（try-except 静默失败，仅记录日志）
- 支持从环境变量 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 读取配置
- 支持从数据库读取用户级 Telegram 配置（User 模型扩展字段）
- 消息使用 HTML parse_mode，动态文本经 html.escape 转义防注入

参考：TzFilm-Douyin-Tool/douyin_hourly.py 的 send_telegram 函数。
"""
from __future__ import annotations

import html
import logging
import os
from typing import Any, Optional
from uuid import UUID

import httpx

logger = logging.getLogger(__name__)

# Telegram Bot API 基址
_TELEGRAM_API_BASE = "https://api.telegram.org"

# HTTP 请求超时（秒）
_REQUEST_TIMEOUT = 15.0


# ===========================================================================
# 凭证读取
# ===========================================================================
def _get_env_credentials() -> tuple[str, str]:
    """从环境变量读取 Telegram bot token 和 chat id。

    Returns:
        (bot_token, chat_id) 二元组，未配置时对应位置为空字符串。
    """
    return (
        os.environ.get("TELEGRAM_BOT_TOKEN", ""),
        os.environ.get("TELEGRAM_CHAT_ID", ""),
    )


# ===========================================================================
# 文本转义与模板构建
# ===========================================================================
def _escape(text: Any) -> str:
    """HTML 转义动态文本，防止破坏 HTML parse_mode 或注入。

    Args:
        text: 待转义的值（会先转为字符串）。

    Returns:
        HTML 转义后的字符串。
    """
    return html.escape(str(text), quote=False)


def _build_collection_result_text(platform: str, stats: dict) -> str:
    """构建采集结果通知文本。

    Args:
        platform: 平台名称。
        stats: 采集统计 dict，支持字段：
            - count: 视频数（int，默认 0）
            - title: 最新视频标题（str，默认 ""）
            - plays: 最新视频播放量（int，默认 0）

    Returns:
        HTML 格式通知文本。
    """
    count = stats.get("count", 0)
    title = stats.get("title", "")
    plays = stats.get("plays", 0)
    return (
        f"📊 平台数据采集完成\n"
        f"平台: {_escape(platform)}\n"
        f"视频数: {count}\n"
        f"最新视频: {_escape(title)} 播放: {plays:,}"
    )


def _build_viral_alert_text(
    platform: str, video_title: str, current_plays: int, predicted_plays: int
) -> str:
    """构建爆款告警通知文本。

    Args:
        platform: 平台名称。
        video_title: 视频标题。
        current_plays: 当前播放量。
        predicted_plays: 预测最终播放量。

    Returns:
        HTML 格式通知文本。
    """
    return (
        f"🔥 爆款检测告警\n"
        f"平台: {_escape(platform)}\n"
        f"视频: {_escape(video_title)}\n"
        f"当前播放: {current_plays:,}\n"
        f"预测最终: {predicted_plays:,}"
    )


def _build_login_expired_text(platform: str) -> str:
    """构建登录态过期通知文本。

    Args:
        platform: 平台名称。

    Returns:
        HTML 格式通知文本。
    """
    return (
        f"⚠️ 登录态过期\n"
        f"平台: {_escape(platform)}\n"
        f"请重新登录创作者后台"
    )


def _build_prediction_update_text(
    platform: str,
    video_title: str,
    predicted_plays: int,
    confidence: float,
    tier: str,
) -> str:
    """构建预测更新通知文本。

    Args:
        platform: 平台名称。
        video_title: 视频标题。
        predicted_plays: 预测播放量。
        confidence: 置信度（0-100）。
        tier: 预测等级。

    Returns:
        HTML 格式通知文本。
    """
    return (
        f"🔮 预测更新\n"
        f"平台: {_escape(platform)}\n"
        f"视频: {_escape(video_title)}\n"
        f"预测: {predicted_plays:,} ({_escape(tier)})\n"
        f"置信度: {confidence}%"
    )


# ===========================================================================
# Telegram Bot API 封装
# ===========================================================================
async def send_message(
    bot_token: str,
    chat_id: str,
    text: str,
    parse_mode: str = "HTML",
) -> bool:
    """通过 Telegram Bot API 发送文本消息。

    Args:
        bot_token: Telegram Bot Token。
        chat_id: 目标会话 ID。
        text: 消息文本。
        parse_mode: 解析模式，默认 HTML。

    Returns:
        发送成功返回 True，失败返回 False（静默失败，仅记录日志）。
    """
    if not bot_token or not chat_id:
        logger.warning("Telegram send_message 缺少 bot_token 或 chat_id，跳过发送")
        return False

    url = f"{_TELEGRAM_API_BASE}/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
    }
    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.post(url, json=payload)
            data = resp.json()
        if data.get("ok"):
            logger.info("Telegram 消息发送成功")
            return True
        logger.warning("Telegram 消息发送失败: %s", data)
        return False
    except Exception as exc:  # noqa: BLE001
        logger.warning("Telegram 消息发送异常: %s", exc)
        return False


async def send_photo(
    bot_token: str,
    chat_id: str,
    photo_url: str,
    caption: str = "",
) -> bool:
    """通过 Telegram Bot API 发送图片消息。

    Args:
        bot_token: Telegram Bot Token。
        chat_id: 目标会话 ID。
        photo_url: 图片 URL。
        caption: 图片说明文本，默认空。

    Returns:
        发送成功返回 True，失败返回 False（静默失败，仅记录日志）。
    """
    if not bot_token or not chat_id:
        logger.warning("Telegram send_photo 缺少 bot_token 或 chat_id，跳过发送")
        return False

    url = f"{_TELEGRAM_API_BASE}/bot{bot_token}/sendPhoto"
    payload: dict = {
        "chat_id": chat_id,
        "photo": photo_url,
    }
    if caption:
        payload["caption"] = caption
        payload["parse_mode"] = "HTML"
    try:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT) as client:
            resp = await client.post(url, json=payload)
            data = resp.json()
        if data.get("ok"):
            logger.info("Telegram 图片发送成功")
            return True
        logger.warning("Telegram 图片发送失败: %s", data)
        return False
    except Exception as exc:  # noqa: BLE001
        logger.warning("Telegram 图片发送异常: %s", exc)
        return False


# ===========================================================================
# 业务通知函数（从环境变量读取凭证）
# ===========================================================================
async def notify_collection_result(platform: str, stats: dict) -> bool:
    """发送数据采集结果通知。

    从环境变量读取 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID，
    构建采集结果文本并发送。失败静默返回 False。

    Args:
        platform: 平台名称。
        stats: 采集统计 dict（count / title / plays）。

    Returns:
        发送成功返回 True，失败返回 False。
    """
    bot_token, chat_id = _get_env_credentials()
    text = _build_collection_result_text(platform, stats)
    return await send_message(bot_token, chat_id, text)


async def notify_viral_alert(
    platform: str,
    video_title: str,
    current_plays: int,
    predicted_plays: int,
) -> bool:
    """发送爆款检测告警通知。

    从环境变量读取凭证，构建爆款告警文本并发送。失败静默返回 False。

    Args:
        platform: 平台名称。
        video_title: 视频标题。
        current_plays: 当前播放量。
        predicted_plays: 预测最终播放量。

    Returns:
        发送成功返回 True，失败返回 False。
    """
    bot_token, chat_id = _get_env_credentials()
    text = _build_viral_alert_text(
        platform, video_title, current_plays, predicted_plays
    )
    return await send_message(bot_token, chat_id, text)


async def notify_login_expired(platform: str) -> bool:
    """发送登录态过期通知。

    从环境变量读取凭证，构建登录过期文本并发送。失败静默返回 False。

    Args:
        platform: 平台名称。

    Returns:
        发送成功返回 True，失败返回 False。
    """
    bot_token, chat_id = _get_env_credentials()
    text = _build_login_expired_text(platform)
    return await send_message(bot_token, chat_id, text)


async def notify_prediction_update(
    platform: str,
    video_title: str,
    predicted_plays: int,
    confidence: float,
    tier: str,
) -> bool:
    """发送预测更新通知。

    从环境变量读取凭证，构建预测更新文本并发送。失败静默返回 False。

    Args:
        platform: 平台名称。
        video_title: 视频标题。
        predicted_plays: 预测播放量。
        confidence: 置信度（0-100）。
        tier: 预测等级。

    Returns:
        发送成功返回 True，失败返回 False。
    """
    bot_token, chat_id = _get_env_credentials()
    text = _build_prediction_update_text(
        platform, video_title, predicted_plays, confidence, tier
    )
    return await send_message(bot_token, chat_id, text)


# ===========================================================================
# 通知管理器
# ===========================================================================
# 通知类型 → 模板构建函数映射
_NOTIFICATION_BUILDERS: dict[str, Any] = {
    "collection_result": _build_collection_result_text,
    "viral_alert": _build_viral_alert_text,
    "login_expired": _build_login_expired_text,
    "prediction_update": _build_prediction_update_text,
}


class TelegramNotifier:
    """Telegram 通知管理器。

    持有 bot_token 与 chat_id，通过 send 方法按通知类型分发到对应模板。
    支持三种构造方式：
    1. 显式传入 bot_token / chat_id
    2. from_env()：从环境变量读取
    3. from_database()：从数据库读取用户级配置（User 扩展字段），缺失时回退环境变量
    """

    def __init__(self, bot_token: str, chat_id: str) -> None:
        """初始化通知管理器。

        Args:
            bot_token: Telegram Bot Token。
            chat_id: 目标会话 ID。
        """
        self.bot_token = bot_token
        self.chat_id = chat_id

    @classmethod
    def from_env(cls) -> "TelegramNotifier":
        """从环境变量构造通知管理器。

        读取 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID，未配置时为空字符串。

        Returns:
            TelegramNotifier 实例。
        """
        bot_token, chat_id = _get_env_credentials()
        return cls(bot_token, chat_id)

    @classmethod
    async def from_database(
        cls,
        session: Any,
        user_id: UUID,
    ) -> "TelegramNotifier":
        """从数据库读取用户级 Telegram 配置构造通知管理器。

        查询 User 表，优先使用用户的 telegram_bot_token / telegram_chat_id
        字段（User 模型扩展字段，通过 getattr 安全访问）；缺失时回退到
        环境变量。

        Args:
            session: SQLAlchemy AsyncSession。
            user_id: 博主用户 ID。

        Returns:
            TelegramNotifier 实例。
        """
        env_token, env_chat_id = _get_env_credentials()
        bot_token = env_token
        chat_id = env_chat_id
        try:
            # 延迟导入避免循环依赖
            from app.memory.models import User

            user = await session.get(User, user_id)
            if user is not None:
                # User 模型可扩展 telegram_bot_token / telegram_chat_id 字段
                db_token = getattr(user, "telegram_bot_token", None)
                db_chat_id = getattr(user, "telegram_chat_id", None)
                if db_token:
                    bot_token = str(db_token)
                if db_chat_id:
                    chat_id = str(db_chat_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("从数据库读取 Telegram 配置失败，回退环境变量: %s", exc)

        return cls(bot_token, chat_id)

    async def send(self, notification_type: str, **kwargs: Any) -> bool:
        """按通知类型发送通知。

        根据 notification_type 分发到对应模板构建函数，再调用 send_message
        发送。未知类型返回 False。失败静默返回 False。

        Args:
            notification_type: 通知类型，取值：
                collection_result / viral_alert / login_expired / prediction_update
            **kwargs: 模板参数，随通知类型不同：
                - collection_result: platform, stats
                - viral_alert: platform, video_title, current_plays, predicted_plays
                - login_expired: platform
                - prediction_update: platform, video_title, predicted_plays,
                  confidence, tier

        Returns:
            发送成功返回 True，失败返回 False。
        """
        builder = _NOTIFICATION_BUILDERS.get(notification_type)
        if builder is None:
            logger.warning("未知通知类型: %s", notification_type)
            return False

        try:
            text = builder(**kwargs)
        except TypeError as exc:
            logger.warning("通知 %s 参数不匹配: %s", notification_type, exc)
            return False

        return await send_message(self.bot_token, self.chat_id, text)


__all__ = [
    "TelegramNotifier",
    "send_message",
    "send_photo",
    "notify_collection_result",
    "notify_viral_alert",
    "notify_login_expired",
    "notify_prediction_update",
]
