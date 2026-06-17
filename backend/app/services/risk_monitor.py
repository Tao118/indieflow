"""风险监控：平台 API 健康检查、异常检测与告警。

RiskMonitor 维护各平台调用统计（成功 / 失败 / 延迟），定期检查 API 健康状态，
检测异常模式（频繁失败、被封迹象），并汇总风险报告。告警当前仅记录日志，
后续可接入通知系统（飞书 / 邮件 / 短信）。

调用方（FallbackExecutor / RPAController / Celery 任务）通过 record_call 上报每次
平台调用的结果与延迟，RiskMonitor 据此计算成功率与平均延迟。
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from typing import Any, Optional

logger = logging.getLogger(__name__)


class RiskMonitor:
    """风险监控器。"""

    # 健康判定阈值：成功率低于此值视为不健康
    HEALTH_SUCCESS_RATE_THRESHOLD: float = 0.9
    # 健康判定阈值：平均延迟（秒）高于此值视为不健康
    HEALTH_AVG_LATENCY_THRESHOLD: float = 3.0
    # 异常检测：最近 N 次调用窗口
    ANOMALY_WINDOW: int = 20
    # 异常检测：窗口内失败率高于此值视为频繁失败
    ANOMALY_FAILURE_RATE: float = 0.5
    # 异常检测：连续失败次数达到此值视为被封迹象
    ANOMALY_CONSECUTIVE_FAILURES: int = 5
    # 风险等级阈值
    OVERALL_RISK_HIGH: float = 0.7
    OVERALL_RISK_MEDIUM: float = 0.4

    def __init__(self) -> None:
        """初始化风险监控器，准备各平台统计结构。"""
        # 每平台调用记录：deque[(timestamp, success: bool, latency: float)]
        self._call_records: dict[str, deque[tuple[float, bool, float]]] = defaultdict(deque)
        # 每平台连续失败计数
        self._consecutive_failures: dict[str, int] = defaultdict(int)
        # 告警历史
        self._alerts: list[dict[str, Any]] = []

    def record_call(
        self,
        platform: str,
        success: bool,
        latency: float,
    ) -> None:
        """记录一次平台调用结果。

        Args:
            platform: 平台名称。
            success: 是否成功。
            latency: 调用延迟（秒）。
        """
        records = self._call_records[platform]
        records.append((time.time(), success, latency))
        # 限制窗口大小
        while len(records) > self.ANOMALY_WINDOW * 2:
            records.popleft()
        # 更新连续失败计数
        if success:
            self._consecutive_failures[platform] = 0
        else:
            self._consecutive_failures[platform] += 1

    async def check_api_health(self, platform: str) -> dict[str, Any]:
        """检查平台 API 健康状态（成功率、响应时间）。

        Args:
            platform: 平台名称。

        Returns:
            {
                "platform": str,
                "healthy": bool,
                "success_rate": float,   # 0.0-1.0
                "avg_latency": float,    # 秒
                "sample_size": int,      # 样本数
            }
            无调用记录时返回 healthy=True, success_rate=1.0, avg_latency=0.0。
        """
        records = list(self._call_records.get(platform, []))
        if not records:
            return {
                "platform": platform,
                "healthy": True,
                "success_rate": 1.0,
                "avg_latency": 0.0,
                "sample_size": 0,
            }
        sample = records[-self.ANOMALY_WINDOW :]
        success_count = sum(1 for _, success, _ in sample if success)
        success_rate = success_count / len(sample) if sample else 1.0
        avg_latency = (
            sum(latency for _, _, latency in sample) / len(sample) if sample else 0.0
        )
        healthy = (
            success_rate >= self.HEALTH_SUCCESS_RATE_THRESHOLD
            and avg_latency <= self.HEALTH_AVG_LATENCY_THRESHOLD
        )
        return {
            "platform": platform,
            "healthy": healthy,
            "success_rate": round(success_rate, 4),
            "avg_latency": round(avg_latency, 4),
            "sample_size": len(sample),
        }

    async def detect_anomaly(self, platform: str) -> Optional[dict[str, Any]]:
        """检测异常模式（频繁失败、被封迹象）。

        Args:
            platform: 平台名称。

        Returns:
            异常 dict 或 None（无异常）：
                {
                    "platform": str,
                    "anomaly_type": "frequent_failures" | "signs_of_ban" | "high_latency",
                    "severity": "low" | "medium" | "high",
                    "recommendation": str,
                }
        """
        records = list(self._call_records.get(platform, []))
        consecutive = self._consecutive_failures.get(platform, 0)

        # 被封迹象：连续失败次数达标
        if consecutive >= self.ANOMALY_CONSECUTIVE_FAILURES:
            return {
                "platform": platform,
                "anomaly_type": "signs_of_ban",
                "severity": "high",
                "recommendation": (
                    f"平台 {platform} 连续 {consecutive} 次调用失败，疑似被封，"
                    "建议立即暂停 RPA 操作并切换至 manual 通道"
                ),
            }

        if not records:
            return None

        sample = records[-self.ANOMALY_WINDOW :]
        if not sample:
            return None

        # 频繁失败：窗口内失败率过高
        failure_count = sum(1 for _, success, _ in sample if not success)
        failure_rate = failure_count / len(sample)
        if failure_rate >= self.ANOMALY_FAILURE_RATE:
            severity = "high" if failure_rate >= 0.7 else "medium"
            return {
                "platform": platform,
                "anomaly_type": "frequent_failures",
                "severity": severity,
                "recommendation": (
                    f"平台 {platform} 最近 {len(sample)} 次调用失败率 "
                    f"{failure_rate:.0%}，建议降低 RPA 频率并检查 API 健康状态"
                ),
            }

        # 高延迟：平均延迟超阈值
        avg_latency = sum(latency for _, _, latency in sample) / len(sample)
        if avg_latency > self.HEALTH_AVG_LATENCY_THRESHOLD * 2:
            return {
                "platform": platform,
                "anomaly_type": "high_latency",
                "severity": "low",
                "recommendation": (
                    f"平台 {platform} 平均延迟 {avg_latency:.2f}s 偏高，"
                    "建议检查网络或限流策略"
                ),
            }

        return None

    async def get_risk_report(self) -> dict[str, Any]:
        """汇总各平台风险状态。

        Returns:
            {
                "platforms": [
                    {
                        "platform": str,
                        "healthy": bool,
                        "success_rate": float,
                        "avg_latency": float,
                        "anomaly": Optional[dict],
                    },
                    ...
                ],
                "overall_risk": "low" | "medium" | "high",
                "recommendations": list[str],
            }
        """
        platforms: list[dict[str, Any]] = []
        recommendations: list[str] = []
        # 风险评分：0.0-1.0，越高越危险
        risk_scores: list[float] = []

        for platform in sorted(self._call_records.keys()):
            health = await self.check_api_health(platform)
            anomaly = await self.detect_anomaly(platform)
            platforms.append(
                {
                    "platform": platform,
                    "healthy": health["healthy"],
                    "success_rate": health["success_rate"],
                    "avg_latency": health["avg_latency"],
                    "sample_size": health.get("sample_size", 0),
                    "anomaly": anomaly,
                }
            )
            if anomaly is not None:
                recommendations.append(anomaly["recommendation"])
                if anomaly["severity"] == "high":
                    risk_scores.append(1.0)
                elif anomaly["severity"] == "medium":
                    risk_scores.append(0.5)
                else:
                    risk_scores.append(0.2)
            else:
                # 无异常时按成功率反推风险
                risk_scores.append(max(0.0, 1.0 - health["success_rate"]))

        if risk_scores:
            avg_risk = sum(risk_scores) / len(risk_scores)
        else:
            avg_risk = 0.0

        if avg_risk >= self.OVERALL_RISK_HIGH:
            overall = "high"
        elif avg_risk >= self.OVERALL_RISK_MEDIUM:
            overall = "medium"
        else:
            overall = "low"

        return {
            "platforms": platforms,
            "overall_risk": overall,
            "risk_score": round(avg_risk, 4),
            "recommendations": recommendations,
        }

    async def alert(self, message: str, severity: str = "medium") -> None:
        """发送告警（占位：记录日志，后续接通知系统）。

        Args:
            message: 告警内容。
            severity: 严重程度（low / medium / high）。
        """
        alert_record = {
            "timestamp": time.time(),
            "severity": severity,
            "message": message,
        }
        self._alerts.append(alert_record)
        if severity == "high":
            logger.error("[RiskMonitor Alert][high] %s", message)
        elif severity == "medium":
            logger.warning("[RiskMonitor Alert][medium] %s", message)
        else:
            logger.info("[RiskMonitor Alert][low] %s", message)

    def get_alerts(self) -> list[dict[str, Any]]:
        """获取告警历史（主要用于测试与监控）。"""
        return list(self._alerts)

    def reset(self) -> None:
        """清空所有统计与告警（主要用于测试）。"""
        self._call_records.clear()
        self._consecutive_failures.clear()
        self._alerts.clear()
