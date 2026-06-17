"""创作 Agent 单元测试。

覆盖：
- test_style_profiler: mock repository，测试 extract_profile 返回风格特征
- test_rag_retriever: mock Milvus + Embedding，测试 retrieve 返回历史内容
- test_platform_adapter: mock LLM，测试 adapt 返回各平台版本
- test_content_checker: 测试 check 识别敏感词
- test_creation_agent_run: mock 所有依赖，测试 CreationAgent.run 更新 state.creation_output

使用 pytest + pytest-asyncio。Mock Milvus、Embedding、LLM 调用。
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.content_checker import ContentChecker
from app.agents.creation_agent import CreationAgent
from app.agents.platform_adapter import PlatformAdapter
from app.agents.rag_retriever import RAGRetriever
from app.agents.style_profiler import StyleProfiler


# ---------------------------------------------------------------------------
# StyleProfiler
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_style_profiler_extract_profile_from_content() -> None:
    """extract_profile 应从 features_json.content 抽取风格特征并补充 tone。"""
    # 构造 mock repository，返回含原始内容的 StyleProfile
    profile_obj = MagicMock()
    profile_obj.features_json = {
        "content": "今天分享一道家常菜。\n\n做法非常简单！大家快试试。\n\n记得点赞关注哦 🔥",
        "tone": "亲切活泼",
    }
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=profile_obj)

    # mock embedding_service 的 extract_style_features（同步方法）
    embedding_service = MagicMock()
    embedding_service.extract_style_features = MagicMock(
        return_value={
            "avg_sentence_length": 12.5,
            "top_words": ["家常菜", "分享", "做法"],
            "emojis": ["🔥"],
            "paragraph_count": 3,
            "avg_paragraph_length": 15.0,
        }
    )

    profiler = StyleProfiler(repository=repo, embedding_service=embedding_service)
    profile = await profiler.extract_profile("00000000-0000-0000-0000-000000000001")

    # 验证调用了 extract_style_features
    embedding_service.extract_style_features.assert_called_once()
    # 验证返回字段
    assert profile["avg_sentence_length"] == 12.5
    assert profile["paragraph_count"] == 3
    assert "tone" in profile
    assert profile["tone"] == "亲切活泼"
    assert isinstance(profile["top_words"], list)
    assert isinstance(profile["emojis"], list)


@pytest.mark.asyncio
async def test_style_profiler_extract_profile_pre_extracted_features() -> None:
    """features_json 已含特征字段时应直接复用。"""
    profile_obj = MagicMock()
    profile_obj.features_json = {
        "avg_sentence_length": 18.0,
        "top_words": ["美食", "探店"],
        "emojis": ["🍳", "🥗"],
        "paragraph_count": 2,
        "avg_paragraph_length": 30.0,
        "tone": "沉稳专业",
    }
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=profile_obj)
    embedding_service = MagicMock()
    embedding_service.extract_style_features = MagicMock(return_value={})

    profiler = StyleProfiler(repository=repo, embedding_service=embedding_service)
    profile = await profiler.extract_profile("00000000-0000-0000-0000-000000000002")

    # 不应调用 extract_style_features（已含特征）
    embedding_service.extract_style_features.assert_not_called()
    assert profile["avg_sentence_length"] == 18.0
    assert profile["tone"] == "沉稳专业"
    assert profile["emojis"] == ["🍳", "🥗"]


@pytest.mark.asyncio
async def test_style_profiler_extract_profile_no_repository_returns_default() -> None:
    """repository 为空时应返回默认画像。"""
    profiler = StyleProfiler(repository=None)
    profile = await profiler.extract_profile("00000000-0000-0000-0000-000000000003")
    assert profile["avg_sentence_length"] == 0.0
    assert profile["top_words"] == []
    assert "tone" in profile


@pytest.mark.asyncio
async def test_style_profiler_extract_profile_repo_returns_none() -> None:
    """repository 返回 None 时应返回默认画像。"""
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=None)
    profiler = StyleProfiler(repository=repo)
    profile = await profiler.extract_profile("00000000-0000-0000-0000-000000000004")
    assert profile["paragraph_count"] == 0
    assert "tone" in profile


@pytest.mark.asyncio
async def test_style_profiler_build_system_prompt() -> None:
    """build_system_prompt 应将风格特征转为含关键信息的 prompt。"""
    profiler = StyleProfiler(repository=None)
    profile = {
        "avg_sentence_length": 15.0,
        "top_words": ["美食", "探店", "家常菜"],
        "emojis": ["🍳", "🥗"],
        "paragraph_count": 3,
        "avg_paragraph_length": 40.0,
        "tone": "亲切活泼",
    }
    prompt = await profiler.build_system_prompt(profile)
    assert "亲切活泼" in prompt
    assert "15.0" in prompt
    assert "美食" in prompt
    assert "🍳" in prompt
    assert "风格" in prompt


# ---------------------------------------------------------------------------
# RAGRetriever
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_rag_retriever_retrieve_returns_historical_content() -> None:
    """retrieve 应返回 content_id/score/metadata/content 字段。"""
    # mock vector_store.search（同步方法）
    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[
            (101, 0.92, {"content": "历史爆款内容一", "title": "美食探店"}),
            (102, 0.85, {"content": "历史爆款内容二", "title": "家常菜教程"}),
            (103, 0.78, {"content": "历史爆款内容三"}),
        ]
    )
    # mock embedding_service.embed_text（异步方法）
    embedding_service = MagicMock()
    embedding_service.embed_text = AsyncMock(return_value=[0.1] * 1536)

    retriever = RAGRetriever(vector_store=vector_store, embedding_service=embedding_service)
    results = await retriever.retrieve(query="美食探店", user_id=42, top_k=3)

    assert len(results) == 3
    assert results[0]["content_id"] == 101
    assert results[0]["score"] == pytest.approx(0.92)
    assert results[0]["content"] == "历史爆款内容一"
    assert isinstance(results[0]["metadata"], dict)
    # 验证调用了 embed_text 与 search
    embedding_service.embed_text.assert_called_once_with("美食探店")
    vector_store.search.assert_called_once()
    call_kwargs = vector_store.search.call_args.kwargs
    assert call_kwargs["user_id"] == 42
    assert call_kwargs["top_k"] == 3


@pytest.mark.asyncio
async def test_rag_retriever_retrieve_empty_query() -> None:
    """空 query 应返回空列表。"""
    retriever = RAGRetriever(vector_store=MagicMock(), embedding_service=MagicMock())
    results = await retriever.retrieve(query="", user_id=1, top_k=3)
    assert results == []


@pytest.mark.asyncio
async def test_rag_retriever_retrieve_embed_failure() -> None:
    """embed_text 失败时应优雅降级返回空列表。"""
    embedding_service = MagicMock()
    embedding_service.embed_text = AsyncMock(side_effect=RuntimeError("embed failed"))
    retriever = RAGRetriever(vector_store=MagicMock(), embedding_service=embedding_service)
    results = await retriever.retrieve(query="测试", user_id=1, top_k=3)
    assert results == []


@pytest.mark.asyncio
async def test_rag_retriever_build_context() -> None:
    """build_context 应将检索结果拼接为含参考内容标记的字符串。"""
    retriever = RAGRetriever(vector_store=MagicMock(), embedding_service=MagicMock())
    retrieved = [
        {"content_id": 1, "score": 0.9, "metadata": {}, "content": "内容一"},
        {"content_id": 2, "score": 0.8, "metadata": {}, "content": "内容二"},
    ]
    context = await retriever.build_context(retrieved)
    assert "参考内容 1" in context
    assert "内容一" in context
    assert "内容二" in context
    assert "0.90" in context


@pytest.mark.asyncio
async def test_rag_retriever_build_context_empty() -> None:
    """空检索结果应返回空字符串。"""
    retriever = RAGRetriever(vector_store=MagicMock(), embedding_service=MagicMock())
    context = await retriever.build_context([])
    assert context == ""


# ---------------------------------------------------------------------------
# PlatformAdapter
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_platform_adapter_adapt_returns_all_platforms() -> None:
    """adapt 应为每个平台返回内容。"""
    adapter = PlatformAdapter(llm_router=MagicMock())
    # mock _call_llm 返回固定内容
    adapter._call_llm = AsyncMock(side_effect=lambda router, prompt, platform: f"[{platform} 内容]")

    topic = {
        "title": "美食探店",
        "summary": "探索城市隐藏美食",
        "keywords": ["美食", "探店"],
        "angle": "本地人推荐",
    }
    platforms = ["wechat", "xiaohongshu", "bilibili"]
    results = await adapter.adapt(
        topic=topic,
        style_prompt="你是一位美食博主",
        rag_context="参考内容",
        platforms=platforms,
    )

    assert set(results.keys()) == set(platforms)
    for p in platforms:
        assert f"[{p} 内容]" in results[p]
    # 验证 _call_llm 被调用 3 次
    assert adapter._call_llm.call_count == 3


@pytest.mark.asyncio
async def test_platform_adapter_adapt_unknown_platform() -> None:
    """未知平台应返回占位内容。"""
    adapter = PlatformAdapter(llm_router=MagicMock())
    adapter._call_llm = AsyncMock(return_value="内容")
    results = await adapter.adapt(
        topic={"title": "测试"},
        style_prompt="",
        rag_context="",
        platforms=["unknown_platform"],
    )
    assert "unknown_platform" in results
    assert "不支持" in results["unknown_platform"]


def test_platform_adapter_build_platform_prompt() -> None:
    """build_platform_prompt 应包含平台配置与选题信息。"""
    adapter = PlatformAdapter()
    topic = {
        "title": "美食探店",
        "summary": "探索城市隐藏美食",
        "keywords": ["美食", "探店"],
    }
    prompt = adapter.build_platform_prompt(
        platform="xiaohongshu",
        topic=topic,
        style_prompt="你是一位美食博主",
        rag_context="参考历史内容",
    )
    assert "xiaohongshu" in prompt
    assert "1000" in prompt  # max_length
    assert "美食探店" in prompt
    assert "美食" in prompt
    assert "参考历史内容" in prompt
    assert "你是一位美食博主" in prompt


@pytest.mark.asyncio
async def test_platform_adapter_adapt_llm_failure_degrades() -> None:
    """LLM 调用失败时应降级返回占位内容。"""
    adapter = PlatformAdapter(llm_router=MagicMock())
    # _call_llm 抛异常时 adapt 应捕获并返回占位内容
    adapter._call_llm = AsyncMock(side_effect=Exception("LLM down"))
    results = await adapter.adapt(
        topic={"title": "测试"},
        style_prompt="",
        rag_context="",
        platforms=["wechat"],
    )
    assert "wechat" in results
    assert "wechat" in results["wechat"] or "失败" in results["wechat"]


def test_platform_adapter_platform_config_complete() -> None:
    """PLATFORM_CONFIG 应包含全部 6 个平台。"""
    expected = {"wechat", "xiaohongshu", "bilibili", "douyin", "weibo", "shipinhao"}
    assert set(PlatformAdapter.PLATFORM_CONFIG.keys()) == expected
    for name, config in PlatformAdapter.PLATFORM_CONFIG.items():
        assert "max_length" in config
        assert "format" in config
        assert "requirements" in config


# ---------------------------------------------------------------------------
# ContentChecker
# ---------------------------------------------------------------------------
def test_content_checker_detects_sensitive_words() -> None:
    """check 应识别广告法违禁词。"""
    checker = ContentChecker()
    result = checker.check("这是全网最好的产品，销量第一！", "wechat")
    assert result["passed"] is False
    assert "最" in result["flagged_words"] or "最好" in result["flagged_words"]
    assert "第一" in result["flagged_words"]
    assert len(result["suggestions"]) > 0


def test_content_checker_passes_clean_content() -> None:
    """check 应通过无敏感词的内容。"""
    checker = ContentChecker()
    result = checker.check("今天分享一道家常菜的做法，希望大家喜欢。", "wechat")
    assert result["passed"] is True
    assert result["flagged_words"] == []
    assert result["suggestions"] == []


def test_content_checker_platform_restrictions() -> None:
    """check 应识别平台额外限制词。"""
    checker = ContentChecker()
    result = checker.check("加微信了解更多，低价秒杀！", "douyin")
    assert result["passed"] is False
    # douyin 平台限制词
    assert "加微信" in result["flagged_words"] or "低价秒杀" in result["flagged_words"]


def test_content_checker_empty_content() -> None:
    """空内容应通过检查。"""
    checker = ContentChecker()
    result = checker.check("", "wechat")
    assert result["passed"] is True
    assert result["flagged_words"] == []


def test_content_checker_suggestions_format() -> None:
    """suggestions 应包含替换建议。"""
    checker = ContentChecker()
    result = checker.check("这是最佳产品", "wechat")
    assert len(result["suggestions"]) >= 1
    assert any("替换" in s or "合规" in s for s in result["suggestions"])


@pytest.mark.asyncio
async def test_content_checker_llm_review_degrades_on_failure() -> None:
    """LLM 审查失败时应降级为通过。"""
    checker = ContentChecker(llm_router=MagicMock())
    checker._call_llm = AsyncMock(return_value=None)
    result = await checker.llm_review("测试内容", "wechat")
    assert result["passed"] is True
    assert result["risk_level"] == "low"
    assert any("降级" in r for r in result["reasons"])


@pytest.mark.asyncio
async def test_content_checker_llm_review_parses_json() -> None:
    """llm_review 应正确解析 LLM 返回的 JSON。"""
    checker = ContentChecker(llm_router=MagicMock())
    checker._call_llm = AsyncMock(
        return_value='{"passed": false, "risk_level": "high", "reasons": ["含虚假宣传"]}'
    )
    result = await checker.llm_review("包治百病的特效药", "wechat")
    assert result["passed"] is False
    assert result["risk_level"] == "high"
    assert "含虚假宣传" in result["reasons"]


@pytest.mark.asyncio
async def test_content_checker_full_check_combines_results() -> None:
    """full_check 应结合正则与 LLM 结果。"""
    checker = ContentChecker(llm_router=MagicMock())
    # mock llm_review 通过
    checker._call_llm = AsyncMock(
        return_value='{"passed": true, "risk_level": "low", "reasons": ["无风险"]}'
    )
    result = await checker.full_check("这是最好的产品", "wechat")
    # 正则命中"最好"，passed 应为 False
    assert result["passed"] is False
    assert "最好" in result["flagged_words"]
    assert result["risk_level"] == "low"


# ---------------------------------------------------------------------------
# CreationAgent.run
# ---------------------------------------------------------------------------
def _build_mock_style_profiler() -> Any:
    """构造 mock StyleProfiler。"""
    profiler = MagicMock()
    profiler.extract_profile = AsyncMock(
        return_value={
            "avg_sentence_length": 15.0,
            "top_words": ["美食", "探店"],
            "emojis": ["🍳"],
            "paragraph_count": 3,
            "avg_paragraph_length": 40.0,
            "tone": "亲切活泼",
        }
    )
    profiler.build_system_prompt = AsyncMock(return_value="你是一位美食博主，风格亲切活泼")
    return profiler


def _build_mock_rag_retriever() -> Any:
    """构造 mock RAGRetriever。"""
    retriever = MagicMock()
    retriever.retrieve = AsyncMock(
        return_value=[
            {"content_id": 1, "score": 0.9, "metadata": {}, "content": "历史爆款美食内容"}
        ]
    )
    retriever.build_context = AsyncMock(return_value="【参考内容 1】历史爆款美食内容")
    return retriever


def _build_mock_platform_adapter() -> Any:
    """构造 mock PlatformAdapter。"""
    adapter = MagicMock()
    adapter.adapt = AsyncMock(
        return_value={
            "wechat": "微信公众号长文内容",
            "xiaohongshu": "小红书图文内容",
        }
    )
    return adapter


def _build_mock_content_checker() -> Any:
    """构造 mock ContentChecker。"""
    checker = MagicMock()
    checker.full_check = AsyncMock(
        return_value={
            "passed": True,
            "flagged_words": [],
            "suggestions": [],
            "risk_level": "low",
            "reasons": ["无风险"],
        }
    )
    return checker


@pytest.mark.asyncio
async def test_creation_agent_run_updates_state() -> None:
    """CreationAgent.run 应更新 state.creation_output。"""
    profiler = _build_mock_style_profiler()
    retriever = _build_mock_rag_retriever()
    adapter = _build_mock_platform_adapter()
    checker = _build_mock_content_checker()

    agent = CreationAgent(
        user_id=42,
        style_profiler=profiler,
        rag_retriever=retriever,
        platform_adapter=adapter,
        content_checker=checker,
        llm_router=MagicMock(),
    )

    state = {
        "user_id": 42,
        "topic_output": {
            "title": "城市美食探店",
            "summary": "探索隐藏的本地美食",
            "keywords": ["美食", "探店"],
            "platforms": ["wechat", "xiaohongshu"],
        },
    }
    result = await agent.run(state)

    # 验证 creation_output 已写入
    assert "creation_output" in result
    creation = result["creation_output"]
    assert creation["status"] == "draft"
    assert "wechat" in creation["platforms"]
    assert "xiaohongshu" in creation["platforms"]
    assert creation["platforms"]["wechat"]["content"] == "微信公众号长文内容"
    assert creation["platforms"]["wechat"]["check"]["passed"] is True
    assert creation["style_profile"]["tone"] == "亲切活泼"
    assert "参考内容" in creation["rag_context"]
    # 验证 stage 与 status 更新
    assert result["stage"] == "creation"
    assert result["status"] == "awaiting_review"

    # 验证各依赖被调用
    profiler.extract_profile.assert_called_once_with("42")
    retriever.retrieve.assert_called_once()
    adapter.adapt.assert_called_once()
    assert checker.full_check.call_count == 2  # 两个平台


@pytest.mark.asyncio
async def test_creation_agent_run_empty_topic() -> None:
    """topic_output 为空时应返回 failed 状态。"""
    agent = CreationAgent(
        user_id=42,
        style_profiler=_build_mock_style_profiler(),
        rag_retriever=_build_mock_rag_retriever(),
        platform_adapter=_build_mock_platform_adapter(),
        content_checker=_build_mock_content_checker(),
        llm_router=MagicMock(),
    )
    state: dict[str, Any] = {"user_id": 42}
    result = await agent.run(state)
    assert result["creation_output"]["status"] == "failed"
    assert result["creation_output"]["platforms"] == {}
    assert any("topic_output" in e for e in result.get("errors", []))


@pytest.mark.asyncio
async def test_creation_agent_run_uses_state_platforms_fallback() -> None:
    """topic_output 无 platforms 时应回退到 state.platforms。"""
    profiler = _build_mock_style_profiler()
    retriever = _build_mock_rag_retriever()
    adapter = MagicMock()
    adapter.adapt = AsyncMock(return_value={"douyin": "抖音短文案"})
    checker = _build_mock_content_checker()

    agent = CreationAgent(
        user_id=42,
        style_profiler=profiler,
        rag_retriever=retriever,
        platform_adapter=adapter,
        content_checker=checker,
        llm_router=MagicMock(),
    )
    state = {
        "user_id": 42,
        "topic_output": {"title": "测试选题", "summary": "摘要"},
        "platforms": ["douyin"],
    }
    result = await agent.run(state)
    # 验证使用了 state.platforms
    adapter.adapt.assert_called_once()
    call_kwargs = adapter.adapt.call_args.kwargs
    assert call_kwargs["platforms"] == ["douyin"]
    assert "douyin" in result["creation_output"]["platforms"]


@pytest.mark.asyncio
async def test_creation_agent_run_content_check_failure_degrades() -> None:
    """content_checker.full_check 抛异常时应降级为通过。"""
    profiler = _build_mock_style_profiler()
    retriever = _build_mock_rag_retriever()
    adapter = _build_mock_platform_adapter()
    checker = MagicMock()
    checker.full_check = AsyncMock(side_effect=RuntimeError("check failed"))

    agent = CreationAgent(
        user_id=42,
        style_profiler=profiler,
        rag_retriever=retriever,
        platform_adapter=adapter,
        content_checker=checker,
        llm_router=MagicMock(),
    )
    state = {
        "user_id": 42,
        "topic_output": {
            "title": "测试",
            "platforms": ["wechat"],
        },
    }
    result = await agent.run(state)
    # 检查失败应降级，不阻塞流程
    assert result["creation_output"]["status"] == "draft"
    assert "wechat" in result["creation_output"]["platforms"]
    assert result["creation_output"]["platforms"]["wechat"]["check"]["passed"] is True
