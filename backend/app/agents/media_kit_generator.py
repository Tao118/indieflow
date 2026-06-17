"""Media Kit 生成器。

汇总博主关键指标（粉丝数、平均互动率、爆款数、内容类型分布、粉丝画像），
生成结构化 Media Kit 数据，并提供 PDF/HTML 渲染能力。
reportlab 不可用时降级返回 HTML 字符串。
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional
from uuid import UUID

from app.memory.repositories import (
    ContentMetricRepository,
    FanProfileRepository,
    StyleProfileRepository,
)

logger = logging.getLogger(__name__)

# 尝试导入 reportlab，失败时优雅降级
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    _REPORTLAB_AVAILABLE = True
except ImportError:  # pragma: no cover - 依赖可选
    _REPORTLAB_AVAILABLE = False


class MediaKitGenerator:
    """Media Kit 生成器。

    汇总博主关键指标，输出结构化数据与可分发 PDF/HTML。
    """

    def __init__(
        self,
        content_repo: Optional[ContentMetricRepository] = None,
        fan_repo: Optional[FanProfileRepository] = None,
        style_repo: Optional[StyleProfileRepository] = None,
    ) -> None:
        """初始化 Media Kit 生成器。

        Args:
            content_repo: 内容指标 Repository。
            fan_repo: 粉丝画像 Repository。
            style_repo: 风格画像 Repository。
        """
        self.content_repo = content_repo
        self.fan_repo = fan_repo
        self.style_repo = style_repo

    async def generate(self, user_id: str) -> dict:
        """生成 Media Kit 数据。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。

        Returns:
            {
                "blogger_profile": {...},
                "metrics": {...},
                "top_contents": [...],
                "fan_demographics": {...},
            }
        """
        uid = self._to_uuid(user_id)

        # 1. 博主画像（来自 StyleProfile）
        blogger_profile = await self._fetch_blogger_profile(uid)

        # 2. 关键指标（来自 ContentMetric）
        metrics = await self._fetch_metrics(uid)

        # 3. 爆款内容
        top_contents = await self._fetch_top_contents(uid)

        # 4. 粉丝画像
        fan_demographics = await self._fetch_fan_demographics(uid)

        return {
            "blogger_profile": blogger_profile,
            "metrics": metrics,
            "top_contents": top_contents,
            "fan_demographics": fan_demographics,
        }

    async def generate_pdf(self, kit_data: dict) -> bytes:
        """生成 PDF。

        优先使用 reportlab 生成 PDF；不可用时降级返回 HTML 字符串字节；
        HTML 渲染失败时再降级返回 JSON 字符串字节。

        Args:
            kit_data: generate 返回的 Media Kit 数据。

        Returns:
            PDF/HTML/JSON 字节内容。
        """
        html = self._format_template(kit_data)
        if _REPORTLAB_AVAILABLE:
            try:
                return self._render_pdf(html, kit_data)
            except Exception as exc:  # noqa: BLE001
                logger.warning("reportlab 渲染 PDF 失败，降级返回 HTML: %s", exc)
                return html.encode("utf-8")
        # reportlab 不可用：返回 HTML 字符串
        logger.info("reportlab 不可用，返回 HTML 字符串作为 Media Kit")
        return html.encode("utf-8")

    def _format_template(self, data: dict) -> str:
        """渲染 HTML 模板。

        Args:
            data: Media Kit 数据。

        Returns:
            HTML 字符串。
        """
        blogger = data.get("blogger_profile", {}) or {}
        metrics = data.get("metrics", {}) or {}
        top_contents = data.get("top_contents", []) or []
        fan_demo = data.get("fan_demographics", {}) or {}

        top_contents_html = "".join(
            f"<li>{c.get('title', '无标题')} - 浏览 {c.get('views', 0)} / 点赞 {c.get('likes', 0)}</li>"
            for c in top_contents[:5]
        )

        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Media Kit</title></head>
<body>
<h1>博主 Media Kit</h1>
<h2>博主画像</h2>
<p>昵称：{blogger.get('name', '-')}</p>
<p>定位：{blogger.get('positioning', '-')}</p>
<p>风格：{blogger.get('tone', '-')}</p>

<h2>关键指标</h2>
<p>粉丝总数：{metrics.get('follower_count', 0)}</p>
<p>平均互动率：{metrics.get('avg_engagement_rate', 0.0)}%</p>
<p>爆款数：{metrics.get('viral_count', 0)}</p>
<p>内容类型分布：{json.dumps(metrics.get('content_type_distribution', {}), ensure_ascii=False)}</p>

<h2>Top 内容</h2>
<ul>{top_contents_html or '<li>暂无数据</li>'}</ul>

<h2>粉丝画像</h2>
<p>样本数：{fan_demo.get('sample_count', 0)}</p>
<p>高互动占比：{fan_demo.get('high_interaction_ratio', 0.0)}</p>
<p>长期粉丝占比：{fan_demo.get('long_term_ratio', 0.0)}</p>
</body>
</html>"""

    # ------------------------------------------------------------------
    # 内部：数据获取
    # ------------------------------------------------------------------
    async def _fetch_blogger_profile(self, uid: Optional[UUID]) -> dict:
        """从 StyleProfileRepository 获取博主画像。"""
        if self.style_repo is None or uid is None:
            return {"name": "", "positioning": "", "tone": ""}
        try:
            profile = await self.style_repo.get_by_user(uid)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取 StyleProfile 失败: %s", exc)
            return {"name": "", "positioning": "", "tone": ""}
        if profile is None:
            return {"name": "", "positioning": "", "tone": ""}
        features = profile.features_json if isinstance(profile.features_json, dict) else {}
        return {
            "name": str(features.get("name", "")),
            "positioning": str(features.get("positioning", "")),
            "tone": str(features.get("tone", "")),
            "content_count": int(profile.content_count or 0),
        }

    async def _fetch_metrics(self, uid: Optional[UUID]) -> dict:
        """汇总关键指标。"""
        if self.content_repo is None or uid is None:
            return {
                "follower_count": 0,
                "avg_engagement_rate": 0.0,
                "viral_count": 0,
                "content_type_distribution": {},
            }
        try:
            metrics = await self.content_repo.get_by_user_range(uid, limit=500)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取 ContentMetric 失败: %s", exc)
            return {
                "follower_count": 0,
                "avg_engagement_rate": 0.0,
                "viral_count": 0,
                "content_type_distribution": {},
            }

        if not metrics:
            return {
                "follower_count": 0,
                "avg_engagement_rate": 0.0,
                "viral_count": 0,
                "content_type_distribution": {},
            }

        total_views = sum(getattr(m, "views", 0) or 0 for m in metrics)
        total_likes = sum(getattr(m, "likes", 0) or 0 for m in metrics)
        total_comments = sum(getattr(m, "comments", 0) or 0 for m in metrics)
        total_shares = sum(getattr(m, "shares", 0) or 0 for m in metrics)
        viral_count = sum(1 for m in metrics if getattr(m, "is_viral", False))
        follower_count = sum(getattr(m, "fan_growth", 0) or 0 for m in metrics)
        engagement_rate = (
            ((total_likes + total_comments + total_shares) / total_views * 100.0)
            if total_views > 0
            else 0.0
        )

        # 内容类型分布：按 platform 维度统计
        type_dist: dict[str, int] = {}
        for m in metrics:
            platform = getattr(m, "platform", "unknown")
            type_dist[platform] = type_dist.get(platform, 0) + 1

        return {
            "follower_count": int(follower_count),
            "avg_engagement_rate": round(float(engagement_rate), 4),
            "viral_count": int(viral_count),
            "content_type_distribution": type_dist,
            "total_views": int(total_views),
            "total_likes": int(total_likes),
        }

    async def _fetch_top_contents(self, uid: Optional[UUID]) -> list[dict]:
        """获取爆款内容列表。"""
        if self.content_repo is None or uid is None:
            return []
        try:
            virals = await self.content_repo.get_viral_contents(uid, limit=5)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取爆款内容失败: %s", exc)
            return []
        return [
            {
                "title": f"爆款 #{idx + 1}",
                "platform": getattr(v, "platform", ""),
                "content_url": getattr(v, "content_url", ""),
                "views": int(getattr(v, "views", 0) or 0),
                "likes": int(getattr(v, "likes", 0) or 0),
                "comments": int(getattr(v, "comments", 0) or 0),
                "shares": int(getattr(v, "shares", 0) or 0),
            }
            for idx, v in enumerate(virals)
        ]

    async def _fetch_fan_demographics(self, uid: Optional[UUID]) -> dict:
        """获取粉丝画像统计。"""
        if self.fan_repo is None or uid is None:
            return {"sample_count": 0, "high_interaction_ratio": 0.0, "long_term_ratio": 0.0}
        try:
            fans = await self.fan_repo.get_by_user(uid, limit=500)
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取粉丝画像失败: %s", exc)
            return {"sample_count": 0, "high_interaction_ratio": 0.0, "long_term_ratio": 0.0}

        if not fans:
            return {"sample_count": 0, "high_interaction_ratio": 0.0, "long_term_ratio": 0.0}

        total = len(fans)
        high_interaction = sum(
            1 for f in fans if getattr(f, "interaction_score", 0.0) >= 0.5
        )
        long_term = sum(
            1 for f in fans if getattr(f, "follow_duration_days", 0) >= 90
        )
        avg_interaction = sum(
            float(getattr(f, "interaction_score", 0.0) or 0.0) for f in fans
        ) / total

        return {
            "sample_count": int(total),
            "high_interaction_ratio": round(high_interaction / total, 4),
            "long_term_ratio": round(long_term / total, 4),
            "avg_interaction_score": round(float(avg_interaction), 4),
        }

    def _render_pdf(self, html: str, kit_data: dict) -> bytes:
        """使用 reportlab 渲染 PDF（内存缓冲区）。"""
        import io

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4)
        styles = getSampleStyleSheet()
        story = []

        blogger = kit_data.get("blogger_profile", {}) or {}
        metrics = kit_data.get("metrics", {}) or {}
        fan_demo = kit_data.get("fan_demographics", {}) or {}
        top_contents = kit_data.get("top_contents", []) or []

        story.append(Paragraph("博主 Media Kit", styles["Title"]))
        story.append(Spacer(1, 12))

        story.append(Paragraph("博主画像", styles["Heading2"]))
        story.append(Paragraph(f"昵称：{blogger.get('name', '-')}", styles["Normal"]))
        story.append(Paragraph(f"定位：{blogger.get('positioning', '-')}", styles["Normal"]))
        story.append(Paragraph(f"风格：{blogger.get('tone', '-')}", styles["Normal"]))
        story.append(Spacer(1, 12))

        story.append(Paragraph("关键指标", styles["Heading2"]))
        story.append(Paragraph(f"粉丝总数：{metrics.get('follower_count', 0)}", styles["Normal"]))
        story.append(
            Paragraph(
                f"平均互动率：{metrics.get('avg_engagement_rate', 0.0)}%",
                styles["Normal"],
            )
        )
        story.append(Paragraph(f"爆款数：{metrics.get('viral_count', 0)}", styles["Normal"]))
        story.append(Spacer(1, 12))

        story.append(Paragraph("Top 内容", styles["Heading2"]))
        for idx, c in enumerate(top_contents[:5]):
            line = (
                f"#{idx + 1} {c.get('title', '无标题')} - "
                f"浏览 {c.get('views', 0)} / 点赞 {c.get('likes', 0)}"
            )
            story.append(Paragraph(line, styles["Normal"]))
        story.append(Spacer(1, 12))

        story.append(Paragraph("粉丝画像", styles["Heading2"]))
        story.append(Paragraph(f"样本数：{fan_demo.get('sample_count', 0)}", styles["Normal"]))
        story.append(
            Paragraph(
                f"高互动占比：{fan_demo.get('high_interaction_ratio', 0.0)}",
                styles["Normal"],
            )
        )
        story.append(
            Paragraph(
                f"长期粉丝占比：{fan_demo.get('long_term_ratio', 0.0)}",
                styles["Normal"],
            )
        )

        doc.build(story)
        pdf_bytes = buffer.getvalue()
        buffer.close()
        return pdf_bytes

    @staticmethod
    def _to_uuid(user_id: Any) -> Optional[UUID]:
        """将 user_id 转为 UUID，失败时返回 None。"""
        if user_id is None:
            return None
        if isinstance(user_id, UUID):
            return user_id
        try:
            return UUID(str(user_id))
        except (ValueError, AttributeError, TypeError):
            logger.warning("invalid user_id %r，无法转为 UUID", user_id)
            return None


__all__ = ["MediaKitGenerator"]
