'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAppStore } from '@/lib/store';
import { workflowAPI } from '@/lib/api';
import StatusBadge from '@/components/StatusBadge';
import type { DistributionOutput, PlatformName, PublishPlanItem } from '@/types';

const PLATFORM_LABEL: Record<PlatformName, string> = {
  wechat: '公众号',
  xiaohongshu: '小红书',
  bilibili: 'B站',
  douyin: '抖音',
  weibo: '微博',
  shipinhao: '视频号',
};

const STATUS_LABEL: Record<PublishPlanItem['status'], string> = {
  pending: '待发布',
  scheduled: '已排期',
  published: '已发布',
  failed: '失败',
};

// 演示数据
const DEMO_DISTRIBUTION: DistributionOutput = {
  plans: [
    {
      platform: 'xiaohongshu',
      display_name: '小红书',
      best_time: '2026-06-17 12:30',
      content_summary: 'AI编程助手横评 - 小红书图文版',
      status: 'scheduled',
    },
    {
      platform: 'wechat',
      display_name: '公众号',
      best_time: '2026-06-17 20:00',
      content_summary: 'AI编程助手横评 - 公众号长文版',
      status: 'pending',
    },
    {
      platform: 'bilibili',
      display_name: 'B站',
      best_time: '2026-06-18 19:00',
      content_summary: 'AI编程助手横评 - B站视频版',
      status: 'pending',
    },
    {
      platform: 'douyin',
      display_name: '抖音',
      best_time: '2026-06-18 21:00',
      content_summary: 'AI编程助手横评 - 抖音短视频版',
      status: 'pending',
    },
  ],
  auto_skip_approval: false,
  generated_at: new Date().toISOString(),
};

export default function PublishPlanPage() {
  const workflowId = useAppStore((s) => s.workflowId);
  const outputs = useAppStore((s) => s.outputs);
  const updateOutput = useAppStore((s) => s.updateOutput);
  const setStage = useAppStore((s) => s.setStage);
  const setLoading = useAppStore((s) => s.setLoading);
  const setError = useAppStore((s) => s.setError);
  const loading = useAppStore((s) => s.loading);
  const error = useAppStore((s) => s.error);

  const [autoSkip, setAutoSkip] = useState(false);

  useEffect(() => {
    if (!outputs.distribution) {
      updateOutput('distribution', DEMO_DISTRIBUTION);
      setAutoSkip(DEMO_DISTRIBUTION.auto_skip_approval ?? false);
    } else {
      setAutoSkip(outputs.distribution.auto_skip_approval ?? false);
    }
    setStage('distribution', 'awaiting_approval');
  }, [outputs.distribution, updateOutput, setStage]);

  const distribution = outputs.distribution ?? DEMO_DISTRIBUTION;

  // 按时间排序
  const sortedPlans = useMemo(
    () =>
      [...distribution.plans].sort((a, b) =>
        a.best_time.localeCompare(b.best_time),
      ),
    [distribution.plans],
  );

  const handleAutoSkipChange = useCallback(
    (value: boolean) => {
      setAutoSkip(value);
      updateOutput('distribution', {
        ...distribution,
        auto_skip_approval: value,
      });
    },
    [distribution, updateOutput],
  );

  const handleApprove = useCallback(async () => {
    if (!workflowId) {
      setError('请先在 Dashboard 启动工作流');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await workflowAPI.approve(workflowId, 'approve', undefined, {
        auto_skip_approval: autoSkip,
      });
      setStage('interaction', 'running');
    } catch (err) {
      setError(err instanceof Error ? err.message : '确认失败');
    } finally {
      setLoading(false);
    }
  }, [workflowId, autoSkip, setLoading, setError, setStage]);

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
                发布计划
              </h1>
              <StatusBadge status="awaiting_approval" />
            </div>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              共 {sortedPlans.length} 条发布计划，按最佳发布时间排序
            </p>
          </div>
          <button
            type="button"
            className="btn-gold"
            onClick={handleApprove}
            disabled={loading}
          >
            {loading ? '提交中...' : '确认发布计划'}
          </button>
        </div>

        {/* 全自动跳过审批开关 */}
        <div
          className="mt-4 flex items-center justify-between rounded-lg border px-4 py-3"
          style={{ borderColor: 'var(--ink-100)', backgroundColor: 'var(--ink-50)' }}
        >
          <div>
            <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>
              全自动跳过审批
            </div>
            <div className="mt-0.5 text-xs" style={{ color: 'var(--ink-500)' }}>
              开启后，后续发布计划将自动执行，无需人工确认
            </div>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={autoSkip}
            onClick={() => handleAutoSkipChange(!autoSkip)}
            className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
            style={{
              backgroundColor: autoSkip ? 'var(--gold-400)' : 'var(--ink-300)',
            }}
          >
            <span
              className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                autoSkip ? 'translate-x-6' : 'translate-x-1'
              }`}
            />
          </button>
        </div>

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

      {/* 时间线视图 */}
      <section className="card">
        <h2 className="mb-4 text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          时间线
        </h2>
        <div className="relative">
          {/* 竖线 */}
          <div
            className="absolute left-3 top-2 bottom-2 w-0.5"
            style={{ backgroundColor: 'var(--ink-100)' }}
          />
          <ul className="space-y-5">
            {sortedPlans.map((plan) => (
              <li key={`${plan.platform}-${plan.best_time}`} className="relative pl-10">
                {/* 圆点 */}
                <div
                  className="absolute left-1.5 top-1 h-3 w-3 rounded-full border-2"
                  style={{
                    backgroundColor:
                      plan.status === 'published'
                        ? 'var(--gold-400)'
                        : plan.status === 'scheduled'
                          ? 'var(--gold-300)'
                          : 'white',
                    borderColor: 'var(--gold-400)',
                  }}
                />
                <div
                  className="rounded-lg border p-4"
                  style={{ borderColor: 'var(--ink-100)' }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span
                        className="text-sm font-semibold"
                        style={{ color: 'var(--ink-900)' }}
                      >
                        {PLATFORM_LABEL[plan.platform]}
                      </span>
                      <span className="tag tag-gold">
                        {plan.best_time}
                      </span>
                    </div>
                    <StatusBadge
                      status={
                        plan.status === 'published'
                          ? 'completed'
                          : plan.status === 'scheduled'
                            ? 'approved'
                            : plan.status === 'failed'
                              ? 'rejected'
                              : 'pending'
                      }
                    />
                  </div>
                  <div
                    className="mt-2 text-sm"
                    style={{ color: 'var(--ink-700)' }}
                  >
                    {plan.content_summary}
                  </div>
                  <div
                    className="mt-1 text-xs"
                    style={{ color: 'var(--ink-500)' }}
                  >
                    状态：{STATUS_LABEL[plan.status]}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}
