"""复盘 Agent 单元测试。

覆盖：
- test_data_collector: mock PlatformRegistry，测试 collect 返回数据
- test_viral_detector: mock repository，测试 detect 识别爆款（构造超 2σ 的数据）
- test_engagement_rate: 测试 _calc_engagement_rate 计算正确
- test_report_generator: mock LLM，测试 generate_weekly 返回报告结构
- test_attribution: mock LLM，测试 generate_attribution 返回归因
- test_review_agent_run: mock 所有依赖，测试 run 更新 state.review_output

使用 pytest + pytest-asyncio。
"""
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.data_collector import DataCollector
from app.agents.report_generator import ReportGenerator
from app.agents.review_agent import ReviewAgent
from app.agents.viral_detector import ViralDetector
from app.platforms.registry import PlatformRegistry


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _make_metric_model(
    post_id: str = "p1",
    platform: str = "douyin",
    views: int = 1000,
    likes: int = 100,
    comments: int = 20,
    shares: int = 10,
    retention_rate: float = 0.5,
    fan_growth: int = 5,
    recorded_at: datetime | None = None,
):
    """构造一个模拟的 ORM ContentMetric 对象。"""
    m = MagicMock()
    m.id = post_id
    m.platform = platform
    m.content_url = f"https://example.com/{post_id}"
    m.views = views
    m.likes = likes
    m.comments = comments
    m.shares = shares
    m.retention_rate = retention_rate
    m.fan_growth = fan_growth
    m.recorded_at = recorded_at or datetime.now(timezone.utc)
    return m


def _make_mock_adapter(platform: str, post_status: dict):
    """构造一个 mock 平台适配器。"""
    adapter = MagicMock()
    adapter.platform_name = platform
    adapter.get_post_status = AsyncMock(return_value=post_status)
    return adapter


# ---------------------------------------------------------------------------
# DataCollector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_data_collector_collect_returns_metrics() -> None:
    """mock PlatformRegistry，测试 collect 返回数据。"""
    PlatformRegistry.clear()
    adapter = _make_mock_adapter(
        "douyin",
        {
            "platform": "douyin",
            "post_id": "p1",
            "status": "ok",
            "raw": {
                "views": 1000,
                "likes": 100,
                "comments": 20,
                "shares": 10,
                "retention_rate": 0.6,
                "fan_growth": 5,
            },
        },
    )
    PlatformRegistry.register("douyin", adapter)

    collector = DataCollector(repository=None, registry=PlatformRegistry)
    results = await collector.collect(
        user_id="u1",
        platforms=["douyin"],
        post_ids={"douyin": ["p1"]},
    )

    assert len(results) == 1
    metric = results[0]
    assert metric["platform"] == "douyin"
    assert metric["post_id"] == "p1"
    assert metric["views"] == 1000
    assert metric["likes"] == 100
    assert metric["comments"] == 20
    assert metric["shares"] == 10
    assert metric["retention_rate"] == pytest.approx(0.6)
    assert metric["fan_growth"] == 5
    assert isinstance(metric["recorded_at"], datetime)

    PlatformRegistry.clear()


@pytest.mark.asyncio
async def test_data_collector_collect_skips_unregistered_platform() -> None:
    """未注册的平台应被跳过。"""
    PlatformRegistry.clear()
    collector = DataCollector(repository=None, registry=PlatformRegistry)
    results = await collector.collect(
        user_id="u1",
        platforms=["unknown_platform"],
        post_ids={"unknown_platform": ["p1"]},
    )
    assert results == []
    PlatformRegistry.clear()


@pytest.mark.asyncio
async def test_data_collector_save_metrics_calls_repository() -> None:
    """save_metrics 应调用 repository.create。"""
    repo = MagicMock()
    repo.create = AsyncMock()
    collector = DataCollector(repository=repo, registry=PlatformRegistry)
    metrics = {
        "platform": "douyin",
        "content_url": "https://example.com/p1",
        "views": 100,
        "likes": 10,
        "comments": 2,
        "shares": 1,
        "retention_rate": 0.5,
        "fan_growth": 3,
        "is_viral": False,
        "recorded_at": datetime.now(timezone.utc),
    }
    await collector.save_metrics(task_id="t1", metrics=metrics)
    repo.create.assert_awaited_once()
    call_kwargs = repo.create.await_args.kwargs
    assert call_kwargs["platform"] == "douyin"
    assert call_kwargs["views"] == 100


