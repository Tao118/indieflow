"""风格持续学习器单元测试（Task 14）。

覆盖：
- test_learn_from_new_content: mock Embedding + Milvus，测试向量追加
- test_retrain_profile: mock repository，测试 Profile 重训
- test_style_match_toggle: 测试开关读取与设置
- test_compare_style_evolution: mock 数据，测试风格变化对比

使用 pytest + pytest-asyncio。
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.style_learner import (
    DEFAULT_STYLE_MATCH_ENABLED,
    STYLE_MATCH_KEY_PREFIX,
    StyleLearner,
)


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------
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


def _make_mock_embedding_service() -> MagicMock:
    """构造 mock EmbeddingService。"""
    service = MagicMock()
    service.DIMENSION = 1536
    service.embed_text = AsyncMock(return_value=[0.1] * 1536)
    service.extract_style_features = MagicMock(
        return_value={
            "avg_sentence_length": 15.0,
            "top_words": ["教程", "美食", "探店"],
            "emojis": ["🔥", "👍"],
            "paragraph_count": 3,
            "avg_paragraph_length": 40.0,
        }
    )
    return service


def _make_mock_vector_store() -> MagicMock:
    """构造 mock MilvusStyleStore。"""
    store = MagicMock()
    store.insert = MagicMock(return_value=True)
    store.search = MagicMock(return_value=[])
    return store


def _make_mock_profile_repo() -> MagicMock:
    """构造 mock StyleProfileRepository。"""
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=None)
    repo.upsert = AsyncMock()
    return repo


# ---------------------------------------------------------------------------
# learn_from_new_content
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_learn_from_new_content_adds_vector_and_updates_profile() -> None:
    """mock Embedding + Milvus，测试向量追加与 Profile 更新。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = _make_mock_vector_store()
    profile_repo = _make_mock_profile_repo()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.learn_from_new_content(
        user_id="00000000-0000-0000-0000-000000000042",
        content="今天分享一道家常菜的做法，非常简单！",
        content_id="101",
    )

    assert result["content_id"] == "101"
    assert result["vector_added"] is True
    assert result["profile_updated"] is True

    # 验证调用了 embed_text
    embedding_service.embed_text.assert_awaited_once()
    # 验证调用了 vector_store.insert
    vector_store.insert.assert_called_once()
    insert_kwargs = vector_store.insert.call_args.kwargs
    assert insert_kwargs["content_id"] == 101
    assert len(insert_kwargs["embedding"]) == 1536
    assert "content" in insert_kwargs["metadata"]
    # 验证调用了 profile_repo.upsert
    profile_repo.upsert.assert_awaited_once()
    upsert_kwargs = profile_repo.upsert.await_args.kwargs
    assert upsert_kwargs["content_count"] == 1


@pytest.mark.asyncio
async def test_learn_from_new_content_handles_vector_failure() -> None:
    """向量追加失败时应优雅降级，仍尝试更新 Profile。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.insert = MagicMock(side_effect=RuntimeError("milvus down"))
    profile_repo = _make_mock_profile_repo()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.learn_from_new_content(
        user_id="00000000-0000-0000-0000-000000000042",
        content="内容",
        content_id="101",
    )

    assert result["vector_added"] is False
    # Profile 更新仍应尝试
    assert result["profile_updated"] is True


@pytest.mark.asyncio
async def test_learn_from_new_content_handles_profile_failure() -> None:
    """Profile 更新失败时应优雅降级。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = _make_mock_vector_store()
    profile_repo = MagicMock()
    profile_repo.get_by_user = AsyncMock(side_effect=RuntimeError("db error"))
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.learn_from_new_content(
        user_id="00000000-0000-0000-0000-000000000042",
        content="内容",
        content_id="101",
    )

    assert result["vector_added"] is True
    assert result["profile_updated"] is False


