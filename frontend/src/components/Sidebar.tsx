'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect } from 'react';
import { useAppStore } from '@/lib/store';
import type { Stage } from '@/types';

interface NavItem {
  href: string;
  label: string;
  pageKey: string;
  icon: string;
}

const NAV_ITEMS: NavItem[] = [
  { href: '/dashboard', label: 'Dashboard', pageKey: 'dashboard', icon: '◆' },
  { href: '/topic-approval', label: '选题审批', pageKey: 'topic-approval', icon: '①' },
  { href: '/content-review', label: '内容审核', pageKey: 'content-review', icon: '②' },
  { href: '/publish-plan', label: '发布计划', pageKey: 'publish-plan', icon: '③' },
  { href: '/rules', label: '规则配置', pageKey: 'rules', icon: '⚙' },
  { href: '/review', label: '数据复盘', pageKey: 'review', icon: '④' },
  { href: '/comments', label: '评论管理', pageKey: 'comments', icon: '💬' },
  { href: '/guide', label: '使用说明', pageKey: 'guide', icon: '📖' },
  { href: '/settings', label: '设置', pageKey: 'settings', icon: '◐' },
];

const STAGE_DOTS: Stage[] = [
  'topic',
  'creation',
  'distribution',
  'interaction',
  'monetization',
  'review',
];

export default function Sidebar() {
  const pathname = usePathname();
  const sidebarOpen = useAppStore((s) => s.sidebarOpen);
  const setSidebarOpen = useAppStore((s) => s.setSidebarOpen);
  const setActivePage = useAppStore((s) => s.setActivePage);
  const currentStage = useAppStore((s) => s.currentStage);
  const outputs = useAppStore((s) => s.outputs);

  // 路由变化时同步 activePage
  useEffect(() => {
    const matched = NAV_ITEMS.find((item) => pathname?.startsWith(item.href));
    if (matched) setActivePage(matched.pageKey);
  }, [pathname, setActivePage]);

  // 根据输出推断已完成阶段
  const completedStages = new Set<Stage>();
  (Object.keys(outputs) as Stage[]).forEach((k) => {
    if (k !== 'completed' && (outputs as Record<string, unknown>)[k]) completedStages.add(k);
  });

  const isActive = (href: string) =>
    pathname === href || pathname?.startsWith(href + '/');

  return (
    <>
      {/* 移动端遮罩 */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed left-0 top-0 z-40 flex h-screen w-64 flex-col border-r bg-white transition-transform duration-200 md:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0'
        }`}
        style={{ borderColor: 'var(--ink-100)' }}
      >
        {/* Logo */}
        <div
          className="flex h-16 items-center gap-2 border-b px-5"
          style={{ borderColor: 'var(--ink-100)' }}
        >
          <div
            className="flex h-9 w-9 items-center justify-center rounded-lg text-white"
            style={{
              background:
                'linear-gradient(135deg, var(--gold-400), var(--gold-500))',
            }}
          >
            <span className="text-lg font-bold">C</span>
          </div>
          <div>
            <div
              className="text-base font-semibold"
              style={{ color: 'var(--ink-900)' }}
            >
              CreatorFlow
            </div>
            <div className="text-[10px]" style={{ color: 'var(--ink-500)' }}>
              博主全链路 AI 数字员工
            </div>
          </div>
        </div>

        {/* 导航 */}
        <nav className="flex-1 overflow-y-auto px-3 py-4">
          <ul className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const active = isActive(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={() => setSidebarOpen(false)}
                    className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                      active ? '' : 'hover:bg-gray-50'
                    }`}
                    style={{
                      backgroundColor: active
                        ? 'var(--gold-50)'
                        : 'transparent',
                      color: active
                        ? 'var(--gold-600)'
                        : 'var(--ink-700)',
                    }}
                  >
                    <span
                      className="text-base"
                      style={{
                        color: active
                          ? 'var(--gold-500)'
                          : 'var(--ink-500)',
                      }}
                    >
                      {item.icon}
                    </span>
                    <span>{item.label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        {/* 底部阶段进度 */}
        <div
          className="border-t px-5 py-4"
          style={{ borderColor: 'var(--ink-100)' }}
        >
          <div
            className="mb-2 text-xs font-medium"
            style={{ color: 'var(--ink-500)' }}
          >
            工作流进度
          </div>
          <div className="flex items-center justify-between">
            {STAGE_DOTS.map((stage, idx) => {
              const completed = completedStages.has(stage);
              const isCurrent = currentStage === stage;
              return (
                <div key={stage} className="flex items-center">
                  <div
                    className={`h-2.5 w-2.5 rounded-full transition-all ${
                      isCurrent ? 'pulse-gold' : ''
                    }`}
                    style={{
                      backgroundColor: completed
                        ? 'var(--gold-400)'
                        : isCurrent
                          ? 'var(--gold-300)'
                          : 'var(--ink-100)',
                    }}
                    title={stage}
                  />
                  {idx < STAGE_DOTS.length - 1 && (
                    <div
                      className="h-0.5 w-3"
                      style={{
                        backgroundColor: completed
                          ? 'var(--gold-300)'
                          : 'var(--ink-100)',
                      }}
                    />
                  )}
                </div>
              );
            })}
          </div>
          <div
            className="mt-2 text-[10px]"
            style={{ color: 'var(--ink-500)' }}
          >
            当前阶段：{currentStage || '未启动'}
          </div>
        </div>
      </aside>
    </>
  );
}
