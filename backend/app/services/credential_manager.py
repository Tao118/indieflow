"""平台账号凭证加解密服务。

复用 APIKeyManager 的 Fernet 加密，支持多字段凭证的 JSON 加密存储。
所有平台凭证（access_token、refresh_token、cookies、app_secret 等）
统一以 JSON dict 序列化后加密存储。
"""
from __future__ import annotations

import json
import logging

from app.config import settings
from app.services.key_manager import APIKeyManager

logger = logging.getLogger(__name__)

# 非敏感字段：原样显示，不脱敏（AppID / open_id / uid 不是敏感信息）
_NON_SENSITIVE_KEYS: set[str] = {"app_id", "open_id", "uid"}

# 敏感字段：保留后4位，前面用 **** 替代
_SUFFIX_MASK_KEYS: set[str] = {
    "access_token",
    "refresh_token",
    "sessdata",
    "bili_jct",
}

# 完全掩码字段：不显示任何内容
_FULL_MASK_KEYS: set[str] = {"app_secret"}

# 特殊字段：cookies 显示“已保存”，不暴露具体值
_COOKIES_KEYS: set[str] = {"cookies"}


class CredentialManager:
    """平台账号凭证加解密管理器。

    复用 APIKeyManager 的 Fernet 加密能力，对多字段凭证 dict 进行
    JSON 序列化后整体加密存储；解密时反序列化还原 dict。
    """

    def __init__(self, encryption_key: str | None = None) -> None:
        """初始化凭证管理器。

        Args:
            encryption_key: 加密密钥字符串。为 None 时使用 settings.ENCRYPTION_KEY。
        """
        key = encryption_key or settings.ENCRYPTION_KEY
        self._api_key_manager = APIKeyManager(key)

    def encrypt_credentials(self, credentials: dict) -> str:
        """加密凭证 dict。

        将 dict 序列化为 JSON 字符串后使用 Fernet 加密。

        Args:
            credentials: 平台凭证字典（access_token、cookies 等）。

        Returns:
            Fernet 加密后的字符串。
        """
        plain = json.dumps(credentials, ensure_ascii=False)
        return self._api_key_manager.encrypt(plain)

    def decrypt_credentials(self, encrypted: str) -> dict:
        """解密凭证字符串为 dict。

        解密失败（无效密文、空字符串等）时优雅降级返回空 dict。

        Args:
            encrypted: Fernet 加密字符串。

        Returns:
            解析后的凭证 dict；失败时返回 {}。
        """
        if not encrypted:
            return {}
        try:
            plain = self._api_key_manager.decrypt(encrypted)
            return json.loads(plain)
        except Exception as exc:  # noqa: BLE001
            logger.warning("解密凭证失败: %s", exc)
            return {}

    def mask_value(self, key: str, value: str) -> str:
        """单个值脱敏。

        非敏感字段（app_id、open_id、uid）原样返回；
        敏感字段保留后4位，前面用 **** 替代；
        值过短（≤4字符）时全部用 **** 替代。

        Args:
            key: 凭证字段名。
            value: 凭证值。

        Returns:
            脱敏后的字符串。
        """
        if key in _NON_SENSITIVE_KEYS:
            return value
        if not value or len(value) <= 4:
            return "****"
        return f"****{value[-4:]}"

    def mask_credentials(self, credentials: dict) -> dict:
        """脱敏展示凭证 dict，不暴露完整凭证。

        - access_token / refresh_token / sessdata / bili_jct → "****" + 后4位
        - cookies → "已保存"
        - app_secret → "****"
        - app_id / open_id → 原样显示
        - 其他未知 key → "****"

        Args:
            credentials: 原始凭证 dict。

        Returns:
            脱敏后的 dict。
        """
        masked: dict = {}
        for key, value in credentials.items():
            if key in _NON_SENSITIVE_KEYS:
                masked[key] = value
            elif key in _COOKIES_KEYS:
                masked[key] = "已保存"
            elif key in _FULL_MASK_KEYS:
                masked[key] = "****"
            elif key in _SUFFIX_MASK_KEYS:
                masked[key] = self.mask_value(key, str(value))
            else:
                masked[key] = "****"
        return masked


_credential_manager: CredentialManager | None = None


def get_credential_manager() -> CredentialManager:
    """获取模块级单例 CredentialManager。"""
    global _credential_manager
    if _credential_manager is None:
        _credential_manager = CredentialManager()
    return _credential_manager


__all__ = ["CredentialManager", "get_credential_manager"]
