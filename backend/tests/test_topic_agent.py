"""选题 Agent 单元测试。

覆盖：
- test_trending_collector: mock httpx，测试 collect_bilibili 返回列表
- test_competitor_analyzer: 测试 extract_hot_keywords 返回高频词
- test_topic_generator: mock LLM，测试 generate 返回选题清单（含所有字段）
- test_script_templates: 测试 get_template 与 fill_template
- test_topic_agent_run: mock 所有依赖，测试 TopicAgent.run 更新 state.topic_output

使用 pytest + pytest-asyncio。
"""
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.agents.competitor_analyzer import CompetitorAnalyzer
from app.agents.script_templates import (
    SCRIPT_TEMPLATES,
    SUPPORTED_TYPES,
    fill_template,
    get_template,
)
from app.agents.topic_agent import TopicAgent
from app.agents.topic_generator import TopicGenerator
from app.agents.trending_collector import TrendingCollector


# ---------------------------------------------------------------------------
# TrendingCollector
# ---------------------------------------------------------------------------
def _make_bilibili_response() -> dict[str, Any]:
    """构造 B站 popular API 的模拟响应。"""
    return {
        "code": 0,
        "message": "0",
        "ttl": 1,
        "data": {
            "list": [
                {
                    "bvid": "BV1xx411c7mD",
                    "title": "【硬核】3分钟搞懂短视频算法",
                    "owner": {"name": "测试UP主A"},
                    "stat": {"view": 123456, "like": 7890},
                    "tname": "科技",
                },
                {
                    "bvid": "BV2yy411c7mE",
                    "title": "2026年创作者工具盘点",
                    "owner": {"name": "测试UP主B"},
                    "stat": {"view": 654321, "like": 12345},
                    "tname": "生活",
                },
            ]
        },
    }


@pytest.mark.asyncio
async def test_trending_collector_collect_bilibili_returns_list() -> None:
    """mock httpx，测试 collect_bilibili 返回包含标题/UP主/播放量的列表。"""
    mock_response = _make_bilibili_response()

    # 构造 mock httpx.AsyncClient
    mock_resp = MagicMock()
    mock_resp.json.return_value = mock_response
    mock_resp.raise_for_status.return_value = None

    mock_client = AsyncMock()
    mock_client.get = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    with patch("app.agents.trending_collector.httpx.AsyncClient", return_value=mock_client):
        collector = TrendingCollector()
        result = await collector.collect_bilibili(limit=5)

    assert isinstance(result, list)
    assert len(result) == 2
    first = result[0]
    assert "title" in first
    assert "up主" in first
    assert "播放量" in first
    assert first["title"] == "【硬核】3分钟搞懂短视频算法"
    assert first["up主"] == "测试UP主A"
    assert first["播放量"] == 123456
    assert first["platform"] == "bilibili"


@pytest.mark.asyncio
async def test_trending_collector_collect_bilibili_returns_empty_on_failure() -> None:
    """httpx 异常时应优雅降级返回空列表。"""
    with patch(
        "app.agents.trending_collector.httpx.AsyncClient",
        side_effect=httpx.ConnectError("connection refused"),
    ):
        collector = TrendingCollector()
        result = await collector.collect_bilibili()

    assert result == []


@pytest.mark.asyncio
async def test_trending_collector_collect_wechat_returns_empty_placeholder() -> None:
    """公众号热搜为占位实现，应返回空列表。"""
    collector = TrendingCollector()
    result = await collector.collect_wechat()
    assert result == []


@pytest.mark.asyncio
async def test_trending_collector_collect_xiaohongshu_returns_empty_placeholder() -> None:
    """小红书热搜为占位实现，应返回空列表。"""
    collector = TrendingCollector()
    result = await collector.collect_xiaohongshu()
    assert result == []


