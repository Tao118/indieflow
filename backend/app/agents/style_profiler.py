"""博主风格 Profile 抽取。

StyleProfiler 从记忆层读取博主历史风格画像，调用 EmbeddingService 抽取/刷新
风格特征，并将其转换为可注入 LLM 的 system prompt。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from app.memory import EmbeddingService, StyleProfileRepository

logger = logging.getLogger(__name__)

# 默认风格画像（无历史数据时使用）
DEFAULT_PROFILE: dict[str, Any] = {
    "avg_sentence_length": 0.0,
    "top_words": [],
    "emojis": [],
    "paragraph_count": 0,
    "avg_paragraph_length": 0.0,
    "tone": "中性",
}


class StyleProfiler:
    """博主风格 Profile 抽取器。

    从 StyleProfileRepository 读取博主历史风格画像，必要时调用
    EmbeddingService.extract_style_features 重新抽取特征，并构建
    可注入 LLM 的 system prompt。
    """

    def __init__(
        self,
        repository: Optional[StyleProfileRepository] = None,
        embedding_service: Optional[EmbeddingService] = None,
    ) -> None:
        """初始化风格抽取器。

        Args:
            repository: StyleProfileRepository 实例。None 时部分方法将返回默认画像。
            embedding_service: EmbeddingService 实例。None 时使用全局单例。
        """
        self.repository = repository
        self.embedding_service = embedding_service or EmbeddingService()

    async def extract_profile(self, user_id: str) -> dict[str, Any]:
        """抽取博主风格 Profile。

        流程：
        1. 通过 StyleProfileRepository 获取博主历史风格画像
        2. 若画像中包含原始内容文本，调用 EmbeddingService.extract_style_features 抽取特征
        3. 若画像已含特征字段，直接复用
        4. 补充 tone 字段（extract_style_features 不提供）

        Args:
            user_id: 博主用户 ID（字符串形式，内部转为 UUID）。

        Returns:
            风格特征字典，包含：
            - avg_sentence_length: float
            - top_words: list[str]
            - emojis: list[str]
            - paragraph_count: int
            - avg_paragraph_length: float
            - tone: str
        """
        if self.repository is None:
            logger.debug("StyleProfiler.repository 为空，返回默认画像")
            return dict(DEFAULT_PROFILE)

        try:
            profile_obj = await self.repository.get_by_user(self._to_uuid(user_id))
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取 StyleProfile 失败 user_id=%s: %s", user_id, exc)
            return dict(DEFAULT_PROFILE)

        if profile_obj is None or not profile_obj.features_json:
            logger.debug("未找到 StyleProfile 或 features_json 为空 user_id=%s", user_id)
            return dict(DEFAULT_PROFILE)

        features_json = profile_obj.features_json
        if not isinstance(features_json, dict):
            logger.debug("features_json 非 dict，返回默认画像 user_id=%s", user_id)
            return dict(DEFAULT_PROFILE)

        # 优先：features_json 中包含原始内容文本（"content" / "sample_text" / "text"）
        raw_text = (
            features_json.get("content")
            or features_json.get("sample_text")
            or features_json.get("text")
        )
        if isinstance(raw_text, str) and raw_text.strip():
            features = self.embedding_service.extract_style_features(raw_text)
        elif "avg_sentence_length" in features_json:
            # 已抽取的特征直接复用
            features = {
                k: features_json[k]
                for k in (
                    "avg_sentence_length",
                    "top_words",
                    "emojis",
                    "paragraph_count",
                    "avg_paragraph_length",
                )
                if k in features_json
            }
            # 补齐缺失字段
            for key, default in (
                ("avg_sentence_length", 0.0),
                ("top_words", []),
                ("emojis", []),
                ("paragraph_count", 0),
                ("avg_paragraph_length", 0.0),
            ):
                features.setdefault(key, default)
        else:
            features = {
                "avg_sentence_length": 0.0,
                "top_words": [],
                "emojis": [],
                "paragraph_count": 0,
                "avg_paragraph_length": 0.0,
            }

        # 补充 tone（extract_style_features 不提供）
        features["tone"] = features_json.get("tone") or self._infer_tone(features)
        return features

    async def build_system_prompt(self, profile: dict[str, Any]) -> str:
        """将风格特征转为 system prompt 注入 LLM。

        Args:
            profile: extract_profile 返回的风格特征字典。

        Returns:
            可注入 LLM 的 system prompt 字符串。
        """
        avg_sent = profile.get("avg_sentence_length", 0.0)
        top_words = profile.get("top_words", []) or []
        emojis = profile.get("emojis", []) or []
        para_count = profile.get("paragraph_count", 0)
        avg_para = profile.get("avg_paragraph_length", 0.0)
        tone = profile.get("tone", "中性")

        # 取前 5 个高频词与 emoji 展示
        top_words_preview = "、".join(str(w) for w in top_words[:5]) or "无"
        emoji_preview = "".join(str(e) for e in emojis[:5]) or "无"

        return (
            "你是一位内容创作者，请严格遵循以下博主风格特征进行创作：\n"
            f"- 语气风格：{tone}\n"
            f"- 平均句长：{avg_sent} 字\n"
            f"- 段落结构：约 {para_count} 段，平均段落长度 {avg_para} 字\n"
            f"- 常用高频词：{top_words_preview}\n"
            f"- 常用 emoji：{emoji_preview}\n"
            "请保持与上述风格一致，避免生硬或机械化的表达。"
        )

    @staticmethod
    def _to_uuid(user_id: Any) -> UUID:
        """将 user_id 转为 UUID。"""
        if isinstance(user_id, UUID):
            return user_id
        return UUID(str(user_id))

    @staticmethod
    def _infer_tone(features: dict[str, Any]) -> str:
        """根据风格特征推断语气。"""
        emojis = features.get("emojis", []) or []
        avg_sent = features.get("avg_sentence_length", 0.0) or 0.0
        if len(emojis) >= 3:
            return "亲切活泼"
        if avg_sent > 25:
            return "沉稳专业"
        if avg_sent > 0:
            return "简洁明快"
        return "中性"
