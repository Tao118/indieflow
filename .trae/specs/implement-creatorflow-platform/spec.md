# CreatorFlow 多智能体平台实现 Spec

## Why
CreatorFlow 落地页已就绪，但产品本质是一个多智能体编排系统而非写作工具。需要从 0 搭建后端平台，将"六大环节自动运转"从营销话术变为可运行系统，让博主从"操作者"变为"决策者"。

## What Changes
- 新增后端服务：FastAPI 工作流编排引擎（Orchestrator）+ 6 个专业 Agent
- 新增前端应用：Next.js 14 博主审核/配置界面（Web + 移动端）
- 新增共享记忆层：风格记忆（Milvus 向量库）+ 数据/粉丝/商业记忆（PostgreSQL + Redis）
- 新增平台集成层：统一 API 网关，对接抖音/小红书/B站/公众号/微博/视频号，API+RPA+手动三通道降级
- 新增数据管道：定时采集 / 清洗 / ETL
- 新增 Agent 框架：LangGraph 有状态多步工作流，含人工审批节点
- 新增大模型集成：Claude API（主）+ 各平台官方 AI（辅）
- 新增异步任务：Redis + Celery 处理数据采集、定时发布
- 新增部署方案：Docker + K8s 微服务化
- **BREAKING**：从静态落地页升级为全栈应用，需引入完整后端基础设施

## Impact
- Affected specs: 落地页（index.html）保持不变，新增独立平台代码库
- Affected code:
  - 新增 `backend/`：FastAPI + LangGraph + Celery
  - 新增 `frontend/`：Next.js 14 + TypeScript
  - 新增 `platforms/`：6 大平台 API/RPA 适配器
  - 新增 `memory/`：向量库 + 关系库 schema
  - 新增 `infra/`：Docker / K8s 编排

## ADDED Requirements

### Requirement: 工作流编排引擎
系统 SHALL 提供一个 Orchestrator 引擎，按"选题→创作→分发→互动→变现→复盘"顺序调度 6 个 Agent，在每个 Agent 完成后进入对应人工审批节点，博主确认后流转下一环节。

#### Scenario: 正常流转
- **WHEN** 选题 Agent 生成选题清单
- **THEN** 任务进入"博主确认选题"审批节点
- **AND** 博主确认后任务自动流转至创作 Agent

#### Scenario: 审批拒绝
- **WHEN** 博主在创作审核节点拒绝内容
- **THEN** 任务回退至创作 Agent 并附带博主修改意见
- **AND** Agent 基于意见重新生成

### Requirement: 选题 Agent
系统 SHALL 提供选题 Agent，输入博主账号定位、历史爆款特征、竞品数据、平台 trending，输出每日选题清单（含热度/竞争度/角度建议/脚本框架），博主确认后进入创作阶段。

#### Scenario: 选题生成
- **WHEN** 每日定时触发或博主手动触发
- **THEN** Agent 采集 6 平台热搜 + 竞品内容 + 评论区高频词
- **AND** LLM 语义聚合趋势，基于历史爆款特征生成选题 + 推理链
- **AND** 按类型（教程/测评/vlog/盘点）调用模板生成分镜草稿

### Requirement: 创作 Agent
系统 SHALL 提供创作 Agent，输入确认的选题、博主风格 Profile、目标平台列表，输出各平台适配版本文案/脚本初稿，博主审核微调后确认。

#### Scenario: 风格化创作
- **WHEN** 选题确认后
- **THEN** Agent 抽取博主历史内容特征向量（句长/高频词/emoji/段落结构）生成风格 Profile
- **AND** RAG 检索 Top-3 历史内容作为风格参考注入 system prompt
- **AND** 每平台独立 prompt pipeline 生成适配版本
- **AND** 正则 + LLM 双重扫描敏感词

### Requirement: 分发 Agent
系统 SHALL 提供分发 Agent，基于历史数据计算最佳发布时间，通过统一抽象层（createPost / schedulePost / getPostStatus）对接 6 大平台，博主确认发布计划后执行。

#### Scenario: 平台 API 对接
- **WHEN** 博主确认发布计划
- **THEN** Agent 按平台×星期×时段统计互动率给出最佳时间
- **AND** 优先调用官方 API（B站/公众号/微博完善，抖音企业号，小红书/视频号有限）
- **AND** API 受限场景使用 Playwright RPA 模拟
- **AND** 完全无 API 场景提供半自动方案（生成内容 + 截图 OCR 确认）
- **AND** 异步轮询发布状态回执至 dashboard

### Requirement: 互动 Agent
系统 SHALL 提供互动 Agent，对评论/私信进行意图分类（常规提问/商务合作/负面反馈/骚扰/深度互动），常规问题自动回复，商务合作转发博主，铁粉优先互动，负面突增告警。

#### Scenario: 自动回复
- **WHEN** 收到评论"眼影盘哪里能买到"
- **THEN** 轻量分类模型识别为常规提问
- **AND** FAQ 知识库检索 + LLM 生成回复（语义理解非关键词匹配）
- **AND** 自动发布回复

#### Scenario: 商务合作识别
- **WHEN** 评论含合作意向
- **THEN** 提取品牌名、合作类型
- **AND** 自动转发博主微信/邮箱