# ---------------------------------------------------------------------------
# ViralDetector
# ---------------------------------------------------------------------------
def test_engagement_rate_calculation() -> None:
    """测试 _calc_engagement_rate 计算正确。"""
    detector = ViralDetector(repository=None)

    # (likes + comments + shares) / views
    rate = detector._calc_engagement_rate(
        {"views": 1000, "likes": 100, "comments": 50, "shares": 25}
    )
    assert rate == pytest.approx((100 + 50 + 25) / 1000)

    # views 为 0 时返回 0.0
    assert detector._calc_engagement_rate({"views": 0, "likes": 10}) == 0.0

    # 缺失字段视为 0
    rate2 = detector._calc_engagement_rate({"views": 100, "likes": 10})
    assert rate2 == pytest.approx(10 / 100)


def test_calc_stats_returns_mean_and_stdev() -> None:
    """测试 _calc_stats 计算均值与标准差。"""
    detector = ViralDetector(repository=None)

    rates = [0.1, 0.2, 0.3, 0.4, 0.5]
    mean, stdev = detector._calc_stats(rates)
    assert mean == pytest.approx(0.3)
    assert stdev > 0

    # 单个样本：stdev 为 0
    mean1, stdev1 = detector._calc_stats([0.5])
    assert mean1 == pytest.approx(0.5)
    assert stdev1 == 0.0

    # 空列表
    mean0, stdev0 = detector._calc_stats([])
    assert mean0 == 0.0
    assert stdev0 == 0.0


@pytest.mark.asyncio
async def test_viral_detector_identifies_viral_content() -> None:
    """mock repository，构造超 2σ 的数据测试 detect 识别爆款。"""
    # 历史数据：互动率约 0.08~0.12，均值约 0.095，标准差很小
    historical = [
        _make_metric_model(
            post_id=f"h{i}",
            views=1000,
            likes=70 + i * 2,
            comments=8 + i,
            shares=4,
        )
        for i in range(10)
    ]
    # 近期数据：一条互动率超高的爆款（互动率 0.5 远超均值 + 2σ）
    recent = [
        _make_metric_model(
            post_id="viral1", views=1000, likes=400, comments=80, shares=20
        ),
        _make_metric_model(
            post_id="normal1", views=1000, likes=80, comments=10, shares=5
        ),
    ]

    repo = MagicMock()
    # get_by_user_range 第一次返回历史，第二次返回近期
    repo.get_by_user_range = AsyncMock(side_effect=[historical, recent])
    detector = ViralDetector(repository=repo)

    results = await detector.detect(user_id="u1")

    assert len(results) > 0
    viral_hits = [r for r in results if r["is_viral"]]
    assert len(viral_hits) > 0
    assert all(r["post_id"] == "viral1" for r in viral_hits)
    # 阈值 = mean + 2σ
    for hit in viral_hits:
        assert hit["engagement_rate"] > hit["threshold"]
        assert hit["window"] in {"1h", "3h", "24h"}
    # normal1 不应被标记为爆款
    normal_hits = [r for r in results if r["post_id"] == "normal1"]
    assert all(not r["is_viral"] for r in normal_hits)


@pytest.mark.asyncio
async def test_viral_detector_no_history_returns_empty() -> None:
    """无历史数据时 detect 应返回空列表。"""
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=[])
    detector = ViralDetector(repository=repo)
    results = await detector.detect(user_id="u1")
    assert results == []


@pytest.mark.asyncio
async def test_viral_detector_notify_blogger_logs() -> None:
    """notify_blogger 应安全执行不抛异常。"""
    detector = ViralDetector(repository=None)
    await detector.notify_blogger(
        user_id="u1",
        viral_content={
            "post_id": "p1",
            "platform": "douyin",
            "window": "3h",
            "engagement_rate": 0.5,
            "threshold": 0.2,
        },
    )


# ---------------------------------------------------------------------------
# ReportGenerator
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_report_generator_weekly_returns_structure() -> None:
    """mock repository，测试 generate_weekly 返回报告结构。"""
    now = datetime.now(timezone.utc)
    metrics = [
        _make_metric_model(
            post_id="p1", views=1000, likes=100, comments=20, shares=10,
            recorded_at=now - timedelta(days=1),
        ),
        _make_metric_model(
            post_id="p2", views=2000, likes=50, comments=5, shares=2,
            recorded_at=now - timedelta(days=2),
        ),
    ]
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=metrics)

    # mock redis_cache 避免真实连接
    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)

    generator = ReportGenerator(repository=repo, redis_cache=redis_cache)
    report = await generator.generate_weekly(user_id="u1")

    assert report["period"] == "weekly"
    assert "summary" in report
    assert "top_content" in report
    assert "bottom_content" in report
    assert "insights" in report
    assert isinstance(report["insights"], list)
    assert report["summary"]["total_posts"] == 2
    assert report["summary"]["total_views"] == 3000
    # p1 互动率 (100+20+10)/1000 = 0.13 > p2 (50+5+2)/2000 = 0.0285
    assert report["top_content"]["post_id"] == "p1"
    assert report["bottom_content"]["post_id"] == "p2"


