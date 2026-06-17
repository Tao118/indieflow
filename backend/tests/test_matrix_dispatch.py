"""MatrixManager 分发凭证注入（Task 7）单元测试。

覆盖：
- test_dispatch_with_encrypted_credentials：mock Account + CredentialManager，验证解密后的 token 注入适配器
- test_dispatch_account_not_active：account_status="expired" 时跳过分发
- test_dispatch_account_needs_reauth：account_status="needs_reauth" 时跳过分发
- test_dispatch_fallback_to_old_field：credentials_encrypted 为空时使用 access_token_encrypted
- test_dispatch_bilibili_cookies：B站平台从 credentials 提取 cookies
- test_dispatch_douyin_access_token：抖音平台从 credentials 提取 access_token
- test_dispatch_xiaohongshu_cookies：小红书从 credentials 提取 cookies 转 string
- test_dispatch_missing_credentials：凭证为空时记录告警并跳过
- test_get_credentials_for_account：辅助方法测试
- test_build_adapter_params_wechat：公众号参数构造
- test_build_adapter_params_bilibili：B站参数构造
- test_check_account_status_active：active 状态返回 True
- test_check_account_status_expired：expired 状态返回 False

使用 pytest + pytest-asyncio。Mock AsyncSession 与平台适配器。
"""
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from app.services.credential_manager import CredentialManager
from app.services.matrix_manager import MatrixManager


# ---------------------------------------------------------------------------
# 辅助：构造 fake ORM 对象
# ---------------------------------------------------------------------------
class _FakeAccount:
    """模拟 Account ORM 对象。"""

    def __init__(
        self,
        id: UUID,
        user_id: UUID,
        platform: str = "wechat",
        account_name: str = "test_account",
        account_id: str = "platform_uid_1",
        positioning: str = "测试定位",
        follower_count: int = 1000,
        is_active: bool = True,
        access_token_encrypted: str | None = None,
        credentials_encrypted: str | None = None,
        account_status: str = "active",
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> None:
        self.id = id
        self.user_id = user_id
        self.platform = platform
        self.account_name = account_name
        self.account_id = account_id
        self.positioning = positioning
        self.follower_count = follower_count
        self.is_active = is_active
        self.access_token_encrypted = access_token_encrypted
        self.credentials_encrypted = credentials_encrypted
        self.account_status = account_status
        self.created_at = created_at or datetime.utcnow()
        self.updated_at = updated_at or datetime.utcnow()


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def credential_manager() -> CredentialManager:
    """每个测试使用独立的 CredentialManager 实例。"""
    return CredentialManager(encryption_key="test-encryption-key-for-unit-test")


@pytest.fixture
def manager(credential_manager: CredentialManager) -> MatrixManager:
    """构造 MatrixManager 实例，注入测试用 CredentialManager。"""
    session = AsyncMock()
    return MatrixManager(session, credential_manager=credential_manager)


def _make_registry(adapter: MagicMock | None = None) -> MagicMock:
    """构造 fake platform registry。"""
    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=adapter)
    return fake_registry


def _make_mock_adapter() -> AsyncMock:
    """构造 mock 平台适配器，含 extra_config / cookies 属性。"""
    adapter = AsyncMock()
    adapter.create_post = AsyncMock(
        return_value={"post_id": "post_001", "status": "published", "url": "https://example.com"}
    )
    adapter.extra_config = {}
    adapter.cookies = {}
    return adapter


# ---------------------------------------------------------------------------
# _check_account_status 测试
# ---------------------------------------------------------------------------
def test_check_account_status_active(manager: MatrixManager) -> None:
    """active 状态应返回 True。"""
    account = _FakeAccount(id=uuid4(), user_id=uuid4(), account_status="active")
    assert manager._check_account_status(account) is True


def test_check_account_status_expired(manager: MatrixManager) -> None:
    """expired 状态应返回 False。"""
    account = _FakeAccount(id=uuid4(), user_id=uuid4(), account_status="expired")
    assert manager._check_account_status(account) is False


def test_check_account_status_needs_reauth(manager: MatrixManager) -> None:
    """needs_reauth 状态应返回 False。"""
    account = _FakeAccount(id=uuid4(), user_id=uuid4(), account_status="needs_reauth")
    assert manager._check_account_status(account) is False


def test_check_account_status_default_active(manager: MatrixManager) -> None:
    """account_status 属性缺失时应视为 active，返回 True。"""
    account = _FakeAccount(id=uuid4(), user_id=uuid4())
    # 模拟属性缺失
    del account.account_status
    assert manager._check_account_status(account) is True


