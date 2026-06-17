"""视频 pipeline 单元测试。

覆盖：
- test_video_script: mock LLM，测试 generate_script 返回分镜结构
- test_mood_classifier: mock LLM，测试 classify
- test_bgm_selection: 测试 get_bgm 返回配乐
- test_subtitle_generator: 测试 generate_srt 格式

使用 pytest + pytest-asyncio。
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.agents.content_mood_classifier import ContentMoodClassifier
from app.agents.subtitle_generator import SubtitleGenerator
from app.agents.video_pipeline import VideoPipeline


# ----------------------------------------------------------------------
# 辅助：构造 mock LLM router
# ----------------------------------------------------------------------
def _build_mock_llm_router(response: str) -> Any:
    """构造 mock LLM router，ainvoke 返回固定响应。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(return_value=response)
    return router


# ----------------------------------------------------------------------
# VideoPipeline.generate_script
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_video_script_returns_scene_structure_with_llm() -> None:
    """mock LLM 返回 JSON，测试 generate_script 返回分镜结构。"""
    llm_response = json.dumps(
        {
            "script": "今天聊聊美食探店。第一站是隐藏小店。第二站是网红店。记得点赞关注！",
            "scenes": [
                {
                    "scene_num": 1,
                    "visual": "开场钩子：博主站在街头",
                    "voiceover": "今天聊聊美食探店",
                    "duration": 5.0,
                },
                {
                    "scene_num": 2,
                    "visual": "隐藏小店画面",
                    "voiceover": "第一站是隐藏小店",
                    "duration": 20.0,
                },
                {
                    "scene_num": 3,
                    "visual": "网红店画面",
                    "voiceover": "第二站是网红店",
                    "duration": 20.0,
                },
                {
                    "scene_num": 4,
                    "visual": "结尾 CTA",
                    "voiceover": "记得点赞关注！",
                    "duration": 5.0,
                },
            ],
            "total_duration": 50.0,
        },
        ensure_ascii=False,
    )
    router = _build_mock_llm_router(llm_response)
    pipeline = VideoPipeline()

    topic = {
        "title": "城市美食探店",
        "summary": "探索隐藏的本地美食",
        "keywords": ["美食", "探店"],
        "angle": "本地人推荐",
    }
    style_profile = {"tone": "亲切活泼"}

    result = await pipeline.generate_script(
        topic=topic, style_profile=style_profile, platform="douyin", llm_router=router
    )

    assert "script" in result
    assert "scenes" in result
    assert "total_duration" in result
    assert isinstance(result["scenes"], list)
    assert len(result["scenes"]) == 4
    # 验证场景结构
    for scene in result["scenes"]:
        assert "scene_num" in scene
        assert "visual" in scene
        assert "voiceover" in scene
        assert "duration" in scene
    assert result["scenes"][0]["scene_num"] == 1
    assert result["total_duration"] == 50.0
    router.ainvoke.assert_called_once()


@pytest.mark.asyncio
async def test_video_script_llm_wrapped_in_code_block() -> None:
    """LLM 返回 ```json ... ``` 包裹时应正确解析。"""
    llm_response = (
        "```json\n"
        + json.dumps(
            {
                "script": "测试脚本",
                "scenes": [
                    {
                        "scene_num": 1,
                        "visual": "画面",
                        "voiceover": "旁白",
                        "duration": 5.0,
                    }
                ],
                "total_duration": 5.0,
            },
            ensure_ascii=False,
        )
        + "\n```"
    )
    router = _build_mock_llm_router(llm_response)
    pipeline = VideoPipeline()

    result = await pipeline.generate_script(
        topic={"title": "测试"},
        style_profile={},
        platform="bilibili",
        llm_router=router,
    )
    assert len(result["scenes"]) == 1
    assert result["scenes"][0]["voiceover"] == "旁白"


@pytest.mark.asyncio
async def test_video_script_falls_back_to_template_without_llm() -> None:
    """llm_router 为 None 时应使用模板降级生成。"""
    pipeline = VideoPipeline()
    topic = {"title": "美食探店", "summary": "探索美食"}
    result = await pipeline.generate_script(
        topic=topic, style_profile={"tone": "亲切"}, platform="douyin", llm_router=None
    )
    assert len(result["scenes"]) >= 3  # 至少开场 + 主体 + CTA
    assert result["total_duration"] > 0
    # 模板脚本应包含选题标题
    script_text = result["script"]
    assert "美食探店" in script_text or "美食探店" in str(result["scenes"])


