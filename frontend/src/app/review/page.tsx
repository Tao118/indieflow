'use client';

import { useEffect, useMemo, useState } from 'react';
import { useAppStore } from '@/lib/store';
import type { HotContent, PlatformName, ReviewOutput } from '@/types';

const PLATFORM_LABEL: Record<PlatformName, string> = {
  wechat: '公众号',
  xiaohongshu: '小红书',
  bilibili: 'B站',
  douyin: '抖音',
  weibo: '微博',
  shipinhao: '视频号',
};

// 演示数据
const DEMO_REVIEW: ReviewOutput = {
  hot_contents: [
    {
      id: 'h1',
      title: '我用 AI 数字员工月入 5 万的全流程拆解',
      platform: 'xiaohongshu',
      views: 128000,
      engagement_rate: 12.5,
      is_hot: true,
    },
    {
      id: 'h2',
      title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
      platform: 'bilibili',
      views: 89000,
      engagement_rate: 9.8,
      is_hot: true,
    },
  ],
  report: {
    period: 'weekly',
    summary: {
      total_views: 487000,
      total_likes: 38400,
      total_comments: 5600,
      total_shares: 3200,
      fan_growth: 4200,
    },
    best_content: {
      id: 'h1',
      title: '我用 AI 数字员工月入 5 万的全流程拆解',
      platform: 'xiaohongshu',
      views: 128000,
      engagement_rate: 12.5,
      is_hot: true,
    },
    attribution:
      '本周爆款主要归因于：1) 选题切中独立开发者变现焦虑；2) 标题使用具体数字增强可信度；3) 小红书图文形式更适合碎片化阅读。',
    suggestions: [
      '继续深挖"独立开发者变现"系列选题，可延展到工具评测、案例拆解',
      '小红书发布时间稳定在中午 12:30，互动率最高',
      'B站视频时长建议控制在 15-20 分钟，完播率更优',
      '公众号可尝试将长文拆分为系列连载，提升复访率',
    ],
  },
  content_list: [
    {
      id: 'h1',
      title: '我用 AI 数字员工月入 5 万的全流程拆解',
      platform: 'xiaohongshu',
      views: 128000,
      engagement_rate: 12.5,
      is_hot: true,
    },
    {
      id: 'h2',
      title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
      platform: 'bilibili',
      views: 89000,
      engagement_rate: 9.8,
      is_hot: true,
    },
    {
      id: 'h3',
      title: '小红书爆款笔记的 7 个隐藏规律',
      platform: 'xiaohongshu',
      views: 67000,
      engagement_rate: 7.2,
      is_hot: false,
    },
    {
      id: 'h4',
      title: '独立开发者工具栈 2026',
      platform: 'wechat',
      views: 45000,
      engagement_rate: 5.4,
      is_hot: false,
    },
    {
      id: 'h5',
      title: 'Cursor 实战：从 0 到 1 搭建 SaaS',
      platform: 'bilibili',
      views: 32000,
      engagement_rate: 4.1,
      is_hot: false,
    },
  ],
  generated_at: new Date().toISOString(),
};

function formatNumber(n: number): string {
  if (n >= 10000) return `${(n / 10000).toFixed(1)}万`;
  return n.toString();
}

// 简易柱状图（div 模拟，不引入图表库）
function BarChart({
  data,
  color,
}: {
  data: { label: string; value: number }[];
  color: string;
}) {
  const max = Math.max(...data.map((d) => d.value), 1);
  return (
    <div className="space-y-2">
      {data.map((d) => (
        <div key={d.label} className="flex items-center gap-2">
          <div
            className="w-16 shrink-0 text-xs"
            style={{ color: 'var(--ink-500)' }}
          >
            {d.label}
          </div>
          <div className="flex-1">
            <div
              className="h-6 rounded transition-all"
              style={{
                width: `${(d.value / max) * 100}%`,
                backgroundColor: color,
                minWidth: '4px',
              }}
            />
          </div>
          <div
            className="w-16 shrink-0 text-right text-xs font-medium"
            style={{ color: 'var(--ink-700)' }}
          >
            {formatNumber(d.value)}
          </div>
        </div>
      ))}
    </div>
  );
}

