"""数据访问层（Repository 模式）。

封装 7 张表的 CRUD 操作，所有方法为 async，使用 AsyncSession。

Task 15/16 扩展：
- AccountRepository / AccountGroupRepository: 多账号矩阵
- MCNRepository / PermissionRepository: MCN 与团队权限
"""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.models import (
    Account,
    AccountGroup,
    AccountGroupMember,
    BrandDeal,
    ContentMetric,
    FanProfile,
    MCNMember,
    MCNOrganization,
    Rule,
    StyleProfile,
    Task,
    TeamPermission,
    User,
    VideoTracking,
    VideoTrackingMeta,
)


def hash_fan_id(raw_fan_id: str, salt: str = "") -> str:
    """对粉丝原始 ID 进行 sha256 哈希脱敏。

    Args:
        raw_fan_id: 粉丝原始 ID（平台 UID / openid 等）。
        salt: 可选盐值，增强脱敏。

    Returns:
        64 字符 hex 哈希字符串。
    """
    payload = f"{salt}:{raw_fan_id}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class UserRepository:
    """博主用户数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: UUID) -> Optional[User]:
        """按主键查询用户。"""
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> Optional[User]:
        """按邮箱查询用户。"""
        stmt = select(User).where(User.email == email)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(self, email: str, name: str, api_key_encrypted: Optional[str] = None) -> User:
        """创建用户。"""
        user = User(email=email, name=name, api_key_encrypted=api_key_encrypted)
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update_api_key(self, user_id: UUID, api_key_encrypted: str) -> Optional[User]:
        """更新用户加密 API Key。"""
        user = await self.get_by_id(user_id)
        if user is None:
            return None
        user.api_key_encrypted = api_key_encrypted
        await self.session.flush()
        await self.session.refresh(user)
        return user


class TaskRepository:
    """工作流任务数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, task_id: UUID) -> Optional[Task]:
        """按主键查询任务。"""
        return await self.session.get(Task, task_id)

    async def get_by_user(
        self,
        user_id: UUID,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[Task]:
        """查询用户任务，可按状态过滤。"""
        stmt = select(Task).where(Task.user_id == user_id)
        if status is not None:
            stmt = stmt.where(Task.status == status)
        stmt = stmt.order_by(desc(Task.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def create(
        self,
        user_id: UUID,
        stage: str,
        payload: Optional[dict] = None,
        status: str = "pending",
    ) -> Task:
        """创建任务。"""
        task = Task(user_id=user_id, stage=stage, status=status, payload=payload)
        self.session.add(task)
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def update_status(
        self,
        task_id: UUID,
        status: str,
        rejection_feedback: Optional[str] = None,
    ) -> Optional[Task]:
        """更新任务状态。"""
        task = await self.get_by_id(task_id)
        if task is None:
            return None
        task.status = status
        if rejection_feedback is not None:
            task.rejection_feedback = rejection_feedback
        await self.session.flush()
        await self.session.refresh(task)
        return task

    async def update_result(self, task_id: UUID, result: dict) -> Optional[Task]:
        """更新任务结果。"""
        task = await self.get_by_id(task_id)
        if task is None:
            return None
        task.result = result
        await self.session.flush()
        await self.session.refresh(task)
        return task


class RuleRepository:
    """博主规则配置数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_user(self, user_id: UUID) -> Optional[Rule]:
        """查询用户规则（单条）。"""
        stmt = select(Rule).where(Rule.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(
        self,
        user_id: UUID,
        publish_times: Optional[list] = None,
        daily_limit: Optional[int] = None,
        auto_reply_keywords: Optional[list] = None,
        price_floor: Optional[int] = None,
        revision_limit: Optional[int] = None,
    ) -> Rule:
        """插入或更新用户规则。"""
        rule = await self.get_by_user(user_id)
        if rule is None:
            rule = Rule(
                user_id=user_id,
                publish_times=publish_times,
                daily_limit=daily_limit if daily_limit is not None else 3,
                auto_reply_keywords=auto_reply_keywords,
                price_floor=price_floor if price_floor is not None else 0,
                revision_limit=revision_limit if revision_limit is not None else 2,
            )
            self.session.add(rule)
        else:
            if publish_times is not None:
                rule.publish_times = publish_times
            if daily_limit is not None:
                rule.daily_limit = daily_limit
            if auto_reply_keywords is not None:
                rule.auto_reply_keywords = auto_reply_keywords
            if price_floor is not None:
                rule.price_floor = price_floor
            if revision_limit is not None:
                rule.revision_limit = revision_limit
        await self.session.flush()
        await self.session.refresh(rule)
        return rule


class ContentMetricRepository:
    """内容指标数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        task_id: UUID,
        platform: str,
        content_url: str,
        views: int = 0,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
        retention_rate: float = 0.0,
        fan_growth: int = 0,
        is_viral: bool = False,
        recorded_at: Optional[datetime] = None,
    ) -> ContentMetric:
        """创建内容指标记录。"""
        metric = ContentMetric(
            task_id=task_id,
            platform=platform,
            content_url=content_url,
            views=views,
            likes=likes,
            comments=comments,
            shares=shares,
            retention_rate=retention_rate,
            fan_growth=fan_growth,
            is_viral=is_viral,
            recorded_at=recorded_at,
        )
        self.session.add(metric)
        await self.session.flush()
        await self.session.refresh(metric)
        return metric

    async def get_by_task(self, task_id: UUID) -> list[ContentMetric]:
        """查询任务的所有指标。"""
        stmt = select(ContentMetric).where(ContentMetric.task_id == task_id)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_user_range(
        self,
        user_id: UUID,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        limit: int = 500,
    ) -> list[ContentMetric]:
        """查询用户在时间范围内的内容指标（通过 task 关联 user）。"""
        stmt = (
            select(ContentMetric)
            .join(Task, ContentMetric.task_id == Task.id)
            .where(Task.user_id == user_id)
        )
        if start is not None:
            stmt = stmt.where(ContentMetric.recorded_at >= start)
        if end is not None:
            stmt = stmt.where(ContentMetric.recorded_at <= end)
        stmt = stmt.order_by(desc(ContentMetric.recorded_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_viral_contents(
        self,
        user_id: UUID,
        limit: int = 50,
    ) -> list[ContentMetric]:
        """查询用户的爆款内容（is_viral=True）。"""
        stmt = (
            select(ContentMetric)
            .join(Task, ContentMetric.task_id == Task.id)
            .where(Task.user_id == user_id, ContentMetric.is_viral.is_(True))
            .order_by(desc(ContentMetric.views))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class FanProfileRepository:
    """粉丝画像数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self,
        user_id: UUID,
        fan_id_hash: str,
        interaction_score: Optional[float] = None,
        comment_count: Optional[int] = None,
        follow_duration_days: Optional[int] = None,
        last_active: Optional[datetime] = None,
    ) -> FanProfile:
        """插入或更新粉丝画像（按 user_id + fan_id_hash 唯一）。"""
        stmt = select(FanProfile).where(
            FanProfile.user_id == user_id,
            FanProfile.fan_id_hash == fan_id_hash,
        )
        result = await self.session.execute(stmt)
        fan = result.scalar_one_or_none()
        if fan is None:
            fan = FanProfile(
                user_id=user_id,
                fan_id_hash=fan_id_hash,
                interaction_score=interaction_score if interaction_score is not None else 0.0,
                comment_count=comment_count if comment_count is not None else 0,
                follow_duration_days=follow_duration_days if follow_duration_days is not None else 0,
                last_active=last_active or datetime.utcnow(),
            )
            self.session.add(fan)
        else:
            if interaction_score is not None:
                fan.interaction_score = interaction_score
            if comment_count is not None:
                fan.comment_count = comment_count
            if follow_duration_days is not None:
                fan.follow_duration_days = follow_duration_days
            if last_active is not None:
                fan.last_active = last_active
        await self.session.flush()
        await self.session.refresh(fan)
        return fan

    async def get_by_user(self, user_id: UUID, limit: int = 100) -> list[FanProfile]:
        """查询用户的所有粉丝画像。"""
        stmt = (
            select(FanProfile)
            .where(FanProfile.user_id == user_id)
            .order_by(desc(FanProfile.interaction_score))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_top_fans(self, user_id: UUID, limit: int = 10) -> list[FanProfile]:
        """查询用户互动最高的 Top 粉丝。"""
        stmt = (
            select(FanProfile)
            .where(FanProfile.user_id == user_id)
            .order_by(desc(FanProfile.interaction_score))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class BrandDealRepository:
    """商单数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        user_id: UUID,
        brand_name: str,
        deal_type: str,
        price: int = 0,
        status: str = "pending",
    ) -> BrandDeal:
        """创建商单。"""
        deal = BrandDeal(
            user_id=user_id,
            brand_name=brand_name,
            deal_type=deal_type,
            price=price,
            status=status,
        )
        self.session.add(deal)
        await self.session.flush()
        await self.session.refresh(deal)
        return deal

    async def get_by_user(self, user_id: UUID, limit: int = 100) -> list[BrandDeal]:
        """查询用户的所有商单。"""
        stmt = (
            select(BrandDeal)
            .where(BrandDeal.user_id == user_id)
            .order_by(desc(BrandDeal.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_status(self, status: str, limit: int = 100) -> list[BrandDeal]:
        """按状态查询商单。"""
        stmt = (
            select(BrandDeal)
            .where(BrandDeal.status == status)
            .order_by(desc(BrandDeal.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class StyleProfileRepository:
    """博主风格画像数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_user(self, user_id: UUID) -> Optional[StyleProfile]:
        """查询用户风格画像（单条）。"""
        stmt = select(StyleProfile).where(StyleProfile.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(
        self,
        user_id: UUID,
        features_json: Optional[dict] = None,
        content_count: Optional[int] = None,
    ) -> StyleProfile:
        """插入或更新用户风格画像。"""
        profile = await self.get_by_user(user_id)
        if profile is None:
            profile = StyleProfile(
                user_id=user_id,
                features_json=features_json,
                content_count=content_count if content_count is not None else 0,
            )
            self.session.add(profile)
        else:
            if features_json is not None:
                profile.features_json = features_json
            if content_count is not None:
                profile.content_count = content_count
        await self.session.flush()
        await self.session.refresh(profile)
        return profile


# ===========================================================================
# Task 15: 多账号矩阵
# ===========================================================================
class AccountRepository:
    """多账号矩阵数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_user(self, user_id: UUID, limit: int = 200) -> list[Account]:
        """查询用户的所有账号。"""
        stmt = (
            select(Account)
            .where(Account.user_id == user_id)
            .order_by(desc(Account.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, account_id: UUID) -> Optional[Account]:
        """按主键查询账号。"""
        return await self.session.get(Account, account_id)

    async def create(
        self,
        user_id: UUID,
        platform: str,
        account_name: str,
        account_id: str,
        positioning: str = "",
        access_token_encrypted: Optional[str] = None,
        follower_count: int = 0,
        is_active: bool = True,
    ) -> Account:
        """创建账号。"""
        account = Account(
            user_id=user_id,
            platform=platform,
            account_name=account_name,
            account_id=account_id,
            positioning=positioning,
            access_token_encrypted=access_token_encrypted,
            follower_count=follower_count,
            is_active=is_active,
        )
        self.session.add(account)
        await self.session.flush()
        await self.session.refresh(account)
        return account

    async def update(
        self,
        account_id: UUID,
        **fields: object,
    ) -> Optional[Account]:
        """更新账号字段。"""
        account = await self.get_by_id(account_id)
        if account is None:
            return None
        for key, value in fields.items():
            if hasattr(account, key) and value is not None:
                setattr(account, key, value)
        await self.session.flush()
        await self.session.refresh(account)
        return account

    async def delete(self, account_id: UUID) -> bool:
        """删除账号。返回是否实际删除。"""
        account = await self.get_by_id(account_id)
        if account is None:
            return False
        await self.session.delete(account)
        await self.session.flush()
        return True

    async def get_by_group(self, group_id: UUID) -> list[Account]:
        """查询分组下的所有账号。"""
        stmt = (
            select(Account)
            .join(AccountGroupMember, AccountGroupMember.account_id == Account.id)
            .where(AccountGroupMember.group_id == group_id)
            .order_by(desc(Account.created_at))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_credentials(self, account_id: UUID) -> Optional[Account]:
        """获取账号凭证记录。

        Repository 层不做解密，返回 Account 对象（含 credentials_encrypted
        或旧的 access_token_encrypted），由上层 CredentialManager 解密。
        """
        return await self.get_by_id(account_id)

    async def get_by_user_platform(
        self, user_id: UUID, platform: str
    ) -> Optional[Account]:
        """获取用户在某平台的账号（单条）。"""
        stmt = select(Account).where(
            Account.user_id == user_id,
            Account.platform == platform,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def update_credentials(
        self,
        account_id: UUID,
        credentials_encrypted: str,
        refresh_token_encrypted: Optional[str] = None,
        token_expires_at: Optional[datetime] = None,
    ) -> Optional[Account]:
        """更新账号凭证。

        Args:
            account_id: 账号 ID。
            credentials_encrypted: 加密后的多字段凭证 JSON 字符串。
            refresh_token_encrypted: 加密后的 OAuth 刷新令牌（可选）。
            token_expires_at: Token 过期时间（可选）。
        """
        account = await self.get_by_id(account_id)
        if account is None:
            return None
        account.credentials_encrypted = credentials_encrypted
        if refresh_token_encrypted is not None:
            account.refresh_token_encrypted = refresh_token_encrypted
        if token_expires_at is not None:
            account.token_expires_at = token_expires_at
        await self.session.flush()
        await self.session.refresh(account)
        return account

    async def update_status(
        self, account_id: UUID, status: str
    ) -> Optional[Account]:
        """更新账号状态（active / expired / needs_reauth / error）。"""
        account = await self.get_by_id(account_id)
        if account is None:
            return None
        account.account_status = status
        await self.session.flush()
        await self.session.refresh(account)
        return account

    async def get_expiring_soon(self, hours: int = 1) -> list[Account]:
        """获取 token 即将过期（指定小时内）的活跃账号列表。

        查询条件：
        - token_expires_at IS NOT NULL
        - token_expires_at <= now() + interval '{hours} hours'
        - account_status = 'active'
        """
        threshold = datetime.now(timezone.utc) + timedelta(hours=hours)
        stmt = (
            select(Account)
            .where(
                Account.token_expires_at.is_not(None),
                Account.token_expires_at <= threshold,
                Account.account_status == "active",
            )
            .order_by(Account.token_expires_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class AccountGroupRepository:
    """账号分组数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_user(self, user_id: UUID, limit: int = 100) -> list[AccountGroup]:
        """查询用户的所有分组。"""
        stmt = (
            select(AccountGroup)
            .where(AccountGroup.user_id == user_id)
            .order_by(desc(AccountGroup.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, group_id: UUID) -> Optional[AccountGroup]:
        """按主键查询分组。"""
        return await self.session.get(AccountGroup, group_id)

    async def create(
        self,
        user_id: UUID,
        group_name: str,
        description: str = "",
    ) -> AccountGroup:
        """创建分组。"""
        group = AccountGroup(
            user_id=user_id,
            group_name=group_name,
            description=description,
        )
        self.session.add(group)
        await self.session.flush()
        await self.session.refresh(group)
        return group

    async def add_member(self, group_id: UUID, account_id: UUID) -> AccountGroupMember:
        """将账号加入分组。若已存在则返回既有记录。"""
        stmt = select(AccountGroupMember).where(
            AccountGroupMember.group_id == group_id,
            AccountGroupMember.account_id == account_id,
        )
        result = await self.session.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing is not None:
            return existing
        member = AccountGroupMember(group_id=group_id, account_id=account_id)
        self.session.add(member)
        await self.session.flush()
        await self.session.refresh(member)
        return member

    async def remove_member(self, group_id: UUID, account_id: UUID) -> bool:
        """将账号移出分组。返回是否实际移除。"""
        stmt = select(AccountGroupMember).where(
            AccountGroupMember.group_id == group_id,
            AccountGroupMember.account_id == account_id,
        )
        result = await self.session.execute(stmt)
        member = result.scalar_one_or_none()
        if member is None:
            return False
        await self.session.delete(member)
        await self.session.flush()
        return True

    async def get_members(self, group_id: UUID) -> list[AccountGroupMember]:
        """查询分组的所有成员关联记录。"""
        stmt = (
            select(AccountGroupMember)
            .where(AccountGroupMember.group_id == group_id)
            .order_by(desc(AccountGroupMember.created_at))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


# ===========================================================================
# Task 16: MCN API 开放
# ===========================================================================
class MCNRepository:
    """MCN 机构与签约成员数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_org(
        self,
        name: str,
        contact_email: str,
        contact_phone: str = "",
    ) -> MCNOrganization:
        """创建 MCN 机构。"""
        org = MCNOrganization(
            name=name,
            contact_email=contact_email,
            contact_phone=contact_phone,
        )
        self.session.add(org)
        await self.session.flush()
        await self.session.refresh(org)
        return org

    async def get_org(self, mcn_id: UUID) -> Optional[MCNOrganization]:
        """按主键查询 MCN 机构。"""
        return await self.session.get(MCNOrganization, mcn_id)

    async def add_member(
        self,
        mcn_id: UUID,
        user_id: UUID,
        role: str = "blogger",
    ) -> MCNMember:
        """添加 MCN 成员。若已存在则更新角色。"""
        stmt = select(MCNMember).where(
            MCNMember.mcn_id == mcn_id,
            MCNMember.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing is not None:
            existing.role = role
            await self.session.flush()
            await self.session.refresh(existing)
            return existing
        member = MCNMember(mcn_id=mcn_id, user_id=user_id, role=role)
        self.session.add(member)
        await self.session.flush()
        await self.session.refresh(member)
        return member

    async def get_members(self, mcn_id: UUID) -> list[MCNMember]:
        """查询 MCN 的所有签约成员。"""
        stmt = (
            select(MCNMember)
            .where(MCNMember.mcn_id == mcn_id)
            .order_by(desc(MCNMember.joined_at))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_user_orgs(self, user_id: UUID) -> list[MCNMember]:
        """查询用户加入的所有 MCN（返回 MCNMember 记录）。"""
        stmt = (
            select(MCNMember)
            .where(MCNMember.user_id == user_id)
            .order_by(desc(MCNMember.joined_at))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class PermissionRepository:
    """团队协作权限数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def grant(
        self,
        user_id: UUID,
        resource: str,
        permission: str,
        granted_by: UUID,
    ) -> TeamPermission:
        """授予权限。若已存在则更新。"""
        stmt = select(TeamPermission).where(
            TeamPermission.user_id == user_id,
            TeamPermission.resource == resource,
        )
        result = await self.session.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing is not None:
            existing.permission = permission
            existing.granted_by = granted_by
            existing.granted_at = datetime.utcnow()
            await self.session.flush()
            await self.session.refresh(existing)
            return existing
        perm = TeamPermission(
            user_id=user_id,
            resource=resource,
            permission=permission,
            granted_by=granted_by,
        )
        self.session.add(perm)
        await self.session.flush()
        await self.session.refresh(perm)
        return perm

    async def revoke(self, user_id: UUID, resource: str) -> bool:
        """撤销权限。返回是否实际撤销。"""
        stmt = select(TeamPermission).where(
            TeamPermission.user_id == user_id,
            TeamPermission.resource == resource,
        )
        result = await self.session.execute(stmt)
        perm = result.scalar_one_or_none()
        if perm is None:
            return False
        await self.session.delete(perm)
        await self.session.flush()
        return True

    async def check(self, user_id: UUID, resource: str) -> Optional[TeamPermission]:
        """查询用户对某资源的权限记录。"""
        stmt = select(TeamPermission).where(
            TeamPermission.user_id == user_id,
            TeamPermission.resource == resource,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_user_permissions(self, user_id: UUID) -> list[TeamPermission]:
        """查询用户的所有权限记录。"""
        stmt = (
            select(TeamPermission)
            .where(TeamPermission.user_id == user_id)
            .order_by(desc(TeamPermission.granted_at))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


# ===========================================================================
# 视频追踪与统计
# ===========================================================================
class VideoTrackingRepository:
    """视频追踪数据点数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, tracking_id: int) -> Optional[VideoTracking]:
        """按主键查询追踪数据点。"""
        return await self.session.get(VideoTracking, tracking_id)

    async def create(
        self,
        platform: str,
        video_title: str,
        publish_date: str,
        hours_since_publish: float = 0.0,
        plays: int = 0,
        likes: int = 0,
        comments: int = 0,
        shares: int = 0,
        favorites: int = 0,
        ctr5s: Optional[float] = None,
        avg_duration_sec: Optional[float] = None,
        engagement_rate: float = 0.0,
        plays_per_hour: float = 0.0,
        cumulative_growth: int = 0,
        predicted_final_plays: Optional[int] = None,
        predicted_tier: Optional[str] = None,
        confidence: Optional[float] = None,
        checkpoint_time: Optional[datetime] = None,
    ) -> VideoTracking:
        """创建视频追踪数据点。"""
        tracking = VideoTracking(
            platform=platform,
            video_title=video_title,
            publish_date=publish_date,
            hours_since_publish=hours_since_publish,
            plays=plays,
            likes=likes,
            comments=comments,
            shares=shares,
            favorites=favorites,
            ctr5s=ctr5s,
            avg_duration_sec=avg_duration_sec,
            engagement_rate=engagement_rate,
            plays_per_hour=plays_per_hour,
            cumulative_growth=cumulative_growth,
            predicted_final_plays=predicted_final_plays,
            predicted_tier=predicted_tier,
            confidence=confidence,
            checkpoint_time=checkpoint_time or datetime.utcnow(),
        )
        self.session.add(tracking)
        await self.session.flush()
        await self.session.refresh(tracking)
        return tracking

    async def get_by_video(
        self,
        platform: str,
        video_title: str,
        limit: int = 500,
    ) -> list[VideoTracking]:
        """查询某视频的所有追踪数据点（按检查时间升序）。"""
        stmt = (
            select(VideoTracking)
            .where(
                VideoTracking.platform == platform,
                VideoTracking.video_title == video_title,
            )
            .order_by(VideoTracking.checkpoint_time)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_latest(
        self,
        platform: str,
        video_title: str,
    ) -> Optional[VideoTracking]:
        """查询某视频的最新追踪数据点。"""
        stmt = (
            select(VideoTracking)
            .where(
                VideoTracking.platform == platform,
                VideoTracking.video_title == video_title,
            )
            .order_by(desc(VideoTracking.checkpoint_time))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_platform(
        self,
        platform: str,
        limit: int = 500,
    ) -> list[VideoTracking]:
        """按平台查询追踪数据点。"""
        stmt = (
            select(VideoTracking)
            .where(VideoTracking.platform == platform)
            .order_by(desc(VideoTracking.checkpoint_time))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update(
        self,
        tracking_id: int,
        **fields: object,
    ) -> Optional[VideoTracking]:
        """更新追踪数据点字段。"""
        tracking = await self.get_by_id(tracking_id)
        if tracking is None:
            return None
        for key, value in fields.items():
            if hasattr(tracking, key) and value is not None:
                setattr(tracking, key, value)
        await self.session.flush()
        await self.session.refresh(tracking)
        return tracking

    async def delete(self, tracking_id: int) -> bool:
        """删除追踪数据点。返回是否实际删除。"""
        tracking = await self.get_by_id(tracking_id)
        if tracking is None:
            return False
        await self.session.delete(tracking)
        await self.session.flush()
        return True


class VideoTrackingMetaRepository:
    """视频追踪元信息数据访问。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, meta_id: int) -> Optional[VideoTrackingMeta]:
        """按主键查询追踪元信息。"""
        return await self.session.get(VideoTrackingMeta, meta_id)

    async def create(
        self,
        platform: str,
        video_title: str,
        publish_date: str,
        baseline_plays: int = 0,
        tracking_active: bool = True,
        tracking_started: Optional[datetime] = None,
    ) -> VideoTrackingMeta:
        """创建视频追踪元信息。"""
        meta = VideoTrackingMeta(
            platform=platform,
            video_title=video_title,
            publish_date=publish_date,
            baseline_plays=baseline_plays,
            tracking_active=tracking_active,
            tracking_started=tracking_started or datetime.utcnow(),
        )
        self.session.add(meta)
        await self.session.flush()
        await self.session.refresh(meta)
        return meta

    async def get_by_video(
        self,
        platform: str,
        video_title: str,
    ) -> Optional[VideoTrackingMeta]:
        """按平台与视频标题查询追踪元信息（单条）。"""
        stmt = select(VideoTrackingMeta).where(
            VideoTrackingMeta.platform == platform,
            VideoTrackingMeta.video_title == video_title,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active(self, limit: int = 500) -> list[VideoTrackingMeta]:
        """查询所有处于活跃追踪状态的元信息。"""
        stmt = (
            select(VideoTrackingMeta)
            .where(VideoTrackingMeta.tracking_active.is_(True))
            .order_by(desc(VideoTrackingMeta.tracking_started))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_platform(
        self,
        platform: str,
        limit: int = 500,
    ) -> list[VideoTrackingMeta]:
        """按平台查询追踪元信息。"""
        stmt = (
            select(VideoTrackingMeta)
            .where(VideoTrackingMeta.platform == platform)
            .order_by(desc(VideoTrackingMeta.tracking_started))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_tracking_active(
        self,
        meta_id: int,
        tracking_active: bool,
    ) -> Optional[VideoTrackingMeta]:
        """更新追踪活跃状态。"""
        meta = await self.get_by_id(meta_id)
        if meta is None:
            return None
        meta.tracking_active = tracking_active
        await self.session.flush()
        await self.session.refresh(meta)
        return meta

    async def update_baseline(
        self,
        meta_id: int,
        baseline_plays: int,
    ) -> Optional[VideoTrackingMeta]:
        """更新基线播放量。"""
        meta = await self.get_by_id(meta_id)
        if meta is None:
            return None
        meta.baseline_plays = baseline_plays
        await self.session.flush()
        await self.session.refresh(meta)
        return meta

    async def delete(self, meta_id: int) -> bool:
        """删除追踪元信息。返回是否实际删除。"""
        meta = await self.get_by_id(meta_id)
        if meta is None:
            return False
        await self.session.delete(meta)
        await self.session.flush()
        return True
