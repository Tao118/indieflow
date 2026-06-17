"""选题生成器。

基于热搜趋势、竞品高频词、博主历史爆款特征，调用 LLM 生成每日选题清单。
LLM 失败时降级返回占位选题。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.agents.script_templates import fill_template, get_template

logger = logging.getLogger(__name__)

# 支持的内容类型
_TOPIC_TYPES = ("教程", "测评", "vlog", "盘点")

# 降级占位选题（LLM 失败时使用）
_FALLBACK_TOPICS: list[dict[str, Any]] = [
    {
        "title": "新手必看：3分钟上手短视频创作",
        "type": "教程",
        "heat_score": 7,
        "competition_score": 6,
        "angle_suggestion": "从零基础视角切入，强调可复制性",
        "script_framework": [],
    },
    {
        "title": "2026年创作者必备工具盘点",
        "type": "盘点",
        "heat_score": 8,
        "competition_score": 5,
        "angle_suggestion": "按使用场景分类，突出性价比",
        "script_framework": [],
    },
    {
        "title": "我用一周时间测试了5款麦克风",
        "type": "测评",
        "heat_score": 6,
        "competition_score": 7,
        "angle_suggestion": "真实使用场景对比，附购买建议",
        "script_framework": [],
    },
    {
        "title": "创作者的一天：从选题到发布",
        "type": "vlog",
        "heat_score": 5,
        "competition_score": 4,
        "angle_suggestion": "展示真实工作流，引发共鸣",
        "script_framework": [],
    },
]


class TopicGenerator:
    """选题生成器。

    构建包含趋势、竞品、风格特征的 LLM prompt，调用 LLM 生成选题清单。
    解析 LLM JSON 响应，失败时降级返回占位选题。
    """

    async def generate(
        self,
        trending: dict[str, list[dict[str, Any]]],
        competitor: dict[str, Any],
        style_profile: dict[str, Any] | None,
        llm_router: Any,
        review_suggestions: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """生成每日选题清单。

        Args:
            trending: 各平台热搜字典 {"bilibili": [...], ...}。
            competitor: 竞品分析结果 {"competitor_contents": [...], "comment_keywords": [...]}。
            style_profile: 博主历史爆款风格特征，可为 None。
            llm_router: LLM 路由器，需提供 async ainvoke(prompt) -> str 方法，
                        或作为 BaseAgent 兼容的 LLM 客户端。
            review_suggestions: 上周复盘建议列表（如"多做教程类、少做盘点类"），
                                将注入选题生成 prompt。可为 None 或空列表。

        Returns:
            选题清单列表，每个选题包含：
            title、type、heat_score、competition_score、angle_suggestion、script_framework。
            LLM 失败时降级返回占位选题。
        """
        prompt = self.build_prompt(
            trending, competitor, style_profile, review_suggestions
        )

        llm_response: str | None = None
        if llm_router is not None:
            try:
                llm_response = await self._call_llm(llm_router, prompt)
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM 调用失败，降级返回占位选题: %s", exc)
                llm_response = None

        topics = self.parse_topics(llm_response) if llm_response else []
        if not topics:
            logger.info("使用降级占位选题")
            topics = [dict(t) for t in _FALLBACK_TOPICS]

        # 为每个选题填充 script_framework（分镜草稿）
        for topic in topics:
            topic_type = topic.get("type", "教程")
            template = get_template(topic_type)
            filled = fill_template(template, topic)
            topic["script_framework"] = filled

        return topics

    def build_prompt(
        self,
        trending: dict[str, list[dict[str, Any]]],
        competitor: dict[str, Any],
        style_profile: dict[str, Any] | None,
        review_suggestions: list[str] | None = None,
    ) -> str:
        """构建 LLM prompt。

        Args:
            trending: 各平台热搜字典。
            competitor: 竞品分析结果。
            style_profile: 博主风格特征，可为 None。
            review_suggestions: 上周复盘建议列表，将注入 prompt。

        Returns:
            LLM prompt 字符串。
        """
        # 趋势摘要：每个平台取前 10 条标题
        trending_lines: list[str] = []
        for platform, items in (trending or {}).items():
            titles = [
                f"- {it.get('title', '')}（{it.get('播放量', it.get('views', 0))}）"
                for it in (items or [])[:10]
            ]
            trending_lines.append(f"【{platform}】\n" + "\n".join(titles))
        trending_summary = "\n\n".join(trending_lines) if trending_lines else "（暂无热搜数据）"

        # 竞品高频词
        comment_keywords = competitor.get("comment_keywords", []) or []
        keywords_str = "、".join(comment_keywords) if comment_keywords else "（暂无）"

        # 竞品内容标题
        competitor_contents = competitor.get("competitor_contents", []) or []
        competitor_titles = [
            f"- {c.get('title', '')}（{c.get('platform', '')}）"
            for c in competitor_contents[:10]
        ]
        competitor_str = "\n".join(competitor_titles) if competitor_titles else "（暂无）"

        # 博主风格特征
        if style_profile:
            style_str = json.dumps(style_profile, ensure_ascii=False, indent=2)
        else:
            style_str = "（暂无历史爆款特征，按通用创作者定位）"

        # 上周复盘建议
        if review_suggestions:
            suggestions_str = "\n".join(f"- {s}" for s in review_suggestions)
            suggestions_section = (
                f"\n# 上周复盘建议\n"
                f"请优先遵循以下复盘建议进行选题：\n{suggestions_str}\n"
            )
        else:
            suggestions_section = ""

        prompt = f"""你是一位资深内容选题策划师。请基于以下信息，为博主生成 5-8 个每日选题。

