"""互动 Agent 单元测试。

覆盖：
- test_comment_collector: mock PlatformRegistry，测试 collect
- test_intent_classifier: mock LLM，测试 classify 返回意图
- test_keyword_fallback: 测试关键词降级分类
- test_auto_replier: mock LLM + FAQ，测试 reply
- test_business_detector: 测试 detect 提取品牌名
- test_fan_scorer: mock repository，测试 score 计算
- test_sentiment_monitor: 测试负面占比告警
- test_interaction_agent_run: mock 所有依赖，测试 run 更新 state

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.auto_replier import AutoReplier
from app.agents.business_detector import BusinessDetector
from app.agents.comment_collector import CommentCollector
from app.agents.fan_scorer import FanScorer
from app.agents.intent_classifier import IntentClassifier
from app.agents.interaction_agent import InteractionAgent
from app.agents.sentiment_monitor import SentimentMonitor


# ---------------------------------------------------------------------------
# 辅助：构造 mock LLM 路由器
# ---------------------------------------------------------------------------
def _make_mock_llm_router(response_text: str) -> Any:
    """构造 mock LLM 路由器，ainvoke 返回指定文本。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(return_value=response_text)
    router.get_api_key = MagicMock(return_value="")
    return router


def _make_mock_llm_router_failing() -> Any:
    """构造 ainvoke 抛异常的 mock LLM 路由器。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(side_effect=RuntimeError("LLM unavailable"))
    router.get_api_key = MagicMock(return_value="")
    return router


def _make_mock_adapter(comments: list[dict[str, Any]]) -> Any:
    """构造 mock 平台适配器，get_comments 返回指定评论列表。"""
    adapter = MagicMock()
    adapter.get_comments = AsyncMock(return_value=comments)
    adapter.reply_comment = AsyncMock(
        return_value={"post_id": "p1", "comment_id": "c1", "reply_id": "r1", "status": "ok"}
    )
    return adapter


# ---------------------------------------------------------------------------
# CommentCollector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_comment_collector_collect_returns_normalized_comments() -> None:
    """mock PlatformRegistry，测试 collect 返回归一化评论。"""
    # 构造 mock registry
    mock_registry = MagicMock()
    mock_adapter = _make_mock_adapter(
        [
            {
                "comment_id": "c1",
                "user": "fan_001",
                "text": "请问在哪买？",
                "created_at": "2026-06-17T10:00:00",
            },
            {
                "comment_id": "c2",
                "user": "fan_002",
                "text": "求链接",
                "created_at": "2026-06-17T11:00:00",
            },
        ]
    )
    mock_registry.get = MagicMock(return_value=mock_adapter)

    collector = CommentCollector(registry=mock_registry)
    results = await collector.collect(
        user_id="u1",
        platforms=["wechat"],
        post_ids={"wechat": ["p1"]},
        access_tokens={"wechat": "token_xxx"},
    )

    assert len(results) == 2
    first = results[0]
    # 验证归一化字段
    assert first["platform"] == "wechat"
    assert first["post_id"] == "p1"
    assert first["comment_id"] == "c1"
    assert first["user_id"] == "fan_001"
    assert first["user_name"] == "fan_001"  # user_name 降级为 user_id
    assert first["content"] == "请问在哪买？"
    assert first["timestamp"] == "2026-06-17T10:00:00"
    assert first["is_private"] is False

    # 验证 adapter.get_comments 被调用
    mock_adapter.get_comments.assert_awaited_once_with("p1", "token_xxx")


@pytest.mark.asyncio
async def test_comment_collector_skips_unregistered_platform() -> None:
    """未注册平台应被跳过，返回空列表。"""
    mock_registry = MagicMock()
    mock_registry.get = MagicMock(return_value=None)

    collector = CommentCollector(registry=mock_registry)
    results = await collector.collect(
        user_id="u1",
        platforms=["unknown"],
        post_ids={"unknown": ["p1"]},
    )
    assert results == []


@pytest.mark.asyncio
async def test_comment_collector_skips_error_responses() -> None:
    """错误响应（status=error）应被跳过。"""
    mock_registry = MagicMock()
    mock_adapter = _make_mock_adapter(
        [
            {"status": "error", "detail": "api failure"},
            {"comment_id": "c1", "user": "u1", "text": "正常评论", "created_at": "t1"},
        ]
    )
    mock_registry.get = MagicMock(return_value=mock_adapter)

    collector = CommentCollector(registry=mock_registry)
    results = await collector.collect(
        user_id="u1",
        platforms=["wechat"],
        post_ids={"wechat": ["p1"]},
    )
    assert len(results) == 1
    assert results[0]["comment_id"] == "c1"


@pytest.mark.asyncio
async def test_comment_collector_collect_private_messages_returns_empty() -> None:
    """私信采集为占位实现，应返回空列表。"""
    collector = CommentCollector(registry=MagicMock())
    results = await collector.collect_private_messages("u1", ["wechat"])
    assert results == []


# ---------------------------------------------------------------------------
# IntentClassifier
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_intent_classifier_classify_returns_intent_from_llm() -> None:
    """mock LLM，测试 classify 返回 LLM 分类结果。"""
    llm_response = json.dumps(
        {
            "intent": "routine_question",
            "confidence": 0.95,
            "extracted_info": {},
        },
        ensure_ascii=False,
    )
    llm_router = _make_mock_llm_router(llm_response)

    classifier = IntentClassifier()
    result = await classifier.classify("请问在哪买？", llm_router)

    assert result["intent"] == "routine_question"
    assert result["confidence"] == pytest.approx(0.95)
    assert isinstance(result["extracted_info"], dict)


@pytest.mark.asyncio
async def test_intent_classifier_classify_falls_back_on_llm_failure() -> None:
    """LLM 失败时应降级为关键词匹配。"""
    llm_router = _make_mock_llm_router_failing()

    classifier = IntentClassifier()
    result = await classifier.classify("请问价格多少？", llm_router)

    # 关键词"价格"命中 routine_question
    assert result["intent"] == "routine_question"
    assert result["confidence"] == 0.5
    assert result["extracted_info"].get("fallback") == "keyword"


@pytest.mark.asyncio
async def test_intent_classifier_classify_falls_back_on_invalid_json() -> None:
    """LLM 返回非 JSON 时应降级为关键词匹配。"""
    llm_router = _make_mock_llm_router("这不是 JSON")

    classifier = IntentClassifier()
    # 注意：关键词规则按顺序匹配，"加微信"属于 spam 规则
    # 避免与 business_inquiry 的"合作"关键词冲突，使用纯 spam 评论
    result = await classifier.classify("加微信私聊", llm_router)

    # 关键词"加微信"命中 spam
    assert result["intent"] == "spam"


@pytest.mark.asyncio
async def test_intent_classifier_classify_empty_comment() -> None:
    """空评论应返回 deep_engagement。"""
    classifier = IntentClassifier()
    result = await classifier.classify("", None)
    assert result["intent"] == "deep_engagement"
    assert result["confidence"] < 0.5


@pytest.mark.asyncio
async def test_intent_classifier_classify_batch() -> None:
    """classify_batch 应返回与输入等长的列表。"""
    llm_router = _make_mock_llm_router(
        json.dumps({"intent": "deep_engagement", "confidence": 0.8, "extracted_info": {}})
    )

    classifier = IntentClassifier()
    results = await classifier.classify_batch(
        ["评论1", "评论2", "评论3"], llm_router
    )
    assert len(results) == 3
    for r in results:
        assert "intent" in r
        assert "confidence" in r


# ---------------------------------------------------------------------------
# IntentClassifier._keyword_fallback
# ---------------------------------------------------------------------------
def test_keyword_fallback_routine_question() -> None:
    """含'买/价格/链接'应分类为 routine_question。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("请问在哪买") == "routine_question"
    assert classifier._keyword_fallback("价格多少") == "routine_question"
    assert classifier._keyword_fallback("求链接") == "routine_question"


