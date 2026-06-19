"""复盘 Agent：定时拉取各平台数据，检测爆款，生成报告并馈入下轮选题。

工作流：
1. 调用 DataCollector 拉取各平台最新数据（API → RPA → 手动 降级通道）
2. 数据采集完成后触发飞书同步与 Telegram 推送
3. 调用 ViralDetector 检测爆款（2σ 辅助手段）
4. 调用 PredictionEngine 预测最终播放量（主预测引擎，按平台独立计算）
5. 爆款检测时触发 Telegram 爆款告警
6. 调用 ReportGenerator 生成周/月报告 + LLM 归因 + 行动建议
7. 更新 state.review_output 并返回
"""
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.base import BaseAgent
from app.agents.data_collector import DataCollector
from app.agents.report_generator import ReportGenerator
from app.agents.viral_detector import ViralDetector
from app.orchestrator.state import WorkflowState
from app.services import feishu_sync, telegram_notifier
from app.services.prediction_engine import PredictionEngine
from app.services.rpa_collector import collect_video_stats

logger = logging.getLogger(__name__)

# 默认采集平台
DEFAULT_PLATFORMS = ["douyin", "bilibili", "wechat", "xiaohongshu", "weibo", "shipinhao"]

# 支持 RPA 降级采集的平台（抖音、小红书、B站）
RPA_SUPPORTED_PLATFORMS = ("douyin", "xiaohongshu", "bilibili")

# 预测默认发布时长（小时）：无 publish_date 时使用，对应 90% 置信度
_DEFAULT_HOURS_SINCE_PUBLISH = 24.0


