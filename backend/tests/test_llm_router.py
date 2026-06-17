"""LLM 路由与 Key 管理单元测试。

覆盖：
- test_key_manager_encrypt_decrypt: 加密后解密还原
- test_detect_provider: sk-ant→claude、sk-→openai、ds-→deepseek
- test_mask_key: 脱敏格式正确
- test_validate_key: 有效/无效 Key 判断
- test_llm_factory: mock 各 LLM 客户端，测试 create 返回正确类型
- test_llm_router_with_user_key: mock UserRepository，博主有自备 Key 时使用博主 Key
- test_llm_router_without_user_key: 博主无 Key 时使用平台默认
- test_llm_router_invoke: mock LLM 客户端，测试 invoke 返回响应

使用 pytest + pytest-asyncio。Mock LLM 客户端与 UserRepository。
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.key_manager import APIKeyManager
from app.services.llm_factory import LLMFactory
from app.services.llm_router import LLMRouter

# 测试用加密密钥（任意字符串）
_TEST_ENCRYPTION_KEY = "test-encryption-key-for-unit-tests"

# 测试用 API Key（格式合法但非真实 Key）
_CLAUDE_KEY = "sk-ant-api03-" + "a" * 80
_OPENAI_KEY = "sk-" + "b" * 40
_DEEPSEEK_KEY = "ds-" + "c" * 30


# ---------------------------------------------------------------------------
# APIKeyManager: 加解密
# ---------------------------------------------------------------------------
def test_key_manager_encrypt_decrypt_roundtrip() -> None:
    """加密后解密应还原原始 Key。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    plain = "sk-ant-test-key-1234567890"
    encrypted = km.encrypt(plain)
    assert encrypted != plain
    assert km.decrypt(encrypted) == plain


def test_key_manager_encrypt_produces_different_ciphertext() -> None:
    """同一明文两次加密应产生不同密文（Fernet 内置随机 IV）。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    plain = "sk-test-key"
    enc1 = km.encrypt(plain)
    enc2 = km.encrypt(plain)
    assert enc1 != enc2
    assert km.decrypt(enc1) == plain
    assert km.decrypt(enc2) == plain


def test_key_manager_decrypt_with_wrong_key_fails() -> None:
    """使用不同加密密钥解密应失败。"""
    km1 = APIKeyManager("key-one")
    km2 = APIKeyManager("key-two")
    encrypted = km1.encrypt("sk-secret")
    with pytest.raises(Exception):
        km2.decrypt(encrypted)


# ---------------------------------------------------------------------------
# APIKeyManager: detect_provider
# ---------------------------------------------------------------------------
def test_detect_provider_claude() -> None:
    """sk-ant- 前缀应识别为 claude。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.detect_provider(_CLAUDE_KEY) == "claude"
    assert km.detect_provider("sk-ant-anything") == "claude"


def test_detect_provider_openai() -> None:
    """sk- 前缀（非 sk-ant-）应识别为 openai。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.detect_provider(_OPENAI_KEY) == "openai"
    assert km.detect_provider("sk-proj-abc123") == "openai"


def test_detect_provider_deepseek() -> None:
    """ds- 前缀应识别为 deepseek。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.detect_provider(_DEEPSEEK_KEY) == "deepseek"
    assert km.detect_provider("ds-abcdefg") == "deepseek"


def test_detect_provider_unknown() -> None:
    """未知前缀应识别为 unknown。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.detect_provider("unknown-prefix-key") == "unknown"
    assert km.detect_provider("") == "unknown"


def test_detect_provider_order_sk_ant_before_sk() -> None:
    """sk-ant- 必须优先于 sk- 判断，避免误识别为 openai。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.detect_provider("sk-ant-xxx") == "claude"
    assert km.detect_provider("sk-xxx") == "openai"


# ---------------------------------------------------------------------------
# APIKeyManager: mask_key
# ---------------------------------------------------------------------------
def test_mask_key_claude_format() -> None:
    """claude Key 脱敏格式应为 sk-ant-***{末4位}。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    masked = km.mask_key(_CLAUDE_KEY)
    assert masked.startswith("sk-ant-***")
    assert masked.endswith(_CLAUDE_KEY[-4:])
    assert "sk-ant-" + _CLAUDE_KEY[-4:] != masked  # 中间有 ***


def test_mask_key_openai_format() -> None:
    """openai Key 脱敏格式应为 sk-***{末4位}。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    masked = km.mask_key(_OPENAI_KEY)
    assert masked.startswith("sk-***")
    assert masked.endswith(_OPENAI_KEY[-4:])


def test_mask_key_deepseek_format() -> None:
    """deepseek Key 脱敏格式应为 ds-***{末4位}。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    masked = km.mask_key(_DEEPSEEK_KEY)
    assert masked.startswith("ds-***")
    assert masked.endswith(_DEEPSEEK_KEY[-4:])


def test_mask_key_short_key_returns_stars() -> None:
    """过短的 Key 应返回 ***。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.mask_key("short") == "***"
    assert km.mask_key("") == "***"