def test_keyword_fallback_business_inquiry() -> None:
    """含'合作/商务/推广'应分类为 business_inquiry。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("想和你合作") == "business_inquiry"
    assert classifier._keyword_fallback("商务合作请联系") == "business_inquiry"
    assert classifier._keyword_fallback("推广机会") == "business_inquiry"


def test_keyword_fallback_negative_feedback() -> None:
    """含'差/难看/失望'应分类为 negative_feedback。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("太差了") == "negative_feedback"
    assert classifier._keyword_fallback("难看") == "negative_feedback"
    assert classifier._keyword_fallback("很失望") == "negative_feedback"


def test_keyword_fallback_spam() -> None:
    """含'加微信/QQ'应分类为 spam。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("加微信聊") == "spam"
    assert classifier._keyword_fallback("加QQ群") == "spam"


def test_keyword_fallback_deep_engagement() -> None:
    """无关键词命中应分类为 deep_engagement。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("写得真好，学到了") == "deep_engagement"
    assert classifier._keyword_fallback("支持博主") == "deep_engagement"


def test_keyword_fallback_empty() -> None:
    """空评论应分类为 deep_engagement。"""
    classifier = IntentClassifier()
    assert classifier._keyword_fallback("") == "deep_engagement"


# ---------------------------------------------------------------------------
# AutoReplier
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_auto_replier_reply_with_llm() -> None:
    """mock LLM + FAQ，测试 reply 返回回复文本。"""
    # mock embedding_service：faq_search 会调用 embed_batch 与 embed_text
    embedding_service = MagicMock()
    # FAQ 向量缓存
    embedding_service.embed_batch = AsyncMock(
        return_value=[[0.1] * 10 for _ in AutoReplier.FAQ_KNOWLEDGE]
    )
    # 问题向量
    embedding_service.embed_text = AsyncMock(return_value=[0.1] * 10)

    llm_router = _make_mock_llm_router("商品链接在评论区置顶哦～")

    replier = AutoReplier(embedding_service=embedding_service, registry=MagicMock())
    comment = {"content": "请问在哪买？", "platform": "wechat", "post_id": "p1", "comment_id": "c1"}
    intent = {"intent": "routine_question", "confidence": 0.9, "extracted_info": {}}

    reply_text = await replier.reply(comment, intent, llm_router)

    assert isinstance(reply_text, str)
    assert len(reply_text) > 0
    # LLM 应被调用
    llm_router.ainvoke.assert_awaited()


