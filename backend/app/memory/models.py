"""SQLAlchemy ORM 模型。

CreatorFlow 共享记忆层包含 7 张核心表：
- users: 博主用户
- tasks: 工作流任务
- rules: 博主规则配置
- content_metrics: 内容指标
- fan_profiles: 粉丝画像（fan_id_hash 哈希脱敏）
- brand_deals: 商单
- style_profiles: 博主风格画像

Task 15 多账号矩阵扩展：
- accounts: 博主多平台账号
- account_groups: 账号分组
- account_group_members: 分组-账号关联

Task 16 MCN API 开放扩展：
- mcn_organizations: MCN 机构
- mcn_members: MCN 签约成员
- team_permissions: 团队协作权限
"""
from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    """博主用户。"""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    api_key_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    rules: Mapped[list["Rule"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    style_profile: Mapped[Optional["StyleProfile"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )


class Task(Base):
    """工作流任务。"""

    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    stage: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    rejection_feedback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="tasks")
    metrics: Mapped[list["ContentMetric"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class Rule(Base):
    """博主规则配置。"""

    __tablename__ = "rules"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    publish_times: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    auto_reply_keywords: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    price_floor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    revision_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="rules")


class ContentMetric(Base):
    """内容指标。"""

    __tablename__ = "content_metrics"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    content_url: Mapped[str] = mapped_column(String(512), nullable=False)
    views: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retention_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fan_growth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_viral: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    task: Mapped["Task"] = relationship(back_populates="metrics")


class FanProfile(Base):
    """粉丝画像。fan_id_hash 使用 sha256 哈希脱敏。"""

    __tablename__ = "fan_profiles"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    fan_id_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    interaction_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    last_active: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    follow_duration_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class BrandDeal(Base):
    """商单。"""

    __tablename__ = "brand_deals"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    brand_name: Mapped[str] = mapped_column(String(128), nullable=False)
    deal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StyleProfile(Base):
    """博主风格画像。features_json 含句长/高频词/emoji模式/段落结构。"""

    __tablename__ = "style_profiles"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    features_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    content_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="style_profile")


# ===========================================================================
# Task 15: 多账号矩阵
# ===========================================================================
class Account(Base):
    """多账号矩阵中的单个账号配置。

    一个博主可在多个平台拥有多个账号，credentials_encrypted 加密存储多字段凭证。
    保留 access_token_encrypted 字段用于向后兼容（迁移脚本会将其值转入 credentials_encrypted）。
    """

    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    account_name: Mapped[str] = mapped_column(String(128), nullable=False)
    account_id: Mapped[str] = mapped_column(String(128), nullable=False)
    access_token_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 多字段凭证加密存储（JSON 格式，替代 access_token_encrypted）
    credentials_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 接入方式：oauth / cookies / qrcode / manual
    auth_type: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")
    # OAuth 刷新令牌加密存储
    refresh_token_encrypted: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Token 过期时间
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # 账号状态：active / expired / needs_reauth / error
    account_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )
    positioning: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    follower_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AccountGroup(Base):
    """账号分组：将多个账号聚合为一组用于批量分发。"""

    __tablename__ = "account_groups"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    group_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    members: Mapped[list["AccountGroupMember"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class AccountGroupMember(Base):
    """分组-账号关联表。"""

    __tablename__ = "account_group_members"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("account_groups.id"), nullable=False, index=True
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    group: Mapped["AccountGroup"] = relationship(back_populates="members")
    account: Mapped["Account"] = relationship()


# ===========================================================================
# Task 16: MCN API 开放
# ===========================================================================
class MCNOrganization(Base):
    """MCN 机构。"""

    __tablename__ = "mcn_organizations"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    members: Mapped[list["MCNMember"]] = relationship(
        back_populates="mcn", cascade="all, delete-orphan"
    )


class MCNMember(Base):
    """MCN 签约成员。role: owner / manager / blogger。"""

    __tablename__ = "mcn_members"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    mcn_id: Mapped[UUID] = mapped_column(
        ForeignKey("mcn_organizations.id"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="blogger")
    joined_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    mcn: Mapped["MCNOrganization"] = relationship(back_populates="members")


class TeamPermission(Base):
    """团队协作权限。permission: view / edit / admin（view < edit < admin）。"""

    __tablename__ = "team_permissions"

    id: Mapped[UUID] = mapped_column(
        server_default=func.gen_random_uuid(), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    permission: Mapped[str] = mapped_column(String(32), nullable=False, default="view")
    granted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


# ===========================================================================
# 视频追踪与统计
# ===========================================================================
class VideoStats(Base):
    """视频统计快照。

    platform 用于区分不同平台数据：douyin / xiaohongshu / bilibili。
    每条记录为某视频在某一时刻的统计快照。
    """

    __tablename__ = "video_stats"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    video_title: Mapped[str] = mapped_column(String(256), nullable=False)
    video_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    plays: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    favorites: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )


class VideoTracking(Base):
    """视频追踪数据点。

    platform: douyin / xiaohongshu / bilibili。
    记录视频发布后各时间检查点的播放与互动数据，以及预测指标。
    """

    __tablename__ = "video_tracking"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    video_title: Mapped[str] = mapped_column(String(256), nullable=False)
    publish_date: Mapped[str] = mapped_column(String(32), nullable=False)
    checkpoint_time: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    hours_since_publish: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    plays: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comments: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shares: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    favorites: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ctr5s: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    engagement_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    plays_per_hour: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cumulative_growth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    predicted_final_plays: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    predicted_tier: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class VideoTrackingMeta(Base):
    """视频追踪元信息。

    platform: douyin / xiaohongshu / bilibili。
    记录某视频追踪任务的起始状态与基线数据，tracking_active 控制是否继续追踪。
    """

    __tablename__ = "video_tracking_meta"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    video_title: Mapped[str] = mapped_column(String(256), nullable=False)
    publish_date: Mapped[str] = mapped_column(String(32), nullable=False)
    tracking_started: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    baseline_plays: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tracking_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
