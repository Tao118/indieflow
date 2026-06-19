'use client';

import { useState } from 'react';

interface Section {
  id: string;
  title: string;
  icon: string;
}

const SECTIONS: Section[] = [
  { id: 'overview', title: '一、CreatorFlow 是什么', icon: '🌟' },
  { id: 'quick-start', title: '二、快速开始（5 分钟上手）', icon: '🚀' },
  { id: 'workflow', title: '三、六大环节工作流详解', icon: '⚙️' },
  { id: 'topic-approval', title: '四、选题审批怎么用', icon: '①' },
  { id: 'content-review', title: '五、内容审核怎么用', icon: '②' },
  { id: 'publish-plan', title: '六、发布计划怎么用', icon: '③' },
  { id: 'rules', title: '七、规则配置怎么用', icon: '⚙' },
  { id: 'platform-accounts', title: '八、平台账号接入指南', icon: '🔗' },
  { id: 'review', title: '九、数据复盘怎么用', icon: '④' },
  { id: 'settings', title: '十、设置与 API Key 配置', icon: '◐' },
  { id: 'feishu-sync', title: '十一、飞书数据同步', icon: '🗂️' },
  { id: 'telegram-notify', title: '十二、Telegram 通知', icon: '✈️' },
  { id: 'prediction', title: '十三、视频播放量预测', icon: '🔮' },
  { id: 'comment-rpa', title: '十四、评论 RPA 管理', icon: '🤖' },
  { id: 'faq', title: '十五、常见问题 FAQ', icon: '❓' },
];

