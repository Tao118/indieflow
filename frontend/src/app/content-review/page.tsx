'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useAppStore } from '@/lib/store';
import { workflowAPI } from '@/lib/api';
import StatusBadge from '@/components/StatusBadge';
import type { CreationOutput, PlatformContent, PlatformName } from '@/types';

const PLATFORM_LABEL: Record<PlatformName, string> = {
  wechat: '公众号',
  xiaohongshu: '小红书',
  bilibili: 'B站',
  douyin: '抖音',
  weibo: '微博',
  shipinhao: '视频号',
};

// 演示数据
const DEMO_CREATION: CreationOutput = {
  title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
  contents: [
    {
      platform: 'wechat',
      display_name: '公众号',
      content:
        '【AI 编程助手横评】独立开发者到底该选谁？\n\n我们用同一个真实项目，分别测试了 Cursor、Copilot 和 Trae 三款工具。\n\n测试维度：代码补全准确率、上下文理解、多文件重构、价格。\n\n结果发现：Cursor 在重构上最强，Copilot 补全最稳，Trae 性价比最高。\n\n关注回复"AI"获取完整测试数据。',
      sensitive_words: ['关注回复'],
    },
    {
      platform: 'xiaohongshu',
      display_name: '小红书',
      content:
        '🔥AI编程助手横评来啦！\n\n💻测试了Cursor/Copilot/Trae三款\n🎯维度：补全/重构/价格\n💡结论：预算够选Cursor，求稳选Copilot，性价比选Trae\n\n👉评论区告诉我你用哪款？\n#AI编程 #程序员 #效率工具',
      sensitive_words: [],
    },
    {
      platform: 'bilibili',
      display_name: 'B站',
      content:
        '【硬核测评】三款AI编程助手真实对比\n\n本期视频用同一个开源项目，对比 Cursor、Copilot、Trae 的实战表现。\n\n包含：代码补全演示、重构对比、价格分析。\n\n00:00 开场\n01:30 测试方法\n03:00 Cursor 实测\n08:00 Copilot 实测\n13:00 Trae 实测\n18:00 总结建议',
      sensitive_words: [],
    },
  ],
  generated_at: new Date().toISOString(),
};