@pytest.mark.asyncio
async def test_auto_replier_reply_falls_back_on_llm_failure() -> None:
    """LLM 失败时应降级为 FAQ 答案或占位回复。"""
    embedding_service = MagicMock()
    embedding_service.embed_batch = AsyncMock(
        return_value=[[1.0] * 10 for _ in AutoReplier.FAQ_KNOWLEDGE]
    )
    embedding_service.embed_text = AsyncMock(return_value=[1.0] * 10)

    llm_router = _make_mock_llm_router_failing()

    replier = AutoReplier(embedding_service=embedding_service, registry=MagicMock())
    comment = {"content": "在哪买", "platform": "wechat", "post_id": "p1", "comment_id": "c1"}
    intent = {"intent": "routine_question", "confidence": 0.9, "extracted_info": {}}

    reply_text = await replier.reply(comment, intent, llm_router)

    # 应降级返回 FAQ 答案（"在哪买" 命中 FAQ 第一条）
    assert isinstance(reply_text, str)
    assert len(reply_text) > 0


@pytest.mark.asyncio
async def test_auto_replier_faq_search_returns_match() -> None:
    """faq_search 应返回匹配的 FAQ 答案。"""
    embedding_service = MagicMock()
    # FAQ 向量与问题向量完全一致，相似度为 1.0
    embedding_service.embed_batch = AsyncMock(
        return_value=[[1.0, 0.0] for _ in AutoReplier.FAQ_KNOWLEDGE]
    )
    embedding_service.embed_text = AsyncMock(return_value=[1.0, 0.0])

    replier = AutoReplier(embedding_service=embedding_service)
    answer = await replier.faq_search("在哪买")

    assert answer is not None
    assert isinstance(answer, str)
    assert len(answer) > 0


@pytest.mark.asyncio
async def test_auto_replier_faq_search_returns_none_on_no_match() -> None:
    """无 FAQ 命中时应返回 None。"""
    embedding_service = MagicMock()
    # FAQ 向量与问题向量正交，相似度为 0
    embedding_service.embed_batch = AsyncMock(
        return_value=[[1.0, 0.0] for _ in AutoReplier.FAQ_KNOWLEDGE]
    )
    embedding_service.embed_text = AsyncMock(return_value=[0.0, 1.0])

    replier = AutoReplier(embedding_service=embedding_service)
    answer = await replier.faq_search("无关问题")

    assert answer is None


