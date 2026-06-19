'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { memoryAPI, notificationAPI, platformAuthAPI } from '@/lib/api';

const DEMO_USER_ID = 1;

interface ApiKeyConfig {
  key: string;
  value: string;
  placeholder: string;
}

interface NotificationConfig {
  key: string;
  label: string;
  desc: string;
  enabled: boolean;
}

// 平台账号配置
interface PlatformConfig {
  id: string;
  name: string;
  icon: string;
  color: string;
  authType: 'oauth' | 'cookies' | 'qrcode';
  helpUrl: string;
  helpText: string;
  requiredCookies?: string[];
}

const PLATFORM_CONFIGS: PlatformConfig[] = [
  {
    id: 'wechat',
    name: '公众号',
    icon: '💬',
    color: '#07c160',
    authType: 'oauth',
    helpUrl: 'https://mp.weixin.qq.com',
    helpText: '点击下方按钮将跳转到公众号授权页，授权后自动接入',
  },
  {
    id: 'weibo',
    name: '微博',
    icon: '🌐',
    color: '#e6162d',
    authType: 'oauth',
    helpUrl: 'https://open.weibo.com',
    helpText: '点击下方按钮将跳转到微博授权页，授权后自动接入',
  },
  {
    id: 'bilibili',
    name: 'B站',
    icon: '📺',
    color: '#fb7299',
    authType: 'oauth',
    helpUrl: 'https://member.bilibili.com',
    helpText: '点击下方按钮将跳转到 B站授权页，授权后自动接入（也支持 Cookies 导入）',
  },
  {
    id: 'douyin',
    name: '抖音',
    icon: '🎵',
    color: '#000000',
    authType: 'oauth',
    helpUrl: 'https://developer.toutiao.com',
    helpText: '点击下方按钮将跳转到抖音授权页，授权后自动接入',
  },
  {
    id: 'xiaohongshu',
    name: '小红书',
    icon: '📕',
    color: '#ff2442',
    authType: 'cookies',
    helpUrl: 'https://creator.xiaohongshu.com',
    helpText: '小红书无公开 API，需导入浏览器 Cookies 模拟登录',
    requiredCookies: ['web_session', 'xsecappid'],
  },
  {
    id: 'shipinhao',
    name: '视频号',
    icon: '📹',
    color: '#07c160',
    authType: 'qrcode',
    helpUrl: 'https://channels.weixin.qq.com',
    helpText: '视频号无公开 API，使用扫码登录方式接入',
  },
];

interface PlatformState {
  connected: boolean;
  accountId: string;
  accountName: string;
  accountStatus: string; // active / expired / needs_reauth / error
  authType: string;
  tokenExpiresAt: string | null;
  credentialsMasked: Record<string, string>;
  // 向导状态
  wizardStep: number; // 0=未展开, 1=说明, 2=操作中, 3=结果
  wizardError: string | null;
  wizardLoading: boolean;
  // Cookie 导入
  cookieInput: string;
  // 扫码
  qrcodeSessionId: string | null;
  qrcodeStatus: string | null;
  // 测试
  testing: boolean;
  testResult: { ok: boolean; message: string } | null;
}

