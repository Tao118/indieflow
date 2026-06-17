"""视频脚本生成 pipeline。

VideoPipeline 编排视频脚本生成、字幕生成与 BGM 选择：
1. generate_script：基于选题 + 风格画像 + 平台，生成开场钩子、主体分镜、结尾 CTA
2. generate_subtitle：基于脚本生成 SRT 字幕
3. select_bgm：根据内容情绪检索配乐
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

from app.agents.content_mood_classifier import ContentMoodClassifier
from app.agents.subtitle_generator import SubtitleGenerator

logger = logging.getLogger(__name__)


class VideoPipeline:
    """视频脚本生成 pipeline。"""

    # 各平台默认视频时长（秒）
    PLATFORM_DURATION: dict[str, float] = {
        "douyin": 60.0,
        "bilibili": 180.0,
        "xiaohongshu": 90.0,
        "shipinhao": 120.0,
        "wechat": 180.0,
        "weibo": 60.0,
    }

    def __init__(
        self,
        mood_classifier: Optional[ContentMoodClassifier] = None,
        subtitle_generator: Optional[SubtitleGenerator] = None,
    ) -> None:
        """初始化视频 pipeline。

        Args:
            mood_classifier: 内容情绪分类器（可注入便于测试）。
            subtitle_generator: 字幕生成器（可注入）。
        """
        self.mood_classifier = mood_classifier or ContentMoodClassifier()
        self.subtitle_generator = subtitle_generator or SubtitleGenerator()

    async def generate_script(
        self,
        topic: dict,
        style_profile: dict,
        platform: str,
        llm_router: Optional[Any] = None,
    ) -> dict:
        """生成视频脚本。

        Args:
            topic: 选题字典（含 title / summary / keywords 等）。
            style_profile: 博主风格画像。
            platform: 目标平台。
            llm_router: LLM 路由器。None 时降级返回模板脚本。

        Returns:
            {
                "script": str,
                "scenes": [
                    {"scene_num": int, "visual": str,
                     "voiceover": str, "duration": float}
                ],
                "total_duration": float,
            }
        """
        target_duration = self.PLATFORM_DURATION.get(platform, 90.0)

        if llm_router is None:
            logger.debug("llm_router 为空，使用模板生成脚本")
            return self._template_script(topic, style_profile, platform, target_duration)

        try:
            prompt = self._build_script_prompt(topic, style_profile, platform, target_duration)
            response = await self._call_llm(llm_router, prompt)
            parsed = self._parse_script_response(response, target_duration)
            if parsed.get("scenes"):
                return parsed
            logger.warning("LLM 脚本解析失败，降级模板生成")
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 脚本生成失败，降级模板生成: %s", exc)

        return self._template_script(topic, style_profile, platform, target_duration)

    async def generate_subtitle(
        self,
        script: str,
        llm_router: Optional[Any] = None,
    ) -> str:
        """生成字幕（SRT 格式）。

        Args:
            script: 视频脚本文本。
            llm_router: LLM 路由器（保留参数，当前使用 SubtitleGenerator）。

        Returns:
            SRT 格式字符串。
        """
        if not script:
            return ""
        # 从脚本中提取场景时长（若脚本含分镜信息则用之，否则按句均分）
        scene_durations = self._extract_durations_from_script(script)
        if not scene_durations:
            # 无场景时长：按 3 秒/句估算
            sentences = re.split(r"[。！？!?\n]+", script)
            scene_durations = [3.0] * len([s for s in sentences if s.strip()])
        return await self.subtitle_generator.generate_srt(script, scene_durations)

    async def select_bgm(self, content_mood: str) -> str:
        """根据内容情绪检索配乐。

        Args:
            content_mood: 内容情绪标签。

        Returns:
            配乐文件名/URL。未知情绪返回默认配乐。
        """
        bgm_list = self.mood_classifier.get_bgm(content_mood)
        if not bgm_list:
            bgm_list = self.mood_classifier.get_bgm(self.mood_classifier.DEFAULT_MOOD)
        return bgm_list[0] if bgm_list else ""

    # ------------------------------------------------------------------
    # 内部：prompt 构建与解析
    # ------------------------------------------------------------------
    def _build_script_prompt(
        self,
        topic: dict,
        style_profile: dict,
        platform: str,
        target_duration: float,
    ) -> str:
        """构建脚本生成 prompt。"""
        title = topic.get("title") or topic.get("topic") or ""
        summary = topic.get("summary") or ""
        keywords = topic.get("keywords") or []
        angle = topic.get("angle") or ""
        tone = (style_profile or {}).get("tone", "中性")

        return (
            "你是一位专业的视频脚本编剧。请基于以下信息生成一份视频脚本。\n\n"
            f"【选题】{title}\n"
            f"【摘要】{summary}\n"
            f"【切入角度】{angle}\n"
            f"【关键词】{', '.join(str(k) for k in keywords) if keywords else '无'}\n"
            f"【博主风格】{tone}\n"
            f"【目标平台】{platform}\n"
            f"【目标时长】{target_duration} 秒\n\n"
            "脚本结构要求：\n"
            "1. 开场钩子（前 5 秒抓住注意力）\n"
            "2. 主体分镜（3-5 个场景，每个场景含画面描述与旁白）\n"
            "3. 结尾 CTA（引导关注/点赞/评论）\n\n"
            "请严格输出 JSON 格式（不要输出其他文字）：\n"
            "{\n"
            '  "script": "完整脚本文本",\n'
            '  "scenes": [\n'
            '    {"scene_num": 1, "visual": "画面描述", '
            '"voiceover": "旁白文本", "duration": 5.0}\n'
            "  ],\n"
            '  "total_duration": 60.0\n'
            "}\n"
        )

    def _parse_script_response(
        self,
        response: str,
        target_duration: float,
    ) -> dict:
        """解析 LLM 返回的脚本 JSON。"""
        if not response:
            return {"script": "", "scenes": [], "total_duration": target_duration}

        text = response.strip()
        # 提取 JSON 块（兼容 ```json ... ``` 包裹）
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if json_match:
            text = json_match.group(1)
        else:
            # 尝试提取首个 {...} 块
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                text = text[start : end + 1]

        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("脚本 JSON 解析失败: %s", exc)
            return {"script": "", "scenes": [], "total_duration": target_duration}

        scenes_raw = data.get("scenes", []) or []
        scenes: list[dict] = []
        for idx, sc in enumerate(scenes_raw, start=1):
            if not isinstance(sc, dict):
                continue
            scenes.append(
                {
                    "scene_num": int(sc.get("scene_num", idx)),
                    "visual": str(sc.get("visual", "")),
                    "voiceover": str(sc.get("voiceover", "")),
                    "duration": float(sc.get("duration", 0.0) or 0.0),
                }
            )

        script_text = str(data.get("script", ""))
        if not script_text and scenes:
            script_text = "\n".join(s.get("voiceover", "") for s in scenes)

        total_duration = float(data.get("total_duration", 0.0) or 0.0)
        if total_duration <= 0 and scenes:
            total_duration = sum(s.get("duration", 0.0) for s in scenes)
        if total_duration <= 0:
            total_duration = target_duration

        return {
            "script": script_text,
            "scenes": scenes,
            "total_duration": total_duration,
        }

    def _template_script(
        self,
        topic: dict,
        style_profile: dict,
        platform: str,
        target_duration: float,
    ) -> dict:
        """模板降级生成脚本。"""
        title = topic.get("title") or topic.get("topic") or "视频主题"
        summary = topic.get("summary") or ""
        tone = (style_profile or {}).get("tone", "中性")

        hook_duration = min(5.0, target_duration * 0.1)
        cta_duration = min(10.0, target_duration * 0.15)
        body_duration = max(target_duration - hook_duration - cta_duration, 0.0)
        # 主体拆分为 3 个场景
        per_scene = body_duration / 3.0 if body_duration > 0 else 0.0

        scenes = [
            {
                "scene_num": 1,
                "visual": f"开场钩子画面：突出 {title} 的核心冲突或亮点",
                "voiceover": f"今天我们来聊聊 {title}，你绝对想不到接下来的内容！",
                "duration": round(hook_duration, 2),
            },
            {
                "scene_num": 2,
                "visual": "主体场景一：引入背景与上下文",
                "voiceover": summary or f"先了解一下 {title} 的背景。",
                "duration": round(per_scene, 2),
            },
            {
                "scene_num": 3,
                "visual": "主体场景二：核心内容展示",
                "voiceover": f"接下来是 {title} 的核心要点，注意看细节。",
                "duration": round(per_scene, 2),
            },
            {
                "scene_num": 4,
                "visual": "主体场景三：补充与延伸",
                "voiceover": "再补充一些实用小技巧，让你事半功倍。",
                "duration": round(per_scene, 2),
            },
            {
                "scene_num": 5,
                "visual": f"结尾 CTA 画面（{platform} 风格）",
                "voiceover": "如果对你有帮助，记得点赞关注，下期更精彩！",
                "duration": round(cta_duration, 2),
            },
        ]

        script_text = "\n".join(s["voiceover"] for s in scenes)
        total_duration = sum(s["duration"] for s in scenes)

        return {
            "script": script_text,
            "scenes": scenes,
            "total_duration": round(total_duration, 2),
        }

    def _extract_durations_from_script(self, script: str) -> list[float]:
        """从脚本中提取场景时长（若脚本含 duration 字段）。"""
        # 尝试解析为 JSON
        try:
            data = json.loads(script)
            if isinstance(data, dict) and "scenes" in data:
                return [
                    float(s.get("duration", 0.0) or 0.0)
                    for s in data["scenes"]
                    if isinstance(s, dict)
                ]
        except (json.JSONDecodeError, ValueError, TypeError):
            pass
        return []

    async def _call_llm(self, llm_router: Any, prompt: str) -> str:
        """调用 LLM 路由器。兼容 LLMRouter.ainvoke / invoke / get_llm。"""
        ainvoke = getattr(llm_router, "ainvoke", None)
        if callable(ainvoke):
            return await ainvoke(prompt)
        invoke = getattr(llm_router, "invoke", None)
        if callable(invoke):
            result = invoke(prompt)
            if hasattr(result, "__await__"):
                result = await result
            return str(result)
        get_llm = getattr(llm_router, "get_llm", None)
        if callable(get_llm):
            llm = await get_llm() if _maybe_async(get_llm) else get_llm()
            response = await llm.ainvoke(prompt)
            return getattr(response, "content", str(response))
        return ""


def _maybe_async(func: Any) -> bool:
    """判断函数是否为协程函数。"""
    import inspect

    return inspect.iscoroutinefunction(func)


__all__ = ["VideoPipeline"]
