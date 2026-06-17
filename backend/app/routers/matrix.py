"""多账号矩阵路由（Task 15）。

提供：
- POST /matrix/accounts：创建账号
- GET  /matrix/accounts：列出账号
- POST /matrix/groups：创建分组
- POST /matrix/groups/{group_id}/distribute：内容分发
- GET  /matrix/overview：矩阵概览
- GET  /matrix/metrics：矩阵指标
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.matrix_manager import MatrixManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/matrix", tags=["matrix"])


# ---------------------------------------------------------------------------
# 请求体模型
# ---------------------------------------------------------------------------
class CreateAccountRequest(BaseModel):
    """创建账号请求。"""

    user_id: str
    platform: str
    account_name: str
    positioning: str = ""
    account_id: Optional[str] = None
    access_token_encrypted: Optional[str] = None
    follower_count: int = 0


class CreateGroupRequest(BaseModel):
    """创建分组请求。"""

    user_id: str
    group_name: str
    account_ids: list[str] = []
    description: str = ""


class DistributeRequest(BaseModel):
    """内容分发请求。"""

    content: dict
    platforms: list[str]


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
@router.post("/accounts")
async def create_account(
    req: CreateAccountRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """创建账号配置。"""
    manager = MatrixManager(session)
    try:
        return await manager.create_account(
            user_id=req.user_id,
            platform=req.platform,
            account_name=req.account_name,
            positioning=req.positioning,
            account_id=req.account_id,
            access_token_encrypted=req.access_token_encrypted,
            follower_count=req.follower_count,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("创建账号失败")
        raise HTTPException(status_code=500, detail=f"创建账号失败: {exc}") from exc


@router.get("/accounts")
async def list_accounts(
    user_id: str = Query(..., description="博主 ID"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """列出博主所有账号。"""
    manager = MatrixManager(session)
    accounts = await manager.list_accounts(user_id)
    return {"user_id": user_id, "accounts": accounts, "total": len(accounts)}


@router.post("/groups")
async def create_group(
    req: CreateGroupRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """创建账号分组。"""
    manager = MatrixManager(session)
    try:
        return await manager.create_group(
            user_id=req.user_id,
            group_name=req.group_name,
            account_ids=req.account_ids,
            description=req.description,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("创建分组失败")
        raise HTTPException(status_code=500, detail=f"创建分组失败: {exc}") from exc


@router.post("/groups/{group_id}/distribute")
async def distribute_content(
    group_id: str,
    req: DistributeRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """将内容分发至分组内各账号。"""
    manager = MatrixManager(session)
    try:
        results = await manager.distribute_content(
            group_id=group_id,
            content=req.content,
            platforms=req.platforms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("内容分发失败")
        raise HTTPException(status_code=500, detail=f"内容分发失败: {exc}") from exc

    return {
        "group_id": group_id,
        "results": results,
        "total": len(results),
        "succeeded": sum(1 for r in results if r.get("status") == "published"),
        "failed": sum(1 for r in results if r.get("status") == "error"),
    }


@router.get("/overview")
async def get_matrix_overview(
    user_id: str = Query(..., description="博主 ID"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """矩阵级数据汇总看板。"""
    manager = MatrixManager(session)
    try:
        return await manager.get_matrix_overview(user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("获取矩阵概览失败")
        raise HTTPException(status_code=500, detail=f"获取矩阵概览失败: {exc}") from exc


@router.get("/metrics")
async def get_matrix_metrics(
    user_id: str = Query(..., description="博主 ID"),
    period: str = Query("week", description="统计周期"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """矩阵级指标汇总。"""
    manager = MatrixManager(session)
    try:
        return await manager.get_matrix_metrics(user_id, period=period)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"参数错误: {exc}") from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("获取矩阵指标失败")
        raise HTTPException(status_code=500, detail=f"获取矩阵指标失败: {exc}") from exc


__all__ = ["router"]
