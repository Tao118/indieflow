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
from app.services.comment_rpa import (
    export_comments as rpa_export_comments,
    reply_comments as rpa_reply_comments,
)
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)

# 默认采集平台（Phase 1）
DEFAULT_PLATFORMS = ["wechat", "xiaohongshu"]

# RPA 降级通道支持的平台（评论 RPA 覆盖范围）
RPA_SUPPORTED_PLATFORMS = {"douyin", "xiaohongshu", "bilibili"}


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

    async def _collect_comments_with_fallback(
        self,
        user_id: str,
        platforms: list[str],
        post_ids: dict[str, list[str]],
        access_tokens: dict[str, str],
        account_credentials: dict[str, dict],
        video_titles: dict[str, str],
        errors: list[str],
    ) -> tuple[list[dict[str, Any]], Optional[str]]:
        """评论采集降级：平台 API → Playwright RPA → 手动处理。

        三级降级策略：
        1. 第一通道：平台 API（CommentCollector，现有逻辑）
        2. 第二通道：Playwright RPA（comment_rpa.export_comments）
           仅对 RPA_SUPPORTED_PLATFORMS 中 API 未返回评论的平台触发
        3. 第三通道：手动处理（返回提示信息，不污染评论列表）

        Args:
            user_id: 博主 ID。
            platforms: 采集平台列表。
            post_ids: 各平台 post_id 列表。
            access_tokens: 各平台 access_token。
            account_credentials: 各平台 RPA 账号凭据 {platform: credentials}。
            video_titles: 各平台视频标题 {platform: title}，RPA 搜索用。
            errors: 错误收集列表，降级信息追加到此。

        Returns:
            (评论 dict 列表, 手动处理提示) 二元组。
            评论列表每条含 _source 字段标记来源通道（api / rpa）。
            手动处理提示在 API 与 RPA 均未采集到评论时返回，否则为 None。
        """
        comments: list[dict[str, Any]] = []

        # 第一通道：平台 API（现有逻辑）
        api_failed_platforms: set[str] = set()
        try:
            api_comments = await self.comment_collector.collect(
                user_id=user_id,
                platforms=list(platforms),
                post_ids=post_ids,
                access_tokens=access_tokens,
            )
            if api_comments:
                for c in api_comments:
                    c.setdefault("_source", "api")
                comments.extend(api_comments)
            # 找出 API 未返回评论的 RPA 支持平台
            api_returned_platforms = {
                c.get("platform", "") for c in api_comments
            }
            api_failed_platforms = {
                p for p in platforms
                if p in RPA_SUPPORTED_PLATFORMS
                and p not in api_returned_platforms
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("评论采集失败（API 通道）: %s", exc)
            errors.append(f"comment_collector_api: {exc}")
            api_failed_platforms = {
                p for p in platforms if p in RPA_SUPPORTED_PLATFORMS
            }

        # 第二通道：Playwright RPA（仅对 API 失败的 RPA 支持平台）
        if api_failed_platforms:
            for platform in platforms:
                if platform not in api_failed_platforms:
                    continue
                video_title = video_titles.get(platform, "")
                credentials = account_credentials.get(platform) or {}
                if not video_title or not credentials:
                    logger.debug(
                        "平台 %s 缺少 video_title 或 account_credentials，跳过 RPA",
                        platform,
                    )
                    continue
                try:
                    rpa_comments = await rpa_export_comments(
                        platform=platform,
                        video_title=video_title,
                        account_credentials=credentials,
                    )
                    # RPA 返回全为错误时降级
                    if rpa_comments and all(
                        isinstance(c, dict) and c.get("status") == "error"
                        for c in rpa_comments
                    ):
                        detail = (
                            rpa_comments[0].get("detail", "")
                            if rpa_comments else ""
                        )
                        logger.warning(
                            "平台 %s RPA 导出评论失败: %s", platform, detail
                        )
                        errors.append(f"comment_rpa_{platform}: {detail}")
                        continue
                    # 归一化 RPA 评论并合并
                    for raw in rpa_comments or []:
                        normalized = self._normalize_rpa_comment(raw, platform)
                        if normalized is not None:
                            normalized["_source"] = "rpa"
                            comments.append(normalized)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "平台 %s RPA 导出评论异常: %s", platform, exc
                    )
                    errors.append(f"comment_rpa_{platform}: {exc}")

        # 第三通道：手动处理（API 与 RPA 均未采集到评论时返回提示）
        if not comments:
            logger.info("API 与 RPA 均未采集到评论，进入手动处理通道")
            errors.append(
                "comment_collection: all channels failed, manual required"
            )
            manual_hint = (
                "平台 API 与 RPA 均不可用，请手动登录创作者中心查看评论。"
            )
            return comments, manual_hint

        return comments, None

    async def _post_reply_with_fallback(
        self,
        platform: str,
        post_id: str,
        comment_id: str,
        reply: str,
        access_token: str,
        account_credentials: dict,
        username: str,
        comment_text: str,
        errors: list[str],
    ) -> dict[str, Any]:
        """评论回复降级：平台 API → Playwright RPA → 手动处理。

        三级降级策略：
        1. 第一通道：平台 API（AutoReplier.post_reply，现有逻辑）
        2. 第二通道：Playwright RPA（comment_rpa.reply_comments）
           仅对 RPA_SUPPORTED_PLATFORMS 触发
        3. 第三通道：手动处理（返回提示信息与建议回复）

        Args:
            platform: 平台名称。
            post_id: 内容 ID。
            comment_id: 评论 ID。
            reply: 回复文本。
            access_token: 平台 API access_token。
            account_credentials: RPA 账号凭据。
            username: 评论者用户名（RPA 匹配用）。
            comment_text: 评论原文（RPA 匹配用）。
            errors: 错误收集列表。

        Returns:
            回复结果 dict，含 _source 字段标记来源通道
            （api / rpa / manual）。
        """
        # 第一通道：平台 API（现有逻辑）
        try:
            api_result = await self.auto_replier.post_reply(
                platform=platform,
                post_id=post_id,
                comment_id=comment_id,
                reply=reply,
                access_token=access_token,
            )
            if isinstance(api_result, dict) and api_result.get("status") != "error":
                api_result.setdefault("_source", "api")
                return api_result
            logger.warning(
                "平台 %s API 回复失败，降级到 RPA: %s",
                platform,
                api_result.get("detail", "") if isinstance(api_result, dict) else "",
            )
            errors.append(
                f"reply_api_{platform}: "
                f"{api_result.get('detail', '') if isinstance(api_result, dict) else api_result}"
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("平台 %s API 回复异常，降级到 RPA: %s", platform, exc)
            errors.append(f"reply_api_{platform}: {exc}")

        # 第二通道：Playwright RPA（仅支持平台）
        if platform in RPA_SUPPORTED_PLATFORMS and account_credentials:
            try:
                rpa_result = await rpa_reply_comments(
                    platform=platform,
                    replies=[
                        {
                            "username": username,
                            "comment_text": comment_text,
                            "reply_message": reply,
                        }
                    ],
                    account_credentials=account_credentials,
                )
                if isinstance(rpa_result, dict):
                    replied = rpa_result.get("replied", 0)
                    if replied > 0:
                        rpa_result.setdefault("_source", "rpa")
                        return rpa_result
                    logger.warning(
                        "平台 %s RPA 回复失败，降级到手动: %s",
                        platform,
                        rpa_result,
                    )
                    errors.append(f"reply_rpa_{platform}: replied=0")
            except Exception as exc:  # noqa: BLE001
                logger.warning("平台 %s RPA 回复异常，降级到手动: %s", platform, exc)
                errors.append(f"reply_rpa_{platform}: {exc}")

        # 第三通道：手动处理
        return {
            "status": "manual_required",
            "detail": (
                f"平台 {platform} API 与 RPA 均不可用，请手动回复该评论。"
                f" 评论者: {username}，评论内容: {comment_text}，建议回复: {reply}"
            ),
            "_source": "manual",
            "suggested_reply": reply,
            "username": username,
            "comment_text": comment_text,
        }

    @staticmethod
    def _normalize_rpa_comment(
        raw: dict[str, Any], platform: str
    ) -> Optional[dict[str, Any]]:
        """将 RPA 评论归一化为统一结构。

        RPA 返回格式：{username, comment_text, comment_id, video_title, publish_time}
        统一格式：{platform, post_id, comment_id, user_id, user_name,
                  content, timestamp, is_private, video_title}

        Args:
            raw: RPA 原始评论 dict。
            platform: 平台名称。

        Returns:
            归一化后的评论 dict；错误响应或非 dict 返回 None。
        """
        if not isinstance(raw, dict):
            return None
        if raw.get("status") == "error":
            return None
        return {
            "platform": platform,
            "post_id": "",
            "comment_id": str(raw.get("comment_id", "")),
            "user_id": "",
            "user_name": str(raw.get("username", "")),
            "content": str(raw.get("comment_text", "")),
            "timestamp": str(raw.get("publish_time", "")),
            "is_private": False,
            "video_title": str(raw.get("video_title", "")),
        }

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行互动逻辑。

        Args:
            state: 工作流状态，应包含：
                - user_id: 博主 ID
                - platforms: 采集平台列表（可选，覆盖默认）
                - post_ids: 各平台 post_id {platform: [post_id, ...]}（可选）
                - access_tokens: 各平台 access_token {platform: token}（可选）
                - account_credentials: 各平台 RPA 账号凭据
                  {platform: credentials}（可选，RPA 降级通道用）
                - video_titles: 各平台视频标题 {platform: title}
                  （可选，RPA 降级通道搜索用）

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
        # RPA 降级通道所需：各平台账号凭据与视频标题
        account_credentials = state.get("account_credentials") or {}
        video_titles = state.get("video_titles") or {}

        # 1. 采集评论（API → RPA → 手动 降级）
        comments, collection_manual_hint = await self._collect_comments_with_fallback(
            user_id=user_id,
            platforms=list(platforms),
            post_ids=post_ids,
            access_tokens=access_tokens,
            account_credentials=account_credentials,
            video_titles=video_titles,
            errors=errors,
        )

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

            # 发布回复（API → RPA → 手动 降级，失败不阻断流程）
            post_result: dict[str, Any] = {}
            if reply_text:
                reply_platform = item.get("platform", "")
                post_result = await self._post_reply_with_fallback(
                    platform=reply_platform,
                    post_id=item.get("post_id", ""),
                    comment_id=item.get("comment_id", ""),
                    reply=reply_text,
                    access_token=access_tokens.get(reply_platform, ""),
                    account_credentials=account_credentials.get(reply_platform, {}),
                    username=item.get("user_name", ""),
                    comment_text=item.get("content", ""),
                    errors=errors,
                )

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
            "collection_manual_hint": collection_manual_hint,
            "status": "completed",
            "message": "互动处理完成",
        }
        state["stage"] = "interaction"
        if errors:
            state["errors"] = errors
        return state


__all__ = ["InteractionAgent"]
