"""OAuth 2.0 授权码流程。

为支持 OAuth 2.0 的平台提供统一的授权码流程：
1. 生成授权 URL（含 redirect_uri、scope、state）
2. 处理平台回调（code → access_token + refresh_token）
3. Token 刷新

支持平台：微信公众号、微博、B站、抖音企业号。
"""
from __future__ import annotations

import json
import logging
import secrets
from abc import ABC, abstractmethod
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.config import settings
from app.memory.redis_client import RedisCache

logger = logging.getLogger(__name__)

# OAuth state 在 Redis 中的 key 前缀与 TTL（秒）
_STATE_KEY_PREFIX = "oauth:state:"
_STATE_TTL_SECONDS = 600

# 默认回调地址
_DEFAULT_REDIRECT_URI = "http://localhost:8000/api/platforms/oauth/callback"


class OAuthFlow(ABC):
    """OAuth 2.0 授权码流程基类。

    子类需定义 platform_name / authorize_url / token_url / refresh_url / scope，
    并通过 client_id / client_secret / redirect_uri 配置平台凭证。
    """

    platform_name: str = "base"
    authorize_url: str = ""
    token_url: str = ""
    refresh_url: str = ""
    scope: str = ""

    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        redirect_uri: Optional[str] = None,
        extra_config: Optional[dict] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        """初始化 OAuth 流程。

        Args:
            client_id: 平台 AppID / Client ID。为 None 时由子类从 settings 获取。
            client_secret: 平台 AppSecret / Client Secret。为 None 时由子类从 settings 获取。
            redirect_uri: 回调地址。为 None 时使用默认值。
            extra_config: 平台特定配置。
            client: 可注入的 httpx.AsyncClient，便于测试。
        """
        self.client_id = client_id if client_id is not None else self._resolve_client_id()
        self.client_secret = (
            client_secret if client_secret is not None else self._resolve_client_secret()
        )
        self.redirect_uri = redirect_uri or _DEFAULT_REDIRECT_URI
        self.extra_config = extra_config or {}
        self._client = client

    # ------------------------------------------------------------------
    # 子类可覆盖：从 settings 解析 client_id / client_secret
    # ------------------------------------------------------------------
    def _resolve_client_id(self) -> str:
        """从 settings 解析 client_id，默认返回空字符串。"""
        return ""

    def _resolve_client_secret(self) -> str:
        """从 settings 解析 client_secret，默认返回空字符串。"""
        return ""

    # ------------------------------------------------------------------
    # httpx 客户端管理
    # ------------------------------------------------------------------
    async def _get_client(self) -> httpx.AsyncClient:
        """获取 httpx.AsyncClient，懒创建。"""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def aclose(self) -> None:
        """关闭内部 httpx 客户端。"""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------
    # 授权 URL 生成
    # ------------------------------------------------------------------
    def build_authorize_url(self, state: str) -> str:
        """拼接授权 URL。

        组装 authorize_url + client_id + redirect_uri + scope + state，
        所有参数 URL encode。子类可覆盖以适配平台特殊格式（如微信的
        #wechat_redirect 后缀）。

        Args:
            state: CSRF 防护 state 字符串。

        Returns:
            完整授权 URL 字符串。
        """
        params = {
            "client_id": self.client_id or "",
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": self.scope,
            "state": state,
        }
        query = urlencode(params)
        return f"{self.authorize_url}?{query}"

    # ------------------------------------------------------------------
    # 授权码回调处理
    # ------------------------------------------------------------------
    async def handle_callback(self, code: str) -> dict:
        """用授权码换取 access_token + refresh_token。

        使用 httpx.AsyncClient POST 到 token_url，grant_type=authorization_code。
        失败时抛 ValueError。

        Args:
            code: 平台回调返回的授权码。

        Returns:
            {
                "access_token": str,
                "refresh_token": str,
                "expires_in": int,
                "account_id": str,
                "account_name": str,
            }

        Raises:
            ValueError: 平台返回错误或解析失败时抛出。
        """
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": self.client_id or "",
            "client_secret": self.client_secret or "",
            "redirect_uri": self.redirect_uri,
        }
        try:
            client = await self._get_client()
            resp = await client.post(self.token_url, data=data)
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("%s handle_callback HTTP error: %s", self.platform_name, exc)
            raise ValueError(f"{self.platform_name} token 请求失败: {exc}") from exc
        except ValueError as exc:
            logger.warning("%s handle_callback JSON decode error: %s", self.platform_name, exc)
            raise ValueError(f"{self.platform_name} 响应解析失败: {exc}") from exc

        if not isinstance(payload, dict) or self._is_error_response(payload):
            err = self._extract_error(payload) if isinstance(payload, dict) else "invalid response"
            logger.warning("%s handle_callback platform error: %s", self.platform_name, err)
            raise ValueError(f"{self.platform_name} 授权失败: {err}")

        return self._parse_token_response(payload)

    # ------------------------------------------------------------------
    # Token 刷新
    # ------------------------------------------------------------------
    async def refresh_token(self, refresh_token: str) -> dict:
        """用 refresh_token 刷新 access_token。

        使用 httpx.AsyncClient POST 到 refresh_url，grant_type=refresh_token。
        失败时抛 ValueError。

        Args:
            refresh_token: 上一次获取的 refresh_token。

        Returns:
            {
                "access_token": str,
                "refresh_token": str,
                "expires_in": int,
            }

        Raises:
            ValueError: 平台返回错误或解析失败时抛出。
        """
        data = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.client_id or "",
            "client_secret": self.client_secret or "",
        }
        try:
            client = await self._get_client()
            resp = await client.post(self.refresh_url, data=data)
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            logger.warning("%s refresh_token HTTP error: %s", self.platform_name, exc)
            raise ValueError(f"{self.platform_name} 刷新请求失败: {exc}") from exc
        except ValueError as exc:
            logger.warning("%s refresh_token JSON decode error: %s", self.platform_name, exc)
            raise ValueError(f"{self.platform_name} 响应解析失败: {exc}") from exc

        if not isinstance(payload, dict) or self._is_error_response(payload):
            err = self._extract_error(payload) if isinstance(payload, dict) else "invalid response"
            logger.warning("%s refresh_token platform error: %s", self.platform_name, err)
            raise ValueError(f"{self.platform_name} 刷新失败: {err}")

        parsed = self._parse_token_response(payload)
        # 刷新流程不需要 account_id / account_name；
        # 平台未返回新 refresh_token 时沿用旧值
        new_refresh = parsed.get("refresh_token") or refresh_token
        return {
            "access_token": parsed.get("access_token", ""),
            "refresh_token": new_refresh,
            "expires_in": parsed.get("expires_in", 0),
        }

    # ------------------------------------------------------------------
    # 响应解析（子类可覆盖）
    # ------------------------------------------------------------------
    def _parse_token_response(self, response: dict) -> dict:
        """解析平台 token 响应为统一格式。

        默认实现假设响应已包含 access_token / refresh_token / expires_in，
        account_id / account_name 缺省为空字符串。子类可覆盖以适配平台差异。

        Args:
            response: 平台原始响应 dict。

        Returns:
            统一格式的 dict。
        """
        return {
            "access_token": str(response.get("access_token", "")),
            "refresh_token": str(response.get("refresh_token", "")),
            "expires_in": int(response.get("expires_in", 0) or 0),
            "account_id": str(response.get("account_id", "")),
            "account_name": str(response.get("account_name", "")),
        }

    def _is_error_response(self, response: dict) -> bool:
        """判断响应是否为错误响应。

        默认实现：包含 error 字段或 errcode != 0 视为错误。子类可覆盖。

        Args:
            response: 平台原始响应 dict。

        Returns:
            是否为错误响应。
        """
        if "error" in response or "error_description" in response:
            return True
        errcode = response.get("errcode")
        if errcode is not None and errcode != 0:
            return True
        code = response.get("code")
        # 抖音/B站常用 code != 0 表示错误
        if code is not None and code != 0 and "access_token" not in response:
            return True
        # 缺少 access_token 视为错误
        return not response.get("access_token")

    def _extract_error(self, response: dict) -> str:
        """从错误响应中提取错误描述。"""
        if response.get("error_description"):
            return str(response["error_description"])
        if response.get("error"):
            return str(response["error"])
        if response.get("errmsg"):
            return str(response["errmsg"])
        if response.get("message"):
            return str(response["message"])
        if response.get("description"):
            return str(response["description"])
        return "unknown error"


