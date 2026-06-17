"""平台账号路由。

提供平台账号接入的完整 API：
- OAuth 授权码流程（公众号、微博、B站、抖音）
- Cookie 导入（小红书、B站个人号）
- 视频号扫码登录
- 连接测试
- 账号列表与断开
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.memory.redis_client import redis_client
from app.memory.repositories import AccountRepository
from app.platforms.registry import PlatformRegistry
from app.platforms.shipinhao import ShipinhaoAdapter
from app.services.cookie_importer import CookieImporter
from app.services.credential_manager import get_credential_manager
from app.services.oauth_flow import OAuthFlowFactory, StateManager
from app.services.qrcode_login_manager import QrCodeLoginManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/platforms", tags=["platforms"])

# 已对接平台列表：name / display_name / icon / auth_type
PLATFORMS: list[dict] = [
    {"name": "wechat", "display_name": "微信公众号", "icon": "wechat", "auth_type": "oauth"},
    {"name": "xiaohongshu", "display_name": "小红书", "icon": "xiaohongshu", "auth_type": "cookies"},
    {"name": "bilibili", "display_name": "哔哩哔哩", "icon": "bilibili", "auth_type": "oauth"},
    {"name": "douyin", "display_name": "抖音", "icon": "douyin", "auth_type": "oauth"},
    {"name": "weibo", "display_name": "微博", "icon": "weibo", "auth_type": "oauth"},
    {"name": "shipinhao", "display_name": "微信视频号", "icon": "shipinhao", "auth_type": "qrcode"},
]

# 前端设置页地址（OAuth 回调重定向目标）
_FRONTEND_SETTINGS_URL = "/settings"


# ---------------------------------------------------------------------------
# 请求体模型
# ---------------------------------------------------------------------------
class CookieImportRequest(BaseModel):
    """Cookie 导入请求体。"""

    user_id: str
    cookies: str
    account_name: str = ""


class QrCodeLoginRequest(BaseModel):
    """视频号扫码登录启动请求体。"""

    user_id: str


# ---------------------------------------------------------------------------
# 后台任务：视频号扫码登录
# ---------------------------------------------------------------------------
async def _run_qrcode_login(session_id: str, user_id: str) -> None:
    """后台执行视频号扫码登录，成功后更新 session 状态。

    Args:
        session_id: 扫码登录会话 ID。
        user_id: 发起登录的用户 ID。
    """
    manager = QrCodeLoginManager(redis_client)
    adapter = ShipinhaoAdapter(access_token="")
    try:
        result = await adapter.qrcode_login(timeout=120)
    except Exception as exc:  # noqa: BLE001
        logger.exception("qrcode_login background task error: %s", exc)
        await manager.update_status(session_id, "error")
        return

    if result.get("success"):
        await manager.update_status(session_id, "success", cookies=result.get("cookies", {}))
    else:
        status = "timeout" if "超时" in result.get("message", "") else "error"
        await manager.update_status(session_id, status)


# ---------------------------------------------------------------------------
# 1. GET /platforms — 平台列表
# ---------------------------------------------------------------------------
@router.get("")
async def list_platforms(
    user_id: Optional[str] = Query(None, description="博主 ID（传入则返回 connected 状态）"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """返回支持的平台列表，可按 user_id 标记已接入状态。"""
    connected_platforms: set[str] = set()
    if user_id:
        try:
            repo = AccountRepository(session)
            accounts = await repo.get_by_user(UUID(user_id))
            connected_platforms = {a.platform for a in accounts}
        except (ValueError, Exception) as exc:  # noqa: BLE001
            logger.warning("list_platforms 查询已接入平台失败: %s", exc)

    platforms = []
    for p in PLATFORMS:
        platforms.append({
            "name": p["name"],
            "display_name": p["display_name"],
            "icon": p["icon"],
            "auth_type": p["auth_type"],
            "connected": p["name"] in connected_platforms,
        })
    return {"platforms": platforms}


# ---------------------------------------------------------------------------
# 2. GET /platforms/{platform}/oauth/authorize — OAuth 授权 URL
# ---------------------------------------------------------------------------
@router.get("/{platform}/oauth/authorize")
async def oauth_authorize(
    platform: str,
    user_id: str = Query(..., description="博主 ID"),
) -> dict:
    """生成 OAuth 授权 URL 与 state。"""
    flow = OAuthFlowFactory.get_flow(platform)
    if flow is None:
        raise HTTPException(
            status_code=400,
            detail=f"平台 '{platform}' 不支持 OAuth 授权",
        )

    state_manager = StateManager(redis_client)
    state = await state_manager.generate_state(user_id, platform)
    authorize_url = flow.build_authorize_url(state)
    return {"authorize_url": authorize_url, "state": state}


# ---------------------------------------------------------------------------
# 3. GET /platforms/oauth/callback — OAuth 回调
# ---------------------------------------------------------------------------
@router.get("/oauth/callback")
async def oauth_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """OAuth 授权回调，浏览器跳转入口。

    成功时重定向到前端设置页并附带 oauth=success；失败时附带 oauth=error 与 message。
    """
    # 平台返回错误
    if error:
        redirect_url = (
            f"{_FRONTEND_SETTINGS_URL}?oauth=error&message={error}"
        )
        return RedirectResponse(url=redirect_url)

    if not state:
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=missing_state"
        )

    state_manager = StateManager(redis_client)
    state_data = await state_manager.validate_state(state)
    if state_data is None:
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=invalid_state"
        )

    platform = state_data.get("platform", "")
    user_id_str = state_data.get("user_id", "")

    if not code:
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=missing_code"
        )

    flow = OAuthFlowFactory.get_flow(platform)
    if flow is None:
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=unsupported_platform"
        )

    try:
        token_data = await flow.handle_callback(code)
    except ValueError as exc:
        logger.warning("oauth_callback handle_callback failed: %s", exc)
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=token_exchange_failed"
        )

    # 加密凭证
    cred_manager = get_credential_manager()
    credentials = {
        "access_token": token_data.get("access_token", ""),
        "refresh_token": token_data.get("refresh_token", ""),
    }
    credentials_encrypted = cred_manager.encrypt_credentials(credentials)
    refresh_token_encrypted = cred_manager.encrypt_credentials(
        {"refresh_token": token_data.get("refresh_token", "")}
    ) if token_data.get("refresh_token") else None

    # 计算过期时间
    expires_in = token_data.get("expires_in", 0) or 0
    token_expires_at: Optional[datetime] = None
    if expires_in > 0:
        token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

    account_name = token_data.get("account_name", "") or token_data.get("account_id", "")
    platform_account_id = token_data.get("account_id", "")

    try:
        user_id = UUID(user_id_str)
    except (ValueError, TypeError):
        return RedirectResponse(
            url=f"{_FRONTEND_SETTINGS_URL}?oauth=error&message=invalid_user_id"
        )

    repo = AccountRepository(session)
    existing = await repo.get_by_user_platform(user_id, platform)
    if existing is not None:
        await repo.update_credentials(
            account_id=existing.id,
            credentials_encrypted=credentials_encrypted,
            refresh_token_encrypted=refresh_token_encrypted,
            token_expires_at=token_expires_at,
        )
        await repo.update(existing.id, account_name=account_name or existing.account_name)
    else:
        await repo.create(
            user_id=user_id,
            platform=platform,
            account_name=account_name or platform_account_id or platform,
            account_id=platform_account_id,
            auth_type="oauth",
            access_token_encrypted=credentials_encrypted,
        )
        # create 不支持 credentials_encrypted 参数，用 update_credentials 补写
        created = await repo.get_by_user_platform(user_id, platform)
        if created is not None:
            await repo.update_credentials(
                account_id=created.id,
                credentials_encrypted=credentials_encrypted,
                refresh_token_encrypted=refresh_token_encrypted,
                token_expires_at=token_expires_at,
            )
    await session.commit()

    redirect_url = (
        f"{_FRONTEND_SETTINGS_URL}?oauth=success&platform={platform}"
        f"&account_name={account_name}"
    )
    return RedirectResponse(url=redirect_url)


# ---------------------------------------------------------------------------
# 4. POST /platforms/{platform}/cookies — Cookie 导入
# ---------------------------------------------------------------------------
@router.post("/{platform}/cookies")
async def import_cookies(
    platform: str,
    req: CookieImportRequest,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """导入平台 Cookie 并加密存储。"""
    importer = CookieImporter()

    # 解析 cookie 字符串
    parsed = importer.parse_cookie_string(req.cookies)
    if not parsed:
        raise HTTPException(status_code=400, detail="Cookie 字符串为空或格式无效")

    # 检查必须键
    all_present, missing_keys = importer.check_required_cookies(platform, parsed)
    if not all_present:
        raise HTTPException(
            status_code=400,
            detail=f"缺少必须的 Cookie 键: {missing_keys}",
        )

    # 验证 cookies 有效性
    validation = await importer.validate_cookies(platform, parsed)
    valid = validation.get("valid", False)
    message = validation.get("message", "")

    # 加密存储（即使验证失败也存储，方便后续重试）
    cred_manager = get_credential_manager()
    credentials_encrypted = cred_manager.encrypt_credentials({"cookies": parsed})

    try:
        user_id = UUID(req.user_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"无效的 user_id: {req.user_id}",
        ) from exc

    repo = AccountRepository(session)
    existing = await repo.get_by_user_platform(user_id, platform)
    account_name = req.account_name or platform
    if existing is not None:
        await repo.update_credentials(
            account_id=existing.id,
            credentials_encrypted=credentials_encrypted,
        )
        await repo.update(
            existing.id,
            account_name=account_name,
            auth_type="cookies",
            account_status="active" if valid else "needs_reauth",
        )
    else:
        await repo.create(
            user_id=user_id,
            platform=platform,
            account_name=account_name,
            account_id="",
            auth_type="cookies",
            access_token_encrypted=credentials_encrypted,
        )
        created = await repo.get_by_user_platform(user_id, platform)
        if created is not None:
            await repo.update_credentials(
                account_id=created.id,
                credentials_encrypted=credentials_encrypted,
            )
            await repo.update(
                created.id,
                account_status="active" if valid else "needs_reauth",
            )
    await session.commit()

    return {
        "success": True,
        "valid": valid,
        "message": message or ("cookies 验证通过" if valid else "cookies 已保存但验证未通过"),
    }


# ---------------------------------------------------------------------------
# 5. POST /platforms/{platform}/test — 连接测试
# ---------------------------------------------------------------------------
@router.post("/{platform}/test")
async def test_connection(
    platform: str,
    account_id: Optional[str] = Query(None, description="账号 ID（UUID）"),
    user_id: Optional[str] = Query(None, description="博主 ID（account_id 为空时使用）"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """测试平台账号连接是否有效。"""
    repo = AccountRepository(session)

    # 定位账号
    account = None
    if account_id:
        try:
            account = await repo.get_by_id(UUID(account_id))
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"无效的 account_id: {account_id}",
            ) from exc
    elif user_id:
        try:
            uid = UUID(user_id)
        except (ValueError, TypeError) as exc:
            raise HTTPException(
                status_code=400,
                detail=f"无效的 user_id: {user_id}",
            ) from exc
        account = await repo.get_by_user_platform(uid, platform)
    else:
        raise HTTPException(
            status_code=400,
            detail="请提供 account_id 或 user_id 参数",
        )

    if account is None:
        raise HTTPException(status_code=404, detail="未找到对应账号")

    # 解密凭证
    cred_manager = get_credential_manager()
    encrypted = account.credentials_encrypted or account.access_token_encrypted or ""
    credentials = cred_manager.decrypt_credentials(encrypted) if encrypted else {}

    # 构造 access_token 用于适配器验证
    access_token = ""
    if "access_token" in credentials:
        access_token = str(credentials["access_token"])
    elif "cookies" in credentials and isinstance(credentials["cookies"], dict):
        access_token = CookieImporter.cookies_to_string(credentials["cookies"])

    # 调用适配器验证
    adapter = PlatformRegistry.get(platform)
    if adapter is None:
        raise HTTPException(
            status_code=400,
            detail=f"平台 '{platform}' 适配器未注册",
        )

    try:
        response = await adapter.get_post_status(post_id="test", access_token=access_token)
    except Exception as exc:  # noqa: BLE001
        logger.warning("test_connection adapter error: %s", exc)
        return {
            "ok": False,
            "message": f"适配器调用异常: {exc}",
            "account_info": {},
        }

    ok = isinstance(response, dict) and response.get("status") != "error"
    message = "连接正常" if ok else response.get("detail", "连接失败") if isinstance(response, dict) else "连接失败"
    account_info = {
        "platform": platform,
        "account_name": account.account_name,
        "account_status": account.account_status,
        "response": response if isinstance(response, dict) else {},
    }

    # 更新账号状态
    new_status = "active" if ok else "needs_reauth"
    await repo.update_status(account.id, new_status)
    await session.commit()

    return {"ok": ok, "message": message, "account_info": account_info}


# ---------------------------------------------------------------------------
# 6. POST /platforms/shipinhao/qrcode-login — 启动扫码登录
# ---------------------------------------------------------------------------
@router.post("/shipinhao/qrcode-login")
async def qrcode_login_start(
    req: QrCodeLoginRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    """启动视频号扫码登录会话，后台异步执行扫码流程。"""
    manager = QrCodeLoginManager(redis_client)
    session_id = await manager.start_login(req.user_id)

    # 后台异步执行扫码登录
    background_tasks.add_task(_run_qrcode_login, session_id, req.user_id)

    return {"session_id": session_id, "message": "请扫码"}


# ---------------------------------------------------------------------------
# 7. GET /platforms/shipinhao/qrcode-status — 查询扫码状态
# ---------------------------------------------------------------------------
@router.get("/shipinhao/qrcode-status")
async def qrcode_status(
    session_id: str = Query(..., description="扫码登录会话 ID"),
    session: AsyncSession = Depends(get_db),
) -> dict:
    """查询视频号扫码登录状态。success 时加密存储 cookies。"""
    manager = QrCodeLoginManager(redis_client)
    status_data = await manager.get_status(session_id)
    status = status_data.get("status", "unknown")

    # success 时加密存储 cookies
    if status == "success" and status_data.get("cookies"):
        cookies = status_data["cookies"]
        user_id_str = status_data.get("user_id", "")
        cred_manager = get_credential_manager()
        credentials_encrypted = cred_manager.encrypt_credentials({"cookies": cookies})

        try:
            user_id = UUID(user_id_str)
            repo = AccountRepository(session)
            existing = await repo.get_by_user_platform(user_id, "shipinhao")
            if existing is not None:
                await repo.update_credentials(
                    account_id=existing.id,
                    credentials_encrypted=credentials_encrypted,
                )
                await repo.update(
                    existing.id,
                    auth_type="qrcode",
                    account_status="active",
                )
            else:
                await repo.create(
                    user_id=user_id,
                    platform="shipinhao",
                    account_name="微信视频号",
                    account_id="",
                    auth_type="qrcode",
                    access_token_encrypted=credentials_encrypted,
                )
                created = await repo.get_by_user_platform(user_id, "shipinhao")
                if created is not None:
                    await repo.update_credentials(
                        account_id=created.id,
                        credentials_encrypted=credentials_encrypted,
                    )
            await session.commit()
        except (ValueError, TypeError, Exception) as exc:  # noqa: BLE001
            logger.warning("qrcode_status 存储 cookies 失败: %s", exc)

        # 清理 Redis 中的临时数据
        await manager.cleanup(session_id)

    message_map = {
        "waiting": "等待扫码",
        "scanned": "已扫码，等待确认",
        "success": "扫码登录成功",
        "timeout": "扫码超时，请重试",
        "error": "扫码登录失败",
        "expired": "会话已过期，请重新发起",
    }
    return {
        "status": status,
        "message": message_map.get(status, "未知状态"),
    }


# ---------------------------------------------------------------------------
# 8. GET /platforms/accounts/{user_id} — 账号列表
# ---------------------------------------------------------------------------
@router.get("/accounts/{user_id}")
async def list_accounts(
    user_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """返回用户的所有平台账号列表（凭证脱敏）。"""
    try:
        uid = UUID(user_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"无效的 user_id: {user_id}",
        ) from exc

    repo = AccountRepository(session)
    accounts = await repo.get_by_user(uid)

    cred_manager = get_credential_manager()
    result = []
    for acc in accounts:
        encrypted = acc.credentials_encrypted or acc.access_token_encrypted or ""
        credentials = cred_manager.decrypt_credentials(encrypted) if encrypted else {}
        masked = cred_manager.mask_credentials(credentials) if credentials else {}

        result.append({
            "id": str(acc.id),
            "platform": acc.platform,
            "account_name": acc.account_name,
            "account_id": acc.account_id,
            "auth_type": acc.auth_type,
            "account_status": acc.account_status,
            "token_expires_at": acc.token_expires_at.isoformat() if acc.token_expires_at else None,
            "credentials_masked": masked,
            "follower_count": acc.follower_count,
            "is_active": acc.is_active,
            "positioning": acc.positioning,
        })

    return {"accounts": result, "total": len(result)}


# ---------------------------------------------------------------------------
# 9. DELETE /platforms/accounts/{account_id} — 断开账号
# ---------------------------------------------------------------------------
@router.delete("/accounts/{account_id}")
async def delete_account(
    account_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict:
    """断开（删除）指定平台账号。"""
    try:
        aid = UUID(account_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"无效的 account_id: {account_id}",
        ) from exc

    repo = AccountRepository(session)
    deleted = await repo.delete(aid)
    if not deleted:
        raise HTTPException(status_code=404, detail="账号不存在")

    await session.commit()
    return {"success": True}


__all__ = ["router"]
