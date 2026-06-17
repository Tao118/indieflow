"""CredentialManager 凭证加解密服务单元测试。

覆盖：
- test_encrypt_decrypt_roundtrip：加密后解密还原原始 dict
- test_encrypt_decrypt_complex_dict：多字段 dict（access_token + cookies + app_secret）加解密
- test_decrypt_invalid_returns_empty：解密无效字符串返回空 dict
- test_decrypt_empty_string_returns_empty：解密空字符串返回空 dict
- test_mask_credentials_access_token：access_token 脱敏为 ****1234 格式
- test_mask_credentials_cookies：cookies 脱敏为 "已保存"
- test_mask_credentials_app_id：app_id 原样显示
- test_mask_credentials_app_secret：app_secret 脱敏为 ****
- test_mask_value_short_string：短字符串（≤4字符）全部 ****
- test_mask_value_non_sensitive：非敏感字段原样返回
- test_singleton：get_credential_manager 返回同一实例

使用 pytest。
"""
from __future__ import annotations

import pytest

from app.services import credential_manager as cm_module
from app.services.credential_manager import CredentialManager, get_credential_manager


@pytest.fixture
def manager() -> CredentialManager:
    """每个测试使用独立的 CredentialManager 实例。"""
    return CredentialManager(encryption_key="test-encryption-key-for-unit-test")


# ---------------------------------------------------------------------------
# 加解密往返
# ---------------------------------------------------------------------------
def test_encrypt_decrypt_roundtrip(manager: CredentialManager) -> None:
    """加密后解密应还原原始 dict。"""
    credentials = {"access_token": "abc1234567890"}
    encrypted = manager.encrypt_credentials(credentials)
    decrypted = manager.decrypt_credentials(encrypted)
    assert decrypted == credentials


def test_encrypt_decrypt_complex_dict(manager: CredentialManager) -> None:
    """多字段 dict（access_token + cookies + app_secret）加解密。"""
    credentials = {
        "access_token": "tok_abcdef123456",
        "refresh_token": "ref_9876543210",
        "cookies": {"sessid": "xxx", "csrf": "yyy"},
        "app_secret": "secret_value_abc",
        "app_id": "wx1234567890",
    }
    encrypted = manager.encrypt_credentials(credentials)
    decrypted = manager.decrypt_credentials(encrypted)
    assert decrypted == credentials
    assert decrypted["cookies"] == {"sessid": "xxx", "csrf": "yyy"}
    assert decrypted["app_id"] == "wx1234567890"


# ---------------------------------------------------------------------------
# 解密失败降级
# ---------------------------------------------------------------------------
def test_decrypt_invalid_returns_empty(manager: CredentialManager) -> None:
    """解密无效字符串应返回空 dict。"""
    result = manager.decrypt_credentials("this-is-not-a-valid-fernet-token")
    assert result == {}


def test_decrypt_empty_string_returns_empty(manager: CredentialManager) -> None:
    """解密空字符串应返回空 dict。"""
    assert manager.decrypt_credentials("") == {}


# ---------------------------------------------------------------------------
# mask_credentials
# ---------------------------------------------------------------------------
def test_mask_credentials_access_token(manager: CredentialManager) -> None:
    """access_token 脱敏为 ****1234 格式。"""
    masked = manager.mask_credentials({"access_token": "abcdefg1234"})
    assert masked["access_token"] == "****1234"


def test_mask_credentials_cookies(manager: CredentialManager) -> None:
    """cookies 脱敏为 "已保存"。"""
    masked = manager.mask_credentials({"cookies": {"sessid": "xxx"}})
    assert masked["cookies"] == "已保存"


def test_mask_credentials_app_id(manager: CredentialManager) -> None:
    """app_id 原样显示。"""
    masked = manager.mask_credentials({"app_id": "wx1234567890"})
    assert masked["app_id"] == "wx1234567890"


def test_mask_credentials_app_secret(manager: CredentialManager) -> None:
    """app_secret 脱敏为 ****。"""
    masked = manager.mask_credentials({"app_secret": "secret_value_abc"})
    assert masked["app_secret"] == "****"


# ---------------------------------------------------------------------------
# mask_value
# ---------------------------------------------------------------------------
def test_mask_value_short_string(manager: CredentialManager) -> None:
    """短字符串（≤4字符）全部 ****。"""
    assert manager.mask_value("access_token", "ab") == "****"
    assert manager.mask_value("access_token", "abcd") == "****"


def test_mask_value_non_sensitive(manager: CredentialManager) -> None:
    """非敏感字段原样返回。"""
    assert manager.mask_value("app_id", "wx1234567890") == "wx1234567890"
    assert manager.mask_value("open_id", "ou_12345") == "ou_12345"
    assert manager.mask_value("uid", "10086") == "10086"


# ---------------------------------------------------------------------------
# 单例
# ---------------------------------------------------------------------------
def test_singleton() -> None:
    """get_credential_manager 返回同一实例。"""
    # 重置单例以确保测试隔离
    cm_module._credential_manager = None
    m1 = get_credential_manager()
    m2 = get_credential_manager()
    assert m1 is m2
