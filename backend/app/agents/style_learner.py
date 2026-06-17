"""风格持续学习器（Task 14）。

StyleLearner 负责博主风格的持续学习与演进追踪：
- 新内容发布后自动追加向量库并刷新风格 Profile
- 定期重训风格 Profile（从 Milvus 检索全部历史内容重新抽取特征）
- 风格匹配开关（博主可关闭，关闭后创作 Agent 跳过 RAG 检索与风格注入）
- 风格演进对比（近期 vs 早期风格变化）

设计要点：
- 所有外部依赖（EmbeddingService / MilvusStyleStore / StyleProfileRepository /
  RuleRepository / RedisCache）均可注入，便于测试
- LLM / 向量库 / 数据库调用失败时优雅降级
- 风格匹配开关存储在 Redis（key: style_match:{user_id}），默认开启
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional
from uuid import UUID

from app.memory import (
    EmbeddingService,
    MilvusStyleStore,
    StyleProfileRepository,
)
from app.memory.redis_client import RedisCache

logger = logging.getLogger(__name__)

# Redis key 前缀：风格匹配开关
STYLE_MATCH_KEY_PREFIX = "style_match"

# 默认风格匹配开关（未设置时使用）
DEFAULT_STYLE_MATCH_ENABLED = True

# 风格演进对比的"近期"内容数量
RECENT_CONTENT_LIMIT = 10

# 风格演进对比的"早期"内容数量
EARLY_CONTENT_LIMIT = 10


class StyleLearner:
    """风格持续学习器。

    提供新内容追加、Profile 重训、风格匹配开关、风格演进对比等能力。
    """

    def __init__(
        self,
        embedding_service: Optional[EmbeddingService] = None,
        vector_store: Optional[MilvusStyleStore] = None,
        style_profile_repository: Optional[StyleProfileRepository] = None,
        redis_cache: Optional[RedisCache] = None,
    ) -> None:
        """初始化风格学习器。

        Args:
            embedding_service: Embedding 服务实例。None 时使用全局单例。
            vector_store: Milvus 风格向量库实例。None 时使用全局单例。
            style_profile_repository: 风格画像仓储。None 时部分方法将降级。
            redis_cache: Redis 缓存实例，用于风格匹配开关。None 时使用全局单例。
        """
        self.embedding_service = embedding_service or EmbeddingService()
        self.vector_store = vector_store or MilvusStyleStore()
        self.style_profile_repository = style_profile_repository
        self.redis_cache = redis_cache or RedisCache()

    # ------------------------------------------------------------------
    # 新内容追加
    # ------------------------------------------------------------------
    async def learn_from_new_content(
        self,
        user_id: str,
        content: str,
        content_id: str,
    ) -> dict:
        """新内容发布后自动追加向量库并刷新风格 Profile。

        流程：
        1. 调用 EmbeddingService.embed_text 生成向量
        2. 调用 MilvusStyleStore.insert 插入向量
        3. 更新 StyleProfile（重新抽取特征）

        Args:
            user_id: 博主用户 ID（字符串形式）。
            content: 新内容文本。
            content_id: 内容 ID（字符串形式）。

        Returns:
            {"content_id": str, "vector_added": bool, "profile_updated": bool}
        """
        vector_added = False
        profile_updated = False

        # 1. 生成向量并插入 Milvus
        try:
            embedding = await self.embedding_service.embed_text(content)
            metadata = {
                "content": content,
                "user_id": user_id,
                "content_id": content_id,
            }
            vector_added = self.vector_store.insert(
                content_id=self._to_int(content_id),
                user_id=self._to_int(user_id),
                embedding=embedding,
                metadata=metadata,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "learn_from_new_content: 向量追加失败 user=%s content=%s: %s",
                user_id,
                content_id,
                exc,
            )
            vector_added = False

        # 2. 更新 StyleProfile（重新抽取特征）
        try:
            profile_updated = await self._update_profile_with_content(
                user_id=user_id, content=content
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "learn_from_new_content: Profile 更新失败 user=%s: %s",
                user_id,
                exc,
            )
            profile_updated = False

        return {
            "content_id": str(content_id),
            "vector_added": vector_added,
            "profile_updated": profile_updated,
        }

    # ------------------------------------------------------------------
    # Profile 重训
    # ------------------------------------------------------------------
    async def retrain_profile(self, user_id: str) -> dict:
        """定期重训风格 Profile。

        流程：
        1. 从 Milvus 检索用户所有历史内容（通过 search 检索 Top-N）
        2. 重新抽取风格特征
        3. 更新 StyleProfileRepository

        Args:
            user_id: 博主用户 ID。

        Returns:
            {"profile": {...}, "content_count": int}
        """
        # 1. 检索用户历史内容
        contents = await self._fetch_user_contents(user_id)
        if not contents:
            logger.info("retrain_profile: user=%s 无历史内容", user_id)
            return {"profile": {}, "content_count": 0}

        # 2. 聚合所有内容文本并抽取风格特征
        combined_text = "\n\n".join(contents)
        try:
            features = self.embedding_service.extract_style_features(combined_text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("retrain_profile: 特征抽取失败 user=%s: %s", user_id, exc)
            return {"profile": {}, "content_count": len(contents)}

        # 3. 更新 StyleProfileRepository
        profile_dict = dict(features)
        if self.style_profile_repository is not None:
            try:
                await self.style_profile_repository.upsert(
                    user_id=self._to_uuid(user_id),
                    features_json=profile_dict,
                    content_count=len(contents),
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "retrain_profile: Profile 持久化失败 user=%s: %s",
                    user_id,
                    exc,
                )
        else:
            logger.debug(
                "retrain_profile: style_profile_repository 为空，跳过持久化"
            )

        return {"profile": profile_dict, "content_count": len(contents)}

    # ------------------------------------------------------------------
    # 风格匹配开关
    # ------------------------------------------------------------------
    async def is_style_match_enabled(self, user_id: str) -> bool:
        """检查博主是否开启风格匹配。

        从 Redis 读取 style_match:{user_id}，未设置时返回默认值（开启）。

        Args:
            user_id: 博主用户 ID。

        Returns:
            是否开启风格匹配。
        """
        key = self._style_match_key(user_id)
        try:
            raw = await self.redis_cache._get(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "is_style_match_enabled: Redis 读取失败 user=%s: %s",
                user_id,
                exc,
            )
            return DEFAULT_STYLE_MATCH_ENABLED

        if raw is None:
            return DEFAULT_STYLE_MATCH_ENABLED
        return raw.lower() in ("1", "true", "yes", "on")

    async def set_style_match(self, user_id: str, enabled: bool) -> None:
        """设置风格匹配开关。

        将开关值写入 Redis（key: style_match:{user_id}）。

        Args:
            user_id: 博主用户 ID。
            enabled: 是否开启风格匹配。
        """
        key = self._style_match_key(user_id)
        value = "1" if enabled else "0"
        try:
            await self.redis_cache._set(key, value, ttl=0)
            logger.info(
                "set_style_match: user=%s enabled=%s", user_id, enabled
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "set_style_match: Redis 写入失败 user=%s: %s", user_id, exc
            )

    # ------------------------------------------------------------------
    # 风格演进对比
    # ------------------------------------------------------------------
    async def compare_style_evolution(self, user_id: str) -> dict:
        """对比近期风格 vs 早期风格的变化。

        流程：
        1. 从 Milvus 检索用户所有历史内容（按时间排序）
        2. 取早期 N 条与近期 N 条
        3. 分别抽取风格特征
        4. 计算变化项与演进分数

        Args:
            user_id: 博主用户 ID。

        Returns:
            {
                "early_style": {...},
                "recent_style": {...},
                "changes": [{"field": str, "early": ..., "recent": ..., "delta": ...}, ...],
                "evolution_score": float  # 0.0-1.0，越大变化越显著
            }
        """
        contents = await self._fetch_user_contents(user_id)
        if not contents or len(contents) < 2:
            logger.info(
                "compare_style_evolution: user=%s 历史内容不足，无法对比",
                user_id,
            )
            return {
                "early_style": {},
                "recent_style": {},
                "changes": [],
                "evolution_score": 0.0,
            }

        # 拆分早期与近期
        early_contents = contents[:EARLY_CONTENT_LIMIT]
        recent_contents = contents[-RECENT_CONTENT_LIMIT:]

        # 抽取风格特征
        try:
            early_text = "\n\n".join(early_contents)
            recent_text = "\n\n".join(recent_contents)
            early_style = self.embedding_service.extract_style_features(early_text)
            recent_style = self.embedding_service.extract_style_features(recent_text)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "compare_style_evolution: 特征抽取失败 user=%s: %s",
                user_id,
                exc,
            )
            return {
                "early_style": {},
                "recent_style": {},
                "changes": [],
                "evolution_score": 0.0,
            }

        # 计算变化项
        changes = self._compute_style_changes(early_style, recent_style)
        # 演进分数 = 平均变化幅度
        if changes:
            evolution_score = sum(c.get("delta", 0.0) for c in changes) / len(changes)
        else:
            evolution_score = 0.0
        # 钳制到 [0, 1]
        evolution_score = max(0.0, min(1.0, evolution_score))

        return {
            "early_style": early_style,
            "recent_style": recent_style,
            "changes": changes,
            "evolution_score": evolution_score,
        }

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    async def _update_profile_with_content(
        self,
        user_id: str,
        content: str,
    ) -> bool:
        """使用新内容更新 StyleProfile。

        读取现有 Profile，将新内容追加到 sample_text 字段并重新抽取特征。
        """
        if self.style_profile_repository is None:
            logger.debug("_update_profile_with_content: repository 为空，跳过")
            return False

        uid = self._to_uuid(user_id)
        try:
            existing = await self.style_profile_repository.get_by_user(uid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("_update_profile_with_content: 读取 Profile 失败: %s", exc)
            existing = None

        # 合并历史内容文本
        previous_text = ""
        content_count = 0
        if existing is not None:
            content_count = int(getattr(existing, "content_count", 0) or 0)
            features_json = getattr(existing, "features_json", None)
            if isinstance(features_json, dict):
                previous_text = (
                    features_json.get("content")
                    or features_json.get("sample_text")
                    or features_json.get("text")
                    or ""
                )

        combined_text = (
            f"{previous_text}\n\n{content}" if previous_text else content
        )

        # 重新抽取特征
        try:
            features = self.embedding_service.extract_style_features(combined_text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("_update_profile_with_content: 特征抽取失败: %s", exc)
            return False

        # 持久化时保留原始内容文本，便于后续重训
        profile_dict = dict(features)
        profile_dict["content"] = combined_text

        try:
            await self.style_profile_repository.upsert(
                user_id=uid,
                features_json=profile_dict,
                content_count=content_count + 1,
            )
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("_update_profile_with_content: 持久化失败: %s", exc)
            return False

    async def _fetch_user_contents(self, user_id: str) -> list[str]:
        """从 Milvus 检索用户所有历史内容文本。

        使用一个通用查询向量检索 Top-K（K=200）历史内容，按 content_id 排序
        以近似时间顺序（content_id 通常递增）。
        """
        try:
            user_int = self._to_int(user_id)
        except (ValueError, TypeError):
            logger.warning("_fetch_user_contents: user_id 无法转为 int: %s", user_id)
            return []

        # 使用零向量作为查询向量，检索用户全部内容（按相似度近似全量）
        # Milvus COSINE 度量下零向量与所有向量相似度相同，会返回任意 Top-K
        try:
            query_vector = [0.0] * self.embedding_service.DIMENSION
        except Exception as exc:  # noqa: BLE001
            logger.warning("_fetch_user_contents: 构造查询向量失败: %s", exc)
            return []

        try:
            results = self.vector_store.search(
                query_vector=query_vector,
                user_id=user_int,
                top_k=200,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_fetch_user_contents: Milvus 检索失败 user=%s: %s",
                user_id,
                exc,
            )
            return []

        # 提取内容文本，按 content_id 升序排列（早期在前）
        items: list[tuple[int, str]] = []
        for content_id, _score, metadata in results:
            if not isinstance(metadata, dict):
                continue
            text = (
                metadata.get("content")
                or metadata.get("text")
                or metadata.get("title")
                or ""
            )
            if text:
                items.append((int(content_id), str(text)))
        items.sort(key=lambda x: x[0])
        return [text for _, text in items]

    def _compute_style_changes(
        self,
        early: dict,
        recent: dict,
    ) -> list[dict]:
        """计算早期与近期风格特征的变化项。

        仅对比数值字段（avg_sentence_length / avg_paragraph_length），
        以及列表字段（top_words / emojis）的交集比例。
        """
        changes: list[dict] = []

        # 数值字段：计算归一化差异
        for field in ("avg_sentence_length", "avg_paragraph_length"):
            early_v = float(early.get(field, 0.0) or 0.0)
            recent_v = float(recent.get(field, 0.0) or 0.0)
            delta = abs(recent_v - early_v)
            # 归一化：以早期值为基准，避免除零
            base = early_v if early_v > 0 else 1.0
            normalized_delta = min(1.0, delta / base)
            if delta > 0:
                changes.append(
                    {
                        "field": field,
                        "early": early_v,
                        "recent": recent_v,
                        "delta": round(normalized_delta, 4),
                    }
                )

        # 列表字段：计算 Jaccard 相似度的补集（变化比例）
        for field in ("top_words", "emojis"):
            early_list = early.get(field, []) or []
            recent_list = recent.get(field, []) or []
            early_set = set(str(x) for x in early_list)
            recent_set = set(str(x) for x in recent_list)
            if not early_set and not recent_set:
                continue
            union = early_set | recent_set
            if not union:
                continue
            intersection = early_set & recent_set
            # 变化比例 = 1 - Jaccard 相似度
            delta = 1.0 - (len(intersection) / len(union))
            changes.append(
                {
                    "field": field,
                    "early": list(early_set),
                    "recent": list(recent_set),
                    "delta": round(delta, 4),
                }
            )

        # 段落数：归一化差异
        early_para = int(early.get("paragraph_count", 0) or 0)
        recent_para = int(recent.get("paragraph_count", 0) or 0)
        if early_para != recent_para:
            base = early_para if early_para > 0 else 1
            delta = min(1.0, abs(recent_para - early_para) / base)
            changes.append(
                {
                    "field": "paragraph_count",
                    "early": early_para,
                    "recent": recent_para,
                    "delta": round(delta, 4),
                }
            )

        return changes

    @staticmethod
    def _style_match_key(user_id: str) -> str:
        """构造风格匹配开关的 Redis key。"""
        return f"{STYLE_MATCH_KEY_PREFIX}:{user_id}"

    @staticmethod
    def _to_int(value: Any) -> int:
        """将值转为 int，失败时尝试取哈希。"""
        try:
            return int(value)
        except (TypeError, ValueError):
            # UUID 字符串：取前 16 位 hex 转 int
            try:
                hex_str = str(value).replace("-", "")[:16]
                return int(hex_str, 16)
            except (TypeError, ValueError):
                # 最后兜底：取字符串哈希
                return abs(hash(str(value))) % (2**31)

    @staticmethod
    def _to_uuid(user_id: Any) -> UUID:
        """将 user_id 转为 UUID。"""
        if isinstance(user_id, UUID):
            return user_id
        return UUID(str(user_id))


__all__ = ["StyleLearner", "STYLE_MATCH_KEY_PREFIX"]
