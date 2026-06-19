'use client';

import { useEffect, useMemo, useState } from 'react';
import { predictionAPI } from '@/lib/api';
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

// ===== 预测数据类型 =====
interface PredictionItem {
  id: number;
  platform: string;
  video_title: string;
  current_plays: number;
  predicted_final_plays: number;
  predicted_tier: string;
  confidence: number;
  hours_since_publish: number;
}

interface GrowthPoint {
  hours: number;
  plays: number;
  predicted: number;
}

interface GrowthData {
  points: GrowthPoint[];
  predicted_final: number;
  confidence: number;
}

// 预测层级样式映射（emoji → 颜色）
const TIER_STYLES: Record<string, { color: string; bg: string }> = {
  '💎': { color: '#7c3aed', bg: '#ede9fe' }, // 钻石级 - 紫色
  '🥇': { color: 'var(--gold-600)', bg: 'var(--gold-50)' }, // 金级 - 金色
  '🥈': { color: '#4b5563', bg: '#f3f4f6' }, // 银级 - 灰色
  '🥉': { color: '#b45309', bg: '#fef3c7' }, // 铜级 - 棕色
  '📦': { color: 'var(--ink-500)', bg: 'var(--ink-100)' }, // 普通级 - 灰色
};

// 根据层级字符串获取样式
function getTierStyle(tier: string): { color: string; bg: string } {
  const emoji = tier.charAt(0);
  return TIER_STYLES[emoji] || TIER_STYLES['📦'];
}

// 演示预测数据
const DEMO_PREDICTIONS: PredictionItem[] = [
  {
    id: 1,
    platform: 'douyin',
    video_title: 'AI 一键生成短视频，效率提升 10 倍',
    current_plays: 12500,
    predicted_final_plays: 85000,
    predicted_tier: '🥈5-10万',
    confidence: 0.72,
    hours_since_publish: 6.5,
  },
  {
    id: 2,
    platform: 'xiaohongshu',
    video_title: '独立开发者月入 5 万的工具栈大公开',
    current_plays: 8200,
    predicted_final_plays: 42000,
    predicted_tier: '🥉2-5万',
    confidence: 0.58,
    hours_since_publish: 4.2,
  },
  {
    id: 3,
    platform: 'bilibili',
    video_title: 'Cursor 实战：30 分钟搭建 SaaS 应用',
    current_plays: 35000,
    predicted_final_plays: 280000,
    predicted_tier: '💎10万+',
    confidence: 0.81,
    hours_since_publish: 12.0,
  },
  {
    id: 4,
    platform: 'douyin',
    video_title: '2026 年最值得学的 5 个 AI 工具',
    current_plays: 4200,
    predicted_final_plays: 18000,
    predicted_tier: '🥉1-2万',
    confidence: 0.45,
    hours_since_publish: 2.8,
  },
  {
    id: 5,
    platform: 'xiaohongshu',
    video_title: '小红书爆款笔记的 7 个隐藏规律',
    current_plays: 21000,
    predicted_final_plays: 95000,
    predicted_tier: '🥇5-10万',
    confidence: 0.68,
    hours_since_publish: 8.5,
  },
  {
    id: 6,
    platform: 'bilibili',
    video_title: 'AI 编程助手横评：Cursor vs Copilot vs Trae',
    current_plays: 6800,
    predicted_final_plays: 32000,
    predicted_tier: '📦2-5万',
    confidence: 0.52,
    hours_since_publish: 3.5,
  },
];

// 生成演示增长曲线数据（逻辑斯蒂增长模型）
function makeDemoGrowth(predicted: number, confidence: number): GrowthData {
  const points: GrowthPoint[] = [];
  const maxHours = 48;
  for (let h = 0.5; h <= maxHours; h += 0.5) {
    // 逻辑斯蒂曲线：前期慢、中期快、后期趋稳
    const ratio = 1 / (1 + Math.exp(-(h - 10) / 4));
    const noise = 1 + Math.sin(h * 2) * 0.03;
    points.push({
      hours: h,
      plays: Math.round(predicted * ratio * noise),
      predicted,
    });
  }
  return { points, predicted_final: predicted, confidence };
}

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

