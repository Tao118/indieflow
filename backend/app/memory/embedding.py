"""Embedding 服务。

实现 EmbeddingService：文本向量化与风格特征抽取。
降级链：OpenAI text-embedding-3-small -> 本地 sentence-transformers -> 哈希伪向量。
"""
import hashlib
import logging
import re
from collections import Counter
from typing import Any, Optional

logger = logging.getLogger(__name__)

# OpenAI text-embedding-3-small 维度
EMBEDDING_DIM = 1536

# Emoji 正则（覆盖常见 Unicode emoji 范围）
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # 表情符号
    "\U0001F300-\U0001F5FF"  # 符号与象形文字
    "\U0001F680-\U0001F6FF"  # 交通与地图符号
    "\U0001F1E0-\U0001F1FF"  # 旗帜
    "\U00002700-\U000027BF"  # Dingbats
    "\U0001F900-\U0001F9FF"  # 补充符号与象形文字
    "\U00002600-\U000026FF"  # 杂项符号
    "]+",
    flags=re.UNICODE,
)

# 中英文标点（用于切句）
_SENTENCE_SPLIT = re.compile(r"[。！？!?；;\n]+")


class EmbeddingService:
    """文本向量化服务。

    降级链：
    1. OpenAI text-embedding-3-small（1536 维，需 API Key）
    2. 本地 sentence-transformers（若已安装）
    3. 哈希伪向量（开发环境占位，长度 1536）
    """

    DIMENSION: int = EMBEDDING_DIM

    def __init__(self, llm_router: Optional[Any] = None) -> None:
        """初始化 Embedding 服务。

        Args:
            llm_router: LLM 路由器，用于获取 API Key 与提供商信息。
                        可为 None（开发环境使用降级模式）。
        """
        self.llm_router = llm_router
        self._openai_client: Any = None
        self._local_model: Any = None
        self._init_openai_client()

    def _init_openai_client(self) -> None:
        """惰性初始化 OpenAI 客户端。"""
        api_key: Optional[str] = None
        if self.llm_router is not None:
            try:
                api_key = self.llm_router.get_api_key() or None
            except Exception as exc:  # noqa: BLE001
                logger.debug("llm_router.get_api_key 失败: %s", exc)
                api_key = None
        if not api_key:
            return
        try:
            from openai import OpenAI  # type: ignore[import-not-found]

            self._openai_client = OpenAI(api_key=api_key)
            logger.info("EmbeddingService 已初始化 OpenAI 客户端")
        except Exception as exc:  # noqa: BLE001
            self._openai_client = None
            logger.debug("OpenAI 客户端初始化失败，将尝试降级: %s", exc)

    def _get_local_model(self) -> Any:
        """惰性加载本地 sentence-transformers 模型。"""
        if self._local_model is not None:
            return self._local_model
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

            # 使用多语言小模型，可处理中文
            self._local_model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
            logger.info("EmbeddingService 已加载本地 sentence-transformers 模型")
        except Exception as exc:  # noqa: BLE001
            self._local_model = None
            logger.debug("sentence-transformers 不可用: %s", exc)
        return self._local_model

    async def embed_text(self, text: str) -> list[float]:
        """将文本转换为向量。

        降级链：OpenAI -> 本地 sentence-transformers -> 哈希伪向量。

        Args:
            text: 输入文本。

        Returns:
            长度为 1536 的浮点列表。
        """
        # 1. OpenAI
        if self._openai_client is not None:
            try:
                response = self._openai_client.embeddings.create(
                    model="text-embedding-3-small",
                    input=text,
                )
                vec = response.data[0].embedding
                # text-embedding-3-small 原生 1536 维
                if len(vec) != self.DIMENSION:
                    vec = self._adjust_dim(vec, self.DIMENSION)
                return [float(x) for x in vec]
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenAI embed_text 失败，降级: %s", exc)

        # 2. 本地 sentence-transformers
        local_model = self._get_local_model()
        if local_model is not None:
            try:
                vec = local_model.encode(text, normalize_embeddings=True).tolist()
                return [float(x) for x in self._adjust_dim(vec, self.DIMENSION)]
            except Exception as exc:  # noqa: BLE001
                logger.warning("本地模型 embed_text 失败，降级: %s", exc)

        # 3. 哈希伪向量
        return self._hash_pseudo_vector(text)

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量向量化。

        Args:
            texts: 输入文本列表。

        Returns:
            向量列表，与输入等长。
        """
        if not texts:
            return []

        # 优先尝试 OpenAI 批量接口
        if self._openai_client is not None:
            try:
                response = self._openai_client.embeddings.create(
                    model="text-embedding-3-small",
                    input=texts,
                )
                # 按 index 排序保证顺序
                sorted_data = sorted(response.data, key=lambda d: d.index)
                return [
                    [float(x) for x in self._adjust_dim(d.embedding, self.DIMENSION)]
                    for d in sorted_data
                ]
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenAI embed_batch 失败，降级到逐条: %s", exc)

        # 降级：逐条调用
        return [await self.embed_text(t) for t in texts]

    def extract_style_features(self, text: str) -> dict:
        """抽取文本风格特征，用于 StyleProfile。

        特征：
        - avg_sentence_length: 句长均值（字符数）
        - top_words: 高频词 top10（按字符切分中英文混合文本）
        - emojis: emoji 列表
        - paragraph_count: 段落数
        - avg_paragraph_length: 平均段落长度（字符数）

        Args:
            text: 输入文本。

        Returns:
            风格特征字典。
        """
        if not text:
            return {
                "avg_sentence_length": 0.0,
                "top_words": [],
                "emojis": [],
                "paragraph_count": 0,
                "avg_paragraph_length": 0.0,
            }

        # 段落：按连续空行切分
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        paragraph_count = max(len(paragraphs), 1)
        total_chars = sum(len(p) for p in paragraphs)
        avg_paragraph_length = total_chars / paragraph_count

        # 句子：按中英文标点切分
        sentences = [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]
        if sentences:
            avg_sentence_length = sum(len(s) for s in sentences) / len(sentences)
        else:
            avg_sentence_length = float(len(text))

        # 高频词：使用简单的字符 n-gram（中文 1-2 字 + 英文单词）
        words = self._tokenize(text)
        counter = Counter(words)
        top_words = [w for w, _ in counter.most_common(10)]

        # emoji 列表
        emojis = _EMOJI_PATTERN.findall(text)

        return {
            "avg_sentence_length": round(avg_sentence_length, 2),
            "top_words": top_words,
            "emojis": emojis,
            "paragraph_count": paragraph_count,
            "avg_paragraph_length": round(avg_paragraph_length, 2),
        }

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """简易分词：英文按单词、中文按单字 + 双字组合。"""
        tokens: list[str] = []
        # 英文单词
        english_words = re.findall(r"[A-Za-z]+", text)
        tokens.extend([w.lower() for w in english_words if len(w) >= 2])
        # 中文字符
        chinese_chars = re.findall(r"[\u4e00-\u9fff]", text)
        tokens.extend(chinese_chars)
        # 中文双字组合
        for i in range(len(chinese_chars) - 1):
            tokens.append(chinese_chars[i] + chinese_chars[i + 1])
        return tokens

    @staticmethod
    def _adjust_dim(vec: list[float], target_dim: int) -> list[float]:
        """调整向量维度到目标维度（截断或补零）。"""
        if len(vec) == target_dim:
            return vec
        if len(vec) > target_dim:
            return vec[:target_dim]
        return vec + [0.0] * (target_dim - len(vec))

    @staticmethod
    def _hash_pseudo_vector(text: str) -> list[float]:
        """基于哈希生成伪向量（开发环境占位）。

        使用 sha256 重复哈希填充 1536 维，归一化到 [-1, 1]。
        """
        vec: list[float] = []
        seed = text.encode("utf-8")
        while len(vec) < EMBEDDING_DIM:
            digest = hashlib.sha256(seed).digest()
            # 32 字节 -> 32 个 float
            for byte in digest:
                vec.append((byte - 128) / 128.0)
            seed = digest
        return vec[:EMBEDDING_DIM]


# 全局单例：未注入 llm_router 时使用降级模式
embedding_service = EmbeddingService()
