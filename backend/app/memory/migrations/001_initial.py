"""初始迁移：创建 CreatorFlow 共享记忆层 7 张表。

Revision ID: 0001_initial
Revises:
Create Date: 2024-01-01 00:00:00.000000

包含表：
- users: 博主用户
- tasks: 工作流任务
- rules: 博主规则配置
- content_metrics: 内容指标
- fan_profiles: 粉丝画像
- brand_deals: 商单
- style_profiles: 博主风格画像

索引：
- tasks(user_id, status)
- content_metrics(task_id, recorded_at)
- fan_profiles(user_id, fan_id_hash)
- brand_deals(user_id, status)
"""
import sqlalchemy as sa
from alembic import op

# Alembic 修订标识
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """升级：创建所有表、索引与外键约束。"""

    # 1. users
    op.create_table(
        "users",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_users_email", "users", ["email"])

    # 2. tasks
    op.create_table(
        "tasks",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("rejection_feedback", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tasks_user_id", "tasks", ["user_id"])
    # 复合索引：user_id + status（按用户与状态查询任务）
    op.create_index("ix_tasks_user_id_status", "tasks", ["user_id", "status"])

    # 3. rules
    op.create_table(
        "rules",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("publish_times", sa.JSON(), nullable=True),
        sa.Column("daily_limit", sa.Integer(), nullable=False, server_default=sa.text("3")),
        sa.Column("auto_reply_keywords", sa.JSON(), nullable=True),
        sa.Column("price_floor", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("revision_limit", sa.Integer(), nullable=False, server_default=sa.text("2")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_rules_user_id", "rules", ["user_id"])

    # 4. content_metrics
    op.create_table(
        "content_metrics",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("content_url", sa.String(512), nullable=False),
        sa.Column("views", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("likes", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("comments", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("shares", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("retention_rate", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("fan_growth", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_viral", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("recorded_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_content_metrics_task_id", "content_metrics", ["task_id"])
    # 复合索引：task_id + recorded_at（按任务与时间范围查询指标）
    op.create_index("ix_content_metrics_task_id_recorded_at", "content_metrics", ["task_id", "recorded_at"])

    # 5. fan_profiles
    op.create_table(
        "fan_profiles",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fan_id_hash", sa.String(128), nullable=False),
        sa.Column("interaction_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("first_seen", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_active", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("comment_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("follow_duration_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fan_profiles_user_id", "fan_profiles", ["user_id"])
    op.create_index("ix_fan_profiles_fan_id_hash", "fan_profiles", ["fan_id_hash"])
    # 复合索引：user_id + fan_id_hash（按用户与粉丝哈希查询）
    op.create_index("ix_fan_profiles_user_id_fan_id_hash", "fan_profiles", ["user_id", "fan_id_hash"])

    # 6. brand_deals
    op.create_table(
        "brand_deals",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("brand_name", sa.String(128), nullable=False),
        sa.Column("deal_type", sa.String(64), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("status", sa.String(32), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brand_deals_user_id", "brand_deals", ["user_id"])
    # 复合索引：user_id + status（按用户与状态查询商单）
    op.create_index("ix_brand_deals_user_id_status", "brand_deals", ["user_id", "status"])

    # 7. style_profiles
    op.create_table(
        "style_profiles",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("features_json", sa.JSON(), nullable=True),
        sa.Column("content_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_style_profiles_user_id", "style_profiles", ["user_id"])


def downgrade() -> None:
    """降级：按反向依赖顺序删除所有表。"""
    op.drop_table("style_profiles")
    op.drop_table("brand_deals")
    op.drop_table("fan_profiles")
    op.drop_table("content_metrics")
    op.drop_table("rules")
    op.drop_table("tasks")
    op.drop_table("users")
