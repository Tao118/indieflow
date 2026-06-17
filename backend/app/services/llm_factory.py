"""LLM 工厂：根据 provider 创建对应的 LLM 客户端。

支持 Claude（ChatAnthropic）、OpenAI（ChatOpenAI）、DeepSeek（ChatOpenAI + base_url）。
LLM 客户端导入失败时优雅降级，抛出 ImportError 由调用方决定回退策略。
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# 各 provider 对应的默认模型名
_DEFAULT_MODELS: dict[str, str] = {
    "claude": "claude-3-sonnet-20240229",
    "openai": "gpt-4",
    "deepseek": "deepseek-chat",
}

# DeepSeek OpenAI 兼容端点
_DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"


def _import_chat_anthropic() -> Any:
    """导入 ChatAnthropic，失败时抛出 ImportError。"""
    try:
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic
    except ImportError as exc:
        logger.warning("langchain-anthropic 未安装，无法创建 Claude 客户端: %s", exc)
        raise


def _import_chat_openai() -> Any:
    """导入 ChatOpenAI，兼容 langchain-openai / langchain-community / langchain.chat_models。"""
    try:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI
    except ImportError:
        pass
    try:
        from langchain_community.chat_models import ChatOpenAI

        return ChatOpenAI
    except ImportError:
        pass
    try:
        from langchain.chat_models import ChatOpenAI  # type: ignore[import]

        return ChatOpenAI
    except ImportError as exc:
        logger.warning("无法导入 ChatOpenAI（langchain-openai / langchain-community 均未安装）: %s", exc)
        raise


class LLMFactory:
    """LLM 客户端工厂。

    根据 provider 名称与 API Key 创建对应的 LangChain BaseChatModel 实例。
    """

    @staticmethod
    def create_claude(api_key: str) -> Any:
        """创建 Claude（ChatAnthropic）客户端。

        Args:
            api_key: Anthropic API Key（sk-ant- 开头）。

        Returns:
            ChatAnthropic 实例。
        """
        chat_cls = _import_chat_anthropic()
        return chat_cls(
            model=_DEFAULT_MODELS["claude"],
            anthropic_api_key=api_key,
            max_tokens=4096,
        )

    @staticmethod
    def create_openai(api_key: str) -> Any:
        """创建 OpenAI（ChatOpenAI）客户端。

        Args:
            api_key: OpenAI API Key（sk- 开头）。

        Returns:
            ChatOpenAI 实例。
        """
        chat_cls = _import_chat_openai()
        return chat_cls(
            model=_DEFAULT_MODELS["openai"],
            openai_api_key=api_key,
        )

    @staticmethod
    def create_deepseek(api_key: str) -> Any:
        """创建 DeepSeek 客户端（基于 ChatOpenAI + 自定义 base_url）。

        Args:
            api_key: DeepSeek API Key（ds- 开头）。

        Returns:
            ChatOpenAI 实例（指向 DeepSeek 端点）。
        """
        chat_cls = _import_chat_openai()
        return chat_cls(
            model=_DEFAULT_MODELS["deepseek"],
            openai_api_key=api_key,
            base_url=_DEEPSEEK_BASE_URL,
        )

    @staticmethod
    def create(provider: str, api_key: str) -> Any:
        """根据 provider 路由到对应工厂方法。

        Args:
            provider: 提供商名称（claude / openai / deepseek）。
            api_key: 明文 API Key。

        Returns:
            对应的 BaseChatModel 实例。

        Raises:
            ValueError: 不支持的 provider。
        """
        if provider == "claude":
            return LLMFactory.create_claude(api_key)
        if provider == "openai":
            return LLMFactory.create_openai(api_key)
        if provider == "deepseek":
            return LLMFactory.create_deepseek(api_key)
        raise ValueError(f"不支持的 LLM provider: {provider}")


__all__ = ["LLMFactory"]
