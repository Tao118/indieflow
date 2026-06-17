"""分发 Agent 单元测试。

覆盖：
- test_timing_calculator: mock repository，测试 calculate 返回 ISO 时间
- test_wechat_adapter: mock httpx，测试 create_post
- test_xiaohongshu_rpa: mock Playwright，测试 _rpa_publish
- test_platform_registry: 测试注册与获取
- test_distribution_agent_run: mock 所有依赖，测试 run 更新 state.distribution_output

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.agents.distribution_agent import DistributionAgent
from app.agents.timing_calculator import TimingCalculator
from app.platforms.registry import PlatformRegistry
from app.platforms.wechat import WechatAdapter
from app.platforms.xiaohongshu import XiaohongshuAdapter


# ----------------------------------------------------------------------
# 辅助：构造伪 ContentMetric
# ----------------------------------------------------------------------
def _make_metric(platform: str, weekday: int, hour: int, views=1000, likes=50,
                 comments=10, shares=5) -> SimpleNamespace:
    """构造一个伪 ContentMetric（isoweekday/hour 由 weekday/hour 决定）。"""
    # 用 weekday(1-7) 与 hour 构造一个 datetime
    # 2024-01-01 是 Monday(isoweekday=1)，据此推算
    base = datetime(2024, 1, 1)  # Monday
    target = base.fromisocalendar(2024, 1, weekday).replace(hour=hour, minute=0)
    return SimpleNamespace(
        platform=platform,
        recorded_at=target,
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        retention_rate=0.5,
        fan_growth=0,
        is_viral=False,
    )


# ----------------------------------------------------------------------
# TimingCalculator
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_timing_calculator_returns_iso_with_history() -> None:
    """有历史数据时 calculate 应返回 ISO 时间字符串。"""
    metrics = [
        _make_metric("wechat", 1, 18, views=1000, likes=100),  # monday 18 高互动
        _make_metric("wechat", 1, 18, views=1000, likes=90),
        _make_metric("wechat", 2, 9, views=1000, likes=10),    # tuesday 9 低互动
    ]
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=metrics)

    calc = TimingCalculator(repository=repo)
    result = await calc.calculate(user_id="00000000-0000-0000-0000-000000000001",
                                  platform="wechat")

    # 应为 ISO 格式
    parsed = datetime.fromisoformat(result)
    assert isinstance(parsed, datetime)
    # 最佳时段是 monday 18，hour 应为 18
    assert parsed.hour == 18
    assert parsed.isoweekday() == 1


@pytest.mark.asyncio
async def test_timing_calculator_degrades_without_repository() -> None:
    """无 repository 时降级返回 1 小时后。"""
    calc = TimingCalculator(repository=None)
    result = await calc.calculate(user_id="00000000-0000-0000-0000-000000000001",
                                  platform="wechat")
    parsed = datetime.fromisoformat(result)
    assert isinstance(parsed, datetime)
    # 应在未来
    assert parsed > datetime.now()


@pytest.mark.asyncio
async def test_timing_calculator_degrades_without_history() -> None:
    """无历史数据时降级返回 1 小时后。"""
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=[])
    calc = TimingCalculator(repository=repo)
    result = await calc.calculate(user_id="00000000-0000-0000-0000-000000000001",
                                  platform="wechat")
    parsed = datetime.fromisoformat(result)
    assert isinstance(parsed, datetime)


def test_aggregate_by_slot_groups_correctly() -> None:
    """_aggregate_by_slot 应按星期×时段聚合。"""
    metrics = [
        _make_metric("wechat", 1, 18, views=1000, likes=100),
        _make_metric("wechat", 1, 18, views=1000, likes=50),
        _make_metric("wechat", 3, 9, views=1000, likes=10),
    ]
    calc = TimingCalculator(repository=None)
    slots = calc._aggregate_by_slot(metrics)
    assert "monday_18" in slots
    assert "wednesday_9" in slots
    # monday_18 平均互动率 = ((100+50)/1000 + (50)/1000)/2... 实际是 (0.15+0.05)/2=0.1
    assert slots["monday_18"]["count"] == 2
    assert slots["monday_18"]["avg_engagement"] > slots["wednesday_9"]["avg_engagement"]


def test_find_best_slot_returns_highest() -> None:
    """_find_best_slot 应返回互动率最高的 slot。"""
    calc = TimingCalculator(repository=None)
    slots = {
        "monday_18": {"avg_engagement": 0.15, "count": 2},
        "wednesday_9": {"avg_engagement": 0.01, "count": 1},
    }
    weekday_name, hour = calc._find_best_slot(slots)
    assert weekday_name == "monday"
    assert hour == 18


def test_next_occurrence_returns_future() -> None:
    """_next_occurrence 应返回未来的时间。"""
    calc = TimingCalculator(repository=None)
    now = datetime.now()
    # 取一个未来的 weekday（如果今天是该 weekday，则取下周）
    target_weekday = now.isoweekday() % 7 + 1  # 下一个 weekday
    result = calc._next_occurrence(target_weekday, 10)
    parsed = datetime.fromisoformat(result)
    assert parsed > now
    assert parsed.hour == 10


# ----------------------------------------------------------------------
# WechatAdapter
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_wechat_adapter_create_post_success() -> None:
    """mock httpx，测试 create_post 成功路径。"""
    # 构造 mock client
    mock_resp_news = MagicMock()
    mock_resp_news.raise_for_status = MagicMock()
    mock_resp_news.json = MagicMock(return_value={"media_id": "news_123"})

    mock_resp_send = MagicMock()
    mock_resp_send.raise_for_status = MagicMock()
    mock_resp_send.json = MagicMock(return_value={"msg_id": "msg_456", "errcode": 0})

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(side_effect=[mock_resp_news, mock_resp_send])
    mock_client.get = AsyncMock()

    adapter = WechatAdapter(access_token="token_xxx", client=mock_client)
    content = {"title": "测试标题", "body": "测试正文", "cover_media_id": "cover_1"}
    result = await adapter.create_post(content, "token_xxx")

    assert result["status"] == "published"
    assert result["post_id"] == "msg_456"
    assert "url" in result


@pytest.mark.asyncio
async def test_wechat_adapter_create_post_missing_token() -> None:
    """无 token 时应降级返回 error。"""
    adapter = WechatAdapter(access_token="", client=None)
    result = await adapter.create_post({"title": "x"}, "")
    assert result["status"] == "error"
    assert "detail" in result


@pytest.mark.asyncio
async def test_wechat_adapter_get_post_status_success() -> None:
    """mock httpx，测试 get_post_status。"""
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json = MagicMock(return_value={
        "msg_status": "SEND_SUCCESS",
        "total_count": 1000,
        "filter_count": 1000,
        "sent_count": 990,
        "error_count": 10,
    })
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_resp)

    adapter = WechatAdapter(access_token="t", client=mock_client)
    result = await adapter.get_post_status("msg_1", "t")
    assert result["status"] == "published"
    assert result["metrics"]["sent_count"] == 990


# ----------------------------------------------------------------------
# XiaohongshuAdapter（RPA）
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_xiaohongshu_rpa_publish_with_mock_browser() -> None:
    """mock Playwright browser，测试 _rpa_publish 成功路径。"""
    # 构造 mock page
    mock_page = AsyncMock()
    mock_page.goto = AsyncMock()
    mock_page.wait_for_timeout = AsyncMock()
    mock_page.query_selector = AsyncMock(return_value=AsyncMock())
    mock_page.close = AsyncMock()
    mock_page.keyboard = AsyncMock()

    mock_browser = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = XiaohongshuAdapter(access_token="", browser=mock_browser)
    # 强制开启 playwright 可用标志
    with patch("app.platforms.xiaohongshu._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter._rpa_publish(
            {"title": "小红书测试", "body": "正文", "tags": ["测试"]}
        )

    assert result["status"] == "published"
    assert result["post_id"].startswith("rpa_")


@pytest.mark.asyncio
async def test_xiaohongshu_create_post_falls_back_to_rpa() -> None:
    """create_post 应从官方 API 降级至 RPA。"""
    mock_browser = AsyncMock()
    mock_page = AsyncMock()
    mock_page.query_selector = AsyncMock(return_value=AsyncMock())
    mock_page.close = AsyncMock()
    mock_browser.new_page = AsyncMock(return_value=mock_page)

    adapter = XiaohongshuAdapter(access_token="", browser=mock_browser)
    with patch("app.platforms.xiaohongshu._PLAYWRIGHT_AVAILABLE", True):
        result = await adapter.create_post(
            {"title": "x", "body": "y"}, "token"
        )
    # 官方 API 占位返回 error，RPA 应成功
    assert result["status"] == "published"


@pytest.mark.asyncio
async def test_xiaohongshu_rpa_degrades_without_playwright() -> None:
    """playwright 不可用时应降级至半自动模式。"""
    adapter = XiaohongshuAdapter(access_token="", browser=None)
    with patch("app.platforms.xiaohongshu._PLAYWRIGHT_AVAILABLE", False):
        result = await adapter._rpa_publish({"title": "x", "body": "y"})
    assert result["status"] == "error"
    assert result.get("mode") == "semi_auto"


@pytest.mark.asyncio
async def test_xiaohongshu_schedule_post_returns_scheduled() -> None:
    """schedule_post 应返回 scheduled 状态。"""
    adapter = XiaohongshuAdapter(access_token="t")
    result = await adapter.schedule_post(
        {"title": "x"}, "2099-01-01T10:00:00", "t"
    )
    assert result["status"] == "scheduled"
    assert result["scheduled_time"] == "2099-01-01T10:00:00"
    assert result["post_id"].startswith("rpa_pending_")


# ----------------------------------------------------------------------
# PlatformRegistry
# ----------------------------------------------------------------------
def test_platform_registry_register_and_get() -> None:
    """注册后应能获取。"""
    # 使用独立子类避免污染全局 registry
    class _LocalRegistry(PlatformRegistry):
        _adapters: dict = {}

    adapter = WechatAdapter()
    _LocalRegistry.register("wechat", adapter)
    assert _LocalRegistry.get("wechat") is adapter
    assert "wechat" in _LocalRegistry.list_platforms()


def test_platform_registry_get_unknown_returns_none() -> None:
    """未注册平台应返回 None。"""
    class _LocalRegistry(PlatformRegistry):
        _adapters: dict = {}

    assert _LocalRegistry.get("nonexistent") is None
    assert _LocalRegistry.list_platforms() == []


def test_platform_registry_unregister() -> None:
    """注销后应不可获取。"""
    class _LocalRegistry(PlatformRegistry):
        _adapters: dict = {}

    adapter = XiaohongshuAdapter()
    _LocalRegistry.register("xhs", adapter)
    _LocalRegistry.unregister("xhs")
    assert _LocalRegistry.get("xhs") is None


def test_global_registry_has_phase1_platforms() -> None:
    """全局 registry 应已注册 wechat 与 xiaohongshu。"""
    from app.platforms.registry import registry
    platforms = registry.list_platforms()
    assert "wechat" in platforms
    assert "xiaohongshu" in platforms
    assert isinstance(registry.get("wechat"), WechatAdapter)
    assert isinstance(registry.get("xiaohongshu"), XiaohongshuAdapter)


# ----------------------------------------------------------------------
# DistributionAgent.run
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_distribution_agent_run_updates_state() -> None:
    """mock 所有依赖，测试 run 更新 state.distribution_output。"""
    # mock timing_calculator
    mock_calc = MagicMock()
    mock_calc.calculate = AsyncMock(
        side_effect=lambda user_id, platform: f"2099-01-01T{10 + len(platform)}:00:00"
    )

    agent = DistributionAgent(timing_calculator=mock_calc)

    state = {
        "user_id": "00000000-0000-0000-0000-000000000001",
        "creation_output": {
            "confirmed_content": {
                "title": "测试标题",
                "body": "测试正文内容",
                "media_urls": ["http://example.com/1.jpg"],
                "tags": ["AI", "创作者"],
            }
        },
    }

    result = await agent.run(state)  # type: ignore[arg-type]

    assert "distribution_output" in result
    plans = result["distribution_output"]["plans"]
    assert len(plans) == 2  # wechat + xiaohongshu
    platforms = {p["platform"] for p in plans}
    assert platforms == {"wechat", "xiaohongshu"}

    for plan in plans:
        assert plan["status"] == "pending_confirmation"
        assert "scheduled_time" in plan
        assert "content" in plan
        assert plan["content"]["title"]

    assert result["current_stage"] == "distribution"
    assert result["distribution_output"]["status"] == "pending_confirmation"


@pytest.mark.asyncio
async def test_distribution_agent_run_skips_empty_creation() -> None:
    """creation_output 为空时应跳过。"""
    mock_calc = MagicMock()
    agent = DistributionAgent(timing_calculator=mock_calc)
    state = {"user_id": "u1", "creation_output": {}}
    result = await agent.run(state)  # type: ignore[arg-type]
    assert result["distribution_output"]["status"] == "skipped"
    assert result["distribution_output"]["plans"] == []


@pytest.mark.asyncio
async def test_distribution_agent_adapts_content_per_platform() -> None:
    """不同平台应裁剪为不同长度。"""
    mock_calc = MagicMock()
    mock_calc.calculate = AsyncMock(return_value="2099-01-01T10:00:00")
    agent = DistributionAgent(timing_calculator=mock_calc)

    long_title = "这是一个非常非常非常非常非常非常非常非常非常非常非常非常非常非常长的标题"
    state = {
        "user_id": "u1",
        "creation_output": {
            "confirmed_content": {"title": long_title, "body": "正文"}
        },
    }
    result = await agent.run(state)  # type: ignore[arg-type]
    plans = {p["platform"]: p for p in result["distribution_output"]["plans"]}
    # 小红书标题最长 20
    assert len(plans["xiaohongshu"]["content"]["title"]) <= 20
    # 公众号标题最长 64
    assert len(plans["wechat"]["content"]["title"]) <= 64
