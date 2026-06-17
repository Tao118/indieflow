"""品牌匹配器。

基于博主粉丝画像与品牌受众画像的余弦相似度，匹配最合适的品牌商单。
粉丝画像来自 FanProfileRepository；品牌库默认返回模拟数据，可由调用方注入。
"""
from __future__ import annotations

import logging
import math
from typing import Any, Optional
from uuid import UUID

from app.memory.repositories import FanProfileRepository

logger = logging.getLogger(__name__)


class BrandMatcher:
    """品牌匹配器。

    将博主粉丝画像与品牌受众画像对齐为统一维度向量，计算余弦相似度，
    返回匹配分数 Top-N 品牌列表。
    """

    # 粉丝画像 -> 受众向量维度的统一映射
    # 维度顺序：[18-24, 25-34, 35-44, 45+, 男性占比, 女性占比, 高互动占比, 长期粉丝占比]
    AUDIENCE_DIMENSIONS: list[str] = [
        "age_18_24",
        "age_25_34",
        "age_35_44",
        "age_45_plus",
        "male_ratio",
        "female_ratio",
        "high_interaction_ratio",
        "long_term_ratio",
    ]

    def __init__(self, repository: Optional[FanProfileRepository] = None) -> None:
        """初始化品牌匹配器。

        Args:
            repository: FanProfileRepository 实例。None 时 get_fan_profile 返回空画像。
        """
        self.repository = repository

    async def match(
        self,
        user_id: str,
        brand_pool: Optional[list[dict]] = None,
    ) -> list[dict]:
        """匹配品牌。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            brand_pool: 品牌库（含 audience_profile 字段）。None 时调用 get_brand_pool。

        Returns:
            匹配结果列表，按 match_score 降序：
            [{"brand_name": str, "match_score": float,
              "audience_overlap": float, "deal_type": str}]
        """
        if brand_pool is None:
            brand_pool = await self.get_brand_pool()

        fan_profile = await self.get_fan_profile(user_id)
        fan_vec = self._profile_to_vector(fan_profile)

        results: list[dict] = []
        for brand in brand_pool:
            audience = brand.get("audience_profile", {})
            brand_vec = self._profile_to_vector(audience)
            overlap = self._cosine_similarity(fan_vec, brand_vec)
            match_score = round(float(overlap), 4)
            results.append(
                {
                    "brand_name": brand.get("brand_name", ""),
                    "match_score": match_score,
                    "audience_overlap": round(float(overlap), 4),
                    "deal_type": brand.get("deal_type", "sponsorship"),
                }
            )

        results.sort(key=lambda x: x["match_score"], reverse=True)
        return results

    def _cosine_similarity(
        self, vec_a: list[float], vec_b: list[float]
    ) -> float:
        """计算两个向量的余弦相似度。

        Args:
            vec_a: 向量 A。
            vec_b: 向量 B。

        Returns:
            余弦相似度，取值 [-1, 1]。任一向量为零向量时返回 0.0。
        """
        if not vec_a or not vec_b:
            return 0.0
        length = min(len(vec_a), len(vec_b))
        if length == 0:
            return 0.0
        dot = 0.0
        norm_a = 0.0
        norm_b = 0.0
        for i in range(length):
            a = float(vec_a[i])
            b = float(vec_b[i])
            dot += a * b
            norm_a += a * a
            norm_b += b * b
        if norm_a <= 0.0 or norm_b <= 0.0:
            return 0.0
        return float(dot / (math.sqrt(norm_a) * math.sqrt(norm_b)))

    async def get_fan_profile(self, user_id: str) -> dict:
        """从 FanProfileRepository 获取博主粉丝画像。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。

        Returns:
            粉丝画像字典，包含 AUDIENCE_DIMENSIONS 中的字段。
            repository 为空或读取失败时返回空字典。
        """
        if self.repository is None:
            logger.debug("BrandMatcher.repository 为空，返回空粉丝画像")
            return {}

        try:
            uid = UUID(str(user_id))
        except (ValueError, AttributeError, TypeError):
            logger.warning("invalid user_id %r，返回空粉丝画像", user_id)
            return {}

        try:
            fans = await self.repository.get_by_user(uid, limit=500)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取粉丝画像失败 user_id=%s: %s", user_id, exc)
            return {}

        if not fans:
            return {}

        total = len(fans)
        high_interaction = sum(
            1 for f in fans if getattr(f, "interaction_score", 0.0) >= 0.5
        )
        long_term = sum(
            1 for f in fans if getattr(f, "follow_duration_days", 0) >= 90
        )

        # 默认年龄/性别分布（无显式字段时使用占位均匀分布）
        age_18_24 = 0.3
        age_25_34 = 0.4
        age_35_44 = 0.2
        age_45_plus = 0.1
        male_ratio = 0.5
        female_ratio = 0.5

        return {
            "age_18_24": age_18_24,
            "age_25_34": age_25_34,
            "age_35_44": age_35_44,
            "age_45_plus": age_45_plus,
            "male_ratio": male_ratio,
            "female_ratio": female_ratio,
            "high_interaction_ratio": round(high_interaction / total, 4),
            "long_term_ratio": round(long_term / total, 4),
            "fan_count": total,
        }

    async def get_brand_pool(self) -> list[dict]:
        """返回模拟品牌库。

        Returns:
            品牌列表，每个品牌含 brand_name / deal_type / audience_profile。
        """
        return [
            {
                "brand_name": "美妆品牌A",
                "deal_type": "sponsorship",
                "audience_profile": {
                    "age_18_24": 0.4,
                    "age_25_34": 0.35,
                    "age_35_44": 0.15,
                    "age_45_plus": 0.1,
                    "male_ratio": 0.2,
                    "female_ratio": 0.8,
                    "high_interaction_ratio": 0.4,
                    "long_term_ratio": 0.3,
                },
            },
            {
                "brand_name": "科技品牌B",
                "deal_type": "product_review",
                "audience_profile": {
                    "age_18_24": 0.25,
                    "age_25_34": 0.45,
                    "age_35_44": 0.2,
                    "age_45_plus": 0.1,
                    "male_ratio": 0.7,
                    "female_ratio": 0.3,
                    "high_interaction_ratio": 0.35,
                    "long_term_ratio": 0.4,
                },
            },
            {
                "brand_name": "美食品牌C",
                "deal_type": "endorsement",
                "audience_profile": {
                    "age_18_24": 0.3,
                    "age_25_34": 0.4,
                    "age_35_44": 0.2,
                    "age_45_plus": 0.1,
                    "male_ratio": 0.5,
                    "female_ratio": 0.5,
                    "high_interaction_ratio": 0.5,
                    "long_term_ratio": 0.45,
                },
            },
        ]

    def _profile_to_vector(self, profile: dict[str, Any]) -> list[float]:
        """将画像字典转为统一维度向量。

        Args:
            profile: 画像字典。

        Returns:
            与 AUDIENCE_DIMENSIONS 对齐的浮点向量。缺失字段填 0.0。
        """
        if not isinstance(profile, dict):
            return [0.0] * len(self.AUDIENCE_DIMENSIONS)
        return [float(profile.get(dim, 0.0) or 0.0) for dim in self.AUDIENCE_DIMENSIONS]


__all__ = ["BrandMatcher"]
