# cn-news 组件说明

版式常量 `CNW.SAFE = {nameTop:1110, nameGap:30, nameH:90, capTop:1236, platformTop:1330}`；`platformTop` 只是发布前检查的提醒，不是硬限制（头不裁、脸不压的规矩见 DESIGN.md）。

| 文件 | 是什么 |
|---|---|
| `cn-news.css` | 配色变量（三套）、字体声明、所有组件的外观 |
| `cn-news.js` | 动效函数 `window.CNW`，全部是“往一条暂停的 GSAP 时间线上加动画” |
| `fonts/` | 思源黑体 Bold、Barlow Condensed（ExtraBold / SemiBold）+ 各自的 OFL 许可。**思源黑体 Heavy 不在这里**，接入时从 `styles/cn-promo/elements/fonts/` 复制过来（见 INTEGRATION.md） |

写法约定：

- 函数签名一律 `CNW.xxx(tl, 元素或选择器, 时间, 参数)`；时间是**这条时间线自己的秒数**。
- 组件元素写在 HTML 里（有固定 id，方便在剪辑台里改字），函数只负责动。例外：主字幕按 cues 生成；对比条的柱子内部（填充、数字、年份）按 `data-v` / `data-label` 生成。
- 组件出场前自动隐藏，子元素在 0 秒摆到起始姿态；HTML 里不用写初始 `opacity:0`，**也不要在 HTML 里写 `transform`**。
- 没有 `Date.now`、定时器、无种子随机数；时钟和闪烁都是按时间线算出来的。
- 尺寸按 1080×1920 写死；横屏片不要用本包。

---

## 1. 主字幕 `CNW.captions(tl, container, cues, opts)`

```html
<div id="caps-box" class="cnw-caps"></div>
<script>CNW.captions(tl, '#caps-box', window.KV_SUBS, { top: 1236 });</script>
```

- `cues`：`[{text, start, end, keywords?, kwStyle?, top?}]`，`tools/episode_tracks.py` 生成的 `subs.js` 就是这个格式。`keywords` 必须是 text 里原样出现的字；`kwStyle:'signal'` 给“反转/重点”（白字红下划线），默认 `'marker'`（荧光黄字 + 黄下划线）。
- `opts.size` 默认 74，字多自动缩到 `opts.minSize`（50）。常规标点自动去掉。
- **避脸**：`opts.faces = [{start, end, chin, name?}]` 列出有人脸的时间段和那一镜下巴的 y（截一帧量）；和这些时间段重叠的句子挪到下巴下面：有名条时顶端在 `chin + 144`（名条在下巴下 30，高 90，再空 24），`name:false` 时 `chin + 30`。
- **双语**：cue 里给 `en`，中文下面加一行英文原话（Barlow 40px）。说话人讲外语时用：中文是译文，英文是他实际说的话，时间按逐词转写对齐。
- 放在 `data-track-kind="captions"` 的子合成里。

## 2. 频道条 `CNW.band(tl, el, t0, t1, opts)`

```html
<div id="fx-band" class="cnw-band">
  <span class="cnw-tag"><i class="cnw-dot"></i>今日热点</span>
  <span class="cnw-clock">21:30:00</span>
  <div class="cnw-crawl-box"><div class="cnw-crawl">快讯一<b>/</b>快讯二<b>/</b>快讯三 …</div></div>
</div>
```

- 标签可换“快讯”“财经速递”“深度”等，≤4 字。
- opts：`clock:[时,分,秒]` 给了就逐秒走；`speed` 快讯滚动 px/秒（110）；`blink` 直播点闪烁周期（1.0）。`t1` 写片尾。
- 快讯文字要够长：长度 ≥ `speed × 片长 + 700px`，不够就重复一遍。

## 3. 热点标题 `CNW.headline(tl, el, t, opts)`

```html
<div id="fx-plate" class="cnw-head-plate"></div>   <!-- 底板，放在频道条前面 -->
<div id="fx-head" class="cnw-head on-media">
  <div class="cnw-kicker">数据中心 · 用电</div>
  <div class="cnw-head-line"><span>AI 开始</span></div>
  <div class="cnw-head-line"><span><em>抢电</em>了</span></div>
</div>
```

