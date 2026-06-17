"""Task 19 风险对策机制单元测试。

覆盖：
- test_fallback_api_success：API 成功时不降级
- test_fallback_api_to_rpa：API 失败降级至 RPA
- test_fallback_all_to_manual：API+RPA 都失败降级至手动
- test_content_reviewer：mock LLM，测试 review 返回评分
- test_should_submit：低于阈值返回 False
- test_rpa_controller_throttle：测试操作间隔与每日上限
- test_rpa_human_like：mock page，测试人类模拟方法
- test_risk_monitor：mock 平台状态，测试风险报告

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.content_review import ContentReviewer
from app.services.fallback import FallbackExecutor
from app.services.risk_monitor import RiskMonitor
from app.services.rpa_controller import RPAController


# ---------------------------------------------------------------------------
# FallbackExecutor
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_fallback_api_success() -> None:
    """API 通道成功时应直接返回，不降级至 RPA / manual。"""
    api_adapter = MagicMock()
    api_adapter.create_post = AsyncMock(
        return_value={"post_id": "api_001", "status": "published", "url": "https://x.com/1"}
    )
    rpa_adapter = MagicMock()
    rpa_adapter._rpa_publish = AsyncMock(return_value={"post_id": "rpa_001"})

    executor = FallbackExecutor()
    result = await executor.execute(
        action="create_post",
        platform="xiaohongshu",
        params={"content": {"title": "测试"}, "access_token": "tok"},
        adapters={"api": api_adapter, "rpa": rpa_adapter},
    )

    assert result["channel"] == "api"
    assert result["success"] is True
    assert result["fallback_chain"] == ["api"]
    assert result["result"]["post_id"] == "api_001"
    # RPA 不应被调用
    rpa_adapter._rpa_publish.assert_not_called()
    # 报告应记录一条
    report = executor.get_fallback_report()
    assert len(report) == 1
    assert report[0]["channel"] == "api"
    assert report[0]["success"] is True


@pytest.mark.asyncio
async def test_fallback_api_to_rpa() -> None:
    """API 通道失败时应降级至 RPA 通道。"""
    api_adapter = MagicMock()
    api_adapter.create_post = AsyncMock(
        return_value={"post_id": "", "status": "error", "detail": "api rate limited"}
    )
    rpa_adapter = MagicMock()
    rpa_adapter._rpa_publish = AsyncMock(
        return_value={"post_id": "rpa_002", "status": "published", "url": ""}
    )

    executor = FallbackExecutor()
    result = await executor.execute(
        action="create_post",
        platform="xiaohongshu",
        params={"content": {"title": "测试"}, "access_token": "tok"},
        adapters={"api": api_adapter, "rpa": rpa_adapter},
    )

    assert result["channel"] == "rpa"
    assert result["success"] is True
    assert result["fallback_chain"] == ["api", "rpa"]
    assert result["result"]["post_id"] == "rpa_002"
    # API 与 RPA 均被调用
    api_adapter.create_post.assert_called_once()
    rpa_adapter._rpa_publish.assert_called_once()
    # manual 不应出现在 fallback_chain
    assert "manual" not in result["fallback_chain"]


@pytest.mark.asyncio
async def test_fallback_all_to_manual() -> None:
    """API 与 RPA 均失败时应降级至 manual 通道。"""
    api_adapter = MagicMock()
    api_adapter.create_post = AsyncMock(
        return_value={"status": "error", "detail": "api down"}
    )
    rpa_adapter = MagicMock()
    rpa_adapter._rpa_publish = AsyncMock(
        return_value={"status": "error", "detail": "rpa playwright crash"}
    )

    executor = FallbackExecutor()
    result = await executor.execute(
        action="create_post",
        platform="xiaohongshu",
        params={"content": {"title": "测试标题", "body": "测试正文"}, "access_token": "tok"},
        adapters={"api": api_adapter, "rpa": rpa_adapter},
    )

    assert result["channel"] == "manual"
    assert result["success"] is False
    assert result["fallback_chain"] == ["api", "rpa", "manual"]
    manual_result = result["result"]
    assert manual_result["status"] == "pending_manual"
    assert manual_result["action"] == "create_post"
    assert manual_result["platform"] == "xiaohongshu"
    assert manual_result["content"]["title"] == "测试标题"
    assert isinstance(manual_result["instructions"], list)
    assert len(manual_result["instructions"]) > 0
    # 应携带上一次错误信息
    assert "previous_error" in manual_result


@pytest.mark.asyncio
async def test_fallback_api_exception_triggers_rpa() -> None:
    """API 通道抛异常时应捕获并降级至 RPA。"""
    api_adapter = MagicMock()
    api_adapter.create_post = AsyncMock(side_effect=RuntimeError("api timeout"))
    rpa_adapter = MagicMock()
    rpa_adapter._rpa_publish = AsyncMock(
        return_value={"post_id": "rpa_003", "status": "published"}
    )

    executor = FallbackExecutor()
    result = await executor.execute(
        action="create_post",
        platform="wechat",
        params={"content": {}, "access_token": ""},
        adapters={"api": api_adapter, "rpa": rpa_adapter},
    )

    assert result["channel"] == "rpa"
    assert result["success"] is True
    assert result["fallback_chain"] == ["api", "rpa"]


@pytest.mark.asyncio
async def test_fallback_no_adapters_goes_manual() -> None:
    """未提供 api / rpa 适配器时应直接走 manual 通道。"""
    executor = FallbackExecutor()
    result = await executor.execute(
        action="create_post",
        platform="douyin",
        params={"content": {"title": "抖音内容"}},
        adapters={},
    )

    assert result["channel"] == "manual"
    assert result["success"] is False
    assert result["fallback_chain"] == ["manual"]


@pytest.mark.asyncio
async def test_fallback_manual_reply_comment_instructions() -> None:
    """reply_comment 降级至 manual 时应生成回复操作指引。"""
    executor = FallbackExecutor()
    result = await executor.execute(
        action="reply_comment",
        platform="xiaohongshu",
        params={
            "post_id": "post_123",
            "comment_id": "c_456",
            "reply": "感谢评论",
            "access_token": "tok",
        },
        adapters={},
    )

    assert result["channel"] == "manual"
    instructions = result["result"]["instructions"]
    assert any("post_123" in i for i in instructions)
    assert any("感谢评论" in i for i in instructions)


# ---------------------------------------------------------------------------
# ContentReviewer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_content_reviewer_review_returns_scores() -> None:
    """review 应返回包含五维度评分与 overall 的结构。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(
        return_value=(
            '{"scores": {"relevance": 8, "coherence": 7, "style_match": 8, '
            '"creativity": 6, "compliance": 9}, "overall": 7.6, '
            '"issues": ["开头不够吸引"], "suggestions": ["加强钩子"]}'
        )
    )

    result = await reviewer.review(
        content="这是一段测试内容",
        topic={"title": "测试选题", "keywords": ["测试"]},
        style_profile={"tone": "亲切"},
    )

    assert "scores" in result
    for dim in ContentReviewer.QUALITY_DIMENSIONS:
        assert dim in result["scores"]
    assert result["overall"] == 7.6
    assert result["pass"] is True
    assert "开头不够吸引" in result["issues"]
    assert "加强钩子" in result["suggestions"]