# ---------------------------------------------------------------------------
# APIKeyManager: validate_key
# ---------------------------------------------------------------------------
def test_validate_key_valid_claude() -> None:
    """合法 claude Key 应通过校验。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key(_CLAUDE_KEY, "claude") is True


def test_validate_key_valid_openai() -> None:
    """合法 openai Key 应通过校验。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key(_OPENAI_KEY, "openai") is True


def test_validate_key_valid_deepseek() -> None:
    """合法 deepseek Key 应通过校验。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key(_DEEPSEEK_KEY, "deepseek") is True


def test_validate_key_wrong_provider() -> None:
    """provider 与 Key 前缀不匹配应不通过。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key(_CLAUDE_KEY, "openai") is False
    assert km.validate_key(_OPENAI_KEY, "claude") is False


def test_validate_key_too_short() -> None:
    """长度不足应不通过。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key("sk-ant-ab", "claude") is False
    assert km.validate_key("sk-ab", "openai") is False
    assert km.validate_key("ds-ab", "deepseek") is False


def test_validate_key_empty() -> None:
    """空 Key 应不通过。"""
    km = APIKeyManager(_TEST_ENCRYPTION_KEY)
    assert km.validate_key("", "claude") is False
    assert km.validate_key(_CLAUDE_KEY, "") is False


# ---------------------------------------------------------------------------
# LLMFactory
# ---------------------------------------------------------------------------
def test_llm_factory_create_claude() -> None:
    """create_claude 应返回 mock ChatAnthropic 实例。"""
    mock_cls = MagicMock()
    mock_instance = MagicMock()
    mock_cls.return_value = mock_instance
    with patch("app.services.llm_factory._import_chat_anthropic", return_value=mock_cls):
        result = LLMFactory.create_claude(_CLAUDE_KEY)
    assert result is mock_instance
    mock_cls.assert_called_once()
    call_kwargs = mock_cls.call_args.kwargs
    assert "claude" in call_kwargs.get("model", "")
    assert call_kwargs.get("anthropic_api_key") == _CLAUDE_KEY


def test_llm_factory_create_openai() -> None:
    """create_openai 应返回 mock ChatOpenAI 实例。"""
    mock_cls = MagicMock()
    mock_instance = MagicMock()
    mock_cls.return_value = mock_instance
    with patch("app.services.llm_factory._import_chat_openai", return_value=mock_cls):
        result = LLMFactory.create_openai(_OPENAI_KEY)
    assert result is mock_instance
    mock_cls.assert_called_once()
    call_kwargs = mock_cls.call_args.kwargs
    assert call_kwargs.get("model") == "gpt-4"
    assert call_kwargs.get("openai_api_key") == _OPENAI_KEY


def test_llm_factory_create_deepseek() -> None:
    """create_deepseek 应返回 mock ChatOpenAI 实例并设置 deepseek base_url。"""
    mock_cls = MagicMock()
    mock_instance = MagicMock()
    mock_cls.return_value = mock_instance
    with patch("app.services.llm_factory._import_chat_openai", return_value=mock_cls):
        result = LLMFactory.create_deepseek(_DEEPSEEK_KEY)
    assert result is mock_instance
    mock_cls.assert_called_once()
    call_kwargs = mock_cls.call_args.kwargs
    assert call_kwargs.get("model") == "deepseek-chat"
    assert call_kwargs.get("base_url") == "https://api.deepseek.com/v1"
    assert call_kwargs.get("openai_api_key") == _DEEPSEEK_KEY


def test_llm_factory_create_routes_by_provider() -> None:
    """create 应根据 provider 路由到对应工厂方法。"""
    mock_anthropic = MagicMock()
    mock_openai = MagicMock()
    with patch(
        "app.services.llm_factory._import_chat_anthropic", return_value=mock_anthropic
    ), patch(
        "app.services.llm_factory._import_chat_openai", return_value=mock_openai
    ):
        LLMFactory.create("claude", _CLAUDE_KEY)
        mock_anthropic.assert_called_once()
        LLMFactory.create("openai", _OPENAI_KEY)
        mock_openai.assert_called_once()
        LLMFactory.create("deepseek", _DEEPSEEK_KEY)
        assert mock_openai.call_count == 2


def test_llm_factory_create_unsupported_provider_raises() -> None:
    """不支持的 provider 应抛出 ValueError。"""
    with pytest.raises(ValueError):
        LLMFactory.create("gemini", "some-key")


# ---------------------------------------------------------------------------
# LLMRouter: 博主有自备 Key
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_llm_router_with_user_key_uses_user_key() -> None:
    """博主有自备 Key 时应使用博主 Key 创建 LLM。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    # mock _fetch_user_api_key 返回博主自备 Key
    router._fetch_user_api_key = AsyncMock(return_value=_OPENAI_KEY)

    # mock LLMFactory.create
    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        result = await router.get_llm(user_id="00000000-0000-0000-0000-000000000001")

    assert result is mock_llm
    mock_create.assert_called_once_with("openai", _OPENAI_KEY)
    router._fetch_user_api_key.assert_awaited_once()


