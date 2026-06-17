"""分发 Agent：多平台发布与排期。

职责：
1. 从 state.creation_output 获取确认的内容
2. 调用 TimingCalculator 计算各平台最佳发布时间
3. 生成发布计划（platform / scheduled_time / content）
4. 更新 state.distribution_output 并返回（不直接发布，等待博主确认）

Phase 1 默认目标平台：公众号 + 小红书。
"""
from __future__ import annotations

import logging
from typing import Optional

from app.agents.base import BaseAgent
from app.agents.timing_calculator import TimingCalculator
from app.memory.repositories import ContentMetricRepository
from app.orchestrator.state import WorkflowState

logger = logging.getLogger(__name__)

# Phase 1 支持的平台
DEFAULT_PLATFORMS = ["wechat", "xiaohongshu"]


class DistributionAgent(BaseAgent):
    """分发 Agent。"""

    name = "distribution"
    description = "分发 Agent：多平台发布与排期"

    def __init__(
        self,
        user_id: Optional[int] = None,
        timing_calculator: Optional[TimingCalculator] = None,
        repository: Optional[ContentMetricRepository] = None,
    ) -> None:
        """初始化分发 Agent。

        Args:
            user_id: 博主 ID。
            timing_calculator: 时间计算器实例。未提供时按 repository 自动构造。
            repository: ContentMetricRepository 实例。
        """
        super().__init__(user_id=user_id)
        self.repository = repository
        if timing_calculator is not None:
            self.timing_calculator = timing_calculator
        else:
            self.timing_calculator = TimingCalculator(repository=repository)

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行分发逻辑：生成发布计划，等待博主确认。

        Args:
            state: 工作流状态，需含 creation_output。

        Returns:
            更新后的 state，distribution_output 含发布计划。
        """
        creation_output = state.get("creation_output") or {}
        if not creation_output:
            logger.warning("creation_output 为空，分发 Agent 跳过")
            state["distribution_output"] = {
                "plans": [],
                "status": "skipped",
                "reason": "creation_output is empty",
            }
            state["current_stage"] = "distribution"
            return state

        # 确认的内容：优先 confirmed_content，其次 content / draft
        confirmed_content = (
            creation_output.get("confirmed_content")
            or creation_output.get("content")
            or creation_output.get("draft")
            or {}
        )

        # 目标平台：state 优先，其次默认
        target_platforms = state.get("target_platforms") or DEFAULT_PLATFORMS

        user_id = state.get("user_id", str(self.user_id) if self.user_id else "")

        # 计算各平台最佳发布时间并生成发布计划
        plans = []
        for platform in target_platforms:
            try:
                scheduled_time = await self.timing_calculator.calculate(
                    user_id=user_id, platform=platform
                )
            except Exception as exc:  # noqa: BLE001 - 降级
                logger.exception("timing calculate failed for %s: %s", platform, exc)
                from datetime import datetime, timedelta

                scheduled_time = (datetime.now() + timedelta(hours=1)).isoformat()

            # 按平台裁剪内容（不同平台标题/正文长度差异）
            platform_content = self._adapt_content_for_platform(
                confirmed_content, platform
            )

            plans.append(
                {
                    "platform": platform,
                    "scheduled_time": scheduled_time,
                    "content": platform_content,
                    "status": "pending_confirmation",
                }
            )

        state["distribution_output"] = {
            "plans": plans,
            "status": "pending_confirmation",
            "message": "发布计划已生成，等待博主确认后由 Celery 定时任务触发",
        }
        state["current_stage"] = "distribution"
        return state

    @staticmethod
    def _adapt_content_for_platform(content: dict, platform: str) -> dict:
        """按平台裁剪/适配内容。

        Args:
            content: 原始确认内容。
            platform: 平台名称。

        Returns:
            适配后的内容 dict。
        """
        title = content.get("title", "")
        body = content.get("body", content.get("content", ""))
        media_urls = content.get("media_urls", [])
        tags = content.get("tags", [])

        if platform == "wechat":
            # 公众号：标题最长 64，正文支持长文
            return {
                "title": title[:64],
                "body": body,
                "media_urls": media_urls,
                "tags": tags,
                "author": content.get("author", ""),
                "digest": content.get("digest", body[:54]),
            }
        if platform == "xiaohongshu":
            # 小红书：标题最长 20，正文最长 1000
            return {
                "title": title[:20],
                "body": body[:1000],
                "media_urls": media_urls,
                "tags": tags,
            }
        # 默认原样返回
        return {
            "title": title,
            "body": body,
            "media_urls": media_urls,
            "tags": tags,
        }
