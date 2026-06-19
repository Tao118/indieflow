"""视频播放量预测引擎单元测试。

覆盖：
- 历史数据充足时预测
- 历史数据不足时降级
- 边界时间点（2h, 24h）
- 多平台独立计算
- 各修正因子计算（CTR / 互动率 / 均时长）
- 层级分级
- _get_cohort_data 分组逻辑

使用 pytest + pytest-asyncio。Mock _get_cohort_data 方法与 repository。
"""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.services.prediction_engine import (
    CONFIDENCE_HIGH_HOURS,
    CONFIDENCE_LOW_HOURS,
    CONFIDENCE_MAX,
    CONFIDENCE_MIN,
    MIN_COHORT_SIZE,
    PredictionEngine,
    TIER_BOX,
    TIER_BRONZE,
    TIER_DIAMOND,
    TIER_GOLD,
    TIER_SILVER,
)


# ---------------------------------------------------------------------------
# 辅助：构造 fake peer 数据
# ---------------------------------------------------------------------------
def _make_peer(
    video_title: str = "历史视频",
    plays_at_hour: int = 10000,
    final_plays: int = 50000,
    ctr5s: float = 35.0,
    engagement_rate: float = 5.0,
    avg_duration_sec: float = 25.0,
    at_hour: float = 2.3,
) -> dict:
    """构造单条同期参考视频数据。"""
    ratio = final_plays / plays_at_hour if plays_at_hour > 0 else 0
    return {
        "video_title": video_title,
        "plays_at_hour": plays_at_hour,
        "final_plays": final_plays,
        "ratio": ratio,
        "ctr5s": ctr5s,
        "engagement_rate": engagement_rate,
        "avg_duration_sec": avg_duration_sec,
        "at_hour": at_hour,
    }


def _make_peers(count: int, **kwargs) -> list[dict]:
    """构造多条同期参考视频数据。"""
    return [
        _make_peer(video_title=f"历史视频_{i}", **kwargs) for i in range(count)
    ]


class _FakeVideoTracking:
    """模拟 VideoTracking ORM 对象。"""

    def __init__(
        self,
        video_title: str,
        hours_since_publish: float,
        plays: int,
        ctr5s: float = 0.0,
        engagement_rate: float = 0.0,
        avg_duration_sec: float = 0.0,
    ) -> None:
        self.video_title = video_title
        self.hours_since_publish = hours_since_publish
        self.plays = plays
        self.ctr5s = ctr5s
        self.engagement_rate = engagement_rate
        self.avg_duration_sec = avg_duration_sec


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def engine() -> PredictionEngine:
    """构造 PredictionEngine 实例，session 使用 mock。"""
    session = AsyncMock()
    return PredictionEngine(session)


# ---------------------------------------------------------------------------
# 历史数据充足时预测
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_predict_with_sufficient_history(engine: PredictionEngine) -> None:
    """历史数据充足（>=3条）时应正常预测。"""
    peers = _make_peers(5, plays_at_hour=10000, final_plays=50000, ctr5s=35.0)
    # median_ratio = 50000/10000 = 5.0
    engine._get_cohort_data = AsyncMock(return_value=(5.0, peers))

    current_stats = {
        "plays": 10000,
        "ctr5s": 35.0,
        "avg_duration_sec": 25.0,
        "engagement_rate": 5.0,
    }

    result = await engine.predict(
        platform="douyin",
        video_title="测试视频",
        current_stats=current_stats,
        hours_since_publish=5.0,
    )

    assert result["predicted_final_plays"] > 0
    assert result["predicted_tier"] in (
        TIER_DIAMOND,
        TIER_GOLD,
        TIER_SILVER,
        TIER_BRONZE,
        TIER_BOX,
    )
    assert 0 < result["confidence"] <= 1
    assert result["details"]["peer_count"] == 5
    assert result["details"]["degraded"] is False
    assert result["details"]["cohort_ratio"] == 5.0
    assert result["details"]["platform"] == "douyin"


