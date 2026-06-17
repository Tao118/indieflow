"""负面情感监控：统计近期负面评论占比，超阈值时告警。

SentimentMonitor 接收近期评论列表（含意图分类结果），统计负面反馈占比，
超过 NEGATIVE_THRESHOLD 时生成告警并通知博主。

告警通知为占位实现（记录日志），后续可扩展为微信/邮件通知。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


class SentimentMonitor:
    """负面情感监控器。

    统计近期评论中 negative_feedback 意图的占比，超阈值时告警。
    """

    # 负面占比告警阈值（默认 30%）
    NEGATIVE_THRESHOLD: float = 0.3

    # 告警采样评论数（最多保留这么多条样本）
    SAMPLE_LIMIT: int = 5

    # 触发告警的最少评论总数（避免少量评论误报）
    MIN_TOTAL_COMMENTS: int = 5

    async def monitor(
        self,
        user_id: str,
        recent_comments: list[dict[str, Any]],
    ) -> Optional[dict[str, Any]]:
        """统计近期负面评论占比，超阈值时返回告警。

        Args:
            user_id: 博主 ID。
            recent_comments: 近期评论列表，每条应含 intent 字段
                            （IntentClassifier.classify 的结果）或 content 字段。

        Returns:
            超阈值时返回：
            {"alert_type": "negative_surge",
             "negative_ratio": float,
             "total_comments": int,
             "negative_count": int,
             "sample_comments": [...]}
            未超阈值或评论数不足时返回 None。
        """
        if not recent_comments:
            logger.debug("近期评论为空，跳过情感监控 user_id=%s", user_id)
            return None

        total = len(recent_comments)
        if total < self.MIN_TOTAL_COMMENTS:
            logger.debug(
                "评论数不足 %d，跳过情感监控 user_id=%s total=%d",
                self.MIN_TOTAL_COMMENTS,
                user_id,
                total,
            )
            return None

        negative_count = 0
        negative_samples: list[dict[str, Any]] = []

        for comment in recent_comments:
            if not isinstance(comment, dict):
                continue
            is_negative = self._is_negative(comment)
            if is_negative:
                negative_count += 1
                if len(negative_samples) < self.SAMPLE_LIMIT:
                    negative_samples.append(
                        {
                            "content": comment.get("content", ""),
                            "platform": comment.get("platform", ""),
                            "comment_id": comment.get("comment_id", ""),
                            "user_name": comment.get("user_name", ""),
                        }
                    )

        negative_ratio = negative_count / total

        if negative_ratio <= self.NEGATIVE_THRESHOLD:
            logger.debug(
                "负面占比 %.2f 未超阈值 %.2f user_id=%s",
                negative_ratio,
                self.NEGATIVE_THRESHOLD,
                user_id,
            )
            return None

        alert = {
            "alert_type": "negative_surge",
            "negative_ratio": round(negative_ratio, 4),
            "total_comments": total,
            "negative_count": negative_count,
            "sample_comments": negative_samples,
        }
        logger.warning(
            "负面评论突增告警 user_id=%s ratio=%.2f count=%d/%d",
            user_id,
            negative_ratio,
            negative_count,
            total,
        )
        return alert

    async def alert_blogger(self, user_id: str, alert: dict[str, Any]) -> None:
        """发送告警通知至博主。

        占位实现：记录日志。后续可扩展为微信/邮件/站内通知。

        Args:
            user_id: 博主 ID。
            alert: monitor 返回的告警 dict。
        """
        logger.warning(
            "【负面突增告警】user_id=%s type=%s ratio=%.2f negative=%d/%d samples=%d",
            user_id,
            alert.get("alert_type", ""),
            alert.get("negative_ratio", 0.0),
            alert.get("negative_count", 0),
            alert.get("total_comments", 0),
            len(alert.get("sample_comments", [])),
        )
        # 占位：后续接入微信/邮件通知通道
        # 例如：await notification_service.send(user_id, alert)

    @staticmethod
    def _is_negative(comment: dict[str, Any]) -> bool:
        """判断评论是否为负面反馈。

        优先使用 intent 字段（IntentClassifier 结果），
        其次用关键词匹配 content。

        Args:
            comment: 评论 dict。

        Returns:
            True 表示负面反馈。
        """
        # 1. 优先使用 intent 字段
        intent = comment.get("intent")
        if isinstance(intent, dict):
            if intent.get("intent") == "negative_feedback":
                return True
            # 其他意图明确非负面
            other_intent = intent.get("intent", "")
            if other_intent and other_intent != "negative_feedback":
                return False
        elif isinstance(intent, str):
            if intent == "negative_feedback":
                return True
            if intent:
                return False

        # 2. 降级：关键词匹配 content
        content = comment.get("content", "") or ""
        if not content:
            return False
        negative_keywords = [
            "差", "难看", "失望", "垃圾", "退款", "吐槽", "差评",
            "太差", "不好", "不行", "骗人", "假货", "质量差",
        ]
        for kw in negative_keywords:
            if kw in content:
                return True
        return False


__all__ = ["SentimentMonitor"]