# ===========================================================================
# 各平台实现
# ===========================================================================
class WechatOAuthFlow(OAuthFlow):
    """微信公众号 OAuth 2.0 流程。"""

    platform_name = "wechat"
    authorize_url = "https://open.weixin.qq.com/connect/oauth2/authorize"
    token_url = "https://api.weixin.qq.com/sns/oauth2/access_token"
    refresh_url = "https://api.weixin.qq.com/sns/oauth2/refresh_token"
    scope = "snsapi_userinfo"

    def _resolve_client_id(self) -> str:
        return str(getattr(settings, "WECHAT_APP_ID", "") or "")

    def _resolve_client_secret(self) -> str:
        return str(getattr(settings, "WECHAT_APP_SECRET", "") or "")

    def build_authorize_url(self, state: str) -> str:
        """微信授权 URL 拼接，追加 #wechat_redirect 后缀。"""
        params = {
            "appid": self.client_id or "",
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": self.scope,
            "state": state,
        }
        query = urlencode(params)
        return f"{self.authorize_url}?{query}#wechat_redirect"

    def _parse_token_response(self, response: dict) -> dict:
        """微信返回 {access_token, refresh_token, openid, expires_in, scope}。"""
        return {
            "access_token": str(response.get("access_token", "")),
            "refresh_token": str(response.get("refresh_token", "")),
            "expires_in": int(response.get("expires_in", 0) or 0),
            "account_id": str(response.get("openid", "")),
            "account_name": str(response.get("openid", "")),
        }

    def _is_error_response(self, response: dict) -> bool:
        """微信 errcode != 0 视为错误。"""
        errcode = response.get("errcode")
        if errcode is not None and errcode != 0:
            return True
        return not response.get("access_token")


