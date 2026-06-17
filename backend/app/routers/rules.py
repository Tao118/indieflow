"""规则路由 stub。"""
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class RuleConfig(BaseModel):
    """博主规则配置。"""

    publish_times: list[str] = []
    daily_limit: int = 3
    auto_reply_keywords: list[str] = []
    price_floor: float = 0.0
    revision_limit: int = 2


@router.get("/rules/{user_id}")
async def get_rules(user_id: int) -> dict:
    """查询博主规则配置。"""
    # 占位响应，后续 Task 实现
    return {
        "user_id": user_id,
        "rules": {},
        "message": "Rules query stub - to be implemented",
    }


@router.put("/rules/{user_id}")
async def update_rules(user_id: int, rule: RuleConfig) -> dict:
    """更新博主规则配置。"""
    # 占位响应，后续 Task 实现
    return {
        "user_id": user_id,
        "rules": rule.model_dump(),
        "status": "pending",
        "message": "Rules update stub - to be implemented",
    }