- 每行一个 `.cnw-head-line > span`；`<em>` 是红底白字关键词。每行 ≤6 字（136px），最多 2 行。
- opts：`compactAt` 停靠时间（第一次换镜头）、`compactScale`（0.5）、`compactY`（-40）、`plate` 底板选择器（停靠时淡入）。停靠时引语自动收掉（缩小后太小读不清）。
- `.on-media`：标题压在亮视频上时加阴影。

## 4. 大数字 `CNW.big(tl, el, t, opts)`

```html
<div id="big1" class="cnw-big" style="top:740px">
  <div class="cnw-big-row"><span class="cnw-big-num">+38</span><span class="cnw-big-unit">%</span><span class="cnw-arrow"></span></div>
  <div class="cnw-big-rule"></div>
  <div class="cnw-big-cap">某地数据中心用电 同比 <span class="cnw-mark">示范数据</span></div>
</div>
```

- opts：`from`、`to`、`dur`（0.7）、`decimals`、`prefix`（如 `'+'`）。返回数字基本停住的时间（放打击音效）。
- 下跌用 `<span class="cnw-arrow down">`（绿色倒三角）。

## 5. 画面窗 `CNW.frame(tl, el, t)`

```html
<div id="win2" class="cnw-frame host" style="left:30px;top:474px;width:1020px;height:1500px">
  <div class="cnw-frame-media"><video class="clip" ...></video></div>
  <i></i><i></i><i></i><i></i>
  <span class="cnw-frame-tag"><b>●</b>热点解读</span>
  <span class="cnw-mark on-media" style="right:20px;top:20px">AI 生成人物</span>
</div>
```

- 四个 `<i>` 是直角括号；媒体从中线上下拉开，括号从外收拢。
- **主播窗加 `host` 类**（`class="cnw-frame host"`）：视频贴顶裁，整个头都在画里、头顶上面留空。**不要把视频往上提来给字让位**（会裁掉头顶），而是量下巴的 y，把名条和字幕放到下巴下面。推近（`punchIn`）的中心放在下巴附近，脸往上长，头顶别推出画。

### 主播小窗 `CNW.pip(tl, el, t, {out})`

```html
<div id="pip1" class="cnw-frame cnw-pip">   <!-- 默认 left:60 top:1420 420×470，可用 --cnw-pip-top 调 -->
  <div class="cnw-frame-media"><video class="clip" ...></video></div>
  <i></i><i></i><i></i><i></i>
  <span class="cnw-frame-tag"><b>●</b>主播</span>
</div>
```

- 卡片台镜头的下半屏用它，避免下面 40% 空着。**主播必须在说话**（有声音），没声音的段落不要挂小窗，改成把卡片往下铺大。放在 z-index 45 的层里（转场遮罩 40 之上、包装 50 之下），换卡片时不动；里面的视频可以分几段接（剪掉停顿）。

## 6. 来源引用卡 `CNW.source(tl, el, t, opts)`

排版版（没有截图、或要重排成竖屏可读的字号）：

```html
<div id="src1" class="cnw-src" style="top:470px" data-layout-allow-overlap>
  <div class="cnw-src-paper">
    <div class="cnw-src-mast"><b>媒体名</b><span>2026-11-18 08:12</span></div>
    <div class="cnw-src-title">报道标题</div>
    <div class="cnw-src-body"><p>正文……</p><p><mark>要高亮的关键句</mark>，后文……</p><p class="cnw-src-note">（说明）</p></div>
  </div>
  <div class="cnw-src-cite">来源｜媒体名 · 报道截图</div>
</div>
```

截图版：把 `.cnw-src-paper` 换成 `<img class="cnw-src-shot" src="assets/img/xxx.png">`，再放 `<i class="cnw-src-hl" style="left:..;top:..;width:..;height:.."></i>` 圈出句子（相对卡片定位）。

