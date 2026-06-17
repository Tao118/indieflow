import type { Metadata } from 'next';
import './globals.css';
import Sidebar from '@/components/Sidebar';
import MobileHeader from '@/components/MobileHeader';

export const metadata: Metadata = {
  title: 'CreatorFlow',
  description: '博主全链路 AI 数字员工系统 - 多智能体平台',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body>
        <div className="min-h-screen">
          <Sidebar />
          <div className="md:pl-64">
            <MobileHeader />
            <main className="min-h-screen px-4 py-6 sm:px-6 lg:px-8">
              {children}
            </main>
          </div>
        </div>
      </body>
    </html>
  );
}
