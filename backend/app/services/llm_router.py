"""LLM 调用路由：根据博主是否自备 API Key 决定使用平台 Key 还是博主 Key。

支持 Claude / OpenAI / DeepSeek。博主自备 Key 时费用由博主直接承担，
六大 Agent 功能无阉割（无论使用平台 Key 还是博主 Key，Agent 能力完全相同）。

向后兼容：保留 get_llm_api_key / resolve_provider 模块函数与
LLMRouter(user_id=...) / get_api_key() / ainvoke() 接口，供现有 Agent 使用。
"""
from __future__ import annotations

import logging
from typing import Any, Optional
from uuid import UUID

from app.config import settings
from app.services.key_manager import APIKeyManager
from app.services.llm_factory import LLMFactory

logger = logging.getLogger(__name__)

# 支持的 LLM 提供商
SUPPORTED_PROVIDERS = ("claude", "openai", "deepseek")


def get_llm_api_key(user_id: Optional[int]) -> str:
    """获取 LLM API Key（向后兼容占位实现）。

    Args:
        user_id: 博主 ID。None 表示使用平台默认 Key。

    Returns:
        API Key 字符串。
    """
    return settings.CLAUDE_API_KEY or settings.ANTHROPIC_API_KEY


def resolve_provider(user_id: Optional[int]) -> str:
    """解析博主使用的 LLM 提供商（向后兼容占位实现）。"""
    return "claude"


class LLMRouter:
    """LLM 调用路由器。

    根据博主是否自备 API Key 路由到不同提供商与模型：
    - 博主自备 Key：解密后按 Key 类型创建对应 LLM 客户端，费用由博主承担。
    - 博主无自备 Key：使用平台默认 Key 与 provider。

    六大 Agent 功能无阉割：无论 Key 来源，Agent 能力完全相同。
    """

    def __init__(
        self,
        default_provider: str = "claude",
        default_api_key: Optional[str] = None,
        encryption_key: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> None:
        """初始化路由器。

        Args:
            default_provider: 平台默认 provider（claude / openai / deepseek）。
            default_api_key: 平台默认 API Key。None 时从 settings 读取。
            encryption_key: 博主 Key 加解密密钥。None 时从 settings.ENCRYPTION_KEY 读取。
            user_id: 博主 ID（向后兼容参数，用于 ainvoke / get_api_key）。
        """
        self.default_provider = default_provider
        self.default_api_key = (
            default_api_key
            if default_api_key is not None
            else (settings.CLAUDE_API_KEY or settings.ANTHROPIC_API_KEY)
        )
        self.encryption_key = encryption_key or settings.ENCRYPTION_KEY
        self.user_id = user_id
        self._key_manager = APIKeyManager(self.encryption_key)

    # ------------------------------------------------------------------
    # 核心：获取 LLM 客户端
    # ------------------------------------------------------------------
    async def get_llm(self, user_id: Optional[str] = None) -> Any:
        """获取 LLM 客户端实例。

        若 user_id 提供且博主已配置自备 Key，则使用博主 Key 创建对应客户端；
        否则使用平台默认 Key。

        Args:
            user_id: 博主 ID。None 时使用实例初始化时的 user_id。

        Returns:
            BaseChatModel 实例（ChatAnthropic / ChatOpenAI）。
        """
        uid = user_id if user_id is not None else self.user_id
        if uid is not None:
            api_key = await self._fetch_user_api_key(str(uid))
            if api_key:
                provider = self._detect_provider(api_key)
                if provider != "unknown":
                    try:
                        return LLMFactory.create(provider, api_key)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "使用博主自备 Key 创建 LLM 失败，回退平台默认 Key: %s", exc
                        )
                else:
                    logger.warning("博主自备 Key 前缀无法识别 provider，回退平台默认 Key")
        return LLMFactory.create(self.default_provider, self.default_api_key)

    async def invoke(self, user_id: Optional[str], messages: list) -> str:
        """便捷调用方法：获取 LLM 并调用 ainvoke。

        Args:
            user_id: 博主 ID。None 表示使用平台默认 Key。
            messages: 消息列表（LangChain 消息对象或字符串）。

        Returns:
            LLM 生成的文本响应。
        """
        llm = await self.get_llm(user_id)
        response = await llm.ainvoke(messages)
        return _extract_content(response)

    # ------------------------------------------------------------------
    # 向后兼容接口（供现有 Agent 使用）
    # ------------------------------------------------------------------
    async def ainvoke(self, prompt: Any) -> str:
        """向后兼容：使用 self.user_id 调用 LLM。

        供 TopicGenerator._call_llm 等通过 ainvoke 调用的场景使用。
        """
        return await self.invoke(self.user_id, prompt)

    def get_api_key(self) -> str:
        """向后兼容：返回平台默认 API Key。

        供 PlatformAdapter / ContentChecker 等同步获取 Key 的场景使用。
        """
        return self.default_api_key

    def get_provider(self) -> str:
        """向后兼容：返回默认 provider。"""
        return self.default_provider

    # ------------------------------------------------------------------
    # 加解密与 provider 识别（供 User API 调用）
    # ------------------------------------------------------------------
    def _decrypt_key(self, encrypted: str) -> str:
        """使用 Fernet 解密博主自备 Key。"""
        return self._key_manager.decrypt(encrypted)

    def _encrypt_key(self, plain: str) -> str:
        """加密博主自备 Key（供 User API 调用）。"""
        return self._key_manager.encrypt(plain)

    def _detect_provider(self, key: str) -> str:
        """根据 Key 前缀判断 provider。"""
        return self._key_manager.detect_provider(key)

    # ------------------------------------------------------------------
    # 内部：从 UserRepository 获取博主自备 Key
    # ------------------------------------------------------------------
    async def _fetch_user_api_key(self, user_id: str) -> Optional[str]:
        """从数据库获取并解密博主自备 API Key。

        Args:
            user_id: 博主 ID 字符串（UUID 格式）。

        Returns:
            明文 API Key；博主不存在 / 未配置 Key / 解密失败时返回 None。
        """
        try:
            uid = UUID(user_id)
        except (ValueError, AttributeError, TypeError):
            logger.debug("user_id 不是合法 UUID: %s", user_id)
            return None

        try:
            from app.database import async_session_factory
            from app.memory.repositories import UserRepository

            async with async_session_factory() as session:
                repo = UserRepository(session)
                user = await repo.get_by_id(uid)
                if user is None or not user.api_key_encrypted:
                    return None
                try:
                    return self._decrypt_key(user.api_key_encrypted)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("博主自备 Key 解密失败: %s", exc)
                    return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("获取博主自备 Key 失败: %s", exc)
            return None


def _extract_content(response: Any) -> str:
    """从 LLM 响应中提取文本内容。

    兼容 langchain AIMessage（.content）、字符串、其他对象（str()）。
    """
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    content = getattr(response, "content", None)
    if isinstance(content, str):
        return content
    if content is not None:
        return str(content)
    return str(response)


__all__ = ["LLMRouter", "get_llm_api_key", "resolve_provider", "SUPPORTED_PROVIDERS"]
