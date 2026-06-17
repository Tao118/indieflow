"""选题 Agent：热点挖掘与选题策划。

输入博主账号定位、历史爆款特征、竞品数据、平台 trending，
输出每日选题清单（含热度/竞争度/角度建议/脚本框架）。
博主确认后进入创作阶段。

Task 13 升级：在 run 方法中生成选题前先从 Redis 读取 review:topic_suggestions
（上周复盘建议），将建议注入选题生成 prompt（如"上周复盘建议：多做教程类、
少做盘点类"），实现复盘 → 选题的闭环反馈。
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from app.agents.base import BaseAgent
from app.agents.competitor_analyzer import CompetitorAnalyzer
from app.agents.topic_generator import TopicGenerator
from app.agents.trending_collector import TrendingCollector
from app.memory.redis_client import RedisCache
from app.orchestrator.state import WorkflowState
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)

# Redis 缓存 key：复盘 Agent 写入的选题建议
TOPIC_SUGGESTIONS_KEY = "review:topic_suggestions"


class TopicAgent(BaseAgent):
    """选题 Agent。

    工作流：
    1. 调用 TrendingCollector 采集 B站、公众号热搜
    2. 调用 CompetitorAnalyzer 采集竞品内容与评论区高频词
    3. 从 Redis 读取上周复盘建议（review:topic_suggestions）
    4. 调用 LLM 趋势语义聚合（使用 self.llm_router），注入复盘建议
    5. 基于历史爆款特征生成选题清单
    6. 按类型（教程/测评/vlog/盘点）调用模板生成分镜草稿
    7. 更新 state.topic_output 并返回
    """

    name = "topic"
    description = "选题 Agent：热点挖掘与选题策划"

    def __init__(
        self,
        user_id: Optional[int] = None,
        llm_router: Optional[LLMRouter] = None,
        trending_collector: Optional[TrendingCollector] = None,
        competitor_analyzer: Optional[CompetitorAnalyzer] = None,
        topic_generator: Optional[TopicGenerator] = None,
        redis_cache: Optional[RedisCache] = None,
    ) -> None:
        """初始化选题 Agent。

        Args:
            user_id: 博主 ID，用于路由其自备 API Key。
            llm_router: LLM 路由器。None 时根据 user_id 创建默认路由器。
            trending_collector: 热搜采集器，None 时创建默认实例。
            competitor_analyzer: 竞品分析器，None 时创建默认实例。
            topic_generator: 选题生成器，None 时创建默认实例。
            redis_cache: Redis 缓存实例，用于读取复盘建议。None 时使用全局单例。
        """
        super().__init__(user_id=user_id)
        self.llm_router: Any = llm_router if llm_router is not None else LLMRouter(user_id=user_id)
        self.trending_collector = trending_collector or TrendingCollector()
        self.competitor_analyzer = competitor_analyzer or CompetitorAnalyzer()
        self.topic_generator = topic_generator or TopicGenerator()
        self.redis_cache = redis_cache or RedisCache()

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行选题逻辑。

        Args:
            state: 工作流状态，应包含：
                - user_id: 博主 ID
                - positioning: 博主账号定位
                - style_profile: 历史爆款风格特征（可选）

        Returns:
            更新后的工作流状态，新增/更新 topic_output 字段：
                - topics: 选题清单
                - trending: 采集的热搜数据
                - competitor: 竞品分析结果
                - review_suggestions: 注入的复盘建议（如有）
                - status: 选题阶段状态
        """
        errors: list[str] = state.get("errors", []) if isinstance(state, dict) else []

        user_id = state.get("user_id") if isinstance(state, dict) else None
        user_id_str = str(user_id) if user_id is not None else "anonymous"

        # 博主账号定位与历史爆款特征
        positioning = state.get("positioning", {}) if isinstance(state, dict) else {}
        style_profile = state.get("style_profile") if isinstance(state, dict) else None

        # 0. 从 Redis 读取上周复盘建议（review:topic_suggestions）
        review_suggestions: list[str] = []
        try:
            review_suggestions = await self._fetch_review_suggestions()
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取复盘建议失败，降级为空: %s", exc)
            errors.append(f"读取复盘建议失败: {exc}")

        # 1. 采集平台热搜
        try:
            trending = await self.trending_collector.collect_all()
        except Exception as exc:  # noqa: BLE001
            logger.warning("热搜采集异常，降级为空: %s", exc)
            trending = {"bilibili": [], "wechat": [], "xiaohongshu": []}
            errors.append(f"trending_collector 失败: {exc}")

        # 2. 采集竞品内容与评论区高频词
        platforms = list(positioning.get("platforms", ["bilibili"])) if isinstance(positioning, dict) else ["bilibili"]
        try:
            competitor = await self.competitor_analyzer.analyze(
                user_id=user_id_str, platforms=platforms
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("竞品分析异常，降级为空: %s", exc)
            competitor = {"competitor_contents": [], "comment_keywords": []}
            errors.append(f"competitor_analyzer 失败: {exc}")

        # 3 & 4 & 5. 调用 LLM 聚合趋势、生成选题清单、填充分镜草稿
        #    若有复盘建议，将其注入选题生成 prompt
        try:
            topics = await self.topic_generator.generate(
                trending=trending,
                competitor=competitor,
                style_profile=style_profile,
                llm_router=self.llm_router,
                review_suggestions=review_suggestions,
            )
        except TypeError:
            # 兼容未升级的 TopicGenerator（不支持 review_suggestions 参数）
            try:
                topics = await self.topic_generator.generate(
                    trending=trending,
                    competitor=competitor,
                    style_profile=style_profile,
                    llm_router=self.llm_router,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("选题生成异常，降级为占位选题: %s", exc)
                topics = []
                errors.append(f"topic_generator 失败: {exc}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("选题生成异常，降级为占位选题: %s", exc)
            topics = []
            errors.append(f"topic_generator 失败: {exc}")

        # 6. 更新 state.topic_output
        topic_output = {
            "topics": topics,
            "trending": trending,
            "competitor": competitor,
            "positioning": positioning,
            "review_suggestions": review_suggestions,
            "status": "pending_approval",
            "message": "选题清单已生成，等待博主确认后进入创作阶段",
        }

        state["topic_output"] = topic_output
        state["stage"] = "topic"
        if errors:
            state["errors"] = errors
        return state

    async def _fetch_review_suggestions(self) -> list[str]:
        """从 Redis 读取复盘建议（review:topic_suggestions）。

        Returns:
            建议字符串列表。未命中或解析失败时返回空列表。
        """
        raw = await self.redis_cache._get(TOPIC_SUGGESTIONS_KEY)
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("复盘建议 JSON 解析失败: %s", raw[:100])
            return []
        if isinstance(data, list):
            return [str(item) for item in data if item]
        return []


__all__ = ["TopicAgent"]