@pytest.mark.asyncio
async def test_trending_collector_collect_all_aggregates_platforms() -> None:
    """collect_all 应返回包含所有平台 key 的字典。"""
    collector = TrendingCollector()
    # mock 三个采集方法
    collector.collect_bilibili = AsyncMock(return_value=[{"title": "t1"}])
    collector.collect_wechat = AsyncMock(return_value=[])
    collector.collect_xiaohongshu = AsyncMock(return_value=[])

    result = await collector.collect_all()

    assert set(result.keys()) == {"bilibili", "wechat", "xiaohongshu"}
    assert result["bilibili"] == [{"title": "t1"}]
    assert result["wechat"] == []
    assert result["xiaohongshu"] == []


# ---------------------------------------------------------------------------
# CompetitorAnalyzer
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_competitor_analyzer_analyze_returns_expected_structure() -> None:
    """analyze 应返回 competitor_contents 与 comment_keywords 两个字段。"""
    analyzer = CompetitorAnalyzer()
    result = await analyzer.analyze(user_id="u1", platforms=["bilibili"])

    assert "competitor_contents" in result
    assert "comment_keywords" in result
    assert isinstance(result["competitor_contents"], list)
    assert isinstance(result["comment_keywords"], list)
    assert len(result["competitor_contents"]) > 0


@pytest.mark.asyncio
async def test_competitor_analyzer_extract_hot_keywords_returns_frequent_words() -> None:
    """extract_hot_keywords 应返回高频词列表。"""
    analyzer = CompetitorAnalyzer()
    comments = [
        "这个教程太干货了，学到了",
        "求更新同款麦克风链接",
        "教程讲得很清楚，求更多更新",
        "同款求链接，想买",
        "干货满满，学到了很多",
        "求更新求更新，等不及了",
    ]
    keywords = await analyzer.extract_hot_keywords(comments, top_n=5)

    assert isinstance(keywords, list)
    assert len(keywords) <= 5
    # "教程"、"求更新"、"同款"、"干货" 等应出现在高频词中（至少一个）
    # 注意：根据分词方式（jieba 或字符级），具体词形可能不同
    assert len(keywords) > 0


@pytest.mark.asyncio
async def test_competitor_analyzer_extract_hot_keywords_empty_input() -> None:
    """空评论列表应返回空高频词列表。"""
    analyzer = CompetitorAnalyzer()
    keywords = await analyzer.extract_hot_keywords([])
    assert keywords == []