@pytest.mark.asyncio
async def test_learn_from_new_content_without_repository() -> None:
    """style_profile_repository 为 None 时 Profile 更新应返回 False。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = _make_mock_vector_store()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=None,
        redis_cache=redis_cache,
    )

    result = await learner.learn_from_new_content(
        user_id="00000000-0000-0000-0000-000000000042",
        content="内容",
        content_id="101",
    )

    assert result["vector_added"] is True
    assert result["profile_updated"] is False


@pytest.mark.asyncio
async def test_learn_from_new_content_appends_to_existing_profile() -> None:
    """已存在 Profile 时应合并历史内容文本。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = _make_mock_vector_store()
    existing_profile = MagicMock()
    existing_profile.content_count = 5
    existing_profile.features_json = {
        "content": "历史内容文本",
        "avg_sentence_length": 12.0,
    }
    profile_repo = MagicMock()
    profile_repo.get_by_user = AsyncMock(return_value=existing_profile)
    profile_repo.upsert = AsyncMock()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    await learner.learn_from_new_content(
        user_id="00000000-0000-0000-0000-000000000042",
        content="新内容",
        content_id="101",
    )

    # 验证 upsert 时 content_count 为 6（5+1）
    upsert_kwargs = profile_repo.upsert.await_args.kwargs
    assert upsert_kwargs["content_count"] == 6
    # 验证合并后的内容包含历史与新内容
    combined = upsert_kwargs["features_json"]["content"]
    assert "历史内容文本" in combined
    assert "新内容" in combined


# ---------------------------------------------------------------------------
# retrain_profile
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_retrain_profile_returns_features_and_count() -> None:
    """mock repository，测试 Profile 重训返回特征与内容数。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[
            (101, 0.9, {"content": "内容一"}),
            (102, 0.85, {"content": "内容二"}),
            (103, 0.8, {"content": "内容三"}),
        ]
    )
    profile_repo = _make_mock_profile_repo()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.retrain_profile(
        user_id="00000000-0000-0000-0000-000000000042"
    )

    assert "profile" in result
    assert result["content_count"] == 3
    assert "avg_sentence_length" in result["profile"]
    assert "top_words" in result["profile"]
    # 验证调用了 upsert
    profile_repo.upsert.assert_awaited_once()
    upsert_kwargs = profile_repo.upsert.await_args.kwargs
    assert upsert_kwargs["content_count"] == 3


@pytest.mark.asyncio
async def test_retrain_profile_no_contents_returns_empty() -> None:
    """无历史内容时应返回空 Profile。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.search = MagicMock(return_value=[])
    profile_repo = _make_mock_profile_repo()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.retrain_profile(
        user_id="00000000-0000-0000-0000-000000000042"
    )

    assert result["profile"] == {}
    assert result["content_count"] == 0
    profile_repo.upsert.assert_not_awaited()


@pytest.mark.asyncio
async def test_retrain_profile_without_repository() -> None:
    """style_profile_repository 为 None 时应仍返回特征，但不持久化。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[(101, 0.9, {"content": "内容一"})]
    )
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=None,
        redis_cache=redis_cache,
    )

    result = await learner.retrain_profile(
        user_id="00000000-0000-0000-0000-000000000042"
    )

    assert result["content_count"] == 1
    assert "avg_sentence_length" in result["profile"]


@pytest.mark.asyncio
async def test_retrain_profile_handles_search_failure() -> None:
    """Milvus 检索失败时应优雅降级返回空 Profile。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.search = MagicMock(side_effect=RuntimeError("milvus down"))
    profile_repo = _make_mock_profile_repo()
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        style_profile_repository=profile_repo,
        redis_cache=redis_cache,
    )

    result = await learner.retrain_profile(
        user_id="00000000-0000-0000-0000-000000000042"
    )

    assert result["profile"] == {}
    assert result["content_count"] == 0


# ---------------------------------------------------------------------------
# 风格匹配开关
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_style_match_toggle_default_enabled_when_not_set() -> None:
    """未设置时应返回默认值（开启）。"""
    redis_cache, _ = _make_mock_redis()
    learner = StyleLearner(redis_cache=redis_cache)

    enabled = await learner.is_style_match_enabled(user_id="42")
    assert enabled == DEFAULT_STYLE_MATCH_ENABLED
    assert enabled is True