class WeiboOAuthFlow(OAuthFlow):
    """微博 OAuth 2.0 流程。"""

    platform_name = "weibo"
    authorize_url = "https://api.weibo.com/oauth2/authorize"
    token_url = "https://api.weibo.com/oauth2/access_token"
    refresh_url = "https://api.weibo.com/oauth2/access_token"
    scope = "all"

    def _resolve_client_id(self) -> str:
        return str(getattr(settings, "WEIBO_API_KEY", "") or "")

    def _resolve_client_secret(self) -> str:
        return str(getattr(settings, "WEIBO_API_SECRET", "") or "")

    def _parse_token_response(self, response: dict) -> dict:
        """微博返回 {access_token, expires_in, uid, remind_in}。"""
        uid = str(response.get("uid", ""))
        return {
            "access_token": str(response.get("access_token", "")),
            # 微博不返回 refresh_token，沿用 access_token 占位
            "refresh_token": str(response.get("refresh_token", "")),
            "expires_in": int(response.get("expires_in", response.get("remind_in", 0)) or 0),
            "account_id": uid,
            "account_name": uid,
        }


class BilibiliOAuthFlow(OAuthFlow):
    """哔哩哔哩 OAuth 2.0 流程。"""

    platform_name = "bilibili"
    authorize_url = "https://passport.bilibili.com/oauth2/authorize"
    token_url = "https://passport.bilibili.com/oauth2/access_token"
    refresh_url = "https://passport.bilibili.com/oauth2/refresh_token"
    scope = "info"

    def _resolve_client_id(self) -> str:
        return str(getattr(settings, "BILIBILI_CLIENT_ID", "") or "")

    def _resolve_client_secret(self) -> str:
        return str(getattr(settings, "BILIBILI_CLIENT_SECRET", "") or "")

    def _parse_token_response(self, response: dict) -> dict:
        """B站返回 {access_token, refresh_token, expires_in, mid}。"""
        mid = str(response.get("mid", ""))
        return {
            "access_token": str(response.get("access_token", "")),
            "refresh_token": str(response.get("refresh_token", "")),
            "expires_in": int(response.get("expires_in", 0) or 0),
            "account_id": mid,
            "account_name": mid,
        }

    def _is_error_response(self, response: dict) -> bool:
        """B站 code != 0 视为错误。"""
        code = response.get("code")
        if code is not None and code != 0:
            return True
        return not response.get("access_token")


