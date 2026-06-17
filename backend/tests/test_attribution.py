"""爆款因子归因分析器单元测试（Task 13）。

覆盖：
- test_analyze: mock LLM，测试归因分析返回因子列表
- test_analyze_fallback: LLM 失败时降级为基础归因
- test_analyze_empty_inputs: 空输入返回空归因
- test_extract_factor_value: 测试各因子值提取
- test_generate_action_plan: mock LLM，测试行动建议生成
- test_generate_action_plan_fallback: LLM 失败时降级
- test_feed_to_topic_agent: mock Redis，测试建议写入
- test_analyze_single_factor: 单因子深度分析

使用 pytest + pytest-asyncio。
"""
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.attribution_analyzer import (
    AttributionAnalyzer,
    TOPIC_SUGGESTIONS_KEY,
)


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------
def _make_mock_llm_router(response_text: str) -> MagicMock:
    """构造 mock LLM 路由器，call_llm 返回指定文本。"""
    router = MagicMock()
    router.call_llm = AsyncMock(return_value=response_text)
    return router


def _make_mock_redis() -> tuple[MagicMock, dict]:
    """构造内存 dict 模拟 redis.asyncio 客户端。"""
    store: dict[str, str] = {}

    async def _get(key: str):
        return store.get(key)

    async def _set(key: str, value: str, ttl: int = 0) -> bool:
        store[key] = value
        return True

    cache = MagicMock()
    cache._get = AsyncMock(side_effect=_get)
    cache._set = AsyncMock(side_effect=_set)
    return cache, store


def _make_viral_contents() -> list[dict]:
    """构造爆款内容列表。"""
    return [
        {
            "topic": "教程类",
            "title": "3分钟搞懂短视频算法",
            "opening": "今天分享一个硬核技巧，让你快速搞懂算法推荐机制。" * 2,
            "publish_time": "20:00",
            "bgm": "热门BGM-A",
            "thumbnail": "悬念式封面",
            "length": "3分钟",
            "tags": ["教程", "算法", "短视频"],
        }
    ]


def _make_normal_contents() -> list[dict]:
    """构造非爆款内容列表。"""
    return [
        {
            "topic": "盘点类",
            "title": "本月工具盘点",
            "opening": "今天给大家盘点一下本月用过的工具。" * 2,
            "publish_time": "10:00",
            "bgm": "无",
            "thumbnail": "平铺直叙封面",
            "length": "10分钟",
            "tags": ["盘点", "工具"],
        }
    ]


