"""CreatorFlow 工作流编排引擎：基于 LangGraph 的六节点状态机。

六个 Agent 节点按序协作：选题 → 创作 → 分发 → 互动 → 变现 → 复盘。
博主在审批节点确认/拒绝/微调，拒绝时回退并附带意见。
"""
from datetime import datetime, timezone

from langgraph.graph import END, StateGraph

from app.agents.creation_agent import CreationAgent
from app.agents.distribution_agent import DistributionAgent
from app.agents.interaction_agent import InteractionAgent
from app.agents.monetization_agent import MonetizationAgent
from app.agents.review_agent import ReviewAgent
from app.agents.topic_agent import TopicAgent
from app.orchestrator.state import Stage, StageStatus, WorkflowState

# 阶段顺序，用于确定下一阶段
_STAGE_ORDER: list[Stage] = [
    Stage.TOPIC,
    Stage.CREATION,
    Stage.DISTRIBUTION,
    Stage.INTERACTION,
    Stage.MONETIZATION,
    Stage.REVIEW,
]

# 阶段 → 对应输出字段名
_STAGE_OUTPUT_FIELD: dict[Stage, str] = {
    Stage.TOPIC: "topic_output",
    Stage.CREATION: "creation_output",
    Stage.DISTRIBUTION: "distribution_output",
    Stage.INTERACTION: "interaction_output",
    Stage.MONETIZATION: "monetization_output",
    Stage.REVIEW: "review_output",
}


def _next_stage(stage: Stage) -> Stage:
    """返回下一阶段；复盘阶段之后为 COMPLETED。"""
    if stage == Stage.REVIEW:
        return Stage.COMPLETED
    idx = _STAGE_ORDER.index(stage)
    if idx + 1 < len(_STAGE_ORDER):
        return _STAGE_ORDER[idx + 1]
    return Stage.COMPLETED


def _now() -> datetime:
    """当前 UTC 时间。"""
    return datetime.now(timezone.utc)


async def _execute_agent(
    state: WorkflowState,
    stage: Stage,
    agent_cls: type,
    placeholder: dict,
) -> dict:
    """调用 Agent 并返回 output dict；Agent 未实现时降级为占位 output。

    Args:
        state: 当前工作流状态。
        stage: 当前阶段。
        agent_cls: Agent 类。
        placeholder: Agent 抛 NotImplementedError 时使用的占位输出。

    Returns:
        Agent 产出的 output dict。
    """
    agent = agent_cls(user_id=int(state.user_id) if state.user_id.isdigit() else None)
    try:
        result = await agent.run(state.model_dump())
        if isinstance(result, dict):
            return result
        return {"result": str(result)}
    except NotImplementedError:
        return placeholder
    except Exception:  # noqa: BLE001 - 节点不应因 Agent 异常而中断工作流
        return placeholder


async def topic_node(state: WorkflowState) -> dict:
    """选题节点：热点挖掘与选题策划。"""
    if state.current_stage == Stage.TOPIC and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.TOPIC,
            TopicAgent,
            {"stage": "topic", "status": "placeholder", "message": "TopicAgent 占位输出"},
        )
        return {
            "topic_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "topic", "action": "executed"}],
        }
    if state.current_stage == Stage.TOPIC and state.stage_status == StageStatus.APPROVED:
        nxt = _next_stage(Stage.TOPIC)
        return {
            "current_stage": nxt,
            "stage_status": StageStatus.RUNNING,
            "updated_at": _now(),
            "history": state.history + [{"stage": "topic", "action": "approved", "next": nxt.value}],
        }
    return {}


async def creation_node(state: WorkflowState) -> dict:
    """创作节点：内容生成与脚本撰写。"""
    if state.current_stage == Stage.CREATION and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.CREATION,
            CreationAgent,
            {"stage": "creation", "status": "placeholder", "message": "CreationAgent 占位输出"},
        )
        return {
            "creation_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "creation", "action": "executed"}],
        }
    if state.current_stage == Stage.CREATION and state.stage_status == StageStatus.APPROVED:
        nxt = _next_stage(Stage.CREATION)
        return {
            "current_stage": nxt,
            "stage_status": StageStatus.RUNNING,
            "updated_at": _now(),
            "history": state.history + [{"stage": "creation", "action": "approved", "next": nxt.value}],
        }
    return {}


async def distribution_node(state: WorkflowState) -> dict:
    """分发节点：多平台发布与排期。"""
    if state.current_stage == Stage.DISTRIBUTION and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.DISTRIBUTION,
            DistributionAgent,
            {"stage": "distribution", "status": "placeholder", "message": "DistributionAgent 占位输出"},
        )
        return {
            "distribution_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "distribution", "action": "executed"}],
        }
    if state.current_stage == Stage.DISTRIBUTION and state.stage_status == StageStatus.APPROVED:
        nxt = _next_stage(Stage.DISTRIBUTION)
        return {
            "current_stage": nxt,
            "stage_status": StageStatus.RUNNING,
            "updated_at": _now(),
            "history": state.history + [{"stage": "distribution", "action": "approved", "next": nxt.value}],
        }
    return {}


