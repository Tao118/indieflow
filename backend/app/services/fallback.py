"""三通道降级框架：API → RPA → 手动。

FallbackExecutor 按顺序尝试三个通道，每个通道失败时记录错误日志并降级至下一通道。
最终返回 {channel, success, result, fallback_chain}，并保留降级历史报告供监控分析。

通道约定：
- api：调用平台适配器的官方 API 方法（如 create_post / reply_comment）。
- rpa：调用平台适配器的 RPA 方法（如 _rpa_publish）。
- manual：生成半自动任务（内容 + 参数 + 操作指引），返回需博主手动处理。
"""
from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable, Optional

logger = logging.getLogger(__name__)


class FallbackExecutor:
    """三通道降级执行器。

    按 api → rpa → manual 顺序尝试，失败降级。所有通道均失败时返回 manual 通道结果。
    """

    CHANNELS: list[str] = ["api", "rpa", "manual"]

    def __init__(self) -> None:
        """初始化降级执行器，准备降级历史记录。"""
        # 降级历史报告：每次 execute 调用对应一条记录
        self._fallback_report: list[dict[str, Any]] = []

    async def execute(
        self,
        action: str,
        platform: str,
        params: dict[str, Any],
        adapters: dict[str, Any],
    ) -> dict[str, Any]:
        """按顺序尝试三个通道，失败降级至下一通道。

        Args:
            action: 操作类型（如 "create_post" / "reply_comment"）。
            platform: 平台名称（如 "xiaohongshu"）。
            params: 操作参数（含 content / access_token 等）。
            adapters: 平台适配器字典，形如：
                {
                    "api": <adapter with create_post / reply_comment>,
                    "rpa": <adapter with _rpa_publish / _rpa_reply>,
                }
                缺失的通道会被跳过。

        Returns:
            {
                "channel": str,            # 最终成功的通道（或 manual）
                "success": bool,           # 是否成功
                "result": dict,            # 通道返回结果
                "fallback_chain": [str],   # 实际尝试过的通道序列
            }
        """
        fallback_chain: list[str] = []
        last_error: Optional[str] = None
        api_adapter = adapters.get("api")
        rpa_adapter = adapters.get("rpa")

        # 通道 1：API
        if api_adapter is not None:
            fallback_chain.append("api")
            try:
                api_result = await self.try_api(api_adapter, action, params)
                if api_result.get("success"):
                    self._record(
                        action=action,
                        platform=platform,
                        channel="api",
                        success=True,
                        result=api_result,
                        fallback_chain=fallback_chain,
                        error=None,
                    )
                    return {
                        "channel": "api",
                        "success": True,
                        "result": api_result,
                        "fallback_chain": fallback_chain,
                    }
                last_error = api_result.get("detail") or "api channel returned failure"
                logger.warning(
                    "FallbackExecutor api 通道失败 action=%s platform=%s: %s",
                    action,
                    platform,
                    last_error,
                )
            except Exception as exc:  # noqa: BLE001 - 降级
                last_error = str(exc)
                logger.exception(
                    "FallbackExecutor api 通道异常 action=%s platform=%s: %s",
                    action,
                    platform,
                    exc,
                )
        else:
            logger.debug("FallbackExecutor 跳过 api 通道：未提供 api adapter")

        # 通道 2：RPA
        if rpa_adapter is not None:
            fallback_chain.append("rpa")
            try:
                rpa_result = await self.try_rpa(rpa_adapter, action, params)
                if rpa_result.get("success"):
                    self._record(
                        action=action,
                        platform=platform,
                        channel="rpa",
                        success=True,
                        result=rpa_result,
                        fallback_chain=fallback_chain,
                        error=last_error,
                    )
                    return {
                        "channel": "rpa",
                        "success": True,
                        "result": rpa_result,
                        "fallback_chain": fallback_chain,
                    }
                last_error = rpa_result.get("detail") or "rpa channel returned failure"
                logger.warning(
                    "FallbackExecutor rpa 通道失败 action=%s platform=%s: %s",
                    action,
                    platform,
                    last_error,
                )
            except Exception as exc:  # noqa: BLE001 - 降级
                last_error = str(exc)
                logger.exception(
                    "FallbackExecutor rpa 通道异常 action=%s platform=%s: %s",
                    action,
                    platform,
                    exc,
                )
        else:
            logger.debug("FallbackExecutor 跳过 rpa 通道：未提供 rpa adapter")

        # 通道 3：Manual（兜底，永不抛异常）
        fallback_chain.append("manual")
        manual_result = await self.try_manual(action, platform, params)
        # manual 通道把上一次错误信息也带回去，便于博主排查
        if last_error:
            manual_result.setdefault("previous_error", last_error)
        self._record(
            action=action,
            platform=platform,
            channel="manual",
            success=False,
            result=manual_result,
            fallback_chain=fallback_chain,
            error=last_error,
        )
        return {
            "channel": "manual",
            "success": False,
            "result": manual_result,
            "fallback_chain": fallback_chain,
        }

    async def try_api(
        self,
        adapter: Any,
        method: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """调用平台适配器的 API 方法。

        Args:
            adapter: 平台适配器实例（需实现 create_post / reply_comment 等方法）。
            method: 方法名（如 "create_post"）。
            params: 方法参数。

        Returns:
            标准化结果：
                成功：{"success": True, "post_id": str, "status": str, ...}
                失败：{"success": False, "detail": str, ...}
        """
        fn = getattr(adapter, method, None)
        if fn is None or not callable(fn):
            return {
                "success": False,
                "detail": f"adapter has no API method '{method}'",
            }
        # 统一参数：create_post(content, access_token) / reply_comment(post_id, comment_id, reply, access_token)
        raw = await self._invoke(fn, params)
        return self._normalize(raw, channel="api")

    async def try_rpa(
        self,
        adapter: Any,
        method: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """调用平台适配器的 RPA 方法。

        约定 RPA 方法名为 `_<action>_rpa` 或 `_rpa_<action>`，例如：
            - create_post → _rpa_publish
            - reply_comment → _rpa_reply

        Args:
            adapter: 平台适配器实例。
            method: 上层 action 名（如 "create_post"），用于推导 RPA 方法名。
            params: 方法参数。

        Returns:
            标准化结果（同 try_api）。
        """
        rpa_fn = self._resolve_rpa_method(adapter, method)
        if rpa_fn is None:
            return {
                "success": False,
                "detail": f"adapter has no RPA method for action '{method}'",
            }
        raw = await self._invoke(rpa_fn, params)
        return self._normalize(raw, channel="rpa")

    async def try_manual(
        self,
        action: str,
        platform: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        """生成手动任务（半自动模式）。

        Args:
            action: 操作类型。
            platform: 平台名称。
            params: 原始参数（含 content 等）。

        Returns:
            {
                "action": str,
                "platform": str,
                "content": dict,         # 待处理内容快照
                "instructions": list[str],  # 操作指引
                "status": "pending_manual",
            }
        """
        content = params.get("content") or {}
        instructions = self._build_manual_instructions(action, platform, content, params)
        logger.info(
            "FallbackExecutor 降级至 manual 通道 action=%s platform=%s",
            action,
            platform,
        )
        return {
            "action": action,
            "platform": platform,
            "content": content,
            "instructions": instructions,
            "status": "pending_manual",
        }

    def get_fallback_report(self) -> list[dict[str, Any]]:
        """获取降级历史报告。

        Returns:
            降级记录列表，每条形如：
                {
                    "timestamp": float,
                    "action": str,
                    "platform": str,
                    "channel": str,        # 最终通道
                    "success": bool,
                    "result": dict,
                    "fallback_chain": [str],
                    "error": Optional[str],
                }
        """
        return list(self._fallback_report)

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    def _record(
        self,
        *,
        action: str,
        platform: str,
        channel: str,
        success: bool,
        result: dict[str, Any],
        fallback_chain: list[str],
        error: Optional[str],
    ) -> None:
        """记录一次降级执行结果。"""
        self._fallback_report.append(
            {
                "timestamp": time.time(),
                "action": action,
                "platform": platform,
                "channel": channel,
                "success": success,
                "result": result,
                "fallback_chain": list(fallback_chain),
                "error": error,
            }
        )

    @staticmethod
    def _resolve_rpa_method(adapter: Any, action: str) -> Optional[Callable[..., Awaitable[Any]]]:
        """根据 action 名推导并返回适配器上的 RPA 方法。

        优先匹配：
            1. _rpa_<verb>     （如 _rpa_publish / _rpa_reply）
            2. _<verb>_rpa     （如 _publish_rpa）
            3. rpa_<verb>
        其中 verb 由 action 推导：
            create_post → publish
            reply_comment → reply
            其它 → action 本身
        """
        verb_map = {
            "create_post": "publish",
            "reply_comment": "reply",
        }
        verb = verb_map.get(action, action)
        candidates = [
            f"_rpa_{verb}",
            f"_{verb}_rpa",
            f"rpa_{verb}",
        ]
        for name in candidates:
            fn = getattr(adapter, name, None)
            if callable(fn):
                return fn  # type: ignore[return-value]
        return None

    @staticmethod
    async def _invoke(fn: Callable[..., Awaitable[Any]], params: dict[str, Any]) -> Any:
        """根据参数键统一调用适配器方法。

        支持的签名：
            - create_post(content, access_token)
            - reply_comment(post_id, comment_id, reply, access_token)
            - _rpa_publish(content)
            - _rpa_reply(post_id, comment_id, reply)
        """
        name = getattr(fn, "__name__", "")
        if name == "create_post" or name.endswith("_publish") or name == "create_post_rpa":
            return await fn(params.get("content", {}), params.get("access_token", ""))
        if name == "reply_comment" or name.endswith("_reply") or name == "reply_comment_rpa":
            return await fn(
                params.get("post_id", ""),
                params.get("comment_id", ""),
                params.get("reply", ""),
                params.get("access_token", ""),
            )
        # 兜底：尝试常见键
        if "content" in params:
            return await fn(params.get("content", {}))
        if "post_id" in params:
            return await fn(
                params.get("post_id", ""),
                params.get("comment_id", ""),
                params.get("reply", ""),
            )
        return await fn()

    @staticmethod
    def _normalize(raw: Any, channel: str) -> dict[str, Any]:
        """将适配器原始返回标准化为 {success, ...} 结构。

        Args:
            raw: 适配器返回值（dict 或其它）。
            channel: 通道名（用于日志）。

        Returns:
            标准化结果字典。status == "error" 或 status == "pending_manual"
            视为失败；其它视为成功。
        """
        if not isinstance(raw, dict):
            return {
                "success": False,
                "detail": f"{channel} channel returned non-dict: {type(raw).__name__}",
                "raw": raw,
            }
        status = str(raw.get("status", "")).lower()
        if status == "error":
            return {
                "success": False,
                "detail": raw.get("detail") or f"{channel} channel error",
                "raw": raw,
            }
        if status == "pending_manual" or raw.get("mode") == "semi_auto":
            return {
                "success": False,
                "detail": raw.get("detail") or f"{channel} channel degraded to semi-auto",
                "raw": raw,
            }
        # 成功
        result: dict[str, Any] = {"success": True}
        # 透传常用字段
        for key in ("post_id", "status", "url", "reply_id", "metrics", "scheduled_time"):
            if key in raw:
                result[key] = raw[key]
        result["raw"] = raw
        return result

    @staticmethod
    def _build_manual_instructions(
        action: str,
        platform: str,
        content: dict[str, Any],
        params: dict[str, Any],
    ) -> list[str]:
        """根据 action 生成博主手动操作指引。"""
        if action == "create_post":
            title = content.get("title", "")
            return [
                f"请登录 {platform} 创作者中心手动发布内容",
                f"标题：{title}" if title else "请填写标题",
                f"正文：{content.get('body', content.get('content', ''))[:200]}",
                f"媒体文件：{content.get('media_urls', [])}",
                f"话题标签：{content.get('tags', [])}",
                "发布完成后，请将 post_id 回填至系统以继续后续流程",
            ]
        if action == "reply_comment":
            return [
                f"请登录 {platform} 打开笔记 {params.get('post_id', '')}",
                f"找到评论 {params.get('comment_id', '')} 并手动回复：",
                f"回复内容：{params.get('reply', '')}",
                "回复完成后请将 reply_id 回填至系统",
            ]
        return [
            f"请手动在 {platform} 上执行操作：{action}",
            f"参数：{params}",
        ]
