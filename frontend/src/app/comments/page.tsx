'use client';

import { Fragment, useCallback, useEffect, useState } from 'react';
import { commentRpaAPI } from '@/lib/api';

// 平台筛选 Tab 类型
type PlatformFilter = 'all' | 'douyin' | 'xiaohongshu' | 'bilibili';

const PLATFORM_TABS: { key: PlatformFilter; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'douyin', label: '抖音' },
  { key: 'xiaohongshu', label: '小红书' },
  { key: 'bilibili', label: 'B站' },
];

// 平台展示信息
const PLATFORM_LABEL: Record<string, string> = {
  douyin: '抖音',
  xiaohongshu: '小红书',
  bilibili: 'B站',
};

const PLATFORM_COLOR: Record<string, string> = {
  douyin: '#000000',
  xiaohongshu: '#ff2442',
  bilibili: '#fb7299',
};

// 评论数据结构
interface CommentItem {
  id: string;
  username: string;
  content: string;
  video_title: string;
  published_at: string;
  platform: string;
  status: 'pending' | 'replied' | 'ignored';
}

// 演示数据（后端未就绪时降级使用）
const DEMO_COMMENTS: CommentItem[] = [
  {
    id: 'c1',
    username: '独立开发者老王',
    content: '这个 AI 数字员工的全流程太实用了，请问 Cursor 的配置能详细讲讲吗？',
    video_title: '我用 AI 数字员工月入 5 万的全流程拆解',
    published_at: '2026-06-18 14:32',
    platform: 'xiaohongshu',
    status: 'pending',
  },
  {
    id: 'c2',
    username: '产品经理小李',
    content: '已收藏！正想做类似的自动化流程，博主可以出一期实操教程吗？',
    video_title: '我用 AI 数字员工月入 5 万的全流程拆解',
    published_at: '2026-06-18 13:15',
    platform: 'xiaohongshu',
    status: 'pending',
  },
  {
    id: 'c3',
    username: 'Trae用户阿强',
    content: 'Cursor 和 Trae 对比那一段很到位，Trae 的多智能体确实更顺手。',
    video_title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
    published_at: '2026-06-17 22:08',
    platform: 'bilibili',
    status: 'replied',
  },
  {
    id: 'c4',
    username: '深夜码农',
    content: '求开源！这套工作流的代码仓库地址能分享一下吗？',
    video_title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
    published_at: '2026-06-17 19:45',
    platform: 'bilibili',
    status: 'pending',
  },
  {
    id: 'c5',
    username: '抖音运营喵',
    content: '抖音这边有没有自动回复的工具推荐？每天评论太多了回不过来。',
    video_title: '独立开发者工具栈 2026',
    published_at: '2026-06-17 16:20',
    platform: 'douyin',
    status: 'pending',
  },
  {
    id: 'c6',
    username: '变现达人',
    content: '月入 5 万的数据真实吗？能晒一下后台截图吗？',
    video_title: '我用 AI 数字员工月入 5 万的全流程拆解',
    published_at: '2026-06-17 10:33',
    platform: 'douyin',
    status: 'ignored',
  },
];

