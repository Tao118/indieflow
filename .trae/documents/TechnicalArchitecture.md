## 1. 架构设计

```mermaid
flowchart TD
    A["单文件 index.html"] --> B["CSS :root 变量层"]
    A --> C["5 层背景系统 z=-3..z=10"]
    A --> D["4 组件玻璃体系"]
    A --> E["Canvas 粒子系统 z=1"]
    A --> F["IntersectionObserver 滚动入场"]
    A --> G["spotlight-card 鼠标跟随"]
    A --> H["数字计数 / marquee / pipeline 动画"]
    C --> C1["极光金韵 z=-3"]
    C --> C2["金色星光 z=-2"]
    C --> C3["点阵宣纸+泼墨 z=-1"]
    C --> C4["Canvas 金粉 z=1"]
    C --> C5["噪点 z=10"]
```

## 2. 技术选型
- **前端**：纯 HTML + CSS + JS 单文件，零外部依赖（用户明确要求）
- **初始化工具**：无（手写单文件）
- **后端**：无（纯静态营销页）
- **数据库**：无
- **说明**：用户明确要求"纯 HTML+CSS+JS 单文件，零外部依赖"，不采用 React / Vite / Tailwind 等任何框架或构建工具，所有样式与脚本内联于单一 index.html。

## 3. 路由定义
| 路由 | 用途 |
|------|------|
| / | 单页落地页，包含全部 10 区块 + 导航 + 页脚，锚点跳转（#product #scenario #pricing #about） |

## 4. 关键技术实现

### 4.1 CSS :root 变量统一管理
- 色值：宣纸白 / 香槟金 / 主金 / 琥珀金 / 暗金 / 深棕灰文字三档
- 渐变：金色按钮渐变（135deg）/ mesh 径向渐变
- 发光：金外发光 / CTA glow / 漫射光晕
- 阴影：卡片浅阴影 / hover 外发光

### 4.2 Canvas 粒子系统（z=1 核心炫酷层）
- 180-250 粒子（1-5px）+ 少量金箔（5-8px），四色金混合 #E8C97A/#D4A84B/#C8963E/#A87A2C
- 漂浮上升 + 水平飘移，部分带 glow
- 间距 <180px 绘金色连线（0.5-1px）透明度随距衰减
- 鼠标 250px 吸引成金粉漩涡 + 柔和光晕 + 连线更密
- 区块进入炸开 + 涟漪（~1.2s）后回落
- 点击爆发 10-20 粒子四散（2-3s 消隐）
- requestAnimationFrame + PageVisibility 优化
- 移动端 ≈100 粒子，连线 120px，禁点击鼠标交互

### 4.3 滚动模糊入场
- IntersectionObserver 监听
- 标题：blur(6px)+translateY(40px) → 清除，0.6-0.8s
- 段落：blur(4px)+translateY(20px) → 清除
- 卡片 stagger 0.1s

### 4.4 spotlight-card 鼠标跟随
- mousemove 驱动 --spot-x / --spot-y CSS 变量
- ::after 光晕跟随，hover 显形

### 4.5 border-beam 光束旋转
- @property --angle + conic-gradient 金色光束
- border-rotate 5s，CTA 与重点卡片使用

### 4.6 pipeline-track 管道流光
- 金色光束 is-x 水平 / is-y 垂直扫过
- 2.8s 循环，支持 delay 错开

### 4.7 marquee 跑马灯
- 双份 translateX(-50%) 无缝
- 两侧 mask-image 渐变淡出
- hover 暂停

### 4.8 数字计数动画
- 视口触发 0→目标滚动
- 金色渐变大字 + 漫射金色光晕背景

### 4.9 prefers-reduced-motion 降级
- 全部动画降至 0.001ms

## 5. 响应式断点
| 断点 | 行为 |
|------|------|
| ≥1024px | 桌面多列布局，六大环节 3+3 两行 |
| 768-1023px | 平板，六大环节 2+2+2 |
| <768px | 移动端单列，Canvas 粒子 ≈100，连线 120px，禁点击鼠标交互 |

## 6. 代码组织
- 单文件 index.html，按区块加注释（`<!-- 区块N：名称 -->`）
- 顺序：`<head>` 内 `<style>` → `<body>` 内 HTML 区块 → 末尾 `<script>`
- emoji 图标，无外部图片依赖
