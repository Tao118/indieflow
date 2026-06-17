"""工作流状态数据结构定义。"""
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class Stage(str, Enum):
    """工作流阶段。"""

    TOPIC = "topic"
    CREATION = "creation"
    DISTRIBUTION = "distribution"
    INTERACTION = "interaction"
    MONETIZATION = "monetization"
    REVIEW = "review"
    COMPLETED = "completed"


class StageStatus(str, Enum):
    """阶段状态。"""

    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"


class WorkflowState(BaseModel):
    """工作流状态。

    贯穿六个 Agent 节点的全局状态，由 LangGraph 在节点间传递。
    """

    workflow_id: str
    user_id: str
    current_stage: Stage
    stage_status: StageStatus
    topic_output: Optional[dict] = None
    creation_output: Optional[dict] = None
    distribution_output: Optional[dict] = None
    interaction_output: Optional[dict] = None
    monetization_output: Optional[dict] = None
    review_output: Optional[dict] = None
    rejection_feedback: Optional[str] = None
    history: list[dict] = []
    created_at: datetime
    updated_at: datetime
