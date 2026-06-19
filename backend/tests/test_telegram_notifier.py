"""Telegram 通知服务单元测试。

覆盖：
- test_send_message_success：mock httpx POST，验证发送成功返回 True
- test_send_message_api_error：Telegram API 返回 ok=False，验证返回 False
- test_send_message_missing_credentials：缺少 bot_token/chat_id 返回 False
- test_send_message_network_error：网络异常静默返回 False
- test_send_photo_success：mock httpx POST，验证图片发送成功
- test_send_photo_with_caption：带 caption 时 payload 包含 caption 与 parse_mode
- test_send_photo_missing_credentials：缺少凭证返回 False
- test_send_photo_network_error：网络异常静默返回 False
- test_build_collection_result_text：采集结果模板格式
- test_build_viral_alert_text：爆款告警模板格式
- test_build_login_expired_text：登录过期模板格式
- test_build_prediction_update_text：预测更新模板格式
- test_build_text_html_escape：动态文本 HTML 转义防注入
- test_notify_collection_result：mock send_message，验证采集结果通知
- test_notify_viral_alert：mock send_message，验证爆款告警通知
- test_notify_login_expired：mock send_message，验证登录过期通知
- test_notify_prediction_update：mock send_message，验证预测更新通知
- test_notify_reads_env_credentials：验证从环境变量读取凭证
- test_notifier_init：TelegramNotifier 显式构造
- test_notifier_from_env：from_env 读取环境变量
- test_notifier_from_database_with_config：DB 存在配置时使用 DB 配置
- test_notifier_from_database_fallback_env：DB 无配置时回退环境变量
- test_notifier_from_database_error_fallback：DB 异常时回退环境变量
- test_notifier_send_collection_result：send 分发采集结果
- test_notifier_send_viral_alert：send 分发爆款告警
- test_notifier_send_login_expired：send 分发登录过期
- test_notifier_send_prediction_update：send 分发预测更新
- test_notifier_send_unknown_type：未知通知类型返回 False
- test_notifier_send_param_mismatch：参数不匹配返回 False

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.services import telegram_notifier
from app.services.telegram_notifier import (
    TelegramNotifier,
    _build_collection_result_text,
    _build_login_expired_text,
    _build_prediction_update_text,
    _build_viral_alert_text,
    notify_collection_result,
    notify_login_expired,
    notify_prediction_update,
    notify_viral_alert,
    send_message,
    send_photo,
)


# ----------------------------------------------------------------------
# 辅助：构造 mock httpx 响应
# ----------------------------------------------------------------------
def _mock_httpx_response(json_data: dict) -> Any:
    """构造一个 mock httpx.Response，json() 返回指定 dict。"""
    resp = MagicMock()
    resp.json = MagicMock(return_value=json_data)
    return resp


# ----------------------------------------------------------------------
# send_message
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_send_message_success() -> None:
    """mock httpx POST，验证发送成功返回 True。"""
    mock_resp = _mock_httpx_response({"ok": True, "result": {"message_id": 1}})
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_message("bot123:abc", "chat456", "hello")

    assert result is True
    mock_client.post.assert_awaited_once()
    call_args = mock_client.post.call_args
    assert "bot123:abc/sendMessage" in call_args.args[0]
    payload = call_args.kwargs["json"]
    assert payload["chat_id"] == "chat456"
    assert payload["text"] == "hello"
    assert payload["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_send_message_api_error() -> None:
    """Telegram API 返回 ok=False，验证返回 False。"""
    mock_resp = _mock_httpx_response({"ok": False, "description": "chat not found"})
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_message("bot:token", "chat_id", "text")

    assert result is False


@pytest.mark.asyncio
async def test_send_message_missing_credentials() -> None:
    """缺少 bot_token 或 chat_id 时返回 False，不发起请求。"""
    assert await send_message("", "chat_id", "text") is False
    assert await send_message("bot_token", "", "text") is False


@pytest.mark.asyncio
async def test_send_message_network_error() -> None:
    """网络异常静默返回 False。"""
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(side_effect=Exception("connection refused"))

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_message("bot:token", "chat_id", "text")

    assert result is False


# ----------------------------------------------------------------------
# send_photo
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_send_photo_success() -> None:
    """mock httpx POST，验证图片发送成功。"""
    mock_resp = _mock_httpx_response({"ok": True, "result": {"message_id": 2}})
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_photo("bot:token", "chat_id", "https://img.url/x.png")

    assert result is True
    call_args = mock_client.post.call_args
    assert "bot:token/sendPhoto" in call_args.args[0]
    payload = call_args.kwargs["json"]
    assert payload["photo"] == "https://img.url/x.png"
    assert payload["chat_id"] == "chat_id"
    # 无 caption 时不应包含 caption / parse_mode
    assert "caption" not in payload


@pytest.mark.asyncio
async def test_send_photo_with_caption() -> None:
    """带 caption 时 payload 包含 caption 与 parse_mode。"""
    mock_resp = _mock_httpx_response({"ok": True})
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_photo(
            "bot:token", "chat_id", "https://img.url/y.png", caption="<b>标题</b>"
        )

    assert result is True
    payload = mock_client.post.call_args.kwargs["json"]
    assert payload["caption"] == "<b>标题</b>"
    assert payload["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_send_photo_missing_credentials() -> None:
    """缺少凭证返回 False。"""
    assert await send_photo("", "chat_id", "url") is False
    assert await send_photo("bot:token", "", "url") is False


@pytest.mark.asyncio
async def test_send_photo_network_error() -> None:
    """网络异常静默返回 False。"""
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(side_effect=Exception("timeout"))

    with patch("app.services.telegram_notifier.httpx.AsyncClient") as mock_client_cls:
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        result = await send_photo("bot:token", "chat_id", "url")

    assert result is False


# ----------------------------------------------------------------------
# 模板构建
# ----------------------------------------------------------------------
def test_build_collection_result_text() -> None:
    """采集结果模板应包含平台、视频数、标题、播放量。"""
    text = _build_collection_result_text(
        "抖音", {"count": 42, "title": "测试视频", "plays": 12345}
    )
    assert "📊 平台数据采集完成" in text
    assert "平台: 抖音" in text
    assert "视频数: 42" in text
    assert "最新视频: 测试视频 播放: 12,345" in text


def test_build_collection_result_text_defaults() -> None:
    """stats 缺失字段时使用默认值。"""
    text = _build_collection_result_text("微博", {})
    assert "视频数: 0" in text
    assert "播放: 0" in text


def test_build_viral_alert_text() -> None:
    """爆款告警模板应包含平台、标题、当前与预测播放量。"""
    text = _build_viral_alert_text("B站", "爆款视频", 50000, 500000)
    assert "🔥 爆款检测告警" in text
    assert "平台: B站" in text
    assert "视频: 爆款视频" in text
    assert "当前播放: 50,000" in text
    assert "预测最终: 500,000" in text


def test_build_login_expired_text() -> None:
    """登录过期模板应包含平台与重新登录提示。"""
    text = _build_login_expired_text("小红书")
    assert "⚠️ 登录态过期" in text
    assert "平台: 小红书" in text
    assert "请重新登录创作者后台" in text


def test_build_prediction_update_text() -> None:
    """预测更新模板应包含平台、标题、预测值、等级、置信度。"""
    text = _build_prediction_update_text(
        "抖音", "预测视频", 100000, 85.5, "S"
    )
    assert "🔮 预测更新" in text
    assert "平台: 抖音" in text
    assert "视频: 预测视频" in text
    assert "预测: 100,000 (S)" in text
    assert "置信度: 85.5%" in text


def test_build_text_html_escape() -> None:
    """动态文本应经 HTML 转义防注入。"""
    # 含 < > & 的标题应被转义
    text = _build_viral_alert_text(
        "抖音", "<script>alert(1)</script> & more", 100, 200
    )
    assert "<script>" not in text
    assert "&lt;script&gt;" in text
    assert "&amp; more" in text


# ----------------------------------------------------------------------
# 业务通知函数（mock send_message）
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_notify_collection_result() -> None:
    """mock send_message，验证采集结果通知调用正确。"""
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send, patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_bot", "TELEGRAM_CHAT_ID": "env_chat"},
    ):
        result = await notify_collection_result(
            "抖音", {"count": 10, "title": "标题", "plays": 999}
        )

    assert result is True
    mock_send.assert_awaited_once()
    args = mock_send.call_args.args
    assert args[0] == "env_bot"
    assert args[1] == "env_chat"
    assert "📊 平台数据采集完成" in args[2]
    assert "视频数: 10" in args[2]


@pytest.mark.asyncio
async def test_notify_viral_alert() -> None:
    """mock send_message，验证爆款告警通知调用正确。"""
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send, patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_bot", "TELEGRAM_CHAT_ID": "env_chat"},
    ):
        result = await notify_viral_alert("B站", "爆款", 1000, 10000)

    assert result is True
    args = mock_send.call_args.args
    assert args[0] == "env_bot"
    assert args[1] == "env_chat"
    assert "🔥 爆款检测告警" in args[2]
    assert "当前播放: 1,000" in args[2]


@pytest.mark.asyncio
async def test_notify_login_expired() -> None:
    """mock send_message，验证登录过期通知调用正确。"""
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send, patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_bot", "TELEGRAM_CHAT_ID": "env_chat"},
    ):
        result = await notify_login_expired("微博")

    assert result is True
    args = mock_send.call_args.args
    assert "⚠️ 登录态过期" in args[2]
    assert "平台: 微博" in args[2]


@pytest.mark.asyncio
async def test_notify_prediction_update() -> None:
    """mock send_message，验证预测更新通知调用正确。"""
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send, patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_bot", "TELEGRAM_CHAT_ID": "env_chat"},
    ):
        result = await notify_prediction_update(
            "抖音", "预测视频", 200000, 92.3, "A"
        )

    assert result is True
    args = mock_send.call_args.args
    assert "🔮 预测更新" in args[2]
    assert "预测: 200,000 (A)" in args[2]
    assert "置信度: 92.3%" in args[2]


@pytest.mark.asyncio
async def test_notify_reads_env_credentials() -> None:
    """验证 notify_* 从环境变量读取凭证。"""
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send, patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "tok_123", "TELEGRAM_CHAT_ID": "chat_789"},
        clear=False,
    ):
        await notify_login_expired("抖音")

    args = mock_send.call_args.args
    assert args[0] == "tok_123"
    assert args[1] == "chat_789"


# ----------------------------------------------------------------------
# TelegramNotifier
# ----------------------------------------------------------------------
def test_notifier_init() -> None:
    """TelegramNotifier 显式构造应保存凭证。"""
    notifier = TelegramNotifier("bot_token_x", "chat_id_y")
    assert notifier.bot_token == "bot_token_x"
    assert notifier.chat_id == "chat_id_y"


def test_notifier_from_env() -> None:
    """from_env 应从环境变量读取凭证。"""
    with patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_tok", "TELEGRAM_CHAT_ID": "env_chat_id"},
        clear=False,
    ):
        notifier = TelegramNotifier.from_env()
    assert notifier.bot_token == "env_tok"
    assert notifier.chat_id == "env_chat_id"


def test_notifier_from_env_missing() -> None:
    """环境变量未配置时 from_env 返回空字符串凭证。"""
    with patch.dict("os.environ", {}, clear=True):
        notifier = TelegramNotifier.from_env()
    assert notifier.bot_token == ""
    assert notifier.chat_id == ""


@pytest.mark.asyncio
async def test_notifier_from_database_with_config() -> None:
    """DB 存在 telegram 配置时优先使用 DB 配置。"""
    user = MagicMock()
    user.telegram_bot_token = "db_bot_token"
    user.telegram_chat_id = "db_chat_id"

    session = AsyncMock()
    session.get = AsyncMock(return_value=user)

    with patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_tok", "TELEGRAM_CHAT_ID": "env_chat"},
        clear=False,
    ):
        notifier = await TelegramNotifier.from_database(session, uuid4())

    assert notifier.bot_token == "db_bot_token"
    assert notifier.chat_id == "db_chat_id"


@pytest.mark.asyncio
async def test_notifier_from_database_fallback_env() -> None:
    """DB 无 telegram 配置字段时回退环境变量。"""
    user = MagicMock(spec=[])  # 无任何属性

    session = AsyncMock()
    session.get = AsyncMock(return_value=user)

    with patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_tok", "TELEGRAM_CHAT_ID": "env_chat"},
        clear=False,
    ):
        notifier = await TelegramNotifier.from_database(session, uuid4())

    assert notifier.bot_token == "env_tok"
    assert notifier.chat_id == "env_chat"


@pytest.mark.asyncio
async def test_notifier_from_database_user_not_found() -> None:
    """DB 中未找到用户时回退环境变量。"""
    session = AsyncMock()
    session.get = AsyncMock(return_value=None)

    with patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_tok", "TELEGRAM_CHAT_ID": "env_chat"},
        clear=False,
    ):
        notifier = await TelegramNotifier.from_database(session, uuid4())

    assert notifier.bot_token == "env_tok"
    assert notifier.chat_id == "env_chat"


@pytest.mark.asyncio
async def test_notifier_from_database_error_fallback() -> None:
    """DB 查询异常时回退环境变量且不抛错。"""
    session = AsyncMock()
    session.get = AsyncMock(side_effect=Exception("db connection lost"))

    with patch.dict(
        "os.environ",
        {"TELEGRAM_BOT_TOKEN": "env_tok", "TELEGRAM_CHAT_ID": "env_chat"},
        clear=False,
    ):
        notifier = await TelegramNotifier.from_database(session, uuid4())

    assert notifier.bot_token == "env_tok"
    assert notifier.chat_id == "env_chat"


@pytest.mark.asyncio
async def test_notifier_send_collection_result() -> None:
    """send 方法分发采集结果通知。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        result = await notifier.send(
            "collection_result",
            platform="抖音",
            stats={"count": 5, "title": "t", "plays": 100},
        )

    assert result is True
    args = mock_send.call_args.args
    assert args[0] == "bot"
    assert args[1] == "chat"
    assert "📊 平台数据采集完成" in args[2]


