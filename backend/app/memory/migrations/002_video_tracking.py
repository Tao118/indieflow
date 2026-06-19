"""迁移脚本：创建视频追踪与统计表。

Revision ID: 0002_video_tracking
Revises: 0001_initial
Create Date: 2024-06-01 00:00:00.000000

包含表：
- video_stats: 视频统计快照（含 platform 字段区分 douyin/xiaohongshu/bilibili）
- video_tracking: 视频追踪数据点（各检查点的播放/互动/预测指标）
- video_tracking_meta: 视频追踪元信息（追踪起始状态与基线数据）

索引：
- video_stats(platform)
- video_tracking(platform)
- video_tracking(platform, video_title, checkpoint_time)
- video_tracking_meta(platform)
- video_tracking_meta(platform, video_title)
- video_tracking_meta(tracking_active)
"""
import sqlalchemy as sa
from alembic import op

# Alembic 修订标识
revision = "0002_video_tracking"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """升级：创建视频追踪与统计相关的三张表。"""

    # 1. video_stats
    op.create_table(
        "video_stats",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("video_title", sa.String(256), nullable=False),
        sa.Column("video_url", sa.String(512), nullable=True),
        sa.Column("plays", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("likes", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("comments", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("shares", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("favorites", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("recorded_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_video_stats_platform", "video_stats", ["platform"])

    # 2. video_tracking
    op.create_table(
        "video_tracking",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("video_title", sa.String(256), nullable=False),
        sa.Column("publish_date", sa.String(32), nullable=False),
        sa.Column("checkpoint_time", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("hours_since_publish", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("plays", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("likes", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("comments", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("shares", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("favorites", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("ctr5s", sa.Float(), nullable=True),
        sa.Column("avg_duration_sec", sa.Float(), nullable=True),
        sa.Column("engagement_rate", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("plays_per_hour", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("cumulative_growth", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("predicted_final_plays", sa.Integer(), nullable=True),
        sa.Column("predicted_tier", sa.String(32), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_video_tracking_platform", "video_tracking", ["platform"])
    # 复合索引：platform + video_title + checkpoint_time（按视频查询追踪时间序列）
    op.create_index(
        "ix_video_tracking_platform_video_title_checkpoint_time",
        "video_tracking",
        ["platform", "video_title", "checkpoint_time"],
    )

    # 3. video_tracking_meta
    op.create_table(
        "video_tracking_meta",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("video_title", sa.String(256), nullable=False),
        sa.Column("publish_date", sa.String(32), nullable=False),
        sa.Column("tracking_started", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("baseline_plays", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("tracking_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_video_tracking_meta_platform", "video_tracking_meta", ["platform"])
    # 复合索引：platform + video_title（按视频查询追踪元信息）
    op.create_index(
        "ix_video_tracking_meta_platform_video_title",
        "video_tracking_meta",
        ["platform", "video_title"],
    )
    # 索引：tracking_active（查询活跃追踪任务）
    op.create_index(
        "ix_video_tracking_meta_tracking_active",
        "video_tracking_meta",
        ["tracking_active"],
    )


def downgrade() -> None:
    """降级：删除视频追踪与统计相关的三张表。"""
    op.drop_table("video_tracking_meta")
    op.drop_table("video_tracking")
    op.drop_table("video_stats")
