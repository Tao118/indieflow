"""竞品内容分析器。

采集竞品近期内容与评论区高频词，用于选题 Agent 的差异化选题。
当前为占位实现，返回模拟数据；后续接入真实平台 API。
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any

logger = logging.getLogger(__name__)

# 默认模拟竞品内容
_MOCK_COMPETITOR_CONTENTS: list[dict[str, Any]] = [
    {
        "title": "5分钟学会短视频剪辑入门",
        "platform": "bilibili",
        "author": "竞品A",
        "views": 120000,
        "likes": 5600,
        "comments_count": 320,
        "published_at": "2026-06-10",
    },
    {
        "title": "2026年最值得买的麦克风盘点",
        "platform": "bilibili",
        "author": "竞品B",
        "views": 89000,
        "likes": 4200,
        "comments_count": 280,
        "published_at": "2026-06-12",
    },
    {
        "title": "创作者一天的真实vlog",
        "platform": "xiaohongshu",
        "author": "竞品C",
        "views": 56000,
        "likes": 3100,
        "comments_count": 150,
        "published_at": "2026-06-14",
    },
]

# 默认模拟评论高频词
_MOCK_COMMENT_KEYWORDS: list[str] = ["教程", "求更新", "同款", "干货", "学到了", "求链接"]

# 停用词（简单中文停用词 + 标点）
_STOPWORDS: set[str] = {
    "的", "了", "是", "我", "也", "都", "和", "与", "在", "有",
    "就", "不", "这", "那", "你", "他", "她", "它", "们", "个",
    "要", "会", "能", "去", "来", "到", "看", "说", "做", "想",
    "什么", "怎么", "为什么", "可以", "这个", "那个", "一个",
    "非常", "真的", "觉得", "感觉", "现在", "已经", "还是", "但是",
}


class CompetitorAnalyzer:
    """竞品内容分析器。

    采集竞品近期内容与评论区高频词，提取选题灵感。
    当前为占位实现，返回模拟数据。
    """

    def __init__(self) -> None:
        """初始化竞品分析器。"""
        # 惰性加载 jieba
        self._jieba_available: bool | None = None

    async def analyze(
        self, user_id: str, platforms: list[str]
    ) -> dict[str, Any]:
        """分析竞品内容与评论区高频词。

        Args:
            user_id: 博主 ID（用于定位同领域竞品）。
            platforms: 要分析的平台列表（如 ["bilibili", "xiaohongshu"]）。

        Returns:
            {"competitor_contents": [...], "comment_keywords": [...]}
            当前为占位实现，返回模拟数据。
        """
        # 占位实现：返回模拟数据
        # 后续接入真实平台 API，根据 user_id 定位同领域竞品
        logger.info(
            "竞品分析（占位）user_id=%s platforms=%s", user_id, platforms
        )

        # 按平台过滤模拟内容
        contents = [
            c
            for c in _MOCK_COMPETITOR_CONTENTS
            if not platforms or c.get("platform") in platforms
        ]
        if not contents:
            contents = list(_MOCK_COMPETITOR_CONTENTS)

        # 模拟评论列表（用于演示高频词提取）
        mock_comments = [
            "这个教程太干货了，学到了",
            "求更新同款麦克风链接",
            "教程讲得很清楚，求更多更新",
            "同款求链接，想买",
            "干货满满，学到了很多",
            "求更新求更新，等不及了",
        ]
        comment_keywords = await self.extract_hot_keywords(mock_comments)

        return {
            "competitor_contents": contents,
            "comment_keywords": comment_keywords,
        }

    async def extract_hot_keywords(
        self, comments: list[str], top_n: int = 10
    ) -> list[str]:
        """从评论列表提取高频词。

        优先使用 jieba 分词；若 jieba 不可用，降级为字符级 + 双字组合分词。
        过滤停用词与标点。

        Args:
            comments: 评论文本列表。
            top_n: 返回的高频词数量上限。

        Returns:
            高频词列表，按词频降序排列。
        """
        if not comments:
            return []

        # 合并所有评论
        text = " ".join(comments)

        tokens = self._tokenize(text)
        # 过滤停用词与单字符（中文单字噪声大，但保留有意义单字）
        filtered = [
            t for t in tokens
            if t not in _STOPWORDS and len(t.strip()) >= 1
        ]

        counter = Counter(filtered)
        keywords = [w for w, _ in counter.most_common(top_n)]
        logger.debug("评论高频词提取完成: %s", keywords)
        return keywords

    def _tokenize(self, text: str) -> list[str]:
        """分词：优先 jieba，降级为正则字符级分词。

        Args:
            text: 输入文本。

        Returns:
            分词结果列表。
        """
        # 尝试 jieba
        if self._jieba_available is None:
            try:
                import jieba  # type: ignore[import-not-found]  # noqa: F401

                self._jieba_available = True
            except Exception as exc:  # noqa: BLE001
                logger.debug("jieba 不可用，降级为字符级分词: %s", exc)
                self._jieba_available = False

        if self._jieba_available:
            try:
                import jieba  # type: ignore[import-not-found]

                return [w.strip() for w in jieba.cut(text) if w.strip()]
            except Exception as exc:  # noqa: BLE001
                logger.debug("jieba 分词失败，降级: %s", exc)

        # 降级：正则字符级分词
        return self._regex_tokenize(text)

    @staticmethod
    def _regex_tokenize(text: str) -> list[str]:
        """正则字符级分词（jieba 不可用时的降级方案）。

        英文按单词，中文按单字 + 双字组合。

        Args:
            text: 输入文本。

        Returns:
            分词结果列表。
        """
        tokens: list[str] = []
        # 英文单词（长度 >= 2）
        english_words = re.findall(r"[A-Za-z]{2,}", text)
        tokens.extend([w.lower() for w in english_words])
        # 中文字符
        chinese_chars = re.findall(r"[\u4e00-\u9fff]", text)
        tokens.extend(chinese_chars)
        # 中文双字组合（捕获常见词组）
        for i in range(len(chinese_chars) - 1):
            tokens.append(chinese_chars[i] + chinese_chars[i + 1])
        # 中文三字组合（捕获更多词组）
        for i in range(len(chinese_chars) - 2):
            tokens.append(
                chinese_chars[i] + chinese_chars[i + 1] + chinese_chars[i + 2]
            )
        return tokens


__all__ = ["CompetitorAnalyzer"]
