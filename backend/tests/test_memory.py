"""记忆层单元测试。

覆盖：
- test_style_features_extraction: 风格特征抽取返回正确字段
- test_embedding_service: embed_text 返回长度 1536 的向量（降级模式）
- test_redis_cache_mock: mock Redis 连接，测试 cache/get 工作流
- test_milvus_store_degraded: Milvus 未连接时优雅降级
- test_fan_id_hash: 粉丝 ID 哈希脱敏

使用 pytest + pytest-asyncio。Mock Milvus 与 Redis 连接。
"""
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.memory.embedding import EmbeddingService
from app.memory.redis_client import RedisCache
from app.memory.repositories import hash_fan_id
from app.memory.vector_store import MilvusStyleStore


# ---------------------------------------------------------------------------
# 风格特征抽取
# ---------------------------------------------------------------------------
def test_style_features_extraction_returns_expected_fields() -> None:
    """抽取风格特征应返回所有约定字段。"""
    service = EmbeddingService(llm_router=None)
    text = (
        "今天分享一个新技巧。\n\n"
        "这个技巧非常实用！大家可以试试看。\n\n"
        "记得点赞关注哦 🔥👍"
    )
    features = service.extract_style_features(text)

    expected_keys = {
        "avg_sentence_length",
        "top_words",
        "emojis",
        "paragraph_count",
        "avg_paragraph_length",
    }
    assert set(features.keys()) == expected_keys

    assert isinstance(features["avg_sentence_length"], float)
    assert isinstance(features["top_words"], list)
    assert isinstance(features["emojis"], list)
    assert isinstance(features["paragraph_count"], int)
    assert isinstance(features["avg_paragraph_length"], float)

    assert features["paragraph_count"] == 3
    assert len(features["emojis"]) >= 1
    assert len(features["top_words"]) <= 10
    assert features["avg_sentence_length"] > 0


def test_style_features_extraction_empty_text() -> None:
    """空文本应返回零值特征。"""
    service = EmbeddingService(llm_router=None)
    features = service.extract_style_features("")
    assert features["paragraph_count"] == 0
    assert features["avg_sentence_length"] == 0.0
    assert features["top_words"] == []
    assert features["emojis"] == []


# ---------------------------------------------------------------------------
# Embedding 服务（降级模式）
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_embedding_service_returns_1536_dim_in_degraded_mode() -> None:
    """未配置 API Key 时，embed_text 应降级返回长度 1536 的向量。"""
    service = EmbeddingService(llm_router=None)
    service._openai_client = None
    service._local_model = None

    vec = await service.embed_text("测试文本内容")
    assert isinstance(vec, list)
    assert len(vec) == 1536
    assert all(isinstance(x, float) for x in vec)


@pytest.mark.asyncio
async def test_embedding_batch_returns_correct_count() -> None:
    """批量嵌入应返回与输入等长的向量列表。"""
    service = EmbeddingService(llm_router=None)
    service._openai_client = None
    service._local_model = None

    texts = ["文本一", "文本二", "文本三"]
    vectors = await service.embed_batch(texts)
    assert len(vectors) == len(texts)
    for vec in vectors:
        assert len(vec) == 1536


@pytest.mark.asyncio
async def test_embedding_batch_empty_input() -> None:
    """空输入应返回空列表。"""
    service = EmbeddingService(llm_router=None)
    vectors = await service.embed_batch([])
    assert vectors == []


@pytest.mark.asyncio
async def test_embedding_pseudo_vector_deterministic() -> None:
    """相同文本的哈希伪向量应确定性一致。"""
    service = EmbeddingService(llm_router=None)
    service._openai_client = None
    service._local_model = None

    vec1 = await service.embed_text("确定性测试")
    vec2 = await service.embed_text("确定性测试")
    assert vec1 == vec2

    vec3 = await service.embed_text("不同的文本")
    assert vec1 != vec3


# ---------------------------------------------------------------------------
# Redis 缓存（Mock）
# ---------------------------------------------------------------------------
def _make_mock_redis() -> tuple[Any, dict]:
    """构造一个内存 dict 模拟 redis.asyncio 客户端。"""
    store: dict[str, str] = {}

    async def _get(key: str) -> Any:
        return store.get(key)

    async def _set(key: str, value: str, ex: int = 0) -> Any:
        store[key] = value
        return True

    client = MagicMock()
    client.get = AsyncMock(side_effect=_get)
    client.set = AsyncMock(side_effect=_set)
    return client, store


