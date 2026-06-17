"""多平台适配 prompt pipeline。

PlatformAdapter 为每个目标平台构建独立 prompt（注入平台配置 + 选题 + 风格 + RAG 上下文），
调用 LLM 生成各平台适配版本内容。LLM 调用失败时优雅降级，返回占位内容。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


class PlatformAdapter:
    """多平台内容适配器。

    为每个目标平台按其配置（最大长度、格式、要求）构建独立 prompt，
    调用 LLM 生成适配版本，返回 {platform: content} 映射。
    """

    # 各平台配置
    PLATFORM_CONFIG: dict[str, dict[str, Any]] = {
        "wechat": {
            "max_length": 5000,
            "format": "long_form",
            "requirements": "标题+摘要+正文+排版",
        },
        "xiaohongshu": {
            "max_length": 1000,
            "format": "image_text",
            "requirements": "封面标题+正文+话题标签+emoji",
        },
        "bilibili": {
            "max_length": 3000,
            "format": "script",
            "requirements": "标题+简介+分镜脚本+标签",
        },
        "douyin": {
            "max_length": 500,
            "format": "short_script",
            "requirements": "钩子开头+短文案+话题",
        },
        "weibo": {
            "max_length": 140,
            "format": "micro",
            "requirements": "短文+话题+@",
        },
        "shipinhao": {
            "max_length": 1000,
            "format": "video_desc",
            "requirements": "标题+描述+标签",
        },
    }

    def __init__(self, llm_router: Optional[Any] = None) -> None:
        """初始化平台适配器。

        Args:
            llm_router: LLMRouter 实例，用于获取 API Key 创建 LLM 客户端。
        """
        self.llm_router = llm_router

    async def adapt(
        self,
        topic: dict[str, Any],
        style_prompt: str,
        rag_context: str,
        platforms: list[str],
        llm_router: Optional[Any] = None,
    ) -> dict[str, str]:
        """为每个平台生成适配版本内容。

        Args:
            topic: 选题字典（含 title/summary/keywords 等）。
            style_prompt: 风格 system prompt（来自 StyleProfiler.build_system_prompt）。
            rag_context: RAG 检索拼接的上下文（来自 RAGRetriever.build_context）。
            platforms: 目标平台列表。
            llm_router: 可选 LLMRouter，覆盖实例配置。

        Returns:
            {platform: content} 映射。LLM 失败时返回占位内容。
        """
        router = llm_router or self.llm_router
        results: dict[str, str] = {}
        for platform in platforms:
            config = self.PLATFORM_CONFIG.get(platform)
            if config is None:
                logger.warning("未知平台 %s，跳过", platform)
                results[platform] = f"[不支持的平台: {platform}]"
                continue
            prompt = self.build_platform_prompt(platform, topic, style_prompt, rag_context)
            try:
                results[platform] = await self._call_llm(router, prompt, platform)
            except Exception as exc:  # noqa: BLE001
                logger.warning("平台 %s _call_llm 异常，降级返回占位内容: %s", platform, exc)
                results[platform] = self._placeholder(platform)
        return results

    def build_platform_prompt(
        self,
        platform: str,
        topic: dict[str, Any],
        style_prompt: str,
        rag_context: str,
    ) -> str:
        """构建指定平台的创作 prompt。

        Args:
            platform: 平台名称。
            topic: 选题字典。
            style_prompt: 风格 system prompt。
            rag_context: RAG 上下文。

        Returns:
            完整 prompt 字符串。
        """
        config = self.PLATFORM_CONFIG.get(platform, {})
        max_length = config.get("max_length", 1000)
        fmt = config.get("format", "text")
        requirements = config.get("requirements", "")

        title = topic.get("title") or topic.get("topic") or ""
        summary = topic.get("summary") or ""
        keywords = topic.get("keywords") or []
        angle = topic.get("angle") or ""
        keywords_str = "、".join(str(k) for k in keywords) if keywords else "无"

        sections = [
            style_prompt,
            "",
            f"【目标平台】{platform}",
            f"【平台格式】{fmt}",
            f"【最大长度】{max_length} 字",
            f"【内容要求】{requirements}",
            "",
            "【选题信息】",
            f"- 标题：{title}",
            f"- 摘要：{summary}" if summary else "",
            f"- 切入角度：{angle}" if angle else "",
            f"- 关键词：{keywords_str}",
        ]
        if rag_context:
            sections.extend(["", "【参考上下文】", rag_context])
        sections.extend(
            [
                "",
                f"请基于以上信息，为 {platform} 平台生成一份适配版本内容。"
                f"严格控制在 {max_length} 字以内，符合平台格式与要求。",
            ]
        )
        return "\n".join(line for line in sections if line is not None)

    async def _call_llm(
        self,
        llm_router: Optional[Any],
        prompt: str,
        platform: str,
    ) -> str:
        """调用 LLM 生成内容，失败时优雅降级。

        Args:
            llm_router: LLMRouter 实例。
            prompt: 完整 prompt。
            platform: 平台名称（用于日志与占位内容）。

        Returns:
            LLM 生成的内容；失败时返回占位内容。
        """
        try:
            from langchain_anthropic import ChatAnthropic

            api_key = ""
            if llm_router is not None:
                try:
                    api_key = llm_router.get_api_key() or ""
                except Exception as exc:  # noqa: BLE001
                    logger.debug("llm_router.get_api_key 失败: %s", exc)

            llm = ChatAnthropic(
                model="claude-3-sonnet-20240229",
                anthropic_api_key=api_key,
                max_tokens=2048,
            )
            response = await llm.ainvoke(prompt)
            content = response.content if hasattr(response, "content") else str(response)
            if not content:
                return self._placeholder(platform)
            return str(content)
        except Exception as exc:  # noqa: BLE001
            logger.warning("平台 %s LLM 调用失败，降级返回占位内容: %s", platform, exc)
            return self._placeholder(platform)

    @staticmethod
    def _placeholder(platform: str) -> str:
        """生成占位内容。"""
        return f"[{platform} 内容生成失败，请博主手动撰写或稍后重试]"
