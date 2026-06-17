"""MCN API 路由（Task 16）。

提供：
- POST /mcn/organizations：创建 MCN
- POST /mcn/{mcn_id}/sign：签约博主
- GET  /mcn/{mcn_id}/bloggers：列出签约博主
- GET  /mcn/{mcn_id}/overview：MCN 概览
- POST /mcn/{mcn_id}/batch：批量管理
- POST /mcn/permissions：分配权限
- GET  /mcn/permissions/{user_id}：查询权限
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.mcn_service import MCNService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcn", tags=["mcn"])


# ---------------------------------------------------------------------------
# 请求体模型
# ---------------------------------------------------------------------------
class CreateOrgRequest(BaseModel):
    """创建 MCN 机构请求。"""

    name: str
    contact_email: str
    owner_user_id: str
    contact_phone: str = ""


class SignBloggerRequest(BaseModel):
    """签约博主请求。"""

    user_id: str
    role: str = "blogger"


class BatchManageRequest(BaseModel):
    """批量管理请求。"""

    action: str  # start_workflows / configure_rules / pull_data
    params: dict = {}


class AssignPermissionRequest(BaseModel):
    """分配权限请求。"""

    user_id: str
    resource: str
    permission: str  # view / edit / admin
    granted_by: str


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
@router.post("/organizations")
async def create_organization(
    req: CreateOrgRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """创建 MCN 机构。"""
    service = MCNService(session)
    try:
        return await service.create_organization(
            name=req.name,
            contact_email=req.contact_email,
            owner_user_id=req.owner_user_id,
            contact_phone=req.contact_phone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("创建 MCN 失败")
        raise HTTPException(status_code=500, detail=f"创建 MCN 失败: {exc}") from exc


@router.post("/{mcn_id}/sign")
async def sign_blogger(
    mcn_id: str,
    req: SignBloggerRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """MCN 签约博主。"""
    service = MCNService(session)
    try:
        return await service.sign_blogger(
            mcn_id=mcn_id,
            user_id=req.user_id,
            role=req.role,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("签约博主失败")
        raise HTTPException(status_code=500, detail=f"签约博主失败: {exc}") from exc


@router.get("/{mcn_id}/bloggers")
async def list_bloggers(
    mcn_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """列出 MCN 签约博主。"""
    service = MCNService(session)
    try:
        bloggers = await service.list_signed_bloggers(mcn_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("列出签约博主失败")
        raise HTTPException(status_code=500, detail=f"列出签约博主失败: {exc}") from exc
    return {"mcn_id": mcn_id, "bloggers": bloggers, "total": len(bloggers)}


@router.get("/{mcn_id}/overview")
async def get_overview(
    mcn_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """MCN 概览。"""
    service = MCNService(session)
    try:
        return await service.get_mcn_overview(mcn_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("获取 MCN 概览失败")
        raise HTTPException(status_code=500, detail=f"获取 MCN 概览失败: {exc}") from exc


@router.post("/{mcn_id}/batch")
async def batch_manage(
    mcn_id: str,
    req: BatchManageRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """批量管理：批量启动工作流 / 批量配置规则 / 批量数据拉取。"""
    service = MCNService(session)
    try:
        return await service.batch_manage(
            mcn_id=mcn_id,
            action=req.action,
            params=req.params,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("批量管理失败")
        raise HTTPException(status_code=500, detail=f"批量管理失败: {exc}") from exc


@router.post("/permissions")
async def assign_permission(
    req: AssignPermissionRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """分配团队协作权限。"""
    service = MCNService(session)
    try:
        return await service.assign_team_permission(
            user_id=req.user_id,
            resource=req.resource,
            permission=req.permission,
            granted_by=req.granted_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("分配权限失败")
        raise HTTPException(status_code=500, detail=f"分配权限失败: {exc}") from exc


@router.get("/permissions/{user_id}")
async def get_permissions(
    user_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """查询用户权限。"""
    service = MCNService(session)
    try:
        perms = await service.list_user_permissions(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("查询权限失败")
        raise HTTPException(status_code=500, detail=f"查询权限失败: {exc}") from exc
    return {"user_id": user_id, "permissions": perms, "total": len(perms)}


__all__ = ["router"]
