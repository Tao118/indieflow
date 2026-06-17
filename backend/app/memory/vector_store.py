"""Milvus 风格向量库封装。

实现 MilvusStyleStore：管理 style_vectors collection，存储博主内容向量用于风格记忆检索。
连接失败时优雅降级，仅记录日志，不阻塞应用启动（开发环境可能无 Milvus）。
"""
import json
import logging
import time
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

# 风格向量集合配置
STYLE_COLLECTION = "style_vectors"
EMBEDDING_DIM = 1536

# Milvus 连接别名
_MILVUS_ALIAS = "creatorflow_default"


class MilvusStyleStore:
    """Milvus 风格向量存储封装。

    封装 pymilvus 客户端，提供风格向量的插入、检索与删除。
    连接失败时优雅降级，所有方法在未连接状态下安全返回空结果。
    """

    def __init__(self, host: str = "", port: int = 0) -> None:
        """初始化 Milvus 客户端。

        Args:
            host: Milvus 主机地址。空字符串使用 settings.MILVUS_HOST。
            port: Milvus 端口。0 使用 settings.MILVUS_PORT。
        """
        self.host = host or settings.MILVUS_HOST
        self.port = port or settings.MILVUS_PORT
        self._connected: bool = False
        self._connect()

    def _connect(self) -> None:
        """连接 Milvus 服务，失败时优雅降级。"""
        try:
            from pymilvus import connections

            connections.connect(
                alias=_MILVUS_ALIAS,
                host=self.host,
                port=str(self.port),
            )
            self._connected = True
            logger.info(
                "Milvus 连接成功 host=%s port=%s", self.host, self.port
            )
        except Exception as exc:  # noqa: BLE001 - 任意异常均降级
            self._connected = False
            logger.warning(
                "Milvus 连接失败，向量库功能将降级运行: %s", exc
            )

    @property
    def is_connected(self) -> bool:
        """Milvus 是否已连接。"""
        return self._connected

    def ensure_collection(self) -> None:
        """创建 style_vectors collection（若不存在）并构建 IVF_FLAT 索引。

        字段：
        - content_id: INT64, primary key
        - user_id: INT64
        - embedding: FLOAT_VECTOR dim=1536
        - metadata: VARCHAR
        - created_at: INT64（Unix 时间戳）
        """
        if not self._connected:
            logger.debug("Milvus 未连接，跳过 ensure_collection")
            return
        try:
            from pymilvus import (
                Collection,
                CollectionSchema,
                DataType,
                FieldSchema,
                connections,
                utility,
            )

            if utility.has_collection(STYLE_COLLECTION, using=_MILVUS_ALIAS):
                logger.debug("Milvus collection %s 已存在", STYLE_COLLECTION)
                return

            fields = [
                FieldSchema(name="content_id", dtype=DataType.INT64, is_primary=True, auto_id=False),
                FieldSchema(name="user_id", dtype=DataType.INT64),
                FieldSchema(
                    name="embedding",
                    dtype=DataType.FLOAT_VECTOR,
                    dim=EMBEDDING_DIM,
                ),
                FieldSchema(name="metadata", dtype=DataType.VARCHAR, max_length=65535),
                FieldSchema(name="created_at", dtype=DataType.INT64),
            ]
            schema = CollectionSchema(fields=fields, description="CreatorFlow 风格向量集合")
            collection = Collection(
                name=STYLE_COLLECTION,
                schema=schema,
                using=_MILVUS_ALIAS,
            )

            # IVF_FLAT 索引
            collection.create_index(
                field_name="embedding",
                index_params={
                    "index_type": "IVF_FLAT",
                    "metric_type": "COSINE",
                    "params": {"nlist": 128},
                },
            )
            logger.info("Milvus collection %s 创建成功", STYLE_COLLECTION)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus ensure_collection 失败: %s", exc)

    def insert(
        self,
        content_id: int,
        user_id: int,
        embedding: list[float],
        metadata: Optional[dict] = None,
    ) -> bool:
        """插入向量。

        Args:
            content_id: 内容 ID（INT64 主键）。
            user_id: 博主用户 ID。
            embedding: 内容向量（1536 维）。
            metadata: 元数据字典，将序列化为 JSON 字符串。

        Returns:
            是否插入成功。
        """
        if not self._connected:
            logger.debug("Milvus 未连接，跳过 insert content_id=%s", content_id)
            return False
        try:
            from pymilvus import Collection

            collection = Collection(name=STYLE_COLLECTION, using=_MILVUS_ALIAS)
            metadata_str = json.dumps(metadata, ensure_ascii=False) if metadata else "{}"
            collection.insert(
                [
                    [int(content_id)],
                    [int(user_id)],
                    [list(embedding)],
                    [metadata_str],
                    [int(time.time())],
                ]
            )
            collection.flush()
            logger.debug("Milvus 插入成功 content_id=%s user_id=%s", content_id, user_id)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus insert 失败: %s", exc)
            return False

    def search(
        self,
        query_vector: list[float],
        user_id: int,
        top_k: int = 5,
    ) -> list[tuple[int, float, dict]]:
        """检索指定用户的 Top-K 相似内容。

        Args:
            query_vector: 查询向量（1536 维）。
            user_id: 限定检索的博主用户 ID。
            top_k: 返回结果数量。

        Returns:
            列表，每项为 (content_id, score, metadata)。
        """
        if not self._connected:
            logger.debug("Milvus 未连接，search 返回空列表")
            return []
        try:
            from pymilvus import Collection

            collection = Collection(name=STYLE_COLLECTION, using=_MILVUS_ALIAS)
            collection.load()
            results = collection.search(
                data=[list(query_vector)],
                anns_field="embedding",
                param={
                    "metric_type": "COSINE",
                    "params": {"nprobe": 16},
                },
                limit=top_k,
                expr=f"user_id == {int(user_id)}",
                output_fields=["content_id", "metadata"],
            )
            output: list[tuple[int, float, dict]] = []
            for hit in results[0]:
                entity = hit.entity.to_dict() if hasattr(hit.entity, "to_dict") else {}
                fields = entity.get("fields", {}) if isinstance(entity, dict) else {}
                content_id = int(fields.get("content_id", hit.id))
                metadata_raw = fields.get("metadata", "{}")
                try:
                    metadata = json.loads(metadata_raw) if isinstance(metadata_raw, str) else (metadata_raw or {})
                except (TypeError, ValueError):
                    metadata = {}
                output.append((content_id, float(hit.score), metadata))
            return output
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus search 失败: %s", exc)
            return []

    def delete_by_content(self, content_id: int) -> bool:
        """删除指定 content_id 的向量。

        Args:
            content_id: 内容 ID。

        Returns:
            是否删除成功。
        """
        if not self._connected:
            logger.debug("Milvus 未连接，跳过 delete_by_content content_id=%s", content_id)
            return False
        try:
            from pymilvus import Collection

            collection = Collection(name=STYLE_COLLECTION, using=_MILVUS_ALIAS)
            collection.delete(expr=f"content_id == {int(content_id)}")
            logger.debug("Milvus 删除成功 content_id=%s", content_id)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus delete_by_content 失败: %s", exc)
            return False

    def delete_by_user(self, user_id: int) -> bool:
        """删除指定用户的所有向量。

        Args:
            user_id: 博主用户 ID。

        Returns:
            是否删除成功。
        """
        if not self._connected:
            logger.debug("Milvus 未连接，跳过 delete_by_user user_id=%s", user_id)
            return False
        try:
            from pymilvus import Collection

            collection = Collection(name=STYLE_COLLECTION, using=_MILVUS_ALIAS)
            collection.delete(expr=f"user_id == {int(user_id)}")
            logger.debug("Milvus 删除用户全部向量成功 user_id=%s", user_id)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Milvus delete_by_user 失败: %s", exc)
            return False


# 向后兼容：保留 VectorStore 别名（旧代码可能引用）
class VectorStore(MilvusStyleStore):
    """已弃用：请使用 MilvusStyleStore。保留以兼容旧代码。"""

    pass


# 全局单例
vector_store = MilvusStyleStore()