@pytest.mark.asyncio
async def test_auto_replier_post_reply_calls_adapter() -> None:
    """post_reply 应调用平台适配器的 reply_comment。"""
    mock_adapter = MagicMock()
    mock_adapter.reply_comment = AsyncMock(
        return_value={"status": "ok", "reply_id": "r1"}
    )
    mock_registry = MagicMock()
    mock_registry.get = MagicMock(return_value=mock_adapter)

    replier = AutoReplier(registry=mock_registry)
    result = await replier.post_reply("wechat", "p1", "c1", "回复内容", "token")

    assert result["status"] == "ok"
    mock_adapter.reply_comment.assert_awaited_once_with("p1", "c1", "回复内容", "token")


# ---------------------------------------------------------------------------
# BusinessDetector
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_business_detector_detect_extracts_brand_and_deal_type() -> None:
    """detect 应从商务合作评论中提取品牌名与合作类型。"""
    detector = BusinessDetector()
    comment = {
        "content": "我是小米品牌的，想和你谈推广合作，微信：xiaomi_bd，预算5万",
    }
    intent = {"intent": "business_inquiry", "confidence": 0.9, "extracted_info": {}}

    result = await detector.detect(comment, intent)

    assert result is not None
    assert result["deal_type"] == "推广"
    # 品牌名：正则降级应提取"小米"
    assert "小米" in result["brand_name"]
    # 联系方式应包含微信
    assert "微信" in result["contact_info"]
    # 预算线索
    assert result["budget_hint"] is not None


@pytest.mark.asyncio
async def test_business_detector_detect_returns_none_for_non_business() -> None:
    """非商务合作评论应返回 None。"""
    detector = BusinessDetector()
    comment = {"content": "写得真好，学到了"}
    intent = {"intent": "deep_engagement", "confidence": 0.9, "extracted_info": {}}

    result = await detector.detect(comment, intent)
    assert result is None


@pytest.mark.asyncio
async def test_business_detector_detect_keyword_fallback_identifies_business() -> None:
    """意图非 business_inquiry 但含商务关键词时应识别为商务合作。"""
    detector = BusinessDetector()
    comment = {"content": "想和你合作推广"}
    intent = {"intent": "deep_engagement", "confidence": 0.5, "extracted_info": {}}

    result = await detector.detect(comment, intent)
    assert result is not None
    assert result["deal_type"] in ("合作", "推广")


@pytest.mark.asyncio
async def test_business_detector_extract_brand_with_llm() -> None:
    """LLM 提取品牌名应返回 LLM 响应。"""
    llm_router = _make_mock_llm_router("华为")
    detector = BusinessDetector()
    brand = await detector.extract_brand("我是华为品牌的", llm_router)
    assert brand == "华为"


@pytest.mark.asyncio
async def test_business_detector_forward_to_blogger_logs_without_repository() -> None:
    """无 repository 时 forward_to_blogger 应仅记录日志。"""
    detector = BusinessDetector(repository=None)
    inquiry = {"brand_name": "小米", "deal_type": "推广", "contact_info": "", "budget_hint": None}

    result = await detector.forward_to_blogger("00000000-0000-0000-0000-000000000001", inquiry)

    assert result["status"] == "logged"
    assert result["inquiry"] == inquiry


@pytest.mark.asyncio
async def test_business_detector_forward_to_blogger_writes_repository() -> None:
    """有 repository 时 forward_to_blogger 应写入 BrandDealRepository。"""
    repo = MagicMock()
    repo.create = AsyncMock(return_value=MagicMock(id="deal_1"))
    detector = BusinessDetector(repository=repo)
    inquiry = {"brand_name": "小米", "deal_type": "推广", "contact_info": "", "budget_hint": None}

    result = await detector.forward_to_blogger(
        "00000000-0000-0000-0000-000000000001", inquiry
    )

    assert result["status"] == "forwarded"
    repo.create.assert_awaited_once()


