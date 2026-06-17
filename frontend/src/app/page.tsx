import { redirect } from 'next/navigation';

export default function HomePage() {
  // 首页占位：重定向到 /dashboard
  redirect('/dashboard');
}
