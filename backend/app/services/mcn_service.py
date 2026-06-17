"""MCN 管理服务（Task 16）。

提供：
- MCN 机构创建 / 博主签约 / 签约列表
- MCN 概览：签约博主数、总粉丝量、总互动、矩阵数据
- 批量管理：批量启动工作流、批量配置规则、批量数据拉取
- 团队协作权限管理（view < edit < admin）

外部依赖失败时优雅降级（返回 status=error 的结果，不抛异常打断流程）。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.memory.models import MCNMember, MCNOrganization, TeamPermission
from app.memory.repositories import (
    AccountRepository,
    ContentMetricRepository,
    MCNRepository,
    PermissionRepository,
    TaskRepository,
)

logger = logging.getLogger(__name__)


# 权限层级：view < edit < admin，高权限包含低权限
_PERMISSION_RANK: dict[str, int] = {
    "view": 1,
    "edit": 2,
    "admin": 3,
}


def _permission_rank(permission: str) -> int:
    """返回权限等级数字，未知权限视为 0。"""
    return _PERMISSION_RANK.get(permission, 0)


def _org_to_dict(org: MCNOrganization) -> dict:
    """将 MCNOrganization ORM 对象转为 dict。"""
    return {
        "id": str(org.id),
        "name": org.name,
        "contact_email": org.contact_email,
        "contact_phone": org.contact_phone,
        "created_at": org.created_at.isoformat() if org.created_at else None,
    }


def _member_to_dict(member: MCNMember) -> dict:
    """将 MCNMember ORM 对象转为 dict。"""
    return {
        "id": str(member.id),
        "mcn_id": str(member.mcn_id),
        "user_id": str(member.user_id),
        "role": member.role,
        "joined_at": member.joined_at.isoformat() if member.joined_at else None,
    }


def _permission_to_dict(perm: TeamPermission) -> dict:
    """将 TeamPermission ORM 对象转为 dict。"""
    return {
        "id": str(perm.id),
        "user_id": str(perm.user_id),
        "resource": perm.resource,
        "permission": perm.permission,
        "granted_by": str(perm.granted_by),
        "granted_at": perm.granted_at.isoformat() if perm.granted_at else None,
    }


class MCNService:
    """MCN 管理服务。

    通过注入 AsyncSession 操作数据库；批量管理操作可注入外部回调
    （workflow_runner / rule_configurer / data_puller）便于测试与解耦。
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.mcn_repo = MCNRepository(session)
        self.permission_repo = PermissionRepository(session)
        self.account_repo = AccountRepository(session)
        self.metric_repo = ContentMetricRepository(session)
        self.task_repo = TaskRepository(session)

        # 外部依赖（可被测试或上层注入覆盖）
        self.workflow_runner: Optional[Any] = None
        self.rule_configurer: Optional[Any] = None
        self.data_puller: Optional[Any] = None

    # ------------------------------------------------------------------
    # MCN 机构与签约
    # ------------------------------------------------------------------
    async def create_organization(
        self,
        name: str,
        contact_email: str,
        owner_user_id: str,
        contact_phone: str = "",
    ) -> dict:
        """创建 MCN 机构并将发起人添加为 owner。"""
        org = await self.mcn_repo.create_org(
            name=name,
            contact_email=contact_email,
            contact_phone=contact_phone,
        )
        await self.mcn_repo.add_member(
            mcn_id=org.id,
            user_id=UUID(owner_user_id),
            role="owner",
        )
        await self.session.commit()
        return _org_to_dict(org)

    async def sign_blogger(
        self,
        mcn_id: str,
        user_id: str,
        role: str = "blogger",
    ) -> dict:
        """MCN 签约博主。"""
        member = await self.mcn_repo.add_member(
            mcn_id=UUID(mcn_id),
            user_id=UUID(user_id),
            role=role,
        )
        await self.session.commit()
        return _member_to_dict(member)

    async def list_signed_bloggers(self, mcn_id: str) -> list[dict]:
        """列出 MCN 的所有签约博主。"""
        members = await self.mcn_repo.get_members(UUID(mcn_id))
        return [_member_to_dict(m) for m in members]

    async def get_mcn_overview(self, mcn_id: str) -> dict:
        """MCN 概览：签约博主数、总粉丝量、总互动、矩阵数据。

        Returns:
            {"mcn_id": str, "name": str, "blogger_count": int,
             "total_followers": int, "total_engagement": float,
             "members": [...]}
        """
        mid = UUID(mcn_id)
        org = await self.mcn_repo.get_org(mid)
        if org is None:
            return {
                "mcn_id": mcn_id,
                "name": "",
                "blogger_count": 0,
                "total_followers": 0,
                "total_engagement": 0.0,
                "members": [],
            }

        members = await self.mcn_repo.get_members(mid)

        total_followers = 0
        total_views = 0
        total_interactions = 0
        member_payloads: list[dict] = []

        for member in members:
            accounts = await self.account_repo.get_by_user(member.user_id)
            follower_sum = sum(a.follower_count for a in accounts)
            total_followers += follower_sum

            metrics = await self.metric_repo.get_by_user_range(member.user_id, limit=500)
            views = sum(m.views for m in metrics)
            interactions = sum(m.likes + m.comments + m.shares for m in metrics)
            total_views += views
            total_interactions += interactions

            member_payloads.append(
                {
                    **_member_to_dict(member),
                    "account_count": len(accounts),
                    "follower_count": follower_sum,
                    "views": views,
                    "interactions": interactions,
                }
            )

        total_engagement = (
            total_interactions / total_views if total_views > 0 else 0.0
        )

        return {
            "mcn_id": str(org.id),
            "name": org.name,
            "blogger_count": len(members),
            "total_followers": total_followers,
            "total_engagement": round(total_engagement, 4),
            "members": member_payloads,
        }

    # ------------------------------------------------------------------
    # 批量管理
    # ------------------------------------------------------------------
    async def batch_manage(
        self,
        mcn_id: str,
        action: str,
        params: dict,
    ) -> dict:
        """批量管理：批量启动工作流 / 批量配置规则 / 批量数据拉取。

        Args:
            mcn_id: MCN ID。
            action: start_workflows / configure_rules / pull_data。
            params: 操作参数，通常含 user_ids 列表。

        Returns:
            {"mcn_id": str, "action": str, "status": str,
             "processed": int, "results": [...]}
        """
        mid = UUID(mcn_id)
        members = await self.mcn_repo.get_members(mid)
        # 默认对所有签约博主执行；params.user_ids 可限定范围
        user_ids_filter = params.get("user_ids") if params else None
        if user_ids_filter:
            filter_set = {str(uid) for uid in user_ids_filter}
            members = [m for m in members if str(m.user_id) in filter_set]

        results: list[dict] = []
        status = "ok"

        try:
            if action == "start_workflows":
                results = await self._batch_start_workflows(members, params or {})
            elif action == "configure_rules":
                results = await self._batch_configure_rules(members, params or {})
            elif action == "pull_data":
                results = await self._batch_pull_data(members, params or {})
            else:
                status = "error"
                results = [{"detail": f"unknown action '{action}'"}]
        except Exception as exc:  # noqa: BLE001 - 优雅降级
            logger.exception("批量管理失败 mcn_id=%s action=%s", mcn_id, action)
            status = "error"
            results = [{"detail": str(exc)}]

        return {
            "mcn_id": mcn_id,
            "action": action,
            "status": status,
            "processed": len(members),
            "results": results,
        }

    async def _batch_start_workflows(
        self, members: list[MCNMember], params: dict
    ) -> list[dict]:
        """批量启动工作流。依赖可注入的 workflow_runner。"""
        runner = self.workflow_runner
        results: list[dict] = []
        for member in members:
            try:
                if runner is None:
                    results.append(
                        {
                            "user_id": str(member.user_id),
                            "status": "skipped",
                            "detail": "workflow_runner not configured",
                        }
                    )
                    continue
                workflow_id = await runner.start(user_id=str(member.user_id), **params)
                results.append(
                    {
                        "user_id": str(member.user_id),
                        "status": "started",
                        "workflow_id": str(workflow_id),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "user_id": str(member.user_id),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
        return results

    async def _batch_configure_rules(
        self, members: list[MCNMember], params: dict
    ) -> list[dict]:
        """批量配置规则。依赖可注入的 rule_configurer。"""
        configurer = self.rule_configurer
        results: list[dict] = []
        for member in members:
            try:
                if configurer is None:
                    results.append(
                        {
                            "user_id": str(member.user_id),
                            "status": "skipped",
                            "detail": "rule_configurer not configured",
                        }
                    )
                    continue
                await configurer.apply(user_id=str(member.user_id), **params)
                results.append(
                    {"user_id": str(member.user_id), "status": "configured"}
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "user_id": str(member.user_id),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
        return results

    async def _batch_pull_data(
        self, members: list[MCNMember], params: dict
    ) -> list[dict]:
        """批量数据拉取。依赖可注入的 data_puller。"""
        puller = self.data_puller
        results: list[dict] = []
        for member in members:
            try:
                if puller is None:
                    results.append(
                        {
                            "user_id": str(member.user_id),
                            "status": "skipped",
                            "detail": "data_puller not configured",
                        }
                    )
                    continue
                pulled = await puller.pull(user_id=str(member.user_id), **params)
                results.append(
                    {
                        "user_id": str(member.user_id),
                        "status": "pulled",
                        "records": int(pulled) if isinstance(pulled, (int, float)) else 0,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "user_id": str(member.user_id),
                        "status": "error",
                        "detail": str(exc),
                    }
                )
        return results

    # ------------------------------------------------------------------
    # 团队协作权限
    # ------------------------------------------------------------------
    async def assign_team_permission(
        self,
        user_id: str,
        resource: str,
        permission: str,
        granted_by: str,
    ) -> dict:
        """分配团队协作权限。"""
        if permission not in _PERMISSION_RANK:
            raise ValueError(f"invalid permission '{permission}'，必须为 view/edit/admin")
        perm = await self.permission_repo.grant(
            user_id=UUID(user_id),
            resource=resource,
            permission=permission,
            granted_by=UUID(granted_by),
        )
        await self.session.commit()
        return _permission_to_dict(perm)

    async def check_permission(
        self,
        user_id: str,
        resource: str,
        required: str,
    ) -> bool:
        """权限检查（view < edit < admin，高权限包含低权限）。"""
        if required not in _PERMISSION_RANK:
            return False
        perm = await self.permission_repo.check(UUID(user_id), resource)
        if perm is None:
            return False
        return _permission_rank(perm.permission) >= _permission_rank(required)

    async def list_user_permissions(self, user_id: str) -> list[dict]:
        """查询用户的所有权限记录。"""
        perms = await self.permission_repo.list_user_permissions(UUID(user_id))
        return [_permission_to_dict(p) for p in perms]


__all__ = ["MCNService"]
