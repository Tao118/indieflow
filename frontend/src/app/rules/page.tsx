'use client';

import { Fragment, useCallback, useEffect, useState } from 'react';
import { useAppStore } from '@/lib/store';
import { rulesAPI } from '@/lib/api';
import type { PlatformName } from '@/types';

const DEMO_USER_ID = 1;

const PLATFORMS: { key: PlatformName; label: string }[] = [
  { key: 'wechat', label: '公众号' },
  { key: 'xiaohongshu', label: '小红书' },
  { key: 'bilibili', label: 'B站' },
  { key: 'douyin', label: '抖音' },
  { key: 'weibo', label: '微博' },
  { key: 'shipinhao', label: '视频号' },
];

const WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
const TIME_SLOTS = ['早 7-9', '午 12-14', '晚 18-20', '夜 21-23'];

// publishTimes 编码格式：`platform:weekday:slot` 例如 `wechat:0:1`
function encodeSlot(platform: PlatformName, dayIdx: number, slotIdx: number): string {
  return `${platform}:${dayIdx}:${slotIdx}`;
}

function parseSlot(slot: string): {
  platform: PlatformName;
  dayIdx: number;
  slotIdx: number;
} | null {
  const parts = slot.split(':');
  if (parts.length !== 3) return null;
  return {
    platform: parts[0] as PlatformName,
    dayIdx: parseInt(parts[1], 10),
    slotIdx: parseInt(parts[2], 10),
  };
}

