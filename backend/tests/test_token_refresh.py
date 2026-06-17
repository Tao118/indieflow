"""Token 自动刷新定时任务单元测试（Task 8）。

覆盖：
- test_refresh_expired_tokens_success：mock AccountRepository + OAuthFlow，验证刷新成功
- test_refresh_expired_tokens_no_expiring：无即将过期账号，返回 refreshed=0
- test_refresh_expired_tokens_non_oauth：非 OAuth 账号跳过
- test_refresh_expired_tokens_no_refresh_token：无 refresh_token 标记 needs_reauth
- test_refresh_expired_tokens_refresh_failure：刷新失败标记 needs_reauth
- test_refresh_expired_tokens_unsupported_platform：不支持 OAuth 的平台跳过
- test_get_refresh_token_from_credentials：从 credentials dict 获取
- test_get_refresh_token_from_account_field：从 refresh_token_encrypted 获取
- test_get_refresh_token_empty：都无返回空字符串
- test_calculate_expires_at：验证过期时间计算

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.memory.models import Account
from app.services.credential_manager import CredentialManager
from app.workers.token_refresh import (
    _calculate_expires_at,
    _get_refresh_token,
    _refresh_expired_tokens_async,
)


# ---------------------------------------------------------------------------
# 辅助：构造测试用 Account 与 CredentialManager
# ---------------------------------------------------------------------------
def _make_account(**overrides) -> Account:
    """构造 Account 实例（用于测试）。"""
    defaults: dict = dict(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        account_name="test_account",
        account_id="platform_uid_1",
        auth_type="oauth",
        account_status="active",
    )
    defaults.update(overrides)
    return Account(**defaults)


@pytest.fixture
def credential_manager() -> CredentialManager:
    """每个测试使用独立的 CredentialManager 实例。"""
    return CredentialManager(encryption_key="test-encryption-key-for-unit-test")


@pytest.fixture
def encrypted_refresh_token(credential_manager: CredentialManager) -> str:
    """返回一个加密后的 refresh_token 字符串。"""
    return credential_manager._api_key_manager.encrypt("rt_from_account_field")


# ---------------------------------------------------------------------------
# _get_refresh_token 辅助函数测试
# ---------------------------------------------------------------------------
def test_get_refresh_token_from_credentials(credential_manager: CredentialManager) -> None:
    """从 credentials dict 获取 refresh_token。"""
    credentials = {"access_token": "at123", "refresh_token": "rt_from_credentials"}
    encrypted = credential_manager.encrypt_credentials(credentials)

    account = _make_account(credentials_encrypted=encrypted)
    result = _get_refresh_token(account, credential_manager)
    assert result == "rt_from_credentials"


def test_get_refresh_token_from_account_field(
    credential_manager: CredentialManager, encrypted_refresh_token: str
) -> None:
    """credentials dict 无 refresh_token 时，从 refresh_token_encrypted 获取。"""
    credentials = {"access_token": "at123"}
    encrypted = credential_manager.encrypt_credentials(credentials)

    account = _make_account(
        credentials_encrypted=encrypted,
        refresh_token_encrypted=encrypted_refresh_token,
    )
    result = _get_refresh_token(account, credential_manager)
    assert result == "rt_from_account_field"


def test_get_refresh_token_empty(credential_manager: CredentialManager) -> None:
    """credentials 与 refresh_token_encrypted 都无时返回空字符串。"""
    account = _make_account(
        credentials_encrypted=None,
        refresh_token_encrypted=None,
    )
    result = _get_refresh_token(account, credential_manager)
    assert result == ""


def test_get_refresh_token_invalid_encrypted_returns_empty(
    credential_manager: CredentialManager,
) -> None:
    """credentials_encrypted 无效时降级，refresh_token_encrypted 也无效时返回空。"""
    account = _make_account(
        credentials_encrypted="invalid-encrypted-blob",
        refresh_token_encrypted="invalid-refresh-blob",
    )
    result = _get_refresh_token(account, credential_manager)
    assert result == ""


# ---------------------------------------------------------------------------
# _calculate_expires_at 辅助函数测试
# ---------------------------------------------------------------------------
def test_calculate_expires_at() -> None:
    """验证过期时间计算：now + expires_in 秒。"""
    before = datetime.now(timezone.utc)
    expires_at = _calculate_expires_at(7200)
    after = datetime.now(timezone.utc)

    # expires_at 应在 [before+7200s, after+7200s] 区间内
    lower = before + timedelta(seconds=7200)
    upper = after + timedelta(seconds=7200)
    assert lower <= expires_at <= upper
    assert expires_at.tzinfo is not None


def test_calculate_expires_at_zero() -> None:
    """expires_in=0 时返回当前时间附近。"""
    before = datetime.now(timezone.utc)
    expires_at = _calculate_expires_at(0)
    after = datetime.now(timezone.utc)
    assert before <= expires_at <= after


# ---------------------------------------------------------------------------
# _refresh_expired_tokens_async 主流程测试
# ---------------------------------------------------------------------------
def _build_mock_repo(accounts: list) -> AsyncMock:
    """构造 mock AccountRepository。"""
    repo = AsyncMock()
    repo.get_expiring_soon = AsyncMock(return_value=accounts)
    repo.update_credentials = AsyncMock()
    repo.update_status = AsyncMock()
    return repo


def _build_mock_flow(
    refresh_result: dict | None = None,
    refresh_side_effect: Exception | None = None,
) -> AsyncMock:
    """构造 mock OAuthFlow。"""
    flow = AsyncMock()
    if refresh_side_effect is not None:
        flow.refresh_token = AsyncMock(side_effect=refresh_side_effect)
    else:
        flow.refresh_token = AsyncMock(return_value=refresh_result or {})
    return flow


@pytest.mark.asyncio
async def test_refresh_expired_tokens_success(credential_manager: CredentialManager) -> None:
    """mock AccountRepository + OAuthFlow，验证刷新成功。"""
    credentials = {"access_token": "old_at", "refresh_token": "old_rt"}
    encrypted_credentials = credential_manager.encrypt_credentials(credentials)
    account = _make_account(
        platform="wechat",
        credentials_encrypted=encrypted_credentials,
    )

    mock_repo = _build_mock_repo([account])
    mock_flow = _build_mock_flow(
        refresh_result={
            "access_token": "new_at",
            "refresh_token": "new_rt",
            "expires_in": 7200,
        }
    )
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        mock_factory.get_flow = MagicMock(return_value=mock_flow)

        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 1
    assert result["failed"] == 0
    mock_repo.get_expiring_soon.assert_awaited_once_with(hours=1)
    mock_flow.refresh_token.assert_awaited_once_with("old_rt")
    mock_repo.update_credentials.assert_awaited_once()
    mock_repo.update_status.assert_not_awaited()

    # 验证 update_credentials 参数
    call_kwargs = mock_repo.update_credentials.call_args.kwargs
    assert call_kwargs["account_id"] == account.id
    assert call_kwargs["token_expires_at"] is not None
    # refresh_token_encrypted 应为非空加密字符串
    assert call_kwargs["refresh_token_encrypted"]
    # credentials_encrypted 应为非空加密字符串
    assert call_kwargs["credentials_encrypted"]


@pytest.mark.asyncio
async def test_refresh_expired_tokens_no_expiring() -> None:
    """无即将过期账号，返回 refreshed=0。"""
    mock_repo = _build_mock_repo([])
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=MagicMock(),
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ):
        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 0
    assert result["failed"] == 0
    mock_repo.get_expiring_soon.assert_awaited_once()
    mock_repo.update_credentials.assert_not_awaited()
    mock_repo.update_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_expired_tokens_non_oauth(credential_manager: CredentialManager) -> None:
    """非 OAuth 账号跳过，不触发刷新也不标记 needs_reauth。"""
    account = _make_account(
        auth_type="cookies",
        platform="wechat",
        credentials_encrypted=credential_manager.encrypt_credentials(
            {"access_token": "at", "refresh_token": "rt"}
        ),
    )

    mock_repo = _build_mock_repo([account])
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 0
    assert result["failed"] == 0
    mock_factory.get_flow.assert_not_called()
    mock_repo.update_credentials.assert_not_awaited()
    mock_repo.update_status.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_expired_tokens_no_refresh_token(
    credential_manager: CredentialManager,
) -> None:
    """无 refresh_token 标记 needs_reauth。"""
    credentials = {"access_token": "at"}  # 无 refresh_token
    encrypted = credential_manager.encrypt_credentials(credentials)
    account = _make_account(
        platform="wechat",
        credentials_encrypted=encrypted,
        refresh_token_encrypted=None,
    )

    mock_repo = _build_mock_repo([account])
    mock_flow = _build_mock_flow()
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        mock_factory.get_flow = MagicMock(return_value=mock_flow)

        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 0
    assert result["failed"] == 1
    mock_repo.update_status.assert_awaited_once_with(account.id, "needs_reauth")
    mock_repo.update_credentials.assert_not_awaited()
    mock_flow.refresh_token.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_expired_tokens_refresh_failure(
    credential_manager: CredentialManager,
) -> None:
    """刷新失败标记 needs_reauth。"""
    credentials = {"access_token": "old_at", "refresh_token": "old_rt"}
    encrypted = credential_manager.encrypt_credentials(credentials)
    account = _make_account(
        platform="wechat",
        credentials_encrypted=encrypted,
    )

    mock_repo = _build_mock_repo([account])
    mock_flow = _build_mock_flow(
        refresh_side_effect=ValueError("刷新失败: invalid refresh_token"),
    )
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        mock_factory.get_flow = MagicMock(return_value=mock_flow)

        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 0
    assert result["failed"] == 1
    mock_flow.refresh_token.assert_awaited_once_with("old_rt")
    mock_repo.update_status.assert_awaited_once_with(account.id, "needs_reauth")
    mock_repo.update_credentials.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_expired_tokens_unsupported_platform(
    credential_manager: CredentialManager,
) -> None:
    """不支持 OAuth 的平台（OAuthFlowFactory.get_flow 返回 None）标记 needs_reauth。"""
    credentials = {"access_token": "at", "refresh_token": "rt"}
    encrypted = credential_manager.encrypt_credentials(credentials)
    account = _make_account(
        platform="xiaohongshu",  # OAuthFlowFactory 不支持
        credentials_encrypted=encrypted,
    )

    mock_repo = _build_mock_repo([account])
    mock_session = AsyncMock()

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        mock_factory.get_flow = MagicMock(return_value=None)

        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 0
    assert result["failed"] == 1
    mock_repo.update_status.assert_awaited_once_with(account.id, "needs_reauth")
    mock_repo.update_credentials.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_expired_tokens_mixed_accounts(
    credential_manager: CredentialManager,
) -> None:
    """混合场景：一个成功、一个失败、一个非 OAuth、一个不支持平台。"""
    # 1. 成功刷新的 OAuth 账号
    ok_account = _make_account(
        platform="wechat",
        credentials_encrypted=credential_manager.encrypt_credentials(
            {"access_token": "at1", "refresh_token": "rt1"}
        ),
    )
    # 2. 刷新失败的 OAuth 账号
    fail_account = _make_account(
        platform="bilibili",
        credentials_encrypted=credential_manager.encrypt_credentials(
            {"access_token": "at2", "refresh_token": "rt2"}
        ),
    )
    # 3. 非 OAuth 账号（跳过）
    non_oauth_account = _make_account(
        platform="wechat",
        auth_type="cookies",
        credentials_encrypted=credential_manager.encrypt_credentials(
            {"access_token": "at3"}
        ),
    )
    # 4. 不支持 OAuth 的平台
    unsupported_account = _make_account(
        platform="xiaohongshu",
        credentials_encrypted=credential_manager.encrypt_credentials(
            {"access_token": "at4", "refresh_token": "rt4"}
        ),
    )

    mock_repo = _build_mock_repo(
        [ok_account, fail_account, non_oauth_account, unsupported_account]
    )
    mock_flow_ok = _build_mock_flow(
        refresh_result={
            "access_token": "new_at1",
            "refresh_token": "new_rt1",
            "expires_in": 3600,
        }
    )
    mock_flow_fail = _build_mock_flow(
        refresh_side_effect=ValueError("刷新失败"),
    )
    mock_session = AsyncMock()

    def get_flow_side_effect(platform: str):
        if platform == "wechat":
            return mock_flow_ok
        if platform == "bilibili":
            return mock_flow_fail
        return None

    with patch(
        "app.workers.token_refresh.AccountRepository", return_value=mock_repo
    ), patch(
        "app.workers.token_refresh.get_credential_manager",
        return_value=credential_manager,
    ), patch(
        "app.workers.token_refresh.OAuthFlowFactory"
    ) as mock_factory:
        mock_factory.get_flow = MagicMock(side_effect=get_flow_side_effect)

        result = await _refresh_expired_tokens_async(session=mock_session)

    assert result["refreshed"] == 1
    assert result["failed"] == 2  # fail_account + unsupported_account
    mock_repo.update_credentials.assert_awaited_once()
    assert mock_repo.update_status.await_count == 2