export default function SettingsPage() {
  const [apiKeys, setApiKeys] = useState<Record<string, ApiKeyConfig>>({
    claude: {
      key: 'claude',
      value: '',
      placeholder: 'sk-ant-...',
    },
    openai: {
      key: 'openai',
      value: '',
      placeholder: 'sk-...',
    },
    deepseek: {
      key: 'deepseek',
      value: '',
      placeholder: 'sk-...',
    },
  });

  const [styleMatch, setStyleMatch] = useState(true);
  const [styleContent, setStyleContent] = useState('');
  const [ingesting, setIngesting] = useState(false);
  const [ingestMsg, setIngestMsg] = useState<string | null>(null);

  const [notifications, setNotifications] = useState<NotificationConfig[]>([
    {
      key: 'hot_alert',
      label: '爆款告警',
      desc: '内容互动率超过阈值时立即推送',
      enabled: true,
    },
    {
      key: 'business',
      label: '商务合作',
      desc: '收到新商务合作邀请时推送',
      enabled: true,
    },
    {
      key: 'weekly_report',
      label: '周报推送',
      desc: '每周一上午推送上周数据复盘',
      enabled: false,
    },
  ]);

  const [savingKeys, setSavingKeys] = useState(false);
  const [savedKeys, setSavedKeys] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 平台账号状态
  const [platformStates, setPlatformStates] = useState<Record<string, PlatformState>>({});
  const [loadingPlatforms, setLoadingPlatforms] = useState(false);
  const [oauthSuccessMsg, setOauthSuccessMsg] = useState<string | null>(null);

  // ===== 通知渠道：飞书配置 =====
  const [feishuConfig, setFeishuConfig] = useState({
    app_id: '',
    app_secret: '',
    base_token: '',
    table_overview: '',
    table_tracking: '',
  });
  const [savingFeishu, setSavingFeishu] = useState(false);
  const [testingFeishu, setTestingFeishu] = useState(false);
  const [feishuMsg, setFeishuMsg] = useState<{ ok: boolean; message: string } | null>(null);

  // ===== 通知渠道：Telegram 配置 =====
  const [telegramConfig, setTelegramConfig] = useState({
    bot_token: '',
    chat_id: '',
  });
  const [savingTelegram, setSavingTelegram] = useState(false);
  const [testingTelegram, setTestingTelegram] = useState(false);
  const [telegramMsg, setTelegramMsg] = useState<{ ok: boolean; message: string } | null>(null);

  // ===== 通知类型开关（飞书 / Telegram 各一个） =====
  // key: 通知类型；value: { feishu, telegram } 是否启用
  const [notifySwitches, setNotifySwitches] = useState<Record<string, { feishu: boolean; telegram: boolean }>>({
    data_collection: { feishu: false, telegram: false },
    hot_alert: { feishu: true, telegram: false },
    login_expired: { feishu: true, telegram: true },
    prediction_update: { feishu: false, telegram: false },
  });

  // 扫码轮询定时器（按平台 id 维护）
  const qrcodeTimersRef = useRef<
    Record<string, { interval: ReturnType<typeof setInterval> | null; timeout: ReturnType<typeof setTimeout> | null }>
  >({});

  const clearQrcodeTimers = useCallback((platformId: string) => {
    const timers = qrcodeTimersRef.current[platformId];
    if (timers) {
      if (timers.interval) clearInterval(timers.interval);
      if (timers.timeout) clearTimeout(timers.timeout);
      delete qrcodeTimersRef.current[platformId];
    }
  }, []);

  // 初始化平台状态
  useEffect(() => {
    const initial: Record<string, PlatformState> = {};
    for (const cfg of PLATFORM_CONFIGS) {
      initial[cfg.id] = {
        connected: false,
        accountId: '',
        accountName: '',
        accountStatus: '',
        authType: cfg.authType,
        tokenExpiresAt: null,
        credentialsMasked: {},
        wizardStep: 0,
        wizardError: null,
        wizardLoading: false,
        cookieInput: '',
        qrcodeSessionId: null,
        qrcodeStatus: null,
        testing: false,
        testResult: null,
      };
    }
    setPlatformStates(initial);

    // 尝试从后端加载已保存的账号
    (async () => {
      setLoadingPlatforms(true);
      try {
        const res = await platformAuthAPI.listAccounts(DEMO_USER_ID);
        const data = res.data as {
          accounts?: Array<Record<string, unknown>>;
        };
        if (data?.accounts) {
          setPlatformStates((prev) => {
            const next = { ...prev };
            for (const acc of data.accounts!) {
              const platform = String(acc.platform || '');
              if (next[platform]) {
                next[platform] = {
                  ...next[platform],
                  connected: true,
                  accountId: String(acc.account_id ?? acc.id ?? ''),
                  accountName: String(acc.account_name ?? ''),
                  accountStatus: String(acc.status ?? acc.account_status ?? 'active'),
                  authType: String(acc.auth_type ?? next[platform].authType),
                  tokenExpiresAt: acc.token_expires_at ? String(acc.token_expires_at) : null,
                  credentialsMasked:
                    (acc.credentials_masked as Record<string, string>) || {},
                };
              }
            }
            return next;
          });
        }
      } catch {
        // 后端未就绪时静默降级
      } finally {
        setLoadingPlatforms(false);
      }
    })();

    // 检测 OAuth 回调 URL 参数
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const oauthStatus = params.get('oauth');
      const oauthPlatform = params.get('platform');
      if (oauthStatus === 'success') {
        const platformName = PLATFORM_CONFIGS.find((c) => c.id === oauthPlatform)?.name;
        setOauthSuccessMsg(platformName ? `${platformName} 授权成功` : '授权成功');
        // 清除 URL 参数，避免刷新重复提示
        const url = new URL(window.location.href);
        url.searchParams.delete('oauth');
        url.searchParams.delete('platform');
        window.history.replaceState({}, '', url.toString());
        setTimeout(() => setOauthSuccessMsg(null), 4000);
      }
    }

    return () => {
      // 组件卸载时清理所有扫码轮询
      for (const platformId of Object.keys(qrcodeTimersRef.current)) {
        const timers = qrcodeTimersRef.current[platformId];
        if (timers) {
          if (timers.interval) clearInterval(timers.interval);
          if (timers.timeout) clearTimeout(timers.timeout);
        }
      }
      qrcodeTimersRef.current = {};
    };
  }, []);

  const handleApiKeyChange = useCallback((key: string, value: string) => {
    setApiKeys((prev) => ({
      ...prev,
      [key]: { ...prev[key], value },
    }));
  }, []);

  const handleSaveKeys = useCallback(async () => {
    setSavingKeys(true);
    setError(null);
    setSavedKeys(false);
    try {
      // 实际应调用后端 API 保存密钥（加密存储）
      // 此处仅做前端模拟
      await new Promise((r) => setTimeout(r, 500));
      setSavedKeys(true);
      setTimeout(() => setSavedKeys(false), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setSavingKeys(false);
    }
  }, []);

  const handleToggleNotification = useCallback((key: string) => {
    setNotifications((prev) =>
      prev.map((n) => (n.key === key ? { ...n, enabled: !n.enabled } : n)),
    );
  }, []);

  const handleIngestStyle = useCallback(async () => {
    if (!styleContent.trim()) {
      setError('请输入风格样本内容');
      return;
    }
    setIngesting(true);
    setError(null);
    setIngestMsg(null);
    try {
      await memoryAPI.ingestStyle(DEMO_USER_ID, styleContent);
      setIngestMsg('风格样本已录入');
      setStyleContent('');
      setTimeout(() => setIngestMsg(null), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : '录入失败');
    } finally {
      setIngesting(false);
    }
  }, [styleContent]);

  // 平台账号向导操作
  const refreshAccounts = useCallback(async () => {
    try {
      const res = await platformAuthAPI.listAccounts(DEMO_USER_ID);
      const data = res.data as { accounts?: Array<Record<string, unknown>> };
      if (data?.accounts) {
        setPlatformStates((prev) => {
          const next = { ...prev };
          // 先重置连接状态
          for (const cfg of PLATFORM_CONFIGS) {
            if (next[cfg.id]) {
              next[cfg.id] = { ...next[cfg.id], connected: false, accountId: '', accountName: '', accountStatus: '' };
            }
          }
          for (const acc of data.accounts!) {
            const platform = String(acc.platform || '');
            if (next[platform]) {
              next[platform] = {
                ...next[platform],
                connected: true,
                accountId: String(acc.account_id ?? acc.id ?? ''),
                accountName: String(acc.account_name ?? ''),
                accountStatus: String(acc.status ?? acc.account_status ?? 'active'),
                tokenExpiresAt: acc.token_expires_at ? String(acc.token_expires_at) : null,
                credentialsMasked: (acc.credentials_masked as Record<string, string>) || {},
              };
            }
          }
          return next;
        });
      }
    } catch {
      // 静默降级
    }
  }, []);

  // 展开/收起向导
  const handleWizardToggle = useCallback((platformId: string) => {
    setPlatformStates((prev) => {
      const cur = prev[platformId];
      if (!cur) return prev;
      const willOpen = cur.wizardStep === 0;
      // 已接入时展开直接到结果页（Step 3），未接入展开到说明页（Step 1）
      const targetStep = willOpen ? (cur.connected ? 3 : 1) : 0;
      return {
        ...prev,
        [platformId]: {
          ...cur,
          wizardStep: targetStep,
          wizardError: null,
          testResult: null,
        },
      };
    });
  }, []);

  // OAuth：开始授权
  const handleOAuthStart = useCallback(async (cfg: PlatformConfig) => {
    setPlatformStates((prev) => ({
      ...prev,
      [cfg.id]: { ...prev[cfg.id], wizardLoading: true, wizardError: null },
    }));
    try {
      const res = await platformAuthAPI.getOAuthUrl(cfg.id, DEMO_USER_ID);
      const data = res.data as { authorize_url: string; state: string };
      if (data.authorize_url) {
        window.location.href = data.authorize_url;
      } else {
        setPlatformStates((prev) => ({
          ...prev,
          [cfg.id]: { ...prev[cfg.id], wizardLoading: false, wizardError: '未获取到授权 URL' },
        }));
      }
    } catch (err) {
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          wizardLoading: false,
          wizardError: err instanceof Error ? err.message : '获取授权 URL 失败',
        },
      }));
    }
  }, []);

  // Cookie 向导：进入粘贴步骤
  const handleCookieNext = useCallback((platformId: string) => {
    setPlatformStates((prev) => ({
      ...prev,
      [platformId]: { ...prev[platformId], wizardStep: 2, wizardError: null },
    }));
  }, []);

  // Cookie：保存并验证
  const handleCookieSave = useCallback(async (cfg: PlatformConfig) => {
    const state = platformStates[cfg.id];
    if (!state) return;
    if (!state.cookieInput.trim()) {
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: { ...prev[cfg.id], wizardError: '请粘贴 Cookies' },
      }));
      return;
    }
    setPlatformStates((prev) => ({
      ...prev,
      [cfg.id]: { ...prev[cfg.id], wizardLoading: true, wizardError: null },
    }));
    try {
      await platformAuthAPI.importCookies(cfg.id, {
        user_id: String(DEMO_USER_ID),
        cookies: state.cookieInput,
        account_name: state.accountName || cfg.name,
      });
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          wizardLoading: false,
          wizardStep: 3,
          wizardError: null,
          testResult: { ok: true, message: 'Cookies 导入成功' },
        },
      }));
      await refreshAccounts();
    } catch (err) {
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          wizardLoading: false,
          wizardStep: 3,
          wizardError: err instanceof Error ? err.message : '导入失败',
          testResult: { ok: false, message: err instanceof Error ? err.message : '导入失败' },
        },
      }));
    }
  }, [platformStates, refreshAccounts]);

  // 扫码：开始
  const startQrcodePolling = useCallback((platformId: string, sessionId: string) => {
    clearQrcodeTimers(platformId);
    const interval = setInterval(async () => {
      try {
        const res = await platformAuthAPI.getQrcodeStatus(sessionId);
        const data = res.data as { status: string; message: string };
        const status = data.status;
        setPlatformStates((prev) => ({
          ...prev,
          [platformId]: {
            ...prev[platformId],
            qrcodeStatus: status,
            wizardError: status === 'error' ? data.message : null,
          },
        }));
        if (status === 'success') {
          clearQrcodeTimers(platformId);
          setPlatformStates((prev) => ({
            ...prev,
            [platformId]: {
              ...prev[platformId],
              wizardStep: 3,
              testResult: { ok: true, message: '扫码登录成功' },
            },
          }));
          await refreshAccounts();
        } else if (status === 'timeout' || status === 'error') {
          clearQrcodeTimers(platformId);
        }
      } catch {
        // 忽略瞬时网络错误，继续轮询
      }
    }, 2000);
    const timeout = setTimeout(() => {
      clearQrcodeTimers(platformId);
      setPlatformStates((prev) => ({
        ...prev,
        [platformId]: {
          ...prev[platformId],
          qrcodeStatus: 'timeout',
          wizardError: '扫码超时，请重试',
        },
      }));
    }, 3 * 60 * 1000);
    qrcodeTimersRef.current[platformId] = { interval, timeout };
  }, [clearQrcodeTimers, refreshAccounts]);

  const handleQrcodeStart = useCallback(async (platformId: string) => {
    setPlatformStates((prev) => ({
      ...prev,
      [platformId]: { ...prev[platformId], wizardLoading: true, wizardError: null },
    }));
    try {
      const res = await platformAuthAPI.startQrcodeLogin(String(DEMO_USER_ID));
      const data = res.data as { session_id: string; message: string };
      setPlatformStates((prev) => ({
        ...prev,
        [platformId]: {
          ...prev[platformId],
          wizardLoading: false,
          wizardStep: 2,
          qrcodeSessionId: data.session_id,
          qrcodeStatus: 'waiting',
          wizardError: null,
        },
      }));
      startQrcodePolling(platformId, data.session_id);
    } catch (err) {
      setPlatformStates((prev) => ({
        ...prev,
        [platformId]: {
          ...prev[platformId],
          wizardLoading: false,
          wizardError: err instanceof Error ? err.message : '启动扫码失败',
        },
      }));
    }
  }, [startQrcodePolling]);

  // 扫码：重试
  const handleQrcodeRetry = useCallback((platformId: string) => {
    clearQrcodeTimers(platformId);
    setPlatformStates((prev) => ({
      ...prev,
      [platformId]: {
        ...prev[platformId],
        wizardStep: 1,
        qrcodeSessionId: null,
        qrcodeStatus: null,
        wizardError: null,
      },
    }));
  }, [clearQrcodeTimers]);

  // 测试连接
  const handleTestConnection = useCallback(async (cfg: PlatformConfig) => {
    const state = platformStates[cfg.id];
    if (!state?.accountId) return;
    setPlatformStates((prev) => ({
      ...prev,
      [cfg.id]: { ...prev[cfg.id], testing: true, testResult: null },
    }));
    try {
      const res = await platformAuthAPI.testConnection(cfg.id, state.accountId);
      const data = res.data as { ok: boolean; message: string };
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          testing: false,
          testResult: { ok: data.ok, message: data.message },
        },
      }));
    } catch (err) {
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          testing: false,
          testResult: { ok: false, message: err instanceof Error ? err.message : '连接失败' },
        },
      }));
    }
  }, [platformStates]);

  // 断开账号
  const handleDisconnect = useCallback(async (cfg: PlatformConfig) => {
    const state = platformStates[cfg.id];
    if (!state?.accountId) return;
    if (!window.confirm(`确定断开 ${cfg.name} 账号「${state.accountName || cfg.name}」吗？`)) return;
    clearQrcodeTimers(cfg.id);
    try {
      await platformAuthAPI.disconnectAccount(state.accountId);
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          connected: false,
          accountId: '',
          accountName: '',
          accountStatus: '',
          tokenExpiresAt: null,
          credentialsMasked: {},
          wizardStep: 0,
          wizardError: null,
          wizardLoading: false,
          cookieInput: '',
          qrcodeSessionId: null,
          qrcodeStatus: null,
          testing: false,
          testResult: null,
        },
      }));
    } catch (err) {
      setPlatformStates((prev) => ({
        ...prev,
        [cfg.id]: {
          ...prev[cfg.id],
          wizardError: err instanceof Error ? err.message : '断开失败',
        },
      }));
    }
  }, [platformStates, clearQrcodeTimers]);

  // 向导完成
  const handleWizardDone = useCallback((platformId: string) => {
    clearQrcodeTimers(platformId);
    setPlatformStates((prev) => ({
      ...prev,
      [platformId]: { ...prev[platformId], wizardStep: 0, wizardError: null, testResult: null },
    }));
  }, [clearQrcodeTimers]);

  // ===== 通知渠道：保存飞书配置 =====
  const handleSaveFeishu = useCallback(async () => {
    if (!feishuConfig.app_id.trim() || !feishuConfig.app_secret.trim()) {
      setFeishuMsg({ ok: false, message: '请填写 APP_ID 和 APP_SECRET' });
      return;
    }
    setSavingFeishu(true);
    setFeishuMsg(null);
    try {
      await notificationAPI.saveFeishuConfig(feishuConfig);
      setFeishuMsg({ ok: true, message: '飞书配置已保存' });
      setTimeout(() => setFeishuMsg(null), 3000);
    } catch (err) {
      setFeishuMsg({
        ok: false,
        message: err instanceof Error ? err.message : '保存失败',
      });
    } finally {
      setSavingFeishu(false);
    }
  }, [feishuConfig]);

  // ===== 通知渠道：测试飞书连接 =====
  const handleTestFeishu = useCallback(async () => {
    setTestingFeishu(true);
    setFeishuMsg(null);
    try {
      const res = await notificationAPI.testFeishu();
      const data = res.data as { ok?: boolean; message?: string };
      setFeishuMsg({
        ok: data?.ok !== false,
        message: data?.message || '连接成功',
      });
    } catch (err) {
      setFeishuMsg({
        ok: false,
        message: err instanceof Error ? err.message : '连接失败',
      });
    } finally {
      setTestingFeishu(false);
    }
  }, []);

  // ===== 通知渠道：保存 Telegram 配置 =====
  const handleSaveTelegram = useCallback(async () => {
    if (!telegramConfig.bot_token.trim() || !telegramConfig.chat_id.trim()) {
      setTelegramMsg({ ok: false, message: '请填写 Bot Token 和 Chat ID' });
      return;
    }
    setSavingTelegram(true);
    setTelegramMsg(null);
    try {
      await notificationAPI.saveTelegramConfig(telegramConfig);
      setTelegramMsg({ ok: true, message: 'Telegram 配置已保存' });
      setTimeout(() => setTelegramMsg(null), 3000);
    } catch (err) {
      setTelegramMsg({
        ok: false,
        message: err instanceof Error ? err.message : '保存失败',
      });
    } finally {
      setSavingTelegram(false);
    }
  }, [telegramConfig]);

  // ===== 通知渠道：测试 Telegram 连接 =====
  const handleTestTelegram = useCallback(async () => {
    setTestingTelegram(true);
    setTelegramMsg(null);
    try {
      const res = await notificationAPI.testTelegram();
      const data = res.data as { ok?: boolean; message?: string };
      setTelegramMsg({
        ok: data?.ok !== false,
        message: data?.message || '连接成功',
      });
    } catch (err) {
      setTelegramMsg({
        ok: false,
        message: err instanceof Error ? err.message : '连接失败',
      });
    } finally {
      setTestingTelegram(false);
    }
  }, []);

  // ===== 通知类型开关切换 =====
  const handleToggleNotifySwitch = useCallback(
    (key: string, channel: 'feishu' | 'telegram') => {
      setNotifySwitches((prev) => ({
        ...prev,
        [key]: { ...prev[key], [channel]: !prev[key][channel] },
      }));
    },
    [],
  );

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
          设置
        </h1>
        <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
          API Key、风格匹配、通知与账号信息
        </p>
        {error && (
          <div
            className="mt-4 rounded-lg border px-3 py-2 text-sm"
            style={{
              borderColor: '#fecaca',
              backgroundColor: '#fef2f2',
              color: '#b91c1c',
            }}
          >
            {error}
          </div>
        )}
      </section>

      {/* API Key 配置 */}
      <section className="card">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          博主自备 API Key
        </h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
          填入你自己的 LLM API Key，系统将优先使用你的 Key 调用模型。密钥将加密存储，不会明文显示。
        </p>
        <div className="mt-4 space-y-3">
          {Object.values(apiKeys).map((conf) => (
            <div key={conf.key}>
              <label
                className="text-xs font-medium"
                style={{ color: 'var(--ink-700)' }}
              >
                {conf.key === 'claude'
                  ? 'Claude (Anthropic)'
                  : conf.key === 'openai'
                    ? 'OpenAI'
                    : 'DeepSeek'}
              </label>
              <input
                type="password"
                value={conf.value}
                onChange={(e) => handleApiKeyChange(conf.key, e.target.value)}
                placeholder={conf.placeholder}
                className="input mt-1"
                autoComplete="off"
              />
            </div>
          ))}
        </div>
        <div className="mt-4 flex justify-end">
          <button
            type="button"
            className="btn-gold"
            onClick={handleSaveKeys}
            disabled={savingKeys}
          >
            {savingKeys ? '保存中...' : savedKeys ? '已保存 ✓' : '保存 API Key'}
          </button>
        </div>
      </section>

      {/* 平台账号接入 */}
      <section className="card">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
              平台账号接入
            </h2>
            <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
              接入你的社交平台账号，Agent 将自动发布内容、回复评论、采集数据
            </p>
          </div>
          {loadingPlatforms && (
            <span className="text-xs" style={{ color: 'var(--ink-400)' }}>加载中...</span>
          )}
        </div>

        {/* OAuth 回调成功提示 */}
        {oauthSuccessMsg && (
          <div
            className="mt-3 rounded-lg border px-3 py-2 text-xs"
            style={{
              borderColor: '#bbf7d0',
              backgroundColor: '#f0fdf4',
              color: '#15803d',
            }}
          >
            ✅ {oauthSuccessMsg}
          </div>
        )}

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {PLATFORM_CONFIGS.map((cfg) => {
            const state = platformStates[cfg.id];
            if (!state) return null;

            // 状态点与文案
            const statusActive = state.connected && (state.accountStatus === 'active' || !state.accountStatus);
            const statusExpired = state.connected && state.accountStatus === 'expired';
            const statusNeedsReauth = state.connected && state.accountStatus === 'needs_reauth';
            const statusError = state.connected && state.accountStatus === 'error';
            let dotColor = 'var(--ink-200)';
            let statusText = '未接入';
            if (statusActive) {
              dotColor = '#22c55e';
              statusText = '已接入';
            } else if (statusExpired) {
              dotColor = '#eab308';
              statusText = '凭证过期';
            } else if (statusNeedsReauth) {
              dotColor = '#ef4444';
              statusText = '需重新授权';
            } else if (statusError) {
              dotColor = '#ef4444';
              statusText = '异常';
            }

            return (
              <div
                key={cfg.id}
                className="rounded-xl border transition-all"
                style={{
                  borderColor: state.connected ? cfg.color + '40' : 'var(--ink-100)',
                  backgroundColor: state.connected ? cfg.color + '08' : 'white',
                }}
              >
                {/* 平台头部 */}
                <div className="flex items-center justify-between p-3">
                  <div className="flex items-center gap-2">
                    <span
                      className="flex h-8 w-8 items-center justify-center rounded-lg text-base"
                      style={{ backgroundColor: cfg.color + '15' }}
                    >
                      {cfg.icon}
                    </span>
                    <div>
                      <div className="text-sm font-semibold" style={{ color: 'var(--ink-900)' }}>
                        {cfg.name}
                      </div>
                      <div className="text-[10px]" style={{ color: 'var(--ink-500)' }}>
                        {state.connected && state.accountName
                          ? `${statusText} · ${state.accountName}`
                          : statusText}
                      </div>
                    </div>
                  </div>
                  <span
                    className="flex h-2 w-2 rounded-full"
                    style={{ backgroundColor: dotColor }}
                    title={statusText}
                  />
                </div>

                {/* 展开/收起按钮 */}
                <button
                  type="button"
                  onClick={() => handleWizardToggle(cfg.id)}
                  className="w-full px-3 pb-2 text-left text-xs font-medium transition-colors hover:opacity-70"
                  style={{ color: state.connected ? cfg.color : 'var(--gold-600)' }}
                >
                  {state.connected ? '管理 ▾' : '去接入 ▾'}
                </button>

                {/* 向导内容 */}
                {state.wizardStep > 0 && (
                  <div className="border-t px-3 py-3" style={{ borderColor: 'var(--ink-100)' }}>
                    {/* 步骤指示器 */}
                    <div className="mb-3 flex items-center gap-1 text-[10px]" style={{ color: 'var(--ink-400)' }}>
                      {cfg.authType === 'oauth' ? (
                        <span>① 授权</span>
                      ) : (
                        <>
                          <span style={{ color: state.wizardStep >= 1 ? 'var(--gold-600)' : undefined }}>① 说明</span>
                          <span>→</span>
                          <span style={{ color: state.wizardStep >= 2 ? 'var(--gold-600)' : undefined }}>② 操作</span>
                          <span>→</span>
                          <span style={{ color: state.wizardStep >= 3 ? 'var(--gold-600)' : undefined }}>③ 结果</span>
                        </>
                      )}
                    </div>

                    {/* 错误提示 */}
                    {state.wizardError && (
                      <div
                        className="mb-2 rounded-lg px-3 py-2 text-xs"
                        style={{ backgroundColor: '#fef2f2', color: '#b91c1c' }}
                      >
                        ❌ {state.wizardError}
                      </div>
                    )}

                    {/* ===== OAuth 向导 ===== */}
                    {cfg.authType === 'oauth' && state.wizardStep === 1 && (
                      <div>
                        <div
                          className="mb-3 rounded-lg p-4 text-center"
                          style={{ backgroundColor: 'var(--gold-50)' }}
                        >
                          <div className="text-2xl mb-2">{cfg.icon}</div>
                          <div className="text-xs font-medium" style={{ color: 'var(--gold-700)' }}>
                            {cfg.name} · OAuth 授权
                          </div>
                          <div className="mt-1 text-[11px] leading-relaxed" style={{ color: 'var(--ink-500)' }}>
                            点击下方按钮将跳转到 {cfg.name} 授权页，完成授权后自动返回本页面。
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn-gold w-full text-xs"
                          onClick={() => handleOAuthStart(cfg)}
                          disabled={state.wizardLoading}
                        >
                          {state.wizardLoading ? '跳转中...' : '开始授权'}
                        </button>
                      </div>
                    )}

                    {/* ===== Cookie 向导 ===== */}
                    {cfg.authType === 'cookies' && state.wizardStep === 1 && (
                      <div>
                        <div
                          className="mb-3 rounded-lg px-3 py-2 text-[11px] leading-relaxed"
                          style={{ backgroundColor: 'var(--ink-50)', color: 'var(--ink-600)' }}
                        >
                          {cfg.helpText}
                        </div>
                        <a
                          href={cfg.helpUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="mb-3 inline-block text-[11px] underline"
                          style={{ color: cfg.color }}
                        >
                          打开 {cfg.name} 登录页 →
                        </a>
                        <div className="mb-3 space-y-1 text-[11px]" style={{ color: 'var(--ink-600)' }}>
                          <div className="font-medium" style={{ color: 'var(--ink-700)' }}>提取 Cookies 步骤：</div>
                          <div>1. 在浏览器登录 {cfg.name}</div>
                          <div>2. 按 F12 打开开发者工具</div>
                          <div>3. 切换到 Application → Cookies</div>
                          <div>4. 复制全部 cookie 内容</div>
                        </div>
                        {cfg.requiredCookies && cfg.requiredCookies.length > 0 && (
                          <div className="mb-3 text-[11px]" style={{ color: 'var(--ink-500)' }}>
                            必须包含的 cookie 键名：
                            <span className="ml-1 font-mono" style={{ color: 'var(--gold-600)' }}>
                              {cfg.requiredCookies.join('、')}
                            </span>
                          </div>
                        )}
                        <button
                          type="button"
                          className="btn-gold w-full text-xs"
                          onClick={() => handleCookieNext(cfg.id)}
                        >
                          我已获取 Cookies，下一步
                        </button>
                      </div>
                    )}

                    {cfg.authType === 'cookies' && state.wizardStep === 2 && (
                      <div>
                        <div className="mb-2">
                          <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                            账号名称
                          </label>
                          <input
                            type="text"
                            value={state.accountName}
                            onChange={(e) =>
                              setPlatformStates((prev) => ({
                                ...prev,
                                [cfg.id]: { ...prev[cfg.id], accountName: e.target.value },
                              }))
                            }
                            placeholder={`我的${cfg.name}号`}
                            className="input mt-1"
                          />
                        </div>
                        <div className="mb-2">
                          <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                            Cookies
                          </label>
                          <textarea
                            value={state.cookieInput}
                            onChange={(e) =>
                              setPlatformStates((prev) => ({
                                ...prev,
                                [cfg.id]: { ...prev[cfg.id], cookieInput: e.target.value },
                              }))
                            }
                            placeholder="粘贴浏览器 cookies，如 key1=value1; key2=value2"
                            rows={4}
                            className="input mt-1 font-mono text-xs"
                          />
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            className="btn-ghost flex-1 text-xs"
                            onClick={() =>
                              setPlatformStates((prev) => ({
                                ...prev,
                                [cfg.id]: { ...prev[cfg.id], wizardStep: 1, wizardError: null },
                              }))
                            }
                          >
                            上一步
                          </button>
                          <button
                            type="button"
                            className="btn-gold flex-1 text-xs"
                            onClick={() => handleCookieSave(cfg)}
                            disabled={state.wizardLoading}
                          >
                            {state.wizardLoading ? '保存中...' : '保存并验证'}
                          </button>
                        </div>
                      </div>
                    )}

                    {/* ===== 扫码向导 ===== */}
                    {cfg.authType === 'qrcode' && state.wizardStep === 1 && (
                      <div>
                        <div
                          className="mb-3 rounded-lg p-4 text-center"
                          style={{ backgroundColor: 'var(--gold-50)' }}
                        >
                          <div className="text-2xl mb-2">📱</div>
                          <div className="text-xs font-medium" style={{ color: 'var(--gold-700)' }}>
                            扫码登录
                          </div>
                          <div className="mt-1 text-[11px] leading-relaxed" style={{ color: 'var(--ink-500)' }}>
                            点击下方按钮开始扫码登录，系统将打开视频号助手页面生成二维码。
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn-gold w-full text-xs"
                          onClick={() => handleQrcodeStart(cfg.id)}
                          disabled={state.wizardLoading}
                        >
                          {state.wizardLoading ? '启动中...' : '开始扫码'}
                        </button>
                      </div>
                    )}

                    {cfg.authType === 'qrcode' && state.wizardStep === 2 && (
                      <div>
                        <div
                          className="mb-3 rounded-lg p-4 text-center"
                          style={{ backgroundColor: 'var(--gold-50)' }}
                        >
                          <div className="text-2xl mb-2">📱</div>
                          <div className="text-xs font-medium" style={{ color: 'var(--gold-700)' }}>
                            请用手机微信扫描视频号助手页面的二维码
                          </div>
                          <div className="mt-2 text-[11px]" style={{ color: 'var(--ink-500)' }}>
                            {state.qrcodeStatus === 'waiting' && '⏳ 等待扫码...'}
                            {state.qrcodeStatus === 'scanned' && '✅ 已扫码，请在手机上确认'}
                            {state.qrcodeStatus === 'success' && '✅ 登录成功'}
                            {state.qrcodeStatus === 'timeout' && '⏱️ 扫码超时，请重试'}
                            {state.qrcodeStatus === 'error' && '❌ 扫码失败'}
                            {!state.qrcodeStatus && '⏳ 等待扫码...'}
                          </div>
                        </div>
                        {(state.qrcodeStatus === 'timeout' || state.qrcodeStatus === 'error') && (
                          <button
                            type="button"
                            className="btn-gold w-full text-xs"
                            onClick={() => handleQrcodeRetry(cfg.id)}
                          >
                            重新扫码
                          </button>
                        )}
                        {state.qrcodeStatus !== 'timeout' &&
                          state.qrcodeStatus !== 'error' &&
                          state.qrcodeStatus !== 'success' && (
                            <button
                              type="button"
                              className="btn-ghost w-full text-xs"
                              onClick={() => handleQrcodeRetry(cfg.id)}
                            >
                              取消
                            </button>
                          )}
                      </div>
                    )}

                    {/* ===== 结果页（Step 3，Cookie / 扫码 / 已接入管理） ===== */}
                    {state.wizardStep === 3 && (
                      <div>
                        {/* 已接入账号信息 */}
                        {state.connected && (
                          <div className="mb-3 space-y-1.5 text-[11px]">
                            <div className="flex justify-between">
                              <span style={{ color: 'var(--ink-500)' }}>账号名称</span>
                              <span style={{ color: 'var(--ink-900)' }}>{state.accountName || cfg.name}</span>
                            </div>
                            <div className="flex justify-between">
                              <span style={{ color: 'var(--ink-500)' }}>状态</span>
                              <span style={{ color: dotColor }}>{statusText}</span>
                            </div>
                            {state.tokenExpiresAt && (
                              <div className="flex justify-between">
                                <span style={{ color: 'var(--ink-500)' }}>凭证到期</span>
                                <span style={{ color: 'var(--ink-700)' }}>{state.tokenExpiresAt}</span>
                              </div>
                            )}
                            {Object.keys(state.credentialsMasked).length > 0 && (
                              <div className="flex justify-between">
                                <span style={{ color: 'var(--ink-500)' }}>凭证</span>
                                <span className="font-mono" style={{ color: 'var(--ink-700)' }}>
                                  {Object.entries(state.credentialsMasked)
                                    .map(([k, v]) => `${k}=${v}`)
                                    .join('; ')}
                                </span>
                              </div>
                            )}
                          </div>
                        )}

                        {/* 测试结果 */}
                        {state.testResult && (
                          <div
                            className="mb-2 rounded-lg px-3 py-2 text-xs"
                            style={{
                              backgroundColor: state.testResult.ok ? '#f0fdf4' : '#fef2f2',
                              color: state.testResult.ok ? '#15803d' : '#b91c1c',
                            }}
                          >
                            {state.testResult.ok ? '✅ ' : '❌ '}
                            {state.testResult.message}
                          </div>
                        )}

                        {/* 操作按钮 */}
                        <div className="flex flex-wrap gap-2">
                          {state.connected && (
                            <button
                              type="button"
                              className="btn-ghost flex-1 text-xs"
                              onClick={() => handleTestConnection(cfg)}
                              disabled={state.testing}
                            >
                              {state.testing ? '测试中...' : '测试连接'}
                            </button>
                          )}
                          {!state.connected && cfg.authType === 'cookies' && (
                            <button
                              type="button"
                              className="btn-ghost flex-1 text-xs"
                              onClick={() =>
                                setPlatformStates((prev) => ({
                                  ...prev,
                                  [cfg.id]: { ...prev[cfg.id], wizardStep: 1, wizardError: null, testResult: null },
                                }))
                              }
                            >
                              重新导入
                            </button>
                          )}
                          {!state.connected && cfg.authType === 'qrcode' && (
                            <button
                              type="button"
                              className="btn-ghost flex-1 text-xs"
                              onClick={() => handleQrcodeRetry(cfg.id)}
                            >
                              重新扫码
                            </button>
                          )}
                          {state.connected && (
                            <button
                              type="button"
                              className="btn-ghost flex-1 text-xs"
                              onClick={() =>
                                setPlatformStates((prev) => ({
                                  ...prev,
                                  [cfg.id]: { ...prev[cfg.id], wizardStep: 1, wizardError: null, testResult: null },
                                }))
                              }
                            >
                              重新接入
                            </button>
                          )}
                          {state.connected && (
                            <button
                              type="button"
                              className="btn-ghost text-xs"
                              style={{ borderColor: '#fecaca', color: '#b91c1c' }}
                              onClick={() => handleDisconnect(cfg)}
                            >
                              断开
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn-gold flex-1 text-xs"
                            onClick={() => handleWizardDone(cfg.id)}
                          >
                            完成
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* 通知渠道 */}
      <section className="card">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          通知渠道
        </h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
          配置飞书与 Telegram，用于接收数据采集、爆款告警等推送通知
        </p>

        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* ===== 飞书配置卡片 ===== */}
          <div
            className="rounded-xl border p-4"
            style={{ borderColor: 'var(--gold-200)', backgroundColor: 'var(--gold-50)' }}
          >
            <div className="mb-3 flex items-center gap-2">
              <span
                className="flex h-8 w-8 items-center justify-center rounded-lg text-base"
                style={{ backgroundColor: 'var(--gold-100)' }}
              >
                🐦
              </span>
              <div>
                <div className="text-sm font-semibold" style={{ color: 'var(--ink-900)' }}>
                  飞书
                </div>
                <div className="text-[10px]" style={{ color: 'var(--ink-500)' }}>
                  多维表格推送 · 应用凭证
                </div>
              </div>
            </div>

            <div className="space-y-3">
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  APP_ID
                </label>
                <input
                  type="text"
                  value={feishuConfig.app_id}
                  onChange={(e) => setFeishuConfig((prev) => ({ ...prev, app_id: e.target.value }))}
                  placeholder="cli_xxxxxx"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  APP_SECRET
                </label>
                <input
                  type="password"
                  value={feishuConfig.app_secret}
                  onChange={(e) => setFeishuConfig((prev) => ({ ...prev, app_secret: e.target.value }))}
                  placeholder="应用密钥"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  BASE_TOKEN
                </label>
                <input
                  type="text"
                  value={feishuConfig.base_token}
                  onChange={(e) => setFeishuConfig((prev) => ({ ...prev, base_token: e.target.value }))}
                  placeholder="多维表格 Base Token"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  TABLE_OVERVIEW
                </label>
                <input
                  type="text"
                  value={feishuConfig.table_overview}
                  onChange={(e) => setFeishuConfig((prev) => ({ ...prev, table_overview: e.target.value }))}
                  placeholder="视频数据总览表 ID"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  TABLE_TRACKING
                </label>
                <input
                  type="text"
                  value={feishuConfig.table_tracking}
                  onChange={(e) => setFeishuConfig((prev) => ({ ...prev, table_tracking: e.target.value }))}
                  placeholder="追踪视频时间序列表 ID"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>

              {/* 帮助提示 */}
              <div className="text-[11px] leading-relaxed" style={{ color: 'var(--ink-500)' }}>
                凭证获取请参考
                <a
                  href="https://open.feishu.cn/app"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="ml-1 underline"
                  style={{ color: 'var(--gold-600)' }}
                >
                  飞书开放平台 →
                </a>
              </div>

              {/* 提示信息 */}
              {feishuMsg && (
                <div
                  className="rounded-lg px-3 py-2 text-xs"
                  style={{
                    backgroundColor: feishuMsg.ok ? '#f0fdf4' : '#fef2f2',
                    color: feishuMsg.ok ? '#15803d' : '#b91c1c',
                  }}
                >
                  {feishuMsg.ok ? '✅ ' : '❌ '}
                  {feishuMsg.message}
                </div>
              )}

              {/* 操作按钮 */}
              <div className="flex gap-2">
                <button
                  type="button"
                  className="btn-gold flex-1 text-xs"
                  onClick={handleSaveFeishu}
                  disabled={savingFeishu}
                >
                  {savingFeishu ? '保存中...' : '保存配置'}
                </button>
                <button
                  type="button"
                  className="btn-ghost flex-1 text-xs"
                  onClick={handleTestFeishu}
                  disabled={testingFeishu}
                >
                  {testingFeishu ? '测试中...' : '测试连接'}
                </button>
              </div>
            </div>
          </div>

          {/* ===== Telegram 配置卡片 ===== */}
          <div
            className="rounded-xl border p-4"
            style={{ borderColor: 'var(--gold-200)', backgroundColor: 'var(--gold-50)' }}
          >
            <div className="mb-3 flex items-center gap-2">
              <span
                className="flex h-8 w-8 items-center justify-center rounded-lg text-base"
                style={{ backgroundColor: 'var(--gold-100)' }}
              >
                ✈️
              </span>
              <div>
                <div className="text-sm font-semibold" style={{ color: 'var(--ink-900)' }}>
                  Telegram
                </div>
                <div className="text-[10px]" style={{ color: 'var(--ink-500)' }}>
                  Bot 推送 · 消息通知
                </div>
              </div>
            </div>

            <div className="space-y-3">
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  Bot Token
                </label>
                <input
                  type="password"
                  value={telegramConfig.bot_token}
                  onChange={(e) => setTelegramConfig((prev) => ({ ...prev, bot_token: e.target.value }))}
                  placeholder="123456:ABC-DEF..."
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>
              <div>
                <label className="text-xs font-medium" style={{ color: 'var(--ink-700)' }}>
                  Chat ID
                </label>
                <input
                  type="text"
                  value={telegramConfig.chat_id}
                  onChange={(e) => setTelegramConfig((prev) => ({ ...prev, chat_id: e.target.value }))}
                  placeholder="接收消息的会话 ID"
                  className="input mt-1"
                  autoComplete="off"
                />
              </div>

              {/* 帮助提示 */}
              <div className="text-[11px] leading-relaxed" style={{ color: 'var(--ink-500)' }}>
                通过
                <a
                  href="https://t.me/BotFather"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mx-1 underline"
                  style={{ color: 'var(--gold-600)' }}
                >
                  @BotFather
                </a>
                创建 Bot 获取 Token，并向 Bot 发送消息后获取 Chat ID
              </div>

              {/* 提示信息 */}
              {telegramMsg && (
                <div
                  className="rounded-lg px-3 py-2 text-xs"
                  style={{
                    backgroundColor: telegramMsg.ok ? '#f0fdf4' : '#fef2f2',
                    color: telegramMsg.ok ? '#15803d' : '#b91c1c',
                  }}
                >
                  {telegramMsg.ok ? '✅ ' : '❌ '}
                  {telegramMsg.message}
                </div>
              )}

              {/* 操作按钮 */}
              <div className="flex gap-2">
                <button
                  type="button"
                  className="btn-gold flex-1 text-xs"
                  onClick={handleSaveTelegram}
                  disabled={savingTelegram}
                >
                  {savingTelegram ? '保存中...' : '保存配置'}
                </button>
                <button
                  type="button"
                  className="btn-ghost flex-1 text-xs"
                  onClick={handleTestTelegram}
                  disabled={testingTelegram}
                >
                  {testingTelegram ? '测试中...' : '测试连接'}
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* ===== 通知类型开关区域 ===== */}
        <div className="mt-5">
          <h3 className="text-xs font-semibold" style={{ color: 'var(--ink-700)' }}>
            通知类型
          </h3>
          <p className="mt-1 text-[11px]" style={{ color: 'var(--ink-500)' }}>
            为每种通知类型选择推送渠道（飞书 / Telegram）
          </p>

          <div className="mt-3 overflow-hidden rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            {/* 表头 */}
            <div
              className="grid grid-cols-12 gap-2 px-4 py-2 text-[11px] font-medium"
              style={{ backgroundColor: 'var(--ink-50)', color: 'var(--ink-500)' }}
            >
              <div className="col-span-6">通知类型</div>
              <div className="col-span-3 text-center">飞书</div>
              <div className="col-span-3 text-center">Telegram</div>
            </div>

            {/* 数据采集结果 */}
            <div className="grid grid-cols-12 items-center gap-2 border-t px-4 py-3" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="col-span-6">
                <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>数据采集结果</div>
                <div className="mt-0.5 text-[11px]" style={{ color: 'var(--ink-500)' }}>视频数据采集完成后推送</div>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.data_collection.feishu}
                  onClick={() => handleToggleNotifySwitch('data_collection', 'feishu')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.data_collection.feishu ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.data_collection.feishu ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.data_collection.telegram}
                  onClick={() => handleToggleNotifySwitch('data_collection', 'telegram')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.data_collection.telegram ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.data_collection.telegram ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
            </div>

            {/* 爆款告警 */}
            <div className="grid grid-cols-12 items-center gap-2 border-t px-4 py-3" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="col-span-6">
                <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>爆款告警</div>
                <div className="mt-0.5 text-[11px]" style={{ color: 'var(--ink-500)' }}>内容互动率超过阈值时立即推送</div>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.hot_alert.feishu}
                  onClick={() => handleToggleNotifySwitch('hot_alert', 'feishu')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.hot_alert.feishu ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.hot_alert.feishu ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.hot_alert.telegram}
                  onClick={() => handleToggleNotifySwitch('hot_alert', 'telegram')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.hot_alert.telegram ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.hot_alert.telegram ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
            </div>

            {/* 登录态过期 */}
            <div className="grid grid-cols-12 items-center gap-2 border-t px-4 py-3" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="col-span-6">
                <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>登录态过期</div>
                <div className="mt-0.5 text-[11px]" style={{ color: 'var(--ink-500)' }}>平台账号凭证过期需重新授权时推送</div>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.login_expired.feishu}
                  onClick={() => handleToggleNotifySwitch('login_expired', 'feishu')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.login_expired.feishu ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.login_expired.feishu ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.login_expired.telegram}
                  onClick={() => handleToggleNotifySwitch('login_expired', 'telegram')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.login_expired.telegram ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.login_expired.telegram ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
            </div>

            {/* 预测更新 */}
            <div className="grid grid-cols-12 items-center gap-2 border-t px-4 py-3" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="col-span-6">
                <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>预测更新</div>
                <div className="mt-0.5 text-[11px]" style={{ color: 'var(--ink-500)' }}>视频增长预测结果更新时推送</div>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.prediction_update.feishu}
                  onClick={() => handleToggleNotifySwitch('prediction_update', 'feishu')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.prediction_update.feishu ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.prediction_update.feishu ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
              <div className="col-span-3 flex justify-center">
                <button
                  type="button"
                  role="switch"
                  aria-checked={notifySwitches.prediction_update.telegram}
                  onClick={() => handleToggleNotifySwitch('prediction_update', 'telegram')}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{ backgroundColor: notifySwitches.prediction_update.telegram ? 'var(--gold-400)' : 'var(--ink-300)' }}
                >
                  <span className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${notifySwitches.prediction_update.telegram ? 'translate-x-6' : 'translate-x-1'}`} />
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 风格匹配 */}
      <section className="card">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
              风格匹配
            </h2>
            <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
              开启后，Agent 生成内容时会模仿你的历史风格
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={styleMatch}
            onClick={() => setStyleMatch(!styleMatch)}
            className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
            style={{
              backgroundColor: styleMatch ? 'var(--gold-400)' : 'var(--ink-300)',
            }}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                styleMatch ? 'translate-x-6' : 'translate-x-1'
              }`}
            />
          </button>
        </div>

        {styleMatch && (
          <div className="mt-4 space-y-2">
            <label
              className="text-xs font-medium"
              style={{ color: 'var(--ink-700)' }}
            >
              录入风格样本（粘贴一段你写过的内容）
            </label>
            <textarea
              value={styleContent}
              onChange={(e) => setStyleContent(e.target.value)}
              rows={5}
              className="input"
              placeholder="粘贴一段你已发布的内容，Agent 会学习你的语气、句式、用词偏好..."
            />
            <div className="flex items-center justify-between">
              {ingestMsg && (
                <span
                  className="text-xs font-medium"
                  style={{ color: 'var(--gold-600)' }}
                >
                  {ingestMsg}
                </span>
              )}
              <button
                type="button"
                className="btn-ghost ml-auto"
                onClick={handleIngestStyle}
                disabled={ingesting}
              >
                {ingesting ? '录入中...' : '录入风格样本'}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* 通知设置 */}
      <section className="card">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          通知设置
        </h2>
        <div className="mt-3 space-y-3">
          {notifications.map((n) => (
            <div
              key={n.key}
              className="flex items-center justify-between rounded-lg border px-4 py-3"
              style={{ borderColor: 'var(--ink-100)' }}
            >
              <div>
                <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>
                  {n.label}
                </div>
                <div className="mt-0.5 text-xs" style={{ color: 'var(--ink-500)' }}>
                  {n.desc}
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={n.enabled}
                onClick={() => handleToggleNotification(n.key)}
                className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                style={{
                  backgroundColor: n.enabled
                    ? 'var(--gold-400)'
                    : 'var(--ink-300)',
                }}
              >
                <span
                  className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                    n.enabled ? 'translate-x-6' : 'translate-x-1'
                  }`}
                />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* 账号信息 */}
      <section className="card">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          账号信息
        </h2>
        <div className="mt-3 space-y-3 text-sm">
          <div className="flex justify-between">
            <span style={{ color: 'var(--ink-500)' }}>用户 ID</span>
            <span style={{ color: 'var(--ink-900)' }}>{DEMO_USER_ID}</span>
          </div>
          <div className="flex justify-between">
            <span style={{ color: 'var(--ink-500)' }}>账号类型</span>
            <span className="tag tag-gold">博主</span>
          </div>
          <div className="flex justify-between">
            <span style={{ color: 'var(--ink-500)' }}>套餐</span>
            <span style={{ color: 'var(--ink-900)' }}>免费版</span>
          </div>
          <div className="flex justify-between">
            <span style={{ color: 'var(--ink-500)' }}>注册时间</span>
            <span style={{ color: 'var(--ink-900)' }}>2026-06-01</span>
          </div>
        </div>
        <div className="mt-4 flex gap-2">
          <button type="button" className="btn-ghost">
            修改密码
          </button>
          <button
            type="button"
            className="btn-ghost"
            style={{ borderColor: '#fecaca', color: '#b91c1c' }}
          >
            退出登录
          </button>
        </div>
      </section>
    </div>
  );
}
