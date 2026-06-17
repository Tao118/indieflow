'use client';

import type { Stage, StageStatus } from '@/types';

interface StageProgressProps {
  currentStage: Stage | null;
  stageStatus?: StageStatus | null;
  /** 各阶段状态映射，若提供则按此判断填充 */
  stageStatusMap?: Partial<Record<Stage, StageStatus>>;
  className?: string;
}

const STAGES: { key: Stage; label: string }[] = [
  { key: 'topic', label: '选题' },
  { key: 'creation', label: '创作' },
  { key: 'distribution', label: '分发' },
  { key: 'interaction', label: '互动' },
  { key: 'monetization', label: '变现' },
  { key: 'review', label: '复盘' },
];

const STAGE_ORDER: Stage[] = [
  'topic',
  'creation',
  'distribution',
  'interaction',
  'monetization',
  'review',
];

function isCompleted(
  stage: Stage,
  currentStage: Stage | null,
  stageStatusMap?: Partial<Record<Stage, StageStatus>>,
): boolean {
  if (stageStatusMap) {
    const s = stageStatusMap[stage];
    if (s === 'completed' || s === 'approved') return true;
  }
  if (!currentStage) return false;
  if (currentStage === 'completed') return true;
  const currentIdx = STAGE_ORDER.indexOf(currentStage);
  const stageIdx = STAGE_ORDER.indexOf(stage);
  return stageIdx < currentIdx;
}

function isCurrent(
  stage: Stage,
  currentStage: Stage | null,
): boolean {
  return currentStage === stage;
}

export default function StageProgress({
  currentStage,
  stageStatus,
  stageStatusMap,
  className = '',
}: StageProgressProps) {
  return (
    <div className={`flex items-center justify-between ${className}`}>
      {STAGES.map((s, idx) => {
        const completed = isCompleted(s.key, currentStage, stageStatusMap);
        const current = isCurrent(s.key, currentStage);
        const awaiting =
          stageStatusMap?.[s.key] === 'awaiting_approval';

        return (
          <div
            key={s.key}
            className="flex flex-1 flex-col items-center relative"
          >
            {/* 连线（除第一个外） */}
            {idx > 0 && (
              <div
                className="absolute top-3 right-1/2 h-0.5 w-full -translate-y-1/2"
                style={{
                  backgroundColor: completed
                    ? 'var(--gold-400)'
                    : 'var(--ink-100)',
                }}
              />
            )}
            {/* 圆点 */}
            <div
              className={`relative z-10 flex h-6 w-6 items-center justify-center rounded-full border-2 transition-all ${
                current ? 'pulse-gold' : ''
              }`}
              style={{
                backgroundColor: completed
                  ? 'var(--gold-400)'
                  : current
                    ? 'var(--gold-50)'
                    : 'white',
                borderColor: completed
                  ? 'var(--gold-400)'
                  : current
                    ? 'var(--gold-400)'
                    : awaiting
                      ? 'var(--gold-300)'
                      : 'var(--ink-300)',
              }}
            >
              {completed && (
                <svg
                  width="12"
                  height="12"
                  viewBox="0 0 12 12"
                  fill="none"
                  aria-hidden="true"
                >
                  <path
                    d="M2 6L5 9L10 3"
                    stroke="white"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              )}
              {current && !completed && (
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: 'var(--gold-400)' }}
                />
              )}
            </div>
            {/* 阶段名 */}
            <span
              className="mt-1.5 text-xs font-medium"
              style={{
                color: current
                  ? 'var(--gold-600)'
                  : completed
                    ? 'var(--ink-700)'
                    : 'var(--ink-500)',
              }}
            >
              {s.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}