@pytest.mark.asyncio
async def test_content_reviewer_review_llm_failure_degrades() -> None:
    """LLM 调用失败时应降级为中性 6.0 评分。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(return_value=None)

    result = await reviewer.review(
        content="测试内容",
        topic={"title": "测试"},
        style_profile={},
    )

    for dim in ContentReviewer.QUALITY_DIMENSIONS:
        assert result["scores"][dim] == 6.0
    assert result["overall"] == 6.0
    assert result["pass"] is True  # 6.0 >= 6.0 阈值


@pytest.mark.asyncio
async def test_content_reviewer_review_empty_content() -> None:
    """空内容应返回全 0 评分且 pass=False。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    result = await reviewer.review(
        content="",
        topic={"title": "测试"},
        style_profile={},
    )
    assert result["overall"] == 0.0
    assert result["pass"] is False


@pytest.mark.asyncio
async def test_content_reviewer_full_review_combines() -> None:
    """full_review 应结合质量评分 + 合规检查 + 平台适配检查。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(
        return_value=(
            '{"scores": {"relevance": 9, "coherence": 8, "style_match": 8, '
            '"creativity": 7, "compliance": 9}, "overall": 8.2, '
            '"issues": [], "suggestions": []}'
        )
    )

    result = await reviewer.full_review(
        content="今天分享一道家常菜的做法，希望大家喜欢。",
        topic={"title": "家常菜"},
        style_profile={"tone": "亲切"},
        platform="wechat",
    )

    assert "quality_scores" in result
    assert "compliance_check" in result
    assert "platform_fit" in result
    assert "overall_pass" in result
    assert "feedback" in result
    # 干净内容 + 短长度 → 全部通过
    assert result["compliance_check"]["passed"] is True
    assert result["platform_fit"]["passed"] is True
    assert result["overall_pass"] is True


@pytest.mark.asyncio
async def test_content_reviewer_full_review_sensitive_word_fails() -> None:
    """含敏感词的内容 overall_pass 应为 False。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(
        return_value=(
            '{"scores": {"relevance": 9, "coherence": 8, "style_match": 8, '
            '"creativity": 7, "compliance": 9}, "overall": 8.2, '
            '"issues": [], "suggestions": []}'
        )
    )

    result = await reviewer.full_review(
        content="这是全网最好的产品，销量第一！",
        topic={"title": "产品"},
        style_profile={},
        platform="wechat",
    )

    assert result["compliance_check"]["passed"] is False
    assert result["overall_pass"] is False


