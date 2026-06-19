import axios from 'axios';
import type {
  Agent,
  ApproveAction,
  ApiResponse,
  Platform,
  Rule,
  StageOutputs,
  StyleProfile,
  Workflow,
} from '@/types';

// Axios 实例：baseURL 从环境变量读取，默认 http://localhost:8000
const api = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

export default api;

// ===== 工作流 API =====
export const workflowAPI = {
  /** 启动新工作流 */
  async start(userId: number): Promise<ApiResponse<Workflow>> {
    const res = await api.post<ApiResponse<Workflow>>('/workflows', {
      user_id: userId,
    });
    return res.data;
  },

  /** 查询工作流状态 */
  async getStatus(workflowId: string): Promise<ApiResponse<Workflow>> {
    const res = await api.get<ApiResponse<Workflow>>(
      `/workflows/${workflowId}`,
    );
    return res.data;
  },

  /** 提交审批结果：确认 / 拒绝 / 微调 */
  async approve(
    workflowId: string,
    action: ApproveAction,
    feedback?: string,
    editedOutput?: Record<string, unknown>,
  ): Promise<ApiResponse<Workflow>> {
    const res = await api.post<ApiResponse<Workflow>>(
      `/workflows/${workflowId}/approve`,
      {
        action,
        feedback,
        edited_output: editedOutput,
      },
    );
    return res.data;
  },

  /** 拉取工作流最新输出（轮询用） */
  async getOutputs(workflowId: string): Promise<ApiResponse<StageOutputs>> {
    const res = await api.get<ApiResponse<StageOutputs>>(
      `/workflows/${workflowId}/outputs`,
    );
    return res.data;
  },
};

// ===== 规则 API =====
export const rulesAPI = {
  /** 获取博主规则 */
  async get(userId: number): Promise<ApiResponse<Rule>> {
    const res = await api.get<ApiResponse<Rule>>(`/rules/${userId}`);
    return res.data;
  },

  /** 更新博主规则 */
  async update(
    userId: number,
    rules: Omit<Rule, 'user_id'>,
  ): Promise<ApiResponse<Rule>> {
    const res = await api.put<ApiResponse<Rule>>(`/rules/${userId}`, rules);
    return res.data;
  },
};

// ===== Agent API =====
export const agentsAPI = {
  /** 列出所有 Agent */
  async list(): Promise<ApiResponse<Agent[]>> {
    const res = await api.get<ApiResponse<Agent[]>>('/agents');
    return res.data;
  },

  /** 触发指定 Agent 运行 */
  async run(name: string): Promise<ApiResponse<Workflow>> {
    const res = await api.post<ApiResponse<Workflow>>('/agents/run', {
      name,
    });
    return res.data;
  },
};

// ===== 平台 API =====
export const platformsAPI = {
  /** 列出已接入平台 */
  async list(): Promise<ApiResponse<Platform[]>> {
    const res = await api.get<ApiResponse<Platform[]>>('/platforms');
    return res.data;
  },

  /** 测试平台连通性 */
  async test(
    name: string,
  ): Promise<ApiResponse<{ ok: boolean; message: string }>> {
    const res = await api.post<ApiResponse<{ ok: boolean; message: string }>>(
      '/platforms/test',
      { name },
    );
    return res.data;
  },
};

// ===== 平台账号 API（旧版，向后兼容） =====
export const platformAccountsAPI = {
  /** 列出博主已接入的平台账号 */
  async list(userId: number): Promise<ApiResponse<unknown>> {
    const res = await api.get<ApiResponse<unknown>>('/matrix/accounts', {
      params: { user_id: userId },
    });
    return res.data;
  },

  /** 接入/更新平台账号 */
  async save(payload: {
    user_id: string;
    platform: string;
    account_name: string;
    account_id?: string;
    access_token_encrypted?: string;
    positioning?: string;
    follower_count?: number;
  }): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>('/matrix/accounts', payload);
    return res.data;
  },

  /** 测试平台连通性 */
  async test(name: string): Promise<ApiResponse<{ ok: boolean; message: string }>> {
    const res = await api.post<ApiResponse<{ ok: boolean; message: string }>>(
      '/platforms/test',
      { name },
    );
    return res.data;
  },
};