@pytest.mark.asyncio
async def test_report_generator_weekly_empty_metrics() -> None:
    """无数据时应返回空报告结构。"""
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=[])
    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)

    generator = ReportGenerator(repository=repo, redis_cache=redis_cache)
    report = await generator.generate_weekly(user_id="u1")

    assert report["period"] == "weekly"
    assert report["summary"]["total_posts"] == 0
    assert report["top_content"] == {}
    assert "本期无数据" in report["insights"]


@pytest.mark.asyncio
async def test_report_generator_monthly_returns_structure() -> None:
    """测试 generate_monthly 返回月报结构。"""
    now = datetime.now(timezone.utc)
    metrics = [
        _make_metric_model(
            post_id="m1", views=5000, likes=500, comments=100, shares=50,
            recorded_at=now - timedelta(days=10),
        ),
    ]
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=metrics)
    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)

    generator = ReportGenerator(repository=repo, redis_cache=redis_cache)
    report = await generator.generate_monthly(user_id="u1")

    assert report["period"] == "monthly"
    assert report["summary"]["total_posts"] == 1
    assert report["summary"]["total_views"] == 5000


# ---------------------------------------------------------------------------
# 归因分析
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_attribution_with_llm_returns_factors() -> None:
    """mock LLM，测试 generate_attribution 返回归因。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(
        return_value=json.dumps(
            {
                "factors": [
                    {
                        "factor": "选题",
                        "viral": "教程类",
                        "normal": "测评类",
                        "impact": "high",
                    },
                    {
                        "factor": "标题",
                        "viral": "悬念式",
                        "normal": "平铺直叙",
                        "impact": "medium",
                    },
                ],
                "conclusion": "教程类选题 + 悬念式标题是爆款主因",
            },
            ensure_ascii=False,
        )
    )

    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)
    generator = ReportGenerator(repository=None, redis_cache=redis_cache)

    viral = {"post_id": "v1", "topic": "教程", "title": "悬念式"}
    normal = {"post_id": "n1", "topic": "测评", "title": "平铺直叙"}

    result = await generator.generate_attribution(viral, normal, llm_router)

    assert "factors" in result
    assert "conclusion" in result
    assert len(result["factors"]) == 2
    assert result["factors"][0]["factor"] == "选题"
    assert result["factors"][0]["impact"] == "high"
    llm_router.call_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_attribution_fallback_when_llm_fails() -> None:
    """LLM 调用失败时应优雅降级返回基础归因。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(side_effect=RuntimeError("api error"))

    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)
    generator = ReportGenerator(repository=None, redis_cache=redis_cache)

    result = await generator.generate_attribution(
        viral_content={"post_id": "v1", "topic": "教程"},
        normal_content={"post_id": "n1", "topic": "测评"},
        llm_router=llm_router,
    )

    assert "factors" in result
    assert len(result["factors"]) == 5  # 五个维度
    factor_names = [f["factor"] for f in result["factors"]]
    assert "选题" in factor_names
    assert "标题" in factor_names
    assert "开头" in factor_names
    assert "发布时间" in factor_names
    assert "配乐" in factor_names