async def interaction_node(state: WorkflowState) -> dict:
    """互动节点：评论回复与粉丝运营。"""
    if state.current_stage == Stage.INTERACTION and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.INTERACTION,
            InteractionAgent,
            {"stage": "interaction", "status": "placeholder", "message": "InteractionAgent 占位输出"},
        )
        return {
            "interaction_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "interaction", "action": "executed"}],
        }
    if state.current_stage == Stage.INTERACTION and state.stage_status == StageStatus.APPROVED:
        nxt = _next_stage(Stage.INTERACTION)
        return {
            "current_stage": nxt,
            "stage_status": StageStatus.RUNNING,
            "updated_at": _now(),
            "history": state.history + [{"stage": "interaction", "action": "approved", "next": nxt.value}],
        }
    return {}


async def monetization_node(state: WorkflowState) -> dict:
    """变现节点：商单匹配与报价。"""
    if state.current_stage == Stage.MONETIZATION and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.MONETIZATION,
            MonetizationAgent,
            {"stage": "monetization", "status": "placeholder", "message": "MonetizationAgent 占位输出"},
        )
        return {
            "monetization_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "monetization", "action": "executed"}],
        }
    if state.current_stage == Stage.MONETIZATION and state.stage_status == StageStatus.APPROVED:
        nxt = _next_stage(Stage.MONETIZATION)
        return {
            "current_stage": nxt,
            "stage_status": StageStatus.RUNNING,
            "updated_at": _now(),
            "history": state.history + [{"stage": "monetization", "action": "approved", "next": nxt.value}],
        }
    return {}


async def review_node(state: WorkflowState) -> dict:
    """复盘节点：合规与质量把关；审批通过后工作流完成。"""
    if state.current_stage == Stage.REVIEW and state.stage_status in (
        StageStatus.RUNNING,
        StageStatus.REJECTED,
    ):
        output = await _execute_agent(
            state,
            Stage.REVIEW,
            ReviewAgent,
            {"stage": "review", "status": "placeholder", "message": "ReviewAgent 占位输出"},
        )
        return {
            "review_output": output,
            "stage_status": StageStatus.AWAITING_APPROVAL,
            "rejection_feedback": None,
            "updated_at": _now(),
            "history": state.history + [{"stage": "review", "action": "executed"}],
        }
    if state.current_stage == Stage.REVIEW and state.stage_status == StageStatus.APPROVED:
        return {
            "current_stage": Stage.COMPLETED,
            "stage_status": StageStatus.COMPLETED,
            "updated_at": _now(),
            "history": state.history + [{"stage": "review", "action": "approved", "next": "completed"}],
        }
    return {}


def approval_router(state: WorkflowState) -> str:
    """条件路由函数：根据阶段状态决定下一跳。

    Returns:
        "next"  - 流转至下一节点
        "retry" - 回退重执行当前节点
        "wait"  - 等待审批，结束本轮
        "end"   - 工作流完成
    """
    if state.stage_status == StageStatus.APPROVED:
        return "next"
    if state.stage_status == StageStatus.REJECTED:
        return "retry"
    if state.stage_status == StageStatus.AWAITING_APPROVAL:
        return "wait"
    if state.stage_status == StageStatus.COMPLETED:
        return "end"
    # RUNNING / PENDING：阶段已就绪，继续向后流转至目标节点
    return "next"


# ---------------------------------------------------------------------------
# 构建 StateGraph
# ---------------------------------------------------------------------------
workflow = StateGraph(WorkflowState)
workflow.add_node("topic_node", topic_node)
workflow.add_node("creation_node", creation_node)
workflow.add_node("distribution_node", distribution_node)
workflow.add_node("interaction_node", interaction_node)
workflow.add_node("monetization_node", monetization_node)
workflow.add_node("review_node", review_node)

workflow.add_conditional_edges(
    "topic_node",
    approval_router,
    {"next": "creation_node", "retry": "topic_node", "wait": END, "end": END},
)
workflow.add_conditional_edges(
    "creation_node",
    approval_router,
    {"next": "distribution_node", "retry": "creation_node", "wait": END, "end": END},
)
workflow.add_conditional_edges(
    "distribution_node",
    approval_router,
    {"next": "interaction_node", "retry": "distribution_node", "wait": END, "end": END},
)
workflow.add_conditional_edges(
    "interaction_node",
    approval_router,
    {"next": "monetization_node", "retry": "interaction_node", "wait": END, "end": END},
)
workflow.add_conditional_edges(
    "monetization_node",
    approval_router,
    {"next": "review_node", "retry": "monetization_node", "wait": END, "end": END},
)
workflow.add_conditional_edges(
    "review_node",
    approval_router,
    {"next": END, "retry": "review_node", "wait": END, "end": END},
)

workflow.set_entry_point("topic_node")

compiled_graph = workflow.compile()


async def run_workflow(state: WorkflowState) -> WorkflowState:
    """调用编译后的 LangGraph 推进工作流，返回更新后的状态。

    图从 entry_point（topic_node）开始，依据 approval_router 的路由决策
    执行到 AWAITING_APPROVAL / COMPLETED 时结束本轮。

    Args:
        state: 当前工作流状态。

    Returns:
        推进后的工作流状态。
    """
    result = await compiled_graph.ainvoke(state)
    if isinstance(result, WorkflowState):
        return result
    return WorkflowState(**result)
