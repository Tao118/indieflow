# Tasks

## Phase 1：核心闭环骨架

- [x] Task 1: 搭建项目骨架与基础设施
  - [x] SubTask 1.1: 创建 `backend/` FastAPI 项目结构（app/main.py、routers、services、agents、platforms、memory 目录）
  - [x] SubTask 1.2: 创建 `frontend/` Next.js 14 + TypeScript 项目（App Router、Tailwind、基础布局）
  - [x] SubTask 1.3: 编写 `infra/docker-compose.yml`（PostgreSQL、Redis、Milvus、backend、frontend）
  - [x] SubTask 1.4: 编写 `infra/Dockerfile.backend` 与 `infra/Dockerfile.frontend`
  - [x] SubTask 1.5: 配置环境变量与 `.env.example`（数据库、Redis、Milvus、Claude API Key）

- [x] Task 2: 实现工作流编排引擎（Orchestrator）
  - [x] SubTask 2.1: 引入 LangGraph，定义六节点状态机（选题→创作→分发→互动→变现→复盘）
  - [x] SubTask 2.2: 实现人工审批节点（博主确认/拒绝/微调），拒绝时回退并附带意见
  - [x] SubTask 2.3: 实现 Orchestrator REST API（启动工作流、查询状态、审批回调）
  - [x] SubTask 2.4: 编排引擎单元测试（正常流转、审批拒绝回退）

- [x] Task 3: 实现共享记忆层
  - [x] SubTask 3.1: PostgreSQL schema 设计（users、tasks、rules、content_metrics、fan_profiles、brand_deals、style_profiles 元数据）
  - [x] SubTask 3.2: Milvus collection 设计（style_vectors：content_id、embedding、metadata）
  - [x] SubTask 3.3: 实现 embedding 服务（Claude/本地模型生成内容向量）
  - [x] SubTask 3.4: 实现风格记忆检索（Top-K 相似历史内容）
  - [x] SubTask 3.5: Redis 缓存层（粉丝互动热度、热点 trending）

- [x] Task 4: 实现选题 Agent
  - [x] SubTask 4.1: 平台 trending 采集器（B站、公众号优先）
  - [x] SubTask 4.2: 竞品内容与评论区高频词采集
  - [x] SubTask 4.3: LLM 趋势语义聚合（Claude API）
  - [x] SubTask 4.4: 选题生成 + 推理链 + 脚本框架（按类型模板）
  - [x] SubTask 4.5: 选题 Agent 单元测试

- [x] Task 5: 实现创作 Agent
  - [x] SubTask 5.1: 博主风格 Profile 抽取（句长/高频词/emoji/段落结构）
  - [x] SubTask 5.2: RAG 检索 Top-3 历史内容注入 system prompt
  - [x] SubTask 5.3: 多平台适配 prompt pipeline（公众号长文、小红书图文）
  - [x] SubTask 5.4: 敏感词正则 + LLM 双重扫描
  - [x] SubTask 5.5: 创作 Agent 单元测试

- [x] Task 6: 实现分发 Agent（Phase 1 平台）
  - [x] SubTask 6.1: 统一抽象层接口定义（createPost / schedulePost / getPostStatus）
  - [x] SubTask 6.2: 公众号适配器（官方 API：素材管理 + 群发）
  - [x] SubTask 6.3: 小红书适配器（有限 API + Playwright RPA 兜底）
  - [x] SubTask 6.4: 最佳发布时间计算（平台×星期×时段互动率统计）
  - [x] SubTask 6.5: Celery 定时发布任务
  - [x] SubTask 6.6: 发布状态异步轮询与 dashboard 回执

- [x] Task 7: 实现复盘 Agent（基础版）
  - [x] SubTask 7.1: 定时数据采集 Celery 任务（播放量/互动/完播率/粉丝增长）
  - [x] SubTask 7.2: 爆款检测（1h/3h/24h 互动速率 vs 历史均值 2σ）
  - [x] SubTask 7.3: 周报/月报自动生成
  - [x] SubTask 7.4: 复盘 Agent 单元测试

- [x] Task 8: 实现博主审核前端界面（Phase 1）
  - [x] SubTask 8.1: 工作流 dashboard（展示当前环节、待审批任务）
  - [x] SubTask 8.2: 选题审批页（清单展示、确认/拒绝）
  - [x] SubTask 8.3: 内容审核页（各平台版本展示、在线编辑微调）
  - [x] SubTask 8.4: 发布计划确认页（时间、平台、状态）
  - [x] SubTask 8.5: 规则配置页（发布时间、每日上限、改稿上限）
  - [x] SubTask 8.6: 移动端响应式适配

## Phase 2：扩展深化

