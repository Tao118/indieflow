"""内容情绪分类器。

使用 LLM 对内容文本进行情绪分类，并维护情绪 -> 配乐列表的映射，
为视频 pipeline 提供 BGM 选择依据。
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)


class ContentMoodClassifier:
    """内容情绪分类器。

    通过 LLM 将内容文本归类到预定义的情绪标签，并提供情绪 -> BGM 映射。
    LLM 不可用时降级为关键词匹配。
    """

    MOODS: list[str] = [
        "energetic",
        "calm",
        "humorous",
        "serious",
        "warm",
        "inspiring",
    ]

    MOOD_BGM_MAP: dict[str, list[str]] = {
        "energetic": ["upbeat_pop.mp3", "electronic_dance.mp3"],
        "calm": ["ambient_piano.mp3", "lofi_chill.mp3"],
        "humorous": ["comedy_swing.mp3", "playful_ukulele.mp3"],
        "serious": ["cinematic_strings.mp3", "deep_bass.mp3"],
        "warm": ["acoustic_guitar.mp3", "soft_piano.mp3"],
        "inspiring": ["epic_orchestral.mp3", "uplifting_ambient.mp3"],
    }

    # 关键词降级匹配（中英双语）
    MOOD_KEYWORDS: dict[str, list[str]] = {
        "energetic": ["燃", "热血", "激情", "high", "energy", "燃爆", "炸"],
        "calm": ["安静", "治愈", "放松", "calm", "chill", "舒缓", "宁静"],
        "humorous": ["搞笑", "段子", "幽默", "funny", "哈哈", "笑", "沙雕"],
        "serious": ["严肃", "深度", "思考", "serious", "深度解析", "干货"],
        "warm": ["温暖", "温馨", "感动", "warm", "治愈系", "亲情"],
        "inspiring": ["励志", "奋斗", "梦想", "inspiring", "成长", "蜕变"],
    }

    DEFAULT_MOOD: str = "calm"

    async def classify(self, content: str, llm_router: Optional[Any] = None) -> str:
        """使用 LLM 分类内容情绪。

        Args:
            content: 内容文本。
            llm_router: LLM 路由器实例。None 时降级为关键词匹配。

        Returns:
            情绪标签（MOODS 之一）。LLM 失败或返回未知标签时降级为关键词匹配。
        """
        if not content:
            return self.DEFAULT_MOOD

        if llm_router is None:
            logger.debug("llm_router 为空，使用关键词匹配降级")
            return self._keyword_classify(content)

        try:
            prompt = self._build_prompt(content)
            response = await self._call_llm(llm_router, prompt)
            mood = self._parse_mood(response)
            if mood in self.MOODS:
                return mood
            logger.warning("LLM 返回未知情绪标签 %r，降级关键词匹配", mood)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 情绪分类失败，降级关键词匹配: %s", exc)

        return self._keyword_classify(content)

    def get_bgm(self, mood: str) -> list[str]:
        """返回该情绪对应的配乐列表。

        Args:
            mood: 情绪标签。

        Returns:
            配乐文件名列表。未知情绪返回 DEFAULT_MOOD 对应的配乐。
        """
        if mood in self.MOOD_BGM_MAP:
            return list(self.MOOD_BGM_MAP[mood])
        return list(self.MOOD_BGM_MAP[self.DEFAULT_MOOD])

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _build_prompt(self, content: str) -> str:
        """构建 LLM 分类 prompt。"""
        moods_str = "、".join(self.MOODS)
        return (
            "你是一位内容情绪分析专家。请将以下内容归类到唯一一个情绪标签。\n"
            f"可选情绪标签：{moods_str}\n"
            "请只输出情绪标签本身（小写英文），不要输出其他任何文字或解释。\n\n"
            f"内容：\n{content}\n"
        )

    async def _call_llm(self, llm_router: Any, prompt: str) -> str:
        """调用 LLM 路由器。兼容 LLMRouter.ainvoke / invoke / get_llm 三种接口。"""
        ainvoke = getattr(llm_router, "ainvoke", None)
        if callable(ainvoke):
            return await ainvoke(prompt)
        invoke = getattr(llm_router, "invoke", None)
        if callable(invoke):
            result = invoke(prompt)
            if hasattr(result, "__await__"):
                result = await result
            return str(result)
        # 兼容 BaseAgent 风格：get_llm + ainvoke
        get_llm = getattr(llm_router, "get_llm", None)
        if callable(get_llm):
            llm = await get_llm() if _maybe_async(get_llm) else get_llm()
            response = await llm.ainvoke(prompt)
            return getattr(response, "content", str(response))
        return ""

    def _parse_mood(self, response: str) -> str:
        """从 LLM 响应中解析情绪标签。"""
        if not response:
            return ""
        text = response.strip().lower()
        # 直接命中
        if text in self.MOODS:
            return text
        # 在响应中查找标签
        for mood in self.MOODS:
            if re.search(rf"\b{re.escape(mood)}\b", text):
                return mood
        # 中文情绪词兜底
        cn_map = {
            "活力": "energetic",
            "平静": "calm",
            "幽默": "humorous",
            "严肃": "serious",
            "温暖": "warm",
            "励志": "inspiring",
        }
        for cn, mood in cn_map.items():
            if cn in text:
                return mood
        return text

    def _keyword_classify(self, content: str) -> str:
        """关键词降级匹配。"""
        text = content.lower()
        scores: dict[str, int] = {mood: 0 for mood in self.MOODS}
        for mood, keywords in self.MOOD_KEYWORDS.items():
            for kw in keywords:
                if kw.lower() in text:
                    scores[mood] += 1
        best_mood = max(scores, key=lambda m: scores[m])
        if scores[best_mood] == 0:
            return self.DEFAULT_MOOD
        return best_mood


def _maybe_async(func: Any) -> bool:
    """判断函数是否为协程函数。"""
    import inspect

    return inspect.iscoroutinefunction(func)


__all__ = ["ContentMoodClassifier"]
