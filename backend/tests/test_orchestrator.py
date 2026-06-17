"""工作流编排引擎单元测试。

覆盖：
- test_start_workflow: 启动工作流后 current_stage == TOPIC，stage_status 正确
- test_approve_stage: approve 后 current_stage 流转至 CREATION
- test_reject_stage: reject 后 stage_status == REJECTED，rejection_feedback 非空
- test_edit_stage: edit 后输出被更新并流转
- test_full_pipeline: 全流程审批流转至 COMPLETED

使用 pytest + pytest-asyncio。Mock Agent.run 返回固定 output。
"""
from unittest.mock import AsyncMock, patch

import pytest

from app.orchestrator.engine import Orchestrator
from app.orchestrator.state import Stage, StageStatus


# ---------------------------------------------------------------------------
# 固定 Agent 输出
# ---------------------------------------------------------------------------
_TOPIC_OUTPUT = {"topics": ["AI 创作者经济", "短视频脚本技巧"]}
_CREATION_OUTPUT = {"title": "AI 时代的创作者", "script": "大家好..."}
_DISTRIBUTION_OUTPUT = {"platforms": ["douyin", "xiaohongshu"], "scheduled_at": "2026-06-17T10:00:00"}
_INTERACTION_OUTPUT = {"replies": ["感谢支持！", "已私信联系"]}
_MONETIZATION_OUTPUT = {"deals": [{"brand": "BrandA", "price": 5000}]}
_REVIEW_OUTPUT = {"passed": True, "quality_score": 0.92}


def _patch_agents():
    """返回一个 contextmanager，将六个 Agent 的 run 方法 mock 为固定输出。"""
    patches = [
        patch("app.orchestrator.graph.TopicAgent", _make_agent_mock(_TOPIC_OUTPUT)),
        patch("app.orchestrator.graph.CreationAgent", _make_agent_mock(_CREATION_OUTPUT)),
        patch("app.orchestrator.graph.DistributionAgent", _make_agent_mock(_DISTRIBUTION_OUTPUT)),
        patch("app.orchestrator.graph.InteractionAgent", _make_agent_mock(_INTERACTION_OUTPUT)),
        patch("app.orchestrator.graph.MonetizationAgent", _make_agent_mock(_MONETIZATION_OUTPUT)),
        patch("app.orchestrator.graph.ReviewAgent", _make_agent_mock(_REVIEW_OUTPUT)),
    ]
    return patches


def _make_agent_mock(output: dict):
    """构造一个 Mock Agent 类，实例化后 run() 返回固定 output。"""

    class _MockAgent:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, state: dict) -> dict:
            return output

    return _MockAgent


@pytest.fixture
def orchestrator():
    """每个测试使用独立的 Orchestrator 实例与内存存储。"""
    orch = Orchestrator()
    orch._instances = {}
    return orch


# ---------------------------------------------------------------------------
# 启动工作流
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_start_workflow(orchestrator: Orchestrator):
    """启动工作流后 current_stage == TOPIC，stage_status 正确。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-001")
        state = await orchestrator.get_workflow_status(workflow_id)

        assert state is not None
        assert state.workflow_id == workflow_id
        assert state.user_id == "user-001"
        assert state.current_stage == Stage.TOPIC
        assert state.stage_status in (StageStatus.AWAITING_APPROVAL, StageStatus.RUNNING)
        assert state.topic_output is not None
    finally:
        for p in _patch_agents():
            p.stop()


# ---------------------------------------------------------------------------
# 审批通过 → 流转下一阶段
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_approve_stage(orchestrator: Orchestrator):
    """approve 后 current_stage 流转至 CREATION。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-002")
        state = await orchestrator.get_workflow_status(workflow_id)
        assert state.current_stage == Stage.TOPIC

        # 审批通过选题阶段
        state = await orchestrator.approve_stage(workflow_id, action="approve")

        assert state is not None
        assert state.current_stage == Stage.CREATION
        assert state.stage_status == StageStatus.AWAITING_APPROVAL
        assert state.creation_output is not None
    finally:
        for p in _patch_agents():
            p.stop()


# ---------------------------------------------------------------------------
# 拒绝 → REJECTED + feedback
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reject_stage(orchestrator: Orchestrator):
    """reject 后 stage_status == REJECTED，rejection_feedback 非空。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-003")
        state = await orchestrator.get_workflow_status(workflow_id)
        assert state.current_stage == Stage.TOPIC

        # 拒绝选题阶段
        state = await orchestrator.approve_stage(
            workflow_id, action="reject", feedback="选题不够新颖，请重新挖掘热点"
        )

        assert state is not None
        assert state.stage_status == StageStatus.REJECTED
        assert state.rejection_feedback is not None
        assert state.rejection_feedback == "选题不够新颖，请重新挖掘热点"
        assert state.current_stage == Stage.TOPIC
    finally:
        for p in _patch_agents():
            p.stop()


# ---------------------------------------------------------------------------
# 拒绝后再次 approve → 回退重执行
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_reject_then_approve_re_executes(orchestrator: Orchestrator):
    """reject 后 approve 会回退重执行当前节点。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-004")

        # 拒绝
        state = await orchestrator.approve_stage(
            workflow_id, action="reject", feedback="重新挖掘"
        )
        assert state.stage_status == StageStatus.REJECTED

        # 再次 approve 触发回退重执行
        state = await orchestrator.approve_stage(workflow_id, action="approve")
        assert state is not None
        assert state.current_stage == Stage.TOPIC
        assert state.stage_status == StageStatus.AWAITING_APPROVAL
        assert state.rejection_feedback is None
    finally:
        for p in _patch_agents():
            p.stop()


# ---------------------------------------------------------------------------
# edit → 微调输出并流转
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_edit_stage(orchestrator: Orchestrator):
    """edit 后输出被更新并流转至下一阶段。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-005")

        edited = {"topics": ["微调后的选题"]}
        state = await orchestrator.approve_stage(
            workflow_id, action="edit", edited_output=edited
        )

        assert state is not None
        assert state.current_stage == Stage.CREATION
        assert state.stage_status == StageStatus.AWAITING_APPROVAL
        assert state.topic_output == edited
    finally:
        for p in _patch_agents():
            p.stop()


# ---------------------------------------------------------------------------
# 全流程流转至 COMPLETED
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_full_pipeline(orchestrator: Orchestrator):
    """全流程审批流转至 COMPLETED。"""
    for p in _patch_agents():
        p.start()
    try:
        workflow_id = await orchestrator.start_workflow(user_id="user-006")

        # 依次审批六个阶段
        for expected_stage in [
            Stage.TOPIC,
            Stage.CREATION,
            Stage.DISTRIBUTION,
            Stage.INTERACTION,
            Stage.MONETIZATION,
            Stage.REVIEW,
        ]:
            state = await orchestrator.get_workflow_status(workflow_id)
            assert state.current_stage == expected_stage
            state = await orchestrator.approve_stage(workflow_id, action="approve")

        assert state is not None
        assert state.current_stage == Stage.COMPLETED
        assert state.stage_status == StageStatus.COMPLETED
    finally:
        for p in _patch_agents():
            p.stop()