@pytest.mark.asyncio
async def test_style_match_toggle_read_enabled() -> None:
    """Redis 中设置为 '1' 时应返回 True。"""
    redis_cache, store = _make_mock_redis()
    store[f"{STYLE_MATCH_KEY_PREFIX}:42"] = "1"
    learner = StyleLearner(redis_cache=redis_cache)

    enabled = await learner.is_style_match_enabled(user_id="42")
    assert enabled is True


@pytest.mark.asyncio
async def test_style_match_toggle_read_disabled() -> None:
    """Redis 中设置为 '0' 时应返回 False。"""
    redis_cache, store = _make_mock_redis()
    store[f"{STYLE_MATCH_KEY_PREFIX}:42"] = "0"
    learner = StyleLearner(redis_cache=redis_cache)

    enabled = await learner.is_style_match_enabled(user_id="42")
    assert enabled is False


@pytest.mark.asyncio
async def test_style_match_toggle_set_enabled() -> None:
    """set_style_match 应写入 Redis。"""
    redis_cache, store = _make_mock_redis()
    learner = StyleLearner(redis_cache=redis_cache)

    await learner.set_style_match(user_id="42", enabled=False)
    assert store[f"{STYLE_MATCH_KEY_PREFIX}:42"] == "0"

    await learner.set_style_match(user_id="42", enabled=True)
    assert store[f"{STYLE_MATCH_KEY_PREFIX}:42"] == "1"


@pytest.mark.asyncio
async def test_style_match_toggle_handles_redis_failure() -> None:
    """Redis 读取失败时应返回默认值。"""
    redis_cache = MagicMock()
    redis_cache._get = AsyncMock(side_effect=RuntimeError("redis down"))
    redis_cache._set = AsyncMock(side_effect=RuntimeError("redis down"))
    learner = StyleLearner(redis_cache=redis_cache)

    # 读取失败应返回默认值
    enabled = await learner.is_style_match_enabled(user_id="42")
    assert enabled == DEFAULT_STYLE_MATCH_ENABLED

    # 写入失败不应抛异常
    await learner.set_style_match(user_id="42", enabled=False)


@pytest.mark.asyncio
async def test_style_match_toggle_recognizes_truthy_values() -> None:
    """应识别多种 truthy 字符串（true/yes/on/1）。"""
    redis_cache, store = _make_mock_redis()
    learner = StyleLearner(redis_cache=redis_cache)

    for truthy in ("true", "yes", "on", "1", "TRUE", "Yes"):
        store[f"{STYLE_MATCH_KEY_PREFIX}:42"] = truthy
        assert await learner.is_style_match_enabled(user_id="42") is True

    for falsy in ("false", "no", "off", "0", ""):
        store[f"{STYLE_MATCH_KEY_PREFIX}:42"] = falsy
        assert await learner.is_style_match_enabled(user_id="42") is False


# ---------------------------------------------------------------------------
# compare_style_evolution
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_compare_style_evolution_returns_changes() -> None:
    """mock 数据，测试风格变化对比。"""
    # 早期内容（句长较短）vs 近期内容（句长较长）
    early_contents = [
        (1, "短句。短句。短句。"),
        (2, "短句。短句。"),
    ]
    recent_contents = [
        (10, "这是一个比较长的句子，包含更多内容，表达更复杂的想法。"),
        (11, "另一个较长的句子，结构更加完整，描述更加详细。"),
    ]
    all_contents = early_contents + recent_contents

    embedding_service = MagicMock()
    embedding_service.DIMENSION = 1536

    # 早期与近期返回不同的特征
    early_features = {
        "avg_sentence_length": 5.0,
        "top_words": ["短句"],
        "emojis": [],
        "paragraph_count": 1,
        "avg_paragraph_length": 10.0,
    }
    recent_features = {
        "avg_sentence_length": 20.0,
        "top_words": ["句子", "内容"],
        "emojis": ["🔥"],
        "paragraph_count": 2,
        "avg_paragraph_length": 30.0,
    }
    embedding_service.extract_style_features = MagicMock(
        side_effect=[early_features, recent_features]
    )

    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[(cid, 0.9, {"content": text}) for cid, text in all_contents]
    )
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        redis_cache=redis_cache,
    )

    result = await learner.compare_style_evolution(user_id="42")

    assert "early_style" in result
    assert "recent_style" in result
    assert "changes" in result
    assert "evolution_score" in result
    assert result["early_style"] == early_features
    assert result["recent_style"] == recent_features
    # 应有变化项
    assert len(result["changes"]) > 0
    # 演进分数应在 [0, 1]
    assert 0.0 <= result["evolution_score"] <= 1.0
    # 应包含 avg_sentence_length 的变化
    fields = [c["field"] for c in result["changes"]]
    assert "avg_sentence_length" in fields