# ---------------------------------------------------------------------------
# analyze
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_analyze_returns_factors_with_llm() -> None:
    """mock LLM，测试归因分析返回因子列表。"""
    llm_response = json.dumps(
        {
            "factors": [
                {
                    "factor": "topic",
                    "viral_pattern": "教程类",
                    "normal_pattern": "盘点类",
                    "impact_score": 0.9,
                    "analysis": "教程类选题互动率显著高于盘点类",
                },
                {
                    "factor": "title",
                    "viral_pattern": "悬念式",
                    "normal_pattern": "平铺直叙",
                    "impact_score": 0.7,
                    "analysis": "悬念式标题更易引发点击",
                },
            ],
            "conclusion": "教程类选题 + 悬念式标题是爆款主因",
            "confidence": 0.85,
        },
        ensure_ascii=False,
    )
    llm_router = _make_mock_llm_router(llm_response)
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze(
        viral_contents=_make_viral_contents(),
        normal_contents=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert "factors" in result
    assert "conclusion" in result
    assert "confidence" in result
    assert len(result["factors"]) == 2
    factor0 = result["factors"][0]
    assert factor0["factor"] == "topic"
    assert factor0["viral_pattern"] == "教程类"
    assert factor0["normal_pattern"] == "盘点类"
    assert factor0["impact_score"] == pytest.approx(0.9)
    assert "教程" in factor0["analysis"]
    assert result["conclusion"] == "教程类选题 + 悬念式标题是爆款主因"
    assert result["confidence"] == pytest.approx(0.85)
    llm_router.call_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_analyze_fallback_when_llm_fails() -> None:
    """LLM 调用失败时应降级为基础归因。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(side_effect=RuntimeError("api error"))
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze(
        viral_contents=_make_viral_contents(),
        normal_contents=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert "factors" in result
    assert "conclusion" in result
    assert "confidence" in result
    # 降级归因应包含全部 8 个因子
    assert len(result["factors"]) == 8
    factor_names = [f["factor"] for f in result["factors"]]
    for expected in AttributionAnalyzer.FACTORS:
        assert expected in factor_names
    # 降级置信度较低
    assert result["confidence"] < 0.5


@pytest.mark.asyncio
async def test_analyze_fallback_when_llm_returns_invalid_json() -> None:
    """LLM 返回非 JSON 时应降级为基础归因。"""
    llm_router = _make_mock_llm_router("这不是有效的 JSON 响应")
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze(
        viral_contents=_make_viral_contents(),
        normal_contents=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert "factors" in result
    assert len(result["factors"]) == 8  # 降级返回 8 个因子


@pytest.mark.asyncio
async def test_analyze_empty_inputs_returns_empty_attribution() -> None:
    """爆款或非爆款内容为空时应返回空归因。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze(
        viral_contents=[],
        normal_contents=_make_normal_contents(),
        llm_router=MagicMock(),
    )
    assert result["factors"] == []
    assert result["confidence"] == 0.0

    result = await analyzer.analyze(
        viral_contents=_make_viral_contents(),
        normal_contents=[],
        llm_router=MagicMock(),
    )
    assert result["factors"] == []


@pytest.mark.asyncio
async def test_analyze_strips_markdown_code_block() -> None:
    """LLM 返回 markdown 代码块包裹的 JSON 时应正确解析。"""
    llm_response = """```json
{
  "factors": [
    {"factor": "topic", "viral_pattern": "教程", "normal_pattern": "盘点",
     "impact_score": 0.8, "analysis": "教程类更优"}
  ],
  "conclusion": "教程类选题是爆款主因",
  "confidence": 0.9
}
```"""
    llm_router = _make_mock_llm_router(llm_response)
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze(
        viral_contents=_make_viral_contents(),
        normal_contents=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert len(result["factors"]) == 1
    assert result["factors"][0]["factor"] == "topic"
    assert result["confidence"] == pytest.approx(0.9)


# ---------------------------------------------------------------------------
# _extract_factor_value
# ---------------------------------------------------------------------------
def test_extract_factor_value_topic() -> None:
    """测试 topic 因子值提取。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"topic": "教程类", "title": "标题"}
    assert analyzer._extract_factor_value(content, "topic") == "教程类"


def test_extract_factor_value_title() -> None:
    """测试 title 因子值提取。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"title": "3分钟搞懂算法"}
    assert analyzer._extract_factor_value(content, "title") == "3分钟搞懂算法"


def test_extract_factor_value_opening_truncates_to_100_chars() -> None:
    """opening 因子应截取前 100 字符。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    long_opening = "今天分享一个技巧。" * 20  # 远超 100 字
    content = {"opening": long_opening}
    value = analyzer._extract_factor_value(content, "opening")
    assert len(value) == 100
    assert value == long_opening[:100]


def test_extract_factor_value_publish_time() -> None:
    """测试 publish_time 因子值提取。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"publish_time": "20:00"}
    assert analyzer._extract_factor_value(content, "publish_time") == "20:00"


def test_extract_factor_value_bgm() -> None:
    """测试 bgm 因子值提取。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"bgm": "热门BGM"}
    assert analyzer._extract_factor_value(content, "bgm") == "热门BGM"


def test_extract_factor_value_thumbnail() -> None:
    """测试 thumbnail 因子值提取（支持 cover 别名）。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"cover": "悬念式封面"}
    assert analyzer._extract_factor_value(content, "thumbnail") == "悬念式封面"