# 平台热搜趋势
{trending_summary}

# 竞品近期内容
{competitor_str}

# 评论区高频词
{keywords_str}

# 博主历史爆款风格特征
{style_str}
{suggestions_section}
# 要求
1. 每个选题必须包含以下字段：
   - title: 选题标题（吸引眼球、符合平台调性）
   - type: 内容类型，必须是以下之一：教程、测评、vlog、盘点
   - heat_score: 热度评分（1-10 整数，10 为最热）
   - competition_score: 竞争度评分（1-10 整数，10 为竞争最激烈）
   - angle_suggestion: 差异化角度建议（一句话，说明如何与竞品区分）
   - script_framework: 分镜框架（留空数组 []，由系统模板填充）
2. 选题应结合热搜趋势与竞品高频词，但要有差异化角度。
3. 兼顾博主历史爆款风格特征，保持内容连贯性。
4. 优先推荐 heat_score 高、competition_score 低的选题。
5. 若提供了"上周复盘建议"，请在选题中体现这些建议（如多做某类、少做某类）。

# 输出格式
仅输出 JSON 数组，不要包含任何其他文字、解释或 markdown 代码块标记。
示例：
[
  {{
    "title": "示例标题",
    "type": "教程",
    "heat_score": 8,
    "competition_score": 5,
    "angle_suggestion": "差异化角度说明",
    "script_framework": []
  }}
]
"""
        return prompt

    def parse_topics(self, llm_response: str) -> list[dict[str, Any]]:
        """解析 LLM JSON 响应为选题列表。

        容错处理：去除 markdown 代码块标记、提取首个 JSON 数组、
        校验字段完整性。

        Args:
            llm_response: LLM 返回的文本响应。

        Returns:
            选题列表，解析失败时返回空列表（触发降级）。
        """
        if not llm_response:
            return []

        text = llm_response.strip()

        # 去除 markdown 代码块标记
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

        # 尝试直接解析
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # 降级：用正则提取首个 JSON 数组
            match = re.search(r"\[.*\]", text, re.DOTALL)
            if not match:
                logger.warning("LLM 响应中未找到 JSON 数组")
                return []
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError as exc:
                logger.warning("LLM 响应 JSON 解析失败: %s", exc)
                return []

        if not isinstance(data, list):
            logger.warning("LLM 响应不是 JSON 数组")
            return []

        # 校验并规范化每个选题
        topics: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            topic = self._normalize_topic(item)
            if topic is not None:
                topics.append(topic)

        return topics

    @staticmethod
    def _normalize_topic(item: dict[str, Any]) -> dict[str, Any] | None:
        """校验并规范化单个选题字典。

        Args:
            item: 原始选题字典。

        Returns:
            规范化后的选题字典，若缺少必要字段则返回 None。
        """
        title = item.get("title")
        if not title or not isinstance(title, str):
            return None

        topic_type = item.get("type", "教程")
        if topic_type not in _TOPIC_TYPES:
            topic_type = "教程"

        # 评分校验：1-10 整数
        def _clamp_score(value: Any) -> int:
            try:
                v = int(value)
            except (TypeError, ValueError):
                return 5
            return max(1, min(10, v))

        return {
            "title": title,
            "type": topic_type,
            "heat_score": _clamp_score(item.get("heat_score", 5)),
            "competition_score": _clamp_score(item.get("competition_score", 5)),
            "angle_suggestion": str(item.get("angle_suggestion", "")),
            "script_framework": item.get("script_framework", []) or [],
        }

    @staticmethod
    async def _call_llm(llm_router: Any, prompt: str) -> str:
        """调用 LLM，兼容多种接口形态。

        兼容：
        - llm_router.ainvoke(prompt) -> str / message
        - llm_router.invoke(prompt) -> str / message（同步）
        - llm_router.agenerate([prompt]) -> result
        - llm_router(prompt) -> str（可调用对象）

        Args:
            llm_router: LLM 路由器或客户端。
            prompt: 提示词。

        Returns:
            LLM 生成的文本响应。
        """
        # 1. ainvoke（langchain 风格）
        if hasattr(llm_router, "ainvoke"):
            response = await llm_router.ainvoke(prompt)
            return _extract_content(response)

        # 2. agenerate（langchain 风格）
        if hasattr(llm_router, "agenerate"):
            result = await llm_router.agenerate([prompt])
            try:
                return result.generations[0][0].text
            except (AttributeError, IndexError, KeyError) as exc:
                logger.warning("agenerate 响应解析失败: %s", exc)
                return ""

        # 3. invoke（同步 langchain 风格）
        if hasattr(llm_router, "invoke"):
            response = llm_router.invoke(prompt)
            return _extract_content(response)

        # 4. 可调用对象
        if callable(llm_router):
            response = llm_router(prompt)
            return _extract_content(response)

        logger.warning("llm_router 不支持任何已知调用接口")
        return ""


def _extract_content(response: Any) -> str:
    """从 LLM 响应中提取文本内容。

    兼容 langchain AIMessage（.content）、字符串、其他对象（str()）。

    Args:
        response: LLM 响应对象。

    Returns:
        文本内容。
    """
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    # langchain AIMessage 等
    content = getattr(response, "content", None)
    if isinstance(content, str):
        return content
    if content is not None:
        return str(content)
    return str(response)


__all__ = ["TopicGenerator"]
