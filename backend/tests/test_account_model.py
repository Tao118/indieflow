"""Account 模型扩展（Task 1）单元测试。

覆盖：
- test_account_new_fields：创建 Account 实例，验证新字段存在且有默认值
- test_account_status_default：默认 account_status 为 "active"
- test_auth_type_default：默认 auth_type 为 "manual"
- test_get_by_user_platform：mock session，测试按 user_id + platform 查询
- test_update_credentials：mock session，测试凭证更新
- test_update_status：mock session，测试状态更新
- test_get_expiring_soon：mock session，测试过期查询

使用 pytest + pytest-asyncio。Mock AsyncSession。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.memory.models import Account
from app.memory.repositories import AccountRepository


def _make_account(**overrides) -> Account:
    """构造 Account 实例（用于测试）。"""
    defaults: dict = dict(
        user_id=uuid4(),
        platform="wechat",
        account_name="test_account",
        account_id="platform_uid_1",
    )
    defaults.update(overrides)
    return Account(**defaults)


# ---------------------------------------------------------------------------
# 模型字段测试
# ---------------------------------------------------------------------------
def test_account_new_fields() -> None:
    """创建 Account 实例，验证新字段存在且有默认值。"""
    account = _make_account()

    # 新字段存在
    assert hasattr(account, "credentials_encrypted")
    assert hasattr(account, "auth_type")
    assert hasattr(account, "refresh_token_encrypted")
    assert hasattr(account, "token_expires_at")
    assert hasattr(account, "account_status")

    # 可空字段默认值为 None
    assert account.credentials_encrypted is None
    assert account.refresh_token_encrypted is None
    assert account.token_expires_at is None

    # 旧字段保留（向后兼容）
    assert hasattr(account, "access_token_encrypted")
    assert account.access_token_encrypted is None


def test_account_status_default() -> None:
    """默认 account_status 为 'active'。

    SQLAlchemy 的 default 在 flush/INSERT 时应用，此处验证列定义的默认值配置。
    """
    column = Account.__table__.c.account_status
    assert column.default is not None
    assert column.default.arg == "active"


def test_auth_type_default() -> None:
    """默认 auth_type 为 'manual'。

    SQLAlchemy 的 default 在 flush/INSERT 时应用，此处验证列定义的默认值配置。
    """
    column = Account.__table__.c.auth_type
    assert column.default is not None
    assert column.default.arg == "manual"


def test_account_new_fields_assignable() -> None:
    """新字段可正确赋值。"""
    expires = datetime.now(timezone.utc) + timedelta(hours=1)
    account = _make_account(
        credentials_encrypted="encrypted_blob",
        auth_type="oauth",
        refresh_token_encrypted="refresh_blob",
        token_expires_at=expires,
        account_status="expired",
    )
    assert account.credentials_encrypted == "encrypted_blob"
    assert account.auth_type == "oauth"
    assert account.refresh_token_encrypted == "refresh_blob"
    assert account.token_expires_at == expires
    assert account.account_status == "expired"


# ---------------------------------------------------------------------------
# Repository 测试（mock session）
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_get_by_user_platform() -> None:
    """测试按 user_id + platform 查询账号。"""
    user_id = uuid4()
    fake_account = _make_account(user_id=user_id, platform="wechat")

    session = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none = MagicMock(return_value=fake_account)
    session.execute = AsyncMock(return_value=result_mock)

    repo = AccountRepository(session)
    result = await repo.get_by_user_platform(user_id, "wechat")

    assert result is fake_account
    session.execute.assert_awaited_once()
    result_mock.scalar_one_or_none.assert_called_once()


@pytest.mark.asyncio
async def test_get_by_user_platform_not_found() -> None:
    """查询不到时应返回 None。"""
    session = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none = MagicMock(return_value=None)
    session.execute = AsyncMock(return_value=result_mock)

    repo = AccountRepository(session)
    result = await repo.get_by_user_platform(uuid4(), "wechat")

    assert result is None


@pytest.mark.asyncio
async def test_get_credentials() -> None:
    """测试获取账号凭证记录（返回 Account 对象，由上层解密）。"""
    account_id = uuid4()
    fake_account = _make_account(
        credentials_encrypted="encrypted_blob",
        access_token_encrypted="old_token",
    )

    session = AsyncMock()
    session.get = AsyncMock(return_value=fake_account)

    repo = AccountRepository(session)
    result = await repo.get_credentials(account_id)

    assert result is fake_account
    assert result.credentials_encrypted == "encrypted_blob"
    session.get.assert_awaited_once_with(Account, account_id)


@pytest.mark.asyncio
async def test_get_credentials_not_found() -> None:
    """账号不存在时应返回 None。"""
    session = AsyncMock()
    session.get = AsyncMock(return_value=None)

    repo = AccountRepository(session)
    result = await repo.get_credentials(uuid4())

    assert result is None


@pytest.mark.asyncio
async def test_update_credentials() -> None:
    """测试凭证更新：同时更新 credentials / refresh_token / expires_at。"""
    account_id = uuid4()
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    fake_account = _make_account()

    session = AsyncMock()
    session.get = AsyncMock(return_value=fake_account)
    session.flush = AsyncMock()
    session.refresh = AsyncMock()

    repo = AccountRepository(session)
    result = await repo.update_credentials(
        account_id=account_id,
        credentials_encrypted="new_cred_blob",
        refresh_token_encrypted="new_refresh_blob",
        token_expires_at=expires,
    )

    assert result is fake_account
    assert result.credentials_encrypted == "new_cred_blob"
    assert result.refresh_token_encrypted == "new_refresh_blob"
    assert result.token_expires_at == expires
    session.get.assert_awaited_once_with(Account, account_id)
    session.flush.assert_awaited_once()
    session.refresh.assert_awaited_once_with(fake_account)


@pytest.mark.asyncio
async def test_update_credentials_partial() -> None:
    """仅更新 credentials_encrypted，不传 refresh_token 与 expires_at 时保持原值。"""
    fake_account = _make_account(refresh_token_encrypted="existing_refresh")

    session = AsyncMock()
    session.get = AsyncMock(return_value=fake_account)
    session.flush = AsyncMock()
    session.refresh = AsyncMock()

    repo = AccountRepository(session)
    result = await repo.update_credentials(
        account_id=uuid4(),
        credentials_encrypted="new_cred",
    )

    assert result.credentials_encrypted == "new_cred"
    # 未传入的 refresh_token_encrypted 应保持原值
    assert result.refresh_token_encrypted == "existing_refresh"
    assert result.token_expires_at is None


@pytest.mark.asyncio
async def test_update_credentials_not_found() -> None:
    """账号不存在时应返回 None，且不触发 flush。"""
    session = AsyncMock()
    session.get = AsyncMock(return_value=None)

    repo = AccountRepository(session)
    result = await repo.update_credentials(
        account_id=uuid4(),
        credentials_encrypted="cred",
    )

    assert result is None
    session.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_status() -> None:
    """测试状态更新。"""
    account_id = uuid4()
    fake_account = _make_account()

    session = AsyncMock()
    session.get = AsyncMock(return_value=fake_account)
    session.flush = AsyncMock()
    session.refresh = AsyncMock()

    repo = AccountRepository(session)
    result = await repo.update_status(account_id, "expired")

    assert result is fake_account
    assert result.account_status == "expired"
    session.get.assert_awaited_once_with(Account, account_id)
    session.flush.assert_awaited_once()
    session.refresh.assert_awaited_once_with(fake_account)


@pytest.mark.asyncio
async def test_update_status_not_found() -> None:
    """账号不存在时应返回 None。"""
    session = AsyncMock()
    session.get = AsyncMock(return_value=None)

    repo = AccountRepository(session)
    result = await repo.update_status(uuid4(), "error")

    assert result is None


@pytest.mark.asyncio
async def test_get_expiring_soon() -> None:
    """测试过期查询：返回即将过期的活跃账号列表。"""
    soon = datetime.now(timezone.utc) + timedelta(minutes=30)
    fake_accounts = [
        _make_account(platform="wechat", token_expires_at=soon),
        _make_account(platform="xiaohongshu", token_expires_at=soon),
    ]

    session = AsyncMock()
    result_mock = MagicMock()
    scalars_mock = MagicMock()
    scalars_mock.all = MagicMock(return_value=fake_accounts)
    result_mock.scalars = MagicMock(return_value=scalars_mock)
    session.execute = AsyncMock(return_value=result_mock)

    repo = AccountRepository(session)
    result = await repo.get_expiring_soon(hours=1)

    assert result == fake_accounts
    assert len(result) == 2
    session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_expiring_soon_empty() -> None:
    """无即将过期的账号时应返回空列表。"""
    session = AsyncMock()
    result_mock = MagicMock()
    scalars_mock = MagicMock()
    scalars_mock.all = MagicMock(return_value=[])
    result_mock.scalars = MagicMock(return_value=scalars_mock)
    session.execute = AsyncMock(return_value=result_mock)

    repo = AccountRepository(session)
    result = await repo.get_expiring_soon(hours=2)

    assert result == []
