"""互动 Agent：评论回复与粉丝运营。

InteractionAgent 编排评论采集、意图分类、自动回复、商务合作转发、
铁粉优先互动、负面突增告警，更新 state.interaction_output。

工作流：
1. 调用 CommentCollector 采集各平台评论/私信
2. 调用 IntentClassifier 分类意图
3. 常规提问 → AutoReplier 自动回复
4. 商务合作 → BusinessDetector 转发博主
5. 铁粉 → FanScorer 优先互动
6. 负面突增 → SentimentMonitor 告警
7. 更新 state.interaction_output
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.agents.auto_replier import AutoReplier
from app.agents.base import BaseAgent
from app.agents.business_detector import BusinessDetector
from app.agents.comment_collector import CommentCollector
from app.agents.fan_scorer import FanScorer
from app.agents.intent_classifier import IntentClassifier
from app.agents.sentiment_monitor import SentimentMonitor
from app.orchestrator.state import WorkflowState
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)

# 默认采集平台（Phase 1）
DEFAULT_PLATFORMS = ["wechat", "xiaohongshu"]


class InteractionAgent(BaseAgent):
    """互动 Agent。

    编排评论采集 → 意图分类 → 自动回复/商务转发/铁粉互动/负面告警，
    更新 state.interaction_output。所有子组件支持注入便于测试。
    """

    name = "interaction"
    description = "互动 Agent：评论回复与粉丝运营"

    def __init__(
        self,
        user_id: Optional[int] = None,
        llm_router: Optional[LLMRouter] = None,
        comment_collector: Optional[CommentCollector] = None,
        intent_classifier: Optional[IntentClassifier] = None,
        auto_replier: Optional[AutoReplier] = None,
        business_detector: Optional[BusinessDetector] = None,
        fan_scorer: Optional[FanScorer] = None,
        sentiment_monitor: Optional[SentimentMonitor] = None,
        platforms: Optional[list[str]] = None,
    ) -> None:
        """初始化互动 Agent。

        Args:
            user_id: 博主 ID，用于路由其自备 API Key。
            llm_router: LLM 路由器。None 时根据 user_id 创建默认路由器。
            comment_collector: 评论采集器（可注入便于测试）。
            intent_classifier: 意图分类器（可注入便于测试）。
            auto_replier: 自动回复器（可注入便于测试）。
            business_detector: 商务合作识别器（可注入便于测试）。
            fan_scorer: 铁粉评分器（可注入便于测试）。
            sentiment_monitor: 负面情感监控器（可注入便于测试）。
            platforms: 默认采集平台列表。None 时使用 DEFAULT_PLATFORMS。
        """
        super().__init__(user_id=user_id)
        self.llm_router: Any = llm_router if llm_router is not None else LLMRouter(user_id=user_id)
        self.comment_collector = comment_collector or CommentCollector()
        self.intent_classifier = intent_classifier or IntentClassifier()
        self.auto_replier = auto_replier or AutoReplier()
        self.business_detector = business_detector or BusinessDetector()
        self.fan_scorer = fan_scorer or FanScorer()
        self.sentiment_monitor = sentiment_monitor or SentimentMonitor()
        self.platforms = platforms or list(DEFAULT_PLATFORMS)

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行互动逻辑。

        Args:
            state: 工作流状态，应包含：
                - user_id: 博主 ID
                - platforms: 采集平台列表（可选，覆盖默认）
                - post_ids: 各平台 post_id {platform: [post_id, ...]}（可选）
                - access_tokens: 各平台 access_token {platform: token}（可选）

        Returns:
            更新后的工作流状态，interaction_output 含：
                - collected_comments: 采集的评论列表
                - classified_comments: 含意图分类的评论列表
                - auto_replies: 自动回复结果列表
                - business_inquiries: 商务合作转发结果列表
                - priority_fans: 铁粉优先互动列表
                - sentiment_alert: 负面突增告警（None 表示无告警）
                - status: 阶段状态
        """
        state = dict(state) if isinstance(state, dict) else {}
        errors: list[str] = list(state.get("errors", []))

        user_id = str(state.get("user_id", self.user_id or ""))
        platforms = state.get("platforms") or self.platforms
        post_ids = state.get("post_ids") or {}
        access_tokens = state.get("access_tokens") or {}

        # 1. 采集评论
        try:
            comments = await self.comment_collector.collect(
                user_id=user_id,
                platforms=list(platforms),
                post_ids=post_ids,
                access_tokens=access_tokens,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("评论采集失败: %s", exc)
            comments = []
            errors.append(f"comment_collector: {exc}")

        # 2. 意图分类
        classified_comments: list[dict[str, Any]] = []
        for comment in comments:
            content = comment.get("content", "")
            try:
                intent = await self.intent_classifier.classify(
                    content, self.llm_router
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("意图分类失败: %s", exc)
                intent = {
                    "intent": "deep_engagement",
                    "confidence": 0.3,
                    "extracted_info": {"error": str(exc)},
                }
                errors.append(f"intent_classifier: {exc}")
            classified_comments.append({**comment, "intent": intent})

        # 3. 常规提问自动回复
        auto_replies: list[dict[str, Any]] = []
        for item in classified_comments:
            intent = item.get("intent", {})
            if intent.get("intent") != "routine_question":
                continue
            try:
                reply_text = await self.auto_replier.reply(
                    comment=item,
                    intent=intent,
                    llm_router=self.llm_router,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("自动回复生成失败: %s", exc)
                reply_text = ""
                errors.append(f"auto_replier: {exc}")

            # 发布回复（失败不阻断流程）
            post_result: dict[str, Any] = {}
            if reply_text:
                try:
                    post_result = await self.auto_replier.post_reply(
                        platform=item.get("platform", ""),
                        post_id=item.get("post_id", ""),
                        comment_id=item.get("comment_id", ""),
                        reply=reply_text,
                        access_token=access_tokens.get(item.get("platform", ""), ""),
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("回复发布失败: %s", exc)
                    post_result = {"status": "error", "detail": str(exc)}

            auto_replies.append(
                {
                    "comment_id": item.get("comment_id", ""),
                    "platform": item.get("platform", ""),
                    "reply": reply_text,
                    "post_result": post_result,
                }
            )

        # 4. 商务合作转发博主
        business_inquiries: list[dict[str, Any]] = []
        for item in classified_comments:
            intent = item.get("intent", {})
            if intent.get("intent") != "business_inquiry":
                continue
            try:
                inquiry = await self.business_detector.detect(
                    comment=item, intent=intent
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("商务合作识别失败: %s", exc)
                inquiry = None
                errors.append(f"business_detector: {exc}")

            if inquiry is None:
                continue

            try:
                forward_result = await self.business_detector.forward_to_blogger(
                    user_id=user_id, inquiry=inquiry
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("商务合作转发失败: %s", exc)
                forward_result = {"status": "logged", "inquiry": inquiry}
                errors.append(f"business_forward: {exc}")

            business_inquiries.append(
                {
                    "comment_id": item.get("comment_id", ""),
                    "platform": item.get("platform", ""),
                    "inquiry": inquiry,
                    "forward_result": forward_result,
                }
            )

        # 5. 铁粉优先互动
        priority_fans: list[dict[str, Any]] = []
        try:
            top_fans = await self.fan_scorer.get_top_fans(user_id=user_id, limit=20)
        except Exception as exc:  # noqa: BLE001
            logger.warning("铁粉评分失败: %s", exc)
            top_fans = []
            errors.append(f"fan_scorer: {exc}")

        # 标记评论中来自铁粉的互动（优先互动）
        top_fan_ids = {f.get("fan_id_hash", "") for f in top_fans if f.get("fan_id_hash")}
        for item in classified_comments:
            commenter_id = item.get("user_id", "")
            if commenter_id and commenter_id in top_fan_ids:
                priority_fans.append(
                    {
                        "comment_id": item.get("comment_id", ""),
                        "platform": item.get("platform", ""),
                        "user_id": commenter_id,
                        "user_name": item.get("user_name", ""),
                        "content": item.get("content", ""),
                    }
                )

        # 6. 负面突增告警
        sentiment_alert: Optional[dict[str, Any]] = None
        try:
            sentiment_alert = await self.sentiment_monitor.monitor(
                user_id=user_id,
                recent_comments=classified_comments,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("负面情感监控失败: %s", exc)
            errors.append(f"sentiment_monitor: {exc}")

        if sentiment_alert is not None:
            try:
                await self.sentiment_monitor.alert_blogger(
                    user_id=user_id, alert=sentiment_alert
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("告警通知发送失败: %s", exc)
                errors.append(f"alert_blogger: {exc}")

        # 7. 更新 state.interaction_output
        state["interaction_output"] = {
            "user_id": user_id,
            "collected_comments": comments,
            "classified_comments": classified_comments,
            "auto_replies": auto_replies,
            "business_inquiries": business_inquiries,
            "priority_fans": priority_fans,
            "top_fans": top_fans,
            "sentiment_alert": sentiment_alert,
            "status": "completed",
            "message": "互动处理完成",
        }
        state["stage"] = "interaction"
        if errors:
            state["errors"] = errors
        return state


__all__ = ["InteractionAgent"]