@pytest.mark.asyncio
async def test_notifier_send_viral_alert() -> None:
    """send 方法分发爆款告警通知。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        result = await notifier.send(
            "viral_alert",
            platform="B站",
            video_title="爆款",
            current_plays=1000,
            predicted_plays=10000,
        )

    assert result is True
    assert "🔥 爆款检测告警" in mock_send.call_args.args[2]


@pytest.mark.asyncio
async def test_notifier_send_login_expired() -> None:
    """send 方法分发登录过期通知。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        result = await notifier.send("login_expired", platform="微博")

    assert result is True
    assert "⚠️ 登录态过期" in mock_send.call_args.args[2]


@pytest.mark.asyncio
async def test_notifier_send_prediction_update() -> None:
    """send 方法分发预测更新通知。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        result = await notifier.send(
            "prediction_update",
            platform="抖音",
            video_title="视频",
            predicted_plays=50000,
            confidence=88.0,
            tier="S",
        )

    assert result is True
    assert "🔮 预测更新" in mock_send.call_args.args[2]
    assert "置信度: 88.0%" in mock_send.call_args.args[2]


@pytest.mark.asyncio
async def test_notifier_send_unknown_type() -> None:
    """未知通知类型返回 False。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        result = await notifier.send("unknown_type", platform="抖音")

    assert result is False
    mock_send.assert_not_awaited()


@pytest.mark.asyncio
async def test_notifier_send_param_mismatch() -> None:
    """参数不匹配时返回 False。"""
    notifier = TelegramNotifier("bot", "chat")
    # login_expired 只需 platform，传入多余/缺失参数应触发 TypeError 被捕获
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=True)
    ) as mock_send:
        # 缺少 platform 参数
        result = await notifier.send("login_expired")

    assert result is False
    mock_send.assert_not_awaited()


@pytest.mark.asyncio
async def test_notifier_send_silent_failure() -> None:
    """send_message 失败时 send 静默返回 False。"""
    notifier = TelegramNotifier("bot", "chat")
    with patch.object(
        telegram_notifier, "send_message", new=AsyncMock(return_value=False)
    ):
        result = await notifier.send("login_expired", platform="抖音")

    assert result is False