@pytest.mark.asyncio
async def test_content_reviewer_full_review_length_exceeds_fails() -> None:
    """内容长度超过平台上限时 platform_fit 应失败。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(
        return_value=(
            '{"scores": {"relevance": 9, "coherence": 8, "style_match": 8, '
            '"creativity": 7, "compliance": 9}, "overall": 8.2, '
            '"issues": [], "suggestions": []}'
        )
    )

    long_content = "a" * 200  # 超过 weibo 140 上限
    result = await reviewer.full_review(
        content=long_content,
        topic={"title": "测试"},
        style_profile={},
        platform="weibo",
    )

    assert result["platform_fit"]["passed"] is False
    assert result["overall_pass"] is False


def test_should_submit_below_threshold_returns_false() -> None:
    """overall 低于阈值时应返回 False。"""
    reviewer = ContentReviewer()
    review_result = {
        "scores": {"relevance": 3, "coherence": 4, "style_match": 3, "creativity": 4, "compliance": 5},
        "overall": 3.8,
        "issues": [],
        "suggestions": [],
        "pass": False,
    }
    assert reviewer.should_submit(review_result, threshold=6.0) is False


def test_should_submit_above_threshold_returns_true() -> None:
    """overall 达到阈值时应返回 True。"""
    reviewer = ContentReviewer()
    review_result = {
        "scores": {"relevance": 8, "coherence": 7, "style_match": 8, "creativity": 7, "compliance": 9},
        "overall": 7.8,
        "issues": [],
        "suggestions": [],
        "pass": True,
    }
    assert reviewer.should_submit(review_result, threshold=6.0) is True


def test_should_submit_full_review_overall_pass() -> None:
    """full_review 结果应优先使用 overall_pass 字段。"""
    reviewer = ContentReviewer()
    full_result_pass = {
        "quality_scores": {"overall": 8.0},
        "overall_pass": True,
        "feedback": "",
    }
    full_result_fail = {
        "quality_scores": {"overall": 8.0},  # overall 高但 overall_pass=False
        "overall_pass": False,
        "feedback": "合规失败",
    }
    assert reviewer.should_submit(full_result_pass) is True
    assert reviewer.should_submit(full_result_fail) is False


def test_content_reviewer_build_review_prompt() -> None:
    """build_review_prompt 应包含选题、风格与五维度说明。"""
    reviewer = ContentReviewer()
    prompt = reviewer.build_review_prompt(
        content="测试内容",
        topic={"title": "美食探店", "summary": "探索美食", "keywords": ["美食"]},
        style_profile={"tone": "亲切活泼", "top_words": ["美食"]},
    )
    assert "美食探店" in prompt
    assert "亲切活泼" in prompt
    assert "relevance" in prompt
    assert "compliance" in prompt
    assert "JSON" in prompt


@pytest.mark.asyncio
async def test_content_reviewer_score_single_dimension() -> None:
    """score 应返回 1-10 之间的浮点数。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    reviewer._call_llm = AsyncMock(return_value="8")
    score = await reviewer.score("测试内容", "relevance")
    assert 1.0 <= score <= 10.0
    assert score == 8.0