@pytest.mark.asyncio
async def test_llm_router_with_claude_user_key() -> None:
    """博主自备 Claude Key 时应路由到 claude provider。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value=_CLAUDE_KEY)

    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        await router.get_llm(user_id="00000000-0000-0000-0000-000000000002")

    mock_create.assert_called_once_with("claude", _CLAUDE_KEY)


@pytest.mark.asyncio
async def test_llm_router_with_deepseek_user_key() -> None:
    """博主自备 DeepSeek Key 时应路由到 deepseek provider。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value=_DEEPSEEK_KEY)

    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        await router.get_llm(user_id="00000000-0000-0000-0000-000000000003")

    mock_create.assert_called_once_with("deepseek", _DEEPSEEK_KEY)


# ---------------------------------------------------------------------------
# LLMRouter: 博主无自备 Key
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_llm_router_without_user_key_uses_platform_default() -> None:
    """博主无自备 Key 时应使用平台默认 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value=None)

    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        result = await router.get_llm(user_id="00000000-0000-0000-0000-000000000004")

    assert result is mock_llm
    mock_create.assert_called_once_with("claude", "platform-default-key")


@pytest.mark.asyncio
async def test_llm_router_no_user_id_uses_platform_default() -> None:
    """user_id 为 None 时应使用平台默认 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        result = await router.get_llm(user_id=None)

    assert result is mock_llm
    mock_create.assert_called_once_with("claude", "platform-default-key")


@pytest.mark.asyncio
async def test_llm_router_unknown_provider_falls_back_to_default() -> None:
    """博主 Key 前缀无法识别时应回退到平台默认 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value="unknown-prefix-key-1234567890")

    mock_llm = MagicMock()
    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        result = await router.get_llm(user_id="00000000-0000-0000-0000-000000000005")

    assert result is mock_llm
    mock_create.assert_called_once_with("claude", "platform-default-key")


@pytest.mark.asyncio
async def test_llm_router_factory_failure_falls_back_to_default() -> None:
    """使用博主 Key 创建 LLM 失败时应回退到平台默认 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value=_CLAUDE_KEY)

    mock_llm = MagicMock()
    call_count = {"n": 0}

    def _create_side_effect(provider: str, api_key: str) -> MagicMock:
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("langchain-anthropic 未安装")
        return mock_llm

    with patch(
        "app.services.llm_router.LLMFactory.create", side_effect=_create_side_effect
    ) as mock_create:
        result = await router.get_llm(user_id="00000000-0000-0000-0000-000000000006")

    assert result is mock_llm
    assert mock_create.call_count == 2
    # 第一次用博主 Key，第二次回退平台 Key
    assert mock_create.call_args_list[0].args == ("claude", _CLAUDE_KEY)
    assert mock_create.call_args_list[1].args == ("claude", "platform-default-key")


# ---------------------------------------------------------------------------
# LLMRouter: invoke
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_llm_router_invoke_returns_response_content() -> None:
    """invoke 应返回 LLM 响应的文本内容。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "这是 LLM 生成的响应文本"
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    with patch("app.services.llm_router.LLMFactory.create", return_value=mock_llm):
        result = await router.invoke(user_id=None, messages=["你好"])

    assert result == "这是 LLM 生成的响应文本"
    mock_llm.ainvoke.assert_awaited_once_with(["你好"])


@pytest.mark.asyncio
async def test_llm_router_invoke_with_string_response() -> None:
    """invoke 应兼容字符串响应。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value="纯字符串响应")

    with patch("app.services.llm_router.LLMFactory.create", return_value=mock_llm):
        result = await router.invoke(user_id=None, messages="测试 prompt")

    assert result == "纯字符串响应"


@pytest.mark.asyncio
async def test_llm_router_invoke_uses_user_key_when_available() -> None:
    """invoke 在博主有自备 Key 时应使用博主 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    router._fetch_user_api_key = AsyncMock(return_value=_OPENAI_KEY)

    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "openai 响应"
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    with patch(
        "app.services.llm_router.LLMFactory.create", return_value=mock_llm
    ) as mock_create:
        result = await router.invoke(
            user_id="00000000-0000-0000-0000-000000000007", messages=["prompt"]
        )

    assert result == "openai 响应"
    mock_create.assert_called_once_with("openai", _OPENAI_KEY)


# ---------------------------------------------------------------------------
# LLMRouter: 向后兼容接口
# ---------------------------------------------------------------------------
def test_llm_router_get_api_key_returns_default() -> None:
    """get_api_key 应返回平台默认 Key（向后兼容）。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    assert router.get_api_key() == "platform-default-key"


