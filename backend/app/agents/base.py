"""Agent 基类：定义统一接口与 LLM 调用封装。"""
from abc import ABC, abstractmethod
from typing import Any, Optional

from langchain_anthropic import ChatAnthropic

from app.services.llm_router import get_llm_api_key


class BaseAgent(ABC):
    """所有 Agent 的抽象基类。

    每个 Agent 接收工作流状态 dict，处理后返回更新后的状态 dict。
    支持博主自备 API Key 路由。
    """

    name: str = "base"
    description: str = "Base agent"

    def __init__(self, user_id: Optional[int] = None) -> None:
        """初始化 Agent。

        Args:
            user_id: 博主 ID，用于路由其自备 API Key。None 表示使用平台默认 Key。
        """
        self.user_id = user_id

    @abstractmethod
    async def run(self, state: dict) -> dict:
        """执行 Agent 逻辑，返回更新后的工作流状态。

        Args:
            state: 工作流状态字典。

        Returns:
            更新后的工作流状态字典。
        """
        raise NotImplementedError

    def get_llm(self, model: str = "claude-3-sonnet-20240229") -> ChatAnthropic:
        """获取 LLM 实例，根据博主是否自备 API Key 进行路由。

        Args:
            model: 使用的模型名称。

        Returns:
            ChatAnthropic 实例。
        """
        api_key = get_llm_api_key(self.user_id)
        return ChatAnthropic(model=model, anthropic_api_key=api_key, max_tokens=4096)

    async def call_llm(self, prompt: str, state: dict, model: str = "claude-3-sonnet-20240229") -> str:
        """通用 LLM 调用封装。

        Args:
            prompt: 提示词。
            state: 工作流状态（可用于上下文注入）。
            model: 模型名称。

        Returns:
            LLM 生成的文本响应。
        """
        llm = self.get_llm(model=model)
        response = await llm.ainvoke(prompt)
        return response.content if hasattr(response, "content") else str(response)
