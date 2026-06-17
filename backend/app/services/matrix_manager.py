"""多账号矩阵管理器（Task 15）。

提供：
- 账号 / 分组 CRUD
- 内容分发：将同一内容分发至分组内各账号对应平台
- 矩阵级数据汇总看板与指标

外部调用失败时优雅降级（返回 status=error 的结果，不抛异常打断流程）。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.models import Account, AccountGroup, ContentMetric, Task
from app.memory.repositories import (
    AccountGroupRepository,
    AccountRepository,
    ContentMetricRepository,
    TaskRepository,
)
from app.platforms.registry import registry as platform_registry
from app.services.credential_manager import CredentialManager, get_credential_manager

logger = logging.getLogger(__name__)


def _cookies_to_string(cookies: dict) -> str:
    """将 cookies dict 转换为 cookie 字符串（key=value; key=value）。

    用于小红书 / 视频号等以 cookie 字符串作为 access_token 的平台。
    """
    if not cookies:
        return ""
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


def _account_to_dict(account: Account) -> dict:
    """将 Account ORM 对象转为 dict（不暴露加密 token）。"""
    return {
        "id": str(account.id),
        "user_id": str(account.user_id),
        "platform": account.platform,
        "account_name": account.account_name,
        "account_id": account.account_id,
        "positioning": account.positioning,
        "follower_count": account.follower_count,
        "is_active": account.is_active,
        "created_at": account.created_at.isoformat() if account.created_at else None,
        "updated_at": account.updated_at.isoformat() if account.updated_at else None,
    }


def _group_to_dict(group: AccountGroup, member_count: int = 0) -> dict:
    """将 AccountGroup ORM 对象转为 dict。"""
    return {
        "id": str(group.id),
        "user_id": str(group.user_id),
        "group_name": group.group_name,
        "description": group.description,
        "member_count": member_count,
        "created_at": group.created_at.isoformat() if group.created_at else None,
    }


class MatrixManager:
    """多账号矩阵管理器。

    通过注入 AsyncSession 操作数据库；分发时调用 PlatformRegistry 获取
    平台适配器，适配器失败时返回 error 状态。
    """

    def __init__(
        self,
        session: AsyncSession,
        credential_manager: Optional[CredentialManager] = None,
    ) -> None:
        self.session = session
        self.account_repo = AccountRepository(session)
        self.group_repo = AccountGroupRepository(session)
        self.metric_repo = ContentMetricRepository(session)
        self.task_repo = TaskRepository(session)
        self.credential_manager = credential_manager or get_credential_manager()

    # ------------------------------------------------------------------
    # 账号管理
    # ------------------------------------------------------------------
    async def create_account(
        self,
        user_id: str,
        platform: str,
        account_name: str,
        positioning: str,
        account_id: Optional[str] = None,
        access_token_encrypted: Optional[str] = None,
        follower_count: int = 0,
    ) -> dict:
        """创建账号配置。

        Args:
            user_id: 博主 ID（字符串形式 UUID）。
            platform: 平台名（wechat / xiaohongshu / ...）。
            account_name: 账号显示名。
            positioning: 账号定位描述。
            account_id: 平台原生账号 ID（未提供时与 account_name 一致）。
            access_token_encrypted: 加密后的 access token（可选）。
            follower_count: 初始粉丝数。

        Returns:
            账号信息 dict。
        """
        account = await self.account_repo.create(
            user_id=UUID(user_id),
            platform=platform,
            account_name=account_name,
            account_id=account_id or account_name,
            positioning=positioning,
            access_token_encrypted=access_token_encrypted,
            follower_count=follower_count,
        )
        await self.session.commit()
        return _account_to_dict(account)

    async def list_accounts(self, user_id: str) -> list[dict]:
        """列出博主所有账号。"""
        accounts = await self.account_repo.get_by_user(UUID(user_id))
        return [_account_to_dict(a) for a in accounts]

    # ------------------------------------------------------------------
    # 分组管理
    # ------------------------------------------------------------------
    async def create_group(
        self,
        user_id: str,
        group_name: str,
        account_ids: list[str],
        description: str = "",
    ) -> dict:
        """创建账号分组并添加成员。

        Args:
            user_id: 博主 ID。
            group_name: 分组名。
            account_ids: 初始成员账号 ID 列表。
            description: 分组描述。

        Returns:
            分组信息 dict（含 member_count）。
        """
        group = await self.group_repo.create(
            user_id=UUID(user_id),
            group_name=group_name,
            description=description,
        )
        for aid in account_ids:
            try:
                await self.group_repo.add_member(group.id, UUID(aid))
            except Exception as exc:  # noqa: BLE001
                logger.warning("添加分组成员失败 account_id=%s: %s", aid, exc)
        await self.session.commit()
        members = await self.group_repo.get_members(group.id)
        return _group_to_dict(group, member_count=len(members))

    # ------------------------------------------------------------------
    # 内容分发
    # ------------------------------------------------------------------
    async def distribute_content(
        self,
        group_id: str,
        content: dict,
        platforms: list[str],
    ) -> list[dict]:
        """将内容分发至分组内各账号。

        仅分发到 platform 在 platforms 列表中且 is_active=True 的账号。
        调用各平台适配器 create_post；适配器不存在或调用失败时优雅降级。

        Args:
            group_id: 分组 ID。
            content: 标准内容 dict（title / body / media_urls / tags ...）。
            platforms: 允许分发的平台名列表。

        Returns:
            [{"account_id": str, "platform": str, "status": str, "result": dict}]
        """
        target_platforms = {p for p in platforms}
        accounts = await self.account_repo.get_by_group(UUID(group_id))

        results: list[dict] = []
        for account in accounts:
            if not account.is_active:
                continue
            if account.platform not in target_platforms:
                continue
            result = await self._dispatch_to_account(account, content)
            results.append(result)
        return results

    async def _dispatch_to_account(self, account: Account, content: dict) -> dict:
        """调用平台适配器分发内容到单个账号。失败时降级返回 error。

        凭证来源：从 Account 记录解密读取（credentials_encrypted 或旧的
        access_token_encrypted），不再从 content 中取明文 token。
        """
        base = {
            "account_id": str(account.id),
            "platform": account.platform,
        }

        # 1. 检查账号状态
        if not self._check_account_status(account):
            base.update(
                {
                    "status": "skipped",
                    "result": {
                        "detail": (
                            f"account status is '{account.account_status}', "
                            "skip dispatch"
                        )
                    },
                }
            )
            return base

        # 2. 获取平台适配器
        adapter = platform_registry.get(account.platform)
        if adapter is None:
            base.update(
                {
                    "status": "error",
                    "result": {"detail": f"platform '{account.platform}' adapter not registered"},
                }
            )
            return base

        # 3. 从 Account 记录解密凭证
        credentials = self._get_credentials_for_account(account)
        if not credentials:
            logger.warning("账号 %s 凭证为空，跳过分发", account.id)
            base.update(
                {
                    "status": "skipped",
                    "result": {"detail": "missing credentials, skip dispatch"},
                }
            )
            return base

        # 4. 根据平台类型构造适配器参数
        access_token, extra_config = self._build_adapter_params(
            account.platform, credentials
        )

        # 5. 注入 extra_config 到适配器（app_id / open_id / cookies 等）
        if extra_config:
            for key, value in extra_config.items():
                adapter.extra_config[key] = value
            # bilibili 需要设置 cookies 到适配器实例
            if "cookies" in extra_config and hasattr(adapter, "cookies"):
                adapter.cookies = extra_config["cookies"]

        # 6. 调用适配器发布
        try:
            result = await adapter.create_post(content, access_token)
            status = result.get("status", "error")
            base.update({"status": status, "result": result})
        except Exception as exc:  # noqa: BLE001 - 优雅降级
            logger.exception("分发到账号 %s 失败: %s", account.id, exc)
            base.update(
                {
                    "status": "error",
                    "result": {"detail": str(exc)},
                }
            )
        return base

    # ------------------------------------------------------------------
    # 凭证注入辅助方法
    # ------------------------------------------------------------------
    def _check_account_status(self, account: Account) -> bool:
        """检查账号状态是否为 active。

        非 active（expired / needs_reauth / error）时记录告警日志并返回 False。

        Args:
            account: 账号 ORM 对象。

        Returns:
            active 时返回 True，否则 False。
        """
        status = getattr(account, "account_status", None) or "active"
        if status != "active":
            logger.warning(
                "账号 %s 状态为 %s，跳过分发", account.id, status
            )
            return False
        return True

    def _get_credentials_for_account(self, account: Account) -> dict:
        """解密账号凭证，返回 dict 格式。

        优先解密 credentials_encrypted（多字段 JSON）；为空时回退到旧的
        access_token_encrypted（向后兼容）。

        Args:
            account: 账号 ORM 对象。

        Returns:
            凭证 dict（access_token / cookies / app_id 等）；无凭证时返回 {}。
        """
        # 优先使用 credentials_encrypted
        encrypted = getattr(account, "credentials_encrypted", None) or ""
        if encrypted:
            creds = self.credential_manager.decrypt_credentials(encrypted)
            if creds:
                return creds

        # 向后兼容：回退到 access_token_encrypted
        old_encrypted = getattr(account, "access_token_encrypted", None) or ""
        if old_encrypted:
            # 尝试作为加密的凭证 JSON 解密
            creds = self.credential_manager.decrypt_credentials(old_encrypted)
            if creds:
                return creds
            # 解密失败：视为明文 access_token
            return {"access_token": old_encrypted}

        return {}

    def _build_adapter_params(
        self, platform: str, credentials: dict
    ) -> tuple[str, dict]:
        """根据平台类型构造适配器参数。

        - wechat / weibo / douyin：access_token = credentials["access_token"]
        - bilibili：access_token = credentials["access_token"]（bili_jct），
          cookies = credentials["cookies"]
        - xiaohongshu / shipinhao：access_token = cookies_to_string(cookies)

        app_id / open_id / app_secret 等非敏感配置统一放入 extra_config。

        Args:
            platform: 平台名。
            credentials: 解密后的凭证 dict。

        Returns:
            (access_token, extra_config) 元组。
        """
        extra_config: dict = {}

        if platform == "bilibili":
            access_token = str(credentials.get("access_token", "") or "")
            extra_config["cookies"] = credentials.get("cookies", {}) or {}
        elif platform in ("xiaohongshu", "shipinhao"):
            access_token = _cookies_to_string(
                credentials.get("cookies", {}) or {}
            )
        else:  # wechat / weibo / douyin / 其他
            access_token = str(credentials.get("access_token", "") or "")

        # 提取 app_id / open_id / app_secret 等平台特定配置
        for key in ("app_id", "open_id", "app_secret"):
            if key in credentials:
                extra_config[key] = credentials[key]

        return access_token, extra_config

    # ------------------------------------------------------------------
    # 矩阵看板
    # ------------------------------------------------------------------
    async def get_matrix_overview(self, user_id: str) -> dict:
        """矩阵级数据汇总看板。

        Returns:
            {"total_accounts": int, "total_followers": int,
             "total_engagement": float,
             "accounts": [...], "groups": [...]}
        """
        uid = UUID(user_id)
        accounts = await self.account_repo.get_by_user(uid)
        groups = await self.group_repo.get_by_user(uid)

        total_followers = sum(a.follower_count for a in accounts)
        # 互动率：用最近内容指标的 (likes+comments+shares) / max(views,1) 近似
        metrics = await self.metric_repo.get_by_user_range(uid, limit=500)
        total_views = sum(m.views for m in metrics)
        total_interactions = sum(m.likes + m.comments + m.shares for m in metrics)
        total_engagement = (
            total_interactions / total_views if total_views > 0 else 0.0
        )

        group_payloads: list[dict] = []
        for group in groups:
            members = await self.group_repo.get_members(group.id)
            group_payloads.append(_group_to_dict(group, member_count=len(members)))

        return {
            "total_accounts": len(accounts),
            "total_followers": total_followers,
            "total_engagement": round(total_engagement, 4),
            "accounts": [_account_to_dict(a) for a in accounts],
            "groups": group_payloads,
        }

    async def get_matrix_metrics(
        self, user_id: str, period: str = "week"
    ) -> dict:
        """矩阵级指标汇总。

        Args:
            user_id: 博主 ID。
            period: 周期标识（day / week / month / quarter / all）。

        Returns:
            {"period": str, "total_views": int, "total_likes": int,
             "total_comments": int, "by_account": [...], "by_platform": [...]}
        """
        uid = UUID(user_id)
        metrics = await self.metric_repo.get_by_user_range(uid, limit=1000)

        total_views = sum(m.views for m in metrics)
        total_likes = sum(m.likes for m in metrics)
        total_comments = sum(m.comments for m in metrics)

        # 按账号（通过 task → user 的 account_id 字段在 metric 中不存在，
        # 这里按 platform 聚合，账号级用 accounts 列表 + 占位聚合）
        accounts = await self.account_repo.get_by_user(uid)

        by_platform: dict[str, dict[str, int]] = {}
        for m in metrics:
            entry = by_platform.setdefault(
                m.platform,
                {"platform": m.platform, "views": 0, "likes": 0, "comments": 0},
            )
            entry["views"] += m.views
            entry["likes"] += m.likes
            entry["comments"] += m.comments

        # 账号级聚合：当前 ContentMetric 未直接关联 account，
        # 按 platform 匹配账号，将指标归到对应平台下的账号
        by_account: list[dict] = []
        platform_to_accounts: dict[str, list[Account]] = {}
        for acc in accounts:
            platform_to_accounts.setdefault(acc.platform, []).append(acc)

        for platform, entry in by_platform.items():
            accs = platform_to_accounts.get(platform, [])
            for acc in accs:
                by_account.append(
                    {
                        "account_id": str(acc.id),
                        "account_name": acc.account_name,
                        "platform": platform,
                        "views": entry["views"],
                        "likes": entry["likes"],
                        "comments": entry["comments"],
                    }
                )

        return {
            "period": period,
            "total_views": total_views,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "by_account": by_account,
            "by_platform": list(by_platform.values()),
        }


__all__ = ["MatrixManager"]
