"""Token 自动刷新定时任务。

每小时扫描即将过期的 OAuth token，使用 refresh_token 自动刷新。
刷新成功更新凭证和过期时间；失败标记 needs_reauth。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.memory.repositories import AccountRepository
from app.services.credential_manager import CredentialManager, get_credential_manager
from app.services.oauth_flow import OAuthFlowFactory

logger = logging.getLogger(__name__)


def _run_async(coro: Any) -> Any:
    """在同步 Celery 任务中运行协程。

    复用事件循环，避免 Windows 上重复创建 loop 的限制。
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("loop closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _get_refresh_token(account: Any, credential_manager: CredentialManager) -> str:
    """从 credentials dict 或 account.refresh_token_encrypted 获取 refresh_token。

    优先从 credentials_encrypted 解密后的 dict 中获取 refresh_token；
    若不存在，尝试解密 account.refresh_token_encrypted（单字段加密）；
    都没有返回空字符串。

    Args:
        account: Account ORM 对象。
        credential_manager: 凭证管理器。

    Returns:
        refresh_token 字符串，无则返回 ""。
    """
    # 1. 从 credentials dict 获取
    if account.credentials_encrypted:
        credentials = credential_manager.decrypt_credentials(account.credentials_encrypted)
        refresh_token = credentials.get("refresh_token")
        if refresh_token:
            return str(refresh_token)

    # 2. 从 refresh_token_encrypted 解密（单字段加密，非 JSON）
    if account.refresh_token_encrypted:
        try:
            return credential_manager._api_key_manager.decrypt(account.refresh_token_encrypted)
        except Exception as exc:  # noqa: BLE001
            logger.warning("解密 refresh_token_encrypted 失败: %s", exc)
            return ""

    return ""


def _calculate_expires_at(expires_in: int) -> datetime:
    """计算 token 过期时间（timezone-aware）。

    Args:
        expires_in: 平台返回的 token 有效期（秒）。

    Returns:
        当前时间 + expires_in 秒的 timezone-aware datetime。
    """
    return datetime.now(timezone.utc) + timedelta(seconds=expires_in)


async def _refresh_expired_tokens_async(session: Optional[Any] = None) -> dict:
    """异步执行 token 刷新逻辑。

    扫描即将过期（1 小时内）的 OAuth 账号，使用 refresh_token 刷新。
    刷新成功更新凭证与过期时间；失败标记 needs_reauth。

    Args:
        session: 可选的 AsyncSession。为 None 时从 async_session_factory 创建。
                 测试时可传入 mock session。

    Returns:
        {"refreshed": int, "failed": int}
    """
    own_session = session is None
    if own_session:
        from app.database import async_session_factory

        session = async_session_factory()

    try:
        repo = AccountRepository(session)
        credential_manager = get_credential_manager()
        accounts = await repo.get_expiring_soon(hours=1)

        refreshed = 0
        failed = 0

        for account in accounts:
            # 非 OAuth 账号跳过
            if account.auth_type != "oauth":
                continue

            # 解密凭证 dict
            credentials = credential_manager.decrypt_credentials(
                account.credentials_encrypted or ""
            )

            # 获取 refresh_token
            refresh_token = _get_refresh_token(account, credential_manager)

            # 获取 OAuthFlow
            flow = OAuthFlowFactory.get_flow(account.platform)

            # 平台不支持 OAuth 或无 refresh_token，标记 needs_reauth
            if flow is None or not refresh_token:
                await repo.update_status(account.id, "needs_reauth")
                failed += 1
                logger.warning(
                    "Token refresh skipped for %s: %s",
                    account.platform,
                    "unsupported platform" if flow is None else "no refresh_token",
                )
                continue

            # 刷新 token
            try:
                new_tokens = await flow.refresh_token(refresh_token)
            except Exception as exc:  # noqa: BLE001
                await repo.update_status(account.id, "needs_reauth")
                failed += 1
                logger.warning(
                    "Token refresh failed for %s: %s", account.platform, exc
                )
                continue

            # 更新凭证 dict
            new_credentials = dict(credentials)
            new_credentials["access_token"] = new_tokens.get("access_token", "")
            new_credentials["refresh_token"] = new_tokens.get("refresh_token", "")

            new_credentials_encrypted = credential_manager.encrypt_credentials(new_credentials)

            # 加密 refresh_token 单独存储（单字段加密）
            new_refresh_token = new_tokens.get("refresh_token", "")
            new_refresh_encrypted = ""
            if new_refresh_token:
                try:
                    new_refresh_encrypted = credential_manager._api_key_manager.encrypt(
                        new_refresh_token
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("加密 refresh_token 失败: %s", exc)

            new_expires_at = _calculate_expires_at(new_tokens.get("expires_in", 0))

            await repo.update_credentials(
                account_id=account.id,
                credentials_encrypted=new_credentials_encrypted,
                refresh_token_encrypted=new_refresh_encrypted,
                token_expires_at=new_expires_at,
            )
            refreshed += 1
            logger.info("Token refreshed for %s", account.platform)

        if own_session:
            await session.commit()

        return {"refreshed": refreshed, "failed": failed}
    finally:
        if own_session:
            await session.close()


def refresh_expired_tokens() -> dict:
    """每小时扫描即将过期的 OAuth token，使用 refresh_token 自动刷新。

    Celery 同步任务入口，内部通过 asyncio 执行异步刷新逻辑。
    刷新成功更新凭证与过期时间；失败标记 needs_reauth。

    Returns:
        {"refreshed": int, "failed": int}
    """
    logger.info("Token refresh task started")
    try:
        result = _run_async(_refresh_expired_tokens_async())
        logger.info(
            "Token refresh task finished: refreshed=%d, failed=%d",
            result.get("refreshed", 0),
            result.get("failed", 0),
        )
        return result
    except Exception as exc:  # noqa: BLE001
        logger.exception("Token refresh task failed: %s", exc)
        return {"refreshed": 0, "failed": 0, "error": str(exc)}


# 注册为 Celery 任务（celery 未安装时跳过，保持函数可调用）
try:
    from app.workers.celery_app import celery_app

    refresh_expired_tokens = celery_app.task(  # type: ignore[assignment]
        name="workers.token_refresh.refresh_expired_tokens"
    )(refresh_expired_tokens)
except ImportError:  # pragma: no cover
    pass


__all__ = [
    "refresh_expired_tokens",
    "_get_refresh_token",
    "_calculate_expires_at",
    "_refresh_expired_tokens_async",
]
