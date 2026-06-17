"""记忆路由 stub。"""
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class StyleIngestRequest(BaseModel):
    """追加风格记忆内容请求。"""

    user_id: int
    content: str
    source: str = "manual"


@router.get("/memory/style")
async def get_style_memory(user_id: int) -> dict:
    """查询博主风格记忆。"""
    # 占位响应，后续 Task 实现
    return {
        "user_id": user_id,
        "style_features": [],
        "message": "Style memory query stub - to be implemented",
    }


@router.post("/memory/style/ingest")
async def ingest_style(req: StyleIngestRequest) -> dict:
    """追加内容向量到风格记忆。"""
    # 占位响应，后续 Task 实现
    return {
        "user_id": req.user_id,
        "status": "pending",
        "message": "Style ingest stub - to be implemented",
    }
