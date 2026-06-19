# 多平台 RPA 工具整合到 CreatorFlow Spec

## Why

TzFilm-Douyin-Tool 是一套独立的抖音创作者工具，包含 RPA 数据抓取、视频播放量预测、评论自动回复（Playwright）、飞书同步、Telegram 推送五大功能。CreatorFlow 已有复盘 Agent 和互动 Agent，但数据采集依赖平台 API（个人号无权限），预测模型较简单（仅 2σ 检测），且缺少飞书/Telegram 外部通知渠道。将 TzFilm 的能力整合进 CreatorFlow，并扩展到抖音、小红书、哔哩哔哩三大平台，统一 RPA 采集、预测、评论、通知架构，同时前端功能完整连接后端 API 实现。

## What Changes

- **新增多平台 RPA 数据采集器**：基于 Playwright 实现抖音、小红书、B站三个平台的创作者后台数据采集，统一接口，各平台适配不同页面结构
- **增强预测引擎**：将 TzFilm 的同期对比预测模型（历史倍率中位数 × CTR修正 × 互动修正 × 均时长修正）整合到复盘 Agent，支持三平台数据
- **新增多平台 Playwright 评论 RPA**：实现抖音、小红书、B站三个平台的评论导出和批量回复，统一接口，各平台适配不同 DOM 结构
- **新增飞书数据同步**：将 TzFilm 的飞书多维表格同步功能整合为复盘 Agent 的数据导出渠道，支持三平台数据
- **新增 Telegram 推送**：将 TzFilm 的 Telegram Bot 通知整合为 CreatorFlow 的通知渠道之一
- **数据模型映射**：将 TzFilm 的 SQLite schema 映射到 CreatorFlow 的 PostgreSQL 表结构，支持多平台标识
- **前端完整连接后端**：数据复盘页展示预测数据和增长曲线，设置页配置飞书/Telegram，评论管理页支持 RPA 导出/回复操作
- **BREAKING**：复盘 Agent 预测分析从简单 2σ 升级为同期对比模型

## Impact

- Affected specs: `implement-creatorflow-platform`（复盘 Agent、互动 Agent）
- Affected code:
  - `backend/app/agents/review_agent.py` — 增强预测引擎 + 多平台数据采集降级
  - `backend/app/agents/interaction_agent.py` — 多平台评论 RPA 降级
  - `backend/app/platforms/douyin_adapter.py` — RPA 数据采集适配
  - `backend/app/platforms/xiaohongshu_adapter.py` — RPA 数据采集适配
  - `backend/app/platforms/bilibili_adapter.py` — RPA 数据采集适配
  - `backend/app/services/` — 新增 rpa_collector.py、prediction_engine.py、feishu_sync.py、telegram_notifier.py、comment_rpa.py
  - `backend/app/models/` — 新增 VideoTracking、VideoTrackingMeta 模型
  - `backend/app/api/` — 新增 prediction.py、comment_rpa.py 路由
  - `frontend/src/app/review/page.tsx` — 展示预测数据、增长曲线
  - `frontend/src/app/settings/page.tsx` — 飞书/Telegram 配置
  - `frontend/src/app/comments/page.tsx` — 评论管理页（RPA 导出/回复）
  - `frontend/src/lib/api.ts` — 新增预测、评论 RPA、飞书、Telegram API 调用

## ADDED Requirements

### Requirement: 多平台 RPA 数据采集器

系统 SHALL 提供基于 Playwright 的统一 RPA 数据采集模块，支持抖音、小红书、B站三个平台，当平台 API 不可用时通过浏览器自动化从创作者后台采集视频数据。

#### Scenario: 抖音 API 不可用时降级到 RPA 采集
- **WHEN** 复盘 Agent 需要采集抖音视频数据，且该账号无 API 权限（个人号）
- **THEN** 系统自动切换到 RPA 模式，使用 Playwright 打开 creator.douyin.com，导航到投稿列表，导出数据并解析

#### Scenario: 小红书 RPA 采集
- **WHEN** 复盘 Agent 需要采集小红书视频数据（小红书无公开 API）
- **THEN** 系统使用 Playwright 打开 creator.xiaohongshu.com，进入数据分析页，采集笔记数据

#### Scenario: B站 RPA 采集
- **WHEN** 复盘 Agent 需要采集B站视频数据，且该账号无 API 权限
- **THEN** 系统使用 Playwright 打开 member.bilibili.com，进入创作首页，采集视频数据

#### Scenario: RPA 采集失败时通知用户
- **WHEN** RPA 采集过程中登录态过期或页面结构变化导致失败
- **THEN** 系统记录失败原因，通过通知渠道告知用户需重新登录，不阻塞工作流

#### Scenario: 统一数据格式
- **WHEN** 不同平台 RPA 采集完成
- **THEN** 数据统一映射为标准格式（platform, title, publish_date, plays, likes, comments, shares, favorites, ctr, avg_duration, finish_rate），存入 video_stats 表

### Requirement: 视频播放量预测引擎

系统 SHALL 提供基于历史同期对比的视频播放量预测引擎，综合 CTR、互动率、平均播放时长三维度修正，输出预测最终播放量和置信度，支持三平台数据。