// 增长曲线 SVG 图表（手动绘制，不依赖外部图表库）
function GrowthChart({ data }: { data: GrowthData }) {
  const width = 600;
  const height = 280;
  const padding = { top: 24, right: 30, bottom: 44, left: 60 };
  const innerWidth = width - padding.left - padding.right;
  const innerHeight = height - padding.top - padding.bottom;

  const maxHours = Math.max(...data.points.map((p) => p.hours), 1);
  const maxPlays = Math.max(
    ...data.points.map((p) => p.plays),
    data.predicted_final,
    1,
  );

  // 坐标映射函数
  const xScale = (h: number) => padding.left + (h / maxHours) * innerWidth;
  const yScale = (p: number) =>
    padding.top + innerHeight - (p / maxPlays) * innerHeight;

  // 实际播放量折线路径
  const linePath = data.points
    .map(
      (p, i) =>
        `${i === 0 ? 'M' : 'L'} ${xScale(p.hours).toFixed(2)} ${yScale(p.plays).toFixed(2)}`,
    )
    .join(' ');

  // 置信区间上下界（基于置信度计算）
  const margin = (1 - data.confidence) * data.predicted_final * 0.5;
  const upper = data.predicted_final + margin;
  const lower = Math.max(0, data.predicted_final - margin);

  // 坐标轴刻度
  const xTicks = Array.from({ length: 6 }, (_, i) => (maxHours / 5) * i);
  const yTicks = Array.from({ length: 6 }, (_, i) => (maxPlays / 5) * i);

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full"
      style={{ height: 'auto' }}
    >
      {/* 置信区间带（浅色区域） */}
      <rect
        x={padding.left}
        y={yScale(upper)}
        width={innerWidth}
        height={Math.max(0, yScale(lower) - yScale(upper))}
        fill="var(--gold-200)"
        opacity={0.3}
      />

      {/* 横向网格线 */}
      {yTicks.map((t) => (
        <line
          key={`grid-${t}`}
          x1={padding.left}
          y1={yScale(t)}
          x2={width - padding.right}
          y2={yScale(t)}
          stroke="var(--ink-100)"
          strokeWidth={1}
        />
      ))}

      {/* X 轴 / Y 轴 */}
      <line
        x1={padding.left}
        y1={padding.top + innerHeight}
        x2={width - padding.right}
        y2={padding.top + innerHeight}
        stroke="var(--ink-300)"
        strokeWidth={1}
      />
      <line
        x1={padding.left}
        y1={padding.top}
        x2={padding.left}
        y2={padding.top + innerHeight}
        stroke="var(--ink-300)"
        strokeWidth={1}
      />

      {/* X 轴刻度标签 */}
      {xTicks.map((t) => (
        <text
          key={`xt-${t}`}
          x={xScale(t)}
          y={padding.top + innerHeight + 18}
          textAnchor="middle"
          fontSize={11}
          fill="var(--ink-500)"
        >
          {t.toFixed(1)}h
        </text>
      ))}
      {/* Y 轴刻度标签 */}
      {yTicks.map((t) => (
        <text
          key={`yt-${t}`}
          x={padding.left - 8}
          y={yScale(t) + 4}
          textAnchor="end"
          fontSize={11}
          fill="var(--ink-500)"
        >
          {formatNumber(t)}
        </text>
      ))}

      {/* 预测最终值虚线 */}
      <line
        x1={padding.left}
        y1={yScale(data.predicted_final)}
        x2={width - padding.right}
        y2={yScale(data.predicted_final)}
        stroke="var(--gold-500)"
        strokeWidth={1.5}
        strokeDasharray="6 4"
      />
      <text
        x={width - padding.right}
        y={yScale(data.predicted_final) - 6}
        textAnchor="end"
        fontSize={11}
        fill="var(--gold-600)"
        fontWeight={600}
      >
        预测 {formatNumber(data.predicted_final)}
      </text>

      {/* 实际播放量折线 */}
      <path
        d={linePath}
        fill="none"
        stroke="var(--gold-400)"
        strokeWidth={2}
        strokeLinejoin="round"
        strokeLinecap="round"
      />

      {/* 数据点 */}
      {data.points.map((p, i) => (
        <circle
          key={`pt-${i}`}
          cx={xScale(p.hours)}
          cy={yScale(p.plays)}
          r={2}
          fill="var(--gold-500)"
        />
      ))}

      {/* X 轴标题 */}
      <text
        x={padding.left + innerWidth / 2}
        y={height - 8}
        textAnchor="middle"
        fontSize={11}
        fill="var(--ink-700)"
      >
        发布后时长（小时）
      </text>
    </svg>
  );
}

