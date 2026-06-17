"""Agent 路由 stub。"""
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()

# 六大 Agent 列表
AGENTS = [
    {"name": "topic", "description": "选题 Agent：热点挖掘与选题策划"},
    {"name": "creation", "description": "创作 Agent：内容生成与脚本撰写"},
    {"name": "distribution", "description": "分发 Agent：多平台发布与排期"},
    {"name": "interaction", "description": "互动 Agent：评论回复与粉丝运营"},
    {"name": "monetization", "description": "变现 Agent：商单匹配与报价"},
    {"name": "review", "description": "审核 Agent：合规与质量把关"},
]


class AgentRunRequest(BaseModel):
    """手动触发 Agent 请求。"""

    user_id: int
    input_data: dict = {}


@router.get("/agents")
async def list_agents() -> dict:
    """列出六大 Agent。"""
    return {"agents": AGENTS}


@router.post("/agents/{name}/run")
async def run_agent(name: str, req: AgentRunRequest) -> dict:
    """手动触发指定 Agent。"""
    # 占位响应，后续 Task 实现
    return {
        "agent": name,
        "status": "pending",
        "message": f"Agent '{name}' run stub - to be implemented",
    }