# ---------------------------------------------------------------------------
# 历史数据不足时降级
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_predict_degrades_with_insufficient_history(
    engine: PredictionEngine,
) -> None:
    """历史数据不足（<3条）时应降级使用倍率 1.0。"""
    peers = _make_peers(2, plays_at_hour=10000, final_plays=50000)
    engine._get_cohort_data = AsyncMock(return_value=(5.0, peers))

    current_stats = {
        "plays": 10000,
        "ctr5s": 35.0,
        "avg_duration_sec": 25.0,
        "engagement_rate": 5.0,
    }

    result = await engine.predict(
        platform="douyin",
        video_title="测试视频",
        current_stats=current_stats,
        hours_since_publish=5.0,
    )

    assert result["details"]["degraded"] is True
    assert result["details"]["cohort_ratio"] == 1.0
    assert result["details"]["peer_count"] == 2
    # 预测应基于降级倍率 1.0
    expected = int(
        10000
        * 1.0
        * result["details"]["ctr_modifier"]
        * result["details"]["engagement_modifier"]
        * result["details"]["duration_modifier"]
    )
    assert result["predicted_final_plays"] == expected


@pytest.mark.asyncio
async def test_predict_degrades_with_no_history(engine: PredictionEngine) -> None:
    """完全没有历史数据时应降级。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    current_stats = {
        "plays": 10000,
        "ctr5s": 35.0,
        "avg_duration_sec": 25.0,
        "engagement_rate": 5.0,
    }

    result = await engine.predict(
        platform="douyin",
        video_title="测试视频",
        current_stats=current_stats,
        hours_since_publish=5.0,
    )

    assert result["details"]["degraded"] is True
    assert result["details"]["peer_count"] == 0
    assert result["details"]["cohort_ratio"] == 1.0


@pytest.mark.asyncio
async def test_predict_handles_none_stats(engine: PredictionEngine) -> None:
    """current_stats 含 None 值时应安全处理。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    current_stats = {
        "plays": None,
        "ctr5s": None,
        "avg_duration_sec": None,
        "engagement_rate": None,
    }

    result = await engine.predict(
        platform="douyin",
        video_title="测试视频",
        current_stats=current_stats,
        hours_since_publish=5.0,
    )

    # 不应抛异常，且预测为 0
    assert result["predicted_final_plays"] == 0
    assert result["predicted_tier"] == TIER_BOX


# ---------------------------------------------------------------------------
# 边界时间点（2h, 24h）
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_confidence_below_2h(engine: PredictionEngine) -> None:
    """< 2h 时置信度应为 25%。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 1000},
        hours_since_publish=1.0,
    )

    assert result["confidence"] == CONFIDENCE_MIN


@pytest.mark.asyncio
async def test_confidence_at_2h(engine: PredictionEngine) -> None:
    """= 2h 时置信度应为 25%（线性插值起点）。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 1000},
        hours_since_publish=CONFIDENCE_LOW_HOURS,
    )

    assert result["confidence"] == CONFIDENCE_MIN


@pytest.mark.asyncio
async def test_confidence_at_24h(engine: PredictionEngine) -> None:
    """>= 24h 时置信度应为 90%。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 1000},
        hours_since_publish=CONFIDENCE_HIGH_HOURS,
    )

    assert result["confidence"] == CONFIDENCE_MAX


@pytest.mark.asyncio
async def test_confidence_above_24h(engine: PredictionEngine) -> None:
    """> 24h 时置信度应保持 90%。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 1000},
        hours_since_publish=48.0,
    )

    assert result["confidence"] == CONFIDENCE_MAX


