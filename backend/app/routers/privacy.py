"""隐私合规路由。

提供：
- GET  /privacy/status: 返回合规检查报告
- POST /privacy/fan-hash: 粉丝 ID 哈希（供其他服务调用）
- DELETE /privacy/user-data/{user_id}: 删除用户所有数据（删除权保障）
- GET  /privacy/user-data/{user_id}: 查询用户数据摘要（查询权保障）
"""
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.memory.models import (
    BrandDeal,
    ContentMetric,
    FanProfile,
    Rule,
    StyleProfile,
    Task,
    User,
)
from app.memory.repositories import (
    BrandDealRepository,
    ContentMetricRepository,
    FanProfileRepository,
    RuleRepository,
    StyleProfileRepository,
    TaskRepository,
    UserRepository,
)
from app.services.compliance import ComplianceChecker
from app.services.privacy import PrivacyService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/privacy", tags=["privacy"])


class FanHashRequest(BaseModel):
    """粉丝 ID 哈希请求。"""

    fan_id: str
    salt: str = "creatorflow"


@router.get("/status")
async def privacy_status() -> dict:
    """返回合规检查报告。"""
    checker = ComplianceChecker()
    await checker.run_check()
    return checker.get_report()


@router.post("/fan-hash")
async def fan_hash(req: FanHashRequest) -> dict:
    """接收 {fan_id}，返回哈希值（供其他服务调用）。"""
    return {"fan_id_hash": PrivacyService.hash_fan_id(req.fan_id, req.salt)}


@router.delete("/user-data/{user_id}")
async def delete_user_data(
    user_id: UUID, session: AsyncSession = Depends(get_db)
) -> dict:
    """删除用户所有数据（删除权保障）。

    级联删除：User、Task、Rule、ContentMetric、FanProfile、BrandDeal、
    StyleProfile，以及 Milvus 中该用户的向量。
    """
    tables: list[str] = []

    try:
        # 1. FanProfile
        await session.execute(
            delete(FanProfile).where(FanProfile.user_id == user_id)
        )
        tables.append("fan_profiles")

        # 2. BrandDeal
        await session.execute(
            delete(BrandDeal).where(BrandDeal.user_id == user_id)
        )
        tables.append("brand_deals")

        # 3. ContentMetric（通过 task 关联 user）
        task_ids_subq = select(Task.id).where(Task.user_id == user_id)
        await session.execute(
            delete(ContentMetric).where(ContentMetric.task_id.in_(task_ids_subq))
        )
        tables.append("content_metrics")

        # 4. Task
        await session.execute(delete(Task).where(Task.user_id == user_id))
        tables.append("tasks")

        # 5. Rule
        await session.execute(delete(Rule).where(Rule.user_id == user_id))
        tables.append("rules")

        # 6. StyleProfile
        await session.execute(
            delete(StyleProfile).where(StyleProfile.user_id == user_id)
        )
        tables.append("style_profiles")

        # 7. User
        await session.execute(delete(User).where(User.id == user_id))
        tables.append("users")

        await session.commit()
    except Exception as exc:  # noqa: BLE001
        await session.rollback()
        logger.exception("删除用户数据失败 user_id=%s", user_id)
        raise HTTPException(status_code=500, detail=f"删除失败: {exc}") from exc

    # 8. Milvus 向量（best-effort，失败不阻塞）
    try:
        from app.memory.vector_store import vector_store

        milvus_user_id = int(user_id)
        vector_store.delete_by_user(milvus_user_id)
        tables.append("milvus_vectors")
    except Exception as exc:  # noqa: BLE001
        logger.warning("删除 Milvus 向量失败（best-effort）: %s", exc)

    return {"deleted": True, "tables": tables}


@router.get("/user-data/{user_id}")
async def get_user_data(
    user_id: UUID, session: AsyncSession = Depends(get_db)
) -> dict:
    """查询用户数据摘要（查询权保障）。

    返回用户各表的数据量统计，敏感字段（邮箱 / 姓名）脱敏展示。
    """
    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    task_repo = TaskRepository(session)
    tasks = await task_repo.get_by_user(user_id, limit=1000)

    rule_repo = RuleRepository(session)
    rule = await rule_repo.get_by_user(user_id)

    metric_repo = ContentMetricRepository(session)
    metrics = await metric_repo.get_by_user_range(user_id, limit=1000)

    fan_repo = FanProfileRepository(session)
    fans = await fan_repo.get_by_user(user_id, limit=1000)

    deal_repo = BrandDealRepository(session)
    deals = await deal_repo.get_by_user(user_id, limit=1000)

    style_repo = StyleProfileRepository(session)
    style = await style_repo.get_by_user(user_id)

    return {
        "user_id": str(user_id),
        "user": {
            "email": PrivacyService.mask_email(user.email),
            "name": PrivacyService.mask_name(user.name),
            "created_at": user.created_at.isoformat() if user.created_at else None,
        },
        "summary": {
            "tasks": len(tasks),
            "rules": 1 if rule is not None else 0,
            "content_metrics": len(metrics),
            "fan_profiles": len(fans),
            "brand_deals": len(deals),
            "style_profile": 1 if style is not None else 0,
        },
    }
