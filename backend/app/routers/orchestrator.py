"""工作流编排路由：启动 / 查询 / 审批工作流。"""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.orchestrator.engine import Orchestrator

router = APIRouter()

orchestrator = Orchestrator()


class WorkflowCreateRequest(BaseModel):
    """启动工作流请求。"""

    user_id: str


class ApproveRequest(BaseModel):
    """审批回调请求。"""

    action: str = "approve"
    feedback: Optional[str] = None
    edited_output: Optional[dict] = None


@router.post("/workflows")
async def create_workflow(req: WorkflowCreateRequest) -> dict:
    """启动一个工作流。"""
    workflow_id = await orchestrator.start_workflow(user_id=req.user_id)
    state = await orchestrator.get_workflow_status(workflow_id)
    if state is None:
        raise HTTPException(status_code=500, detail="工作流创建失败")
    return {
        "workflow_id": state.workflow_id,
        "current_stage": state.current_stage.value,
        "stage_status": state.stage_status.value,
    }


@router.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str) -> dict:
    """查询工作流状态。"""
    state = await orchestrator.get_workflow_status(workflow_id)
    if state is None:
        raise HTTPException(status_code=404, detail="工作流不存在")
    return state.model_dump(mode="json")


@router.post("/workflows/{workflow_id}/approve")
async def approve_workflow(workflow_id: str, req: ApproveRequest) -> dict:
    """审批回调：博主对工作流某阶段结果进行审批。"""
    if req.action not in ("approve", "reject", "edit"):
        raise HTTPException(status_code=400, detail="action 必须为 approve / reject / edit")
    state = await orchestrator.approve_stage(
        workflow_id=workflow_id,
        action=req.action,
        feedback=req.feedback,
        edited_output=req.edited_output,
    )
    if state is None:
        raise HTTPException(status_code=404, detail="工作流不存在")
    return state.model_dump(mode="json")