// 高亮敏感词
function highlightSensitive(text: string, words: string[]): React.ReactNode {
  if (!words.length) return text;
  const pattern = new RegExp(
    `(${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`,
    'g',
  );
  const parts = text.split(pattern);
  return parts.map((part, idx) => {
    if (words.includes(part)) {
      return (
        <mark
          key={idx}
          style={{
            backgroundColor: '#fef3c7',
            color: '#b91c1c',
            padding: '0 2px',
            borderRadius: '2px',
            fontWeight: 600,
          }}
          title="疑似敏感词"
        >
          {part}
        </mark>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export default function ContentReviewPage() {
  const workflowId = useAppStore((s) => s.workflowId);
  const outputs = useAppStore((s) => s.outputs);
  const updateOutput = useAppStore((s) => s.updateOutput);
  const setStage = useAppStore((s) => s.setStage);
  const setLoading = useAppStore((s) => s.setLoading);
  const setError = useAppStore((s) => s.setError);
  const loading = useAppStore((s) => s.loading);
  const error = useAppStore((s) => s.error);

  const [activePlatform, setActivePlatform] = useState<PlatformName | null>(null);
  const [editedContents, setEditedContents] = useState<
    Record<PlatformName, string>
  >({} as Record<PlatformName, string>);
  const [showFeedback, setShowFeedback] = useState(false);
  const [feedback, setFeedback] = useState('');

  useEffect(() => {
    if (!outputs.creation) {
      updateOutput('creation', DEMO_CREATION);
    }
    setStage('creation', 'awaiting_approval');
  }, [outputs.creation, updateOutput, setStage]);

  const creation = outputs.creation ?? DEMO_CREATION;

  const platforms = useMemo(
    () => creation.contents.map((c) => c.platform),
    [creation.contents],
  );

  useEffect(() => {
    if (!activePlatform && platforms.length > 0) {
      setActivePlatform(platforms[0]);
    }
  }, [platforms, activePlatform]);

  const currentContent: PlatformContent | undefined = useMemo(
    () => creation.contents.find((c) => c.platform === activePlatform),
    [creation.contents, activePlatform],
  );

  const currentText: string = useMemo(() => {
    if (activePlatform && editedContents[activePlatform] !== undefined) {
      return editedContents[activePlatform];
    }
    return currentContent?.content ?? '';
  }, [activePlatform, editedContents, currentContent]);

  const handleTextChange = useCallback(
    (value: string) => {
      if (!activePlatform) return;
      setEditedContents((prev) => ({ ...prev, [activePlatform]: value }));
    },
    [activePlatform],
  );

  const hasEdits = Object.keys(editedContents).length > 0;

  const handleApprove = useCallback(async () => {
    if (!workflowId) {
      setError('请先在 Dashboard 启动工作流');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await workflowAPI.approve(workflowId, 'approve');
      setStage('distribution', 'running');
    } catch (err) {
      setError(err instanceof Error ? err.message : '审批失败');
    } finally {
      setLoading(false);
    }
  }, [workflowId, setLoading, setError, setStage]);

  const handleEditApprove = useCallback(async () => {
    if (!workflowId) {
      setError('请先在 Dashboard 启动工作流');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      // 构造微调后的输出
      const editedContentsList = creation.contents.map((c) => ({
        ...c,
        content: editedContents[c.platform] ?? c.content,
      }));
      const editedOutput: CreationOutput = {
        ...creation,
        contents: editedContentsList,
      };
      await workflowAPI.approve(workflowId, 'edit', undefined, {
        creation: editedOutput,
      });
      updateOutput('creation', editedOutput);
      setStage('distribution', 'running');
      setEditedContents({} as Record<PlatformName, string>);
    } catch (err) {
      setError(err instanceof Error ? err.message : '微调失败');
    } finally {
      setLoading(false);
    }
  }, [workflowId, creation, editedContents, setLoading, setError, setStage, updateOutput]);

  const handleReject = useCallback(async () => {
    if (!workflowId) {
      setError('请先在 Dashboard 启动工作流');
      return;
    }
    if (!feedback.trim()) {
      setError('请填写修改反馈');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await workflowAPI.approve(workflowId, 'reject', feedback);
      setShowFeedback(false);
      setFeedback('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '提交失败');
    } finally {
      setLoading(false);
    }
  }, [workflowId, feedback, setLoading, setError]);

  const sensitiveTotal = creation.contents.reduce(
    (acc, c) => acc + (c.sensitive_words?.length ?? 0),
    0,
  );

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
                内容审核
              </h1>
              <StatusBadge status="awaiting_approval" />
            </div>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              标题：{creation.title}
            </p>
          </div>
          {sensitiveTotal > 0 && (
            <div
              className="rounded-lg border px-3 py-2 text-xs"
              style={{
                borderColor: '#fcd34d',
                backgroundColor: '#fffbeb',
                color: '#92400e',
              }}
            >
              ⚠ 检测到 {sensitiveTotal} 处敏感词，请重点检查
            </div>
          )}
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

      {/* 平台 Tab */}
      <section className="card">
        <div className="flex flex-wrap gap-2 border-b pb-3" style={{ borderColor: 'var(--ink-100)' }}>
          {creation.contents.map((c) => {
            const active = c.platform === activePlatform;
            const hasSensitive = (c.sensitive_words?.length ?? 0) > 0;
            const isEdited = !!editedContents[c.platform];
            return (
              <button
                key={c.platform}
                type="button"
                onClick={() => setActivePlatform(c.platform)}
                className="relative rounded-lg px-3 py-1.5 text-sm font-medium transition-colors"
                style={{
                  backgroundColor: active ? 'var(--gold-50)' : 'transparent',
                  color: active ? 'var(--gold-600)' : 'var(--ink-700)',
                }}
              >
                {PLATFORM_LABEL[c.platform]}
                {hasSensitive && (
                  <span
                    className="ml-1 inline-block h-1.5 w-1.5 rounded-full"
                    style={{ backgroundColor: '#dc2626' }}
                  />
                )}
                {isEdited && (
                  <span
                    className="ml-1 inline-block h-1.5 w-1.5 rounded-full"
                    style={{ backgroundColor: 'var(--gold-400)' }}
                  />
                )}
              </button>
            );
          })}
        </div>

        {/* 内容编辑区 */}
        {currentContent && (
          <div className="mt-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>
                {PLATFORM_LABEL[currentContent.platform]} 版本
              </div>
              {currentContent.sensitive_words && currentContent.sensitive_words.length > 0 && (
                <div className="text-xs" style={{ color: '#b91c1c' }}>
                  敏感词：{currentContent.sensitive_words.join('、')}
                </div>
              )}
            </div>
            <textarea
              value={currentText}
              onChange={(e) => handleTextChange(e.target.value)}
              rows={12}
              className="input font-mono text-sm leading-relaxed"
              placeholder="请输入内容..."
            />
            {/* 预览（敏感词高亮） */}
            <div>
              <div className="mb-1 text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                预览（敏感词高亮）
              </div>
              <div
                className="whitespace-pre-wrap rounded-lg border p-3 text-sm leading-relaxed"
                style={{
                  borderColor: 'var(--ink-100)',
                  backgroundColor: 'var(--ink-50)',
                  color: 'var(--ink-900)',
                }}
              >
                {highlightSensitive(
                  currentText,
                  currentContent.sensitive_words ?? [],
                )}
              </div>
            </div>
          </div>
        )}
      </section>

      {/* 底部操作 */}
      <section className="card">
        {showFeedback ? (
          <div className="space-y-3">
            <label className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>
              修改反馈
            </label>
            <textarea
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              rows={3}
              className="input"
              placeholder="例如：标题太长，正文开头需要更强钩子..."
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-ghost"
                onClick={() => {
                  setShowFeedback(false);
                  setFeedback('');
                }}
              >
                取消
              </button>
              <button
                type="button"
                className="btn-danger"
                onClick={handleReject}
                disabled={loading}
              >
                {loading ? '提交中...' : '提交修改要求'}
              </button>
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setShowFeedback(true)}
              disabled={loading}
            >
              需要修改
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={handleEditApprove}
              disabled={loading || !hasEdits}
              style={{
                borderColor: hasEdits ? 'var(--gold-400)' : undefined,
                color: hasEdits ? 'var(--gold-600)' : undefined,
              }}
            >
              {hasEdits ? '微调后确认' : '微调后确认（先编辑内容）'}
            </button>
            <button
              type="button"
              className="btn-gold"
              onClick={handleApprove}
              disabled={loading}
            >
              {loading ? '提交中...' : '确认发布'}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
