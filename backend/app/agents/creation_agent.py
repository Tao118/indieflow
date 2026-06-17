"""创作 Agent：内容生成与脚本撰写。

CreationAgent 编排风格抽取、RAG 检索、多平台适配与敏感词检查，
输出各平台适配版本文案/脚本初稿，供博主审核微调。

Task 19 集成 ContentReviewer：生成初稿后调用 LLM self-review + 质量打分，
should_submit 为 False 时重新生成（最多 3 次），通过后才写入 state.creation_output。

Task 14 集成风格匹配开关：在 run 方法中检查 is_style_match_enabled，
若博主关闭风格匹配，跳过 RAG 检索与风格注入，使用通用 prompt。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.agents.base import BaseAgent
from app.agents.content_checker import ContentChecker
from app.agents.platform_adapter import PlatformAdapter
from app.agents.rag_retriever import RAGRetriever
from app.agents.style_learner import StyleLearner
from app.agents.style_profiler import StyleProfiler
from app.orchestrator.state import WorkflowState
from app.services.content_review import ContentReviewer
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)


class CreationAgent(BaseAgent):
    """创作 Agent。

    输入：确认的选题（state.topic_output）、博主风格 Profile、目标平台列表。
    输出：各平台适配版本文案/脚本初稿（state.creation_output），博主审核微调后确认。
    """

    name = "creation"
    description = "创作 Agent：内容生成与脚本撰写"

    # 质量自审未通过时最大重试次数（含首次生成）
    MAX_REVIEW_RETRIES: int = 3

    def __init__(
        self,
        user_id: Optional[int] = None,
        style_profiler: Optional[StyleProfiler] = None,
        rag_retriever: Optional[RAGRetriever] = None,
        platform_adapter: Optional[PlatformAdapter] = None,
        content_checker: Optional[ContentChecker] = None,
        llm_router: Optional[LLMRouter] = None,
        content_reviewer: Optional[ContentReviewer] = None,
        style_learner: Optional[StyleLearner] = None,
    ) -> None:
        """初始化创作 Agent。

        Args:
            user_id: 博主 ID，用于路由其自备 API Key。
            style_profiler: 风格抽取器（可注入便于测试）。
            rag_retriever: RAG 检索器（可注入便于测试）。
            platform_adapter: 平台适配器（可注入便于测试）。
            content_checker: 内容检查器（可注入便于测试）。
            llm_router: LLM 路由器（可注入便于测试）。
            content_reviewer: 内容自审器（可注入便于测试）。None 时使用默认实例；
                传入 ContentReviewer() 后会启用质量自审 + 重试逻辑。
            style_learner: 风格学习器（可注入便于测试）。用于检查风格匹配开关。
                None 时使用默认实例。
        """
        super().__init__(user_id=user_id)
        self.llm_router = llm_router or LLMRouter(user_id=user_id)
        self.style_profiler = style_profiler or StyleProfiler()
        self.rag_retriever = rag_retriever or RAGRetriever()
        self.platform_adapter = platform_adapter or PlatformAdapter(self.llm_router)
        self.content_checker = content_checker or ContentChecker(self.llm_router)
        # ContentReviewer 默认使用同一 llm_router；显式传 None 时仍创建默认实例
        # 以满足 Task 19 "生成内容后集成 ContentReviewer" 的要求。
        self.content_reviewer = content_reviewer or ContentReviewer(llm_router=self.llm_router)
        self.review_threshold: float = ContentReviewer.DEFAULT_THRESHOLD
        # Task 14：风格学习器，用于检查风格匹配开关
        self.style_learner = style_learner or StyleLearner()

    async def run(self, state: WorkflowState) -> WorkflowState:
        """执行创作逻辑。

        流程：
        1. 从 state.topic_output 获取确认的选题
        2. 检查风格匹配开关（Task 14）：
           - 开启：调用 style_profiler 抽取风格 + RAG 检索历史相似内容
           - 关闭：跳过风格抽取与 RAG 检索，使用通用 prompt
        3. 调用 platform_adapter 生成各平台适配版本
        4. 调用 content_checker 扫描敏感词
        5. 调用 content_reviewer.full_review 进行 LLM self-review + 质量打分；
           should_submit 为 False 时重新生成（最多 MAX_REVIEW_RETRIES 次）
        6. 更新 state.creation_output 并返回

        Args:
            state: 工作流状态。

        Returns:
            更新后的工作流状态（写入 creation_output）。
        """
        state = dict(state)  # 浅拷贝，避免修改入参
        errors: list[str] = state.get("errors") or []

        # 1. 获取确认的选题
        topic_output = state.get("topic_output") or {}
        if not topic_output:
            msg = "CreationAgent: state.topic_output 为空，无法创作"
            logger.warning(msg)
            errors.append(msg)
            state["errors"] = errors
            state["creation_output"] = {
                "platforms": {},
                "style_profile": {},
                "rag_context": "",
                "status": "failed",
            }
            return state

        # 解析目标平台：优先 topic_output.platforms，其次 state.platforms
        platforms = (
            topic_output.get("platforms")
            or state.get("platforms")
            or ["wechat", "xiaohongshu"]
        )
        user_id = state.get("user_id")

        # Task 14：检查风格匹配开关
        style_match_enabled = True
        if user_id is not None:
            try:
                style_match_enabled = await self.style_learner.is_style_match_enabled(
                    str(user_id)
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "is_style_match_enabled 检查失败，默认开启: %s", exc
                )
                style_match_enabled = True

        # 2. 抽取博主风格 Profile（仅在风格匹配开启时）
        style_profile: dict[str, Any] = {}
        style_prompt = ""
        if style_match_enabled:
            try:
                style_profile = (
                    await self.style_profiler.extract_profile(str(user_id))
                    if user_id is not None
                    else {}
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("StyleProfiler.extract_profile 失败: %s", exc)
                style_profile = {}
                errors.append(f"风格抽取失败: {exc}")

            style_prompt = await self.style_profiler.build_system_prompt(style_profile)
        else:
            logger.info(
                "CreationAgent: 用户 %s 已关闭风格匹配，跳过风格抽取",
                user_id,
            )
            # 使用通用 prompt
            style_prompt = (
                "你是一位内容创作者，请按照通用优质内容标准进行创作，"
                "保持内容清晰、结构合理、表达自然。"
            )

        # 3. RAG 检索历史相似内容（仅在风格匹配开启时）
        query = (
            topic_output.get("title")
            or topic_output.get("topic")
            or topic_output.get("summary")
            or ""
        )
        rag_context = ""
        if style_match_enabled and query and user_id is not None:
            try:
                retrieved = await self.rag_retriever.retrieve(
                    query=query, user_id=user_id, top_k=3
                )
                rag_context = await self.rag_retriever.build_context(retrieved)
            except Exception as exc:  # noqa: BLE001
                logger.warning("RAG 检索失败: %s", exc)
                errors.append(f"RAG 检索失败: {exc}")
        elif not style_match_enabled:
            logger.debug(
                "CreationAgent: 风格匹配已关闭，跳过 RAG 检索"
            )
        else:
            logger.debug("无 query 或 user_id，跳过 RAG 检索")

        # 4. 多平台适配生成（首轮：一次性生成全部平台）
        try:
            platform_contents = await self.platform_adapter.adapt(
                topic=dict(topic_output),
                style_prompt=style_prompt,
                rag_context=rag_context,
                platforms=list(platforms),
                llm_router=self.llm_router,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("PlatformAdapter.adapt 失败: %s", exc)
            platform_contents = {p: f"[平台 {p} 内容生成失败]" for p in platforms}
            errors.append(f"平台适配失败: {exc}")

        # 5. 敏感词检查 + 6. ContentReviewer 自审 + 重试
        platform_results: dict[str, dict[str, Any]] = {}
        for platform, content in platform_contents.items():
            review_result, final_content, check_result = await self._review_with_retry(
                content=content,
                platform=platform,
                topic_output=topic_output,
                style_profile=style_profile,
                style_prompt=style_prompt,
                rag_context=rag_context,
                errors=errors,
            )
            platform_results[platform] = {
                "content": final_content,
                "check": check_result,
                "review": review_result,
            }

        # 7. 更新 state.creation_output
        state["creation_output"] = {
            "platforms": platform_results,
            "style_profile": style_profile,
            "rag_context": rag_context,
            "style_match_enabled": style_match_enabled,
            "status": "draft",
        }
        state["stage"] = "creation"
        state["status"] = "awaiting_review"
        if errors:
            state["errors"] = errors
        return state

    async def _review_with_retry(
        self,
        content: str,
        platform: str,
        topic_output: dict[str, Any],
        style_profile: dict[str, Any],
        style_prompt: str,
        rag_context: str,
        errors: list[str],
    ) -> tuple[dict[str, Any], str, dict[str, Any]]:
        """对单平台内容执行敏感词检查 + 质量自审，未通过时重新生成。

        Args:
            content: 首轮生成的内容。
            platform: 平台名称。
            topic_output: 选题字典。
            style_profile: 博主风格画像。
            style_prompt: 风格 system prompt（用于重新生成）。
            rag_context: RAG 上下文（用于重新生成）。
            errors: 错误累积列表（重新生成失败时追加）。

        Returns:
            (review_result, final_content, check_result) 三元组。
            review_result 为最后一次 full_review 的结果；final_content 为最终采用的内容；
            check_result 为最后一次敏感词检查结果。
        """
        current_content = content
        review_result: dict[str, Any] = {}
        check_result: dict[str, Any] = {
            "passed": True,
            "flagged_words": [],
            "suggestions": [],
            "risk_level": "low",
            "reasons": [],
        }

        for attempt in range(1, self.MAX_REVIEW_RETRIES + 1):
            # 5. 敏感词检查（正则 + LLM 双重）
            try:
                check_result = await self.content_checker.full_check(
                    content=current_content,
                    platform=platform,
                    llm_router=self.llm_router,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("ContentChecker.full_check 失败 platform=%s: %s", platform, exc)
                check_result = {
                    "passed": True,
                    "flagged_words": [],
                    "suggestions": [],
                    "risk_level": "low",
                    "reasons": [f"检查失败已降级: {exc}"],
                }

            # 6. ContentReviewer 自审 + 质量打分
            try:
                review_result = await self.content_reviewer.full_review(
                    content=current_content,
                    topic=dict(topic_output),
                    style_profile=style_profile,
                    platform=platform,
                    llm_router=self.llm_router,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("ContentReviewer.full_review 失败 platform=%s: %s", platform, exc)
                review_result = {
                    "quality_scores": {"overall": 0.0},
                    "compliance_check": {"passed": True},
                    "platform_fit": {"passed": True},
                    "overall_pass": False,
                    "feedback": f"自审失败已降级: {exc}",
                }

            # 判定是否可提交
            if self.content_reviewer.should_submit(
                review_result, threshold=self.review_threshold
            ):
                logger.debug(
                    "CreationAgent 平台 %s 第 %d 次自审通过", platform, attempt
                )
                return review_result, current_content, check_result

            logger.info(
                "CreationAgent 平台 %s 第 %d/%d 次自审未通过，触发重新生成",
                platform,
                attempt,
                self.MAX_REVIEW_RETRIES,
            )

            # 未通过：重新生成（最后一次不再生成，直接返回当前结果）
            if attempt < self.MAX_REVIEW_RETRIES:
                try:
                    regenerated = await self.platform_adapter.adapt(
                        topic=dict(topic_output),
                        style_prompt=style_prompt,
                        rag_context=rag_context,
                        platforms=[platform],
                        llm_router=self.llm_router,
                    )
                    new_content = regenerated.get(platform, "")
                    if new_content:
                        current_content = new_content
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "CreationAgent 平台 %s 重新生成失败: %s", platform, exc
                    )
                    errors.append(f"平台 {platform} 重新生成失败: {exc}")
                    # 重新生成失败，直接返回当前版本
                    return review_result, current_content, check_result

        # 重试耗尽：保留最后版本，记录未通过
        logger.warning(
            "CreationAgent 平台 %s 自审 %d 次仍未通过，保留最后版本",
            platform,
            self.MAX_REVIEW_RETRIES,
        )
        errors.append(
            f"平台 {platform} 内容质量自审未通过（重试 {self.MAX_REVIEW_RETRIES} 次）"
        )
        return review_result, current_content, check_result