class ReviewAgent(BaseAgent):
    """复盘 Agent。

    定时拉取各平台数据，监控互动速率，检测爆款，生成报告与归因建议。
    数据采集支持 API → RPA → 手动 三级降级通道；
    预测分析使用 PredictionEngine（2σ 检测保留为辅助手段）；
    采集完成后触发飞书同步与 Telegram 推送。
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
        db_session: Optional[AsyncSession] = None,
        rpa_credentials: Optional[dict[str, dict]] = None,
        feishu_config: Optional[dict] = None,
        prediction_engine: Optional[PredictionEngine] = None,
    ) -> None:
        """初始化复盘 Agent。

        Args:
            user_id: 博主 ID。
            data_collector: 数据采集器（可选，便于测试注入）。
            viral_detector: 爆款检测器（可选）。
            report_generator: 报告生成器（可选）。
            platforms: 采集平台列表，None 时使用默认列表。
            db_session: 数据库异步会话，用于构造 PredictionEngine。
            rpa_credentials: RPA 降级采集的账号凭据，格式 {platform: credentials_dict}。
            feishu_config: 飞书同步配置 dict，None 时从环境变量读取。
            prediction_engine: 预测引擎实例（可选，便于测试注入）。
        """
        super().__init__(user_id=user_id)
        self.data_collector = data_collector
        self.viral_detector = viral_detector
        self.report_generator = report_generator
        self.platforms = platforms or list(DEFAULT_PLATFORMS)
        self.db_session = db_session
        self.rpa_credentials = rpa_credentials or {}
        self.feishu_config = feishu_config
        # 预测引擎：优先使用注入实例，否则用 db_session 构造
        self.prediction_engine = prediction_engine
        if self.prediction_engine is None and self.db_session is not None:
            self.prediction_engine = PredictionEngine(self.db_session)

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
        predictions: list[dict] = []
        manual_import_hints: list[str] = []

        # 1. 数据采集（API → RPA → 手动 降级通道）
        try:
            collected, manual_import_hints, collection_errors = (
                await self._collect_with_fallback(user_id)
            )
            errors.extend(collection_errors)
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 数据采集失败: %s", exc)
            errors.append(f"data_collection: {exc}")

        # 2. 数据采集完成后触发飞书同步与 Telegram 推送（失败不阻塞主流程）
        await self._sync_feishu_and_notify(collected, user_id)

        # 3. 爆款检测（2σ 辅助手段）
        try:
            if self.viral_detector is not None:
                viral = await self.viral_detector.detect(user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 爆款检测失败: %s", exc)
            errors.append(f"viral_detection: {exc}")

        # 4. 预测分析（PredictionEngine 主预测引擎，按平台独立计算）
        try:
            predictions = await self._run_prediction_analysis(collected)
        except Exception as exc:  # noqa: BLE001
            logger.error("复盘 Agent 预测分析失败: %s", exc)
            errors.append(f"prediction_analysis: {exc}")

        # 5. 爆款告警通知（2σ 检测 + 预测引擎结果触发）
        await self._notify_viral_alerts(viral, predictions)

        # 6. 报告生成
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

        # 7. 更新状态
        state["review_output"] = {
            "user_id": user_id,
            "collected_metrics": collected,
            "viral_contents": viral,
            "report": report,
            "attribution": attribution,
            "suggestions": suggestions,
            "predictions": predictions,
            "manual_import_hints": manual_import_hints,
        }
        state["errors"] = errors
        state["stage"] = "review"
        return state

    # ------------------------------------------------------------------
    # 数据采集：API → RPA → 手动 降级通道
    # ------------------------------------------------------------------
    async def _collect_with_fallback(
        self, user_id: str
    ) -> tuple[list[dict], list[str], list[str]]:
        """数据采集（API → RPA → 手动 三级降级通道）。

        降级逻辑：
        - 第一通道：平台 API（现有 DataCollector 逻辑）
        - 第二通道：RPA 采集（仅支持抖音、小红书、B站）
        - 第三通道：手动导入（返回提示信息）

        API 采集失败时仍记录错误（保持现有行为），同时尝试 RPA 降级。

        Args:
            user_id: 博主 ID。

        Returns:
            (采集结果列表, 手动导入提示列表, 采集错误列表)
        """
        collected: list[dict] = []
        manual_import_hints: list[str] = []
        collection_errors: list[str] = []

        # 按平台分组采集，便于降级判断
        for platform in self.platforms:
            platform_data: list[dict] = []

            # 第一通道：平台 API
            if self.data_collector is not None:
                try:
                    api_data = await self.data_collector.collect(
                        user_id=user_id,
                        platforms=[platform],
                    )
                    platform_data = api_data or []
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "平台 %s API 采集失败，尝试 RPA 降级: %s", platform, exc
                    )
                    # 记录 API 采集错误（保持现有行为），同时继续降级
                    collection_errors.append(f"data_collection[{platform}]: {exc}")
                    platform_data = []

            # 第二通道：RPA 采集（仅支持 RPA 平台且 API 无数据时降级）
            if not platform_data and platform in RPA_SUPPORTED_PLATFORMS:
                platform_data = await self._collect_via_rpa(platform)

            # 第三通道：手动导入（API 和 RPA 均无数据时返回提示）
            if not platform_data:
                hint = self._build_manual_import_hint(platform)
                manual_import_hints.append(hint)
                logger.info("平台 %s 需手动导入数据", platform)
                continue

            collected.extend(platform_data)

        return collected, manual_import_hints, collection_errors

    async def _collect_via_rpa(self, platform: str) -> list[dict]:
        """通过 RPA 采集平台数据（第二降级通道）。

        Args:
            platform: 平台名称（douyin / xiaohongshu / bilibili）。

        Returns:
            采集结果列表；无凭据或采集失败时返回空列表。
        """
        credentials = self.rpa_credentials.get(platform)
        if not credentials:
            logger.info("平台 %s 无 RPA 凭据，跳过 RPA 采集", platform)
            return []
        try:
            rpa_data = await collect_video_stats(platform, credentials)
            if rpa_data:
                logger.info("平台 %s RPA 采集成功，共 %d 条", platform, len(rpa_data))
            return rpa_data or []
        except Exception as exc:  # noqa: BLE001 - RPA 失败不阻塞，降级到手动
            logger.warning("平台 %s RPA 采集失败: %s", platform, exc)
            return []

    @staticmethod
    def _build_manual_import_hint(platform: str) -> str:
        """构建手动导入提示信息（第三降级通道）。

        Args:
            platform: 平台名称。

        Returns:
            手动导入提示文本。
        """
        return (
            f"平台 {platform} 的 API 与 RPA 采集均无数据，"
            f"请通过手动导入方式补充该平台视频统计数据。"
        )

    # ------------------------------------------------------------------
    # 预测分析：PredictionEngine（按平台独立计算，2σ 保留为辅助）
    # ------------------------------------------------------------------
    async def _run_prediction_analysis(
        self, collected: list[dict]
    ) -> list[dict]:
        """使用 PredictionEngine 进行预测分析。

        按平台独立计算，调用 PredictionEngine.predict() 方法。
        2σ 检测由 ViralDetector 单独执行，作为辅助手段。

        Args:
            collected: 采集到的视频数据列表。

        Returns:
            预测结果列表，每条含 platform / video_title / 预测详情。
        """
        if self.prediction_engine is None:
            logger.info("预测引擎未配置（无 db_session），跳过预测分析")
            return []

        predictions: list[dict] = []
        for item in collected:
            platform = item.get("platform", "")
            video_title = item.get("title") or item.get("post_id", "")
            if not video_title:
                continue

            # 构造预测引擎所需 current_stats
            current_stats = self._build_prediction_stats(item)
            hours_since_publish = self._calc_hours_since_publish(
                item.get("publish_date", "")
            )

            try:
                result = await self.prediction_engine.predict(
                    platform=platform,
                    video_title=video_title,
                    current_stats=current_stats,
                    hours_since_publish=hours_since_publish,
                )
                predictions.append(
                    {
                        "platform": platform,
                        "video_title": video_title,
                        "prediction": result,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - 单条预测失败不阻塞
                logger.warning(
                    "预测失败 platform=%s title=%s: %s",
                    platform,
                    video_title,
                    exc,
                )
        return predictions

    @staticmethod
    def _build_prediction_stats(item: dict) -> dict:
        """将采集数据转换为 PredictionEngine 所需的 current_stats 格式。

        兼容 API 采集（views/likes/comments/shares/retention_rate）
        与 RPA 采集（plays/likes/comments/shares/ctr/avg_duration）两种字段命名。

        Args:
            item: 采集到的单条视频数据。

        Returns:
            预测引擎所需的 current_stats dict：
            {plays, ctr5s, avg_duration_sec, engagement_rate}
        """
        # 播放量：优先 plays，其次 views
        plays = int(item.get("plays") or item.get("views") or 0)
        likes = int(item.get("likes") or 0)
        comments = int(item.get("comments") or 0)
        shares = int(item.get("shares") or 0)

        # 5s 完播率：优先 ctr，其次 retention_rate * 100
        ctr5s = float(item.get("ctr") or 0)
        if ctr5s <= 0:
            retention = float(item.get("retention_rate") or 0)
            # retention_rate 可能是 0~1 小数或百分比
            ctr5s = retention * 100 if 0 < retention <= 1 else retention

        # 平均播放时长（秒）
        avg_duration_sec = float(item.get("avg_duration") or 0)

        # 互动率 = (点赞 + 评论 + 分享) / 播放量 * 100
        engagement_rate = (
            round((likes + comments + shares) / max(plays, 1) * 100, 2)
            if plays > 0
            else 0.0
        )

        return {
            "plays": plays,
            "ctr5s": ctr5s,
            "avg_duration_sec": avg_duration_sec,
            "engagement_rate": engagement_rate,
        }

    @staticmethod
    def _calc_hours_since_publish(publish_date: str) -> float:
        """根据发布日期计算发布后小时数。

        Args:
            publish_date: 发布日期字符串（YYYY-MM-DD 或 YYYY-MM-DD HH:MM:SS）。

        Returns:
            发布后小时数；无法解析时返回默认值 24.0（对应 90% 置信度）。
        """
        if not publish_date:
            return _DEFAULT_HOURS_SINCE_PUBLISH
        try:
            # 尝试解析完整日期时间
            text = str(publish_date).strip()
            if len(text) >= 19:
                dt = datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S")
            else:
                dt = datetime.strptime(text[:10], "%Y-%m-%d")
            delta = datetime.now(timezone.utc) - dt.replace(tzinfo=timezone.utc)
            hours = delta.total_seconds() / 3600
            return max(hours, 0.0)
        except (ValueError, TypeError):
            return _DEFAULT_HOURS_SINCE_PUBLISH

    # ------------------------------------------------------------------
    # 飞书同步与 Telegram 推送（失败不阻塞主流程）
    # ------------------------------------------------------------------
    async def _sync_feishu_and_notify(
        self, collected: list[dict], user_id: str
    ) -> None:
        """数据采集完成后触发飞书同步与 Telegram 推送。

        飞书同步：调用 feishu_sync.sync_video_overview() 同步视频总览。
        Telegram 推送：按平台调用 notify_collection_result()。
        所有失败均静默处理，不阻塞主流程。

        Args:
            collected: 采集到的视频数据列表。
            user_id: 博主 ID。
        """
        if not collected:
            return

        # 飞书同步（失败不阻塞）
        try:
            config = self.feishu_config or feishu_sync.load_feishu_config()
            await feishu_sync.sync_video_overview(collected, config)
        except Exception as exc:  # noqa: BLE001
            logger.warning("飞书同步失败（不阻塞主流程）: %s", exc)

        # Telegram 采集结果推送（按平台分组，失败不阻塞）
        platform_groups: dict[str, list[dict]] = {}
        for item in collected:
            platform = item.get("platform", "unknown")
            platform_groups.setdefault(platform, []).append(item)

        for platform, items in platform_groups.items():
            try:
                latest = items[0] if items else {}
                stats_summary = {
                    "count": len(items),
                    "title": latest.get("title") or latest.get("post_id", ""),
                    "plays": int(
                        latest.get("plays") or latest.get("views") or 0
                    ),
                }
                await telegram_notifier.notify_collection_result(
                    platform, stats_summary
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Telegram 采集结果推送失败 platform=%s（不阻塞主流程）: %s",
                    platform,
                    exc,
                )

    async def _notify_viral_alerts(
        self, viral: list[dict], predictions: list[dict]
    ) -> None:
        """爆款检测时触发 Telegram 爆款告警。

        2σ 检测结果与预测引擎结果均可触发告警。
        失败静默处理，不阻塞主流程。

        Args:
            viral: 2σ 爆款检测结果列表。
            predictions: 预测引擎结果列表。
        """
        # 2σ 检测到的爆款触发告警
        for item in viral:
            if not item.get("is_viral"):
                continue
            platform = item.get("platform", "unknown")
            video_title = item.get("post_id", "")
            current_plays = int(item.get("engagement_rate", 0) * 10000)
            predicted_plays = 0
            try:
                await telegram_notifier.notify_viral_alert(
                    platform=platform,
                    video_title=video_title,
                    current_plays=current_plays,
                    predicted_plays=predicted_plays,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Telegram 爆款告警推送失败（不阻塞主流程）: %s", exc
                )

        # 预测引擎高潜力视频触发告警（预测层级达到银级以上）
        for pred in predictions:
            prediction = pred.get("prediction", {})
            tier = prediction.get("predicted_tier", "")
            # 银级及以上（2万+）视为爆款潜力
            high_potential_tiers = ("💎", "🥇", "🥈")
            if not any(tier.startswith(t) for t in high_potential_tiers):
                continue
            platform = pred.get("platform", "unknown")
            video_title = pred.get("video_title", "")
            current_plays = int(
                prediction.get("details", {}).get("cohort_ratio", 0)
            )
            predicted_plays = int(prediction.get("predicted_final_plays", 0))
            try:
                await telegram_notifier.notify_viral_alert(
                    platform=platform,
                    video_title=video_title,
                    current_plays=current_plays,
                    predicted_plays=predicted_plays,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Telegram 预测爆款告警推送失败（不阻塞主流程）: %s", exc
                )


__all__ = ["ReviewAgent"]