@pytest.mark.asyncio
async def test_video_script_llm_failure_degrades_to_template() -> None:
    """LLM 调用失败时应降级为模板生成。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(side_effect=RuntimeError("LLM down"))
    pipeline = VideoPipeline()

    result = await pipeline.generate_script(
        topic={"title": "测试"},
        style_profile={},
        platform="douyin",
        llm_router=router,
    )
    # 降级后仍应返回有效结构
    assert "scenes" in result
    assert len(result["scenes"]) > 0
    assert "total_duration" in result


@pytest.mark.asyncio
async def test_video_script_invalid_json_degrades_to_template() -> None:
    """LLM 返回非 JSON 时应降级为模板生成。"""
    router = _build_mock_llm_router("这不是 JSON")
    pipeline = VideoPipeline()

    result = await pipeline.generate_script(
        topic={"title": "测试"},
        style_profile={},
        platform="douyin",
        llm_router=router,
    )
    assert "scenes" in result
    assert len(result["scenes"]) > 0


def test_video_pipeline_platform_duration_config() -> None:
    """PLATFORM_DURATION 应包含主要视频平台。"""
    expected = {"douyin", "bilibili", "xiaohongshu", "shipinhao"}
    assert expected.issubset(set(VideoPipeline.PLATFORM_DURATION.keys()))
    for platform, duration in VideoPipeline.PLATFORM_DURATION.items():
        assert duration > 0


# ----------------------------------------------------------------------
# VideoPipeline.generate_subtitle
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_video_pipeline_generate_subtitle_returns_srt() -> None:
    """generate_subtitle 应返回 SRT 格式字符串。"""
    pipeline = VideoPipeline()
    script = "今天聊聊美食探店。第一站是隐藏小店。记得点赞关注！"
    srt = await pipeline.generate_subtitle(script, llm_router=None)
    assert isinstance(srt, str)
    # SRT 应包含时间戳格式
    assert "-->" in srt
    # 应包含脚本内容
    assert "美食探店" in srt or "隐藏小店" in srt


@pytest.mark.asyncio
async def test_video_pipeline_generate_subtitle_empty_script() -> None:
    """空脚本应返回空字符串。"""
    pipeline = VideoPipeline()
    srt = await pipeline.generate_subtitle("", llm_router=None)
    assert srt == ""


# ----------------------------------------------------------------------
# VideoPipeline.select_bgm
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_bgm_selection_returns_first_bgm() -> None:
    """select_bgm 应返回该情绪对应的第一个配乐。"""
    pipeline = VideoPipeline()
    bgm = await pipeline.select_bgm("energetic")
    assert isinstance(bgm, str)
    assert bgm.endswith(".mp3")
    # energetic 对应的第一个配乐
    assert bgm == "upbeat_pop.mp3"


@pytest.mark.asyncio
async def test_bgm_selection_unknown_mood_returns_default() -> None:
    """未知情绪应返回默认配乐。"""
    pipeline = VideoPipeline()
    bgm = await pipeline.select_bgm("unknown_mood")
    assert isinstance(bgm, str)
    assert bgm.endswith(".mp3")


# ----------------------------------------------------------------------
# ContentMoodClassifier
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_mood_classifier_classify_with_llm() -> None:
    """mock LLM 返回情绪标签，测试 classify。"""
    router = _build_mock_llm_router("energetic")
    classifier = ContentMoodClassifier()
    mood = await classifier.classify("今天分享一个超燃的健身视频！", llm_router=router)
    assert mood == "energetic"
    router.ainvoke.assert_called_once()


@pytest.mark.asyncio
async def test_mood_classifier_classify_llm_unknown_label_falls_back() -> None:
    """LLM 返回未知标签时应降级为关键词匹配。"""
    router = _build_mock_llm_router("unknown_mood_label")
    classifier = ContentMoodClassifier()
    mood = await classifier.classify("这是一个超燃的健身视频", llm_router=router)
    # 关键词匹配应命中 energetic
    assert mood == "energetic"


@pytest.mark.asyncio
async def test_mood_classifier_classify_no_llm_uses_keywords() -> None:
    """llm_router 为 None 时应使用关键词匹配。"""
    classifier = ContentMoodClassifier()
    mood = await classifier.classify("这是一个超燃的健身视频，热血沸腾！", llm_router=None)
    assert mood == "energetic"


@pytest.mark.asyncio
async def test_mood_classifier_classify_empty_content() -> None:
    """空内容应返回默认情绪。"""
    classifier = ContentMoodClassifier()
    mood = await classifier.classify("", llm_router=None)
    assert mood == classifier.DEFAULT_MOOD


@pytest.mark.asyncio
async def test_mood_classifier_llm_failure_degrades() -> None:
    """LLM 调用失败时应降级为关键词匹配。"""
    router = MagicMock()
    router.ainvoke = AsyncMock(side_effect=RuntimeError("LLM down"))
    classifier = ContentMoodClassifier()
    mood = await classifier.classify("搞笑段子，沙雕日常", llm_router=router)
    assert mood == "humorous"


def test_mood_classifier_moods_complete() -> None:
    """MOODS 应包含 6 种情绪。"""
    assert set(ContentMoodClassifier.MOODS) == {
        "energetic",
        "calm",
        "humorous",
        "serious",
        "warm",
        "inspiring",
    }


def test_mood_classifier_bgm_map_covers_all_moods() -> None:
    """MOOD_BGM_MAP 应覆盖所有情绪。"""
    for mood in ContentMoodClassifier.MOODS:
        assert mood in ContentMoodClassifier.MOOD_BGM_MAP
        assert len(ContentMoodClassifier.MOOD_BGM_MAP[mood]) > 0


# ----------------------------------------------------------------------
# ContentMoodClassifier.get_bgm
# ----------------------------------------------------------------------
def test_get_bgm_returns_list_for_known_mood() -> None:
    """get_bgm 应返回已知情绪的配乐列表。"""
    classifier = ContentMoodClassifier()
    bgm_list = classifier.get_bgm("calm")
    assert isinstance(bgm_list, list)
    assert len(bgm_list) > 0
    assert "ambient_piano.mp3" in bgm_list


def test_get_bgm_returns_default_for_unknown_mood() -> None:
    """未知情绪应返回默认配乐列表。"""
    classifier = ContentMoodClassifier()
    bgm_list = classifier.get_bgm("nonexistent")
    assert isinstance(bgm_list, list)
    assert len(bgm_list) > 0
    # 应等于 DEFAULT_MOOD 对应的配乐
    assert bgm_list == classifier.MOOD_BGM_MAP[classifier.DEFAULT_MOOD]


# ----------------------------------------------------------------------
# SubtitleGenerator
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_subtitle_generator_generate_srt_format() -> None:
    """generate_srt 应返回合法 SRT 格式。"""
    gen = SubtitleGenerator()
    script = "第一句话。第二句话。第三句话。"
    durations = [3.0, 3.0, 3.0]
    srt = await gen.generate_srt(script, durations)

    assert isinstance(srt, str)
    # SRT 应包含序号、时间戳与文本
    assert "1\n" in srt
    assert "-->" in srt
    assert "00:00:00,000" in srt  # 起始时间戳
    # 应包含脚本内容
    assert "第一句话" in srt


@pytest.mark.asyncio
async def test_subtitle_generator_generate_srt_empty_script() -> None:
    """空脚本应返回空字符串。"""
    gen = SubtitleGenerator()
    srt = await gen.generate_srt("", [3.0])
    assert srt == ""


@pytest.mark.asyncio
async def test_subtitle_generator_generate_srt_no_durations() -> None:
    """未提供时长时应按句均分总时长。"""
    gen = SubtitleGenerator()
    script = "第一句。第二句。"
    srt = await gen.generate_srt(script, [])
    assert "-->" in srt
    assert "第一句" in srt
    assert "第二句" in srt


def test_subtitle_generator_format_timestamp() -> None:
    """_format_timestamp 应输出 HH:MM:SS,mmm 格式。"""
    gen = SubtitleGenerator()
    assert gen._format_timestamp(0.0) == "00:00:00,000"
    assert gen._format_timestamp(1.5) == "00:00:01,500"
    assert gen._format_timestamp(65.0) == "00:01:05,000"
    assert gen._format_timestamp(3661.5) == "01:01:01,500"
    # 负数应归零
    assert gen._format_timestamp(-5.0) == "00:00:00,000"


@pytest.mark.asyncio
async def test_subtitle_generator_generate_from_audio_without_whisper() -> None:
    """whisper 不可用时应降级返回占位 SRT。"""
    gen = SubtitleGenerator()
    # 直接调用 generate_from_audio，whisper 不可用时应返回占位
    srt = await gen.generate_from_audio("/tmp/test.wav")
    assert isinstance(srt, str)
    assert "字幕待生成" in srt or "-->" in srt


# ----------------------------------------------------------------------
# VideoPipeline 集成
# ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_video_pipeline_full_flow_without_llm() -> None:
    """无 LLM 时 pipeline 各方法应能降级完成全流程。"""
    pipeline = VideoPipeline()
    topic = {"title": "美食探店", "summary": "探索美食", "keywords": ["美食"]}
    style_profile = {"tone": "亲切活泼"}

    # 1. 生成脚本
    script_result = await pipeline.generate_script(
        topic=topic, style_profile=style_profile, platform="douyin", llm_router=None
    )
    assert "scenes" in script_result
    assert len(script_result["scenes"]) > 0

    # 2. 生成字幕
    srt = await pipeline.generate_subtitle(script_result["script"], llm_router=None)
    assert isinstance(srt, str)

    # 3. 选择 BGM（使用模板脚本中可能出现的情绪）
    bgm = await pipeline.select_bgm("warm")
    assert bgm.endswith(".mp3")