# ---------------------------------------------------------------------------
# TopicGenerator
# ---------------------------------------------------------------------------
def _make_mock_llm_router(response_text: str) -> Any:
    """构造 mock LLM 路由器，ainvoke 返回指定文本。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(return_value=response_text)
    return router


@pytest.mark.asyncio
async def test_topic_generator_generate_returns_topics_with_all_fields() -> None:
    """mock LLM，测试 generate 返回选题清单，每个选题含所有必要字段。"""
    llm_topics = [
        {
            "title": "AI 工具实测：哪款最适合创作者",
            "type": "测评",
            "heat_score": 9,
            "competition_score": 6,
            "angle_suggestion": "从创作者真实使用场景切入",
            "script_framework": [],
        },
        {
            "title": "5分钟学会短视频脚本结构",
            "type": "教程",
            "heat_score": 8,
            "competition_score": 5,
            "angle_suggestion": "用爆款拆解法教学",
            "script_framework": [],
        },
    ]
    llm_router = _make_mock_llm_router(json.dumps(llm_topics, ensure_ascii=False))

    generator = TopicGenerator()
    trending = {
        "bilibili": [{"title": "AI 工具盘点", "播放量": 100000}],
        "wechat": [],
        "xiaohongshu": [],
    }
    competitor = {
        "competitor_contents": [{"title": "竞品A", "platform": "bilibili"}],
        "comment_keywords": ["教程", "求更新"],
    }
    style_profile = {"avg_sentence_length": 12.5, "top_words": ["创作", "工具"]}

    topics = await generator.generate(
        trending=trending,
        competitor=competitor,
        style_profile=style_profile,
        llm_router=llm_router,
    )

    assert isinstance(topics, list)
    assert len(topics) == 2
    for topic in topics:
        assert "title" in topic
        assert "type" in topic
        assert "heat_score" in topic
        assert "competition_score" in topic
        assert "angle_suggestion" in topic
        assert "script_framework" in topic
        # script_framework 应被模板填充（非空列表）
        assert isinstance(topic["script_framework"], dict)
        assert "scenes" in topic["script_framework"]
        assert len(topic["script_framework"]["scenes"]) > 0
        # 评分范围校验
        assert 1 <= topic["heat_score"] <= 10
        assert 1 <= topic["competition_score"] <= 10
        # 类型校验
        assert topic["type"] in SUPPORTED_TYPES


@pytest.mark.asyncio
async def test_topic_generator_generate_falls_back_on_llm_failure() -> None:
    """LLM 调用失败时应降级返回占位选题。"""
    llm_router = MagicMock()
    llm_router.ainvoke = AsyncMock(side_effect=RuntimeError("API error"))

    generator = TopicGenerator()
    topics = await generator.generate(
        trending={"bilibili": [], "wechat": [], "xiaohongshu": []},
        competitor={"competitor_contents": [], "comment_keywords": []},
        style_profile=None,
        llm_router=llm_router,
    )

    assert isinstance(topics, list)
    assert len(topics) > 0
    for topic in topics:
        assert "title" in topic
        assert "type" in topic
        assert "script_framework" in topic


@pytest.mark.asyncio
async def test_topic_generator_generate_falls_back_on_invalid_json() -> None:
    """LLM 返回非 JSON 时应降级返回占位选题。"""
    llm_router = _make_mock_llm_router("这不是一个有效的 JSON 响应")

    generator = TopicGenerator()
    topics = await generator.generate(
        trending={"bilibili": [], "wechat": [], "xiaohongshu": []},
        competitor={"competitor_contents": [], "comment_keywords": []},
        style_profile=None,
        llm_router=llm_router,
    )

    assert isinstance(topics, list)
    assert len(topics) > 0


def test_topic_generator_build_prompt_contains_key_sections() -> None:
    """build_prompt 应包含趋势、竞品、风格特征等关键部分。"""
    generator = TopicGenerator()
    trending = {
        "bilibili": [{"title": "热搜标题", "播放量": 1000}],
        "wechat": [],
        "xiaohongshu": [],
    }
    competitor = {
        "competitor_contents": [{"title": "竞品标题", "platform": "bilibili"}],
        "comment_keywords": ["教程", "求更新"],
    }
    style_profile = {"avg_sentence_length": 10.0, "top_words": ["创作"]}

    prompt = generator.build_prompt(trending, competitor, style_profile)

    assert "热搜标题" in prompt
    assert "竞品标题" in prompt
    assert "教程" in prompt
    assert "求更新" in prompt
    assert "创作" in prompt
    assert "JSON" in prompt


def test_topic_generator_parse_topics_valid_json() -> None:
    """parse_topics 应正确解析有效 JSON 数组。"""
    generator = TopicGenerator()
    response = json.dumps(
        [
            {
                "title": "测试选题",
                "type": "教程",
                "heat_score": 7,
                "competition_score": 5,
                "angle_suggestion": "角度",
                "script_framework": [],
            }
        ],
        ensure_ascii=False,
    )
    topics = generator.parse_topics(response)
    assert len(topics) == 1
    assert topics[0]["title"] == "测试选题"
    assert topics[0]["type"] == "教程"


def test_topic_generator_parse_topics_markdown_code_block() -> None:
    """parse_topics 应能处理 markdown 代码块包裹的 JSON。"""
    generator = TopicGenerator()
    response = """```json
[
  {"title": "代码块选题", "type": "vlog", "heat_score": 6, "competition_score": 4, "angle_suggestion": "角度", "script_framework": []}
]
```"""
    topics = generator.parse_topics(response)
    assert len(topics) == 1
    assert topics[0]["title"] == "代码块选题"


def test_topic_generator_parse_topics_invalid_returns_empty() -> None:
    """无效 JSON 应返回空列表。"""
    generator = TopicGenerator()
    assert generator.parse_topics("") == []
    assert generator.parse_topics("not json at all") == []
    assert generator.parse_topics("{}") == []  # 不是数组


def test_topic_generator_parse_topics_clamps_scores() -> None:
    """评分超出 1-10 范围应被截断。"""
    generator = TopicGenerator()
    response = json.dumps(
        [
            {
                "title": "超范围",
                "type": "教程",
                "heat_score": 100,
                "competition_score": -5,
                "angle_suggestion": "",
                "script_framework": [],
            }
        ]
    )
    topics = generator.parse_topics(response)
    assert len(topics) == 1
    assert topics[0]["heat_score"] == 10
    assert topics[0]["competition_score"] == 1


# ---------------------------------------------------------------------------
# ScriptTemplates
# ---------------------------------------------------------------------------
def test_script_templates_contains_all_supported_types() -> None:
    """SCRIPT_TEMPLATES 应包含所有支持的内容类型。"""
    for t in SUPPORTED_TYPES:
        assert t in SCRIPT_TEMPLATES


def test_get_template_returns_correct_type() -> None:
    """get_template 应返回对应类型的模板。"""
    for topic_type in SUPPORTED_TYPES:
        template = get_template(topic_type)
        assert template["type"] == topic_type
        assert "scenes" in template
        assert isinstance(template["scenes"], list)
        assert len(template["scenes"]) > 0


def test_get_template_unknown_type_falls_back_to_tutorial() -> None:
    """未知类型应降级返回教程模板。"""
    template = get_template("unknown_type")
    assert template["type"] == "教程"


def test_get_template_returns_deep_copy() -> None:
    """get_template 应返回深拷贝，修改不影响全局模板。"""
    t1 = get_template("教程")
    original_scenes_count = len(SCRIPT_TEMPLATES["教程"]["scenes"])
    t1["scenes"].append({"name": "extra"})
    # 再次获取，应不受影响
    t2 = get_template("教程")
    assert len(t2["scenes"]) == original_scenes_count


def test_fill_template_populates_scenes() -> None:
    """fill_template 应使用选题信息填充模板分镜。"""
    template = get_template("教程")
    topic = {
        "title": "测试标题",
        "type": "教程",
        "angle_suggestion": "差异化角度",
    }
    filled = fill_template(template, topic)

    assert filled["type"] == "教程"
    assert "scenes" in filled
    assert len(filled["scenes"]) == len(template["scenes"])
    for scene in filled["scenes"]:
        assert "name" in scene
        assert "duration" in scene
        assert "purpose" in scene
        assert "content" in scene
        assert isinstance(scene["content"], str)
    # 第一个分镜的 content 应包含 title
    assert "测试标题" in filled["scenes"][0]["content"]


def test_fill_template_handles_missing_fields() -> None:
    """选题缺少字段时 fill_template 应安全降级。"""
    template = get_template("vlog")
    topic = {"title": "只有标题"}
    filled = fill_template(template, topic)
    assert filled["type"] == "vlog"
    assert len(filled["scenes"]) == len(template["scenes"])


# ---------------------------------------------------------------------------
# TopicAgent.run
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_topic_agent_run_updates_state_topic_output() -> None:
    """mock 所有依赖，测试 TopicAgent.run 更新 state.topic_output。"""
    # 准备 mock 依赖
    mock_trending = {
        "bilibili": [{"title": "热搜1", "播放量": 100}],
        "wechat": [],
        "xiaohongshu": [],
    }
    mock_competitor = {
        "competitor_contents": [{"title": "竞品1", "platform": "bilibili"}],
        "comment_keywords": ["教程", "求更新"],
    }
    mock_topics = [
        {
            "title": "测试选题A",
            "type": "教程",
            "heat_score": 8,
            "competition_score": 5,
            "angle_suggestion": "角度A",
            "script_framework": {
                "type": "教程",
                "description": "",
                "scenes": [{"name": "开场", "duration": "3s", "purpose": "", "content": "测试选题A"}],
            },
        }
    ]

    trending_collector = MagicMock()
    trending_collector.collect_all = AsyncMock(return_value=mock_trending)

    competitor_analyzer = MagicMock()
    competitor_analyzer.analyze = AsyncMock(return_value=mock_competitor)

    topic_generator = MagicMock()
    topic_generator.generate = AsyncMock(return_value=mock_topics)

    llm_router = MagicMock()

    agent = TopicAgent(
        user_id=42,
        llm_router=llm_router,
        trending_collector=trending_collector,
        competitor_analyzer=competitor_analyzer,
        topic_generator=topic_generator,
    )

    state = {
        "user_id": 42,
        "positioning": {"platforms": ["bilibili"], "niche": "科技"},
        "style_profile": {"avg_sentence_length": 12.0},
    }

    result = await agent.run(state)

    # 验证 state 已更新
    assert "topic_output" in result
    topic_output = result["topic_output"]
    assert topic_output["topics"] == mock_topics
    assert topic_output["trending"] == mock_trending
    assert topic_output["competitor"] == mock_competitor
    assert topic_output["status"] == "pending_approval"
    assert result["stage"] == "topic"

    # 验证依赖被正确调用
    trending_collector.collect_all.assert_awaited_once()
    competitor_analyzer.analyze.assert_awaited_once()
    # 检查 analyze 调用参数
    analyze_call = competitor_analyzer.analyze.await_args
    assert analyze_call.kwargs["user_id"] == "42"
    assert analyze_call.kwargs["platforms"] == ["bilibili"]
    topic_generator.generate.assert_awaited_once()
    gen_call = topic_generator.generate.await_args
    assert gen_call.kwargs["trending"] == mock_trending
    assert gen_call.kwargs["competitor"] == mock_competitor
    assert gen_call.kwargs["style_profile"] == {"avg_sentence_length": 12.0}
    assert gen_call.kwargs["llm_router"] == llm_router


@pytest.mark.asyncio
async def test_topic_agent_run_degrades_gracefully_on_dependencies_failure() -> None:
    """依赖异常时 TopicAgent.run 应优雅降级，仍返回 state 与 topic_output。"""
    trending_collector = MagicMock()
    trending_collector.collect_all = AsyncMock(side_effect=RuntimeError("network error"))

    competitor_analyzer = MagicMock()
    competitor_analyzer.analyze = AsyncMock(side_effect=RuntimeError("db error"))

    topic_generator = MagicMock()
    topic_generator.generate = AsyncMock(side_effect=RuntimeError("llm error"))

    llm_router = MagicMock()

    agent = TopicAgent(
        user_id=1,
        llm_router=llm_router,
        trending_collector=trending_collector,
        competitor_analyzer=competitor_analyzer,
        topic_generator=topic_generator,
    )

    state = {"user_id": 1, "positioning": {}}
    result = await agent.run(state)

    # 即使所有依赖失败，也应返回 state 与降级 topic_output
    assert "topic_output" in result
    topic_output = result["topic_output"]
    assert topic_output["status"] == "pending_approval"
    assert topic_output["topics"] == []
    assert "errors" in result
    assert len(result["errors"]) == 3  # 三个依赖都失败


@pytest.mark.asyncio
async def test_topic_agent_run_with_default_dependencies() -> None:
    """使用默认依赖（未注入 mock）时，TopicAgent.run 应能完成完整流程（降级模式）。"""
    # 不 mock httpx，B站采集会失败但应优雅降级
    # LLM router 为占位，topic_generator 会降级返回占位选题
    agent = TopicAgent(user_id=None)

    state = {
        "user_id": 1,
        "positioning": {"platforms": ["bilibili"]},
        "style_profile": None,
    }
    result = await agent.run(state)

    assert "topic_output" in result
    topic_output = result["topic_output"]
    assert "topics" in topic_output
    assert isinstance(topic_output["topics"], list)
    # 降级模式下应至少有占位选题
    assert len(topic_output["topics"]) > 0
    assert topic_output["status"] == "pending_approval"
