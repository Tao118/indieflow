"""博主设置路由：API Key 配置。

支持博主自备 AI API Key（Claude / OpenAI / DeepSeek），费用由博主直接承担。
Key 使用 Fernet 加密后存储到 User.api_key_encrypted。
"""
from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.memory.repositories import UserRepository
from app.services.key_manager import APIKeyManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])

# provider → 默认模型名映射
_PROVIDER_MODELS: dict[str, str] = {
    "claude": "claude-3-sonnet-20240229",
    "openai": "gpt-4",
    "deepseek": "deepseek-chat",
}


class APIKeyPayload(BaseModel):
    """API Key 配置请求体。"""

    api_key: str
    provider: Optional[str] = None


def _get_key_manager() -> APIKeyManager:
    """构造 APIKeyManager（使用全局 ENCRYPTION_KEY）。"""
    return APIKeyManager(settings.ENCRYPTION_KEY)


@router.put("/{user_id}/api-key")
async def update_api_key(
    user_id: UUID,
    payload: APIKeyPayload,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """配置博主自备 API Key。

    接收 {api_key, provider?}，加密存储到 User.api_key_encrypted。
    provider 未提供时自动按 Key 前缀识别。

    Args:
        user_id: 博主 ID。
        payload: {api_key: str, provider?: str}
        session: 数据库会话。

    Returns:
        {user_id, provider, masked_key, has_key}
    """
    km = _get_key_manager()
    provider = payload.provider or km.detect_provider(payload.api_key)
    if provider == "unknown":
        raise HTTPException(status_code=400, detail="无法识别的 API Key 类型，请指定 provider")
    if not km.validate_key(payload.api_key, provider):
        raise HTTPException(status_code=400, detail=f"无效的 {provider} API Key（前缀或长度不合规）")

    encrypted = km.encrypt(payload.api_key)
    repo = UserRepository(session)
    user = await repo.update_api_key(user_id, encrypted)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    await session.commit()

    return {
        "user_id": str(user_id),
        "provider": provider,
        "masked_key": km.mask_key(payload.api_key),
        "has_key": True,
    }


@router.delete("/{user_id}/api-key")
async def delete_api_key(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """清除博主自备 Key，回退到平台 Key。

    Args:
        user_id: 博主 ID。
        session: 数据库会话。

    Returns:
        {user_id, has_key, message}
    """
    repo = UserRepository(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    user.api_key_encrypted = None
    await session.flush()
    await session.commit()
    return {
        "user_id": str(user_id),
        "has_key": False,
        "message": "已清除博主自备 Key，回退到平台 Key",
    }


@router.get("/{user_id}/api-key")
async def get_api_key_info(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """返回脱敏 Key 信息。

    Args:
        user_id: 博主 ID。
        session: 数据库会话。

    Returns:
        {provider, masked_key, has_key}
    """
    repo = UserRepository(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")

    km = _get_key_manager()
    if not user.api_key_encrypted:
        return {"provider": None, "masked_key": None, "has_key": False}

    try:
        plain = km.decrypt(user.api_key_encrypted)
        provider = km.detect_provider(plain)
        return {
            "provider": provider,
            "masked_key": km.mask_key(plain),
            "has_key": True,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("用户 %s 的 API Key 解密失败: %s", user_id, exc)
        return {"provider": None, "masked_key": None, "has_key": False}


@router.get("/{user_id}/llm-info")
async def get_llm_info(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """返回当前 LLM 配置。

    Args:
        user_id: 博主 ID。
        session: 数据库会话。

    Returns:
        {provider, is_self_provided, model_name}
    """
    repo = UserRepository(session)
    user = await repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")

    km = _get_key_manager()
    if user.api_key_encrypted:
        try:
            plain = km.decrypt(user.api_key_encrypted)
            provider = km.detect_provider(plain)
            if provider != "unknown":
                return {
                    "provider": provider,
                    "is_self_provided": True,
                    "model_name": _PROVIDER_MODELS.get(provider, "unknown"),
                }
        except Exception as exc:  # noqa: BLE001
            logger.warning("用户 %s 的 API Key 解密失败: %s", user_id, exc)

    return {
        "provider": "claude",
        "is_self_provided": False,
        "model_name": _PROVIDER_MODELS["claude"],
    }


__all__ = ["router"]