def test_extract_factor_value_length() -> None:
    """测试 length 因子值提取（支持 duration 别名）。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"duration": "3分钟"}
    assert analyzer._extract_factor_value(content, "length") == "3分钟"


def test_extract_factor_value_tags_joins_list() -> None:
    """tags 因子为列表时应使用顿号连接。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"tags": ["教程", "算法", "短视频"]}
    value = analyzer._extract_factor_value(content, "tags")
    assert value == "教程、算法、短视频"


def test_extract_factor_value_missing_returns_empty() -> None:
    """缺失字段应返回空字符串。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {"title": "只有标题"}
    assert analyzer._extract_factor_value(content, "topic") == ""
    assert analyzer._extract_factor_value(content, "bgm") == ""


def test_extract_factor_value_non_dict_returns_empty() -> None:
    """非字典内容应返回空字符串。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    assert analyzer._extract_factor_value(None, "topic") == ""  # type: ignore[arg-type]
    assert analyzer._extract_factor_value("字符串", "topic") == ""  # type: ignore[arg-type]


def test_extract_factor_value_chinese_keys() -> None:
    """应支持中文键名（选题/标题/开头/发布时间/配乐/封面/时长/标签）。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    content = {
        "选题": "教程类",
        "标题": "标题A",
        "开头": "开头内容",
        "发布时间": "20:00",
        "配乐": "BGM",
        "封面": "封面A",
        "时长": "3分钟",
        "标签": ["标签1", "标签2"],
    }
    assert analyzer._extract_factor_value(content, "topic") == "教程类"
    assert analyzer._extract_factor_value(content, "title") == "标题A"
    assert analyzer._extract_factor_value(content, "opening") == "开头内容"
    assert analyzer._extract_factor_value(content, "publish_time") == "20:00"
    assert analyzer._extract_factor_value(content, "bgm") == "BGM"
    assert analyzer._extract_factor_value(content, "thumbnail") == "封面A"
    assert analyzer._extract_factor_value(content, "length") == "3分钟"
    assert analyzer._extract_factor_value(content, "tags") == "标签1、标签2"


# ---------------------------------------------------------------------------
# generate_action_plan
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_generate_action_plan_with_llm() -> None:
    """mock LLM，测试行动建议生成。"""
    llm_response = json.dumps(
        [
            {
                "action": "多做教程类选题",
                "reason": "教程类互动率比盘点类高 40%",
                "expected_impact": "high",
            },
            {
                "action": "少做盘点类选题",
                "reason": "盘点类互动率偏低",
                "expected_impact": "medium",
            },
            {
                "action": "多用悬念式标题",
                "reason": "悬念式标题点击率更高",
                "expected_impact": "high",
            },
        ],
        ensure_ascii=False,
    )
    llm_router = _make_mock_llm_router(llm_response)
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    attribution = {
        "factors": [
            {
                "factor": "topic",
                "viral_pattern": "教程类",
                "normal_pattern": "盘点类",
                "impact_score": 0.9,
                "analysis": "教程类选题互动率显著更高",
            }
        ],
        "conclusion": "教程类选题是爆款主因",
        "confidence": 0.85,
    }
    plan = await analyzer.generate_action_plan(attribution, llm_router)

    assert len(plan) == 3
    assert plan[0]["action"] == "多做教程类选题"
    assert plan[0]["expected_impact"] == "high"
    assert "教程" in plan[0]["reason"]
    assert plan[1]["action"] == "少做盘点类选题"
    assert plan[1]["expected_impact"] == "medium"
    llm_router.call_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_generate_action_plan_fallback_when_llm_fails() -> None:
    """LLM 失败时应降级为基础建议。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(side_effect=RuntimeError("api error"))
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    attribution = {
        "factors": [
            {
                "factor": "topic",
                "viral_pattern": "教程类",
                "normal_pattern": "盘点类",
                "impact_score": 0.9,
                "analysis": "教程类选题互动率显著更高",
            }
        ],
        "conclusion": "教程类选题是爆款主因",
        "confidence": 0.85,
    }
    plan = await analyzer.generate_action_plan(attribution, llm_router)

    # 降级应生成"多做X"和"少做Y"建议
    assert len(plan) >= 1
    actions = [p["action"] for p in plan]
    assert any("教程" in a for a in actions)
    for item in plan:
        assert "action" in item
        assert "reason" in item
        assert item["expected_impact"] in ("high", "medium", "low")


