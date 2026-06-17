// CreatorFlow 前端 TypeScript 类型定义

// 工作流阶段（对应六大 Agent + 完成态）
export type Stage =
  | 'topic'
  | 'creation'
  | 'distribution'
  | 'interaction'
  | 'monetization'
  | 'review'
  | 'completed';

// 兼容旧类型别名
export type WorkflowStage = Exclude<Stage, 'completed'>;

// 阶段状态
export type StageStatus =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'approved'
  | 'rejected'
  | 'completed';

// 工作流整体状态
export type WorkflowStatus =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'failed';

// 平台名称
export type PlatformName =
  | 'wechat'
  | 'xiaohongshu'
  | 'bilibili'
  | 'douyin'
  | 'weibo'
  | 'shipinhao';

// 平台
export interface Platform {
  name: PlatformName;
  display_name: string;
}

// Agent
export interface Agent {
  name: WorkflowStage;
  description: string;
}

// 审批请求
export interface ApproveRequest {
  approved: boolean;
  comment?: string;
}

// 博主规则配置
export interface Rule {
  user_id: number;
  publish_times: string[];
  daily_limit: number;
  auto_reply_keywords: string[];
  price_floor: number;
  revision_limit: number;
}

// 内容指标
export interface ContentMetric {
  id?: number;
  task_id: string;
  platform: PlatformName;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  retention_rate: number;
  fan_growth: number;
  recorded_at: string;
}

// 工作流（后端实体）
export interface Workflow {
  workflow_id: string;
  status: WorkflowStatus;
  current_stage: WorkflowStage | null;
  user_id: number;
  payload?: Record<string, unknown>;
  result?: Record<string, unknown>;
  created_at?: string;
}

// 任务
export interface Task {
  id: string;
  user_id: number;
  type: string;
  status: WorkflowStatus;
  payload?: Record<string, unknown>;
  result?: Record<string, unknown>;
  created_at: string;
}

// ===== Agent 输出接口 =====

// 选题条目
export interface TopicItem {
  id: string;
  title: string;
  type: string;
  heat: number;
  competition: 'low' | 'medium' | 'high';
  angle: string;
  script_framework: string;
}

// 选题阶段输出
export interface TopicOutput {
  topics: TopicItem[];
  generated_at?: string;
}

// 单平台内容版本
export interface PlatformContent {
  platform: PlatformName;
  display_name?: string;
  content: string;
  sensitive_words?: string[];
}

// 创作阶段输出
export interface CreationOutput {
  title: string;
  contents: PlatformContent[];
  generated_at?: string;
}

// 单平台发布计划
export interface PublishPlanItem {
  platform: PlatformName;
  display_name?: string;
  best_time: string;
  content_summary: string;
  status: 'pending' | 'scheduled' | 'published' | 'failed';
}

// 分发阶段输出
export interface DistributionOutput {
  plans: PublishPlanItem[];
  auto_skip_approval?: boolean;
  generated_at?: string;
}

// 互动阶段输出
export interface InteractionOutput {
  auto_replies: Array<{ keyword: string; reply: string; count: number }>;
  pending_comments: number;
  handled_comments: number;
  generated_at?: string;
}

// 商务合作条目
export interface MonetizationItem {
  id: string;
  brand: string;
  offer: number;
  description: string;
  status: 'pending' | 'accepted' | 'rejected' | 'negotiating';
}

// 变现阶段输出
export interface MonetizationOutput {
  opportunities: MonetizationItem[];
  total_income: number;
  generated_at?: string;
}

// 爆款内容
export interface HotContent {
  id: string;
  title: string;
  platform: PlatformName;
  views: number;
  engagement_rate: number;
  is_hot: boolean;
}

// 复盘报告
export interface ReviewReport {
  period: 'weekly' | 'monthly';
  summary: {
    total_views: number;
    total_likes: number;
    total_comments: number;
    total_shares: number;
    fan_growth: number;
  };
  best_content?: HotContent;
  attribution: string;
  suggestions: string[];
  generated_at?: string;
}

// 复盘阶段输出
export interface ReviewOutput {
  hot_contents: HotContent[];
  report: ReviewReport;
  content_list: HotContent[];
  generated_at?: string;
}

// 所有阶段输出联合
export interface StageOutputs {
  topic?: TopicOutput;
  creation?: CreationOutput;
  distribution?: DistributionOutput;
  interaction?: InteractionOutput;
  monetization?: MonetizationOutput;
  review?: ReviewOutput;
}

// 工作流状态（前端 store 使用）
export interface WorkflowState {
  workflowId: string | null;
  currentStage: Stage | null;
  stageStatus: StageStatus | null;
  outputs: StageOutputs;
  rejectionFeedback: string | null;
  history: Array<{
    stage: Stage;
    status: StageStatus;
    timestamp: string;
    feedback?: string;
  }>;
}

// 规则状态（前端 store 使用）
export interface RulesState {
  publishTimes: string[];
  dailyLimit: number;
  autoReplyKeywords: string[];
  priceFloor: number;
  revisionLimit: number;
}

// UI 状态（前端 store 使用）
export interface UIState {
  sidebarOpen: boolean;
  activePage: string;
  loading: boolean;
  error: string | null;
}

// 通用 API 响应包装
export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

// 审批动作
export type ApproveAction = 'approve' | 'reject' | 'edit';

// 审批请求参数
export interface ApproveParams {
  workflowId: string;
  action: ApproveAction;
  feedback?: string;
  editedOutput?: Record<string, unknown>;
}

// 风格样本
export interface StyleProfile {
  user_id: number;
  content: string;
  style_vector?: number[];
  created_at?: string;
}
