"""平台账号路由（Task 6）单元测试。

覆盖：
- test_list_platforms：GET /platforms 返回平台列表
- test_oauth_authorize：mock OAuthFlowFactory，验证返回 authorize_url
- test_oauth_authorize_unsupported_platform：不支持 OAuth 的平台返回 400
- test_oauth_callback_success：mock StateManager + OAuthFlow，验证凭证存储
- test_oauth_callback_invalid_state：state 校验失败返回重定向错误
- test_oauth_callback_error_param：error 参数返回错误重定向
- test_import_cookies_success：mock CookieImporter + CredentialManager，验证存储
- test_import_cookies_missing_keys：缺少必须键返回 400
- test_test_connection_success：mock 适配器，验证返回 ok=True
- test_test_connection_failure：mock 适配器返回错误
- test_qrcode_login_start：mock QrCodeLoginManager，验证返回 session_id
- test_qrcode_status_waiting：返回 waiting 状态
- test_qrcode_status_success：返回 success + cookies 已存储
- test_list_accounts：返回账号列表（脱敏凭证）
- test_delete_account：删除账号

使用 pytest + pytest-asyncio。通过 FastAPI TestClient + dependency_overrides 测试路由。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.routers.platforms import router


# ---------------------------------------------------------------------------
# 辅助：构造 fake Account ORM 对象
# ---------------------------------------------------------------------------
class _FakeAccount:
    """模拟 Account ORM 对象。"""

    def __init__(
        self,
        id: UUID | None = None,
        user_id: UUID | None = None,
        platform: str = "wechat",
        account_name: str = "test_account",
        account_id: str = "platform_uid_1",
        auth_type: str = "oauth",
        account_status: str = "active",
        credentials_encrypted: str | None = None,
        access_token_encrypted: str | None = None,
        refresh_token_encrypted: str | None = None,
        token_expires_at: datetime | None = None,
        positioning: str = "",
        follower_count: int = 0,
        is_active: bool = True,
    ) -> None:
        self.id = id or uuid4()
        self.user_id = user_id or uuid4()
        self.platform = platform
        self.account_name = account_name
        self.account_id = account_id
        self.auth_type = auth_type
        self.account_status = account_status
        self.credentials_encrypted = credentials_encrypted
        self.access_token_encrypted = access_token_encrypted
        self.refresh_token_encrypted = refresh_token_encrypted
        self.token_expires_at = token_expires_at
        self.positioning = positioning
        self.follower_count = follower_count
        self.is_active = is_active
        self.created_at = datetime.utcnow()
        self.updated_at = datetime.utcnow()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def mock_session() -> AsyncMock:
    """构造 mock AsyncSession。"""
    session = AsyncMock()
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.delete = AsyncMock()
    return session


@pytest.fixture
def app(mock_session: AsyncMock) -> FastAPI:
    """构造测试用 FastAPI 应用，覆盖 get_db 依赖。"""
    app = FastAPI()
    app.include_router(router, prefix="/api")

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """构造 TestClient。"""
    return TestClient(app)


@pytest.fixture
def mock_cred_manager() -> MagicMock:
    """构造 mock CredentialManager。"""
    manager = MagicMock()
    manager.encrypt_credentials = MagicMock(return_value="encrypted_blob")
    manager.decrypt_credentials = MagicMock(return_value={})
    manager.mask_credentials = MagicMock(return_value={})
    return manager


# ---------------------------------------------------------------------------
# 1. GET /platforms
# ---------------------------------------------------------------------------
def test_list_platforms(client: TestClient) -> None:
    """GET /platforms 返回平台列表。"""
    resp = client.get("/api/platforms")
    assert resp.status_code == 200
    data = resp.json()
    assert "platforms" in data
    platforms = data["platforms"]
    assert len(platforms) == 6
    names = {p["name"] for p in platforms}
    assert names == {"wechat", "xiaohongshu", "bilibili", "douyin", "weibo", "shipinhao"}
    for p in platforms:
        assert "display_name" in p
        assert "icon" in p
        assert "auth_type" in p
        assert "connected" in p
        assert p["connected"] is False  # 无 user_id 时 connected=False


def test_list_platforms_with_user_id(
    client: TestClient,
    mock_session: AsyncMock,
) -> None:
    """传入 user_id 时应返回 connected 状态。"""
    user_id = uuid4()
    fake_accounts = [
        _FakeAccount(user_id=user_id, platform="wechat"),
        _FakeAccount(user_id=user_id, platform="bilibili"),
    ]

    with patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        mock_repo = AsyncMock()
        mock_repo.get_by_user = AsyncMock(return_value=fake_accounts)
        MockRepo.return_value = mock_repo

        resp = client.get("/api/platforms", params={"user_id": str(user_id)})

    assert resp.status_code == 200
    platforms = resp.json()["platforms"]
    connected = {p["name"]: p["connected"] for p in platforms}
    assert connected["wechat"] is True
    assert connected["bilibili"] is True
    assert connected["xiaohongshu"] is False


# ---------------------------------------------------------------------------
# 2. GET /platforms/{platform}/oauth/authorize
# ---------------------------------------------------------------------------
def test_oauth_authorize(client: TestClient) -> None:
    """mock OAuthFlowFactory，验证返回 authorize_url。"""
    mock_flow = MagicMock()
    mock_flow.build_authorize_url = MagicMock(return_value="https://example.com/authorize?state=xxx")

    mock_state_manager = MagicMock()
    mock_state_manager.generate_state = AsyncMock(return_value="test_state_123")

    with patch(
        "app.routers.platforms.OAuthFlowFactory"
    ) as MockFactory, patch(
        "app.routers.platforms.StateManager"
    ) as MockStateManager:
        MockFactory.get_flow = MagicMock(return_value=mock_flow)
        MockStateManager.return_value = mock_state_manager

        resp = client.get(
            "/api/platforms/wechat/oauth/authorize",
            params={"user_id": str(uuid4())},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert "authorize_url" in data
    assert "state" in data
    assert data["state"] == "test_state_123"
    assert "example.com" in data["authorize_url"]
    mock_flow.build_authorize_url.assert_called_once_with("test_state_123")


def test_oauth_authorize_unsupported_platform(client: TestClient) -> None:
    """不支持 OAuth 的平台返回 400。"""
    with patch(
        "app.routers.platforms.OAuthFlowFactory"
    ) as MockFactory:
        MockFactory.get_flow = MagicMock(return_value=None)

        resp = client.get(
            "/api/platforms/xiaohongshu/oauth/authorize",
            params={"user_id": str(uuid4())},
        )

    assert resp.status_code == 400
    assert "不支持" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 3. GET /platforms/oauth/callback
# ---------------------------------------------------------------------------
def test_oauth_callback_success(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """mock StateManager + OAuthFlow，验证凭证存储与重定向。"""
    user_id = uuid4()
    mock_flow = MagicMock()
    mock_flow.handle_callback = AsyncMock(
        return_value={
            "access_token": "access_tok_123",
            "refresh_token": "refresh_tok_456",
            "expires_in": 7200,
            "account_id": "openid_abc",
            "account_name": "test_user",
        }
    )

    mock_state_manager = MagicMock()
    mock_state_manager.validate_state = AsyncMock(
        return_value={"user_id": str(user_id), "platform": "wechat"}
    )

    mock_repo = AsyncMock()
    mock_repo.get_by_user_platform = AsyncMock(return_value=None)  # 不存在，创建新账号
    created_account = _FakeAccount(user_id=user_id, platform="wechat")
    # 第一次 get_by_user_platform 返回 None（检查存在），第二次返回创建的账号
    mock_repo.get_by_user_platform = AsyncMock(
        side_effect=[None, created_account]
    )
    mock_repo.create = AsyncMock(return_value=created_account)
    mock_repo.update_credentials = AsyncMock(return_value=created_account)

    with patch(
        "app.routers.platforms.OAuthFlowFactory"
    ) as MockFactory, patch(
        "app.routers.platforms.StateManager"
    ) as MockStateManager, patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockFactory.get_flow = MagicMock(return_value=mock_flow)
        MockStateManager.return_value = mock_state_manager
        MockRepo.return_value = mock_repo

        resp = client.get(
            "/api/platforms/oauth/callback",
            params={"code": "auth_code_xyz", "state": "test_state"},
            follow_redirects=False,
        )

    # RedirectResponse 默认 307
    assert resp.status_code == 307
    assert "oauth=success" in resp.headers["location"]
    assert "platform=wechat" in resp.headers["location"]
    # 验证凭证加密被调用
    mock_cred_manager.encrypt_credentials.assert_called()
    # 验证账号创建
    mock_repo.create.assert_awaited()
    mock_repo.update_credentials.assert_awaited()
    mock_session.commit.assert_awaited()


def test_oauth_callback_invalid_state(client: TestClient) -> None:
    """state 校验失败返回重定向到错误页。"""
    mock_state_manager = MagicMock()
    mock_state_manager.validate_state = AsyncMock(return_value=None)

    with patch(
        "app.routers.platforms.StateManager"
    ) as MockStateManager:
        MockStateManager.return_value = mock_state_manager

        resp = client.get(
            "/api/platforms/oauth/callback",
            params={"code": "auth_code", "state": "invalid_state"},
            follow_redirects=False,
        )

    assert resp.status_code == 307
    assert "oauth=error" in resp.headers["location"]
    assert "invalid_state" in resp.headers["location"]


def test_oauth_callback_error_param(client: TestClient) -> None:
    """error 参数返回错误重定向。"""
    resp = client.get(
        "/api/platforms/oauth/callback",
        params={"error": "access_denied"},
        follow_redirects=False,
    )

    assert resp.status_code == 307
    assert "oauth=error" in resp.headers["location"]
    assert "access_denied" in resp.headers["location"]


# ---------------------------------------------------------------------------
# 4. POST /platforms/{platform}/cookies
# ---------------------------------------------------------------------------
def test_import_cookies_success(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """mock CookieImporter + CredentialManager，验证存储。"""
    user_id = uuid4()
    parsed_cookies = {"web_session": "abc123", "customer-sso-sid": "xyz789"}

    mock_repo = AsyncMock()
    mock_repo.get_by_user_platform = AsyncMock(return_value=None)
    created_account = _FakeAccount(user_id=user_id, platform="xiaohongshu")
    mock_repo.get_by_user_platform = AsyncMock(
        side_effect=[None, created_account]
    )
    mock_repo.create = AsyncMock(return_value=created_account)
    mock_repo.update_credentials = AsyncMock(return_value=created_account)
    mock_repo.update = AsyncMock(return_value=created_account)

    with patch(
        "app.routers.platforms.CookieImporter"
    ) as MockImporter, patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        mock_importer = MagicMock()
        mock_importer.parse_cookie_string = MagicMock(return_value=parsed_cookies)
        mock_importer.check_required_cookies = MagicMock(return_value=(True, []))
        mock_importer.validate_cookies = AsyncMock(
            return_value={"valid": True, "message": "cookies 验证通过", "account_info": None}
        )
        MockImporter.return_value = mock_importer
        MockRepo.return_value = mock_repo

        resp = client.post(
            "/api/platforms/xiaohongshu/cookies",
            json={
                "user_id": str(user_id),
                "cookies": "web_session=abc123; customer-sso-sid=xyz789",
                "account_name": "小红书账号",
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["valid"] is True
    mock_cred_manager.encrypt_credentials.assert_called_once()
    mock_repo.create.assert_awaited()
    mock_session.commit.assert_awaited()


def test_import_cookies_missing_keys(client: TestClient) -> None:
    """缺少必须键返回 400。"""
    with patch(
        "app.routers.platforms.CookieImporter"
    ) as MockImporter:
        mock_importer = MagicMock()
        mock_importer.parse_cookie_string = MagicMock(
            return_value={"web_session": "abc123"}  # 缺少 customer-sso-sid
        )
        mock_importer.check_required_cookies = MagicMock(
            return_value=(False, ["customer-sso-sid"])
        )
        MockImporter.return_value = mock_importer

        resp = client.post(
            "/api/platforms/xiaohongshu/cookies",
            json={
                "user_id": str(uuid4()),
                "cookies": "web_session=abc123",
            },
        )

    assert resp.status_code == 400
    assert "customer-sso-sid" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 5. POST /platforms/{platform}/test
# ---------------------------------------------------------------------------
def test_test_connection_success(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """mock 适配器，验证返回 ok=True。"""
    user_id = uuid4()
    account = _FakeAccount(
        user_id=user_id,
        platform="wechat",
        credentials_encrypted="encrypted_blob",
    )

    mock_repo = AsyncMock()
    mock_repo.get_by_user_platform = AsyncMock(return_value=account)
    mock_repo.get_by_id = AsyncMock(return_value=account)
    mock_repo.update_status = AsyncMock(return_value=account)

    mock_adapter = AsyncMock()
    mock_adapter.get_post_status = AsyncMock(
        return_value={"post_id": "test", "status": "published", "metrics": {"views": 100}}
    )

    mock_cred_manager.decrypt_credentials = MagicMock(
        return_value={"access_token": "tok_abc"}
    )

    with patch(
        "app.routers.platforms.PlatformRegistry"
    ) as MockRegistry, patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockRegistry.get = MagicMock(return_value=mock_adapter)
        MockRepo.return_value = mock_repo

        resp = client.post(
            "/api/platforms/wechat/test",
            params={"user_id": str(user_id)},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["message"] == "连接正常"
    assert data["account_info"]["platform"] == "wechat"
    mock_adapter.get_post_status.assert_awaited_once()
    mock_repo.update_status.assert_awaited()


def test_test_connection_failure(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """mock 适配器返回错误，验证返回 ok=False。"""
    user_id = uuid4()
    account = _FakeAccount(
        user_id=user_id,
        platform="wechat",
        credentials_encrypted="encrypted_blob",
    )

    mock_repo = AsyncMock()
    mock_repo.get_by_user_platform = AsyncMock(return_value=account)
    mock_repo.update_status = AsyncMock(return_value=account)

    mock_adapter = AsyncMock()
    mock_adapter.get_post_status = AsyncMock(
        return_value={"post_id": "test", "status": "error", "detail": "token 已失效"}
    )

    mock_cred_manager.decrypt_credentials = MagicMock(
        return_value={"access_token": "expired_tok"}
    )

    with patch(
        "app.routers.platforms.PlatformRegistry"
    ) as MockRegistry, patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockRegistry.get = MagicMock(return_value=mock_adapter)
        MockRepo.return_value = mock_repo

        resp = client.post(
            "/api/platforms/wechat/test",
            params={"user_id": str(user_id)},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is False
    assert "token 已失效" in data["message"]


# ---------------------------------------------------------------------------
# 6. POST /platforms/shipinhao/qrcode-login
# ---------------------------------------------------------------------------
def test_qrcode_login_start(client: TestClient) -> None:
    """mock QrCodeLoginManager，验证返回 session_id。"""
    mock_manager = MagicMock()
    mock_manager.start_login = AsyncMock(return_value="sess_abc123")
    mock_manager.update_status = AsyncMock()
    mock_manager.cleanup = AsyncMock()

    with patch(
        "app.routers.platforms.QrCodeLoginManager"
    ) as MockManager, patch(
        "app.routers.platforms._run_qrcode_login"
    ) as mock_bg_task:
        MockManager.return_value = mock_manager

        resp = client.post(
            "/api/platforms/shipinhao/qrcode-login",
            json={"user_id": str(uuid4())},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert "session_id" in data
    assert data["session_id"] == "sess_abc123"
    assert "扫码" in data["message"]
    mock_manager.start_login.assert_awaited_once()
    # 后台任务在 TestClient 中同步执行，应被调用一次
    mock_bg_task.assert_called_once()


# ---------------------------------------------------------------------------
# 7. GET /platforms/shipinhao/qrcode-status
# ---------------------------------------------------------------------------
def test_qrcode_status_waiting(client: TestClient) -> None:
    """返回 waiting 状态。"""
    mock_manager = MagicMock()
    mock_manager.get_status = AsyncMock(
        return_value={"status": "waiting", "user_id": str(uuid4())}
    )

    with patch(
        "app.routers.platforms.QrCodeLoginManager"
    ) as MockManager:
        MockManager.return_value = mock_manager

        resp = client.get(
            "/api/platforms/shipinhao/qrcode-status",
            params={"session_id": "sess_abc"},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "waiting"
    assert "等待扫码" in data["message"]


def test_qrcode_status_success(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """返回 success + cookies 已存储。"""
    user_id = uuid4()
    cookies = {"sessionid": "abc123", "csrf_token": "xyz789"}

    mock_manager = MagicMock()
    mock_manager.get_status = AsyncMock(
        return_value={
            "status": "success",
            "user_id": str(user_id),
            "cookies": cookies,
        }
    )
    mock_manager.cleanup = AsyncMock()

    mock_repo = AsyncMock()
    mock_repo.get_by_user_platform = AsyncMock(return_value=None)
    created_account = _FakeAccount(user_id=user_id, platform="shipinhao")
    mock_repo.get_by_user_platform = AsyncMock(
        side_effect=[None, created_account]
    )
    mock_repo.create = AsyncMock(return_value=created_account)
    mock_repo.update_credentials = AsyncMock(return_value=created_account)
    mock_repo.update = AsyncMock(return_value=created_account)

    with patch(
        "app.routers.platforms.QrCodeLoginManager"
    ) as MockManager, patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockManager.return_value = mock_manager
        MockRepo.return_value = mock_repo

        resp = client.get(
            "/api/platforms/shipinhao/qrcode-status",
            params={"session_id": "sess_success"},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert "成功" in data["message"]
    # 验证 cookies 已加密存储
    mock_cred_manager.encrypt_credentials.assert_called_once_with({"cookies": cookies})
    mock_repo.create.assert_awaited()
    mock_manager.cleanup.assert_awaited_once()
    mock_session.commit.assert_awaited()


# ---------------------------------------------------------------------------
# 8. GET /platforms/accounts/{user_id}
# ---------------------------------------------------------------------------
def test_list_accounts(
    client: TestClient,
    mock_session: AsyncMock,
    mock_cred_manager: MagicMock,
) -> None:
    """返回账号列表（脱敏凭证）。"""
    user_id = uuid4()
    accounts = [
        _FakeAccount(
            id=uuid4(),
            user_id=user_id,
            platform="wechat",
            account_name="公众号账号",
            auth_type="oauth",
            credentials_encrypted="encrypted_1",
        ),
        _FakeAccount(
            id=uuid4(),
            user_id=user_id,
            platform="xiaohongshu",
            account_name="小红书账号",
            auth_type="cookies",
            credentials_encrypted="encrypted_2",
        ),
    ]

    mock_repo = AsyncMock()
    mock_repo.get_by_user = AsyncMock(return_value=accounts)

    mock_cred_manager.decrypt_credentials = MagicMock(
        side_effect=[
            {"access_token": "tok_abc123456"},
            {"cookies": {"web_session": "abc"}},
        ]
    )
    mock_cred_manager.mask_credentials = MagicMock(
        side_effect=[
            {"access_token": "****3456"},
            {"cookies": "已保存"},
        ]
    )

    with patch(
        "app.routers.platforms.get_credential_manager",
        return_value=mock_cred_manager,
    ), patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockRepo.return_value = mock_repo

        resp = client.get(f"/api/platforms/accounts/{user_id}")

    assert resp.status_code == 200
    data = resp.json()
    assert "accounts" in data
    assert data["total"] == 2
    platforms = {a["platform"] for a in data["accounts"]}
    assert platforms == {"wechat", "xiaohongshu"}
    for acc in data["accounts"]:
        assert "id" in acc
        assert "auth_type" in acc
        assert "account_status" in acc
        assert "credentials_masked" in acc
        assert "token_expires_at" in acc
    # 验证脱敏
    wechat_acc = next(a for a in data["accounts"] if a["platform"] == "wechat")
    assert wechat_acc["credentials_masked"] == {"access_token": "****3456"}


# ---------------------------------------------------------------------------
# 9. DELETE /platforms/accounts/{account_id}
# ---------------------------------------------------------------------------
def test_delete_account(
    client: TestClient,
    mock_session: AsyncMock,
) -> None:
    """删除账号。"""
    account_id = uuid4()

    mock_repo = AsyncMock()
    mock_repo.delete = AsyncMock(return_value=True)

    with patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockRepo.return_value = mock_repo

        resp = client.delete(f"/api/platforms/accounts/{account_id}")

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    mock_repo.delete.assert_awaited_once()
    mock_session.commit.assert_awaited()


def test_delete_account_not_found(
    client: TestClient,
    mock_session: AsyncMock,
) -> None:
    """账号不存在时返回 404。"""
    mock_repo = AsyncMock()
    mock_repo.delete = AsyncMock(return_value=False)

    with patch(
        "app.routers.platforms.AccountRepository"
    ) as MockRepo:
        MockRepo.return_value = mock_repo

        resp = client.delete(f"/api/platforms/accounts/{uuid4()}")

    assert resp.status_code == 404
    assert "不存在" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 路由注册验证
# ---------------------------------------------------------------------------
def test_platforms_router_routes_registered() -> None:
    """平台路由应注册所有必需端点。"""
    paths = {route.path for route in router.routes}
    assert "/platforms" in paths  # GET /platforms
    assert "/platforms/{platform}/oauth/authorize" in paths
    assert "/platforms/oauth/callback" in paths
    assert "/platforms/{platform}/cookies" in paths
    assert "/platforms/{platform}/test" in paths
    assert "/platforms/shipinhao/qrcode-login" in paths
    assert "/platforms/shipinhao/qrcode-status" in paths
    assert "/platforms/accounts/{user_id}" in paths
    assert "/platforms/accounts/{account_id}" in paths

    methods_by_path: dict[str, set[str]] = {}
    for route in router.routes:
        if hasattr(route, "methods") and route.methods:
            methods_by_path.setdefault(route.path, set()).update(route.methods)

    assert "GET" in methods_by_path.get("/platforms", set())
    assert "GET" in methods_by_path.get("/platforms/{platform}/oauth/authorize", set())
    assert "GET" in methods_by_path.get("/platforms/oauth/callback", set())
    assert "POST" in methods_by_path.get("/platforms/{platform}/cookies", set())
    assert "POST" in methods_by_path.get("/platforms/{platform}/test", set())
    assert "POST" in methods_by_path.get("/platforms/shipinhao/qrcode-login", set())
    assert "GET" in methods_by_path.get("/platforms/shipinhao/qrcode-status", set())
    assert "GET" in methods_by_path.get("/platforms/accounts/{user_id}", set())
    assert "DELETE" in methods_by_path.get("/platforms/accounts/{account_id}", set())
