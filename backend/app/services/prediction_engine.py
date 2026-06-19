"""视频播放量预测引擎。

基于同期对比模型预测视频最终播放量：
预测最终 = 当前播放 × 同期倍率中位数 × CTR修正 × 互动修正 × 均时长修正

核心思路：
- 从同平台历史视频中，找到同一发布时长（如 2.3h）时的播放量，
  计算它们到最终播放的倍率中位数
- 用当前视频的 CTR / 互动率 / 均时长与同期视频做百分位对比，
  优秀者获得加成，落后则打折
- 跨平台数据独立计算，按 platform 字段分组查询，不混用

置信度规则：
- < 2h → 25%
- ≥ 24h → 90%
- 中间线性插值

层级分级：
- 💎 10万+
- 🥇 5-10万
- 🥈 2-5万
- 🥉 1-2万
- 📦 <1万
"""
from __future__ import annotations

import logging
import statistics
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.models import VideoTracking
from app.memory.repositories import VideoTrackingRepository

logger = logging.getLogger(__name__)


# 预测层级常量
TIER_DIAMOND = "💎 10万+"
TIER_GOLD = "🥇 5-10万"
TIER_SILVER = "🥈 2-5万"
TIER_BRONZE = "🥉 1-2万"
TIER_BOX = "📦 <1万"

# 置信度边界
CONFIDENCE_MIN = 0.25  # < 2h
CONFIDENCE_MAX = 0.90  # >= 24h
CONFIDENCE_LOW_HOURS = 2.0
CONFIDENCE_HIGH_HOURS = 24.0

# 同期数据最少条数（低于此值降级）
MIN_COHORT_SIZE = 3


