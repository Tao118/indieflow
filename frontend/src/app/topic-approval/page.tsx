'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAppStore } from '@/lib/store';
import { workflowAPI } from '@/lib/api';
import StatusBadge from '@/components/StatusBadge';
import type { TopicItem, TopicOutput } from '@/types';

// 演示数据：当后端未返回时使用，便于 UI 预览
const DEMO_TOPICS: TopicOutput = {
  topics: [
    {
      id: 't1',
      title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
      type: '测评',
      heat: 92,
      competition: 'medium',
      angle: '从独立开发者视角，对比真实项目中的效率提升',
      script_framework: '开场痛点 → 三款工具实测 → 数据对比 → 选型建议',
    },
    {
      id: 't2',
      title: '我用 AI 数字员工月入 5 万的全流程拆解',
      type: '经验分享',
      heat: 88,
      competition: 'low',
      angle: '从 0 到 1 搭建自动化内容生产线',
      script_framework: '背景 → 系统架构 → 各环节产出 → 收益数据',
    },
    {
      id: 't3',
      title: '小红书爆款笔记的 7 个隐藏规律',
      type: '干货',
      heat: 95,
      competition: 'high',
      angle: '基于 1000 篇爆款笔记的数据分析',
      script_framework: '数据来源 → 7 个规律逐一拆解 → 实操清单',
    },
  ],
  generated_at: new Date().toISOString(),
};

const COMPETITION_LABEL: Record<TopicItem['competition'], string> = {
  low: '低',
  medium: '中',
  high: '高',
};

const COMPETITION_COLOR: Record<TopicItem['competition'], string> = {
  low: '#16a34a',
  medium: '#d97706',
  high: '#dc2626',
};