- [x] Task 9: 扩展平台集成（抖音/B站/微博/视频号）
  - [x] SubTask 9.1: 抖音适配器（企业号 API + RPA 兜底）
  - [x] SubTask 9.2: B站适配器（官方 API 投稿 + 定时）
  - [x] SubTask 9.3: 微博适配器（开放 API 发博 + 定时）
  - [x] SubTask 9.4: 视频号适配器（RPA 为主）

- [x] Task 10: 实现互动 Agent
  - [x] SubTask 10.1: 评论/私信采集（API + RPA）
  - [x] SubTask 10.2: 轻量意图分类模型（常规/商务/负面/骚扰/深度互动）
  - [x] SubTask 10.3: FAQ 知识库 + LLM 自动回复（语义匹配）
  - [x] SubTask 10.4: 商务合作识别与转发（微信/邮箱）
  - [x] SubTask 10.5: 铁粉亲密度评分与优先互动
  - [x] SubTask 10.6: 负面反馈突增告警

- [x] Task 11: 实现变现 Agent
  - [x] SubTask 11.1: 粉丝画像 × 品牌受众余弦相似度匹配
  - [x] SubTask 11.2: Media Kit 自动排版 PDF 生成
  - [x] SubTask 11.3: 报价建议（粉丝量×互动率×品类基准 CPM）
  - [x] SubTask 11.4: 电商 API 对接（GMV 与佣金追踪）

- [x] Task 12: 视频内容能力扩展
  - [x] SubTask 12.1: 视频脚本生成 pipeline
  - [x] SubTask 12.2: Whisper 字幕生成
  - [x] SubTask 12.3: 内容情绪分类 → 配乐检索

- [x] Task 13: 复盘归因分析升级
  - [x] SubTask 13.1: LLM 爆款因子归因（选题/标题/开头/发布时间/配乐对比）
  - [x] SubTask 13.2: "下周多做 X 少做 Y" 行动建议生成
  - [x] SubTask 13.3: 建议自动馈入下轮选题 Agent

## Phase 3：智能飞轮

- [x] Task 14: 风格持续学习
  - [x] SubTask 14.1: 新内容发布后自动追加向量库
  - [x] SubTask 14.2: 风格 Profile 定期重训
  - [x] SubTask 14.3: 风格匹配开关（博主可关闭）

- [x] Task 15: 多账号矩阵
  - [x] SubTask 15.1: 多账号配置与独立定位参数
  - [x] SubTask 15.2: 矩阵级数据汇总看板

- [x] Task 16: MCN API 开放
  - [x] SubTask 16.1: MCN 签约博主批量管理 API
  - [x] SubTask 16.2: 团队协作与权限管理

## 横切关注点

- [x] Task 17: LLM 成本转嫁机制
  - [x] SubTask 17.1: 博主自备 API Key 配置页
  - [x] SubTask 17.2: Key 加密存储与调用路由
  - [x] SubTask 17.3: 六大 Agent 功能无阉割验证

- [x] Task 18: 数据隐私合规
  - [x] SubTask 18.1: 境内数据存储验证
  - [x] SubTask 18.2: 粉丝 ID 哈希脱敏
  - [x] SubTask 18.3: 个保法合规自查清单

- [x] Task 19: 风险对策实现
  - [x] SubTask 19.1: API+RPA+手动三通道降级框架
  - [x] SubTask 19.2: LLM 内容 self-review + 质量打分（低分不提交审核）
  - [x] SubTask 19.3: RPA 真人频率模拟与官方限额遵守

- [x] Task 20: K8s 部署
  - [x] SubTask 20.1: 编写 K8s manifests（Deployment、Service、Ingress、ConfigMap、Secret）
  - [x] SubTask 20.2: CI/CD 流水线（GitHub Actions）
  - [x] SubTask 20.3: 监控与告警（Prometheus + Grafana）

# Task Dependencies
- [Task 2] depends on [Task 1]
- [Task 3] depends on [Task 1]
- [Task 4] depends on [Task 2, Task 3]
- [Task 5] depends on [Task 2, Task 3]
- [Task 6] depends on [Task 2, Task 3]
- [Task 7] depends on [Task 2, Task 3]
- [Task 8] depends on [Task 2]
- [Task 9] depends on [Task 6]
- [Task 10] depends on [Task 9]
- [Task 11] depends on [Task 3, Task 9]
- [Task 12] depends on [Task 5]
- [Task 13] depends on [Task 7]
- [Task 14] depends on [Task 5, Task 7]
- [Task 15] depends on [Task 8]
- [Task 16] depends on [Task 15]
- [Task 17] depends on [Task 2]
- [Task 18] depends on [Task 3]
- [Task 19] depends on [Task 6, Task 9]
- [Task 20] depends on [Task 1]
- Phase 2 Tasks (9-13) depend on Phase 1 completion
- Phase 3 Tasks (14-16) depend on Phase 2 completion
- 横切关注点 Tasks (17-20) 可与各 Phase 并行推进