export default function ReviewPage() {
  const outputs = useAppStore((s) => s.outputs);
  const updateOutput = useAppStore((s) => s.updateOutput);
  const setStage = useAppStore((s) => s.setStage);
  const [period, setPeriod] = useState<'weekly' | 'monthly'>('weekly');

  useEffect(() => {
    if (!outputs.review) {
      updateOutput('review', DEMO_REVIEW);
    }
    setStage('review', 'awaiting_approval');
  }, [outputs.review, updateOutput, setStage]);

  const review = outputs.review ?? DEMO_REVIEW;

  // 按互动率排序的内容列表
  const sortedContent = useMemo(
    () =>
      [...review.content_list].sort(
        (a, b) => b.engagement_rate - a.engagement_rate,
      ),
    [review.content_list],
  );

  // 各平台数据汇总（用于柱状图）
  const platformStats = useMemo(() => {
    const map = new Map<PlatformName, number>();
    review.content_list.forEach((c) => {
      map.set(c.platform, (map.get(c.platform) ?? 0) + c.views);
    });
    return Array.from(map.entries()).map(([platform, value]) => ({
      label: PLATFORM_LABEL[platform],
      value,
    }));
  }, [review.content_list]);

  // 各内容互动率（用于柱状图）
  const engagementStats = useMemo(
    () =>
      sortedContent.slice(0, 5).map((c) => ({
        label: c.title.length > 8 ? c.title.slice(0, 8) + '…' : c.title,
        value: c.engagement_rate,
      })),
    [sortedContent],
  );

  const report = review.report;

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
              数据复盘
            </h1>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              爆款检测 · 周/月报告 · 归因分析
            </p>
          </div>
          <div className="flex gap-1 rounded-lg p-1" style={{ backgroundColor: 'var(--ink-50)' }}>
            {(['weekly', 'monthly'] as const).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className="rounded-md px-3 py-1 text-xs font-medium transition-colors"
                style={{
                  backgroundColor: period === p ? 'var(--gold-400)' : 'transparent',
                  color: period === p ? 'white' : 'var(--ink-500)',
                }}
              >
                {p === 'weekly' ? '周报' : '月报'}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* 爆款检测 */}
      {review.hot_contents.length > 0 && (
        <section
          className="rounded-xl border-2 p-5 hot-blink"
          style={{ borderColor: '#dc2626' }}
        >
          <div className="flex items-center gap-2">
            <span className="text-lg">🔥</span>
            <h2
              className="text-base font-semibold"
              style={{ color: '#b91c1c' }}
            >
              爆款检测 - {review.hot_contents.length} 条内容正在爆
            </h2>
          </div>
          <div className="mt-3 space-y-2">
            {review.hot_contents.map((c) => (
              <div
                key={c.id}
                className="flex items-center justify-between rounded-lg bg-white/70 px-3 py-2"
              >
                <div className="flex-1">
                  <div className="text-sm font-medium" style={{ color: 'var(--ink-900)' }}>
                    {c.title}
                  </div>
                  <div className="mt-0.5 text-xs" style={{ color: 'var(--ink-500)' }}>
                    {PLATFORM_LABEL[c.platform]} · 浏览 {formatNumber(c.views)} · 互动率 {c.engagement_rate}%
                  </div>
                </div>
                <span
                  className="tag"
                  style={{
                    backgroundColor: '#fee2e2',
                    color: '#b91c1c',
                  }}
                >
                  正在爆
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 报告汇总 */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[
          { label: '总浏览', value: report.summary.total_views, format: true },
          { label: '总点赞', value: report.summary.total_likes, format: true },
          { label: '总评论', value: report.summary.total_comments, format: true },
          { label: '总分享', value: report.summary.total_shares, format: true },
          { label: '粉丝增长', value: report.summary.fan_growth, format: true },
        ].map((item) => (
          <div key={item.label} className="card">
            <div className="text-xs" style={{ color: 'var(--ink-500)' }}>
              {item.label}
            </div>
            <div
              className="mt-1 text-xl font-semibold"
              style={{ color: 'var(--gold-600)' }}
            >
              {item.format ? formatNumber(item.value) : item.value}
            </div>
          </div>
        ))}
      </section>

      {/* 图表区 */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="card">
          <h3 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
            各平台浏览量分布
          </h3>
          <div className="mt-4">
            <BarChart data={platformStats} color="var(--gold-400)" />
          </div>
        </div>
        <div className="card">
          <h3 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
            Top 5 内容互动率（%）
          </h3>
          <div className="mt-4">
            <BarChart data={engagementStats} color="var(--gold-300)" />
          </div>
        </div>
      </section>

      {/* 归因分析与建议 */}
      <section className="card">
        <h3 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          归因分析
        </h3>
        <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--ink-900)' }}>
          {report.attribution}
        </p>
        {report.best_content && (
          <div
            className="mt-3 rounded-lg border-l-4 bg-gray-50 px-3 py-2 text-sm"
            style={{ borderColor: 'var(--gold-400)' }}
          >
            <span style={{ color: 'var(--ink-500)' }}>最佳内容：</span>
            <span style={{ color: 'var(--ink-900)', fontWeight: 500 }}>
              {report.best_content.title}
            </span>
            <span style={{ color: 'var(--ink-500)' }}>
              （{PLATFORM_LABEL[report.best_content.platform]}）
            </span>
          </div>
        )}

        <h3 className="mt-5 text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          行动建议
        </h3>
        <ul className="mt-2 space-y-2">
          {report.suggestions.map((s, idx) => (
            <li
              key={idx}
              className="flex items-start gap-2 text-sm"
              style={{ color: 'var(--ink-900)' }}
            >
              <span
                className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white"
                style={{ backgroundColor: 'var(--gold-400)' }}
              >
                {idx + 1}
              </span>
              <span>{s}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* 内容列表（按互动率排序） */}
      <section className="card">
        <h3 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          内容列表（按互动率排序）
        </h3>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr style={{ borderBottom: '1px solid var(--ink-100)' }}>
                <th className="py-2 text-left text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                  标题
                </th>
                <th className="py-2 text-left text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                  平台
                </th>
                <th className="py-2 text-right text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                  浏览
                </th>
                <th className="py-2 text-right text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                  互动率
                </th>
                <th className="py-2 text-center text-xs font-medium" style={{ color: 'var(--ink-500)' }}>
                  状态
                </th>
              </tr>
            </thead>
            <tbody>
              {sortedContent.map((c: HotContent) => (
                <tr key={c.id} style={{ borderBottom: '1px solid var(--ink-100)' }}>
                  <td className="py-2.5 pr-3" style={{ color: 'var(--ink-900)' }}>
                    {c.title}
                  </td>
                  <td className="py-2.5 pr-3" style={{ color: 'var(--ink-700)' }}>
                    {PLATFORM_LABEL[c.platform]}
                  </td>
                  <td className="py-2.5 pr-3 text-right" style={{ color: 'var(--ink-700)' }}>
                    {formatNumber(c.views)}
                  </td>
                  <td
                    className="py-2.5 pr-3 text-right font-medium"
                    style={{
                      color: c.is_hot ? '#b91c1c' : 'var(--ink-700)',
                    }}
                  >
                    {c.engagement_rate}%
                  </td>
                  <td className="py-2.5 text-center">
                    {c.is_hot ? (
                      <span
                        className="tag"
                        style={{ backgroundColor: '#fee2e2', color: '#b91c1c' }}
                      >
                        🔥 爆款
                      </span>
                    ) : (
                      <span className="tag tag-gray">正常</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