# ---------------------------------------------------------------------------
# FanScorer
# ---------------------------------------------------------------------------
def _make_fan_profile(
    fan_id_hash: str = "fan_001",
    comment_count: int = 10,
    follow_duration_days: int = 100,
    interaction_score: float = 0.5,
) -> Any:
    """构造 mock 粉丝画像对象。"""
    fan = MagicMock()
    fan.fan_id_hash = fan_id_hash
    fan.comment_count = comment_count
    fan.follow_duration_days = follow_duration_days
    fan.interaction_score = interaction_score
    return fan


@pytest.mark.asyncio
async def test_fan_scorer_score_returns_value_in_range() -> None:
    """mock repository，测试 score 返回 0-1 之间的分数。"""
    fan = _make_fan_profile(
        fan_id_hash="fan_001",
        comment_count=50,
        follow_duration_days=200,
        interaction_score=0.8,
    )
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=[fan])

    scorer = FanScorer(repository=repo)
    score = await scorer.score(
        user_id="00000000-0000-0000-0000-000000000001",
        fan_id="fan_001",
    )

    assert 0.0 <= score <= 1.0
    # 高评论数 + 长关注时长 + 高互动 → 应为较高分数
    assert score > 0.3


@pytest.mark.asyncio
async def test_fan_scorer_score_returns_zero_without_repository() -> None:
    """无 repository 时 score 应返回 0.0。"""
    scorer = FanScorer(repository=None)
    score = await scorer.score("u1", "fan_001")
    assert score == 0.0


@pytest.mark.asyncio
async def test_fan_scorer_score_returns_zero_for_unknown_fan() -> None:
    """未找到粉丝时 score 应返回 0.0。"""
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=[])

    scorer = FanScorer(repository=repo)
    score = await scorer.score(
        user_id="00000000-0000-0000-0000-000000000001",
        fan_id="unknown_fan",
    )
    assert score == 0.0


def test_fan_scorer_calc_comment_frequency() -> None:
    """测试 _calc_comment_frequency 计算。"""
    scorer = FanScorer(repository=None)
    # 10 条评论 / 10 天 = 1.0 条/天，归一化到 MAX_COMMENTS_PER_DAY=2.0 → 0.5
    assert scorer._calc_comment_frequency(10, 10) == pytest.approx(0.5)
    # 4 条评论 / 1 天 = 4.0 条/天，超过 MAX → 1.0
    assert scorer._calc_comment_frequency(4, 1) == 1.0
    # 0 条评论 → 0.0
    assert scorer._calc_comment_frequency(0, 10) == 0.0


def test_fan_scorer_calc_interaction_intensity() -> None:
    """测试 _calc_interaction_intensity 计算。"""
    scorer = FanScorer(repository=None)
    # 0.5 平均评论 / MAX_AVG_COMMENTS_PER_POST=1.0 → 0.5
    assert scorer._calc_interaction_intensity(0.5) == pytest.approx(0.5)
    # 超过 MAX → 1.0
    assert scorer._calc_interaction_intensity(2.0) == 1.0
    # 0 → 0.0
    assert scorer._calc_interaction_intensity(0.0) == 0.0


def test_fan_scorer_calc_follow_loyalty() -> None:
    """测试 _calc_follow_loyalty 计算。"""
    scorer = FanScorer(repository=None)
    # 365 天 / MAX_FOLLOW_DURATION_DAYS=365 → 1.0
    assert scorer._calc_follow_loyalty(365) == pytest.approx(1.0)
    # 182 天 → 约 0.5
    assert scorer._calc_follow_loyalty(182) == pytest.approx(182 / 365)
    # 超过 MAX → 1.0
    assert scorer._calc_follow_loyalty(500) == 1.0
    # 0 → 0.0
    assert scorer._calc_follow_loyalty(0) == 0.0