// 预测卡片
function PredictionCard({
  item,
  onClick,
  isSelected,
}: {
  item: PredictionItem;
  onClick: () => void;
  isSelected: boolean;
}) {
  const tierStyle = getTierStyle(item.predicted_tier);
  // 预计增长率
  const growthRate =
    item.current_plays > 0
      ? ((item.predicted_final_plays - item.current_plays) /
          item.current_plays) *
        100
      : 0;

  return (
    <div
      onClick={onClick}
      className="card cursor-pointer transition-all"
      style={{
        borderColor: isSelected ? 'var(--gold-400)' : 'var(--ink-100)',
        boxShadow: isSelected
          ? '0 4px 16px rgba(212, 165, 116, 0.25)'
          : undefined,
      }}
    >
      {/* 视频缩略图占位 */}
      <div
        className="mb-3 flex h-24 items-center justify-center rounded-lg"
        style={{
          background:
            'linear-gradient(135deg, var(--gold-100), var(--gold-200))',
        }}
      >
        <span className="text-3xl">🎬</span>
      </div>

      {/* 标题 */}
      <h4
        className="line-clamp-2 text-sm font-medium"
        style={{ color: 'var(--ink-900)' }}
      >
        {item.video_title}
      </h4>

      {/* 平台标识 + 发布时长 */}
      <div className="mt-2 flex items-center gap-2">
        <span
          className="tag"
          style={{
            backgroundColor: 'var(--gold-50)',
            color: 'var(--gold-600)',
          }}
        >
          {PLATFORM_LABEL[item.platform as PlatformName] || item.platform}
        </span>
        <span className="text-xs" style={{ color: 'var(--ink-500)' }}>
          已发布 {item.hours_since_publish.toFixed(1)} 小时
        </span>
      </div>

      {/* 当前 / 预测播放量 */}
      <div className="mt-3 grid grid-cols-2 gap-2">
        <div>
          <div className="text-xs" style={{ color: 'var(--ink-500)' }}>
            当前播放
          </div>
          <div
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-900)' }}
          >
            {formatNumber(item.current_plays)}
          </div>
        </div>
        <div>
          <div className="text-xs" style={{ color: 'var(--ink-500)' }}>
            预测最终
          </div>
          <div
            className="text-sm font-semibold"
            style={{ color: 'var(--gold-600)' }}
          >
            {formatNumber(item.predicted_final_plays)}
          </div>
        </div>
      </div>

      {/* 预计增长率 */}
      <div className="mt-2 text-xs" style={{ color: 'var(--ink-500)' }}>
        预计增长{' '}
        <span style={{ color: '#16a34a', fontWeight: 600 }}>
          +{growthRate.toFixed(0)}%
        </span>
      </div>

      {/* 置信度进度条 */}
      <div className="mt-3">
        <div className="flex items-center justify-between text-xs">
          <span style={{ color: 'var(--ink-500)' }}>置信度</span>
          <span style={{ color: 'var(--ink-700)', fontWeight: 600 }}>
            {(item.confidence * 100).toFixed(0)}%
          </span>
        </div>
        <div
          className="mt-1 h-2 overflow-hidden rounded-full"
          style={{ backgroundColor: 'var(--ink-100)' }}
        >
          <div
            className="h-full rounded-full transition-all"
            style={{
              width: `${item.confidence * 100}%`,
              backgroundColor: 'var(--gold-400)',
            }}
          />
        </div>
      </div>

      {/* 预测层级标识 */}
      <div className="mt-3 flex items-center justify-between">
        <span
          className="tag"
          style={{
            backgroundColor: tierStyle.bg,
            color: tierStyle.color,
          }}
        >
          {item.predicted_tier}
        </span>
        <span className="text-xs" style={{ color: 'var(--ink-300)' }}>
          点击查看增长曲线 →
        </span>
      </div>
    </div>
  );
}

