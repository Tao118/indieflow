"""报告生成器：周/月报告 + LLM 爆款归因 + 行动建议。

负责：
- 汇总周/月数据生成结构化报告
- LLM 对比爆款 vs 非爆款内容生成归因
- 基于归因生成"下周多做 X 少做 Y"建议
- 将建议写入 Redis 供下轮选题 Agent 读取

Task 13 升级：集成 AttributionAnalyzer，在 generate_weekly / generate_monthly
中调用 AttributionAnalyzer.analyze 生成多维因子归因，并通过
AttributionAnalyzer.generate_action_plan 生成结构化行动建议。报告中新增
attribution 与 action_plan 字段。
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.agents.attribution_analyzer import AttributionAnalyzer
from app.memory.redis_client import RedisCache
from app.memory.repositories import ContentMetricRepository

logger = logging.getLogger(__name__)

# Redis 缓存 key 前缀：供选题 Agent 读取的复盘建议
TOPIC_FEEDBACK_KEY = "review:topic_suggestions"


class ReportGenerator:
    """复盘报告生成器。"""

    def __init__(
        self,
        repository: Optional[ContentMetricRepository] = None,
        redis_cache: Optional[RedisCache] = None,
        attribution_analyzer: Optional[AttributionAnalyzer] = None,
    ) -> None:
        """初始化报告生成器。

        Args:
            repository: 内容指标仓储。
            redis_cache: Redis 缓存实例，用于馈入选题 Agent。
            attribution_analyzer: 归因分析器实例。None 时使用默认实例
                （共享同一 redis_cache）。
        """
        self.repository = repository
        self.redis_cache = redis_cache or RedisCache()
        self.attribution_analyzer = attribution_analyzer or AttributionAnalyzer(
            redis_cache=self.redis_cache
        )

    async def generate_weekly(
        self,
        user_id: str,
        viral_contents: Optional[list[dict]] = None,
        normal_contents: Optional[list[dict]] = None,
        llm_router: Any = None,
    ) -> dict:
        """生成周报。

        Args:
            user_id: 博主 ID。
            viral_contents: 爆款内容列表（可选）。提供时将调用
                AttributionAnalyzer.analyze 生成归因。
            normal_contents: 非爆款内容列表（可选）。
            llm_router: LLM 调用器（可选）。提供时用于归因与行动建议生成。

        Returns:
            {"period": "weekly", "summary": {...}, "top_content": {...},
             "bottom_content": {...}, "insights": [...],
             "attribution": {...}, "action_plan": [...]}
        """
        return await self._generate_period(
            user_id, "weekly", days=7,
            viral_contents=viral_contents,
            normal_contents=normal_contents,
            llm_router=llm_router,
        )

    async def generate_monthly(
        self,
        user_id: str,
        viral_contents: Optional[list[dict]] = None,
        normal_contents: Optional[list[dict]] = None,
        llm_router: Any = None,
    ) -> dict:
        """生成月报。

        Args:
            user_id: 博主 ID。
            viral_contents: 爆款内容列表（可选）。提供时将调用
                AttributionAnalyzer.analyze 生成归因。
            normal_contents: 非爆款内容列表（可选）。
            llm_router: LLM 调用器（可选）。提供时用于归因与行动建议生成。

        Returns:
            {"period": "monthly", "summary": {...}, "top_content": {...},
             "bottom_content": {...}, "insights": [...],
             "attribution": {...}, "action_plan": [...]}
        """
        return await self._generate_period(
            user_id, "monthly", days=30,
            viral_contents=viral_contents,
            normal_contents=normal_contents,
            llm_router=llm_router,
        )

    async def generate_attribution(
        self,
        viral_content: dict,
        normal_content: dict,
        llm_router,
    ) -> dict:
        """LLM 对比爆款 vs 非爆款生成归因。

        Args:
            viral_content: 爆款内容信息。
            normal_content: 非爆款内容信息。
            llm_router: LLM 调用器，需提供 async call_llm(prompt) -> str。

        Returns:
            {"factors": [{"factor": "选题", "viral": "...", "normal": "...",
                          "impact": "high"}, ...], "conclusion": str}
        """
        prompt = self._build_attribution_prompt(viral_content, normal_content)
        text = await self._safe_llm_call(llm_router, prompt)
        if not text:
            return self._fallback_attribution(viral_content, normal_content)
        return self._parse_attribution(text, viral_content, normal_content)

    async def generate_suggestions(
        self,
        attribution: dict,
        llm_router,
    ) -> list[str]:
        """基于归因生成"下周多做 X 少做 Y"行动建议。

        Args:
            attribution: generate_attribution 返回的归因结果。
            llm_router: LLM 调用器。

        Returns:
            建议字符串列表。
        """
        prompt = self._build_suggestion_prompt(attribution)
        text = await self._safe_llm_call(llm_router, prompt)
        if not text:
            return self._fallback_suggestions(attribution)
        suggestions = [
            line.strip().lstrip("0123456789.-) ")
            for line in text.splitlines()
            if line.strip()
        ]
        return suggestions or self._fallback_suggestions(attribution)

    async def feed_back_to_topic_agent(self, suggestions: list[str]) -> None:
        """将建议写入 Redis 缓存，供下轮选题 Agent 读取。

        Args:
            suggestions: 行动建议列表。
        """
        payload = json.dumps(suggestions, ensure_ascii=False)
        try:
            await self.redis_cache._set(TOPIC_FEEDBACK_KEY, payload, ttl=86400)
            logger.info(
                "feed_back_to_topic_agent: 已写入 %d 条建议", len(suggestions)
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("feed_back_to_topic_agent 写入失败: %s", exc)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    async def _generate_period(
        self,
        user_id: str,
        period: str,
        days: int,
        viral_contents: Optional[list[dict]] = None,
        normal_contents: Optional[list[dict]] = None,
        llm_router: Any = None,
    ) -> dict:
        """生成周期报告的通用实现。

        当提供 viral_contents 与 normal_contents 时，调用
        AttributionAnalyzer.analyze 生成归因，并调用
        AttributionAnalyzer.generate_action_plan 生成行动建议，
        同时将建议写入 Redis 供下轮选题 Agent 读取。
        """
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)
        metrics = await self._fetch_metrics(user_id, start, end)

        if not metrics:
            return {
                "period": period,
                "summary": {
                    "total_posts": 0,
                    "total_views": 0,
                    "total_engagement": 0,
                    "avg_engagement_rate": 0.0,
                },
                "top_content": {},
                "bottom_content": {},
                "insights": ["本期无数据"],
                "attribution": {},
                "action_plan": [],
            }

        total_posts = len(metrics)
        total_views = sum(m["views"] for m in metrics)
        total_likes = sum(m["likes"] for m in metrics)
        total_comments = sum(m["comments"] for m in metrics)
        total_shares = sum(m["shares"] for m in metrics)
        total_engagement = total_likes + total_comments + total_shares
        rates = [self._rate(m) for m in metrics if m["views"] > 0]
        avg_rate = sum(rates) / len(rates) if rates else 0.0

        top = max(metrics, key=lambda m: self._rate(m))
        bottom = min(metrics, key=lambda m: self._rate(m))

        insights = self._build_insights(
            total_posts=total_posts,
            total_views=total_views,
            avg_rate=avg_rate,
            top=top,
            bottom=bottom,
        )

        # Task 13：集成 AttributionAnalyzer 生成归因与行动建议
        attribution: dict = {}
        action_plan: list[dict] = []
        if viral_contents and normal_contents:
            try:
                attribution = await self.attribution_analyzer.analyze(
                    viral_contents=viral_contents,
                    normal_contents=normal_contents,
                    llm_router=llm_router,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("AttributionAnalyzer.analyze 失败: %s", exc)
                attribution = {}

            if attribution:
                try:
                    action_plan = await self.attribution_analyzer.generate_action_plan(
                        attribution=attribution,
                        llm_router=llm_router,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("generate_action_plan 失败: %s", exc)
                    action_plan = []

                # 将建议写入 Redis 供下轮选题 Agent 读取
                try:
                    await self.attribution_analyzer.feed_to_topic_agent(action_plan)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("feed_to_topic_agent 失败: %s", exc)

        return {
            "period": period,
            "summary": {
                "total_posts": total_posts,
                "total_views": total_views,
                "total_likes": total_likes,
                "total_comments": total_comments,
                "total_shares": total_shares,
                "total_engagement": total_engagement,
                "avg_engagement_rate": avg_rate,
            },
            "top_content": self._content_brief(top),
            "bottom_content": self._content_brief(bottom),
            "insights": insights,
            "attribution": attribution,
            "action_plan": action_plan,
        }

    async def _fetch_metrics(
        self,
        user_id: str,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        """从仓储读取时间范围内的指标（dict 形式）。"""
        if self.repository is None:
            return []
        try:
            metrics = await self.repository.get_by_user_range(
                user_id, start=start, end=end
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("_fetch_metrics 查询失败: %s", exc)
            return []
        return [self._model_to_dict(m) for m in metrics]

    def _rate(self, metric: dict) -> float:
        """计算单条指标的互动率。"""
        views = float(metric.get("views", 0) or 0)
        if views <= 0:
            return 0.0
        likes = float(metric.get("likes", 0) or 0)
        comments = float(metric.get("comments", 0) or 0)
        shares = float(metric.get("shares", 0) or 0)
        return (likes + comments + shares) / views

    def _content_brief(self, metric: dict) -> dict:
        """生成内容摘要。"""
        return {
            "post_id": metric.get("post_id", ""),
            "platform": metric.get("platform", ""),
            "views": metric.get("views", 0),
            "likes": metric.get("likes", 0),
            "comments": metric.get("comments", 0),
            "shares": metric.get("shares", 0),
            "engagement_rate": self._rate(metric),
        }

    def _build_insights(
        self,
        total_posts: int,
        total_views: int,
        avg_rate: float,
        top: dict,
        bottom: dict,
    ) -> list[str]:
        """生成基础洞察（不依赖 LLM）。"""
        insights = [
            f"本期共发布 {total_posts} 条内容，累计播放 {total_views} 次",
            f"平均互动率 {avg_rate:.2%}",
            f"最佳内容互动率 {self._rate(top):.2%}（{top.get('platform', '')}）",
            f"最差内容互动率 {self._rate(bottom):.2%}（{bottom.get('platform', '')}）",
        ]
        return insights

    def _build_attribution_prompt(
        self,
        viral: dict,
        normal: dict,
    ) -> str:
        """构建归因分析提示词。"""
        return (
            "你是内容复盘专家。请对比以下爆款与普通内容，从选题、标题、开头、"
            "发布时间、配乐五个维度分析爆款因子。\n\n"
            f"爆款内容：{json.dumps(viral, ensure_ascii=False)}\n\n"
            f"普通内容：{json.dumps(normal, ensure_ascii=False)}\n\n"
            "请严格按 JSON 返回：\n"
            '{"factors": [{"factor": "选题", "viral": "...", "normal": "...", '
            '"impact": "high|medium|low"}, ...], "conclusion": "..."}'
        )

    def _build_suggestion_prompt(self, attribution: dict) -> str:
        """构建行动建议提示词。"""
        return (
            "基于以下爆款归因分析，生成 3-5 条具体的"
            '"下周多做 X 少做 Y" 行动建议，每条一行：\n\n'
            f"{json.dumps(attribution, ensure_ascii=False)}"
        )

    async def _safe_llm_call(self, llm_router, prompt: str) -> str:
        """安全调用 LLM，失败时返回空字符串。"""
        if llm_router is None:
            return ""
        try:
            if hasattr(llm_router, "call_llm"):
                return await llm_router.call_llm(prompt)
            if hasattr(llm_router, "ainvoke"):
                resp = await llm_router.ainvoke(prompt)
                return resp.content if hasattr(resp, "content") else str(resp)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 调用失败，降级处理: %s", exc)
        return ""

    def _parse_attribution(
        self,
        text: str,
        viral: dict,
        normal: dict,
    ) -> dict:
        """解析 LLM 返回的归因 JSON，失败时回退。"""
        try:
            data = json.loads(text)
            if isinstance(data, dict) and "factors" in data:
                return data
        except (json.JSONDecodeError, TypeError):
            pass
        return self._fallback_attribution(viral, normal)

    def _fallback_attribution(
        self,
        viral: dict,
        normal: dict,
    ) -> dict:
        """LLM 不可用时的降级归因。"""
        return {
            "factors": [
                {
                    "factor": "选题",
                    "viral": str(viral.get("topic", viral.get("post_id", ""))),
                    "normal": str(normal.get("topic", normal.get("post_id", ""))),
                    "impact": "high",
                },
                {
                    "factor": "标题",
                    "viral": str(viral.get("title", "")),
                    "normal": str(normal.get("title", "")),
                    "impact": "medium",
                },
                {
                    "factor": "开头",
                    "viral": str(viral.get("opening", "")),
                    "normal": str(normal.get("opening", "")),
                    "impact": "medium",
                },
                {
                    "factor": "发布时间",
                    "viral": str(viral.get("publish_time", "")),
                    "normal": str(normal.get("publish_time", "")),
                    "impact": "medium",
                },
                {
                    "factor": "配乐",
                    "viral": str(viral.get("bgm", "")),
                    "normal": str(normal.get("bgm", "")),
                    "impact": "low",
                },
            ],
            "conclusion": "LLM 不可用，已生成基础归因（基于字段对比）。",
        }

    def _fallback_suggestions(self, attribution: dict) -> list[str]:
        """LLM 不可用时的降级建议。"""
        suggestions: list[str] = []
        for factor in attribution.get("factors", []):
            if factor.get("impact") == "high":
                suggestions.append(
                    f"下周多做 {factor.get('viral', '')} 类"
                    f"{factor.get('factor', '')}，少做"
                    f" {factor.get('normal', '')} 类"
                )
        if not suggestions:
            suggestions.append("下周保持当前内容节奏，重点优化高互动率选题方向")
        return suggestions

    def _model_to_dict(self, metric) -> dict:
        """将 ORM 模型转为指标字典。"""
        return {
            "post_id": str(getattr(metric, "id", "")),
            "platform": getattr(metric, "platform", "unknown"),
            "views": int(getattr(metric, "views", 0) or 0),
            "likes": int(getattr(metric, "likes", 0) or 0),
            "comments": int(getattr(metric, "comments", 0) or 0),
            "shares": int(getattr(metric, "shares", 0) or 0),
            "retention_rate": float(getattr(metric, "retention_rate", 0.0) or 0.0),
            "fan_growth": int(getattr(metric, "fan_growth", 0) or 0),
            "recorded_at": getattr(metric, "recorded_at", None),
        }


__all__ = ["ReportGenerator", "TOPIC_FEEDBACK_KEY"]