# ---------------------------------------------------------------------------
# _get_credentials_for_account 测试
# ---------------------------------------------------------------------------
def test_get_credentials_for_account(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """解密 credentials_encrypted 返回 dict。"""
    creds = {"access_token": "tok_123", "app_id": "wx123"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(), user_id=uuid4(), credentials_encrypted=encrypted
    )
    result = manager._get_credentials_for_account(account)
    assert result == creds


def test_get_credentials_for_account_fallback_old_field_encrypted(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """credentials_encrypted 为空时回退到 access_token_encrypted（加密格式）。"""
    creds = {"access_token": "tok_456"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        credentials_encrypted=None,
        access_token_encrypted=encrypted,
    )
    result = manager._get_credentials_for_account(account)
    assert result == creds


def test_get_credentials_for_account_fallback_old_field_plaintext(
    manager: MatrixManager,
) -> None:
    """access_token_encrypted 为明文时回退为 {"access_token": ...}。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        credentials_encrypted=None,
        access_token_encrypted="plaintext_token",
    )
    result = manager._get_credentials_for_account(account)
    assert result == {"access_token": "plaintext_token"}


def test_get_credentials_for_account_empty(manager: MatrixManager) -> None:
    """两个字段都为空时返回空 dict。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        credentials_encrypted=None,
        access_token_encrypted=None,
    )
    result = manager._get_credentials_for_account(account)
    assert result == {}


def test_get_credentials_for_account_invalid_encrypted(
    manager: MatrixManager,
) -> None:
    """credentials_encrypted 为无效加密字符串时应回退到旧字段。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        credentials_encrypted="invalid-encrypted-string",
        access_token_encrypted="fallback_token",
    )
    result = manager._get_credentials_for_account(account)
    assert result == {"access_token": "fallback_token"}


# ---------------------------------------------------------------------------
# _build_adapter_params 测试
# ---------------------------------------------------------------------------
def test_build_adapter_params_wechat(manager: MatrixManager) -> None:
    """公众号参数构造：access_token 从 credentials 提取，app_id 入 extra_config。"""
    creds = {"access_token": "tok_wechat", "app_id": "wx123", "app_secret": "secret"}
    access_token, extra_config = manager._build_adapter_params("wechat", creds)
    assert access_token == "tok_wechat"
    assert extra_config["app_id"] == "wx123"
    assert extra_config["app_secret"] == "secret"


def test_build_adapter_params_bilibili(manager: MatrixManager) -> None:
    """B站参数构造：cookies + access_token (bili_jct)。"""
    creds = {
        "access_token": "bili_jct_value",
        "cookies": {"SESSDATA": "abc", "bili_jct": "def"},
    }
    access_token, extra_config = manager._build_adapter_params("bilibili", creds)
    assert access_token == "bili_jct_value"
    assert extra_config["cookies"] == {"SESSDATA": "abc", "bili_jct": "def"}


def test_build_adapter_params_xiaohongshu(manager: MatrixManager) -> None:
    """小红书参数构造：cookies 转 string 作为 access_token。"""
    creds = {"cookies": {"session": "abc", "csrf": "def"}}
    access_token, extra_config = manager._build_adapter_params("xiaohongshu", creds)
    assert access_token == "session=abc; csrf=def"


def test_build_adapter_params_douyin(manager: MatrixManager) -> None:
    """抖音参数构造：access_token 从 credentials 提取，open_id 入 extra_config。"""
    creds = {"access_token": "tok_douyin", "open_id": "ou123"}
    access_token, extra_config = manager._build_adapter_params("douyin", creds)
    assert access_token == "tok_douyin"
    assert extra_config["open_id"] == "ou123"


def test_build_adapter_params_shipinhao(manager: MatrixManager) -> None:
    """视频号参数构造：cookies 转 string 作为 access_token。"""
    creds = {"cookies": {"sid": "xxx"}}
    access_token, extra_config = manager._build_adapter_params("shipinhao", creds)
    assert access_token == "sid=xxx"


def test_build_adapter_params_weibo(manager: MatrixManager) -> None:
    """微博参数构造：access_token 从 credentials 提取。"""
    creds = {"access_token": "tok_weibo"}
    access_token, extra_config = manager._build_adapter_params("weibo", creds)
    assert access_token == "tok_weibo"


def test_build_adapter_params_empty_credentials(manager: MatrixManager) -> None:
    """空凭证时应返回空 access_token。"""
    access_token, extra_config = manager._build_adapter_params("wechat", {})
    assert access_token == ""
    assert extra_config == {}


# ---------------------------------------------------------------------------
# _dispatch_to_account 测试
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_dispatch_with_encrypted_credentials(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """mock Account + CredentialManager，验证解密后的 token 注入适配器。"""
    creds = {"access_token": "decrypted_token_123"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    adapter.create_post.assert_awaited_once()
    call_args = adapter.create_post.await_args
    # 第二个位置参数应为解密后的 access_token
    assert call_args.args[1] == "decrypted_token_123"


@pytest.mark.asyncio
async def test_dispatch_account_not_active(manager: MatrixManager) -> None:
    """account_status='expired' 时跳过分发。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        account_status="expired",
        credentials_encrypted="some_encrypted",
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "skipped"
    assert "expired" in result["result"]["detail"]
    adapter.create_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_account_needs_reauth(manager: MatrixManager) -> None:
    """account_status='needs_reauth' 时跳过分发。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        account_status="needs_reauth",
        credentials_encrypted="some_encrypted",
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "skipped"
    assert "needs_reauth" in result["result"]["detail"]
    adapter.create_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_fallback_to_old_field(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """credentials_encrypted 为空时使用 access_token_encrypted。"""
    creds = {"access_token": "old_token_789"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        credentials_encrypted=None,
        access_token_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    assert call_args.args[1] == "old_token_789"


@pytest.mark.asyncio
async def test_dispatch_fallback_to_old_field_plaintext(
    manager: MatrixManager,
) -> None:
    """access_token_encrypted 为明文时也能正确注入。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        credentials_encrypted=None,
        access_token_encrypted="plaintext_token_xyz",
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    assert call_args.args[1] == "plaintext_token_xyz"


@pytest.mark.asyncio
async def test_dispatch_bilibili_cookies(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """B站平台从 credentials 提取 cookies 并设置到适配器。"""
    creds = {
        "access_token": "bili_jct_abc",
        "cookies": {"SESSDATA": "sess123", "bili_jct": "jct456"},
    }
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="bilibili",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    # 验证 cookies 被设置到适配器
    assert adapter.cookies == {"SESSDATA": "sess123", "bili_jct": "jct456"}
    # 验证 access_token (bili_jct) 被传入 create_post
    call_args = adapter.create_post.await_args
    assert call_args.args[1] == "bili_jct_abc"


@pytest.mark.asyncio
async def test_dispatch_douyin_access_token(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """抖音平台从 credentials 提取 access_token，open_id 注入 extra_config。"""
    creds = {"access_token": "douyin_tok_xyz", "open_id": "ou_123"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="douyin",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    assert call_args.args[1] == "douyin_tok_xyz"
    # open_id 应被注入到 extra_config
    assert adapter.extra_config.get("open_id") == "ou_123"


@pytest.mark.asyncio
async def test_dispatch_xiaohongshu_cookies(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """小红书从 credentials 提取 cookies 转 string 作为 access_token。"""
    creds = {"cookies": {"session": "xhs_sess", "csrf": "xhs_csrf"}}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="xiaohongshu",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    # access_token 应为 cookies 转 string
    token = call_args.args[1]
    assert "session=xhs_sess" in token
    assert "csrf=xhs_csrf" in token
    assert ";" in token


@pytest.mark.asyncio
async def test_dispatch_missing_credentials(manager: MatrixManager) -> None:
    """凭证为空时记录告警并跳过分发。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        credentials_encrypted=None,
        access_token_encrypted=None,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "skipped"
    assert "missing credentials" in result["result"]["detail"]
    adapter.create_post.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_adapter_not_registered(manager: MatrixManager) -> None:
    """适配器未注册时应返回 error（在凭证检查之前）。"""
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="unknown_platform",
        credentials_encrypted=None,
        access_token_encrypted=None,
    )

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=None)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "error"
    assert "adapter not registered" in result["result"]["detail"]


@pytest.mark.asyncio
async def test_dispatch_adapter_raises(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """适配器抛异常时应优雅降级返回 error。"""
    creds = {"access_token": "tok_for_raise"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="wechat",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    adapter.create_post = AsyncMock(side_effect=RuntimeError("network error"))
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "error"
    assert "network error" in result["result"]["detail"]


@pytest.mark.asyncio
async def test_dispatch_shipinhao_cookies(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """视频号从 credentials 提取 cookies 转 string 作为 access_token。"""
    creds = {"cookies": {"sid": "sph_sid", "token": "sph_tok"}}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="shipinhao",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    token = call_args.args[1]
    assert "sid=sph_sid" in token
    assert "token=sph_tok" in token


@pytest.mark.asyncio
async def test_dispatch_weibo_access_token(
    manager: MatrixManager,
    credential_manager: CredentialManager,
) -> None:
    """微博从 credentials 提取 access_token。"""
    creds = {"access_token": "weibo_tok_001"}
    encrypted = credential_manager.encrypt_credentials(creds)
    account = _FakeAccount(
        id=uuid4(),
        user_id=uuid4(),
        platform="weibo",
        credentials_encrypted=encrypted,
    )

    adapter = _make_mock_adapter()
    fake_registry = _make_registry(adapter)

    with patch("app.services.matrix_manager.platform_registry", fake_registry):
        result = await manager._dispatch_to_account(account, {"title": "test"})

    assert result["status"] == "published"
    call_args = adapter.create_post.await_args
    assert call_args.args[1] == "weibo_tok_001"
