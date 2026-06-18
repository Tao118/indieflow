import { redirect } from 'next/navigation';

export default function HomePage() {
  // 首页：展示落地页，点击「立即体验」进入 /dashboard
  redirect('/CreatorFlow.html');
}