### Requirement: 变现 Agent
系统 SHALL 提供变现 Agent，基于粉丝画像 × 品牌受众余弦相似度匹配品牌，自动生成 Media Kit PDF，给出报价建议区间，对接电商 API 追踪 GMV 和佣金。

#### Scenario: 品牌匹配
- **WHEN** 博主请求变现建议
- **THEN** Agent 计算粉丝画像与品牌受众的匹配度分数
- **AND** 汇总关键指标生成 Media Kit PDF
- **AND** 基于粉丝量×互动率×品类基准 CPM 给出报价区间

### Requirement: 复盘 Agent
系统 SHALL 提供复盘 Agent，定时拉取各平台数据，监控 1h/3h/24h 互动速率，超历史均值 2σ 标记"正在爆"，LLM 归因分析爆款因子，生成周/月报告并馈入下轮选题 Agent。

#### Scenario: 爆款检测
- **WHEN** 某篇内容 3h 互动速率超历史均值 2σ
- **THEN** Agent 标记"正在爆"并实时通知博主
- **AND** LLM 对比爆款 vs 非爆款的选题/标题/开头/发布时间/配乐给出归因
- **AND** 生成"下周多做 X 少做 Y"建议馈入选题 Agent

### Requirement: 共享记忆层
系统 SHALL 提供四类记忆：风格记忆（Milvus 向量库，存历史内容 embedding）、数据记忆（PostgreSQL，存每篇多维数据）、粉丝记忆（PostgreSQL + Redis，存画像与互动记录）、商业记忆（PostgreSQL，存品牌合作与报价历史）。

#### Scenario: 风格记忆检索
- **WHEN** 创作 Agent 接到新选题
- **THEN** 选题 embedding 检索 Milvus Top-5 最相似历史内容
- **AND** 提取历史风格特征注入创作 prompt
- **AND** 新内容发布后自动追加向量库

### Requirement: 平台集成统一抽象层
系统 SHALL 将所有平台 API 封装为统一接口（createPost / schedulePost / getPostStatus / getComments / replyComment），上游 Agent 不感知平台差异，并按 API 完善度分级（B站/公众号/微博优先，抖音企业号次之，小红书/视频号 RPA 兜底）。

#### Scenario: 统一接口调用
- **WHEN** 分发 Agent 需发布内容至多平台
- **THEN** 调用统一 createPost 接口
- **AND** 抽象层内部路由至对应平台适配器（API 或 RPA）
- **AND** 返回统一格式的发布状态回执

### Requirement: 博主审核界面
系统 SHALL 提供 Web + 移动端审核界面，博主可在每个审批节点查看 Agent 输出、确认/拒绝/微调，并配置规则（发布时间、每日上限、自动回复关键词、报价底线、改稿上限）。

#### Scenario: 内容审核
- **WHEN** 创作 Agent 提交内容初稿
- **THEN** 界面展示各平台适配版本
- **AND** 博主可在线编辑微调
- **AND** 确认后流转至分发 Agent

### Requirement: 异步任务与定时调度
系统 SHALL 使用 Redis + Celery 处理异步任务（数据采集、定时发布、评论轮询），支持任务优先级、重试、失败告警。

#### Scenario: 定时发布
- **WHEN** 分发 Agent 计算最佳发布时间
- **THEN** 创建 Celery 定时任务
- **AND** 到点自动调用平台 API 发布
- **AND** 失败时按三通道降级（API→RPA→手动）

### Requirement: LLM 成本转嫁机制
系统 SHALL 支持博主自备 AI API Key（Claude/OpenAI/DeepSeek 等），LLM 费用由博主直接付给 AI 服务商，平台轻资产运营；六大 Agent 能力全开放，区别仅在于 AI 成本承担方。

#### Scenario: 自备 Key
- **WHEN** 博主在设置页填入自己的 Claude API Key
- **THEN** 所有 Agent 调用使用该 Key
- **AND** 费用由博主直接承担
- **AND** 六大 Agent 功能无阉割

### Requirement: 数据隐私合规
系统 SHALL 实施数据本地化（不出境），符合《个人信息保护法》，粉丝画像与互动记录脱敏存储。

#### Scenario: 数据本地化
- **WHEN** 采集粉丝互动数据
- **THEN** 数据存储于境内 PostgreSQL
- **AND** 粉丝 ID 脱敏（哈希化）
- **AND** 不传输至境外服务

## MODIFIED Requirements

### Requirement: MVP 分阶段交付
Phase 1（2-3 月）：选题→创作→分发→复盘最小闭环，FastAPI+Next.js 骨架，先支持公众号长文 + 小红书图文，B站和公众号趋势监控，基础风格记忆 + 数据记忆。
Phase 2（2-3 月）：扩展抖音/B站/微博/视频号，加入互动 Agent（自动回复 + 商务识别）、变现 Agent（品牌匹配 + MediaKit + 报价），视频脚本 + 字幕 + BGM，复盘归因分析。
Phase 3（1-2 月）：复盘结果自动馈入选题 Agent，风格持续学习，多账号矩阵，开放 MCN API。

## REMOVED Requirements
（无移除项，落地页保持不变）