export default function CommentsPage() {
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [platformFilter, setPlatformFilter] = useState<PlatformFilter>('all');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 选中的评论 ID（多选）
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // 展开回复的评论 ID
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [replyDraft, setReplyDraft] = useState('');

  // RPA 导入对话框状态
  const [importOpen, setImportOpen] = useState(false);
  const [importPlatform, setImportPlatform] = useState<string>('douyin');
  const [importVideoTitle, setImportVideoTitle] = useState('');
  const [importing, setImporting] = useState(false);
  const [importProgress, setImportProgress] = useState<string>('');

  // 批量回复对话框状态
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchReply, setBatchReply] = useState('');
  const [batchUseAI, setBatchUseAI] = useState(false);
  const [batchReplying, setBatchReplying] = useState(false);
  const [batchProgress, setBatchProgress] = useState<{
    done: number;
    total: number;
  } | null>(null);

  // 加载评论列表
  const loadComments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const platform =
        platformFilter === 'all' ? undefined : platformFilter;
      const res = await commentRpaAPI.listComments(platform);
      const data = res.data as
        | CommentItem[]
        | { comments?: CommentItem[] }
        | null;
      let list: CommentItem[] = [];
      if (Array.isArray(data)) {
        list = data;
      } else if (data && Array.isArray(data.comments)) {
        list = data.comments;
      }
      // 后端无数据时降级到演示数据
      if (list.length === 0) {
        list = DEMO_COMMENTS.filter(
          (c) => !platform || c.platform === platform,
        );
      }
      setComments(list);
    } catch {
      // 后端未就绪时使用演示数据
      const platform =
        platformFilter === 'all' ? undefined : platformFilter;
      setComments(
        DEMO_COMMENTS.filter(
          (c) => !platform || c.platform === platform,
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [platformFilter]);

  useEffect(() => {
    loadComments();
  }, [loadComments]);

  // 切换平台筛选时清空选中
  useEffect(() => {
    setSelectedIds(new Set());
  }, [platformFilter]);

  const filteredComments = comments;

  // 全选/取消全选
  const toggleSelectAll = () => {
    if (
      selectedIds.size === filteredComments.length &&
      filteredComments.length > 0
    ) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(filteredComments.map((c) => c.id)));
    }
  };

  // 切换单条选择
  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  // 点击评论行展开回复
  const handleRowClick = (comment: CommentItem) => {
    if (expandedId === comment.id) {
      setExpandedId(null);
      setReplyDraft('');
    } else {
      setExpandedId(comment.id);
      setReplyDraft('');
    }
  };

  // 提交单条回复
  const handleSubmitReply = async (comment: CommentItem) => {
    if (!replyDraft.trim()) {
      setError('请输入回复内容');
      return;
    }
    setError(null);
    try {
      await commentRpaAPI.replyComments(comment.platform, [
        { comment_id: comment.id, reply: replyDraft },
      ]);
      // 更新本地状态
      setComments((prev) =>
        prev.map((c) =>
          c.id === comment.id ? { ...c, status: 'replied' as const } : c,
        ),
      );
      setExpandedId(null);
      setReplyDraft('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '回复失败');
    }
  };

  // RPA 导入评论
  const handleImport = async () => {
    if (!importVideoTitle.trim()) {
      setError('请输入视频标题');
      return;
    }
    setImporting(true);
    setError(null);
    // 模拟 RPA 任务进度
    const steps = [
      '正在启动 RPA 任务...',
      '正在打开浏览器...',
      '正在加载视频页面...',
      '正在抓取评论...',
      '正在保存评论...',
    ];
    let step = 0;
    setImportProgress(steps[0]);
    const progressTimer = setInterval(() => {
      step = Math.min(step + 1, steps.length - 1);
      setImportProgress(steps[step]);
    }, 800);

    try {
      await commentRpaAPI.exportComments(importPlatform, importVideoTitle);
      clearInterval(progressTimer);
      setImportProgress('导入完成，正在刷新列表...');
      // 刷新列表
      await loadComments();
      // 关闭对话框并重置
      setImportOpen(false);
      setImportVideoTitle('');
      setImportProgress('');
    } catch (err) {
      clearInterval(progressTimer);
      setError(err instanceof Error ? err.message : '导入失败');
    } finally {
      setImporting(false);
      setImportProgress('');
    }
  };

  // 批量回复
  const handleBatchReply = async () => {
    if (selectedIds.size === 0) {
      setError('请先选择评论');
      return;
    }
    if (!batchUseAI && !batchReply.trim()) {
      setError('请输入回复内容或开启 AI 生成');
      return;
    }

    const selected = comments.filter((c) => selectedIds.has(c.id));
    // 按平台分组发送
    const platformGroups = new Map<string, CommentItem[]>();
    selected.forEach((c) => {
      const arr = platformGroups.get(c.platform) || [];
      arr.push(c);
      platformGroups.set(c.platform, arr);
    });

    setBatchReplying(true);
    setBatchProgress({ done: 0, total: selected.length });
    setError(null);

    try {
      let done = 0;
      for (const [platform, items] of platformGroups) {
        const replies = items.map((c) => ({
          comment_id: c.id,
          reply: batchUseAI ? '' : batchReply,
          use_ai: batchUseAI,
        }));

        // 逐条更新进度（模拟实时反馈）
        for (let i = 0; i < items.length; i++) {
          await new Promise((r) => setTimeout(r, 300));
          done++;
          setBatchProgress({ done, total: selected.length });
        }

        await commentRpaAPI.replyComments(platform, replies);

        // 更新本地状态
        const repliedIds = new Set(items.map((c) => c.id));
        setComments((prev) =>
          prev.map((c) =>
            repliedIds.has(c.id)
              ? { ...c, status: 'replied' as const }
              : c,
          ),
        );
      }

      // 完成后重置
      setBatchOpen(false);
      setBatchReply('');
      setBatchUseAI(false);
      setSelectedIds(new Set());
      setBatchProgress(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '批量回复失败');
    } finally {
      setBatchReplying(false);
      setBatchProgress(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* 顶部标题与操作 */}
      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1
              className="text-xl font-semibold"
              style={{ color: 'var(--ink-900)' }}
            >
              评论管理
            </h1>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              RPA 导入评论 · 批量回复 · 多平台统一管理
            </p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              className="btn-ghost"
              onClick={() => setBatchOpen(true)}
              disabled={selectedIds.size === 0}
            >
              批量回复 ({selectedIds.size})
            </button>
            <button
              type="button"
              className="btn-gold"
              onClick={() => setImportOpen(true)}
            >
              RPA 导入评论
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

      {/* 平台筛选 Tab */}
      <section className="card">
        <div
          className="flex gap-1 rounded-lg p-1"
          style={{ backgroundColor: 'var(--ink-50)' }}
        >
          {PLATFORM_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setPlatformFilter(tab.key)}
              className="rounded-md px-4 py-1.5 text-xs font-medium transition-colors"
              style={{
                backgroundColor:
                  platformFilter === tab.key
                    ? 'var(--gold-400)'
                    : 'transparent',
                color:
                  platformFilter === tab.key
                    ? 'white'
                    : 'var(--ink-500)',
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </section>

      {/* 评论列表表格 */}
      <section className="card">
        <div className="flex items-center justify-between">
          <h3
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-700)' }}
          >
            评论列表 ({filteredComments.length})
          </h3>
          {loading && (
            <span className="text-xs" style={{ color: 'var(--ink-400)' }}>
              加载中...
            </span>
          )}
        </div>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr style={{ borderBottom: '1px solid var(--ink-100)' }}>
                <th
                  className="py-2 pr-2 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  <input
                    type="checkbox"
                    checked={
                      selectedIds.size === filteredComments.length &&
                      filteredComments.length > 0
                    }
                    onChange={toggleSelectAll}
                    className="h-4 w-4 cursor-pointer"
                  />
                </th>
                <th
                  className="py-2 pr-3 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  用户名
                </th>
                <th
                  className="py-2 pr-3 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  评论内容
                </th>
                <th
                  className="py-2 pr-3 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  视频标题
                </th>
                <th
                  className="py-2 pr-3 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  发布时间
                </th>
                <th
                  className="py-2 pr-3 text-left text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  平台
                </th>
                <th
                  className="py-2 text-center text-xs font-medium"
                  style={{ color: 'var(--ink-500)' }}
                >
                  状态
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredComments.map((c) => (
                <Fragment key={c.id}>
                  <tr
                    style={{ borderBottom: '1px solid var(--ink-100)' }}
                    className="cursor-pointer transition-colors hover:bg-gray-50"
                    onClick={() => handleRowClick(c)}
                  >
                    <td
                      className="py-2.5 pr-2"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        checked={selectedIds.has(c.id)}
                        onChange={() => toggleSelect(c.id)}
                        className="h-4 w-4 cursor-pointer"
                      />
                    </td>
                    <td
                      className="py-2.5 pr-3 font-medium"
                      style={{ color: 'var(--ink-900)' }}
                    >
                      {c.username}
                    </td>
                    <td
                      className="py-2.5 pr-3"
                      style={{ color: 'var(--ink-700)' }}
                    >
                      {c.content}
                    </td>
                    <td
                      className="py-2.5 pr-3"
                      style={{ color: 'var(--ink-700)' }}
                    >
                      {c.video_title}
                    </td>
                    <td
                      className="py-2.5 pr-3 text-xs"
                      style={{ color: 'var(--ink-500)' }}
                    >
                      {c.published_at}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className="tag"
                        style={{
                          backgroundColor:
                            (PLATFORM_COLOR[c.platform] || '#888') + '15',
                          color: PLATFORM_COLOR[c.platform] || '#888',
                        }}
                      >
                        {PLATFORM_LABEL[c.platform] || c.platform}
                      </span>
                    </td>
                    <td className="py-2.5 text-center">
                      {c.status === 'replied' ? (
                        <span className="tag tag-gold">已回复</span>
                      ) : c.status === 'ignored' ? (
                        <span className="tag tag-gray">已忽略</span>
                      ) : (
                        <span
                          className="tag"
                          style={{
                            backgroundColor: '#fef2f2',
                            color: '#b91c1c',
                          }}
                        >
                          待回复
                        </span>
                      )}
                    </td>
                  </tr>
                  {/* 展开回复输入框 */}
                  {expandedId === c.id && (
                    <tr>
                      <td
                        colSpan={7}
                        className="bg-gray-50 px-4 py-3"
                      >
                        <div className="space-y-2">
                          <div
                            className="text-xs font-medium"
                            style={{ color: 'var(--ink-700)' }}
                          >
                            回复 @{c.username}：
                          </div>
                          <textarea
                            value={replyDraft}
                            onChange={(e) => setReplyDraft(e.target.value)}
                            rows={3}
                            className="input"
                            placeholder="输入回复内容..."
                          />
                          {/* 回复预览 */}
                          {replyDraft && (
                            <div
                              className="rounded-lg border-l-4 bg-white px-3 py-2 text-sm"
                              style={{ borderColor: 'var(--gold-400)' }}
                            >
                              <span style={{ color: 'var(--ink-500)' }}>
                                预览：
                              </span>
                              <span style={{ color: 'var(--ink-900)' }}>
                                {replyDraft}
                              </span>
                            </div>
                          )}
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              className="btn-ghost text-xs"
                              onClick={() => {
                                setExpandedId(null);
                                setReplyDraft('');
                              }}
                            >
                              取消
                            </button>
                            <button
                              type="button"
                              className="btn-gold text-xs"
                              onClick={() => handleSubmitReply(c)}
                              disabled={!replyDraft.trim()}
                            >
                              发送回复
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
              {filteredComments.length === 0 && !loading && (
                <tr>
                  <td
                    colSpan={7}
                    className="py-8 text-center text-sm"
                    style={{ color: 'var(--ink-400)' }}
                  >
                    暂无评论数据，点击右上角「RPA 导入评论」开始
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* RPA 导入评论对话框 */}
      {importOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-5 shadow-xl">
            <h3
              className="text-base font-semibold"
              style={{ color: 'var(--ink-900)' }}
            >
              RPA 导入评论
            </h3>
            <p
              className="mt-1 text-xs"
              style={{ color: 'var(--ink-500)' }}
            >
              选择平台并输入视频标题，RPA 将自动抓取评论
            </p>

            <div className="mt-4 space-y-3">
              {/* 平台选择 */}
              <div>
                <label
                  className="text-xs font-medium"
                  style={{ color: 'var(--ink-700)' }}
                >
                  平台
                </label>
                <div className="mt-1 flex gap-2">
                  {['douyin', 'xiaohongshu', 'bilibili'].map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => setImportPlatform(p)}
                      disabled={importing}
                      className="rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors"
                      style={{
                        borderColor:
                          importPlatform === p
                            ? 'var(--gold-400)'
                            : 'var(--ink-100)',
                        backgroundColor:
                          importPlatform === p
                            ? 'var(--gold-50)'
                            : 'white',
                        color:
                          importPlatform === p
                            ? 'var(--gold-600)'
                            : 'var(--ink-700)',
                      }}
                    >
                      {PLATFORM_LABEL[p]}
                    </button>
                  ))}
                </div>
              </div>
              {/* 视频标题输入 */}
              <div>
                <label
                  className="text-xs font-medium"
                  style={{ color: 'var(--ink-700)' }}
                >
                  视频标题
                </label>
                <input
                  type="text"
                  value={importVideoTitle}
                  onChange={(e) => setImportVideoTitle(e.target.value)}
                  placeholder="请输入视频标题（需与平台一致）"
                  className="input mt-1"
                  disabled={importing}
                />
              </div>

              {/* 导入进度显示 */}
              {importing && (
                <div
                  className="rounded-lg p-3"
                  style={{ backgroundColor: 'var(--gold-50)' }}
                >
                  <div className="flex items-center gap-2">
                    <div
                      className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
                      style={{ color: 'var(--gold-500)' }}
                    />
                    <span
                      className="text-xs font-medium"
                      style={{ color: 'var(--gold-600)' }}
                    >
                      {importProgress || '处理中...'}
                    </span>
                  </div>
                </div>
              )}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                className="btn-ghost text-xs"
                onClick={() => {
                  if (!importing) {
                    setImportOpen(false);
                    setImportVideoTitle('');
                    setImportProgress('');
                  }
                }}
                disabled={importing}
              >
                取消
              </button>
              <button
                type="button"
                className="btn-gold text-xs"
                onClick={handleImport}
                disabled={importing || !importVideoTitle.trim()}
              >
                {importing ? '导入中...' : '开始导入'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 批量回复对话框 */}
      {batchOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-5 shadow-xl">
            <h3
              className="text-base font-semibold"
              style={{ color: 'var(--ink-900)' }}
            >
              批量回复
            </h3>
            <p
              className="mt-1 text-xs"
              style={{ color: 'var(--ink-500)' }}
            >
              已选中 {selectedIds.size} 条评论，将按平台分组发送
            </p>

            <div className="mt-4 space-y-3">
              {/* AI 生成开关 */}
              <div
                className="flex items-center justify-between rounded-lg border px-3 py-2"
                style={{ borderColor: 'var(--ink-100)' }}
              >
                <div>
                  <div
                    className="text-sm font-medium"
                    style={{ color: 'var(--ink-900)' }}
                  >
                    AI 生成回复
                  </div>
                  <div
                    className="mt-0.5 text-xs"
                    style={{ color: 'var(--ink-500)' }}
                  >
                    根据评论内容自动生成个性化回复
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={batchUseAI}
                  onClick={() => setBatchUseAI(!batchUseAI)}
                  disabled={batchReplying}
                  className="relative inline-flex h-6 w-11 items-center rounded-full transition-colors"
                  style={{
                    backgroundColor: batchUseAI
                      ? 'var(--gold-400)'
                      : 'var(--ink-300)',
                  }}
                >
                  <span
                    className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                      batchUseAI ? 'translate-x-6' : 'translate-x-1'
                    }`}
                  />
                </button>
              </div>

              {/* 统一回复内容输入 */}
              {!batchUseAI && (
                <div>
                  <label
                    className="text-xs font-medium"
                    style={{ color: 'var(--ink-700)' }}
                  >
                    统一回复内容
                  </label>
                  <textarea
                    value={batchReply}
                    onChange={(e) => setBatchReply(e.target.value)}
                    rows={4}
                    className="input mt-1"
                    placeholder="输入统一回复内容，将应用于所有选中评论..."
                    disabled={batchReplying}
                  />
                </div>
              )}

              {/* 实时进度显示 */}
              {batchReplying && batchProgress && (
                <div
                  className="rounded-lg p-3"
                  style={{ backgroundColor: 'var(--gold-50)' }}
                >
                  <div
                    className="flex items-center justify-between text-xs font-medium"
                    style={{ color: 'var(--gold-600)' }}
                  >
                    <span className="flex items-center gap-2">
                      <div
                        className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
                      />
                      正在回复...
                    </span>
                    <span>
                      {batchProgress.done} / {batchProgress.total}
                    </span>
                  </div>
                  <div
                    className="mt-2 h-1.5 w-full rounded-full"
                    style={{ backgroundColor: 'var(--ink-100)' }}
                  >
                    <div
                      className="h-1.5 rounded-full transition-all"
                      style={{
                        width: `${(batchProgress.done / batchProgress.total) * 100}%`,
                        backgroundColor: 'var(--gold-400)',
                      }}
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                className="btn-ghost text-xs"
                onClick={() => {
                  if (!batchReplying) {
                    setBatchOpen(false);
                    setBatchReply('');
                    setBatchUseAI(false);
                  }
                }}
                disabled={batchReplying}
              >
                取消
              </button>
              <button
                type="button"
                className="btn-gold text-xs"
                onClick={handleBatchReply}
                disabled={
                  batchReplying || (!batchUseAI && !batchReply.trim())
                }
              >
                {batchReplying
                  ? '回复中...'
                  : `回复 ${selectedIds.size} 条`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