- opts：`hlAt` 荧光笔开始时间、`hlDur`（0.5）、`citeAt` 来源条时间。返回高亮扫完的时间。
- 卡片高度控制在 700px 内（正文 ≤4 行），否则压到字幕。之后可以用 `CNW.tr.zoomTo` 推向关键句；卡片被推到标题底板下面是正常的，所以加 `data-layout-allow-overlap`。

## 7. 数据对比条 `CNW.chart(tl, el, t, opts)`

```html
<div id="chart1" class="cnw-chart" style="top:480px;height:680px">
  <div class="cnw-chart-hd"><b>数据中心年用电量</b><span>单位：亿千瓦时</span><span class="cnw-mark">示范数据</span></div>
  <div class="cnw-chart-plot">
    <div class="cnw-bars">
      <div class="cnw-bar" data-v="31" data-label="2023"></div>
      <div class="cnw-bar hi" data-v="88" data-label="2026"></div>
    </div>
    <svg class="cnw-line" data-layout-ignore></svg>   <!-- 可选：柱顶上方的趋势折线 -->
  </div>
  <div class="cnw-chart-note" style="left:0;right:auto;top:190px">三年 <b>×2.8</b></div>
</div>
```

- 3–6 根柱；`hi` 是要强调的那根（红）。年份标签贴在柱子里面底部（放在图表区外面时 HyperFrames 渲染里会丢）。opts：`stagger`（0.14）、`dur`（0.6）、`max`（纵轴上限，默认最大值 ×1.45）、`decimals`。返回最后一根柱停住的时间。
- `.cnw-chart-note` 是“一句话结论”，必须有。

## 8. 时间线 `CNW.timeline(tl, el, t, opts)`

```html
<div id="tl1" class="cnw-tl" style="top:480px">
  <div class="cnw-tl-hd">事件脉络 <span class="cnw-mark">来源：……</span></div>
  <div class="cnw-tl-list">
    <div class="cnw-tl-spine"><i></i></div>
    <div class="cnw-tl-item"><span class="cnw-tl-date">2024</span><span class="cnw-tl-text"><span>说明 ≤12 字</span></span></div>
    <div class="cnw-tl-item now"><i class="cnw-tl-ring"></i><span class="cnw-tl-date">2026 · 现在</span><span class="cnw-tl-text"><span>最新进展</span></span></div>
  </div>
</div>
```

- 3–4 个节点；最后一个加 `now`。opts：`gap` 节点间隔（0.45）、`end` 扩散圈持续到的时间。

## 9. 人物 / 机构名条 `CNW.nameplate(tl, el, t, opts)`

```html
<div id="fx-name" class="cnw-name">   <!-- 一行排；人物镜头用 chin 参数放到下巴下面 -->
  <span class="cnw-name-k">林舟<small>LIN ZHOU</small></span>
  <span class="cnw-name-v">能源行业观察 · 虚构人物</span>
</div>
```

- 默认一行排；人物镜头传 `chin`，名条放在下巴下 30px（胸口），字幕再在它下面。没给 `chin` 时在 y=1110。`.stack` 是两行版，只用在画面里没有人脸时。
- 机构版：`<span class="cnw-name-k"><i class="cnw-name-logo">财</i>某某研究院</span>`。opts：`hold` 停留秒数后收回；`chin` 这一镜下巴的 y，名条会保证在它下面 30px 以上。

## 10. 观点卡 `CNW.take(tl, el, t, opts)`

```html
<div id="take1" class="cnw-take" style="top:640px">
  <div class="cnw-take-card">
    <span class="cnw-take-tag">我的看法</span>
    <div class="cnw-take-line"><span>缺的不是芯片</span></div>
    <div class="cnw-take-line"><span><em>是电</em></span></div>
    <div class="cnw-take-sub">一行小结</div>
  </div>
  <div class="cnw-take-avatar"><video class="clip" ... style="left:-120px;top:-190px;width:480px;height:853px"></video></div>
</div>
```