@pytest.mark.asyncio
async def test_generate_action_plan_empty_attribution() -> None:
    """空归因应返回空建议列表。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    plan = await analyzer.generate_action_plan({}, MagicMock())
    assert plan == []


@pytest.mark.asyncio
async def test_generate_action_plan_clamps_invalid_impact() -> None:
    """LLM 返回无效 expected_impact 时应规范化为 medium。"""
    llm_response = json.dumps(
        [
            {
                "action": "建议A",
                "reason": "原因",
                "expected_impact": "invalid_value",
            }
        ],
        ensure_ascii=False,
    )
    llm_router = _make_mock_llm_router(llm_response)
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    attribution = {
        "factors": [
            {
                "factor": "topic",
                "viral_pattern": "X",
                "normal_pattern": "Y",
                "impact_score": 0.8,
                "analysis": "...",
            }
        ],
        "conclusion": "...",
        "confidence": 0.8,
    }
    plan = await analyzer.generate_action_plan(attribution, llm_router)
    assert len(plan) == 1
    assert plan[0]["expected_impact"] == "medium"


# ---------------------------------------------------------------------------
# feed_to_topic_agent
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_feed_to_topic_agent_writes_redis() -> None:
    """mock Redis，测试建议写入。"""
    redis_cache, store = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    action_plan = [
        {"action": "多做教程类选题", "reason": "...", "expected_impact": "high"},
        {"action": "少做盘点类选题", "reason": "...", "expected_impact": "medium"},
    ]
    await analyzer.feed_to_topic_agent(action_plan)

    redis_cache._set.assert_awaited_once()
    call_args = redis_cache._set.await_args.args
    assert call_args[0] == TOPIC_SUGGESTIONS_KEY
    payload = json.loads(call_args[1])
    assert payload == ["多做教程类选题", "少做盘点类选题"]
    # 也应写入 store
    assert TOPIC_SUGGESTIONS_KEY in store


@pytest.mark.asyncio
async def test_feed_to_topic_agent_skips_empty_plan() -> None:
    """空建议列表应跳过写入。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)
    await analyzer.feed_to_topic_agent([])
    redis_cache._set.assert_not_awaited()


@pytest.mark.asyncio
async def test_feed_to_topic_agent_handles_redis_failure() -> None:
    """Redis 写入失败时应优雅降级不抛异常。"""
    redis_cache = MagicMock()
    redis_cache._set = AsyncMock(side_effect=RuntimeError("redis down"))
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    action_plan = [{"action": "建议A", "reason": "...", "expected_impact": "high"}]
    # 不应抛异常
    await analyzer.feed_to_topic_agent(action_plan)
    redis_cache._set.assert_awaited_once()