#### Scenario: 新视频追踪预测
- **WHEN** 用户上传新视频后，复盘 Agent 启动追踪
- **THEN** 系统每 30 分钟采集一次数据，基于同平台历史同期视频的倍率中位数预测最终播放量，输出预测层级（💎10万+ / 🥇5-10万 / 🥈2-5万 / 🥉1-2万 / 📦<1万）和置信度

#### Scenario: 置信度随时间增长
- **WHEN** 视频追踪时间 < 2 小时
- **THEN** 置信度 ≤ 25%
- **WHEN** 视频追踪时间 ≥ 24 小时
- **THEN** 置信度 ≥ 90%

#### Scenario: 跨平台预测独立计算
- **WHEN** 抖音视频和小红书视频同时追踪
- **THEN** 系统分别使用各自平台的历史数据计算预测，不混用平台数据

### Requirement: 多平台 Playwright 评论 RPA

系统 SHALL 提供基于 Playwright 的统一评论 RPA 模块，支持抖音、小红书、B站三个平台的评论导出和批量回复。

#### Scenario: 抖音评论 RPA 导出
- **WHEN** 互动 Agent 需要获取抖音评论，且无 API 权限
- **THEN** 系统使用 Playwright 打开抖音创作者后台评论管理页，扫描指定视频的全部评论并导出为结构化 JSON

#### Scenario: 小红书评论 RPA 导出
- **WHEN** 互动 Agent 需要获取小红书评论（无公开 API）
- **THEN** 系统使用 Playwright 打开小红书创作者中心，进入评论管理页，采集评论

#### Scenario: B站评论 RPA 导出
- **WHEN** 互动 Agent 需要获取B站评论，且无 API 权限
- **THEN** 系统使用 Playwright 打开B站创作中心，进入评论管理页，采集评论

#### Scenario: RPA 批量回复评论
- **WHEN** 互动 Agent 已生成回复文案，且该平台无回复 API
- **THEN** 系统使用 Playwright 逐条匹配评论 → 点击回复 → 输入文案 → 发送，每批最多 30 条，模拟人工频率（随机延迟 3-8 秒）

### Requirement: 飞书数据同步

系统 SHALL 支持将三平台视频数据同步到飞书多维表格，包括视频数据总览表和追踪视频时间序列表。

#### Scenario: 定期同步到飞书
- **WHEN** 复盘 Agent 完成数据采集后，且用户已配置飞书凭证
- **THEN** 系统将最新视频数据 upsert 到飞书多维表格，过滤非公开状态视频

### Requirement: Telegram 通知推送

系统 SHALL 支持通过 Telegram Bot 推送关键通知，包括数据采集结果、爆款检测告警、登录态过期提醒。

#### Scenario: 爆款检测告警
- **WHEN** 复盘 Agent 检测到视频数据超过 2σ 阈值
- **THEN** 系统通过 Telegram Bot 发送告警消息，包含平台、视频标题、当前播放量、预测最终播放量

### Requirement: 前端评论管理页

系统 SHALL 提供评论管理前端页面，支持查看各平台评论、触发 RPA 导出、生成回复、批量发送。

#### Scenario: 查看评论列表
- **WHEN** 用户进入评论管理页
- **THEN** 显示各平台最新评论列表，支持按平台筛选、按视频筛选

#### Scenario: 触发 RPA 导出
- **WHEN** 用户点击「RPA 导入评论」按钮，选择平台和视频
- **THEN** 前端调用后端 API 启动 RPA 导出任务，显示进度，完成后更新评论列表

#### Scenario: 批量回复
- **WHEN** 用户选择多条评论并点击「批量回复」
- **THEN** 前端调用后端 API，后端通过 RPA 逐条发送回复，前端实时显示发送进度

### Requirement: 前端预测数据展示

系统 SHALL 在数据复盘页展示视频预测数据，包括预测层级、置信度、增长曲线图表。

#### Scenario: 查看预测概览
- **WHEN** 用户进入数据复盘页
- **THEN** 显示所有追踪中视频的预测概览卡片（缩略图、标题、平台、当前播放、预测播放、置信度、层级标识）

#### Scenario: 查看增长曲线
- **WHEN** 用户点击某个追踪视频
- **THEN** 展示该视频的增长曲线图表（播放量随时间变化），标注预测最终值和置信区间

## MODIFIED Requirements

### Requirement: 复盘 Agent 数据采集

复盘 Agent 的数据采集 SHALL 支持三通道降级：平台 API → RPA 采集 → 手动导入。当 API 不可用时自动切换到 RPA 模式，RPA 失败时通知用户手动导入。支持抖音、小红书、B站三个平台。

### Requirement: 复盘 Agent 预测分析

复盘 Agent 的预测分析 SHALL 使用同期对比模型（历史倍率中位数 × CTR修正 × 互动修正 × 均时长修正），替代当前的简单 2σ 检测。2σ 检测保留为辅助手段。预测按平台独立计算，不混用跨平台数据。

### Requirement: 互动 Agent 评论处理

互动 Agent 的评论处理 SHALL 支持三通道降级：平台 API → Playwright RPA → 手动处理。RPA 模式支持评论导出和批量回复，模拟人工频率避免风控。支持抖音、小红书、B站三个平台。