@pytest.mark.asyncio
async def test_fan_scorer_get_top_fans_returns_sorted_list() -> None:
    """get_top_fans 应返回按分数降序的粉丝列表。"""
    fans = [
        _make_fan_profile(fan_id_hash="low", comment_count=1, follow_duration_days=10, interaction_score=0.1),
        _make_fan_profile(fan_id_hash="high", comment_count=100, follow_duration_days=300, interaction_score=0.9),
        _make_fan_profile(fan_id_hash="mid", comment_count=20, follow_duration_days=100, interaction_score=0.5),
    ]
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=fans)

    scorer = FanScorer(repository=repo)
    top = await scorer.get_top_fans(
        user_id="00000000-0000-0000-0000-000000000001", limit=10
    )

    assert len(top) == 3
    # 降序排列
    assert top[0]["fan_id_hash"] == "high"
    assert top[1]["fan_id_hash"] == "mid"
    assert top[2]["fan_id_hash"] == "low"
    # 分数验证
    assert top[0]["score"] >= top[1]["score"] >= top[2]["score"]


@pytest.mark.asyncio
async def test_fan_scorer_should_priority_interact() -> None:
    """should_priority_interact 应根据阈值判断铁粉。"""
    fan = _make_fan_profile(
        fan_id_hash="fan_001",
        comment_count=100,
        follow_duration_days=365,
        interaction_score=1.0,
    )
    repo = MagicMock()
    repo.get_by_user = AsyncMock(return_value=[fan])

    scorer = FanScorer(repository=repo)
    # 高互动粉丝应优先互动
    is_priority = await scorer.should_priority_interact(
        fan_id="fan_001",
        threshold=0.5,
        user_id="00000000-0000-0000-0000-000000000001",
    )
    assert is_priority is True


# ---------------------------------------------------------------------------
# SentimentMonitor
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_sentiment_monitor_alerts_on_high_negative_ratio() -> None:
    """负面占比超阈值时应返回告警。"""
    monitor = SentimentMonitor()
    # 10 条评论，5 条负面 → 50% > 30% 阈值
    comments = [
        {"content": "太差了", "intent": {"intent": "negative_feedback"}, "comment_id": str(i), "platform": "wechat"}
        for i in range(5)
    ] + [
        {"content": "好评", "intent": {"intent": "deep_engagement"}, "comment_id": str(i + 5), "platform": "wechat"}
        for i in range(5)
    ]

    alert = await monitor.monitor("u1", comments)

    assert alert is not None
    assert alert["alert_type"] == "negative_surge"
    assert alert["negative_ratio"] == pytest.approx(0.5)
    assert alert["total_comments"] == 10
    assert alert["negative_count"] == 5
    assert len(alert["sample_comments"]) <= monitor.SAMPLE_LIMIT


@pytest.mark.asyncio
async def test_sentiment_monitor_no_alert_below_threshold() -> None:
    """负面占比未超阈值时应返回 None。"""
    monitor = SentimentMonitor()
    # 10 条评论，2 条负面 → 20% < 30% 阈值
    comments = [
        {"content": "差评", "intent": {"intent": "negative_feedback"}, "comment_id": str(i), "platform": "wechat"}
        for i in range(2)
    ] + [
        {"content": "好评", "intent": {"intent": "deep_engagement"}, "comment_id": str(i + 2), "platform": "wechat"}
        for i in range(8)
    ]

    alert = await monitor.monitor("u1", comments)
    assert alert is None


@pytest.mark.asyncio
async def test_sentiment_monitor_skips_insufficient_comments() -> None:
    """评论数不足时应跳过监控。"""
    monitor = SentimentMonitor()
    # 3 条评论 < MIN_TOTAL_COMMENTS=5
    comments = [
        {"content": "差评", "intent": {"intent": "negative_feedback"}, "comment_id": "1", "platform": "wechat"}
    ] * 3

    alert = await monitor.monitor("u1", comments)
    assert alert is None


@pytest.mark.asyncio
async def test_sentiment_monitor_uses_keyword_fallback() -> None:
    """无 intent 字段时应降级为关键词匹配。"""
    monitor = SentimentMonitor()
    # 6 条评论，4 条含负面关键词 → 66% > 30%
    comments = [
        {"content": "太差了失望", "comment_id": str(i), "platform": "wechat"}
        for i in range(4)
    ] + [
        {"content": "好评支持", "comment_id": str(i + 4), "platform": "wechat"}
        for i in range(2)
    ]

    alert = await monitor.monitor("u1", comments)
    assert alert is not None
    assert alert["negative_count"] == 4