@pytest.mark.asyncio
async def test_compare_style_evolution_insufficient_contents() -> None:
    """历史内容不足时应返回零值结果。"""
    embedding_service = _make_mock_embedding_service()
    vector_store = MagicMock()
    vector_store.search = MagicMock(return_value=[])
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        redis_cache=redis_cache,
    )

    result = await learner.compare_style_evolution(user_id="42")

    assert result["early_style"] == {}
    assert result["recent_style"] == {}
    assert result["changes"] == []
    assert result["evolution_score"] == 0.0


@pytest.mark.asyncio
async def test_compare_style_evolution_handles_extract_failure() -> None:
    """特征抽取失败时应返回零值结果。"""
    embedding_service = MagicMock()
    embedding_service.DIMENSION = 1536
    embedding_service.extract_style_features = MagicMock(
        side_effect=RuntimeError("extract failed")
    )
    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[
            (1, 0.9, {"content": "内容一"}),
            (2, 0.8, {"content": "内容二"}),
        ]
    )
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        redis_cache=redis_cache,
    )

    result = await learner.compare_style_evolution(user_id="42")

    assert result["early_style"] == {}
    assert result["recent_style"] == {}
    assert result["evolution_score"] == 0.0


@pytest.mark.asyncio
async def test_compare_style_evolution_no_changes_when_identical() -> None:
    """早期与近期风格完全相同时演进分数应为 0。"""
    identical_features = {
        "avg_sentence_length": 15.0,
        "top_words": ["教程", "美食"],
        "emojis": ["🔥"],
        "paragraph_count": 3,
        "avg_paragraph_length": 40.0,
    }
    embedding_service = MagicMock()
    embedding_service.DIMENSION = 1536
    embedding_service.extract_style_features = MagicMock(
        side_effect=[dict(identical_features), dict(identical_features)]
    )
    vector_store = MagicMock()
    vector_store.search = MagicMock(
        return_value=[
            (1, 0.9, {"content": "内容一"}),
            (2, 0.8, {"content": "内容二"}),
        ]
    )
    redis_cache, _ = _make_mock_redis()

    learner = StyleLearner(
        embedding_service=embedding_service,
        vector_store=vector_store,
        redis_cache=redis_cache,
    )

    result = await learner.compare_style_evolution(user_id="42")

    # 完全相同时变化项应为空或 delta 为 0
    assert result["evolution_score"] == 0.0