export default function ReviewPage() {
  const outputs = useAppStore((s) => s.outputs);
  const updateOutput = useAppStore((s) => s.updateOutput);
  const setStage = useAppStore((s) => s.setStage);
  const [period, setPeriod] = useState<'weekly' | 'monthly'>('weekly');

  // ===== 预测功能状态 =====
  const [predictions, setPredictions] = useState<PredictionItem[]>(
    DEMO_PREDICTIONS,
  );
  const [predictionPlatform, setPredictionPlatform] = useState<
    'all' | 'douyin' | 'xiaohongshu' | 'bilibili'
  >('all');
  const [selectedPrediction, setSelectedPrediction] =
    useState<PredictionItem | null>(null);
  const [growthData, setGrowthData] = useState<GrowthData | null>(null);
  const [growthLoading, setGrowthLoading] = useState(false);

  useEffect(() => {
    if (!outputs.review) {
      updateOutput('review', DEMO_REVIEW);
    }
    setStage('review', 'awaiting_approval');
  }, [outputs.review, updateOutput, setStage]);

  // 获取最新预测列表（后端未就绪时回退到演示数据）
  useEffect(() => {
    let mounted = true;
    predictionAPI
      .getLatest(
        predictionPlatform === 'all' ? undefined : predictionPlatform,
      )
      .then((res) => {
        if (mounted && res.code === 0 && Array.isArray(res.data)) {
          setPredictions(res.data as PredictionItem[]);
        }
      })
      .catch(() => {
        // 后端未就绪，使用演示数据并按平台筛选
        if (mounted) {
          setPredictions(
            predictionPlatform === 'all'
              ? DEMO_PREDICTIONS
              : DEMO_PREDICTIONS.filter(
                  (p) => p.platform === predictionPlatform,
                ),
          );
        }
      });
    return () => {
      mounted = false;
    };
  }, [predictionPlatform]);

  // 获取增长曲线数据（点击卡片时触发）
  useEffect(() => {
    if (!selectedPrediction) {
      setGrowthData(null);
      return;
    }
    let mounted = true;
    setGrowthLoading(true);
    predictionAPI
      .getGrowth(selectedPrediction.id)
      .then((res) => {
        if (mounted && res.code === 0 && res.data) {
          setGrowthData(res.data as GrowthData);
        }
      })
      .catch(() => {
        // 后端未就绪，使用演示增长曲线
        if (mounted) {
          setGrowthData(
            makeDemoGrowth(
              selectedPrediction.predicted_final_plays,
              selectedPrediction.confidence,
            ),
          );
        }
      })
      .finally(() => {
        if (mounted) setGrowthLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [selectedPrediction]);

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

      {/* ===== 播放量预测概览 ===== */}
      <section className="space-y-4">
        {/* 标题 + 平台筛选 Tab */}
        <div className="card">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2
                className="text-base font-semibold"
                style={{ color: 'var(--ink-900)' }}
              >
                📈 播放量预测
              </h2>
              <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
                基于早期数据的增长曲线预测 · 点击卡片查看增长详情
              </p>
            </div>
            <div
              className="flex gap-1 rounded-lg p-1"
              style={{ backgroundColor: 'var(--ink-50)' }}
            >
              {(
                [
                  { key: 'all', label: '全部' },
                  { key: 'douyin', label: '抖音' },
                  { key: 'xiaohongshu', label: '小红书' },
                  { key: 'bilibili', label: 'B站' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setPredictionPlatform(tab.key)}
                  className="rounded-md px-3 py-1 text-xs font-medium transition-colors"
                  style={{
                    backgroundColor:
                      predictionPlatform === tab.key
                        ? 'var(--gold-400)'
                        : 'transparent',
                    color:
                      predictionPlatform === tab.key
                        ? 'white'
                        : 'var(--ink-500)',
                  }}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* 预测卡片网格 */}
        {predictions.length === 0 ? (
          <div
            className="card text-center text-sm"
            style={{ color: 'var(--ink-500)' }}
          >
            暂无预测数据
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {predictions.map((item) => (
              <PredictionCard
                key={item.id}
                item={item}
                onClick={() =>
                  setSelectedPrediction(
                    selectedPrediction?.id === item.id ? null : item,
                  )
                }
                isSelected={selectedPrediction?.id === item.id}
              />
            ))}
          </div>
        )}

        {/* 增长曲线展开区（点击卡片后显示） */}
        {selectedPrediction && (
          <div className="card">
            <div className="flex items-start justify-between">
              <div className="flex-1">
                <h3
                  className="text-sm font-semibold"
                  style={{ color: 'var(--ink-900)' }}
                >
                  增长曲线 · {selectedPrediction.video_title}
                </h3>
                <p
                  className="mt-1 text-xs"
                  style={{ color: 'var(--ink-500)' }}
                >
                  {PLATFORM_LABEL[
                    selectedPrediction.platform as PlatformName
                  ] || selectedPrediction.platform}
                  {' · '}置信度{' '}
                  {(selectedPrediction.confidence * 100).toFixed(0)}%
                  {' · '}
                  {selectedPrediction.predicted_tier}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedPrediction(null)}
                className="rounded-md p-1 text-sm transition-colors hover:bg-gray-100"
                style={{ color: 'var(--ink-500)' }}
                aria-label="关闭"
              >
                ✕
              </button>
            </div>
            <div className="mt-4">
              {growthLoading ? (
                <div
                  className="flex h-60 items-center justify-center text-sm"
                  style={{ color: 'var(--ink-500)' }}
                >
                  加载中...
                </div>
              ) : growthData ? (
                <GrowthChart data={growthData} />
              ) : null}
            </div>
            {/* 图例 */}
            <div
              className="mt-3 flex flex-wrap items-center gap-4 text-xs"
              style={{ color: 'var(--ink-500)' }}
            >
              <div className="flex items-center gap-1.5">
                <span
                  className="inline-block h-0.5 w-4"
                  style={{ backgroundColor: 'var(--gold-400)' }}
                />
                实际播放量
              </div>
              <div className="flex items-center gap-1.5">
                <span
                  className="inline-block h-0 w-4 border-t-2 border-dashed"
                  style={{ borderColor: 'var(--gold-500)' }}
                />
                预测最终值
              </div>
              <div className="flex items-center gap-1.5">
                <span
                  className="inline-block h-2 w-4 rounded"
                  style={{
                    backgroundColor: 'var(--gold-200)',
                    opacity: 0.5,
                  }}
                />
                置信区间
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
