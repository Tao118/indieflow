"""脚本分镜模板。

按内容类型（教程/测评/vlog/盘点）定义分镜结构，并提供模板填充能力。
选题 Agent 在生成选题清单后，根据每个选题的类型调用对应模板生成分镜草稿。
"""
from __future__ import annotations

from typing import Any

# 支持的内容类型
SUPPORTED_TYPES = ("教程", "测评", "vlog", "盘点")

# 分镜模板：按类型定义分镜结构。
# 每个模板包含：
#   - type: 类型名称
#   - description: 类型描述
#   - scenes: 分镜列表，每个分镜包含 name、duration、purpose、placeholder
SCRIPT_TEMPLATES: dict[str, dict[str, Any]] = {
    "教程": {
        "type": "教程",
        "description": "教学类内容：清晰步骤、解决问题、成果展示",
        "scenes": [
            {
                "name": "开场钩子",
                "duration": "3s",
                "purpose": "用痛点或反差抓住注意力",
                "placeholder": "{title}",
            },
            {
                "name": "问题陈述",
                "duration": "5s",
                "purpose": "明确本期能解决的问题与目标受众",
                "placeholder": "今天解决：{title}",
            },
            {
                "name": "步骤1",
                "duration": "15s",
                "purpose": "拆解第一步，配字幕与画面",
                "placeholder": "第一步：{angle_suggestion} - 环节1",
            },
            {
                "name": "步骤2",
                "duration": "15s",
                "purpose": "拆解第二步，强调关键点",
                "placeholder": "第二步：{angle_suggestion} - 环节2",
            },
            {
                "name": "步骤3",
                "duration": "15s",
                "purpose": "拆解第三步，给出避坑提示",
                "placeholder": "第三步：{angle_suggestion} - 环节3",
            },
            {
                "name": "成果展示",
                "duration": "10s",
                "purpose": "展示最终效果，前后对比",
                "placeholder": "效果对比：{title}",
            },
            {
                "name": "CTA",
                "duration": "5s",
                "purpose": "引导关注、收藏、评论",
                "placeholder": "点赞收藏，下期更新不迷路",
            },
        ],
    },
    "测评": {
        "type": "测评",
        "description": "产品测评类内容：多维度评测、客观评分、购买建议",
        "scenes": [
            {
                "name": "开场",
                "duration": "5s",
                "purpose": "抛出测评对象与本期看点",
                "placeholder": "今天测评：{title}",
            },
            {
                "name": "产品介绍",
                "duration": "10s",
                "purpose": "基本参数、价格、定位",
                "placeholder": "产品简介：{title}",
            },
            {
                "name": "维度1评测",
                "duration": "15s",
                "purpose": "第一维度（如外观/性能）评测",
                "placeholder": "维度1：{angle_suggestion}",
            },
            {
                "name": "维度2评测",
                "duration": "15s",
                "purpose": "第二维度（如体验/续航）评测",
                "placeholder": "维度2：{angle_suggestion}",
            },
            {
                "name": "维度3评测",
                "duration": "15s",
                "purpose": "第三维度（如性价比/对比）评测",
                "placeholder": "维度3：{angle_suggestion}",
            },
            {
                "name": "总结评分",
                "duration": "10s",
                "purpose": "综合打分与优缺点总结",
                "placeholder": "综合评分：见视频",
            },
            {
                "name": "购买建议",
                "duration": "5s",
                "purpose": "适合人群与购买建议",
                "placeholder": "适合谁买？{angle_suggestion}",
            },
        ],
    },
    "vlog": {
        "type": "vlog",
        "description": "生活记录类内容：场景串联、真实感、情绪共鸣",
        "scenes": [
            {
                "name": "场景引入",
                "duration": "5s",
                "purpose": "交代时间地点与本期主题",
                "placeholder": "{title}",
            },
            {
                "name": "晨间",
                "duration": "20s",
                "purpose": "晨间日常与心情",
                "placeholder": "晨间：{angle_suggestion}",
            },
            {
                "name": "午间活动",
                "duration": "20s",
                "purpose": "主要活动与事件",
                "placeholder": "午间：{angle_suggestion}",
            },
            {
                "name": "晚间反思",
                "duration": "15s",
                "purpose": "总结感受与收获",
                "placeholder": "晚间反思：{title}",
            },
            {
                "name": "下期预告",
                "duration": "5s",
                "purpose": "预告下期内容并引导关注",
                "placeholder": "下期见，记得关注",
            },
        ],
    },
    "盘点": {
        "type": "盘点",
        "description": "榜单盘点类内容：排名递进、信息密度高、悬念",
        "scenes": [
            {
                "name": "开场",
                "duration": "5s",
                "purpose": "抛出盘点主题与评选标准",
                "placeholder": "今天盘点：{title}",
            },
            {
                "name": "第5名",
                "duration": "15s",
                "purpose": "第5名介绍与点评",
                "placeholder": "第5名：{angle_suggestion}",
            },
            {
                "name": "第4名",
                "duration": "15s",
                "purpose": "第4名介绍与点评",
                "placeholder": "第4名：{angle_suggestion}",
            },
            {
                "name": "第3名",
                "duration": "15s",
                "purpose": "第3名介绍与点评",
                "placeholder": "第3名：{angle_suggestion}",
            },
            {
                "name": "第2名",
                "duration": "15s",
                "purpose": "第2名介绍与点评",
                "placeholder": "第2名：{angle_suggestion}",
            },
            {
                "name": "第1名",
                "duration": "20s",
                "purpose": "第1名揭晓与重点解读",
                "placeholder": "第1名：{angle_suggestion}",
            },
            {
                "name": "总结",
                "duration": "10s",
                "purpose": "整体总结与互动引导",
                "placeholder": "你心中第1名是谁？评论区见",
            },
        ],
    },
}


