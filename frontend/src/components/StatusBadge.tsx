'use client';

import type { StageStatus } from '@/types';

interface StatusBadgeProps {
  status: StageStatus | null | undefined;
  className?: string;
}

const STATUS_MAP: Record<
  StageStatus,
  { label: string; bg: string; text: string }
> = {
  pending: { label: '待处理', bg: 'bg-gray-100', text: 'text-gray-600' },
  running: { label: '运行中', bg: 'bg-blue-100', text: 'text-blue-700' },
  awaiting_approval: {
    label: '待审批',
    bg: 'bg-amber-100',
    text: 'text-amber-700',
  },
  approved: { label: '已通过', bg: 'bg-green-100', text: 'text-green-700' },
  rejected: { label: '已拒绝', bg: 'bg-red-100', text: 'text-red-700' },
  completed: { label: '已完成', bg: 'bg-gray-200', text: 'text-gray-700' },
};

export default function StatusBadge({ status, className = '' }: StatusBadgeProps) {
  if (!status) {
    return (
      <span
        className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium bg-gray-100 text-gray-500 ${className}`}
      >
        未开始
      </span>
    );
  }

  const conf = STATUS_MAP[status];
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${conf.bg} ${conf.text} ${className}`}
    >
      {conf.label}
    </span>
  );
}
