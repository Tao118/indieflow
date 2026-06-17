"""变现 Agent 单元测试。

覆盖：
- test_brand_matcher: mock repository，测试 match 返回匹配分数
- test_cosine_similarity: 测试余弦相似度计算
- test_media_kit_generator: 测试 generate 返回指标结构
- test_pricing_advisor: 测试 advise 返回报价区间
- test_commission_tracker: mock 平台 API，测试 track
- test_monetization_agent_run: mock 所有依赖，测试 run

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.brand_matcher import BrandMatcher
from app.agents.commission_tracker import CommissionTracker
from app.agents.media_kit_generator import MediaKitGenerator
from app.agents.monetization_agent import MonetizationAgent
from app.agents.pricing_advisor import PricingAdvisor


# ----------------------------------------------------------------------
# 辅助：构造伪 FanProfile / ContentMetric / StyleProfile
# ----------------------------------------------------------------------
def _make_fan(
    interaction_score: float = 0.6,
    comment_count: int = 5,
    follow_duration_days: int = 120,
) -> SimpleNamespace:
    return SimpleNamespace(
        interaction_score=interaction_score,
        comment_count=comment_count,
        follow_duration_days=follow_duration_days,
    )


def _make_metric(
    platform: str = "wechat",
    views: int = 1000,
    likes: int = 100,
    comments: int = 20,
    shares: int = 10,
    fan_growth: int = 50,
    is_viral: bool = False,
    content_url: str = "http://example.com/c",
) -> SimpleNamespace:
    return SimpleNamespace(
        platform=platform,
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        fan_growth=fan_growth,
        is_viral=is_viral,
        content_url=content_url,
        retention_rate=0.5,
        recorded_at=None,
    )


def _make_style_profile(
    features_json: dict | None = None,
    content_count: int = 10,
) -> SimpleNamespace:
    features_json = features_json or {
        "name": "测试博主",
        "positioning": "美食",
        "tone": "亲切活泼",
    }
    return SimpleNamespace(
        features_json=features_json,
        content_count=content_count,
    )


# ----------------------------------------------------------------------
# BrandMatcher
# ----------------------------------------------------------------------
def test_cosine_similarity_identical_vectors() -> None:
    """相同向量的余弦相似度应为 1.0。"""
    matcher = BrandMatcher()
    vec = [1.0, 2.0, 3.0, 4.0]
    sim = matcher._cosine_similarity(vec, vec)
    assert sim == pytest.approx(1.0, rel=1e-6)


def test_cosine_similarity_orthogonal_vectors() -> None:
    """正交向量的余弦相似度应为 0.0。"""
    matcher = BrandMatcher()
    sim = matcher._cosine_similarity([1.0, 0.0], [0.0, 1.0])
    assert sim == pytest.approx(0.0, abs=1e-9)


def test_cosine_similarity_zero_vector() -> None:
    """零向量的余弦相似度应为 0.0。"""
    matcher = BrandMatcher()
    assert matcher._cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    assert matcher._cosine_similarity([], [1.0]) == 0.0


def test_cosine_similarity_different_lengths() -> None:
    """长度不一致时应按较短长度计算。"""
    matcher = BrandMatcher()
    sim = matcher._cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0])
    # 取前 2 维：(1,2)·(1,2)/(|(1,2)|*|(1,2)|) = 1.0
    assert sim == pytest.approx(1.0, rel=1e-6)


@pytest.mark.asyncio
async def test_brand_matcher_match_returns_sorted_results() -> None:
    """match 应返回按 match_score 降序排列的结果。"""
    repo = MagicMock()
    repo.get_by_user = AsyncMock(
        return_value=[
            _make_fan(interaction_score=0.8, follow_duration_days=180),
            _make_fan(interaction_score=0.3, follow_duration_days=30),
        ]
    )
    matcher = BrandMatcher(repository=repo)

    brand_pool = [
        {
            "brand_name": "品牌A",
            "deal_type": "sponsorship",
            "audience_profile": {
                "age_18_24": 0.3,
                "age_25_34": 0.4,
                "age_35_44": 0.2,
                "age_45_plus": 0.1,
                "male_ratio": 0.5,
                "female_ratio": 0.5,
                "high_interaction_ratio": 0.5,
                "long_term_ratio": 0.5,
            },
        },
        {
            "brand_name": "品牌B",
            "deal_type": "endorsement",
            "audience_profile": {
                "age_18_24": 0.0,
                "age_25_34": 0.0,
                "age_35_44": 0.0,
                "age_45_plus": 0.0,
                "male_ratio": 0.0,
                "female_ratio": 0.0,
                "high_interaction_ratio": 0.0,
                "long_term_ratio": 0.0,
            },
        },
    ]

    results = await matcher.match(
        user_id="00000000-0000-0000-0000-000000000001",
        brand_pool=brand_pool,
    )

    assert len(results) == 2
    assert "brand_name" in results[0]
    assert "match_score" in results[0]
    assert "audience_overlap" in results[0]
    assert "deal_type" in results[0]
    # 应按 match_score 降序
    assert results[0]["match_score"] >= results[1]["match_score"]
    # 品牌 A 与粉丝画像更匹配（粉丝画像有非零值），分数应高于品牌 B（全零）
    assert results[0]["brand_name"] == "品牌A"


@pytest.mark.asyncio
async def test_brand_matcher_get_fan_profile_no_repository() -> None:
    """repository 为空时应返回空字典。"""
    matcher = BrandMatcher(repository=None)
    profile = await matcher.get_fan_profile("00000000-0000-0000-0000-000000000001")
    assert profile == {}


@pytest.mark.asyncio
async def test_brand_matcher_get_brand_pool_returns_mock() -> None:
    """get_brand_pool 应返回模拟品牌列表。"""
    matcher = BrandMatcher()
    pool = await matcher.get_brand_pool()
    assert isinstance(pool, list)
    assert len(pool) > 0
    for brand in pool:
        assert "brand_name" in brand
        assert "audience_profile" in brand


# ----------------------------------------------------------------------
# MediaKitGenerator
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_media_kit_generator_returns_metrics_structure() -> None:
    """generate 应返回包含 blogger_profile / metrics / top_contents / fan_demographics 的字典。"""
    content_repo = MagicMock()
    content_repo.get_by_user_range = AsyncMock(
        return_value=[
            _make_metric(views=2000, likes=200, is_viral=True, fan_growth=100),
            _make_metric(views=1000, likes=50, is_viral=False, fan_growth=20),
        ]
    )
    content_repo.get_viral_contents = AsyncMock(
        return_value=[_make_metric(views=5000, likes=500, is_viral=True)]
    )
    fan_repo = MagicMock()
    fan_repo.get_by_user = AsyncMock(
        return_value=[_make_fan(interaction_score=0.7, follow_duration_days=180)]
    )
    style_repo = MagicMock()
    style_repo.get_by_user = AsyncMock(return_value=_make_style_profile())

    gen = MediaKitGenerator(
        content_repo=content_repo, fan_repo=fan_repo, style_repo=style_repo
    )
    kit = await gen.generate("00000000-0000-0000-0000-000000000001")

    assert "blogger_profile" in kit
    assert "metrics" in kit
    assert "top_contents" in kit
    assert "fan_demographics" in kit

    metrics = kit["metrics"]
    assert "follower_count" in metrics
    assert "avg_engagement_rate" in metrics
    assert "viral_count" in metrics
    assert "content_type_distribution" in metrics
    assert metrics["viral_count"] == 1
    assert metrics["follower_count"] == 120  # 100 + 20

    fan_demo = kit["fan_demographics"]
    assert "sample_count" in fan_demo
    assert fan_demo["sample_count"] == 1

    assert kit["blogger_profile"]["name"] == "测试博主"


@pytest.mark.asyncio
async def test_media_kit_generator_no_repos_returns_empty_structure() -> None:
    """未注入 repository 时应返回空结构。"""
    gen = MediaKitGenerator()
    kit = await gen.generate("00000000-0000-0000-0000-000000000001")
    assert kit["metrics"]["follower_count"] == 0
    assert kit["top_contents"] == []
    assert kit["fan_demographics"]["sample_count"] == 0


@pytest.mark.asyncio
async def test_media_kit_generator_generate_pdf_returns_bytes() -> None:
    """generate_pdf 应返回字节内容（HTML 或 PDF）。"""
    gen = MediaKitGenerator()
    kit_data = {
        "blogger_profile": {"name": "测试", "positioning": "美食", "tone": "亲切"},
        "metrics": {
            "follower_count": 1000,
            "avg_engagement_rate": 5.0,
            "viral_count": 2,
            "content_type_distribution": {"wechat": 5},
        },
        "top_contents": [
            {"title": "爆款1", "views": 5000, "likes": 500},
        ],
        "fan_demographics": {"sample_count": 100, "high_interaction_ratio": 0.4},
    }
    pdf_bytes = await gen.generate_pdf(kit_data)
    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 0


def test_media_kit_generator_format_template_contains_key_info() -> None:
    """_format_template 应包含博主画像与关键指标。"""
    gen = MediaKitGenerator()
    kit_data = {
        "blogger_profile": {"name": "小美", "positioning": "美食", "tone": "亲切"},
        "metrics": {
            "follower_count": 1000,
            "avg_engagement_rate": 5.0,
            "viral_count": 2,
            "content_type_distribution": {"wechat": 5},
        },
        "top_contents": [{"title": "爆款1", "views": 5000, "likes": 500}],
        "fan_demographics": {"sample_count": 100, "high_interaction_ratio": 0.4},
    }
    html = gen._format_template(kit_data)
    assert "小美" in html
    assert "1000" in html
    assert "爆款1" in html
    assert "Media Kit" in html


# ----------------------------------------------------------------------
# PricingAdvisor
# ----------------------------------------------------------------------
def test_pricing_advisor_calc_price_basic() -> None:
    """_calc_price 应基于粉丝量 × 互动率 × CPM 计算区间。"""
    advisor = PricingAdvisor()
    price_min, price_max = advisor._calc_price(
        follower_count=10000,
        engagement_rate=5.0,  # 5%
        category_cpm=80.0,
    )
    # base = 10000 * 0.05 * 80 / 1000 = 40
    # min = 40 * 0.8 = 32, max = 40 * 1.2 = 48
    assert price_min == 32
    assert price_max == 48
    assert price_max >= price_min


def test_pricing_advisor_calc_price_zero_followers() -> None:
    """粉丝量为 0 时应返回保底报价。"""
    advisor = PricingAdvisor()
    price_min, price_max = advisor._calc_price(
        follower_count=0,
        engagement_rate=5.0,
        category_cpm=80.0,
    )
    # base = 0 -> 兜底为 cpm = 80
    # min = 80 * 0.8 = 64, max = 80 * 1.2 = 96
    assert price_min == 64
    assert price_max == 96


@pytest.mark.asyncio
async def test_pricing_advisor_advise_returns_price_range() -> None:
    """advise 应返回 brand_name / suggested_price_min / suggested_price_max / reasoning / market_reference。"""
    content_repo = MagicMock()
    content_repo.get_by_user_range = AsyncMock(
        return_value=[
            _make_metric(views=10000, likes=500, comments=100, shares=50, fan_growth=10000),
        ]
    )
    advisor = PricingAdvisor(content_repo=content_repo)

    brand = {"brand_name": "美妆品牌A", "category": "美妆", "deal_type": "sponsorship"}
    result = await advisor.advise(
        user_id="00000000-0000-0000-0000-000000000001", brand=brand
    )

    assert result["brand_name"] == "美妆品牌A"
    assert isinstance(result["suggested_price_min"], int)
    assert isinstance(result["suggested_price_max"], int)
    assert result["suggested_price_max"] >= result["suggested_price_min"]
    assert "reasoning" in result
    assert "market_reference" in result
    assert "美妆" in result["reasoning"] or "CPM" in result["reasoning"]


def test_pricing_advisor_resolve_category_cpm() -> None:
    """_resolve_category_cpm 应正确解析品类 CPM。"""
    advisor = PricingAdvisor()
    assert advisor._resolve_category_cpm("美食") == 50.0
    assert advisor._resolve_category_cpm("美妆") == 80.0
    assert advisor._resolve_category_cpm("科技") == 70.0
    assert advisor._resolve_category_cpm("未知品类") == advisor.DEFAULT_CPM
    assert advisor._resolve_category_cpm("") == advisor.DEFAULT_CPM


@pytest.mark.asyncio
async def test_pricing_advisor_get_blogger_metrics_no_repo() -> None:
    """未注入 repository 时应返回空指标。"""
    advisor = PricingAdvisor()
    metrics = await advisor.get_blogger_metrics("00000000-0000-0000-0000-000000000001")
    assert metrics["follower_count"] == 0
    assert metrics["avg_engagement_rate"] == 0.0


# ----------------------------------------------------------------------
# CommissionTracker
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_commission_tracker_track_with_mock_client() -> None:
    """mock 平台 client，测试 track 返回佣金数据。"""
    mock_client = MagicMock()
    mock_client.fetch_commission = AsyncMock(
        return_value=[
            {
                "platform": "douyin",
                "product": "商品A",
                "gmv": 1000.0,
                "commission": 100.0,
                "orders": 10,
            }
        ]
    )
    tracker = CommissionTracker(platform_clients={"douyin": mock_client})
    results = await tracker.track(
        user_id="00000000-0000-0000-0000-000000000001", platforms=["douyin"]
    )
    assert len(results) == 1
    assert results[0]["platform"] == "douyin"
    assert results[0]["commission"] == 100.0
    mock_client.fetch_commission.assert_called_once()


@pytest.mark.asyncio
async def test_commission_tracker_track_default_mock_data() -> None:
    """未注入 client 时应返回占位模拟数据。"""
    tracker = CommissionTracker()
    results = await tracker.track(
        user_id="00000000-0000-0000-0000-000000000001", platforms=["douyin"]
    )
    assert len(results) > 0
    for item in results:
        assert "platform" in item
        assert "product" in item
        assert "gmv" in item
        assert "commission" in item
        assert "orders" in item
        assert item["platform"] == "douyin"


@pytest.mark.asyncio
async def test_commission_tracker_get_total_commission() -> None:
    """get_total_commission 应汇总周期内总佣金。"""
    # 为所有默认平台注入 mock client，仅 douyin 返回数据
    douyin_client = MagicMock()
    douyin_client.fetch_commission = AsyncMock(
        return_value=[
            {
                "platform": "douyin",
                "product": "商品A",
                "gmv": 1000.0,
                "commission": 100.0,
                "orders": 10,
            },
            {
                "platform": "douyin",
                "product": "商品B",
                "gmv": 500.0,
                "commission": 50.0,
                "orders": 5,
            },
        ]
    )
    empty_client = MagicMock()
    empty_client.fetch_commission = AsyncMock(return_value=[])
    platform_clients = {
        "douyin": douyin_client,
        "xiaohongshu": empty_client,
        "wechat": empty_client,
        "bilibili": empty_client,
        "weibo": empty_client,
    }
    tracker = CommissionTracker(platform_clients=platform_clients)
    summary = await tracker.get_total_commission(
        user_id="00000000-0000-0000-0000-000000000001", period="month"
    )
    assert summary["period"] == "month"
    assert summary["total_gmv"] == 1500.0
    assert summary["total_commission"] == 150.0
    assert summary["total_orders"] == 15
    assert "douyin" in summary["platform_breakdown"]


@pytest.mark.asyncio
async def test_commission_tracker_save_to_brand_deals() -> None:
    """save_to_brand_deals 应调用 repository.create 写入商单。"""
    repo = MagicMock()
    repo.create = AsyncMock(return_value=SimpleNamespace(id="deal-1"))
    tracker = CommissionTracker(repository=repo)
    commission_data = [
        {
            "platform": "douyin",
            "product": "商品A",
            "gmv": 1000.0,
            "commission": 100.0,
            "orders": 10,
        }
    ]
    saved = await tracker.save_to_brand_deals(
        user_id="00000000-0000-0000-0000-000000000001",
        commission_data=commission_data,
    )
    assert len(saved) == 1
    assert saved[0]["brand_name"] == "商品A"
    assert saved[0]["deal_type"] == "affiliate"
    repo.create.assert_called_once()


@pytest.mark.asyncio
async def test_commission_tracker_save_no_repository() -> None:
    """repository 为空时应跳过持久化。"""
    tracker = CommissionTracker(repository=None)
    saved = await tracker.save_to_brand_deals(
        user_id="00000000-0000-0000-0000-000000000001",
        commission_data=[{"platform": "douyin", "commission": 100.0}],
    )
    assert saved == []


# ----------------------------------------------------------------------
# MonetizationAgent.run
# ----------------------------------------------------------------------
def _build_mock_brand_matcher() -> Any:
    matcher = MagicMock()
    matcher.match = AsyncMock(
        return_value=[
            {
                "brand_name": "美妆品牌A",
                "match_score": 0.92,
                "audience_overlap": 0.92,
                "deal_type": "sponsorship",
            },
            {
                "brand_name": "科技品牌B",
                "match_score": 0.65,
                "audience_overlap": 0.65,
                "deal_type": "product_review",
            },
        ]
    )
    return matcher


def _build_mock_media_kit_generator() -> Any:
    gen = MagicMock()
    gen.generate = AsyncMock(
        return_value={
            "blogger_profile": {"name": "测试博主"},
            "metrics": {"follower_count": 10000, "avg_engagement_rate": 5.0},
            "top_contents": [],
            "fan_demographics": {"sample_count": 100},
        }
    )
    return gen


def _build_mock_pricing_advisor() -> Any:
    advisor = MagicMock()
    advisor.advise = AsyncMock(
        side_effect=lambda user_id, brand: {
            "brand_name": brand.get("brand_name", ""),
            "suggested_price_min": 1000,
            "suggested_price_max": 1500,
            "reasoning": "基于粉丝量与互动率计算",
            "market_reference": "市场参考 CPM 80 元/千次",
        }
    )
    return advisor


def _build_mock_commission_tracker() -> Any:
    tracker = MagicMock()
    tracker.track = AsyncMock(
        return_value=[
            {
                "platform": "douyin",
                "product": "商品A",
                "gmv": 1000.0,
                "commission": 100.0,
                "orders": 10,
            }
        ]
    )
    tracker.get_total_commission = AsyncMock(
        return_value={
            "total_gmv": 1000.0,
            "total_commission": 100.0,
            "total_orders": 10,
            "platform_breakdown": {"douyin": {"gmv": 1000.0, "commission": 100.0, "orders": 10}},
        }
    )
    tracker.save_to_brand_deals = AsyncMock(return_value=[])
    return tracker


@pytest.mark.asyncio
async def test_monetization_agent_run_updates_state() -> None:
    """mock 所有依赖，测试 run 更新 state.monetization_output。"""
    agent = MonetizationAgent(
        user_id=42,
        brand_matcher=_build_mock_brand_matcher(),
        media_kit_generator=_build_mock_media_kit_generator(),
        pricing_advisor=_build_mock_pricing_advisor(),
        commission_tracker=_build_mock_commission_tracker(),
    )

    state = {"user_id": "00000000-0000-0000-0000-000000000001"}
    result = await agent.run(state)  # type: ignore[arg-type]

    assert "monetization_output" in result
    monetization = result["monetization_output"]
    assert monetization["status"] in ("completed", "partial")
    assert len(monetization["brand_matches"]) == 2
    assert monetization["brand_matches"][0]["brand_name"] == "美妆品牌A"
    assert monetization["media_kit"]["blogger_profile"]["name"] == "测试博主"
    # Top-2 品牌生成报价建议
    assert len(monetization["pricing_advice"]) == 2
    assert monetization["pricing_advice"][0]["brand_name"] == "美妆品牌A"
    assert monetization["pricing_advice"][0]["suggested_price_min"] == 1000
    assert len(monetization["commission"]) == 1
    assert monetization["commission_summary"]["total_commission"] == 100.0
    assert result["stage"] == "monetization"

    # 验证各依赖被调用
    agent.brand_matcher.match.assert_called_once()
    agent.media_kit_generator.generate.assert_called_once()
    assert agent.pricing_advisor.advise.call_count == 2
    agent.commission_tracker.track.assert_called_once()
    agent.commission_tracker.get_total_commission.assert_called_once()
    agent.commission_tracker.save_to_brand_deals.assert_called_once()


@pytest.mark.asyncio
async def test_monetization_agent_run_empty_user_id() -> None:
    """user_id 为空时应返回 failed 状态。"""
    agent = MonetizationAgent(
        user_id=None,
        brand_matcher=_build_mock_brand_matcher(),
        media_kit_generator=_build_mock_media_kit_generator(),
        pricing_advisor=_build_mock_pricing_advisor(),
        commission_tracker=_build_mock_commission_tracker(),
    )
    state: dict[str, Any] = {}
    result = await agent.run(state)  # type: ignore[arg-type]
    assert result["monetization_output"]["status"] == "failed"
    assert result["monetization_output"]["brand_matches"] == []
    # 依赖不应被调用
    agent.brand_matcher.match.assert_not_called()


@pytest.mark.asyncio
async def test_monetization_agent_run_brand_matcher_failure_degrades() -> None:
    """brand_matcher 抛异常时应降级，不阻塞后续流程。"""
    matcher = MagicMock()
    matcher.match = AsyncMock(side_effect=RuntimeError("matcher down"))
    agent = MonetizationAgent(
        user_id=42,
        brand_matcher=matcher,
        media_kit_generator=_build_mock_media_kit_generator(),
        pricing_advisor=_build_mock_pricing_advisor(),
        commission_tracker=_build_mock_commission_tracker(),
    )
    state = {"user_id": "00000000-0000-0000-0000-000000000001"}
    result = await agent.run(state)  # type: ignore[arg-type]
    # brand_matcher 失败 -> brand_matches 为空 -> pricing_advice 也为空
    assert result["monetization_output"]["brand_matches"] == []
    assert result["monetization_output"]["pricing_advice"] == []
    # 但 media_kit 与 commission 仍应执行
    assert result["monetization_output"]["media_kit"]["blogger_profile"]["name"] == "测试博主"
    assert len(result["monetization_output"]["commission"]) == 1
    assert result["monetization_output"]["status"] == "partial"
    assert any("brand_matcher" in e for e in result.get("errors", []))


@pytest.mark.asyncio
async def test_monetization_agent_run_commission_tracker_failure_degrades() -> None:
    """commission_tracker.track 抛异常时应降级为空佣金。"""
    tracker = MagicMock()
    tracker.track = AsyncMock(side_effect=RuntimeError("api down"))
    tracker.get_total_commission = AsyncMock(
        return_value={"total_commission": 0.0, "total_gmv": 0.0, "total_orders": 0}
    )
    tracker.save_to_brand_deals = AsyncMock(return_value=[])
    agent = MonetizationAgent(
        user_id=42,
        brand_matcher=_build_mock_brand_matcher(),
        media_kit_generator=_build_mock_media_kit_generator(),
        pricing_advisor=_build_mock_pricing_advisor(),
        commission_tracker=tracker,
    )
    state = {"user_id": "00000000-0000-0000-0000-000000000001"}
    result = await agent.run(state)  # type: ignore[arg-type]
    assert result["monetization_output"]["commission"] == []
    assert any("commission_tracker" in e for e in result.get("errors", []))