@pytest.mark.asyncio
async def test_sentiment_monitor_alert_blogger_logs() -> None:
    """alert_blogger 应记录日志（不抛异常）。"""
    monitor = SentimentMonitor()
    alert = {
        "alert_type": "negative_surge",
        "negative_ratio": 0.5,
        "total_comments": 10,
        "negative_count": 5,
        "sample_comments": [],
    }
    # 应不抛异常
    await monitor.alert_blogger("u1", alert)


# ---------------------------------------------------------------------------
# InteractionAgent.run
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_interaction_agent_run_updates_state() -> None:
    """mock 所有依赖，测试 run 更新 state.interaction_output。"""
    # 准备 mock 依赖
    mock_comments = [
        {
            "platform": "wechat",
            "post_id": "p1",
            "comment_id": "c1",
            "user_id": "fan_001",
            "user_name": "粉丝A",
            "content": "请问在哪买？",
            "timestamp": "2026-06-17T10:00:00",
            "is_private": False,
        },
        {
            "platform": "wechat",
            "post_id": "p1",
            "comment_id": "c2",
            "user_id": "fan_002",
            "user_name": "品牌方B",
            "content": "我是小米品牌的，想和你推广合作，微信：xiaomi_bd",
            "timestamp": "2026-06-17T11:00:00",
            "is_private": False,
        },
    ]

    comment_collector = MagicMock()
    comment_collector.collect = AsyncMock(return_value=mock_comments)

    intent_classifier = MagicMock()
    # 第一条：routine_question，第二条：business_inquiry
    intent_classifier.classify = AsyncMock(
        side_effect=[
            {"intent": "routine_question", "confidence": 0.9, "extracted_info": {}},
            {"intent": "business_inquiry", "confidence": 0.85, "extracted_info": {}},
        ]
    )

    auto_replier = MagicMock()
    auto_replier.reply = AsyncMock(return_value="商品链接在评论区置顶哦～")
    auto_replier.post_reply = AsyncMock(
        return_value={"status": "ok", "reply_id": "r1"}
    )

    business_detector = MagicMock()
    business_detector.detect = AsyncMock(
        return_value={
            "brand_name": "小米",
            "deal_type": "推广",
            "contact_info": "微信:xiaomi_bd",
            "budget_hint": None,
        }
    )
    business_detector.forward_to_blogger = AsyncMock(
        return_value={"status": "forwarded", "inquiry": {"brand_name": "小米"}}
    )

    fan_scorer = MagicMock()
    fan_scorer.get_top_fans = AsyncMock(
        return_value=[{"fan_id_hash": "fan_001", "score": 0.9}]
    )

    sentiment_monitor = MagicMock()
    sentiment_monitor.monitor = AsyncMock(return_value=None)
    sentiment_monitor.alert_blogger = AsyncMock()

    llm_router = MagicMock()

    agent = InteractionAgent(
        user_id=1,
        llm_router=llm_router,
        comment_collector=comment_collector,
        intent_classifier=intent_classifier,
        auto_replier=auto_replier,
        business_detector=business_detector,
        fan_scorer=fan_scorer,
        sentiment_monitor=sentiment_monitor,
        platforms=["wechat"],
    )

    state = {
        "user_id": "00000000-0000-0000-0000-000000000001",
        "post_ids": {"wechat": ["p1"]},
        "access_tokens": {"wechat": "token_xxx"},
    }

    result = await agent.run(state)

    # 验证 state 已更新
    assert "interaction_output" in result
    output = result["interaction_output"]
    assert output["status"] == "completed"
    assert output["user_id"] == "00000000-0000-0000-0000-000000000001"
    assert result["stage"] == "interaction"

    # 验证采集的评论
    assert len(output["collected_comments"]) == 2
    assert len(output["classified_comments"]) == 2

    # 验证自动回复（仅 routine_question 触发）
    assert len(output["auto_replies"]) == 1
    assert output["auto_replies"][0]["reply"] == "商品链接在评论区置顶哦～"

    # 验证商务合作转发（仅 business_inquiry 触发）
    assert len(output["business_inquiries"]) == 1
    assert output["business_inquiries"][0]["inquiry"]["brand_name"] == "小米"

    # 验证铁粉优先互动（fan_001 是铁粉，评论了 c1）
    assert len(output["priority_fans"]) == 1
    assert output["priority_fans"][0]["user_id"] == "fan_001"

    # 验证依赖被正确调用
    comment_collector.collect.assert_awaited_once()
    assert intent_classifier.classify.await_count == 2
    auto_replier.reply.assert_awaited_once()
    auto_replier.post_reply.assert_awaited_once()
    business_detector.detect.assert_awaited_once()
    business_detector.forward_to_blogger.assert_awaited_once()
    fan_scorer.get_top_fans.assert_awaited_once()
    sentiment_monitor.monitor.assert_awaited_once()