export default function GuidePage() {
  const [activeSection, setActiveSection] = useState('overview');

  const scrollTo = (id: string) => {
    setActiveSection(id);
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="flex gap-8 px-6 py-8 max-w-7xl mx-auto">
      {/* 左侧目录 */}
      <aside className="hidden lg:block w-56 flex-shrink-0 sticky top-8 self-start max-h-[calc(100vh-4rem)] overflow-y-auto">
        <div
          className="rounded-xl border p-4"
          style={{ borderColor: 'var(--ink-100)', backgroundColor: 'var(--gold-50)' }}
        >
          <div
            className="text-xs font-semibold uppercase tracking-wider mb-3"
            style={{ color: 'var(--gold-600)' }}
          >
            📖 目录
          </div>
          <ul className="space-y-1">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <button
                  onClick={() => scrollTo(s.id)}
                  className={`w-full text-left text-sm px-3 py-2 rounded-lg transition-colors ${
                    activeSection === s.id ? '' : 'hover:bg-white/60'
                  }`}
                  style={{
                    backgroundColor: activeSection === s.id ? 'var(--gold-100)' : 'transparent',
                    color: activeSection === s.id ? 'var(--gold-700)' : 'var(--ink-700)',
                    fontWeight: activeSection === s.id ? 600 : 400,
                  }}
                >
                  <span className="mr-2">{s.icon}</span>
                  {s.title}
                </button>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      {/* 右侧正文 */}
      <article
        className="flex-1 min-w-0 max-w-3xl prose prose-sm"
        style={{ color: 'var(--ink-800)' }}
      >
        <div className="mb-10">
          <div
            className="inline-block px-3 py-1 rounded-full text-xs font-semibold mb-3"
            style={{ backgroundColor: 'var(--gold-100)', color: 'var(--gold-700)' }}
          >
            📖 使用说明
          </div>
          <h1
            className="text-3xl font-bold mb-3"
            style={{ color: 'var(--ink-900)', fontFamily: 'var(--font-display)' }}
          >
            CreatorFlow 完整使用指南
          </h1>
          <p className="text-base" style={{ color: 'var(--ink-600)' }}>
            从零开始，把你的内容运营交给 AI 数字员工。本文将带你走完从注册到全自动运转的全流程。
          </p>
        </div>

        {/* 一、CreatorFlow 是什么 */}
        <section id="overview" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🌟 一、CreatorFlow 是什么
          </h2>
          <p className="mb-4 leading-relaxed">
            <strong>CreatorFlow 不是又一个 AI 写作工具</strong>，而是一个面向自媒体博主的
            <strong style={{ color: 'var(--gold-600)' }}>多智能体编排系统</strong>。
            6 个专业 Agent 分工协作，覆盖选题、创作、分发、互动、变现、复盘六大环节，
            共享记忆系统和平台集成层，在博主审核节点间自动流转任务。
          </p>
          <p className="mb-4 leading-relaxed">
            简单来说：你从「操作者」变成「决策者」——
            <strong>选题确认、内容审核、发布确认由你拍板，其余 Agent 自动执行</strong>。
            你睡觉时，它在回复评论、发布内容、统计数据。
          </p>

          <div
            className="my-6 p-5 rounded-xl border-l-4"
            style={{
              backgroundColor: 'var(--gold-50)',
              borderColor: 'var(--gold-400)',
            }}
          >
            <div className="font-semibold mb-2" style={{ color: 'var(--gold-700)' }}>
              💡 核心理念
            </div>
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              「你只管创作，剩下的交给 CreatorFlow」——帮你从「数字劳工」变回「创作者」，
              把每天不足 30% 的创作时间重构到 80%。
            </p>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            六大 Agent 一览
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 my-4">
            {[
              { num: '①', name: '选题 Agent', desc: '监控热搜+竞品+评论，生成每日选题清单' },
              { num: '②', name: '创作 Agent', desc: '学习你的风格，生成多平台适配文案' },
              { num: '③', name: '分发 Agent', desc: '计算最佳发布时间，定时多平台发布' },
              { num: '④', name: '互动 Agent', desc: '自动回复评论，识别商务合作' },
              { num: '⑤', name: '变现 Agent', desc: '匹配品牌，生成 Media Kit，报价建议' },
              { num: '⑥', name: '复盘 Agent', desc: '爆款检测，归因分析，优化下轮选题' },
            ].map((a) => (
              <div
                key={a.num}
                className="p-4 rounded-lg border flex items-start gap-3"
                style={{ borderColor: 'var(--ink-100)', backgroundColor: 'white' }}
              >
                <span
                  className="flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center text-white text-sm font-bold"
                  style={{ background: 'linear-gradient(135deg, var(--gold-400), var(--gold-500))' }}
                >
                  {a.num}
                </span>
                <div>
                  <div className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>
                    {a.name}
                  </div>
                  <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>
                    {a.desc}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* 二、快速开始 */}
        <section id="quick-start" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🚀 二、快速开始（5 分钟上手）
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            第 1 步：配置你的 AI API Key（重要）
          </h3>
          <p className="mb-3 leading-relaxed">
            CreatorFlow 支持博主自备 AI API Key，费用由你直接付给 AI 服务商，平台不抽成。
            进入<strong>「设置」</strong>页面，填写以下任一 Key：
          </p>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li><strong>Claude API Key</strong>（推荐，中文创作质量最高）：前缀 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>sk-ant-</code></li>
            <li><strong>OpenAI API Key</strong>：前缀 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>sk-</code></li>
            <li><strong>DeepSeek API Key</strong>（性价比最高）：前缀 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>ds-</code></li>
          </ul>
          <div
            className="my-4 p-4 rounded-lg"
            style={{ backgroundColor: 'var(--gold-50)', border: '1px solid var(--gold-200)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              🔒 你的 Key 会用 Fernet 加密存储，绝不明文落库。不配置也能用，平台会提供默认 Key（费用由平台承担，可能有用量限制）。
            </p>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            第 2 步：配置规则
          </h3>
          <p className="mb-3 leading-relaxed">
            进入<strong>「规则配置」</strong>页面，告诉 Agent 你的偏好：
          </p>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li><strong>发布时间偏好</strong>：选择每个平台×星期×时段的偏好（如小红书周三晚 8 点）</li>
            <li><strong>每日发布上限</strong>：防止 Agent 发太频繁被限流（建议 2-3 条）</li>
            <li><strong>自动回复关键词</strong>：常见问题自动回复（如「链接」「价格」）</li>
            <li><strong>报价底线</strong>：商务合作低于此价自动拒绝</li>
            <li><strong>改稿上限</strong>：内容最多重写几次（默认 3 次）</li>
          </ul>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            第 3 步：启动工作流
          </h3>
          <p className="mb-3 leading-relaxed">
            回到 <strong>Dashboard</strong>，点击<strong>「启动新工作流」</strong>按钮。
            系统会从选题 Agent 开始自动运转，每个环节完成后暂停等你审批。
          </p>

          <div
            className="my-6 p-5 rounded-xl"
            style={{ background: 'linear-gradient(135deg, var(--gold-50), var(--gold-100))' }}
          >
            <div className="font-semibold mb-2" style={{ color: 'var(--gold-700)' }}>
              ✅ 上手清单
            </div>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>设置页填入 AI API Key</li>
              <li>规则页配置发布时间与上限</li>
              <li>Dashboard 启动工作流</li>
              <li>选题审批页确认选题</li>
              <li>内容审核页审核文案</li>
              <li>发布计划页确认发布</li>
              <li>数据复盘页查看效果</li>
            </ol>
          </div>
        </section>

        {/* 三、工作流详解 */}
        <section id="workflow" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ⚙️ 三、六大环节工作流详解
          </h2>
          <p className="mb-4 leading-relaxed">
            CreatorFlow 的工作流是一个<strong>有状态的状态机</strong>，六个环节按顺序执行，
            每个环节完成后会暂停在「等待审批」状态，你确认后才进入下一环节。
          </p>

          <div
            className="my-6 p-5 rounded-xl border"
            style={{ borderColor: 'var(--gold-200)', backgroundColor: 'white' }}
          >
            <div className="text-center font-mono text-sm overflow-x-auto">
              <div className="inline-flex items-center gap-2 flex-wrap justify-center">
                {['选题', '创作', '分发', '互动', '变现', '复盘'].map((s, i) => (
                  <span key={s} className="inline-flex items-center gap-2">
                    <span
                      className="px-3 py-1.5 rounded-lg text-white text-xs font-semibold"
                      style={{ background: 'linear-gradient(135deg, var(--gold-400), var(--gold-500))' }}
                    >
                      {s}
                    </span>
                    {i < 5 && <span style={{ color: 'var(--gold-400)' }}>→</span>}
                  </span>
                ))}
              </div>
              <div className="mt-3 text-xs" style={{ color: 'var(--ink-500)' }}>
                选题 → 创作 → 分发 → 互动 → 变现 → 复盘（闭环反馈到下一轮选题）
              </div>
            </div>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            审批节点说明
          </h3>
          <p className="mb-3 leading-relaxed">
            每个环节完成后，你会看到三种操作：
          </p>
          <div className="space-y-3 my-4">
            <div className="p-3 rounded-lg border-l-4" style={{ borderColor: '#22c55e', backgroundColor: '#f0fdf4' }}>
              <div className="font-semibold text-sm" style={{ color: '#15803d' }}>✅ 确认（Approve）</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>接受 Agent 输出，进入下一环节</div>
            </div>
            <div className="p-3 rounded-lg border-l-4" style={{ borderColor: '#ef4444', backgroundColor: '#fef2f2' }}>
              <div className="font-semibold text-sm" style={{ color: '#b91c1c' }}>❌ 拒绝（Reject）</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>附带反馈意见，Agent 重新生成（回退到当前环节）</div>
            </div>
            <div className="p-3 rounded-lg border-l-4" style={{ borderColor: 'var(--gold-400)', backgroundColor: 'var(--gold-50)' }}>
              <div className="font-semibold text-sm" style={{ color: 'var(--gold-700)' }}>✏️ 微调（Edit）</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>直接修改 Agent 输出后确认，进入下一环节</div>
            </div>
          </div>

          <div
            className="my-4 p-4 rounded-lg"
            style={{ backgroundColor: 'var(--ink-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
              💡 <strong>全自动模式</strong>：在发布计划页可开启「全自动跳过审批」，
              Agent 会自动确认发布计划，无需你逐条审批（适合成熟博主）。
            </p>
          </div>
        </section>

        {/* 四、选题审批 */}
        <section id="topic-approval" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ① 四、选题审批怎么用
          </h2>
          <p className="mb-4 leading-relaxed">
            选题 Agent 会每天生成一份<strong>选题清单</strong>，每条选题包含：
          </p>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li><strong>标题</strong>：选题的初步标题</li>
            <li><strong>类型</strong>：教程 / 测评 / vlog / 盘点 / 科普</li>
            <li><strong>热度</strong>：当前话题在平台的热度（1-10 分）</li>
            <li><strong>竞争度</strong>：已有竞品内容的密度（低=蓝海）</li>
            <li><strong>角度建议</strong>：Agent 推荐的切入角度</li>
            <li><strong>脚本框架</strong>：按类型生成的分镜草稿</li>
          </ul>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            操作方式
          </h3>
          <ol className="list-decimal pl-6 mb-4 space-y-2 text-sm">
            <li>浏览选题卡片，查看热度与竞争度</li>
            <li>对满意的选题点击<strong>「确认」</strong>（支持多选）</li>
            <li>对不满意的点击<strong>「拒绝」</strong>，弹出反馈框填写原因（如「太老套」「做过类似的」）</li>
            <li>点击<strong>「批量确认」</strong>提交所有选中的选题</li>
            <li>确认后进入<strong>创作环节</strong></li>
          </ol>

          <div
            className="my-4 p-4 rounded-lg border-l-4"
            style={{ borderColor: 'var(--gold-400)', backgroundColor: 'var(--gold-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              💡 <strong>小技巧</strong>：拒绝时填写详细反馈，Agent 会学习你的偏好，
              下次生成的选题更符合你的口味。复盘 Agent 的归因建议也会注入选题生成。
            </p>
          </div>
        </section>

        {/* 五、内容审核 */}
        <section id="content-review" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ② 五、内容审核怎么用
          </h2>
          <p className="mb-4 leading-relaxed">
            创作 Agent 会为每个平台生成<strong>适配版本</strong>（公众号长文、小红书图文、抖音短文案等），
            并学习你历史内容的风格（语气、用词、emoji 习惯）。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            审核界面
          </h3>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li><strong>Tab 切换</strong>：顶部切换各平台版本</li>
            <li><strong>可编辑</strong>：文案在 textarea 中，可直接修改</li>
            <li><strong>敏感词高亮</strong>：检测到的敏感词用黄色 mark 标记</li>
            <li><strong>质量评分</strong>：Agent 自评（相关性/连贯性/风格匹配/创意/合规）</li>
          </ul>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            三种操作
          </h3>
          <div className="space-y-2 my-4 text-sm">
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>✅ 确认发布</strong>：接受当前文案，进入分发环节
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#fef2f2' }}>
              <strong style={{ color: '#b91c1c' }}>❌ 需要修改</strong>：填写反馈，Agent 重新生成（不超过改稿上限）
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: 'var(--gold-50)' }}>
              <strong style={{ color: 'var(--gold-700)' }}>✏️ 微调后确认</strong>：你直接改完文案，提交修改版进入分发
            </div>
          </div>

          <div
            className="my-4 p-4 rounded-lg"
            style={{ backgroundColor: 'var(--ink-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
              🧠 <strong>风格学习</strong>：Agent 会抽取你历史内容的句长、高频词、emoji 模式、段落结构，
              生成时注入 system prompt。新内容发布后自动追加向量库，越用越像你。
              可在设置页关闭风格匹配（使用通用风格）。
            </p>
          </div>
        </section>

        {/* 六、发布计划 */}
        <section id="publish-plan" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ③ 六、发布计划怎么用
          </h2>
          <p className="mb-4 leading-relaxed">
            分发 Agent 会基于你历史数据计算<strong>最佳发布时间</strong>（按平台×星期×时段互动率统计），
            生成发布计划时间线。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            发布前检查
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            Agent 会自动扫描：
          </p>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li>敏感词 / 违规词 / 限流风险词</li>
            <li>话题标签与 @ 自动适配（每平台不同）</li>
            <li>字数 / 时长限制检查</li>
            <li>封面图尺寸适配</li>
          </ul>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            平台支持情况
          </h3>
          <div className="overflow-x-auto my-4">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr style={{ backgroundColor: 'var(--gold-100)' }}>
                  <th className="border p-2 text-left" style={{ borderColor: 'var(--gold-200)' }}>平台</th>
                  <th className="border p-2 text-left" style={{ borderColor: 'var(--gold-200)' }}>发布方式</th>
                  <th className="border p-2 text-left" style={{ borderColor: 'var(--gold-200)' }}>定时发布</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['公众号', '官方 API', '✅ 支持'],
                  ['B站', '官方 API', '✅ 支持'],
                  ['微博', '官方 API', '⏰ Celery 触发'],
                  ['抖音', '企业号 API + RPA', '✅ 支持'],
                  ['小红书', 'RPA 模拟', '⏰ Celery 触发'],
                  ['视频号', 'RPA 模拟', '⏰ Celery 触发'],
                ].map(([p, m, t]) => (
                  <tr key={p}>
                    <td className="border p-2" style={{ borderColor: 'var(--ink-100)' }}>{p}</td>
                    <td className="border p-2" style={{ borderColor: 'var(--ink-100)' }}>{m}</td>
                    <td className="border p-2" style={{ borderColor: 'var(--ink-100)' }}>{t}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div
            className="my-4 p-4 rounded-lg border-l-4"
            style={{ borderColor: 'var(--gold-400)', backgroundColor: 'var(--gold-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              ⚡ <strong>全自动模式</strong>：开启后 Agent 自动确认发布计划，无需逐条审批。
              适合内容多、节奏快的成熟博主。新手建议先手动审批几轮，确认 Agent 靠谱后再开。
            </p>
          </div>
        </section>

        {/* 七、规则配置 */}
        <section id="rules" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ⚙ 七、规则配置怎么用
          </h2>
          <p className="mb-4 leading-relaxed">
            规则是 Agent 的行为准则——<strong>规则是你的，AI 只是忠实地执行</strong>。
            进入<strong>「规则配置」</strong>页面配置以下项：
          </p>

          <div className="space-y-4 my-4">
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold mb-2" style={{ color: 'var(--ink-900)' }}>📅 发布时间偏好</div>
              <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
                矩阵选择器：每个平台 × 每个星期 × 每个时段（早/中/晚/夜）勾选偏好。
                Agent 会优先在你勾选的时段发布。
              </p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold mb-2" style={{ color: 'var(--ink-900)' }}>📊 每日发布上限</div>
              <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
                每个平台每天最多发几条。建议 2-3 条，避免被限流。
              </p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold mb-2" style={{ color: 'var(--ink-900)' }}>💬 自动回复关键词</div>
              <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
                标签输入（回车添加）。如「链接」「价格」「教程」——
                评论含这些词时 Agent 自动回复预设答案。
              </p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold mb-2" style={{ color: 'var(--ink-900)' }}>💰 报价底线</div>
              <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
                商务合作低于此价自动拒绝。Agent 识别到合作意向时会先比对底线。
              </p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold mb-2" style={{ color: 'var(--ink-900)' }}>✏️ 改稿上限</div>
              <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
                内容审核时最多重写几次。超过上限后保留最后版本，标记需人工处理。
              </p>
            </div>
          </div>
        </section>

        {/* 八、平台账号接入 */}
        <section id="platform-accounts" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🔗 八、平台账号接入指南
          </h2>
          <p className="mb-4 leading-relaxed">
            要让 Agent 自动发布内容、回复评论、采集数据，你需要先接入你的社交平台账号。
            进入<strong>「设置」</strong>页面，找到<strong>「平台账号接入」</strong>区域，
            会看到 6 个平台卡片，点击「去接入」展开填写。
          </p>

          <div
            className="my-6 p-5 rounded-xl border-l-4"
            style={{
              backgroundColor: 'var(--gold-50)',
              borderColor: 'var(--gold-400)',
            }}
          >
            <div className="font-semibold mb-2" style={{ color: 'var(--gold-700)' }}>
              💡 三种接入方式
            </div>
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              不同平台开放程度不同，CreatorFlow 提供三种接入方式：
              <strong>官方 API Token</strong>（最稳定）、
              <strong>Cookies 登录态</strong>（适用无 API 的平台）、
              <strong>RPA 扫码登录</strong>（兜底方案）。
              系统会自动按 API → RPA → 手动 三通道降级，确保发布不中断。
            </p>
          </div>

          {/* 各平台接入详情 */}
          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            各平台接入详情
          </h3>

          {/* 公众号 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">💬</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>公众号</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#dcfce7', color: '#15803d' }}>官方 API</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>开发者凭证（AppID + AppSecret）
            </p>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>登录 <a href="https://mp.weixin.qq.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>mp.weixin.qq.com</a> → 左侧菜单「设置与开发」→「基本配置」</li>
              <li>记录 <strong>AppID</strong>（如 wx1234567890abcdef）</li>
              <li>点击「重置」获取 <strong>AppSecret</strong>（只显示一次，务必保存）</li>
              <li>在「IP 白名单」中添加服务器 IP（否则 API 调用会被拒绝）</li>
              <li>回到 CreatorFlow 设置页，填入 AppID 和 AppSecret，点「保存并接入」</li>
            </ol>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ⚠️ 需要认证服务号才能使用群发接口；订阅号仅支持素材管理
            </p>
          </div>

          {/* 小红书 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">📕</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>小红书</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#fef3c7', color: '#b45309' }}>Cookies</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>浏览器 Cookies（小红书无公开内容发布 API）
            </p>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>用 Chrome/Edge 打开 <a href="https://creator.xiaohongshu.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>creator.xiaohongshu.com</a> 并登录</li>
              <li>按 <kbd className="px-1.5 py-0.5 rounded text-xs" style={{ backgroundColor: 'var(--ink-100)' }}>F12</kbd> 打开开发者工具</li>
              <li>切换到 <strong>Application</strong>（应用）标签 → 左侧 <strong>Cookies</strong> → 点击域名</li>
              <li>复制所有 cookie 键值对（或至少 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>web_session</code> 和 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>customer-sso-sid</code>）</li>
              <li>格式：<code className="px-1 rounded text-xs" style={{ backgroundColor: 'var(--ink-100)' }}>key1=value1; key2=value2</code></li>
              <li>粘贴到 CreatorFlow 设置页小红书卡片的 Cookies 输入框，保存</li>
            </ol>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ⚠️ Cookies 有效期约 7-30 天，过期后需重新获取。Agent 会通过 RPA 模拟浏览器操作发布
            </p>
          </div>

          {/* B站 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">📺</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>B站（哔哩哔哩）</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#fef3c7', color: '#b45309' }}>Cookies</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>浏览器 Cookies（SESSDATA + bili_jct）
            </p>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>用浏览器登录 <a href="https://www.bilibili.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>bilibili.com</a></li>
              <li>按 <kbd className="px-1.5 py-0.5 rounded text-xs" style={{ backgroundColor: 'var(--ink-100)' }}>F12</kbd> → <strong>Application</strong> → <strong>Cookies</strong> → 选择 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>.bilibili.com</code></li>
              <li>找到并复制以下两个值：
                <ul className="list-disc pl-4 mt-1">
                  <li><strong>SESSDATA</strong>：登录凭证，用于身份验证</li>
                  <li><strong>bili_jct</strong>：CSRF token，用于写操作（发布、评论）</li>
                </ul>
              </li>
              <li>分别填入 CreatorFlow 设置页 B站卡片的对应输入框</li>
              <li>点「保存并接入」，可点「测试连接」验证是否生效</li>
            </ol>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ✅ B站 API 较完善，支持视频投稿、定时发布、评论管理
            </p>
          </div>

          {/* 抖音 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">🎵</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>抖音</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#dcfce7', color: '#15803d' }}>企业号 API</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#fef3c7', color: '#b45309' }}>RPA 兜底</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>企业号 Access Token（个人号可留空，自动 RPA）
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-3">
              <div className="p-3 rounded-lg" style={{ backgroundColor: 'var(--ink-50)' }}>
                <div className="font-semibold text-xs mb-1" style={{ color: 'var(--ink-900)' }}>📋 企业号（推荐）</div>
                <ol className="list-decimal pl-4 text-xs space-y-1" style={{ color: 'var(--ink-700)' }}>
                  <li>访问 <a href="https://developer.toutiao.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>developer.toutiao.com</a></li>
                  <li>注册企业号 → 创建应用 → 获取 <strong>client_key</strong> 和 <strong>client_secret</strong></li>
                  <li>通过 OAuth 授权流程获取 <strong>access_token</strong></li>
                  <li>填入 CreatorFlow 设置页抖音卡片</li>
                </ol>
              </div>
              <div className="p-3 rounded-lg" style={{ backgroundColor: 'var(--gold-50)' }}>
                <div className="font-semibold text-xs mb-1" style={{ color: 'var(--gold-700)' }}>📱 个人号（RPA 模式）</div>
                <p className="text-xs" style={{ color: 'var(--ink-700)' }}>
                  如果你是个人创作者，没有企业号资质，可以<strong>不填 token</strong>。
                  系统会自动使用 RPA 模式：Agent 用 Playwright 打开抖音创作者平台，
                  模拟浏览器操作完成发布。首次使用时需要扫码登录一次。
                </p>
              </div>
            </div>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ⚡ 系统自动降级：API 失败 → RPA 兜底 → 手动任务，确保发布不中断
            </p>
          </div>

          {/* 微博 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">🌐</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>微博</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#dcfce7', color: '#15803d' }}>官方 API</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>开放平台 Access Token
            </p>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>访问 <a href="https://open.weibo.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>open.weibo.com</a> →「应用管理」→「创建应用」</li>
              <li>填写应用信息，获取 <strong>App Key</strong> 和 <strong>App Secret</strong></li>
              <li>通过 OAuth 2.0 授权流程获取 <strong>access_token</strong></li>
              <li>填入 CreatorFlow 设置页微博卡片，保存</li>
            </ol>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ✅ 微博 API 支持发博、带图、评论管理。注意 access_token 有效期，过期需重新授权
            </p>
          </div>

          {/* 视频号 */}
          <div className="my-4 p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-lg">📹</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>视频号</span>
              <span className="text-xs px-2 py-0.5 rounded-full" style={{ backgroundColor: '#fef3c7', color: '#b45309' }}>扫码登录</span>
            </div>
            <p className="text-sm mb-2" style={{ color: 'var(--ink-600)' }}>
              <strong>接入方式：</strong>RPA 扫码登录（视频号无公开内容发布 API）
            </p>
            <ol className="list-decimal pl-6 text-sm space-y-1" style={{ color: 'var(--ink-700)' }}>
              <li>在 CreatorFlow 设置页视频号卡片中，点击「确认使用扫码模式」</li>
              <li>不需要填写任何凭证</li>
              <li>当 Agent 首次需要发布视频号内容时，会自动打开 <a href="https://channels.weixin.qq.com" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>视频号助手</a> 页面</li>
              <li>你用手机微信扫码登录一次，Agent 记录登录态</li>
              <li>之后 Agent 自动操作发布，登录态过期时再扫码</li>
            </ol>
            <p className="text-xs mt-2" style={{ color: 'var(--ink-500)' }}>
              ⚠️ 需要服务器有图形界面（或通过 VNC 连接），扫码登录态有效期约 24 小时
            </p>
          </div>

          {/* 通用操作说明 */}
          <h3 className="text-lg font-semibold mt-8 mb-3" style={{ color: 'var(--ink-900)' }}>
            通用操作流程
          </h3>
          <div
            className="my-4 p-5 rounded-xl"
            style={{ background: 'linear-gradient(135deg, var(--gold-50), var(--gold-100))' }}
          >
            <ol className="list-decimal pl-6 text-sm space-y-2" style={{ color: 'var(--ink-700)' }}>
              <li><strong>进入设置页</strong>：点击侧边栏「设置」→ 找到「平台账号接入」区域</li>
              <li><strong>选择平台</strong>：在 6 个平台卡片中找到你要接入的平台</li>
              <li><strong>点击「去接入」</strong>：卡片展开，显示填写表单和获取指引</li>
              <li><strong>填写凭证</strong>：按指引到对应平台获取 token/cookies，填入输入框</li>
              <li><strong>保存并接入</strong>：点击按钮，系统加密存储凭证</li>
              <li><strong>测试连接</strong>（可选）：验证凭证是否有效</li>
              <li><strong>开始使用</strong>：分发 Agent 会自动读取凭证，发布时调用对应平台 API</li>
            </ol>
          </div>

          {/* 安全说明 */}
          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            安全与隐私
          </h3>
          <div className="space-y-2 my-4 text-sm">
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>🔒 加密存储</strong>
              <span style={{ color: 'var(--ink-600)' }}>：所有 token/cookies 使用 Fernet 对称加密，绝不明文落库</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>🚫 不记录日志</strong>
              <span style={{ color: 'var(--ink-600)' }}>：Agent 调用时解密使用，凭证不会出现在日志中</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>🗑️ 可随时断开</strong>
              <span style={{ color: 'var(--ink-600)' }}>：每个平台卡片有「断开」按钮，一键清除已保存的凭证</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>🌐 HTTPS 传输</strong>
              <span style={{ color: 'var(--ink-600)' }}>：前端到后端全程加密传输，防中间人攻击</span>
            </div>
          </div>

          {/* 降级机制 */}
          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            三通道降级机制
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            即使你的平台凭证失效或 API 被封，CreatorFlow 也能确保发布不中断：
          </p>
          <div className="flex items-center gap-2 my-4 overflow-x-auto">
            {[
              { label: 'API', desc: '官方接口调用', color: '#22c55e' },
              { label: 'RPA', desc: '浏览器模拟', color: 'var(--gold-500)' },
              { label: '手动', desc: '半自动任务', color: '#ef4444' },
            ].map((ch, i) => (
              <div key={ch.label} className="flex items-center gap-2 flex-shrink-0">
                <div
                  className="px-3 py-2 rounded-lg text-white text-xs font-semibold text-center"
                  style={{ backgroundColor: ch.color, minWidth: '80px' }}
                >
                  <div>{ch.label}</div>
                  <div className="text-[10px] opacity-90 mt-0.5">{ch.desc}</div>
                </div>
                {i < 2 && <span style={{ color: 'var(--ink-400)' }}>→降级→</span>}
              </div>
            ))}
          </div>
          <p className="text-sm leading-relaxed" style={{ color: 'var(--ink-600)' }}>
            API 调用失败时自动降级至 RPA（Playwright 模拟浏览器操作），
            RPA 也失败则生成半自动任务（内容+参数+操作指引），你手动操作后 Agent 通过截图 OCR 确认。
            RPA 操作模拟真人频率：操作间隔 2-8 秒随机、每日上限 100 次、打字逐字符+随机停顿。
          </p>
        </section>

        {/* 九、数据复盘 */}
        <section id="review" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ④ 九、数据复盘怎么用
          </h2>
          <p className="mb-4 leading-relaxed">
            复盘 Agent 会自动采集每篇内容的数据（1h/3h/24h/72h/7d），
            检测爆款、归因分析、生成报告，并把建议反馈给下一轮选题 Agent。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            爆款检测
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            当某篇内容互动速率超过历史均值 <strong>2σ</strong>（标准差）时，
            系统标记为<strong style={{ color: 'var(--gold-600)' }}>「正在爆」</strong>并实时通知你。
            页面上爆款内容会金色闪烁高亮。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            归因分析
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            Agent 会对比爆款 vs 非爆款内容的 8 个因子：
          </p>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2 my-4 text-xs">
            {['选题', '标题', '开头', '发布时间', '配乐', '封面', '时长', '标签'].map((f) => (
              <div
                key={f}
                className="px-3 py-2 rounded-lg text-center"
                style={{ backgroundColor: 'var(--gold-50)', color: 'var(--gold-700)' }}
              >
                {f}
              </div>
            ))}
          </div>
          <p className="text-sm leading-relaxed">
            给出归因结论（如「爆款共性：开头 3 秒钩子强 + 周三晚 8 点发布」），
            并生成行动建议（「下周多做教程类、少做盘点类」）。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            周/月报告
          </h3>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li>汇总数据：总播放、总互动、粉丝增长</li>
            <li>最佳内容 Top 5（按互动率排序）</li>
            <li>归因分析与行动建议</li>
            <li>下次选题优化方向（自动反馈给选题 Agent）</li>
          </ul>
        </section>

        {/* 九、设置 */}
        <section id="settings" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ◐ 十、设置与 API Key 配置
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            AI API Key 配置
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            CreatorFlow 支持<strong>博主自备 Key</strong>，费用直接付给 AI 服务商，平台不抽成。
            六大 Agent 功能无阉割——无论用平台 Key 还是博主 Key，能力完全相同。
          </p>
          <div className="space-y-3 my-4">
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>Claude（推荐）</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>
                中文创作质量最高，前缀 sk-ant-。获取：console.anthropic.com
              </div>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>OpenAI</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>
                GPT-4 系列，前缀 sk-。获取：platform.openai.com
              </div>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>DeepSeek（性价比）</div>
              <div className="text-xs mt-1" style={{ color: 'var(--ink-600)' }}>
                国产模型，价格低，前缀 ds-。获取：platform.deepseek.com
              </div>
            </div>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            风格匹配开关
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            开启后，创作 Agent 会检索你历史内容向量，注入风格特征。
            关闭后使用通用风格。<strong>建议开启</strong>——这是 CreatorFlow 的护城河。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            通知设置
          </h3>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li>爆款告警：内容「正在爆」时推送</li>
            <li>商务合作：识别到品牌合作意向时推送</li>
            <li>周报推送：每周一自动推送复盘报告</li>
          </ul>
        </section>

        {/* 十一、飞书数据同步 */}
        <section id="feishu-sync" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🗂️ 十一、飞书数据同步
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            什么是飞书同步
          </h3>
          <p className="mb-4 leading-relaxed">
            飞书数据同步会将你各平台视频的播放、互动等数据<strong>自动写入飞书多维表格</strong>，
            方便你用飞书的视图、筛选、图表能力做二次分析，或与团队共享数据看板。
            同步任务在复盘 Agent 采集数据后自动触发，无需手动操作。
          </p>

          <div
            className="my-6 p-5 rounded-xl border-l-4"
            style={{
              backgroundColor: 'var(--gold-50)',
              borderColor: 'var(--gold-400)',
            }}
          >
            <div className="font-semibold mb-2" style={{ color: 'var(--gold-700)' }}>
              💡 同步内容
            </div>
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              数据会写入两张飞书多维表格：
              <strong>视频数据总览表</strong>（每条视频一行，含播放/点赞/评论/分享等汇总指标）与
              <strong>追踪视频时间序列表</strong>（按 1h/3h/24h/72h/7d 采集节点记录播放量变化，用于绘制增长曲线）。
            </p>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            配置步骤
          </h3>
          <ol className="list-decimal pl-6 mb-4 space-y-2 text-sm">
            <li>
              访问<a href="https://open.feishu.cn/app" target="_blank" rel="noopener noreferrer" className="underline" style={{ color: 'var(--gold-600)' }}>飞书开放平台</a>
              →「创建企业自建应用」，记录 <strong>APP_ID</strong> 和 <strong>APP_SECRET</strong>
            </li>
            <li>在应用「权限管理」中开通多维表格读写权限（bitable:app、bitable:app:readonly 等）</li>
            <li>在飞书中创建一个多维表格，从浏览器地址栏复制 <strong>BASE_TOKEN</strong>（即 app token 部分）</li>
            <li>在多维表格内新建两张数据表，分别复制它们的 <strong>Table ID</strong>（对应总览表与追踪表）</li>
            <li>
              回到 CreatorFlow<strong>「设置」</strong>页面，找到<strong>「飞书数据同步」</strong>区域，
              依次填入 APP_ID、APP_SECRET、BASE_TOKEN、总览表 ID、追踪表 ID
            </li>
            <li>点击「保存配置」，再点「测试连接」验证凭证是否可用</li>
          </ol>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            过滤规则
          </h3>
          <div
            className="my-4 p-4 rounded-lg border-l-4"
            style={{ borderColor: 'var(--gold-400)', backgroundColor: 'var(--gold-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              🚫 <strong>自动过滤非公开状态视频</strong>：仅同步公开可见的视频数据，
              草稿、仅自己可见、审核中、已删除等状态的视频不会写入飞书表格，
              避免脏数据污染报表。
            </p>
          </div>
        </section>

        {/* 十二、Telegram 通知 */}
        <section id="telegram-notify" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ✈️ 十二、Telegram 通知
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            什么是 Telegram 通知
          </h3>
          <p className="mb-4 leading-relaxed">
            Telegram 通知会将 CreatorFlow 的<strong>关键事件实时推送到你的 Telegram 聊天</strong>，
            让你不用打开后台也能第一时间掌握数据采集结果、爆款告警、登录态过期等动态。
            可与飞书通知并行启用，按通知类型独立勾选渠道。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            配置步骤
          </h3>
          <ol className="list-decimal pl-6 mb-4 space-y-2 text-sm">
            <li>在 Telegram 中搜索 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>@BotFather</code>，发送 <code className="px-1 rounded" style={{ backgroundColor: 'var(--ink-100)' }}>/newbot</code> 创建一个新 Bot</li>
            <li>按提示设定 Bot 名称与用户名，BotFather 会返回 <strong>Bot Token</strong>（形如 <code className="px-1 rounded text-xs" style={{ backgroundColor: 'var(--ink-100)' }}>123456:ABC-DEF...</code>）</li>
            <li>把你新建的 Bot 拉进要接收通知的群组（或直接与 Bot 私聊一次）</li>
            <li>访问 <code className="px-1 rounded text-xs" style={{ backgroundColor: 'var(--ink-100)' }}>https://api.telegram.org/bot&lt;TOKEN&gt;/getUpdates</code>，从返回结果中找到 <strong>Chat ID</strong>（群组为负数，私聊为正数）</li>
            <li>
              回到 CreatorFlow<strong>「设置」</strong>页面，找到<strong>「Telegram 通知」</strong>区域，
              填入 Bot Token 和 Chat ID
            </li>
            <li>点击「保存配置」，再点「测试连接」，你的 Telegram 会收到一条测试消息</li>
          </ol>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            通知类型
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            可在设置页为以下通知类型独立勾选是否走 Telegram 渠道：
          </p>
          <div className="space-y-2 my-4 text-sm">
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <strong style={{ color: 'var(--ink-900)' }}>📊 数据采集结果</strong>
              <span style={{ color: 'var(--ink-600)' }}>：复盘 Agent 完成一轮数据采集后推送汇总</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <strong style={{ color: 'var(--ink-900)' }}>🔥 爆款告警</strong>
              <span style={{ color: 'var(--ink-600)' }}>：内容互动速率突破 2σ 时即时推送，不错过任何一个爆款</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <strong style={{ color: 'var(--ink-900)' }}>🔑 登录态过期</strong>
              <span style={{ color: 'var(--ink-600)' }}>：平台 Cookies/Token 失效时提醒重新接入，避免采集中断</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <strong style={{ color: 'var(--ink-900)' }}>🔮 预测更新</strong>
              <span style={{ color: 'var(--ink-600)' }}>：视频最终播放量预测层级发生变化时推送，便于及时加投或追更</span>
            </div>
          </div>
        </section>

        {/* 十三、视频播放量预测 */}
        <section id="prediction" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🔮 十三、视频播放量预测
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            预测原理
          </h3>
          <p className="mb-3 leading-relaxed">
            预测引擎采用<strong>同期对比模型</strong>，基于你同平台历史视频的播放曲线推算新视频的最终播放量：
          </p>
          <div
            className="my-4 p-4 rounded-lg"
            style={{ backgroundColor: 'var(--ink-50)' }}
          >
            <p className="text-sm font-mono text-center" style={{ color: 'var(--ink-900)' }}>
              预测最终 = 当前播放 × 同期倍率中位数 × CTR修正 × 互动修正 × 均时长修正
            </p>
          </div>
          <ul className="list-disc pl-6 mb-4 space-y-1 text-sm">
            <li><strong>同期倍率中位数</strong>：查找同平台、相近发布时长的历史视频，计算它们从当前时间点到最终的播放增长倍率，取中位数</li>
            <li><strong>CTR 修正</strong>：用当前视频 5 秒完播率与同期视频做百分位对比，CTR 越高修正系数越大</li>
            <li><strong>互动修正</strong>：基于点赞、评论、分享等互动率与同期视频对比</li>
            <li><strong>均时长修正</strong>：基于平均观看时长与同期视频对比</li>
          </ul>
          <p className="text-xs" style={{ color: 'var(--ink-500)' }}>
            ⚠️ 跨平台数据不混用，每个平台独立计算同期倍率与修正因子
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            置信度说明
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            置信度反映预测结果的可靠程度，随视频发布时长增长而提升：
          </p>
          <div className="space-y-2 my-4 text-sm">
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#fef2f2' }}>
              <strong style={{ color: '#b91c1c' }}>发布 &lt; 2h</strong>
              <span style={{ color: 'var(--ink-600)' }}>：置信度 25%，数据样本过少，仅供极早期参考</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: 'var(--gold-50)' }}>
              <strong style={{ color: 'var(--gold-700)' }}>2h ≤ 时长 &lt; 24h</strong>
              <span style={{ color: 'var(--ink-600)' }}>：置信度在 25% ~ 90% 之间线性插值</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#f0fdf4' }}>
              <strong style={{ color: '#15803d' }}>发布 ≥ 24h</strong>
              <span style={{ color: 'var(--ink-600)' }}>：置信度 90%，曲线已趋稳定，预测可信度高</span>
            </div>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            预测层级
          </h3>
          <p className="mb-3 text-sm leading-relaxed">
            根据预测最终播放量，系统会将视频归入以下层级，便于一眼识别潜力股：
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 my-4 text-sm">
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <span className="text-lg mr-2">💎</span>
              <strong style={{ color: 'var(--ink-900)' }}>10 万+</strong>
              <span style={{ color: 'var(--ink-600)' }}>：超级爆款，建议立即加投追热度</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <span className="text-lg mr-2">🥇</span>
              <strong style={{ color: 'var(--ink-900)' }}>5-10 万</strong>
              <span style={{ color: 'var(--ink-600)' }}>：爆款，可考虑追加同类选题</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <span className="text-lg mr-2">🥈</span>
              <strong style={{ color: 'var(--ink-900)' }}>2-5 万</strong>
              <span style={{ color: 'var(--ink-600)' }}>：良好表现，正常运营</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <span className="text-lg mr-2">🥉</span>
              <strong style={{ color: 'var(--ink-900)' }}>1-2 万</strong>
              <span style={{ color: 'var(--ink-600)' }}>：中等表现，复盘优化空间</span>
            </div>
            <div className="p-3 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <span className="text-lg mr-2">📦</span>
              <strong style={{ color: 'var(--ink-900)' }}>&lt; 1 万</strong>
              <span style={{ color: 'var(--ink-600)' }}>：长尾内容，建议归因后调整选题方向</span>
            </div>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            使用方式
          </h3>
          <div
            className="my-4 p-4 rounded-lg border-l-4"
            style={{ borderColor: 'var(--gold-400)', backgroundColor: 'var(--gold-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-700)' }}>
              进入<strong>「数据复盘」</strong>页面，切换到「播放量预测」视图，
              即可看到每条视频的<strong>预测卡片</strong>（含当前播放、预测最终、置信度、层级标识）
              与<strong>增长曲线</strong>（含历史采集点与预测终点的虚线延伸）。
              点击卡片可查看完整的增长曲线图。
            </p>
          </div>
        </section>

        {/* 十四、评论 RPA 管理 */}
        <section id="comment-rpa" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            🤖 十四、评论 RPA 管理
          </h2>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            什么是评论 RPA
          </h3>
          <p className="mb-4 leading-relaxed">
            评论 RPA 通过<strong>浏览器自动化（Playwright）</strong>模拟真人在各平台创作者中心操作，
            实现<strong>评论批量导出</strong>与<strong>批量回复</strong>。
            适用于无官方评论 API 或 API 权限不足的平台，让互动 Agent 也能闭环执行回复任务。
          </p>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            支持平台
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 my-4">
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="flex items-center gap-2 mb-2">
                <span className="text-lg">🎵</span>
                <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>抖音</span>
              </div>
              <p className="text-xs" style={{ color: 'var(--ink-600)' }}>通过抖音创作者中心评论管理页操作</p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="flex items-center gap-2 mb-2">
                <span className="text-lg">📕</span>
                <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>小红书</span>
              </div>
              <p className="text-xs" style={{ color: 'var(--ink-600)' }}>通过小红书创作者中心评论管理页操作</p>
            </div>
            <div className="p-4 rounded-lg border" style={{ borderColor: 'var(--ink-100)' }}>
              <div className="flex items-center gap-2 mb-2">
                <span className="text-lg">📺</span>
                <span className="font-semibold text-sm" style={{ color: 'var(--ink-900)' }}>B站</span>
              </div>
              <p className="text-xs" style={{ color: 'var(--ink-600)' }}>通过哔哩哔哩创作中心评论管理页操作</p>
            </div>
          </div>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            使用步骤
          </h3>
          <ol className="list-decimal pl-6 mb-4 space-y-2 text-sm">
            <li>进入<strong>「评论管理」</strong>页面，右上角点击<strong>「RPA 导入评论」</strong>按钮</li>
            <li>在弹窗中选择目标平台（抖音 / 小红书 / B站），输入要导入评论的视频标题</li>
            <li>RPA 会自动打开对应平台创作者中心，搜索视频并导出全部评论</li>
            <li>评论列表加载完成后，勾选需要回复的评论（支持多选）</li>
            <li>点击<strong>「批量回复」</strong>，AI 会根据评论内容自动生成个性化回复草稿</li>
            <li>可在弹窗中预览并微调每条回复，确认后点击<strong>「批量发送」</strong>，RPA 逐条模拟人工发送</li>
          </ol>

          <h3 className="text-lg font-semibold mt-6 mb-3" style={{ color: 'var(--ink-900)' }}>
            注意事项
          </h3>
          <div className="space-y-2 my-4 text-sm">
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#fef3c7' }}>
              <strong style={{ color: '#b45309' }}>📦 批次上限</strong>
              <span style={{ color: 'var(--ink-600)' }}>：每批最多 30 条回复，超出部分自动截断，需分批执行</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#fef3c7' }}>
              <strong style={{ color: '#b45309' }}>⏱️ 模拟人工频率</strong>
              <span style={{ color: 'var(--ink-600)' }}>：回复间隔 2-8 秒随机、打字逐字符+随机停顿、鼠标走贝塞尔曲线</span>
            </div>
            <div className="p-3 rounded-lg" style={{ backgroundColor: '#fef3c7' }}>
              <strong style={{ color: '#b45309' }}>🛡️ 避免风控</strong>
              <span style={{ color: 'var(--ink-600)' }}>：每日上限 100 次操作，首次使用前需在对应平台扫码登录一次以建立登录态</span>
            </div>
          </div>

          <div
            className="my-4 p-4 rounded-lg"
            style={{ backgroundColor: 'var(--ink-50)' }}
          >
            <p className="text-sm" style={{ color: 'var(--ink-600)' }}>
              💡 <strong>降级机制</strong>：若 RPA 操作失败（如登录态过期、页面改版），
              系统会生成半自动任务，你手动操作后 Agent 通过截图 OCR 确认结果，确保互动不中断。
            </p>
          </div>
        </section>

        {/* 十五、FAQ */}
        <section id="faq" className="mb-12 scroll-mt-8">
          <h2
            className="text-2xl font-bold mb-4 pb-2 border-b"
            style={{ color: 'var(--ink-900)', borderColor: 'var(--gold-200)' }}
          >
            ❓ 十五、常见问题 FAQ
          </h2>

          <div className="space-y-4 my-4">
            {[
              {
                q: 'Q：我的 API Key 安全吗？',
                a: 'A：Key 使用 Fernet 对称加密存储，绝不明文落库。传输全程 HTTPS。Agent 调用时解密使用，不记录到日志。',
              },
              {
                q: 'Q：不配置 API Key 能用吗？',
                a: 'A：可以。平台提供默认 Key，六大 Agent 功能完全相同。但可能有用量限制，建议自备 Key。',
              },
              {
                q: 'Q：Agent 写的内容粉丝会看出来是 AI 写的吗？',
                a: 'A：不会。创作 Agent 会学习你历史 100 篇内容的语气、用词、节奏、emoji 习惯，生成时注入 system prompt。新内容发布后自动追加向量库，越用越像你。',
              },
              {
                q: 'Q：平台 API 被封怎么办？',
                a: 'A：系统有三通道降级机制：API → RPA → 手动。API 失败自动降级至 RPA（Playwright 模拟浏览器），RPA 也失败则生成半自动任务，你手动操作后 Agent 通过截图 OCR 确认。',
              },
              {
                q: 'Q：RPA 会被判机器操作吗？',
                a: 'A：RPAController 模拟真人频率：操作间隔 2-8 秒随机、每日上限 100 次、打字逐字符+随机停顿、鼠标移动走贝塞尔曲线。最大程度规避风控。',
              },
              {
                q: 'Q：内容质量不稳怎么办？',
                a: 'A：创作 Agent 有 self-review 机制：生成后 LLM 自评 5 个维度（相关性/连贯性/风格匹配/创意/合规），总分低于 6.0 自动重新生成（最多 3 次），通过后才提交审核。',
              },
              {
                q: 'Q：可以同时管理多个账号吗？',
                a: 'A：可以。多账号矩阵功能支持创建多个平台账号、分组管理、内容批量分发。企业版还支持 MCN 签约博主、团队协作、API 接入。',
              },
              {
                q: 'Q：数据隐私合规吗？',
                a: 'A：完全合规。数据本地化存储（不出境）、粉丝 ID 哈希脱敏、PII 加密、支持删除权与查询权、符合《个人信息保护法》。每日凌晨自动清理过期数据。',
              },
              {
                q: 'Q：风格学不像怎么办？',
                a: 'A：风格匹配可在设置页关闭。关闭后使用通用风格。建议先录入 10-20 篇历史内容作为风格样本，效果更好。',
              },
              {
                q: 'Q：如何停止工作流？',
                a: 'A：Dashboard 页面有「停止工作流」按钮。停止后当前环节完成但不会进入下一环节，可随时重新启动。',
              },
            ].map((item, idx) => (
              <div
                key={idx}
                className="p-4 rounded-lg border"
                style={{ borderColor: 'var(--ink-100)', backgroundColor: 'white' }}
              >
                <div className="font-semibold text-sm mb-2" style={{ color: 'var(--ink-900)' }}>
                  {item.q}
                </div>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--ink-600)' }}>
                  {item.a}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* 结尾 */}
        <div
          className="my-12 p-8 rounded-2xl text-center"
          style={{ background: 'linear-gradient(135deg, var(--gold-100), var(--gold-200))' }}
        >
          <h3
            className="text-xl font-bold mb-3"
            style={{ color: 'var(--gold-700)', fontFamily: 'var(--font-display)' }}
          >
            准备好把创作时间拿回来了吗？
          </h3>
          <p className="text-sm mb-4" style={{ color: 'var(--ink-700)' }}>
            加入 10,000+ 博主，把选题、分发、互动、复盘交给 AI，把创造力还给自己
          </p>
          <a
            href="/dashboard"
            className="inline-block px-6 py-3 rounded-full text-white font-semibold text-sm transition-transform hover:scale-105"
            style={{ background: 'linear-gradient(135deg, var(--gold-400), var(--gold-500))' }}
          >
            立即开始使用 →
          </a>
        </div>

        <div
          className="text-center text-xs pb-8"
          style={{ color: 'var(--ink-400)' }}
        >
          © 2026 CreatorFlow · 博主的全链路 AI 数字员工
        </div>
      </article>
    </div>
  );
}