export default function RulesPage() {
  const rulesState = useAppStore((s) => ({
    publishTimes: s.publishTimes,
    dailyLimit: s.dailyLimit,
    autoReplyKeywords: s.autoReplyKeywords,
    priceFloor: s.priceFloor,
    revisionLimit: s.revisionLimit,
  }));
  const setRules = useAppStore((s) => s.setRules);
  const updateRule = useAppStore((s) => s.updateRule);
  const setLoading = useAppStore((s) => s.setLoading);
  const setError = useAppStore((s) => s.setError);
  const loading = useAppStore((s) => s.loading);
  const error = useAppStore((s) => s.error);

  const [keywordInput, setKeywordInput] = useState('');
  const [saved, setSaved] = useState(false);

  // 加载规则
  const loadRules = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await rulesAPI.get(DEMO_USER_ID);
      const rule = res.data;
      setRules({
        publishTimes: rule.publish_times,
        dailyLimit: rule.daily_limit,
        autoReplyKeywords: rule.auto_reply_keywords,
        priceFloor: rule.price_floor,
        revisionLimit: rule.revision_limit,
      });
    } catch (err) {
      // 后端未就绪时静默使用默认值
      setError(
        err instanceof Error
          ? `加载规则失败：${err.message}（使用默认值）`
          : null,
      );
    } finally {
      setLoading(false);
    }
  }, [setRules, setLoading, setError]);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  const toggleSlot = useCallback(
    (platform: PlatformName, dayIdx: number, slotIdx: number) => {
      const slot = encodeSlot(platform, dayIdx, slotIdx);
      const exists = rulesState.publishTimes.includes(slot);
      const next = exists
        ? rulesState.publishTimes.filter((s) => s !== slot)
        : [...rulesState.publishTimes, slot];
      updateRule('publishTimes', next);
    },
    [rulesState.publishTimes, updateRule],
  );

  const addKeyword = useCallback(() => {
    const kw = keywordInput.trim();
    if (!kw) return;
    if (rulesState.autoReplyKeywords.includes(kw)) {
      setKeywordInput('');
      return;
    }
    updateRule('autoReplyKeywords', [...rulesState.autoReplyKeywords, kw]);
    setKeywordInput('');
  }, [keywordInput, rulesState.autoReplyKeywords, updateRule]);

  const removeKeyword = useCallback(
    (kw: string) => {
      updateRule(
        'autoReplyKeywords',
        rulesState.autoReplyKeywords.filter((k) => k !== kw),
      );
    },
    [rulesState.autoReplyKeywords, updateRule],
  );

  const handleSave = useCallback(async () => {
    setLoading(true);
    setError(null);
    setSaved(false);
    try {
      await rulesAPI.update(DEMO_USER_ID, {
        publish_times: rulesState.publishTimes,
        daily_limit: rulesState.dailyLimit,
        auto_reply_keywords: rulesState.autoReplyKeywords,
        price_floor: rulesState.priceFloor,
        revision_limit: rulesState.revisionLimit,
      });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setLoading(false);
    }
  }, [rulesState, setLoading, setError]);

  const isSlotSelected = (platform: PlatformName, dayIdx: number, slotIdx: number) =>
    rulesState.publishTimes.includes(encodeSlot(platform, dayIdx, slotIdx));

  return (
    <div className="space-y-6">
      {/* 顶部 */}
      <section className="card">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-xl font-semibold" style={{ color: 'var(--ink-900)' }}>
              规则配置
            </h1>
            <p className="mt-1 text-sm" style={{ color: 'var(--ink-500)' }}>
              配置发布偏好、自动回复、报价底线等规则
            </p>
          </div>
          <button
            type="button"
            className="btn-gold"
            onClick={handleSave}
            disabled={loading}
          >
            {loading ? '保存中...' : saved ? '已保存 ✓' : '保存规则'}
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

      {/* 发布时间偏好矩阵 */}
      <section className="card">
        <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
          发布时间偏好
        </h2>
        <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
          点击单元格选择各平台在每周各时段的发布窗口
        </p>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr>
                <th
                  className="sticky left-0 border p-2 text-left"
                  style={{ borderColor: 'var(--ink-100)', backgroundColor: 'var(--ink-50)' }}
                >
                  平台 / 时段
                </th>
                {WEEKDAYS.map((day) => (
                  <th
                    key={day}
                    className="border p-2"
                    style={{ borderColor: 'var(--ink-100)' }}
                  >
                    {day}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {PLATFORMS.map((platform) => (
                <Fragment key={platform.key}>
                  {TIME_SLOTS.map((slot, slotIdx) => (
                    <tr key={`${platform.key}-${slotIdx}`}>
                      {slotIdx === 0 && (
                        <td
                          rowSpan={TIME_SLOTS.length}
                          className="sticky left-0 border p-2 font-medium"
                          style={{
                            borderColor: 'var(--ink-100)',
                            backgroundColor: 'var(--ink-50)',
                            color: 'var(--ink-900)',
                          }}
                        >
                          {platform.label}
                        </td>
                      )}
                      {WEEKDAYS.map((_, dayIdx) => {
                        const selected = isSlotSelected(platform.key, dayIdx, slotIdx);
                        return (
                          <td
                            key={`${platform.key}-${dayIdx}-${slotIdx}`}
                            className="border p-1"
                            style={{ borderColor: 'var(--ink-100)' }}
                          >
                            <button
                              type="button"
                              onClick={() => toggleSlot(platform.key, dayIdx, slotIdx)}
                              className="h-8 w-full min-w-[40px] rounded text-[10px] transition-colors"
                              style={{
                                backgroundColor: selected
                                  ? 'var(--gold-400)'
                                  : 'transparent',
                                color: selected ? 'white' : 'var(--ink-500)',
                                fontWeight: selected ? 600 : 400,
                              }}
                              title={`${platform.label} ${WEEKDAYS[dayIdx]} ${slot}`}
                            >
                              {selected ? '✓' : slot}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 其他规则 */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {/* 每日发布上限 */}
        <div className="card">
          <label
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-700)' }}
          >
            每日发布上限
          </label>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
            单日所有平台合计发布条数上限
          </p>
          <input
            type="number"
            min={1}
            max={50}
            value={rulesState.dailyLimit}
            onChange={(e) =>
              updateRule('dailyLimit', parseInt(e.target.value, 10) || 0)
            }
            className="input mt-3"
          />
        </div>

        {/* 报价底线 */}
        <div className="card">
          <label
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-700)' }}
          >
            报价底线（元）
          </label>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
            低于此报价的商务合作自动拒绝
          </p>
          <input
            type="number"
            min={0}
            value={rulesState.priceFloor}
            onChange={(e) =>
              updateRule('priceFloor', parseInt(e.target.value, 10) || 0)
            }
            className="input mt-3"
          />
        </div>

        {/* 改稿上限 */}
        <div className="card">
          <label
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-700)' }}
          >
            改稿上限
          </label>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
            单条内容最多允许的改稿次数
          </p>
          <input
            type="number"
            min={0}
            max={10}
            value={rulesState.revisionLimit}
            onChange={(e) =>
              updateRule('revisionLimit', parseInt(e.target.value, 10) || 0)
            }
            className="input mt-3"
          />
        </div>

        {/* 自动回复关键词 */}
        <div className="card">
          <label
            className="text-sm font-semibold"
            style={{ color: 'var(--ink-700)' }}
          >
            自动回复关键词
          </label>
          <p className="mt-1 text-xs" style={{ color: 'var(--ink-500)' }}>
            评论命中关键词时自动回复（回车添加）
          </p>
          <div className="mt-3 flex gap-2">
            <input
              type="text"
              value={keywordInput}
              onChange={(e) => setKeywordInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  addKeyword();
                }
              }}
              className="input"
              placeholder="输入关键词后回车"
            />
            <button type="button" className="btn-ghost" onClick={addKeyword}>
              添加
            </button>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {rulesState.autoReplyKeywords.length === 0 && (
              <span className="text-xs" style={{ color: 'var(--ink-500)' }}>
                暂无关键词
              </span>
            )}
            {rulesState.autoReplyKeywords.map((kw) => (
              <span
                key={kw}
                className="tag tag-gold"
                style={{ cursor: 'default' }}
              >
                {kw}
                <button
                  type="button"
                  onClick={() => removeKeyword(kw)}
                  className="ml-1.5 text-xs"
                  style={{ color: 'var(--gold-600)' }}
                  aria-label={`移除 ${kw}`}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        </div>
      </section>

      {/* 已选发布时段预览 */}
      {rulesState.publishTimes.length > 0 && (
        <section className="card">
          <h2 className="text-sm font-semibold" style={{ color: 'var(--ink-700)' }}>
            已选发布时段（{rulesState.publishTimes.length}）
          </h2>
          <div className="mt-3 flex flex-wrap gap-2">
            {rulesState.publishTimes.map((slot) => {
              const parsed = parseSlot(slot);
              if (!parsed) return null;
              return (
                <span key={slot} className="tag tag-gold">
                  {PLATFORMS.find((p) => p.key === parsed.platform)?.label} ·{' '}
                  {WEEKDAYS[parsed.dayIdx]} · {TIME_SLOTS[parsed.slotIdx]}
                </span>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