class DouyinOAuthFlow(OAuthFlow):
    """抖音企业号 OAuth 2.0 流程。"""

    platform_name = "douyin"
    authorize_url = "https://developer.toutiao.com/auth/authorize"
    token_url = "https://developer.toutiao.com/api/apps/v2/token"
    refresh_url = "https://developer.toutiao.com/api/apps/v2/token"
    scope = "user_info,video.create,video.data"

    def _resolve_client_id(self) -> str:
        return str(getattr(settings, "DOUYIN_CLIENT_KEY", "") or "")

    def _resolve_client_secret(self) -> str:
        return str(getattr(settings, "DOUYIN_CLIENT_SECRET", "") or "")

    def build_authorize_url(self, state: str) -> str:
        """抖音授权 URL 使用 client_key 而非 client_id。"""
        params = {
            "client_key": self.client_id or "",
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": self.scope,
            "state": state,
        }
        query = urlencode(params)
        return f"{self.authorize_url}?{query}"

    def _parse_token_response(self, response: dict) -> dict:
        """抖音返回 {data: {access_token, expires_in, refresh_expires_in, open_id, refresh_token}}。"""
        # 抖音 token 响应嵌套在 data 字段下
        data = response.get("data")
        if isinstance(data, dict):
            response = data
        open_id = str(response.get("open_id", ""))
        return {
            "access_token": str(response.get("access_token", "")),
            "refresh_token": str(response.get("refresh_token", "")),
            "expires_in": int(response.get("expires_in", 0) or 0),
            "account_id": open_id,
            "account_name": open_id,
        }

    def _is_error_response(self, response: dict) -> bool:
        """抖音 data 中无 access_token 视为错误。"""
        data = response.get("data")
        if isinstance(data, dict):
            return not data.get("access_token")
        return not response.get("access_token")


# ===========================================================================
# State 管理（CSRF 防护）
# ===========================================================================
class StateManager:
    """OAuth state 生成与校验。

    生成随机 state 并在 Redis 中存储 state → {user_id, platform} 映射，
    TTL 600 秒。校验时一次性消费（校验后立即删除），防止重放攻击。
    """

    def __init__(self, redis_cache: RedisCache) -> None:
        """初始化 StateManager。

        Args:
            redis_cache: Redis 缓存客户端。
        """
        self.redis = redis_cache

    async def generate_state(self, user_id: str, platform: str) -> str:
        """生成随机 state 并存储到 Redis。

        Args:
            user_id: 博主用户 ID。
            platform: 平台名称。

        Returns:
            随机 state 字符串。
        """
        state = secrets.token_urlsafe(32)
        value = json.dumps({"user_id": user_id, "platform": platform}, ensure_ascii=False)
        key = f"{_STATE_KEY_PREFIX}{state}"
        await self.redis._set(key, value, _STATE_TTL_SECONDS)
        return state

    async def validate_state(self, state: str) -> Optional[dict]:
        """校验 state 是否有效。

        从 Redis 读取 state 对应的 {user_id, platform}。存在则删除（一次性使用）
        并返回；不存在返回 None（防 CSRF）。

        Args:
            state: 待校验的 state 字符串。

        Returns:
            {"user_id": str, "platform": str} 或 None。
        """
        if not state:
            return None
        key = f"{_STATE_KEY_PREFIX}{state}"
        raw = await self.redis._get(key)
        if raw is None:
            return None
        # 一次性使用：校验后立即删除
        await self.redis._delete(key)
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and "user_id" in data and "platform" in data:
                return data
        except (TypeError, ValueError):
            logger.warning("OAuth state 反序列化失败: %s", raw)
        return None


# ===========================================================================
# 工厂
# ===========================================================================
class OAuthFlowFactory:
    """OAuth 流程工厂：按平台名称返回对应的 OAuthFlow 实例。"""

    _FLOW_MAP: dict[str, type[OAuthFlow]] = {
        "wechat": WechatOAuthFlow,
        "weibo": WeiboOAuthFlow,
        "bilibili": BilibiliOAuthFlow,
        "douyin": DouyinOAuthFlow,
    }

    @staticmethod
    def get_flow(platform: str) -> Optional[OAuthFlow]:
        """按平台名称返回 OAuthFlow 实例。

        Args:
            platform: 平台名称（wechat / weibo / bilibili / douyin）。

        Returns:
            对应的 OAuthFlow 实例；未知平台返回 None。
        """
        cls = OAuthFlowFactory._FLOW_MAP.get(platform)
        if cls is None:
            return None
        return cls()


__all__ = [
    "OAuthFlow",
    "WechatOAuthFlow",
    "WeiboOAuthFlow",
    "BilibiliOAuthFlow",
    "DouyinOAuthFlow",
    "StateManager",
    "OAuthFlowFactory",
]