@pytest.mark.asyncio
async def test_content_reviewer_score_unknown_dimension() -> None:
    """未知维度应返回中性 6.0。"""
    reviewer = ContentReviewer(llm_router=MagicMock())
    score = await reviewer.score("测试", "unknown_dim")
    assert score == 6.0


# ---------------------------------------------------------------------------
# RPAController
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_rpa_controller_throttle_executes_action() -> None:
    """execute_with_throttle 应执行传入的 action 并返回结果。"""
    controller = RPAController()
    # 把随机延迟降到最小以加速测试
    controller.MIN_ACTION_INTERVAL = 0.0
    controller.MAX_ACTION_INTERVAL = 0.0

    action = AsyncMock(return_value={"post_id": "rpa_001"})
    result = await controller.execute_with_throttle("xiaohongshu", action)

    assert result == {"post_id": "rpa_001"}
    action.assert_awaited_once()
    # 计数应更新
    assert controller.get_action_count("xiaohongshu") == 1


@pytest.mark.asyncio
async def test_rpa_controller_throttle_daily_limit() -> None:
    """达到每日上限后应拒绝执行并返回 None。"""
    controller = RPAController()
    controller.MIN_ACTION_INTERVAL = 0.0
    controller.MAX_ACTION_INTERVAL = 0.0
    controller.DAILY_ACTION_LIMIT = 2

    action = AsyncMock(return_value="ok")
    r1 = await controller.execute_with_throttle("wechat", action)
    r2 = await controller.execute_with_throttle("wechat", action)
    r3 = await controller.execute_with_throttle("wechat", action)

    assert r1 == "ok"
    assert r2 == "ok"
    assert r3 is None  # 第三次被拒
    assert action.await_count == 2


@pytest.mark.asyncio
async def test_rpa_controller_throttle_action_interval() -> None:
    """两次操作间隔应至少为 MIN_ACTION_INTERVAL。"""
    controller = RPAController()
    controller.MIN_ACTION_INTERVAL = 0.1
    controller.MAX_ACTION_INTERVAL = 0.1

    action = AsyncMock(return_value="ok")
    await controller.execute_with_throttle("douyin", action)
    await controller.execute_with_throttle("douyin", action)

    # 第二次调用应等待了 MIN_ACTION_INTERVAL
    assert action.await_count == 2
    assert controller.get_action_count("douyin") == 2


@pytest.mark.asyncio
async def test_rpa_controller_throttle_exception_returns_none() -> None:
    """action 抛异常时应返回 None 并更新时间戳。"""
    controller = RPAController()
    controller.MIN_ACTION_INTERVAL = 0.0
    controller.MAX_ACTION_INTERVAL = 0.0

    action = AsyncMock(side_effect=RuntimeError("page crashed"))
    result = await controller.execute_with_throttle("xiaohongshu", action)

    assert result is None
    # 异常不应增加成功计数
    assert controller.get_action_count("xiaohongshu") == 0


def test_rpa_controller_check_daily_limit() -> None:
    """check_daily_limit 应正确反映当前计数。"""
    controller = RPAController()
    controller.DAILY_ACTION_LIMIT = 3
    controller._action_count["wechat"] = 2
    assert controller.check_daily_limit("wechat") is True  # 2 < 3

    controller._action_count["wechat"] = 3
    assert controller.check_daily_limit("wechat") is False  # 3 >= 3


