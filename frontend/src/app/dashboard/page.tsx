'use client';

import { useCallback, useEffect } from 'react';
import Link from 'next/link';
import { useAppStore } from '@/lib/store';
import { workflowAPI } from '@/lib/api';
import StageProgress from '@/components/StageProgress';
import StatusBadge from '@/components/StatusBadge';
import type { Stage, StageStatus } from '@/types';

const STAGE_META: Record<
  Exclude<Stage, 'completed'>,
  { label: string; desc: string; href: string }
> = {
  topic: { label: '选题', desc: '热点挖掘与选题建议', href: '/topic-approval' },
  creation: { label: '创作', desc: '多平台内容生成', href: '/content-review' },
  distribution: { label: '分发', desc: '发布计划与排期', href: '/publish-plan' },
  interaction: { label: '互动', desc: '评论自动回复', href: '/dashboard' },
  monetization: { label: '变现', desc: '商务合作匹配', href: '/dashboard' },
  review: { label: '复盘', desc: '数据归因与建议', href: '/review' },
};

const STAGE_ORDER: Stage[] = [
  'topic',
  'creation',
  'distribution',
  'interaction',
  'monetization',
  'review',
];

// 模拟用户 ID（实际应从登录态获取）
const DEMO_USER_ID = 1;

function summarizeOutput(stage: Stage, outputs: ReturnType<typeof useAppStore.getState>['outputs']): string {
  switch (stage) {
    case 'topic':
      return outputs.topic
        ? `共 ${outputs.topic.topics.length} 个选题`
        : '尚未生成';
    case 'creation':
      return outputs.creation
        ? `${outputs.creation.contents.length} 个平台版本`
        : '尚未生成';
    case 'distribution':
      return outputs.distribution
        ? `${outputs.distribution.plans.length} 条发布计划`
        : '尚未生成';
    case 'interaction':
      return outputs.interaction
        ? `已处理 ${outputs.interaction.handled_comments} 条评论`
        : '尚未生成';
    case 'monetization':
      return outputs.monetization
        ? `${outputs.monetization.opportunities.length} 个商务机会`
        : '尚未生成';
    case 'review':
      return outputs.review
        ? `${outputs.review.hot_contents.length} 条爆款`
        : '尚未生成';
    default:
      return '';
  }
}

export default function DashboardPage() {
  const workflowId = useAppStore((s) => s.workflowId);
  const currentStage = useAppStore((s) => s.currentStage);
  const stageStatus = useAppStore((s) => s.stageStatus);
  const outputs = useAppStore((s) => s.outputs);
  const setWorkflow = useAppStore((s) => s.setWorkflow);
  const setLoading = useAppStore((s) => s.setLoading);
  const setError = useAppStore((s) => s.setError);
  const loading = useAppStore((s) => s.loading);
  const error = useAppStore((s) => s.error);

  const startWorkflow = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await workflowAPI.start(DEMO_USER_ID);
      setWorkflow({
        workflowId: res.data.workflow_id,
        currentStage: 'topic',
        stageStatus: 'running',
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : '启动工作流失败');
    } finally {
      setLoading(false);
    }
  }, [setWorkflow, setLoading, setError]);

  // 拉取工作流状态（如果有 workflowId）
  const refreshStatus = useCallback(async () => {
    if (!workflowId) return;
    try {
      const res = await workflowAPI.getStatus(workflowId);
      const wf = res.data;
      setWorkflow({
        currentStage: (wf.current_stage as Stage) ?? null,
        stageStatus: (wf.status as StageStatus) ?? null,
      });
    } catch {
      // 静默失败：避免轮询刷屏
    }
  }, [workflowId, setWorkflow]);

  useEffect(() => {
    refreshStatus();
    const timer = setInterval(refreshStatus, 15000);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  const pendingApproval = stageStatus === 'awaiting_approval';

  return (
    <div className="space-y-6">
      {/* 顶部状态卡 */}
      <section className="card">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
                工作流 Dashboard
              </h1>
              <StatusBadge status={stageStatus} />
            </div>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              {workflowId
                ? `工作流 ID：${workflowId}`
                : '尚未启动工作流，点击右侧按钮开始'}
            </p>
          </div>
          <button
            type="button"
            className="btn-gold"
            onClick={startWorkflow}
            disabled={loading}
          >
            {loading ? '启动中...' : '启动新工作流'}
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

        {workflowId && (
          <div className="mt-6">
            <div
              className="mb-3 text-xs font-medium"
              style={{ color: 'var(--ink-500)' }}
            >
              当前阶段：{currentStage ?? '—'}
            </div>
            <StageProgress
              currentStage={currentStage}
              stageStatus={stageStatus}
            />
          </div>
        )}
      </section>

      {/* 待审批高亮提示 */}
      {pendingApproval && (
        <section
          className="card-highlight"
          style={{ borderColor: 'var(--gold-400)' }}
        >
          <div className="flex items-center justify-between">
            <div>
              <div
                className="text-sm font-semibold"
                style={{ color: 'var(--gold-600)' }}
              >
                ⚠ 有任务待你审批
              </div>
              <div className="mt-1 text-sm" style={{ color: 'var(--ink-700)' }}>
                当前阶段「{currentStage ? STAGE_META[currentStage as Exclude<Stage, 'completed'>]?.label : ''}」需要你的确认才能继续。
              </div>
            </div>
            {currentStage && currentStage !== 'completed' && (
              <Link
                href={STAGE_META[currentStage as Exclude<Stage, 'completed'>]?.href ?? '/dashboard'}
                className="btn-gold"
              >
                去审批
              </Link>
            )}
          </div>
        </section>
      )}

      {/* 六大环节卡片网格 */}
      <section>
        <h2 className="mb-3 text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          六大环节
        </h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {STAGE_ORDER.map((stage) => {
            const meta = STAGE_META[stage as Exclude<Stage, 'completed'>];
            const output = outputs[stage as keyof typeof outputs];
            const hasOutput = !!output;
            const isCurrent = currentStage === stage;
            return (
              <Link
                key={stage}
                href={meta.href}
                className={`card block ${isCurrent ? 'card-highlight' : ''}`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <div className="text-base font-semibold" style={{ color: 'var(--ink-900)' }}>
                      {meta.label}
                    </div>
                    <div className="mt-0.5 text-xs" style={{ color: 'var(--ink-500)' }}>
                      {meta.desc}
                    </div>
                  </div>
                  <StatusBadge
                    status={
                      hasOutput
                        ? 'completed'
                        : isCurrent
                          ? (stageStatus ?? 'running')
                          : 'pending'
                    }
                  />
                </div>
                <div
                  className="mt-4 rounded-lg bg-gray-50 px-3 py-2 text-xs"
                  style={{ color: 'var(--ink-700)' }}
                >
                  {summarizeOutput(stage, outputs)}
                </div>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