class PredictionEngine:
    """视频播放量预测引擎。

    通过注入 AsyncSession 操作数据库，按 platform 字段独立查询历史数据。
    跨平台数据不混用，每个平台独立计算同期倍率与修正因子。
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.tracking_repo = VideoTrackingRepository(session)

    async def predict(
        self,
        platform: str,
        video_title: str,
        current_stats: dict,
        hours_since_publish: float,
    ) -> dict:
        """预测视频最终播放量。

        Args:
            platform: 平台标识 (douyin / xiaohongshu / bilibili)
            video_title: 视频标题
            current_stats: 当前统计 {
                plays: 当前播放量,
                ctr5s: 5秒完播率,
                avg_duration_sec: 平均播放时长,
                engagement_rate: 互动率,
            }
            hours_since_publish: 发布后小时数

        Returns:
            {
                predicted_final_plays: 预测最终播放量,
                predicted_tier: 预测层级,
                confidence: 置信度,
                details: 详细信息
            }
        """
        # 提取当前统计，处理 None 值
        current_plays = int(current_stats.get("plays") or 0)
        ctr5s = float(current_stats.get("ctr5s") or 0)
        avg_duration = float(current_stats.get("avg_duration_sec") or 0)
        engagement_rate = float(current_stats.get("engagement_rate") or 0)

        # 获取同期对比数据（跨平台独立查询）
        median_ratio, peers = await self._get_cohort_data(
            platform, video_title, hours_since_publish
        )

        # 判断是否降级
        degraded = len(peers) < MIN_COHORT_SIZE

        if degraded:
            # 历史数据不足，使用简单倍率 1.0 降级
            median_ratio = 1.0
            logger.warning(
                "同期数据不足（%d条 < %d），平台=%s 使用降级倍率 1.0",
                len(peers),
                MIN_COHORT_SIZE,
                platform,
            )

        # 收集同期视频的质量指标（过滤掉 0 值）
        peer_ctrs = [
            p["ctr5s"] for p in peers if p.get("ctr5s") and p["ctr5s"] > 0
        ]
        peer_engs = [
            p["engagement_rate"]
            for p in peers
            if p.get("engagement_rate") and p["engagement_rate"] > 0
        ]
        peer_durs = [
            p["avg_duration_sec"]
            for p in peers
            if p.get("avg_duration_sec") and p["avg_duration_sec"] > 0
        ]

        # 计算修正因子
        ctr_mod, ctr_pctile = self._calculate_ctr_modifier(ctr5s, peer_ctrs)
        eng_mod, eng_pctile = self._calculate_engagement_modifier(
            engagement_rate, peer_engs
        )
        dur_mod, dur_pctile = self._calculate_duration_modifier(
            avg_duration, peer_durs
        )

        # 计算修正后倍率
        adjusted_ratio = median_ratio * ctr_mod * eng_mod * dur_mod

        # 预测最终播放量
        predicted_final_plays = int(current_plays * adjusted_ratio)

        # 计算置信度
        confidence = self._calculate_confidence(hours_since_publish)

        # 分级
        tier = self._classify_tier(predicted_final_plays)

        return {
            "predicted_final_plays": predicted_final_plays,
            "predicted_tier": tier,
            "confidence": round(confidence, 4),
            "details": {
                "cohort_ratio": round(median_ratio, 4),
                "ctr_modifier": round(ctr_mod, 4),
                "engagement_modifier": round(eng_mod, 4),
                "duration_modifier": round(dur_mod, 4),
                "adjusted_ratio": round(adjusted_ratio, 4),
                "peer_count": len(peers),
                "ctr_percentile": (
                    round(ctr_pctile, 4) if ctr_pctile is not None else None
                ),
                "engagement_percentile": (
                    round(eng_pctile, 4) if eng_pctile is not None else None
                ),
                "duration_percentile": (
                    round(dur_pctile, 4) if dur_pctile is not None else None
                ),
                "degraded": degraded,
                "platform": platform,
                "hours_since_publish": hours_since_publish,
            },
        }

    async def _get_cohort_data(
        self,
        platform: str,
        video_title: str,
        hours_since_publish: float,
    ) -> tuple[float, list[dict]]:
        """从同平台历史视频中获取同期对比数据。

        查找同一发布时长时各历史视频的播放量，计算它们到最终播放的倍率。
        跨平台数据独立查询，不混用。

        Returns:
            (median_ratio, peers) 其中 peers 含每条参考视频的指标
        """
        # 查询同平台所有追踪记录（跨平台独立）
        all_records = await self.tracking_repo.get_by_platform(
            platform, limit=2000
        )

        # 按视频标题分组，排除当前视频
        video_groups: dict[str, list[VideoTracking]] = {}
        for record in all_records:
            if record.video_title == video_title:
                continue
            video_groups.setdefault(record.video_title, []).append(record)

        # 容差：±25% 或 ±1h，取大者
        tolerance = max(1.0, hours_since_publish * 0.25)

        peers: list[dict] = []
        ratios: list[float] = []

        for title, records in video_groups.items():
            if len(records) < 2:
                # 至少需要 2 条记录才能计算倍率
                continue

            # 找最接近当前时间点的记录
            closest = min(
                records,
                key=lambda r: abs(r.hours_since_publish - hours_since_publish),
            )
            closest_h = closest.hours_since_publish

            # 检查是否在容差范围内
            if abs(closest_h - hours_since_publish) > tolerance:
                continue

            closest_plays = closest.plays
            if closest_plays <= 0:
                continue

            # 最终播放量 = 该视频所有记录中的最大播放量
            final_plays = max(r.plays for r in records)

            ratio = final_plays / closest_plays

            ratios.append(ratio)
            peers.append(
                {
                    "video_title": title,
                    "plays_at_hour": closest_plays,
                    "final_plays": final_plays,
                    "ratio": ratio,
                    "ctr5s": closest.ctr5s or 0,
                    "engagement_rate": closest.engagement_rate or 0,
                    "avg_duration_sec": closest.avg_duration_sec or 0,
                    "at_hour": closest_h,
                }
            )

        if not ratios:
            return 0.0, []

        # 使用 statistics.median 计算中位数（抗异常值）
        median_ratio = statistics.median(ratios)
        return median_ratio, peers

    def _calculate_ctr_modifier(
        self, ctr5s: float, peer_ctrs: list[float]
    ) -> tuple[float, Optional[float]]:
        """计算 CTR 修正因子。

        当前视频 CTR 与同期视频 CTR 做百分位对比，优秀者获得加成，落后则打折。
        同期数据不足（<2条）时回退到绝对阈值。

        Returns:
            (modifier, percentile) percentile 为 None 时表示使用绝对阈值降级
        """
        if peer_ctrs and len(peer_ctrs) >= 2:
            # 简单排序百分位：低于当前值的比例
            percentile = sum(1 for c in peer_ctrs if c < ctr5s) / len(peer_ctrs)
            if percentile >= 0.8:
                return 1.25, percentile
            elif percentile >= 0.6:
                return 1.1, percentile
            elif percentile >= 0.4:
                return 1.0, percentile
            elif percentile >= 0.2:
                return 0.85, percentile
            else:
                return 0.65, percentile
        else:
            # 同期数据不足，回退到绝对阈值
            if ctr5s >= 50:
                return 1.15, None
            elif ctr5s >= 40:
                return 1.0, None
            elif ctr5s >= 30:
                return 0.85, None
            elif ctr5s >= 20:
                return 0.7, None
            else:
                return 0.5, None

    def _calculate_engagement_modifier(
        self, engagement_rate: float, peer_engs: list[float]
    ) -> tuple[float, Optional[float]]:
        """计算互动率修正因子。

        当前视频互动率与同期视频做百分位对比。
        同期数据不足（<2条）时回退到绝对阈值。

        Returns:
            (modifier, percentile) percentile 为 None 时表示使用绝对阈值降级
        """
        if peer_engs and len(peer_engs) >= 2:
            percentile = sum(1 for e in peer_engs if e < engagement_rate) / len(
                peer_engs
            )
            if percentile >= 0.8:
                return 1.25, percentile
            elif percentile >= 0.6:
                return 1.1, percentile
            elif percentile >= 0.4:
                return 1.0, percentile
            elif percentile >= 0.2:
                return 0.85, percentile
            else:
                return 0.65, percentile
        else:
            # 绝对阈值降级
            if engagement_rate >= 8:
                return 1.2, None
            elif engagement_rate >= 5:
                return 1.1, None
            elif engagement_rate >= 3:
                return 1.0, None
            elif engagement_rate >= 1.5:
                return 0.85, None
            else:
                return 0.7, None

    def _calculate_duration_modifier(
        self, avg_duration: float, peer_durs: list[float]
    ) -> tuple[float, Optional[float]]:
        """计算平均播放时长修正因子。

        当前视频平均播放时长与同期视频做百分位对比。
        同期数据不足（<2条）时不影响（1.0）。

        Returns:
            (modifier, percentile) percentile 为 None 时表示无参考
        """
        if peer_durs and len(peer_durs) >= 2:
            percentile = sum(1 for d in peer_durs if d < avg_duration) / len(
                peer_durs
            )
            if percentile >= 0.8:
                return 1.2, percentile
            elif percentile >= 0.6:
                return 1.1, percentile
            elif percentile >= 0.4:
                return 1.0, percentile
            elif percentile >= 0.2:
                return 0.9, percentile
            else:
                return 0.75, percentile
        else:
            # 无参考时不影响
            return 1.0, None

    def _calculate_confidence(self, hours_since_publish: float) -> float:
        """计算时间置信度。

        < 2h → 25%
        ≥ 24h → 90%
        中间线性插值
        """
        if hours_since_publish < CONFIDENCE_LOW_HOURS:
            return CONFIDENCE_MIN
        if hours_since_publish >= CONFIDENCE_HIGH_HOURS:
            return CONFIDENCE_MAX
        # 线性插值: 2h → 0.25, 24h → 0.90
        ratio = (hours_since_publish - CONFIDENCE_LOW_HOURS) / (
            CONFIDENCE_HIGH_HOURS - CONFIDENCE_LOW_HOURS
        )
        return CONFIDENCE_MIN + ratio * (CONFIDENCE_MAX - CONFIDENCE_MIN)

    def _classify_tier(self, predicted_plays: int) -> str:
        """预测层级分级。

        💎 10万+
        🥇 5-10万
        🥈 2-5万
        🥉 1-2万
        📦 <1万
        """
        if predicted_plays >= 100000:
            return TIER_DIAMOND
        elif predicted_plays >= 50000:
            return TIER_GOLD
        elif predicted_plays >= 20000:
            return TIER_SILVER
        elif predicted_plays >= 10000:
            return TIER_BRONZE
        else:
            return TIER_BOX