# ---------------------------------------------------------------------------
# analyze_single_factor
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_analyze_single_factor_with_llm() -> None:
    """mock LLM，测试单因子深度分析。"""
    llm_response = json.dumps(
        {
            "factor": "topic",
            "viral_pattern": "教程类",
            "normal_pattern": "盘点类",
            "impact_score": 0.85,
            "analysis": "教程类选题在爆款中占比 80%，非爆款中仅占 20%",
        },
        ensure_ascii=False,
    )
    llm_router = _make_mock_llm_router(llm_response)
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze_single_factor(
        factor="topic",
        viral=_make_viral_contents(),
        normal=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert result["factor"] == "topic"
    assert result["viral_pattern"] == "教程类"
    assert result["normal_pattern"] == "盘点类"
    assert result["impact_score"] == pytest.approx(0.85)
    assert "教程" in result["analysis"]
    llm_router.call_llm.assert_awaited_once()


@pytest.mark.asyncio
async def test_analyze_single_factor_fallback_when_llm_fails() -> None:
    """LLM 失败时应降级返回基础单因子分析。"""
    llm_router = MagicMock()
    llm_router.call_llm = AsyncMock(side_effect=RuntimeError("api error"))
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze_single_factor(
        factor="title",
        viral=_make_viral_contents(),
        normal=_make_normal_contents(),
        llm_router=llm_router,
    )

    assert result["factor"] == "title"
    assert result["viral_pattern"]  # 非空
    assert result["normal_pattern"]  # 非空
    assert 0.0 <= result["impact_score"] <= 1.0
    assert "降级" in result["analysis"]


@pytest.mark.asyncio
async def test_analyze_single_factor_empty_inputs() -> None:
    """空输入应返回零值单因子分析。"""
    redis_cache, _ = _make_mock_redis()
    analyzer = AttributionAnalyzer(redis_cache=redis_cache)

    result = await analyzer.analyze_single_factor(
        factor="topic",
        viral=[],
        normal=[],
        llm_router=MagicMock(),
    )
    assert result["factor"] == "topic"
    assert result["viral_pattern"] == ""
    assert result["normal_pattern"] == ""
    assert result["impact_score"] == 0.0


# ---------------------------------------------------------------------------
# 集成：ReportGenerator 集成 AttributionAnalyzer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_report_generator_weekly_with_attribution() -> None:
    """测试 ReportGenerator.generate_weekly 集成 AttributionAnalyzer。"""
    from datetime import datetime, timedelta, timezone

    from app.agents.report_generator import ReportGenerator

    now = datetime.now(timezone.utc)
    metrics = [
        MagicMock(
            id="p1", platform="douyin", content_url="http://x",
            views=1000, likes=100, comments=20, shares=10,
            retention_rate=0.5, fan_growth=5,
            recorded_at=now - timedelta(days=1),
        )
    ]
    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=metrics)

    redis_cache, _ = _make_mock_redis()

    # mock AttributionAnalyzer
    attribution_result = {
        "factors": [
            {
                "factor": "topic",
                "viral_pattern": "教程",
                "normal_pattern": "盘点",
                "impact_score": 0.9,
                "analysis": "教程类更优",
            }
        ],
        "conclusion": "教程类是爆款主因",
        "confidence": 0.85,
    }
    action_plan = [
        {"action": "多做教程类", "reason": "...", "expected_impact": "high"}
    ]
    analyzer = MagicMock()
    analyzer.analyze = AsyncMock(return_value=attribution_result)
    analyzer.generate_action_plan = AsyncMock(return_value=action_plan)
    analyzer.feed_to_topic_agent = AsyncMock()

    generator = ReportGenerator(
        repository=repo, redis_cache=redis_cache, attribution_analyzer=analyzer
    )
    report = await generator.generate_weekly(
        user_id="u1",
        viral_contents=_make_viral_contents(),
        normal_contents=_make_normal_contents(),
        llm_router=MagicMock(),
    )

    assert report["period"] == "weekly"
    assert "attribution" in report
    assert "action_plan" in report
    assert report["attribution"] == attribution_result
    assert report["action_plan"] == action_plan
    analyzer.analyze.assert_awaited_once()
    analyzer.generate_action_plan.assert_awaited_once()
    analyzer.feed_to_topic_agent.assert_awaited_once()


@pytest.mark.asyncio
async def test_report_generator_weekly_without_attribution_inputs() -> None:
    """未提供爆款/非爆款内容时报告应包含空 attribution 与 action_plan。"""
    from app.agents.report_generator import ReportGenerator

    repo = MagicMock()
    repo.get_by_user_range = AsyncMock(return_value=[])
    redis_cache, _ = _make_mock_redis()
    analyzer = MagicMock()
    analyzer.analyze = AsyncMock()
    analyzer.generate_action_plan = AsyncMock()
    analyzer.feed_to_topic_agent = AsyncMock()

    generator = ReportGenerator(
        repository=repo, redis_cache=redis_cache, attribution_analyzer=analyzer
    )
    report = await generator.generate_weekly(user_id="u1")

    assert report["attribution"] == {}
    assert report["action_plan"] == []
    analyzer.analyze.assert_not_awaited()
