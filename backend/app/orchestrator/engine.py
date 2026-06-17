"""Orchestrator 引擎：管理工作流实例的生命周期与审批推进。"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.orchestrator.graph import run_workflow
from app.orchestrator.state import Stage, StageStatus, WorkflowState

# 阶段 → 对应输出字段名
_STAGE_OUTPUT_FIELD: dict[Stage, str] = {
    Stage.TOPIC: "topic_output",
    Stage.CREATION: "creation_output",
    Stage.DISTRIBUTION: "distribution_output",
    Stage.INTERACTION: "interaction_output",
    Stage.MONETIZATION: "monetization_output",
    Stage.REVIEW: "review_output",
}


class Orchestrator:
    """工作流编排引擎。

    负责创建、查询、审批工作流实例。状态暂存于内存字典，
    后续可替换为 Redis / DB 持久化。
    """

    _instances: dict[str, WorkflowState] = {}

    async def start_workflow(self, user_id: str) -> str:
        """创建新工作流并推进至首个 AWAITING_APPROVAL 节点。

        Args:
            user_id: 博主 ID。

        Returns:
            新创建的 workflow_id。
        """
        now = datetime.now(timezone.utc)
        workflow_id = f"wf-{uuid.uuid4().hex[:12]}"
        state = WorkflowState(
            workflow_id=workflow_id,
            user_id=user_id,
            current_stage=Stage.TOPIC,
            stage_status=StageStatus.RUNNING,
            history=[],
            created_at=now,
            updated_at=now,
        )
        self._instances[workflow_id] = state
        await self._advance(workflow_id)
        return workflow_id

    async def get_workflow_status(self, workflow_id: str) -> Optional[WorkflowState]:
        """查询工作流状态。

        Args:
            workflow_id: 工作流 ID。

        Returns:
            工作流状态；不存在时返回 None。
        """
        return self._instances.get(workflow_id)

    async def approve_stage(
        self,
        workflow_id: str,
        action: str = "approve",
        feedback: Optional[str] = None,
        edited_output: Optional[dict] = None,
    ) -> Optional[WorkflowState]:
        """审批当前阶段：approve / reject / edit。

        - approve：通过当前阶段，推进至下一节点执行。
          若当前阶段处于 REJECTED（博主已拒绝并给出意见），则先回退重执行当前节点。
        - reject：标记当前阶段为 REJECTED 并记录意见，等待博主后续触发重执行。
        - edit：博主微调当前阶段输出后视为通过，推进至下一节点。

        Args:
            workflow_id: 工作流 ID。
            action: 审批动作。
            feedback: 拒绝意见（reject 时使用）。
            edited_output: 微调后的阶段输出（edit 时使用）。

        Returns:
            更新后的工作流状态；工作流不存在时返回 None。
        """
        state = self._instances.get(workflow_id)
        if state is None:
            return None

        if action == "approve":
            # 若阶段曾被拒绝，先回退重执行当前节点
            if state.stage_status == StageStatus.REJECTED:
                state.stage_status = StageStatus.RUNNING
                state.rejection_feedback = None
            else:
                state.stage_status = StageStatus.APPROVED
            state.updated_at = datetime.now(timezone.utc)
            self._instances[workflow_id] = state
            await self._advance(workflow_id)
        elif action == "reject":
            state.stage_status = StageStatus.REJECTED
            state.rejection_feedback = feedback
            state.updated_at = datetime.now(timezone.utc)
            self._instances[workflow_id] = state
            # reject 后等待博主后续触发重执行，不立即推进
            await self._advance(workflow_id)
        elif action == "edit":
            field = _STAGE_OUTPUT_FIELD.get(state.current_stage)
            if field is not None and edited_output is not None:
                setattr(state, field, edited_output)
            state.stage_status = StageStatus.APPROVED
            state.updated_at = datetime.now(timezone.utc)
            self._instances[workflow_id] = state
            await self._advance(workflow_id)
        else:
            return state

        return self._instances.get(workflow_id)

    async def _advance(self, workflow_id: str) -> None:
        """内部方法：调用 graph.run_workflow 推进工作流。

        持续推进直到 stage_status 为 AWAITING_APPROVAL、COMPLETED 或 REJECTED，
        或达到最大迭代次数以防异常循环。
        """
        max_iterations = 20
        for _ in range(max_iterations):
            state = self._instances.get(workflow_id)
            if state is None:
                return
            if state.stage_status in (
                StageStatus.AWAITING_APPROVAL,
                StageStatus.COMPLETED,
                StageStatus.REJECTED,
            ):
                return
            state = await run_workflow(state)
            self._instances[workflow_id] = state
