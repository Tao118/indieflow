'use client';

import { useAppStore } from '@/lib/store';

export default function MobileHeader() {
  const toggleSidebar = useAppStore((s) => s.toggleSidebar);

  return (
    <header
      className="sticky top-0 z-20 flex h-14 items-center justify-between border-b bg-white/95 px-4 backdrop-blur md:hidden"
      style={{ borderColor: 'var(--ink-100)' }}
    >
      <button
        type="button"
        onClick={toggleSidebar}
        className="flex h-9 w-9 items-center justify-center rounded-lg hover:bg-gray-100"
        aria-label="切换侧边栏"
      >
        <svg
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M3 5H17M3 10H17M3 15H17"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      </button>
      <div
        className="text-base font-semibold"
        style={{ color: 'var(--gold-600)' }}
      >
        CreatorFlow
      </div>
      <div className="h-9 w-9" />
    </header>
  );
}