def test_llm_router_get_provider_returns_default() -> None:
    """get_provider 应返回默认 provider。"""
    router = LLMRouter(
        default_provider="openai",
        default_api_key="key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    assert router.get_provider() == "openai"


@pytest.mark.asyncio
async def test_llm_router_ainvoke_uses_self_user_id() -> None:
    """ainvoke 应使用 self.user_id 调用（向后兼容）。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-default-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
        user_id=None,  # None → 使用平台默认 Key
    )

    mock_llm = MagicMock()
    mock_response = MagicMock()
    mock_response.content = "ainvoke 响应"
    mock_llm.ainvoke = AsyncMock(return_value=mock_response)

    with patch("app.services.llm_router.LLMFactory.create", return_value=mock_llm):
        result = await router.ainvoke("prompt 文本")

    assert result == "ainvoke 响应"


# ---------------------------------------------------------------------------
# LLMRouter: 加解密与 provider 识别
# ---------------------------------------------------------------------------
def test_llm_router_encrypt_decrypt_key() -> None:
    """_encrypt_key / _decrypt_key 应能互相还原。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    encrypted = router._encrypt_key(_CLAUDE_KEY)
    assert encrypted != _CLAUDE_KEY
    assert router._decrypt_key(encrypted) == _CLAUDE_KEY


def test_llm_router_detect_provider() -> None:
    """_detect_provider 应正确识别各 provider。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    assert router._detect_provider(_CLAUDE_KEY) == "claude"
    assert router._detect_provider(_OPENAI_KEY) == "openai"
    assert router._detect_provider(_DEEPSEEK_KEY) == "deepseek"
    assert router._detect_provider("unknown-key") == "unknown"


# ---------------------------------------------------------------------------
# LLMRouter: _fetch_user_api_key（mock UserRepository + session）
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_llm_router_fetch_user_api_key_returns_decrypted() -> None:
    """_fetch_user_api_key 应从 UserRepository 获取并解密 Key。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    encrypted_key = router._encrypt_key(_OPENAI_KEY)

    # 构造 mock user
    mock_user = MagicMock()
    mock_user.api_key_encrypted = encrypted_key

    # 构造 mock repo
    mock_repo = MagicMock()
    mock_repo.get_by_id = AsyncMock(return_value=mock_user)

    # 构造 mock session（async context manager）
    mock_session = MagicMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)

    # 构造 mock session_factory
    mock_factory = MagicMock(return_value=mock_session)

    with patch("app.database.async_session_factory", mock_factory), patch(
        "app.memory.repositories.UserRepository", return_value=mock_repo
    ):
        result = await router._fetch_user_api_key(
            "00000000-0000-0000-0000-000000000008"
        )

    assert result == _OPENAI_KEY
    mock_repo.get_by_id.assert_awaited_once()


@pytest.mark.asyncio
async def test_llm_router_fetch_user_api_key_no_key_returns_none() -> None:
    """博主未配置 Key 时 _fetch_user_api_key 应返回 None。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    mock_user = MagicMock()
    mock_user.api_key_encrypted = None

    mock_repo = MagicMock()
    mock_repo.get_by_id = AsyncMock(return_value=mock_user)

    mock_session = MagicMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_factory = MagicMock(return_value=mock_session)

    with patch("app.database.async_session_factory", mock_factory), patch(
        "app.memory.repositories.UserRepository", return_value=mock_repo
    ):
        result = await router._fetch_user_api_key(
            "00000000-0000-0000-0000-000000000009"
        )

    assert result is None


@pytest.mark.asyncio
async def test_llm_router_fetch_user_api_key_user_not_found_returns_none() -> None:
    """博主不存在时 _fetch_user_api_key 应返回 None。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )

    mock_repo = MagicMock()
    mock_repo.get_by_id = AsyncMock(return_value=None)

    mock_session = MagicMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_factory = MagicMock(return_value=mock_session)

    with patch("app.database.async_session_factory", mock_factory), patch(
        "app.memory.repositories.UserRepository", return_value=mock_repo
    ):
        result = await router._fetch_user_api_key(
            "00000000-0000-0000-0000-000000000010"
        )

    assert result is None


@pytest.mark.asyncio
async def test_llm_router_fetch_user_api_key_invalid_uuid_returns_none() -> None:
    """非法 UUID 应返回 None。"""
    router = LLMRouter(
        default_provider="claude",
        default_api_key="platform-key",
        encryption_key=_TEST_ENCRYPTION_KEY,
    )
    result = await router._fetch_user_api_key("not-a-uuid")
    assert result is None
