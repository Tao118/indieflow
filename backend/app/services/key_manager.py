"""API Key 管理器：加密 / 解密 / 验证 / 脱敏。

使用 cryptography.fernet.Fernet 对博主自备 API Key 进行对称加密存储。
Fernet 要求 32 字节 base64 编码的密钥，此处通过 sha256 派生，
使任意长度的 ENCRYPTION_KEY 字符串都能生成合法 Fernet 密钥。
"""
from __future__ import annotations

import base64
import hashlib
import logging

from cryptography.fernet import Fernet

logger = logging.getLogger(__name__)

# 各 provider 的 Key 前缀与最小长度
_PROVIDER_PREFIXES: dict[str, str] = {
    "claude": "sk-ant-",
    "openai": "sk-",
    "deepseek": "ds-",
}

_PROVIDER_MIN_LENGTH: dict[str, int] = {
    "claude": 40,
    "openai": 40,
    "deepseek": 20,
}


class APIKeyManager:
    """API Key 管理器。

    提供 Fernet 对称加解密、Key 格式校验、provider 识别与脱敏显示。
    """

    def __init__(self, encryption_key: str) -> None:
        """初始化管理器。

        Args:
            encryption_key: 加密密钥字符串（任意长度，内部 sha256 派生为 Fernet 密钥）。
        """
        digest = hashlib.sha256(encryption_key.encode("utf-8")).digest()
        self._fernet_key = base64.urlsafe_b64encode(digest)
        self._fernet = Fernet(self._fernet_key)

    def encrypt(self, plain_key: str) -> str:
        """加密 API Key。

        Args:
            plain_key: 明文 API Key。

        Returns:
            Fernet 加密后的字符串（base64 编码）。
        """
        token = self._fernet.encrypt(plain_key.encode("utf-8"))
        return token.decode("utf-8")

    def decrypt(self, encrypted_key: str) -> str:
        """解密 API Key。

        Args:
            encrypted_key: Fernet 加密字符串。

        Returns:
            明文 API Key。

        Raises:
            cryptography.fernet.InvalidToken: 解密失败时抛出。
        """
        token = encrypted_key.encode("utf-8")
        plain = self._fernet.decrypt(token)
        return plain.decode("utf-8")

    def validate_key(self, key: str, provider: str) -> bool:
        """验证 Key 格式（前缀 + 最小长度）。

        Args:
            key: 明文 API Key。
            provider: 期望的 provider 名称。

        Returns:
            格式合法返回 True，否则 False。
        """
        if not key or not provider:
            return False
        detected = self.detect_provider(key)
        if detected != provider:
            return False
        min_length = _PROVIDER_MIN_LENGTH.get(provider, 0)
        return len(key) >= min_length

    def detect_provider(self, key: str) -> str:
        """根据 Key 前缀判断 provider。

        sk-ant- → claude、sk- → openai、ds- → deepseek，未知 → unknown。

        Args:
            key: 明文 API Key。

        Returns:
            provider 名称字符串。
        """
        if not key:
            return "unknown"
        # 注意顺序：sk-ant- 必须先于 sk- 判断
        if key.startswith("sk-ant-"):
            return "claude"
        if key.startswith("ds-"):
            return "deepseek"
        if key.startswith("sk-"):
            return "openai"
        return "unknown"

    def mask_key(self, key: str) -> str:
        """脱敏显示 API Key。

        格式：{provider 前缀}***{末 4 位}，例如 sk-ant-***1234。

        Args:
            key: 明文 API Key。

        Returns:
            脱敏后的字符串。
        """
        if not key or len(key) < 8:
            return "***"
        provider = self.detect_provider(key)
        prefix = _PROVIDER_PREFIXES.get(provider, key[:3])
        suffix = key[-4:]
        return f"{prefix}***{suffix}"


__all__ = ["APIKeyManager"]
