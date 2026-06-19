# Tasks

- [x] Task 1: 创建视频追踪数据模型（多平台）
  - [x] SubTask 1.1: 在 models.py 中新增 VideoTracking 模型（id, platform, video_title, publish_date, checkpoint_time, hours_since_publish, plays, likes, comments, shares, favorites, ctr5s, avg_duration_sec, engagement_rate, plays_per_hour, cumulative_growth, predicted_final_plays, predicted_tier, confidence）
  - [x] SubTask 1.2: 新增 VideoTrackingMeta 模型（id, platform, video_title, publish_date, tracking_started, baseline_plays, tracking_active）
  - [x] SubTask 1.3: 在 VideoStats 模型中新增 platform 字段（douyin/xiaohongshu/bilibili）
  - [x] SubTask 1.4: 创建 Alembic 迁移脚本

- [x] Task 2: 实现视频播放量预测引擎
  - [x] SubTask 2.1: 创建 backend/app/services/prediction_engine.py，实现同期对比模型（历史倍率中位数 × CTR修正 × 互动修正 × 均时长修正）
  - [x] SubTask 2.2: 实现置信度计算逻辑（<2h→25%, ≥24h→90%, 线性插值）
  - [x] SubTask 2.3: 实现预测层级分级（💎10万+ / 🥇5-10万 / 🥈2-5万 / 🥉1-2万 / 📦<1万）
  - [x] SubTask 2.4: 实现跨平台独立计算（按 platform 字段分组查询历史数据）
  - [x] SubTask 2.5: 编写单元测试

- [x] Task 3: 实现多平台 RPA 数据采集器
  - [x] SubTask 3.1: 创建 backend/app/services/rpa_collector.py，定义统一 RPA 采集接口（collect_video_stats(platform, account) -> List[VideoStats]）
  - [x] SubTask 3.2: 实现抖音 RPA 采集器（Playwright 打开 creator.douyin.com → 投稿列表 → 导出数据 → 解析 Excel）
  - [x] SubTask 3.3: 实现小红书 RPA 采集器（Playwright 打开 creator.xiaohongshu.com → 数据分析 → 采集笔记数据）
  - [x] SubTask 3.4: 实现 B站 RPA 采集器（Playwright 打开 member.bilibili.com → 创作首页 → 采集视频数据）
  - [x] SubTask 3.5: 实现登录态检测和失效通知（JSON 错误文件检测 + 无文件下载检测）
  - [x] SubTask 3.6: 实现下载文件验证（PK header 校验）
  - [x] SubTask 3.7: 统一数据格式映射（各平台字段 → 标准 VideoStats 格式）
  - [x] SubTask 3.8: 编写单元测试

- [x] Task 4: 实现多平台 Playwright 评论 RPA 模块
  - [x] SubTask 4.1: 创建 backend/app/services/comment_rpa.py，定义统一评论 RPA 接口（export_comments(platform, video_title) -> List[Comment], reply_comments(platform, replies) -> Result）
  - [x] SubTask 4.2: 实现抖音评论导出（Playwright → 评论管理页 → 扫描评论 → 结构化 JSON）
  - [x] SubTask 4.3: 实现小红书评论导出（Playwright → 创作者中心评论页 → 采集评论）
  - [x] SubTask 4.4: 实现 B站评论导出（Playwright → 创作中心评论管理 → 采集评论）
  - [x] SubTask 4.5: 实现多平台批量回复（逐条匹配 → 点击回复 → 输入文案 → 发送，每批30条，随机延迟 3-8 秒）
  - [x] SubTask 4.6: 编写单元测试

- [x] Task 5: 实现飞书数据同步服务
  - [x] SubTask 5.1: 创建 backend/app/services/feishu_sync.py，封装飞书多维表格 API（token 获取、upsert、批量操作）
  - [x] SubTask 5.2: 实现视频数据总览表 upsert（全量视频最新快照，过滤非公开状态，支持三平台数据）
  - [x] SubTask 5.3: 实现追踪视频时间序列表 upsert
  - [x] SubTask 5.4: 编写单元测试

- [x] Task 6: 实现 Telegram 通知服务
  - [x] SubTask 6.1: 创建 backend/app/services/telegram_notifier.py，封装 Telegram Bot API
  - [x] SubTask 6.2: 实现通知类型（数据采集结果、爆款告警、登录态过期、预测更新）
  - [x] SubTask 6.3: 编写单元测试