@pytest.mark.asyncio
async def test_interaction_agent_run_degrades_gracefully_on_failures() -> None:
    """依赖异常时 InteractionAgent.run 应优雅降级，仍返回 state。"""
    comment_collector = MagicMock()
    comment_collector.collect = AsyncMock(side_effect=RuntimeError("collect error"))

    intent_classifier = MagicMock()
    auto_replier = MagicMock()
    business_detector = MagicMock()
    fan_scorer = MagicMock()
    fan_scorer.get_top_fans = AsyncMock(side_effect=RuntimeError("fan error"))
    sentiment_monitor = MagicMock()
    sentiment_monitor.monitor = AsyncMock(side_effect=RuntimeError("monitor error"))

    llm_router = MagicMock()

    agent = InteractionAgent(
        user_id=1,
        llm_router=llm_router,
        comment_collector=comment_collector,
        intent_classifier=intent_classifier,
        auto_replier=auto_replier,
        business_detector=business_detector,
        fan_scorer=fan_scorer,
        sentiment_monitor=sentiment_monitor,
        platforms=["wechat"],
    )

    state = {"user_id": "00000000-0000-0000-0000-000000000001"}

    result = await agent.run(state)

    # 即使依赖失败，也应返回 state 与降级 interaction_output
    assert "interaction_output" in result
    output = result["interaction_output"]
    assert output["status"] == "completed"
    assert output["collected_comments"] == []
    assert output["classified_comments"] == []
    assert output["auto_replies"] == []
    assert output["business_inquiries"] == []
    assert output["priority_fans"] == []
    assert output["sentiment_alert"] is None
    # 错误应被记录
    assert "errors" in result
    assert len(result["errors"]) >= 1


@pytest.mark.asyncio
async def test_interaction_agent_run_triggers_sentiment_alert() -> None:
    """负面突增时应触发告警并调用 alert_blogger。"""
    mock_comments = [
        {
            "platform": "wechat",
            "post_id": "p1",
            "comment_id": f"c{i}",
            "user_id": f"fan_{i}",
            "user_name": f"粉丝{i}",
            "content": "太差了",
            "timestamp": "2026-06-17T10:00:00",
            "is_private": False,
        }
        for i in range(6)
    ]

    comment_collector = MagicMock()
    comment_collector.collect = AsyncMock(return_value=mock_comments)

    intent_classifier = MagicMock()
    intent_classifier.classify = AsyncMock(
        return_value={"intent": "negative_feedback", "confidence": 0.9, "extracted_info": {}}
    )

    auto_replier = MagicMock()
    business_detector = MagicMock()
    fan_scorer = MagicMock()
    fan_scorer.get_top_fans = AsyncMock(return_value=[])

    sentiment_monitor = MagicMock()
    sentiment_monitor.monitor = AsyncMock(
        return_value={
            "alert_type": "negative_surge",
            "negative_ratio": 1.0,
            "total_comments": 6,
            "negative_count": 6,
            "sample_comments": [],
        }
    )
    sentiment_monitor.alert_blogger = AsyncMock()

    llm_router = MagicMock()

    agent = InteractionAgent(
        user_id=1,
        llm_router=llm_router,
        comment_collector=comment_collector,
        intent_classifier=intent_classifier,
        auto_replier=auto_replier,
        business_detector=business_detector,
        fan_scorer=fan_scorer,
        sentiment_monitor=sentiment_monitor,
        platforms=["wechat"],
    )

    state = {"user_id": "00000000-0000-0000-0000-000000000001"}
    result = await agent.run(state)

    output = result["interaction_output"]
    assert output["sentiment_alert"] is not None
    assert output["sentiment_alert"]["alert_type"] == "negative_surge"
    sentiment_monitor.alert_blogger.assert_awaited_once()