export default function TopicApprovalPage() {
  const workflowId = useAppStore((s) => s.workflowId);
  const outputs = useAppStore((s) => s.outputs);
  const updateOutput = useAppStore((s) => s.updateOutput);
  const setStage = useAppStore((s) => s.setStage);
  const setLoading = useAppStore((s) => s.setLoading);
  const setError = useAppStore((s) => s.setError);
  const loading = useAppStore((s) => s.loading);
  const error = useAppStore((s) => s.error);

  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState('');

  // 初始化选题数据：优先使用 store 中已有，否则用演示数据
  useEffect(() => {
    if (!outputs.topic) {
      updateOutput('topic', DEMO_TOPICS);
    }
    setStage('topic', 'awaiting_approval');
  }, [outputs.topic, updateOutput, setStage]);

  const topics = useMemo<TopicItem[]>(
    () => outputs.topic?.topics ?? [],
    [outputs.topic],
  );

  const toggleSelect = useCallback((id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const handleApprove = useCallback(
    async (ids: string[]) => {
      if (!workflowId) {
        setError('请先在 Dashboard 启动工作流');
        return;
      }
      setLoading(true);
      setError(null);
      try {
        await workflowAPI.approve(workflowId, 'approve', undefined, {
          selected_topic_ids: ids,
        });
        // 进入下一阶段
        setStage('creation', 'running');
        setSelected(new Set());
      } catch (err) {
        setError(err instanceof Error ? err.message : '审批失败');
      } finally {
        setLoading(false);
      }
    },
    [workflowId, setLoading, setError, setStage],
  );

  const handleReject = useCallback(
    async (id: string) => {
      if (!workflowId) {
        setError('请先在 Dashboard 启动工作流');
        return;
      }
      if (!feedback.trim()) {
        setError('请填写拒绝反馈');
        return;
      }
      setLoading(true);
      setError(null);
      try {
        await workflowAPI.approve(workflowId, 'reject', feedback, {
          rejected_topic_id: id,
        });
        // 从列表中移除被拒绝的选题
        if (outputs.topic) {
          updateOutput('topic', {
            ...outputs.topic,
            topics: outputs.topic.topics.filter((t) => t.id !== id),
          });
        }
        setRejectingId(null);
        setFeedback('');
      } catch (err) {
        setError(err instanceof Error ? err.message : '拒绝失败');
      } finally {
        setLoading(false);
      }
    },
    [workflowId, feedback, setLoading, setError, outputs.topic, updateOutput],
  );

  const handleBatchApprove = useCallback(() => {
    if (selected.size === 0) {
      setError('请至少选择一个选题');
      return;
    }
    handleApprove(Array.from(selected));
  }, [selected, handleApprove, setError]);

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
                选题审批
              </h1>
              <StatusBadge status="awaiting_approval" />
            </div>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              共 {topics.length} 个候选选题，已选 {selected.size} 个
            </p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setSelected(new Set())}
              disabled={selected.size === 0}
            >
              清空选择
            </button>
            <button
              type="button"
              className="btn-gold"
              onClick={handleBatchApprove}
              disabled={loading || selected.size === 0}
            >
              {loading ? '提交中...' : `批量确认 (${selected.size})`}
            </button>
          </div>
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

      {/* 选题列表 */}
      <section className="space-y-4">
        {topics.length === 0 && (
          <div className="card text-center text-sm" style={{ color: 'var(--ink-500)' }}>
            暂无候选选题
          </div>
        )}
        {topics.map((topic) => {
          const isSelected = selected.has(topic.id);
          const isRejecting = rejectingId === topic.id;
          return (
            <div
              key={topic.id}
              className={`card ${isSelected ? 'card-highlight' : ''}`}
            >
              <div className="flex items-start gap-3">
                <input
                  type="checkbox"
                  checked={isSelected}
                  onChange={() => toggleSelect(topic.id)}
                  className="mt-1 h-4 w-4 cursor-pointer accent-amber-500"
                  style={{ accentColor: 'var(--gold-400)' }}
                />
                <div className="flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3
                      className="text-base font-semibold"
                      style={{ color: 'var(--ink-900)' }}
                    >
                      {topic.title}
                    </h3>
                    <span className="tag tag-gold">{topic.type}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-4 text-xs" style={{ color: 'var(--ink-500)' }}>
                    <span>
                      热度：
                      <span style={{ color: 'var(--gold-600)', fontWeight: 600 }}>
                        {topic.heat}
                      </span>
                    </span>
                    <span>
                      竞争度：
                      <span style={{ color: COMPETITION_COLOR[topic.competition], fontWeight: 600 }}>
                        {COMPETITION_LABEL[topic.competition]}
                      </span>
                    </span>
                  </div>
                  <div className="mt-3 space-y-2 text-sm" style={{ color: 'var(--ink-700)' }}>
                    <div>
                      <span className="font-medium" style={{ color: 'var(--ink-900)' }}>
                        角度建议：
                      </span>
                      {topic.angle}
                    </div>
                    <div>
                      <span className="font-medium" style={{ color: 'var(--ink-900)' }}>
                        脚本框架：
                      </span>
                      {topic.script_framework}
                    </div>
                  </div>

                  {/* 操作按钮 */}
                  <div className="mt-4 flex gap-2">
                    <button
                      type="button"
                      className="btn-gold"
                      onClick={() => handleApprove([topic.id])}
                      disabled={loading}
                    >
                      确认
                    </button>
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => {
                        setRejectingId(isRejecting ? null : topic.id);
                        setFeedback('');
                      }}
                    >
                      {isRejecting ? '取消' : '拒绝'}
                    </button>
                  </div>

                  {/* 拒绝反馈输入 */}
                  {isRejecting && (
                    <div className="mt-3 space-y-2 rounded-lg border p-3" style={{ borderColor: 'var(--ink-100)' }}>
                      <label
                        className="text-xs font-medium"
                        style={{ color: 'var(--ink-700)' }}
                      >
                        拒绝反馈（将指导 Agent 重新生成）
                      </label>
                      <textarea
                        value={feedback}
                        onChange={(e) => setFeedback(e.target.value)}
                        rows={3}
                        placeholder="例如：角度太常规，希望从用户痛点切入..."
                        className="input"
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={() => {
                            setRejectingId(null);
                            setFeedback('');
                          }}
                        >
                          取消
                        </button>
                        <button
                          type="button"
                          className="btn-danger"
                          onClick={() => handleReject(topic.id)}
                          disabled={loading}
                        >
                          确认拒绝
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </section>
    </div>
  );
}