- [x] Task 7: 整合到复盘 Agent
  - [x] SubTask 7.1: 修改 review_agent.py，数据采集增加 RPA 降级通道（API → RPA → 手动），支持三平台
  - [x] SubTask 7.2: 修改 review_agent.py，预测分析使用 prediction_engine 替代简单 2σ，按平台独立计算
  - [x] SubTask 7.3: 修改 review_agent.py，数据采集完成后触发飞书同步和 Telegram 推送
  - [x] SubTask 7.4: 新增 API 路由 backend/app/api/prediction.py（启动追踪 GET /prediction/track/{platform}/{title}、查询预测 GET /prediction/latest、增长曲线 GET /prediction/growth/{id}）

- [x] Task 8: 整合到互动 Agent
  - [x] SubTask 8.1: 修改 interaction_agent.py，评论获取增加 RPA 降级通道（API → Playwright → 手动），支持三平台
  - [x] SubTask 8.2: 修改 interaction_agent.py，评论回复增加 RPA 降级通道
  - [x] SubTask 8.3: 新增 API 路由 backend/app/api/comment_rpa.py（导出评论 POST /comments/rpa/export、批量回复 POST /comments/rpa/reply、查询评论 GET /comments/list）

- [x] Task 9: 前端评论管理页
  - [x] SubTask 9.1: 创建 frontend/src/app/comments/page.tsx，评论列表展示（按平台筛选、按视频筛选）
  - [x] SubTask 9.2: 实现「RPA 导入评论」按钮（选平台+视频 → 调 API → 显示进度 → 更新列表）
  - [x] SubTask 9.3: 实现评论回复编辑（选评论 → 输入回复 → 预览）
  - [x] SubTask 9.4: 实现「批量回复」按钮（选多条 → 调 API → 实时进度）
  - [x] SubTask 9.5: 在侧边栏新增「评论管理」导航项

- [x] Task 10: 前端预测数据展示
  - [x] SubTask 10.1: 修改 frontend/src/app/review/page.tsx，新增预测概览卡片区域（缩略图、标题、平台标识、当前播放、预测播放、置信度进度条、层级标识）
  - [x] SubTask 10.2: 实现增长曲线图表（SVG 折线图，播放量随时间变化，标注预测最终值和置信区间）
  - [x] SubTask 10.3: 实现平台筛选 Tab（全部/抖音/小红书/B站）

- [x] Task 11: 前端设置页扩展
  - [x] SubTask 11.1: 设置页新增飞书配置区域（APP_ID, APP_SECRET, BASE_TOKEN, TABLE_OVERVIEW, TABLE_TRACKING）
  - [x] SubTask 11.2: 设置页新增 Telegram 配置区域（Bot Token, Chat ID）
  - [x] SubTask 11.3: 设置页新增通知渠道开关（飞书/Telegram/邮件，每个通知类型可独立开关）

- [x] Task 12: 前端 API 层连接
  - [x] SubTask 12.1: 在 frontend/src/lib/api.ts 中新增 predictionAPI（track, getLatest, getGrowth）
  - [x] SubTask 12.2: 新增 commentRpaAPI（exportComments, replyComments, listComments）
  - [x] SubTask 12.3: 新增 notificationAPI（saveFeishuConfig, saveTelegramConfig, testFeishu, testTelegram）

- [x] Task 13: 配置与文档
  - [x] SubTask 13.1: .env.example 新增飞书和 Telegram 配置项
  - [x] SubTask 13.2: 使用说明页面新增「飞书同步」「Telegram 通知」「视频预测」「评论 RPA」章节
  - [x] SubTask 13.3: 更新 docker-compose.yml（无需新容器，复用 backend）

# Task Dependencies
- [Task 2] depends on [Task 1]（预测引擎需要 VideoTracking 模型）
- [Task 7] depends on [Task 2], [Task 3], [Task 5], [Task 6]（复盘 Agent 整合依赖各服务模块）
- [Task 8] depends on [Task 4]（互动 Agent 整合依赖评论 RPA 模块）
- [Task 9] depends on [Task 8], [Task 12]（评论管理页依赖后端 API + 前端 API 层）
- [Task 10] depends on [Task 7], [Task 12]（预测展示依赖后端 API + 前端 API 层）
- [Task 11] depends on [Task 12]（设置页依赖前端 API 层）
- [Task 13] depends on [Task 9], [Task 10], [Task 11]
- 可并行：[Task 1], [Task 3], [Task 4], [Task 5], [Task 6] 互不依赖
- 可并行：[Task 9], [Task 10], [Task 11] 在 [Task 12] 完成后可并行