@pytest.mark.asyncio
async def test_generate_suggestions_with_llm() -> None:
    """mock LLM，测试 generate_suggestions 返回建议列表。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(
        return_value=(
            "下周多做教程类选题，互动率比测评高40%\n"
            "少做平铺直叙式标题，多用悬念式\n"
            "保持晚间 20:00 发布节奏"
        )
    )

    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)
    generator = ReportGenerator(repository=None, redis_cache=redis_cache)

    attribution = {
        "factors": [
            {"factor": "选题", "viral": "教程", "normal": "测评", "impact": "high"}
        ],
        "conclusion": "教程类选题是爆款主因",
    }
    suggestions = await generator.generate_suggestions(attribution, llm_router)

    assert len(suggestions) == 3
    assert "教程" in suggestions[0]
    llm_router.call_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_feed_back_to_topic_agent_writes_redis() -> None:
    """feed_back_to_topic_agent 应写入 Redis。"""
    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(return_value=True)
    generator = ReportGenerator(repository=None, redis_cache=redis_cache)

    suggestions = ["下周多做教程类选题", "少做测评类内容"]
    await generator.feed_back_to_topic_agent(suggestions)

    redis_cache._set.assert_awaited_once()
    args = redis_cache._set.await_args.args
    assert "review:topic_suggestions" in args[0]
    payload = json.loads(args[1])
    assert payload == suggestions


# ---------------------------------------------------------------------------
# ReviewAgent.run
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_review_agent_run_updates_state() -> None:
    """mock 所有依赖，测试 run 更新 state.review_output。"""
    # mock data_collector
    collected = [
        {
            "platform": "douyin",
            "post_id": "p1",
            "views": 1000,
            "likes": 100,
            "comments": 20,
            "shares": 10,
            "retention_rate": 0.5,
            "fan_growth": 5,
            "recorded_at": datetime.now(timezone.utc),
        }
    ]
    data_collector = MagicMock()
    data_collector.collect = AsyncMock(return_value=collected)

    # mock viral_detector：返回一条爆款
    viral = [
        {
            "post_id": "p1",
            "platform": "douyin",
            "window": "3h",
            "engagement_rate": 0.5,
            "threshold": 0.2,
            "is_viral": True,
        }
    ]
    viral_detector = MagicMock()
    viral_detector.detect = AsyncMock(return_value=viral)

    # mock report_generator
    report = {
        "period": "weekly",
        "summary": {"total_posts": 1, "total_views": 1000},
        "top_content": {"post_id": "p1"},
        "bottom_content": {},
        "insights": ["本期共发布 1 条内容"],
    }
    attribution = {
        "factors": [
            {"factor": "选题", "viral": "教程", "normal": "测评", "impact": "high"}
        ],
        "conclusion": "教程类选题是爆款主因",
    }
    suggestions = ["下周多做教程类选题"]

    report_generator = MagicMock()
    report_generator.generate_weekly = AsyncMock(return_value=report)
    report_generator.generate_attribution = AsyncMock(return_value=attribution)
    report_generator.generate_suggestions = AsyncMock(return_value=suggestions)
    report_generator.feed_back_to_topic_agent = AsyncMock()

    agent = ReviewAgent(
        user_id=1,
        data_collector=data_collector,
        viral_detector=viral_detector,
        report_generator=report_generator,
        platforms=["douyin"],
    )

    state = {"user_id": 1, "workflow_id": "wf-1"}
    result = await agent.run(state)

    # 验证 review_output 已更新
    assert "review_output" in result
    review = result["review_output"]
    assert review["user_id"] == "1"
    assert review["collected_metrics"] == collected
    assert review["viral_contents"] == viral
    assert review["report"] == report
    assert review["attribution"] == attribution
    assert review["suggestions"] == suggestions
    assert result["stage"] == "review"

    # 验证各依赖被调用
    data_collector.collect.assert_awaited_once()
    viral_detector.detect.assert_awaited_once()
    report_generator.generate_weekly.assert_awaited_once()
    report_generator.generate_attribution.assert_awaited_once()
    report_generator.generate_suggestions.assert_awaited_once()
    report_generator.feed_back_to_topic_agent.assert_awaited_once()


@pytest.mark.asyncio
async def test_review_agent_run_handles_errors_gracefully() -> None:
    """依赖抛异常时应优雅降级，记录到 errors 列表。"""
    data_collector = MagicMock()
    data_collector.collect = AsyncMock(side_effect=RuntimeError("network error"))

    viral_detector = MagicMock()
    viral_detector.detect = AsyncMock(side_effect=RuntimeError("db error"))

    report_generator = MagicMock()
    report_generator.generate_weekly = AsyncMock(
        side_effect=RuntimeError("report error")
    )

    agent = ReviewAgent(
        user_id=1,
        data_collector=data_collector,
        viral_detector=viral_detector,
        report_generator=report_generator,
        platforms=["douyin"],
    )

    state = {"user_id": 1}
    result = await agent.run(state)

    assert "review_output" in result
    review = result["review_output"]
    assert review["collected_metrics"] == []
    assert review["viral_contents"] == []
    assert review["report"] == {}
    assert review["suggestions"] == []
    assert len(result["errors"]) == 3
    assert result["stage"] == "review"


@pytest.mark.asyncio
async def test_review_agent_run_without_viral_skips_attribution() -> None:
    """无爆款时应跳过归因与建议生成。"""
    data_collector = MagicMock()
    data_collector.collect = AsyncMock(return_value=[])

    viral_detector = MagicMock()
    viral_detector.detect = AsyncMock(return_value=[])

    report_generator = MagicMock()
    report_generator.generate_weekly = AsyncMock(
        return_value={"period": "weekly", "summary": {"total_posts": 0}}
    )
    report_generator.generate_attribution = AsyncMock()
    report_generator.generate_suggestions = AsyncMock()
    report_generator.feed_back_to_topic_agent = AsyncMock()

    agent = ReviewAgent(
        user_id=1,
        data_collector=data_collector,
        viral_detector=viral_detector,
        report_generator=report_generator,
        platforms=["douyin"],
    )

    state = {"user_id": 1}
    result = await agent.run(state)

    review = result["review_output"]
    assert review["viral_contents"] == []
    assert review["attribution"] == {}
    assert review["suggestions"] == []
    # 归因与建议不应被调用
    report_generator.generate_attribution.assert_not_awaited()
    report_generator.generate_suggestions.assert_not_awaited()
    report_generator.feed_back_to_topic_agent.assert_not_awaited()
