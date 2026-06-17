"""RAG 检索器：基于 Milvus 风格向量库检索历史相似内容。

RAGRetriever 将查询文本向量化后，从 MilvusStyleStore 检索 Top-K 历史相似内容，
并拼接为可注入创作 prompt 的 context 字符串。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app.memory import EmbeddingService, MilvusStyleStore

logger = logging.getLogger(__name__)


class RAGRetriever:
    """RAG 检索器。

    使用 EmbeddingService 生成查询向量，调用 MilvusStyleStore 检索
    指定博主的历史相似内容，用于创作 prompt 的上下文增强。
    """

    def __init__(
        self,
        vector_store: Optional[MilvusStyleStore] = None,
        embedding_service: Optional[EmbeddingService] = None,
    ) -> None:
        """初始化 RAG 检索器。

        Args:
            vector_store: MilvusStyleStore 实例。None 时使用全局单例。
            embedding_service: EmbeddingService 实例。None 时使用全局单例。
        """
        self.vector_store = vector_store or MilvusStyleStore()
        self.embedding_service = embedding_service or EmbeddingService()

    async def retrieve(
        self,
        query: str,
        user_id: Any,
        top_k: int = 3,
    ) -> list[dict[str, Any]]:
        """检索 Top-K 历史相似内容。

        Args:
            query: 查询文本（通常为选题标题/摘要）。
            user_id: 博主用户 ID（限定检索范围）。
            top_k: 返回结果数量，默认 3。

        Returns:
            列表，每项为：
            - content_id: int
            - score: float
            - metadata: dict
            - content: str（从 metadata.content 或 metadata.text 提取）
        """
        if not query:
            return []

        try:
            query_vector = await self.embedding_service.embed_text(query)
        except Exception as exc:  # noqa: BLE001
            logger.warning("embed_text 失败 query=%s: %s", query[:50], exc)
            return []

        try:
            # MilvusStyleStore.search 返回 list[tuple[content_id, score, metadata]]
            raw_results = self.vector_store.search(
                query_vector=query_vector,
                user_id=int(user_id),
                top_k=top_k,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus search 失败 user_id=%s: %s", user_id, exc)
            return []

        output: list[dict[str, Any]] = []
        for content_id, score, metadata in raw_results:
            metadata = metadata if isinstance(metadata, dict) else {}
            content = (
                metadata.get("content")
                or metadata.get("text")
                or metadata.get("title")
                or ""
            )
            output.append(
                {
                    "content_id": int(content_id),
                    "score": float(score),
                    "metadata": metadata,
                    "content": str(content),
                }
            )
        return output

    async def build_context(self, retrieved: list[dict[str, Any]]) -> str:
        """将检索结果拼接为 context 字符串，注入创作 prompt。

        Args:
            retrieved: retrieve 返回的列表。

        Returns:
            context 字符串。空列表返回空字符串。
        """
        if not retrieved:
            return ""

        blocks: list[str] = []
        for idx, item in enumerate(retrieved, start=1):
            content = (item.get("content") or "").strip()
            if not content:
                continue
            score = item.get("score", 0.0)
            blocks.append(
                f"【参考内容 {idx}】（相似度 {score:.2f}）\n{content}"
            )
        if not blocks:
            return ""
        return "以下是与当前选题相关的历史优质内容，可参考其结构与表达方式：\n\n" + "\n\n".join(blocks)