// ===== 平台接入向导 API（Task 9） =====
export const platformAuthAPI = {
  /** 列出平台 */
  async listPlatforms(userId?: number): Promise<ApiResponse<unknown>> {
    const params = userId ? { user_id: userId } : {};
    const res = await api.get('/platforms', { params });
    return res.data;
  },

  /** 获取 OAuth 授权 URL */
  async getOAuthUrl(
    platform: string,
    userId: number,
  ): Promise<ApiResponse<{ authorize_url: string; state: string }>> {
    const res = await api.get(`/platforms/${platform}/oauth/authorize`, {
      params: { user_id: userId },
    });
    return res.data;
  },

  /** 导入 Cookies */
  async importCookies(
    platform: string,
    payload: { user_id: string; cookies: string; account_name?: string },
  ): Promise<ApiResponse<unknown>> {
    const res = await api.post(`/platforms/${platform}/cookies`, payload);
    return res.data;
  },

  /** 测试连接 */
  async testConnection(
    platform: string,
    accountId: string,
  ): Promise<ApiResponse<{ ok: boolean; message: string; account_info?: unknown }>> {
    const res = await api.post(`/platforms/${platform}/test`, null, {
      params: { account_id: accountId },
    });
    return res.data;
  },

  /** 启动扫码登录 */
  async startQrcodeLogin(
    userId: string,
  ): Promise<ApiResponse<{ session_id: string; message: string }>> {
    const res = await api.post('/platforms/shipinhao/qrcode-login', {
      user_id: userId,
    });
    return res.data;
  },

  /** 查询扫码状态 */
  async getQrcodeStatus(
    sessionId: string,
  ): Promise<ApiResponse<{ status: string; message: string }>> {
    const res = await api.get('/platforms/shipinhao/qrcode-status', {
      params: { session_id: sessionId },
    });
    return res.data;
  },

  /** 列出已接入账号 */
  async listAccounts(
    userId: number,
  ): Promise<ApiResponse<{ accounts: unknown[] }>> {
    const res = await api.get(`/platforms/accounts/${userId}`);
    return res.data;
  },

  /** 断开账号 */
  async disconnectAccount(accountId: string): Promise<ApiResponse<unknown>> {
    const res = await api.delete(`/platforms/accounts/${accountId}`);
    return res.data;
  },
};

// ===== 记忆 / 风格 API =====
export const memoryAPI = {
  /** 获取博主风格画像 */
  async getStyle(userId: number): Promise<ApiResponse<StyleProfile>> {
    const res = await api.get<ApiResponse<StyleProfile>>(
      `/memory/style/${userId}`,
    );
    return res.data;
  },

  /** 录入新风格样本 */
  async ingestStyle(
    userId: number,
    content: string,
  ): Promise<ApiResponse<StyleProfile>> {
    const res = await api.post<ApiResponse<StyleProfile>>(
      `/memory/style/${userId}`,
      { content },
    );
    return res.data;
  },
};

// ===== 视频预测 API =====
export const predictionAPI = {
  /** 启动视频追踪 */
  async track(
    platform: string,
    title: string,
  ): Promise<ApiResponse<unknown>> {
    const res = await api.get<ApiResponse<unknown>>(
      `/prediction/track/${platform}/${title}`,
    );
    return res.data;
  },

  /** 查询最新预测 */
  async getLatest(platform?: string): Promise<ApiResponse<unknown>> {
    const params = platform ? { platform } : {};
    const res = await api.get<ApiResponse<unknown>>('/prediction/latest', {
      params,
    });
    return res.data;
  },

  /** 查询增长曲线 */
  async getGrowth(id: number): Promise<ApiResponse<unknown>> {
    const res = await api.get<ApiResponse<unknown>>(
      `/prediction/growth/${id}`,
    );
    return res.data;
  },
};

// ===== 评论 RPA API =====
export const commentRpaAPI = {
  /** 导出评论 */
  async exportComments(
    platform: string,
    videoTitle: string,
  ): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>(
      '/comments/rpa/export',
      { platform, video_title: videoTitle },
    );
    return res.data;
  },

  /** 批量回复评论 */
  async replyComments(
    platform: string,
    replies: unknown[],
  ): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>('/comments/rpa/reply', {
      platform,
      replies,
    });
    return res.data;
  },

  /** 查询评论列表 */
  async listComments(
    platform?: string,
    videoTitle?: string,
  ): Promise<ApiResponse<unknown>> {
    const params: Record<string, string> = {};
    if (platform) params.platform = platform;
    if (videoTitle) params.video_title = videoTitle;
    const res = await api.get<ApiResponse<unknown>>('/comments/list', {
      params,
    });
    return res.data;
  },
};

// ===== 通知配置 API =====
export const notificationAPI = {
  /** 保存飞书配置 */
  async saveFeishuConfig(config: {
    app_id: string;
    app_secret: string;
    base_token: string;
    table_overview: string;
    table_tracking: string;
  }): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>(
      '/notifications/feishu/config',
      config,
    );
    return res.data;
  },

  /** 保存 Telegram 配置 */
  async saveTelegramConfig(config: {
    bot_token: string;
    chat_id: string;
  }): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>(
      '/notifications/telegram/config',
      config,
    );
    return res.data;
  },

  /** 测试飞书连接 */
  async testFeishu(): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>(
      '/notifications/feishu/test',
    );
    return res.data;
  },

  /** 测试 Telegram 连接 */
  async testTelegram(): Promise<ApiResponse<unknown>> {
    const res = await api.post<ApiResponse<unknown>>(
      '/notifications/telegram/test',
    );
    return res.data;
  },
};