# ---------------------------------------------------------------------------
# 集成：CreationAgent 风格匹配开关
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_creation_agent_skips_style_when_disabled() -> None:
    """博主关闭风格匹配时 CreationAgent 应跳过 RAG 检索与风格注入。"""
    from app.agents.creation_agent import CreationAgent

    # mock style_learner 返回关闭
    style_learner = MagicMock()
    style_learner.is_style_match_enabled = AsyncMock(return_value=False)

    profiler = MagicMock()
    profiler.extract_profile = AsyncMock(return_value={"tone": "亲切"})
    profiler.build_system_prompt = AsyncMock(return_value="风格 prompt")

    retriever = MagicMock()
    retriever.retrieve = AsyncMock(return_value=[])
    retriever.build_context = AsyncMock(return_value="RAG context")

    adapter = MagicMock()
    adapter.adapt = AsyncMock(return_value={"wechat": "内容"})

    checker = MagicMock()
    checker.full_check = AsyncMock(
        return_value={
            "passed": True,
            "flagged_words": [],
            "suggestions": [],
            "risk_level": "low",
            "reasons": [],
        }
    )

    reviewer = MagicMock()
    reviewer.full_review = AsyncMock(
        return_value={
            "quality_scores": {"overall": 0.9},
            "compliance_check": {"passed": True},
            "platform_fit": {"passed": True},
            "overall_pass": True,
            "feedback": "",
        }
    )
    reviewer.should_submit = MagicMock(return_value=True)

    agent = CreationAgent(
        user_id=42,
        style_profiler=profiler,
        rag_retriever=retriever,
        platform_adapter=adapter,
        content_checker=checker,
        llm_router=MagicMock(),
        content_reviewer=reviewer,
        style_learner=style_learner,
    )

    state = {
        "user_id": 42,
        "topic_output": {
            "title": "测试选题",
            "platforms": ["wechat"],
        },
    }
    result = await agent.run(state)

    # 风格匹配关闭时不应调用 profiler 与 retriever
    profiler.extract_profile.assert_not_awaited()
    retriever.retrieve.assert_not_awaited()
    # creation_output 应标记 style_match_enabled=False
    assert result["creation_output"]["style_match_enabled"] is False
    assert result["creation_output"]["style_profile"] == {}
    assert result["creation_output"]["rag_context"] == ""


@pytest.mark.asyncio
async def test_creation_agent_uses_style_when_enabled() -> None:
    """博主开启风格匹配时 CreationAgent 应正常调用 profiler 与 retriever。"""
    from app.agents.creation_agent import CreationAgent

    style_learner = MagicMock()
    style_learner.is_style_match_enabled = AsyncMock(return_value=True)

    profiler = MagicMock()
    profiler.extract_profile = AsyncMock(
        return_value={"tone": "亲切活泼", "avg_sentence_length": 15.0}
    )
    profiler.build_system_prompt = AsyncMock(return_value="风格 prompt")

    retriever = MagicMock()
    retriever.retrieve = AsyncMock(
        return_value=[{"content_id": 1, "score": 0.9, "metadata": {}, "content": "历史内容"}]
    )
    retriever.build_context = AsyncMock(return_value="RAG context")

    adapter = MagicMock()
    adapter.adapt = AsyncMock(return_value={"wechat": "内容"})

    checker = MagicMock()
    checker.full_check = AsyncMock(
        return_value={
            "passed": True,
            "flagged_words": [],
            "suggestions": [],
            "risk_level": "low",
            "reasons": [],
        }
    )

    reviewer = MagicMock()
    reviewer.full_review = AsyncMock(
        return_value={
            "quality_scores": {"overall": 0.9},
            "compliance_check": {"passed": True},
            "platform_fit": {"passed": True},
            "overall_pass": True,
            "feedback": "",
        }
    )
    reviewer.should_submit = MagicMock(return_value=True)

    agent = CreationAgent(
        user_id=42,
        style_profiler=profiler,
        rag_retriever=retriever,
        platform_adapter=adapter,
        content_checker=checker,
        llm_router=MagicMock(),
        content_reviewer=reviewer,
        style_learner=style_learner,
    )

    state = {
        "user_id": 42,
        "topic_output": {
            "title": "测试选题",
            "platforms": ["wechat"],
        },
    }
    result = await agent.run(state)

    # 风格匹配开启时应调用 profiler 与 retriever
    profiler.extract_profile.assert_awaited_once()
    retriever.retrieve.assert_awaited_once()
    assert result["creation_output"]["style_match_enabled"] is True
    assert result["creation_output"]["style_profile"]["tone"] == "亲切活泼"
    assert result["creation_output"]["rag_context"] == "RAG context"
