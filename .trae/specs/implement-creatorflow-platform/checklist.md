# CreatorFlow 平台实现 Checklist

## 基础设施
- [x] backend/ FastAPI 项目结构创建完成（app/main.py、routers、services、agents、platforms、memory）
- [x] frontend/ Next.js 14 + TypeScript 项目创建完成（App Router、Tailwind、基础布局）
- [x] infra/docker-compose.yml 包含 PostgreSQL、Redis、Milvus、backend、frontend 五个服务
- [x] infra/Dockerfile.backend 与 Dockerfile.frontend 可成功构建
- [x] .env.example 包含数据库、Redis、Milvus、Claude API Key 等所有必要环境变量

## 工作流编排引擎
- [x] LangGraph 六节点状态机定义完成（选题→创作→分发→互动→变现→复盘）
- [x] 人工审批节点实现：博主可确认/拒绝/微调，拒绝时回退并附带意见
- [x] Orchestrator REST API 实现：启动工作流、查询状态、审批回调
- [x] 编排引擎单元测试通过：正常流转 + 审批拒绝回退场景

## 共享记忆层
- [x] PostgreSQL schema 包含 users、tasks、rules、content_metrics、fan_profiles、brand_deals、style_profiles
- [x] Milvus collection style_vectors 包含 content_id、embedding、metadata 字段
- [x] embedding 服务可生成内容向量（Claude 或本地模型）
- [x] 风格记忆检索可返回 Top-K 相似历史内容
- [x] Redis 缓存层覆盖粉丝互动热度与热点 trending

## 选题 Agent
- [x] B站、公众号 trending 采集器可定时拉取热搜
- [x] 竞品内容与评论区高频词采集功能正常
- [x] LLM 趋势语义聚合输出可读的趋势摘要
- [x] 选题清单包含热度/竞争度/角度建议/脚本框架
- [x] 选题 Agent 单元测试通过

## 创作 Agent
- [x] 博主风格 Profile 抽取句长/高频词/emoji/段落结构
- [x] RAG 检索 Top-3 历史内容并注入 system prompt
- [x] 多平台适配 prompt pipeline 生成公众号长文与小红书图文版本
- [x] 敏感词正则 + LLM 双重扫描生效
- [x] 创作 Agent 单元测试通过

## 分发 Agent
- [x] 统一抽象层接口定义完成（createPost / schedulePost / getPostStatus）
- [x] 公众号适配器通过官方 API 完成素材管理与群发
- [x] 小红书适配器在 API 受限时通过 Playwright RPA 兜底
- [x] 最佳发布时间计算基于平台×星期×时段互动率统计
- [x] Celery 定时发布任务到点自动执行
- [x] 发布状态异步轮询并回执至 dashboard

## 复盘 Agent
- [x] 定时数据采集 Celery 任务拉取播放量/互动/完播率/粉丝增长
- [x] 爆款检测：1h/3h/24h 互动速率超历史均值 2σ 时标记"正在爆"
- [x] 周报/月报自动生成
- [x] 复盘 Agent 单元测试通过

## 博主审核前端
- [x] 工作流 dashboard 展示当前环节与待审批任务
- [x] 选题审批页支持清单展示与确认/拒绝
- [x] 内容审核页展示各平台版本并支持在线编辑微调
- [x] 发布计划确认页展示时间、平台、状态
- [x] 规则配置页可配置发布时间、每日上限、改稿上限
- [x] 移动端响应式适配通过

## Phase 2 扩展
- [x] 抖音适配器（企业号 API + RPA 兜底）实现
- [x] B站适配器（官方 API 投稿 + 定时）实现
- [x] 微博适配器（开放 API 发博 + 定时）实现
- [x] 视频号适配器（RPA 为主）实现
- [x] 互动 Agent 意图分类覆盖常规/商务/负面/骚扰/深度互动五类
- [x] FAQ 知识库 + LLM 自动回复使用语义匹配（非关键词）
- [x] 商务合作识别可提取品牌名并转发微信/邮箱
- [x] 铁粉亲密度评分基于评论频率+互动强度+关注时长
- [x] 负面反馈突增告警触发
- [x] 变现 Agent 粉丝画像×品牌受众余弦相似度匹配实现
- [x] Media Kit PDF 自动排版生成
- [x] 报价建议基于粉丝量×互动率×品类基准 CPM
- [x] 电商 API 对接拉取 GMV 与佣金
- [x] 视频脚本生成 pipeline 实现
- [x] Whisper 字幕生成集成
- [x] 内容情绪分类→配乐检索实现
- [x] LLM 爆款因子归因对比选题/标题/开头/发布时间/配乐
- [x] "下周多做 X 少做 Y" 行动建议生成
- [x] 建议自动馈入下轮选题 Agent

## Phase 3 飞轮
- [x] 新内容发布后自动追加向量库
- [x] 风格 Profile 定期重训机制实现
- [x] 风格匹配开关（博主可关闭）实现
- [x] 多账号配置与独立定位参数实现
- [x] 矩阵级数据汇总看板实现
- [x] MCN 签约博主批量管理 API 实现
- [x] 团队协作与权限管理实现

## 横切关注点
- [x] 博主自备 API Key 配置页实现
- [x] Key 加密存储与调用路由实现
- [x] 六大 Agent 在自备 Key 模式下功能无阉割
- [x] 所有数据存储于境内（不出境）
- [x] 粉丝 ID 哈希脱敏存储
- [x] 个保法合规自查清单通过
- [x] API+RPA+手动三通道降级框架实现
- [x] LLM 内容 self-review + 质量打分（低分不提交审核）实现
- [x] RPA 真人频率模拟与官方限额遵守
- [x] K8s manifests（Deployment、Service、Ingress、ConfigMap、Secret）编写完成
- [x] CI/CD 流水线（GitHub Actions）配置完成
- [x] Prometheus + Grafana 监控告警部署完成

## 文案合规
- [x] 全平台代码与文档无"独立开发者""自由设计师""个体创作者""IndieFlow"字样
- [x] 统一使用"博主"或"自媒体创作者"称谓