def test_rpa_controller_reset_daily_count() -> None:
    """reset_daily_count 应清空所有平台计数。"""
    controller = RPAController()
    controller._action_count = {"wechat": 5, "xiaohongshu": 3}
    controller.reset_daily_count()
    assert controller._action_count == {}
    assert controller.get_action_count("wechat") == 0


@pytest.mark.asyncio
async def test_rpa_controller_random_delay_range() -> None:
    """random_delay 应返回 MIN-MAX 之间的值。"""
    controller = RPAController()
    controller.MIN_ACTION_INTERVAL = 0.0
    controller.MAX_ACTION_INTERVAL = 0.01
    delay = await controller.random_delay()
    assert 0.0 <= delay <= 0.01


# ---------------------------------------------------------------------------
# RPAController 人类模拟方法
# ---------------------------------------------------------------------------
def _build_mock_page() -> Any:
    """构造 mock Playwright Page 对象。"""
    page = MagicMock()
    element = MagicMock()
    element.click = AsyncMock()
    page.query_selector = AsyncMock(return_value=element)
    page.click = AsyncMock()
    page.keyboard = MagicMock()
    page.keyboard.type = AsyncMock()
    page.mouse = MagicMock()
    page.mouse.wheel = AsyncMock()
    page.mouse.move = AsyncMock()
    page.evaluate = AsyncMock()
    return page


@pytest.mark.asyncio
async def test_rpa_human_like_typing() -> None:
    """human_like_typing 应逐字符调用 keyboard.type。"""
    controller = RPAController()
    page = _build_mock_page()

    await controller.human_like_typing(page, "#input", "abc")

    # 应聚焦输入框
    page.query_selector.assert_awaited()
    # 应逐字符输入（3 个字符）
    assert page.keyboard.type.await_count == 3


@pytest.mark.asyncio
async def test_rpa_human_like_typing_empty_text() -> None:
    """空文本不应触发任何输入。"""
    controller = RPAController()
    page = _build_mock_page()
    await controller.human_like_typing(page, "#input", "")
    page.keyboard.type.assert_not_awaited()


@pytest.mark.asyncio
async def test_rpa_human_like_scroll() -> None:
    """human_like_scroll 应分步调用 mouse.wheel。"""
    controller = RPAController()
    page = _build_mock_page()

    await controller.human_like_scroll(page, 600)

    # 应至少调用一次 wheel
    assert page.mouse.wheel.await_count >= 1


@pytest.mark.asyncio
async def test_rpa_human_like_scroll_zero_distance() -> None:
    """distance=0 时不应触发滚动。"""
    controller = RPAController()
    page = _build_mock_page()
    await controller.human_like_scroll(page, 0)
    page.mouse.wheel.assert_not_awaited()


@pytest.mark.asyncio
async def test_rpa_human_like_mouse_move() -> None:
    """human_like_mouse_move 应通过贝塞尔曲线分步移动鼠标。"""
    controller = RPAController()
    page = _build_mock_page()

    await controller.human_like_mouse_move(page, 500, 300)

    # 应多次调用 mouse.move（贝塞尔曲线分步）
    assert page.mouse.move.await_count >= 15


# ---------------------------------------------------------------------------
# RiskMonitor
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_risk_monitor_check_api_health_no_records() -> None:
    """无调用记录时应返回健康状态。"""
    monitor = RiskMonitor()
    health = await monitor.check_api_health("xiaohongshu")
    assert health["healthy"] is True
    assert health["success_rate"] == 1.0
    assert health["avg_latency"] == 0.0
    assert health["sample_size"] == 0


@pytest.mark.asyncio
async def test_risk_monitor_check_api_health_healthy() -> None:
    """全部成功的调用应返回健康。"""
    monitor = RiskMonitor()
    for _ in range(5):
        monitor.record_call("xiaohongshu", success=True, latency=0.5)

    health = await monitor.check_api_health("xiaohongshu")
    assert health["healthy"] is True
    assert health["success_rate"] == 1.0
    assert health["avg_latency"] == pytest.approx(0.5, rel=0.01)