@pytest.mark.asyncio
async def test_confidence_linear_interpolation(engine: PredictionEngine) -> None:
    """2h 到 24h 之间应线性插值。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    # 13h 是 2h 和 24h 的中点
    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 1000},
        hours_since_publish=13.0,
    )

    # 0.25 + (13-2)/(24-2) * (0.90-0.25) = 0.25 + 0.5 * 0.65 = 0.575
    assert abs(result["confidence"] - 0.575) < 0.001


def test_confidence_calculation_pure(engine: PredictionEngine) -> None:
    """直接测试置信度计算函数的各边界。"""
    assert engine._calculate_confidence(0.0) == CONFIDENCE_MIN
    assert engine._calculate_confidence(1.99) == CONFIDENCE_MIN
    assert engine._calculate_confidence(2.0) == CONFIDENCE_MIN
    assert engine._calculate_confidence(24.0) == CONFIDENCE_MAX
    assert engine._calculate_confidence(100.0) == CONFIDENCE_MAX
    # 中点
    mid = (CONFIDENCE_LOW_HOURS + CONFIDENCE_HIGH_HOURS) / 2
    expected = CONFIDENCE_MIN + 0.5 * (CONFIDENCE_MAX - CONFIDENCE_MIN)
    assert abs(engine._calculate_confidence(mid) - expected) < 0.001


# ---------------------------------------------------------------------------
# 多平台独立计算
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_cross_platform_independent_calculation(
    engine: PredictionEngine,
) -> None:
    """不同平台应独立查询历史数据，不混用。"""
    call_args: list[tuple] = []

    async def mock_get_cohort(platform, video_title, hours):
        call_args.append((platform, video_title, hours))
        if platform == "douyin":
            return (5.0, _make_peers(5, final_plays=50000))
        elif platform == "xiaohongshu":
            return (3.0, _make_peers(3, final_plays=30000))
        else:
            return (0.0, [])

    engine._get_cohort_data = mock_get_cohort

    # 抖音平台
    result_douyin = await engine.predict(
        platform="douyin",
        video_title="视频A",
        current_stats={
            "plays": 10000,
            "ctr5s": 35.0,
            "engagement_rate": 5.0,
            "avg_duration_sec": 25.0,
        },
        hours_since_publish=5.0,
    )

    # 小红书平台
    result_xhs = await engine.predict(
        platform="xiaohongshu",
        video_title="视频A",
        current_stats={
            "plays": 10000,
            "ctr5s": 35.0,
            "engagement_rate": 5.0,
            "avg_duration_sec": 25.0,
        },
        hours_since_publish=5.0,
    )

    # 验证两次调用使用了不同的平台参数
    assert call_args[0][0] == "douyin"
    assert call_args[1][0] == "xiaohongshu"

    # 验证使用了不同的倍率（跨平台不混用）
    assert result_douyin["details"]["cohort_ratio"] == 5.0
    assert result_xhs["details"]["cohort_ratio"] == 3.0
    assert result_douyin["details"]["platform"] == "douyin"
    assert result_xhs["details"]["platform"] == "xiaohongshu"


@pytest.mark.asyncio
async def test_cross_platform_bilibili_no_data(engine: PredictionEngine) -> None:
    """B站无历史数据时应降级。"""
    engine._get_cohort_data = AsyncMock(return_value=(0.0, []))

    result = await engine.predict(
        platform="bilibili",
        video_title="视频B",
        current_stats={"plays": 5000, "ctr5s": 30.0},
        hours_since_publish=10.0,
    )

    assert result["details"]["platform"] == "bilibili"
    assert result["details"]["degraded"] is True
    assert result["details"]["cohort_ratio"] == 1.0


# ---------------------------------------------------------------------------
# 各修正因子计算
# ---------------------------------------------------------------------------
def test_ctr_modifier_top_percentile(engine: PredictionEngine) -> None:
    """CTR 在前 80% 以上应获得 1.25 加成。"""
    # 当前 CTR = 50，所有 peer CTR 都更低
    mod, pctile = engine._calculate_ctr_modifier(50.0, [10.0, 20.0, 30.0, 40.0])
    assert mod == 1.25
    assert pctile == 1.0


def test_ctr_modifier_high_percentile(engine: PredictionEngine) -> None:
    """CTR 在 60%-80% 区间应获得 1.1 加成。"""
    # 3/5 = 0.6
    mod, pctile = engine._calculate_ctr_modifier(40.0, [10.0, 20.0, 30.0, 50.0, 60.0])
    assert mod == 1.1
    assert pctile == 0.6


def test_ctr_modifier_middle_percentile(engine: PredictionEngine) -> None:
    """CTR 在 40%-60% 区间应不修正（1.0）。"""
    # 2/5 = 0.4
    mod, pctile = engine._calculate_ctr_modifier(35.0, [20.0, 25.0, 50.0, 60.0, 70.0])
    assert mod == 1.0
    assert pctile == 0.4


def test_ctr_modifier_low_percentile(engine: PredictionEngine) -> None:
    """CTR 在 20%-40% 区间应打折 0.85。"""
    # 1/5 = 0.2
    mod, pctile = engine._calculate_ctr_modifier(25.0, [20.0, 50.0, 60.0, 70.0, 80.0])
    assert mod == 0.85
    assert pctile == 0.2


def test_ctr_modifier_bottom_percentile(engine: PredictionEngine) -> None:
    """CTR 在末尾（<20%）应打折 0.65。"""
    # 0/4 = 0.0
    mod, pctile = engine._calculate_ctr_modifier(5.0, [30.0, 40.0, 50.0, 60.0])
    assert mod == 0.65
    assert pctile == 0.0


def test_ctr_modifier_fallback_insufficient_peers(
    engine: PredictionEngine,
) -> None:
    """peer 不足（<2条）时应使用绝对阈值降级。"""
    mod, pctile = engine._calculate_ctr_modifier(55.0, [30.0])  # 只有 1 个 peer
    assert mod == 1.15  # >= 50
    assert pctile is None


def test_ctr_modifier_fallback_no_peers(engine: PredictionEngine) -> None:
    """无 peer 时应使用绝对阈值降级。"""
    mod, pctile = engine._calculate_ctr_modifier(15.0, [])
    assert mod == 0.5  # < 20
    assert pctile is None


def test_engagement_modifier_top_percentile(engine: PredictionEngine) -> None:
    """互动率在前 80% 以上应获得 1.25 加成。"""
    mod, pctile = engine._calculate_engagement_modifier(10.0, [1.0, 2.0, 3.0, 4.0])
    assert mod == 1.25
    assert pctile == 1.0


def test_engagement_modifier_bottom_percentile(engine: PredictionEngine) -> None:
    """互动率在末尾应打折 0.65。"""
    mod, pctile = engine._calculate_engagement_modifier(0.5, [3.0, 4.0, 5.0, 6.0])
    assert mod == 0.65
    assert pctile == 0.0


def test_engagement_modifier_middle_percentile(engine: PredictionEngine) -> None:
    """互动率在中位应不修正（1.0）。"""
    # 2/5 = 0.4
    mod, pctile = engine._calculate_engagement_modifier(
        4.0, [2.0, 3.0, 5.0, 6.0, 7.0]
    )
    assert mod == 1.0
    assert pctile == 0.4


def test_engagement_modifier_fallback(engine: PredictionEngine) -> None:
    """peer 不足时互动率使用绝对阈值。"""
    mod, pctile = engine._calculate_engagement_modifier(10.0, [3.0])
    assert mod == 1.2  # >= 8
    assert pctile is None


def test_engagement_modifier_fallback_thresholds(
    engine: PredictionEngine,
) -> None:
    """测试互动率绝对阈值各档位。"""
    assert engine._calculate_engagement_modifier(10.0, [])[0] == 1.2  # >= 8
    assert engine._calculate_engagement_modifier(6.0, [])[0] == 1.1  # >= 5
    assert engine._calculate_engagement_modifier(4.0, [])[0] == 1.0  # >= 3
    assert engine._calculate_engagement_modifier(2.0, [])[0] == 0.85  # >= 1.5
    assert engine._calculate_engagement_modifier(0.5, [])[0] == 0.7  # < 1.5


def test_duration_modifier_top_percentile(engine: PredictionEngine) -> None:
    """均时长在前 80% 以上应获得 1.2 加成。"""
    mod, pctile = engine._calculate_duration_modifier(60.0, [10.0, 20.0, 30.0, 40.0])
    assert mod == 1.2
    assert pctile == 1.0


def test_duration_modifier_bottom_percentile(engine: PredictionEngine) -> None:
    """均时长在末尾应打折 0.75。"""
    mod, pctile = engine._calculate_duration_modifier(5.0, [30.0, 40.0, 50.0, 60.0])
    assert mod == 0.75
    assert pctile == 0.0


def test_duration_modifier_middle_percentile(engine: PredictionEngine) -> None:
    """均时长在中位应不修正（1.0）。"""
    # 2/5 = 0.4
    mod, pctile = engine._calculate_duration_modifier(30.0, [10.0, 20.0, 40.0, 50.0, 60.0])
    assert mod == 1.0
    assert pctile == 0.4


def test_duration_modifier_fallback(engine: PredictionEngine) -> None:
    """peer 不足时均时长不修正（1.0）。"""
    mod, pctile = engine._calculate_duration_modifier(60.0, [30.0])
    assert mod == 1.0
    assert pctile is None


def test_duration_modifier_no_peers(engine: PredictionEngine) -> None:
    """无 peer 时均时长不修正（1.0）。"""
    mod, pctile = engine._calculate_duration_modifier(60.0, [])
    assert mod == 1.0
    assert pctile is None


# ---------------------------------------------------------------------------
# 层级分级
# ---------------------------------------------------------------------------
def test_classify_tier_diamond(engine: PredictionEngine) -> None:
    """>= 10万 应为 💎。"""
    assert engine._classify_tier(100000) == TIER_DIAMOND
    assert engine._classify_tier(200000) == TIER_DIAMOND


def test_classify_tier_gold(engine: PredictionEngine) -> None:
    """5-10万 应为 🥇。"""
    assert engine._classify_tier(50000) == TIER_GOLD
    assert engine._classify_tier(99999) == TIER_GOLD


def test_classify_tier_silver(engine: PredictionEngine) -> None:
    """2-5万 应为 🥈。"""
    assert engine._classify_tier(20000) == TIER_SILVER
    assert engine._classify_tier(49999) == TIER_SILVER


def test_classify_tier_bronze(engine: PredictionEngine) -> None:
    """1-2万 应为 🥉。"""
    assert engine._classify_tier(10000) == TIER_BRONZE
    assert engine._classify_tier(19999) == TIER_BRONZE


def test_classify_tier_box(engine: PredictionEngine) -> None:
    """<1万 应为 📦。"""
    assert engine._classify_tier(9999) == TIER_BOX
    assert engine._classify_tier(0) == TIER_BOX


# ---------------------------------------------------------------------------
# _get_cohort_data 分组逻辑
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_cohort_data_groups_by_video() -> None:
    """_get_cohort_data 应按视频标题分组并计算倍率中位数。"""
    session = AsyncMock()
    eng = PredictionEngine(session)

    # 构造 fake records: 3 个历史视频，每个 2 条记录
    records = [
        _FakeVideoTracking("视频A", 2.0, 10000, ctr5s=30, engagement_rate=4, avg_duration_sec=20),
        _FakeVideoTracking("视频A", 24.0, 50000, ctr5s=30, engagement_rate=4, avg_duration_sec=20),
        _FakeVideoTracking("视频B", 2.0, 20000, ctr5s=35, engagement_rate=5, avg_duration_sec=25),
        _FakeVideoTracking("视频B", 24.0, 80000, ctr5s=35, engagement_rate=5, avg_duration_sec=25),
        _FakeVideoTracking("视频C", 2.0, 5000, ctr5s=25, engagement_rate=3, avg_duration_sec=15),
        _FakeVideoTracking("视频C", 24.0, 30000, ctr5s=25, engagement_rate=3, avg_duration_sec=15),
        # 当前视频的记录（应被排除）
        _FakeVideoTracking("当前视频", 2.0, 15000),
    ]

    eng.tracking_repo.get_by_platform = AsyncMock(return_value=records)

    median_ratio, peers = await eng._get_cohort_data("douyin", "当前视频", 2.0)

    # 应排除当前视频
    assert len(peers) == 3
    # 倍率：A=5, B=4, C=6 → median = 5
    assert median_ratio == 5.0
    # 验证 peer 数据结构
    for p in peers:
        assert "video_title" in p
        assert "plays_at_hour" in p
        assert "final_plays" in p
        assert "ratio" in p
        assert "ctr5s" in p
        assert "engagement_rate" in p
        assert "avg_duration_sec" in p


@pytest.mark.asyncio
async def test_get_cohort_data_excludes_current_video() -> None:
    """_get_cohort_data 应排除当前视频。"""
    session = AsyncMock()
    eng = PredictionEngine(session)

    records = [
        _FakeVideoTracking("当前视频", 2.0, 10000),
        _FakeVideoTracking("当前视频", 24.0, 50000),
        _FakeVideoTracking("其他视频", 2.0, 8000),
        _FakeVideoTracking("其他视频", 24.0, 40000),
    ]

    eng.tracking_repo.get_by_platform = AsyncMock(return_value=records)

    median_ratio, peers = await eng._get_cohort_data("douyin", "当前视频", 2.0)

    # 只应包含"其他视频"
    assert len(peers) == 1
    assert peers[0]["video_title"] == "其他视频"
    assert median_ratio == 5.0  # 40000 / 8000


@pytest.mark.asyncio
async def test_get_cohort_data_tolerance_filter() -> None:
    """超出容差范围的历史视频应被排除。"""
    session = AsyncMock()
    eng = PredictionEngine(session)

    # 当前查询 hours=10.0，容差 = max(1.0, 10*0.25) = 2.5
    # 视频A 在 2.0h 有记录（距离 8h，超出容差）
    # 视频B 在 9.0h 有记录（距离 1h，在容差内）
    records = [
        _FakeVideoTracking("视频A", 2.0, 10000),
        _FakeVideoTracking("视频A", 24.0, 50000),
        _FakeVideoTracking("视频B", 9.0, 20000),
        _FakeVideoTracking("视频B", 24.0, 80000),
    ]

    eng.tracking_repo.get_by_platform = AsyncMock(return_value=records)

    median_ratio, peers = await eng._get_cohort_data("douyin", "当前视频", 10.0)

    # 只应包含视频B（视频A 的最近记录在 2.0h，距离 10h 超出容差 2.5）
    assert len(peers) == 1
    assert peers[0]["video_title"] == "视频B"
    assert median_ratio == 4.0  # 80000 / 20000


@pytest.mark.asyncio
async def test_get_cohort_data_single_record_skipped() -> None:
    """只有 1 条记录的视频应被跳过（无法计算倍率）。"""
    session = AsyncMock()
    eng = PredictionEngine(session)

    records = [
        _FakeVideoTracking("单条视频", 2.0, 10000),  # 只有 1 条，应跳过
        _FakeVideoTracking("正常视频", 2.0, 10000),
        _FakeVideoTracking("正常视频", 24.0, 50000),
    ]

    eng.tracking_repo.get_by_platform = AsyncMock(return_value=records)

    median_ratio, peers = await eng._get_cohort_data("douyin", "当前视频", 2.0)

    assert len(peers) == 1
    assert peers[0]["video_title"] == "正常视频"


@pytest.mark.asyncio
async def test_get_cohort_data_empty_database() -> None:
    """数据库无记录时应返回空列表。"""
    session = AsyncMock()
    eng = PredictionEngine(session)

    eng.tracking_repo.get_by_platform = AsyncMock(return_value=[])

    median_ratio, peers = await eng._get_cohort_data("douyin", "当前视频", 2.0)

    assert median_ratio == 0.0
    assert peers == []


# ---------------------------------------------------------------------------
# 集成：完整预测流程
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_full_prediction_flow_excellent_metrics(
    engine: PredictionEngine,
) -> None:
    """完整预测流程：充足历史数据 + 各项指标优秀。"""
    # 构造 5 条 peer，CTR/互动/均时长都低于当前视频
    peers = [
        _make_peer(plays_at_hour=10000, final_plays=40000, ctr5s=20.0, engagement_rate=2.0, avg_duration_sec=15.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=25.0, engagement_rate=3.0, avg_duration_sec=20.0),
        _make_peer(plays_at_hour=10000, final_plays=60000, ctr5s=30.0, engagement_rate=4.0, avg_duration_sec=25.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=35.0, engagement_rate=5.0, avg_duration_sec=30.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=40.0, engagement_rate=6.0, avg_duration_sec=35.0),
    ]
    # median_ratio = median([4,5,6,5,5]) = 5.0
    engine._get_cohort_data = AsyncMock(return_value=(5.0, peers))

    # 当前视频指标优秀
    current_stats = {
        "plays": 10000,
        "ctr5s": 50.0,  # 高于所有 peer
        "engagement_rate": 8.0,  # 高于所有 peer
        "avg_duration_sec": 40.0,  # 高于所有 peer
    }

    result = await engine.predict(
        platform="douyin",
        video_title="爆款视频",
        current_stats=current_stats,
        hours_since_publish=10.0,
    )

    # 验证各修正因子都是加成
    assert result["details"]["ctr_modifier"] == 1.25  # 前 100%
    assert result["details"]["engagement_modifier"] == 1.25  # 前 100%
    assert result["details"]["duration_modifier"] == 1.2  # 前 100%
    assert result["details"]["cohort_ratio"] == 5.0
    assert result["details"]["degraded"] is False

    # 预测 = 10000 * 5.0 * 1.25 * 1.25 * 1.2 = 93750
    assert result["predicted_final_plays"] == 93750
    assert result["predicted_tier"] == TIER_GOLD  # 93750 在 5-10万区间

    # 置信度：10h → 0.25 + (10-2)/22 * 0.65 ≈ 0.4864
    assert abs(result["confidence"] - 0.4864) < 0.01


@pytest.mark.asyncio
async def test_full_prediction_flow_poor_metrics(
    engine: PredictionEngine,
) -> None:
    """完整预测流程：充足历史数据 + 各项指标落后。"""
    # 构造 5 条 peer，CTR/互动/均时长都高于当前视频
    peers = [
        _make_peer(plays_at_hour=10000, final_plays=40000, ctr5s=40.0, engagement_rate=6.0, avg_duration_sec=35.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=45.0, engagement_rate=7.0, avg_duration_sec=40.0),
        _make_peer(plays_at_hour=10000, final_plays=60000, ctr5s=50.0, engagement_rate=8.0, avg_duration_sec=45.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=55.0, engagement_rate=9.0, avg_duration_sec=50.0),
        _make_peer(plays_at_hour=10000, final_plays=50000, ctr5s=60.0, engagement_rate=10.0, avg_duration_sec=55.0),
    ]
    engine._get_cohort_data = AsyncMock(return_value=(5.0, peers))

    # 当前视频指标落后
    current_stats = {
        "plays": 10000,
        "ctr5s": 10.0,  # 低于所有 peer
        "engagement_rate": 1.0,  # 低于所有 peer
        "avg_duration_sec": 5.0,  # 低于所有 peer
    }

    result = await engine.predict(
        platform="douyin",
        video_title="冷门视频",
        current_stats=current_stats,
        hours_since_publish=10.0,
    )

    # 验证各修正因子都是打折
    assert result["details"]["ctr_modifier"] == 0.65  # 末尾
    assert result["details"]["engagement_modifier"] == 0.65  # 末尾
    assert result["details"]["duration_modifier"] == 0.75  # 末尾
    assert result["details"]["cohort_ratio"] == 5.0
    assert result["details"]["degraded"] is False

    # 预测 = 10000 * 5.0 * 0.65 * 0.65 * 0.75 = 15843.75 → 15843
    assert result["predicted_final_plays"] == 15843
    assert result["predicted_tier"] == TIER_BRONZE  # 15843 在 1-2万区间


@pytest.mark.asyncio
async def test_prediction_returns_correct_structure(
    engine: PredictionEngine,
) -> None:
    """预测结果应包含所有必需字段。"""
    engine._get_cohort_data = AsyncMock(
        return_value=(3.0, _make_peers(5))
    )

    result = await engine.predict(
        platform="douyin",
        video_title="测试",
        current_stats={"plays": 10000, "ctr5s": 35.0, "engagement_rate": 5.0, "avg_duration_sec": 25.0},
        hours_since_publish=5.0,
    )

    # 验证顶层字段
    assert "predicted_final_plays" in result
    assert "predicted_tier" in result
    assert "confidence" in result
    assert "details" in result

    # 验证 details 字段
    details = result["details"]
    assert "cohort_ratio" in details
    assert "ctr_modifier" in details
    assert "engagement_modifier" in details
    assert "duration_modifier" in details
    assert "adjusted_ratio" in details
    assert "peer_count" in details
    assert "ctr_percentile" in details
    assert "engagement_percentile" in details
    assert "duration_percentile" in details
    assert "degraded" in details
    assert "platform" in details
    assert "hours_since_publish" in details