- 每行 ≤8 字（104px）；`<em>` 红字 + 荧光下划线。右上角二选一：`.cnw-take-avatar` 圆形主播窗（视频用 left/top/width/height 把脸放进圆里），或 `<span class="cnw-take-q">“</span>` 大引号；下半屏已经有主播小窗时用引号。返回结论揭完的时间。

## 11. 结尾 `CNW.ending(tl, el, t, opts)`

```html
<div id="end1" class="cnw-end" style="--cnw-end-top:540px;--cnw-end-input-top:1080px;--cnw-end-follow-top:1220px">
  <div class="cnw-end-q">
    <div class="cnw-end-line"><span>你站</span></div>
    <div class="cnw-end-line"><span><em>哪一边</em>？</span></div>
    <div class="cnw-end-opts"><div class="cnw-end-opt"><b>A</b>选项一</div><div class="cnw-end-opt alt"><b>B</b>选项二</div></div>
  </div>
  <div class="cnw-end-input">说说你的看法<i class="cnw-caret"></i><span class="cnw-end-send">发送</span></div>
  <div class="cnw-end-follow"><i class="cnw-dot"></i>关注 · 持续追踪这件事</div>
</div>
```

- 选项可以去掉，只留提问；opts：`end` 片尾时间（光标、直播点一直闪到这里）。

## 12. 底和镜头运动

- `.cnw-desk`（内放 `.cnw-grid`、`.cnw-glow`、`.cnw-sweep`）+ `CNW.desk(tl, el, t0, t1, {gridSpeed, sweepPeriod})`：编辑部底，网格慢移、扫光循环。
- `.cnw-shade`（加 `grid` 类带网格）：压在视频上的上下压暗。
- `CNW.drift(tl, el, t0, t1, {from, to, x, y, origin})`：慢推。`CNW.shake(tl, el, t, {amp, dur})`：轻震。
- 都作用在**包着媒体的 div**上，不要直接动 `<video>` / `<img>`。

## 13. 转场 `CNW.tr.*`

| 函数 | 参数 | 要求 |
|---|---|---|
| `open(tl, inEl, slitEl, t, {dur:0.36})` | 新层从中线上下拉开 | `slitEl` = `<div class="cnw-slit">`；旧层留到 t+dur |
| `bars(tl, barsEl, t, {dur:0.5})` | 四条横带 t 时刻盖满 | `barsEl` = `<div class="cnw-bars"><i></i>×4</div>`；t 时刻硬切 |
| `scan(tl, inEl, lineEl, t, {dur:0.45})` | 扫描线从上往下露出新层 | `lineEl` = `<div class="cnw-scanline">`；旧层留到 t+dur |
| `push(tl, outEl, inEl, t, {dur:0.42})` | 新层从下推上 | 旧层留到 t+dur |
| `glitch(tl, glitchEl, inEl, t, {seed, frames:6})` | 切点前后各 3 帧色条 | `glitchEl` = `<div class="cnw-glitch"><i></i>×7</div>` |
| `dip(tl, dipEl, t)` | 压到底色再亮起 | `dipEl` = `<div class="cnw-dip">` |
| `zoomTo(tl, el, t, {origin, scale:1.6, dur:0.5})` | 镜头内推向一点 | 推卡片用 1.1–1.15，别把字推出画面 |
| `punchIn(tl, el, t, {scale:1.15, until, origin})` | 硬切放大 | — |

遮罩层（`.cnw-bars`、`.cnw-glitch`、`.cnw-scanline`、`.cnw-slit`、`.cnw-dip`）放在一个 z-index 40 的层里：**在镜头层上面、频道条和标题（50）下面**。

## 已知限制

- 只在 HyperFrames 0.9.7 上验证过一条约 20 秒示范（三版）；Studio 里拖动修改、长片、多场景串联没测。
- 对比条的柱子位置在脚本运行时量取，柱子数量和宽度改了要重新看帧。
- 用了 CSS `color-mix()`，需要较新的 Chromium（HyperFrames 0.9.7 自带的可以）。
- 根元素开 `data-motion-blur="on"` 会让被缩放的镜头层盖住上层子合成，**不要开**（同 cn-promo）。
