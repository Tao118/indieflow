"""复盘 Agent：定时拉取各平台数据，检测爆款，生成报告并馈入下轮选题。

工作流：
1. 调用 DataCollector 拉取各平台最新数据
2. 调用 ViralDetector 检测爆款（1h/3h/24h 互动速率 vs 历史均值 2σ）
3. 调用 ReportGenerator 生成周/月报告 + LLM 归因 + 行动建议
4. 更新 state.review_output 并返回
"""
import logging
from typing import Optional

from app.agents.base import BaseAgent
from app.agents.data_collector import DataCollector
from app.agents.report_generator import ReportGenerator
from app.agents.viral_detector import ViralDetector
from app.orchestrator.state import WorkflowState

logger = logging.getLogger(__name__)

# 默认采集平台
DEFAULT_PLATFORMS = ["douyin", "bilibili", "wechat", "xiaohongshu", "weibo", "shipinhao"]


class ReviewAgent(BaseAgent):
    """复盘 Agent。

    定时拉取各平台数据，监控互动速率，检测爆款，生成报告与归因建议。
    """

    name = "review"
    description = "复盘 Agent：数据采集、爆款检测、报告生成与归因"

    def __init__(
        self,
        user_id: Optional[int] = None,
        data_collector: Optional[DataCollector] = None,
        viral_detector: Optional[ViralDetector] = None,
        report_generator: Optional[ReportGenerator] = None,
        platforms: Optional[list[str]] = None,
    ) -> None:
        """初始化复盘 Agent。

        Args:
            user_id: 博主 ID。
            data_collector: 数据采集器（可选，便于测试注入）。
            viral_detector: 爆款检测器（可选）。
            report_generator: 报告生成器（可选）。
            platforms: 采集平台列表，None 时使用默认列表。
        """
        super().__init__(user_id=user_id)
        self.data_collector = data_collector
        self.viral_detector = viral_detector
        self.report_generator = report_generator
        self.platforms = platforms or list(DEFAULT_PLATFORMS)

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行复盘逻辑。

        Args:
            state: 工作流状态，需含 user_id。

        Returns:
            更新后的工作流状态（写入 review_output 字段）。
        """
        user_id = str(state.get("user_id", self.user_id or ""))
        errors: list[str] = list(state.get("errors", []))

        collected: list[dict] = []
        viral: list[dict] = []
        report: dict = {}
        attribution: dict = {}
        suggestions: list[str] = []

        # 1. 数据采集
        try:
            if self.data_collector is not None:
                collected = await self.data_collector.collect(
                    user_id=user_id,
                    platforms=self.platforms,
                )
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 数据采集失败: %s", exc)
            errors.append(f"data_collection: {exc}")

        # 2. 爆款检测
        try:
            if self.viral_detector is not None:
                viral = await self.viral_detector.detect(user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 爆款检测失败: %s", exc)
            errors.append(f"viral_detection: {exc}")

        # 3. 报告生成
        try:
            if self.report_generator is not None:
                report = await self.report_generator.generate_weekly(user_id=user_id)
                # 若检测到爆款，生成归因与建议
                if viral:
                    viral_top = viral[0]
                    normal_sample = collected[0] if collected else {}
                    attribution = await self.report_generator.generate_attribution(
                        viral_content=viral_top,
                        normal_content=normal_sample,
                        llm_router=self,
                    )
                    suggestions = await self.report_generator.generate_suggestions(
                        attribution=attribution,
                        llm_router=self,
                    )
                    await self.report_generator.feed_back_to_topic_agent(suggestions)
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 报告生成失败: %s", exc)
            errors.append(f"report_generation: {exc}")

        # 4. 更新状态
        state["review_output"] = {
            "user_id": user_id,
            "collected_metrics": collected,
            "viral_contents": viral,
            "report": report,
            "attribution": attribution,
            "suggestions": suggestions,
        }
        state["errors"] = errors
        state["stage"] = "review"
        return state


__all__ = ["ReviewAgent"]
