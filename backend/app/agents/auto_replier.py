"""自动回复器：常规提问的 FAQ 检索 + LLM 生成回复。

AutoReplier 对常规提问（routine_question）意图的评论：
1. 通过 EmbeddingService 向量相似度语义检索 FAQ 知识库
2. 调用 LLM 生成自然回复（注入 FAQ 答案作为参考）
3. 通过 PlatformRegistry 调用平台适配器回复评论

LLM 失败时降级为直接返回 FAQ 答案或占位回复。
"""
from __future__ import annotations

import logging
import math
from typing import Any, Optional

from app.memory.embedding import EmbeddingService
from app.platforms.registry import PlatformRegistry

logger = logging.getLogger(__name__)


class AutoReplier:
    """常规提问自动回复器。

    FAQ 检索使用 EmbeddingService 计算余弦相似度（语义匹配，非关键词匹配），
    命中阈值以上的 FAQ 答案作为参考注入 LLM 生成自然回复。
    """

    # FAQ 知识库（语义检索的源数据）
    FAQ_KNOWLEDGE: list[dict[str, str]] = [
        {
            "question": "在哪买",
            "answer": "商品链接在评论区置顶，也可以私信博主获取购买渠道。",
        },
        {
            "question": "价格多少",
            "answer": "具体价格请见评论区置顶链接，不同规格价格略有差异。",
        },
        {
            "question": "怎么使用",
            "answer": "使用方法已在上文中详细说明，如仍有疑问可私信博主获取图文教程。",
        },
        {
            "question": "更新频率",
            "answer": "博主每周更新 2-3 条内容，记得关注不错过最新内容。",
        },
        {
            "question": "同款推荐",
            "answer": "同款及替代品推荐已整理在评论区置顶，欢迎参考。",
        },
        {
            "question": "合作方式",
            "answer": "商务合作请私信博主或查看主页联系方式，会有专人对接。",
        },
    ]

    # FAQ 命中阈值（余弦相似度）
    FAQ_SIMILARITY_THRESHOLD: float = 0.6

    def __init__(
        self,
        embedding_service: Optional[EmbeddingService] = None,
        registry: Optional[Any] = None,
    ) -> None:
        """初始化自动回复器。

        Args:
            embedding_service: EmbeddingService 实例。None 时使用全局单例。
            registry: PlatformRegistry 类或实例。None 时使用全局 registry。
        """
        self.embedding_service = embedding_service or EmbeddingService()
        self.registry = registry or PlatformRegistry
        # FAQ 向量缓存（首次检索时惰性计算）
        self._faq_vectors: Optional[list[list[float]]] = None

    async def reply(
        self,
        comment: dict[str, Any],
        intent: dict[str, Any],
        llm_router: Any,
    ) -> str:
        """对常规提问评论生成回复。

        流程：
        1. 从 comment.content 提取问题
        2. faq_search 语义检索 FAQ
        3. generate_reply 调用 LLM 生成自然回复
        4. 返回回复文本（不直接发布，发布由 post_reply 完成）

        Args:
            comment: 评论 dict（含 content / platform / post_id / comment_id 等）。
            intent: 意图分类结果（含 intent / confidence / extracted_info）。
            llm_router: LLM 路由器。

        Returns:
            回复文本字符串。LLM 失败时降级为 FAQ 答案或占位回复。
        """
        content = comment.get("content", "") if isinstance(comment, dict) else ""
        if not content:
            return "感谢您的评论！"

        # 1. FAQ 语义检索
        faq_answer: Optional[str] = None
        try:
            faq_answer = await self.faq_search(content)
        except Exception as exc:  # noqa: BLE001
            logger.warning("FAQ 检索失败，降级: %s", exc)
            faq_answer = None

        # 2. LLM 生成回复
        try:
            reply_text = await self.generate_reply(comment, faq_answer, llm_router)
            if reply_text and reply_text.strip():
                return reply_text.strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 生成回复失败，降级: %s", exc)

        # 3. 降级：FAQ 答案或占位
        if faq_answer:
            return faq_answer
        return "感谢您的评论，博主会尽快回复您～"

    async def faq_search(self, question: str) -> Optional[str]:
        """语义检索 FAQ 知识库。

        使用 EmbeddingService 计算问题与 FAQ 问题的向量相似度，
        返回相似度最高且超过阈值的 FAQ 答案。

        Args:
            question: 用户问题文本。

        Returns:
            匹配的 FAQ 答案；未命中阈值时返回 None。
        """
        if not question or not question.strip():
            return None
        if not self.FAQ_KNOWLEDGE:
            return None

        # 惰性计算 FAQ 向量缓存
        if self._faq_vectors is None:
            try:
                faq_questions = [item["question"] for item in self.FAQ_KNOWLEDGE]
                self._faq_vectors = await self.embedding_service.embed_batch(faq_questions)
            except Exception as exc:  # noqa: BLE001
                logger.warning("FAQ 向量化失败，降级为 None: %s", exc)
                self._faq_vectors = []
                return None

        if not self._faq_vectors:
            return None

        # 计算问题向量
        try:
            question_vec = await self.embedding_service.embed_text(question)
        except Exception as exc:  # noqa: BLE001
            logger.warning("问题向量化失败: %s", exc)
            return None

        # 计算余弦相似度，取最高
        best_score = -1.0
        best_idx = -1
        for idx, faq_vec in enumerate(self._faq_vectors):
            score = _cosine_similarity(question_vec, faq_vec)
            if score > best_score:
                best_score = score
                best_idx = idx

        if best_idx < 0 or best_score < self.FAQ_SIMILARITY_THRESHOLD:
            logger.debug(
                "FAQ 未命中 question=%s best_score=%.3f threshold=%.2f",
                question[:50],
                best_score,
                self.FAQ_SIMILARITY_THRESHOLD,
            )
            return None

        logger.debug(
            "FAQ 命中 question=%s idx=%d score=%.3f",
            question[:50],
            best_idx,
            best_score,
        )
        return self.FAQ_KNOWLEDGE[best_idx]["answer"]

    async def generate_reply(
        self,
        comment: dict[str, Any],
        faq_answer: Optional[str],
        llm_router: Any,
    ) -> str:
        """调用 LLM 生成自然回复。

        Args:
            comment: 评论 dict。
            faq_answer: FAQ 检索到的参考答案，可为 None。
            llm_router: LLM 路由器。

        Returns:
            LLM 生成的回复文本；LLM 失败时返回空串（触发上层降级）。
        """
        content = comment.get("content", "") if isinstance(comment, dict) else ""
        prompt = self._build_reply_prompt(content, faq_answer)

        raw = await self._call_llm(llm_router, prompt)
        if not raw:
            return ""
        return raw.strip()

    async def post_reply(
        self,
        platform: str,
        post_id: str,
        comment_id: str,
        reply: str,
        access_token: str = "",
    ) -> dict[str, Any]:
        """调用平台适配器发布回复。

        Args:
            platform: 平台名称。
            post_id: 内容 ID。
            comment_id: 评论 ID。
            reply: 回复文本。
            access_token: 平台访问令牌。

        Returns:
            平台适配器返回的响应 dict。失败时返回 {"status": "error", ...}。
        """
        try:
            adapter = self.registry.get(platform)
        except Exception as exc:  # noqa: BLE001
            logger.warning("获取平台 %s 适配器失败: %s", platform, exc)
            return {"status": "error", "detail": f"registry error: {exc}"}

        if adapter is None:
            logger.warning("平台 %s 未注册，无法发布回复", platform)
            return {"status": "error", "detail": f"platform {platform} not registered"}

        try:
            return await adapter.reply_comment(post_id, comment_id, reply, access_token)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "平台 %s 发布回复失败 post_id=%s comment_id=%s: %s",
                platform,
                post_id,
                comment_id,
                exc,
            )
            return {"status": "error", "detail": str(exc)}

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    @staticmethod
    def _build_reply_prompt(comment_content: str, faq_answer: Optional[str]) -> str:
        """构建 LLM 回复生成 prompt。"""
        faq_section = ""
        if faq_answer:
            faq_section = (
                "\n\n【参考答案】\n"
                f"{faq_answer}\n"
                "请基于参考答案组织回复，但用更自然亲切的语气，不要直接复制。"
            )
        return (
            "你是一位亲切的创作者助手。请针对以下粉丝评论生成一条简短、自然、有温度的回复。\n\n"
            f"【粉丝评论】\n{comment_content}"
            f"{faq_section}\n\n"
            "要求：\n"
            "1. 回复简短（不超过 100 字），口语化，避免机械感\n"
            "2. 直接回答问题，不要寒暄过多\n"
            "3. 不要包含任何 markdown 标记或代码块，仅返回纯文本回复\n"
            "4. 不要重复粉丝的评论内容"
        )

    async def _call_llm(self, llm_router: Any, prompt: str) -> str:
        """调用 LLM，兼容 ainvoke / invoke / callable 接口。

        Args:
            llm_router: LLM 路由器或客户端。
            prompt: 提示词。

        Returns:
            LLM 响应文本；失败时返回空串。
        """
        # 1. ainvoke
        if hasattr(llm_router, "ainvoke"):
            try:
                response = await llm_router.ainvoke(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("ainvoke 失败: %s", exc)
                return ""

        # 2. agenerate
        if hasattr(llm_router, "agenerate"):
            try:
                result = await llm_router.agenerate([prompt])
                return result.generations[0][0].text
            except Exception as exc:  # noqa: BLE001
                logger.warning("agenerate 失败: %s", exc)
                return ""

        # 3. invoke（同步）
        if hasattr(llm_router, "invoke"):
            try:
                response = llm_router.invoke(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("invoke 失败: %s", exc)
                return ""

        # 4. callable
        if callable(llm_router):
            try:
                response = llm_router(prompt)
                return _extract_content(response)
            except Exception as exc:  # noqa: BLE001
                logger.warning("callable llm_router 失败: %s", exc)
                return ""

        logger.warning("llm_router 不支持任何已知调用接口")
        return ""


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """计算两个向量的余弦相似度。

    Args:
        vec_a: 向量 A。
        vec_b: 向量 B。

    Returns:
        余弦相似度，范围 [-1, 1]。任一向量为零向量时返回 0.0。
    """
    if not vec_a or not vec_b:
        return 0.0
    n = min(len(vec_a), len(vec_b))
    if n == 0:
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for i in range(n):
        a = vec_a[i]
        b = vec_b[i]
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def _extract_content(response: Any) -> str:
    """从 LLM 响应中提取文本内容。

    兼容 langchain AIMessage（.content）、字符串、其他对象（str()）。
    """
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    content = getattr(response, "content", None)
    if isinstance(content, str):
        return content
    if content is not None:
        return str(content)
    return str(response)


__all__ = ["AutoReplier"]