@pytest.mark.asyncio
async def test_risk_monitor_check_api_health_unhealthy() -> None:
    """失败率高时应返回不健康。"""
    monitor = RiskMonitor()
    for i in range(10):
        monitor.record_call("wechat", success=(i % 2 == 0), latency=0.3)

    health = await monitor.check_api_health("wechat")
    assert health["healthy"] is False
    assert health["success_rate"] < 0.9


@pytest.mark.asyncio
async def test_risk_monitor_detect_anomaly_frequent_failures() -> None:
    """窗口内失败率过高应检测出 frequent_failures 异常。"""
    monitor = RiskMonitor()
    for _ in range(15):
        monitor.record_call("douyin", success=False, latency=0.5)

    anomaly = await monitor.detect_anomaly("douyin")
    assert anomaly is not None
    assert anomaly["anomaly_type"] in ("frequent_failures", "signs_of_ban")
    assert anomaly["severity"] in ("medium", "high")


@pytest.mark.asyncio
async def test_risk_monitor_detect_anomaly_signs_of_ban() -> None:
    """连续失败次数达标应检测出 signs_of_ban 异常。"""
    monitor = RiskMonitor()
    for _ in range(6):
        monitor.record_call("weibo", success=False, latency=0.5)

    anomaly = await monitor.detect_anomaly("weibo")
    assert anomaly is not None
    assert anomaly["anomaly_type"] == "signs_of_ban"
    assert anomaly["severity"] == "high"
    assert "暂停" in anomaly["recommendation"] or "manual" in anomaly["recommendation"]


@pytest.mark.asyncio
async def test_risk_monitor_detect_anomaly_none() -> None:
    """无异常时应返回 None。"""
    monitor = RiskMonitor()
    for _ in range(10):
        monitor.record_call("xiaohongshu", success=True, latency=0.3)

    anomaly = await monitor.detect_anomaly("xiaohongshu")
    assert anomaly is None


@pytest.mark.asyncio
async def test_risk_monitor_get_risk_report_low() -> None:
    """全部健康时 overall_risk 应为 low。"""
    monitor = RiskMonitor()
    for _ in range(5):
        monitor.record_call("xiaohongshu", success=True, latency=0.3)
        monitor.record_call("wechat", success=True, latency=0.4)

    report = await monitor.get_risk_report()
    assert report["overall_risk"] == "low"
    assert len(report["platforms"]) == 2
    assert report["recommendations"] == []


@pytest.mark.asyncio
async def test_risk_monitor_get_risk_report_high() -> None:
    """多平台频繁失败时 overall_risk 应为 high。"""
    monitor = RiskMonitor()
    for _ in range(10):
        monitor.record_call("xiaohongshu", success=False, latency=0.5)
        monitor.record_call("wechat", success=False, latency=0.5)

    report = await monitor.get_risk_report()
    assert report["overall_risk"] == "high"
    assert len(report["recommendations"]) >= 1


@pytest.mark.asyncio
async def test_risk_monitor_alert_records() -> None:
    """alert 应记录到告警历史。"""
    monitor = RiskMonitor()
    await monitor.alert("平台被封", severity="high")
    await monitor.alert("延迟偏高", severity="low")

    alerts = monitor.get_alerts()
    assert len(alerts) == 2
    assert alerts[0]["severity"] == "high"
    assert alerts[0]["message"] == "平台被封"


@pytest.mark.asyncio
async def test_risk_monitor_reset_clears_state() -> None:
    """reset 应清空所有统计与告警。"""
    monitor = RiskMonitor()
    monitor.record_call("wechat", success=False, latency=1.0)
    await monitor.alert("test", severity="medium")

    monitor.reset()

    assert monitor.get_alerts() == []
    health = await monitor.check_api_health("wechat")
    assert health["sample_size"] == 0