@pytest.mark.asyncio
async def test_redis_cache_fan_heat_workflow() -> None:
    """测试粉丝热度 cache/get 工作流。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    mock_client, _store = _make_mock_redis()
    cache._client = mock_client
    cache._connected = True

    ok = await cache.cache_fan_heat(user_id=42, fan_id_hash="abc123", score=0.85)
    assert ok is True

    score = await cache.get_fan_heat(user_id=42, fan_id_hash="abc123")
    assert score == pytest.approx(0.85)


@pytest.mark.asyncio
async def test_redis_cache_trending_workflow() -> None:
    """测试平台热点 cache/get 工作流。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    mock_client, _store = _make_mock_redis()
    cache._client = mock_client
    cache._connected = True

    keywords = ["AI", "创作者经济", "短视频"]
    ok = await cache.cache_trending(platform="douyin", keywords=keywords)
    assert ok is True

    result = await cache.get_trending(platform="douyin")
    assert result == keywords


@pytest.mark.asyncio
async def test_redis_cache_workflow_state_workflow() -> None:
    """测试工作流状态 cache/get 工作流。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    mock_client, _store = _make_mock_redis()
    cache._client = mock_client
    cache._connected = True

    state = json.dumps({"step": "creation", "status": "running"})
    ok = await cache.cache_workflow_state(workflow_id="wf-001", state_json=state)
    assert ok is True

    result = await cache.get_workflow_state(workflow_id="wf-001")
    assert result == state
    parsed = json.loads(result)
    assert parsed["step"] == "creation"


@pytest.mark.asyncio
async def test_redis_cache_miss_returns_none() -> None:
    """未命中的 key 应返回 None。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    mock_client, _store = _make_mock_redis()
    cache._client = mock_client
    cache._connected = True

    assert await cache.get_fan_heat(user_id=999, fan_id_hash="missing") is None
    assert await cache.get_trending(platform="nonexistent") is None
    assert await cache.get_workflow_state(workflow_id="missing") is None


@pytest.mark.asyncio
async def test_redis_cache_degraded_when_not_connected() -> None:
    """未连接时所有操作应安全降级。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    cache._client = None
    cache._connected = False

    assert await cache.cache_fan_heat(1, "h", 1.0) is False
    assert await cache.get_fan_heat(1, "h") is None
    assert await cache.cache_trending("p", []) is False
    assert await cache.get_trending("p") is None
    assert await cache.cache_workflow_state("w", "{}") is False
    assert await cache.get_workflow_state("w") is None


@pytest.mark.asyncio
async def test_redis_cache_handles_backend_exception() -> None:
    """底层异常应被吞掉并返回 None/False。"""
    cache = RedisCache(url="redis://localhost:6379/0")
    failing = MagicMock()
    failing.get = AsyncMock(side_effect=RuntimeError("connection reset"))
    failing.set = AsyncMock(side_effect=RuntimeError("connection reset"))
    cache._client = failing
    cache._connected = True

    assert await cache.cache_fan_heat(1, "h", 1.0) is False
    assert await cache.get_fan_heat(1, "h") is None


# ---------------------------------------------------------------------------
# Milvus 向量库（降级模式）
# ---------------------------------------------------------------------------
def test_milvus_store_degraded_when_not_connected() -> None:
    """Milvus 未连接时所有操作应安全降级。"""
    store = MilvusStyleStore.__new__(MilvusStyleStore)
    store.host = "localhost"
    store.port = 19530
    store._connected = False

    store.ensure_collection()
    assert store.insert(content_id=1, user_id=1, embedding=[0.0] * 1536) is False
    assert store.search(query_vector=[0.0] * 1536, user_id=1) == []
    assert store.delete_by_content(content_id=1) is False
    assert store.delete_by_user(user_id=1) is False


def test_milvus_store_initialization_does_not_raise_without_milvus() -> None:
    """无 Milvus 服务时初始化不应抛异常。"""
    store = MilvusStyleStore(host="127.0.0.1", port=1)
    assert store.is_connected in (True, False)


# ---------------------------------------------------------------------------
# 粉丝 ID 哈希脱敏
# ---------------------------------------------------------------------------
def test_fan_id_hash_returns_sha256_hex() -> None:
    """粉丝 ID 哈希应返回 64 字符 hex 字符串。"""
    h = hash_fan_id("fan_12345")
    assert isinstance(h, str)
    assert len(h) == 64
    int(h, 16)


def test_fan_id_hash_deterministic() -> None:
    """相同输入应产生相同哈希。"""
    h1 = hash_fan_id("fan_12345")
    h2 = hash_fan_id("fan_12345")
    assert h1 == h2


def test_fan_id_hash_different_inputs() -> None:
    """不同输入应产生不同哈希。"""
    h1 = hash_fan_id("fan_12345")
    h2 = hash_fan_id("fan_67890")
    assert h1 != h2


def test_fan_id_hash_with_salt() -> None:
    """带盐值应改变哈希结果。"""
    h1 = hash_fan_id("fan_12345", salt="")
    h2 = hash_fan_id("fan_12345", salt="salt_xxx")
    assert h1 != h2
