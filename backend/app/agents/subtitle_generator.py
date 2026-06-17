"""字幕生成器。

根据脚本与场景时长生成 SRT 格式字幕；可选使用 Whisper 从音频生成字幕。
whisper 不可用时优雅降级。
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

# 尝试导入 whisper，失败时优雅降级
try:
    import whisper  # type: ignore[import-not-found]

    _WHISPER_AVAILABLE = True
except ImportError:  # pragma: no cover - 依赖可选
    _WHISPER_AVAILABLE = False


class SubtitleGenerator:
    """字幕生成器。

    支持两种模式：
    1. 基于脚本 + 场景时长，按句切分生成 SRT
    2. 基于音频文件，使用 Whisper 转录（whisper 不可用时降级返回占位 SRT）
    """

    # 每条字幕最大字符数（超过则切分）
    MAX_CHARS_PER_LINE: int = 30

    # 每条字幕最小时长（秒）
    MIN_DURATION_PER_LINE: float = 1.5

    def __init__(self, whisper_model: Optional[Any] = None) -> None:
        """初始化字幕生成器。

        Args:
            whisper_model: 已加载的 Whisper 模型实例。None 时按需加载。
        """
        self._whisper_model = whisper_model

    async def generate_srt(
        self,
        script: str,
        scene_durations: list[float],
    ) -> str:
        """根据脚本与场景时长生成 SRT 格式字幕。

        Args:
            script: 视频脚本文本。
            scene_durations: 每个场景的时长（秒）列表。

        Returns:
            SRT 格式字符串。
        """
        if not script:
            return ""

        # 将脚本按句切分（中英文标点）
        sentences = self._split_sentences(script)
        if not sentences:
            return ""

        # 将句子分配到各场景（按场景时长加权分配）
        durations = list(scene_durations) if scene_durations else []
        total_duration = sum(durations) if durations else float(len(sentences)) * 3.0

        # 若未提供时长，按句子数均分总时长
        if not durations:
            durations = [total_duration / max(len(sentences), 1)] * len(sentences)

        # 按场景时长比例分配句子数
        sentence_groups = self._distribute_sentences(sentences, durations)

        entries: list[str] = []
        index = 1
        current_time = 0.0
        for group_idx, group in enumerate(sentence_groups):
            scene_duration = (
                durations[group_idx]
                if group_idx < len(durations)
                else 3.0
            )
            if not group:
                current_time += scene_duration
                continue
            # 将场景时长均分给该场景内的句子
            per_sentence = max(
                scene_duration / len(group), self.MIN_DURATION_PER_LINE
            )
            for sentence in group:
                start = current_time
                end = current_time + per_sentence
                entries.append(
                    f"{index}\n"
                    f"{self._format_timestamp(start)} --> {self._format_timestamp(end)}\n"
                    f"{sentence}\n"
                )
                index += 1
                current_time = end

        return "\n".join(entries)

    async def generate_from_audio(self, audio_path: str) -> str:
        """使用 Whisper 从音频生成字幕。

        Args:
            audio_path: 音频文件路径。

        Returns:
            SRT 格式字符串。whisper 不可用时降级返回占位 SRT。
        """
        if not _WHISPER_AVAILABLE:
            logger.warning("whisper 不可用，generate_from_audio 降级返回占位 SRT")
            return self._placeholder_srt(audio_path)

        try:
            model = self._get_whisper_model()
            result = model.transcribe(audio_path)
            return self._whisper_result_to_srt(result)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Whisper 转录失败，降级返回占位 SRT: %s", exc)
            return self._placeholder_srt(audio_path)

    def _format_timestamp(self, seconds: float) -> str:
        """将秒数格式化为 SRT 时间戳（HH:MM:SS,mmm）。"""
        if seconds < 0:
            seconds = 0.0
        total_ms = int(round(seconds * 1000))
        hours = total_ms // 3_600_000
        minutes = (total_ms % 3_600_000) // 60_000
        secs = (total_ms % 60_000) // 1_000
        ms = total_ms % 1_000
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _split_sentences(self, text: str) -> list[str]:
        """按中英文标点切分句子。"""
        # 按句号、问号、感叹号、换行切分
        parts = re.split(r"[。！？!?\n]+", text)
        sentences: list[str] = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            # 长句进一步按逗号切分
            if len(part) > self.MAX_CHARS_PER_LINE:
                sub_parts = re.split(r"[，,；;]+", part)
                for sub in sub_parts:
                    sub = sub.strip()
                    if sub:
                        sentences.append(sub)
            else:
                sentences.append(part)
        return sentences

    def _distribute_sentences(
        self,
        sentences: list[str],
        durations: list[float],
    ) -> list[list[str]]:
        """按场景时长比例分配句子。

        Args:
            sentences: 句子列表。
            durations: 场景时长列表。

        Returns:
            每个场景对应的句子列表。
        """
        total_duration = sum(durations) if durations else 1.0
        total_sentences = len(sentences)
        if total_sentences == 0 or not durations:
            return [[] for _ in durations]

        groups: list[list[str]] = []
        sent_idx = 0
        for dur in durations:
            # 按时长比例分配句子数（至少 1 句）
            ratio = dur / total_duration if total_duration > 0 else 0.0
            count = max(1, int(round(ratio * total_sentences)))
            # 最后一个场景吃掉剩余所有句子
            if len(groups) == len(durations) - 1:
                count = total_sentences - sent_idx
            count = max(0, min(count, total_sentences - sent_idx))
            groups.append(sentences[sent_idx : sent_idx + count])
            sent_idx += count

        # 若仍有剩余句子，追加到最后一个场景
        if sent_idx < total_sentences and groups:
            groups[-1].extend(sentences[sent_idx:])

        return groups

    def _get_whisper_model(self) -> Any:
        """获取 whisper 模型（懒加载）。"""
        if self._whisper_model is None:
            self._whisper_model = whisper.load_model("base")
        return self._whisper_model

    def _whisper_result_to_srt(self, result: dict) -> str:
        """将 whisper 转录结果转为 SRT。"""
        segments = result.get("segments", []) if isinstance(result, dict) else []
        if not segments:
            return ""
        entries: list[str] = []
        for idx, seg in enumerate(segments, start=1):
            start = float(seg.get("start", 0.0))
            end = float(seg.get("end", start + 1.0))
            text = str(seg.get("text", "")).strip()
            if not text:
                continue
            entries.append(
                f"{idx}\n"
                f"{self._format_timestamp(start)} --> {self._format_timestamp(end)}\n"
                f"{text}\n"
            )
        return "\n".join(entries)

    def _placeholder_srt(self, audio_path: str) -> str:
        """生成占位 SRT（whisper 不可用时使用）。"""
        return (
            "1\n"
            "00:00:00,000 --> 00:00:03,000\n"
            f"[字幕待生成：{audio_path}]\n"
        )


__all__ = ["SubtitleGenerator"]