def get_template(topic_type: str) -> dict[str, Any]:
    """获取指定类型的分镜模板。

    Args:
        topic_type: 内容类型（教程/测评/vlog/盘点）。

    Returns:
        该类型的模板字典。若类型不存在，返回教程模板作为默认降级。
    """
    if topic_type in SCRIPT_TEMPLATES:
        # 返回深拷贝避免外部修改污染全局模板
        import copy

        return copy.deepcopy(SCRIPT_TEMPLATES[topic_type])
    # 降级：返回教程模板
    import copy

    return copy.deepcopy(SCRIPT_TEMPLATES["教程"])


def fill_template(template: dict[str, Any], topic: dict[str, Any]) -> dict[str, Any]:
    """用选题信息填充模板，生成分镜草稿。

    将 template 中每个 scene 的 placeholder 用 topic 字段替换，
    生成具体的分镜脚本。

    Args:
        template: 由 get_template 返回的模板字典。
        topic: 选题字典，包含 title、type、angle_suggestion 等字段。

    Returns:
        填充后的分镜字典，包含 type、description、scenes（每个 scene 含
        name、duration、purpose、content）。
    """
    title = str(topic.get("title", ""))
    angle = str(topic.get("angle_suggestion", ""))
    topic_type = str(topic.get("type", template.get("type", "")))

    filled_scenes: list[dict[str, Any]] = []
    for scene in template.get("scenes", []):
        placeholder = scene.get("placeholder", "")
        # 用 topic 字段替换占位符
        content = placeholder.format(
            title=title,
            angle_suggestion=angle,
            type=topic_type,
        )
        filled_scenes.append(
            {
                "name": scene.get("name", ""),
                "duration": scene.get("duration", ""),
                "purpose": scene.get("purpose", ""),
                "content": content,
            }
        )

    return {
        "type": topic_type,
        "description": template.get("description", ""),
        "scenes": filled_scenes,
    }


__all__ = ["SCRIPT_TEMPLATES", "SUPPORTED_TYPES", "get_template", "fill_template"]
