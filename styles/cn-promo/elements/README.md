# cn-promo 组件说明

两份文件 + 字体：

| 文件 | 是什么 |
|---|---|
| `cn-promo.css` | 配色变量（三套）、字体声明、所有组件的外观 |
| `cn-promo.js` | 动效函数 `window.CNP`，全部是“往一条暂停的 GSAP 时间线上加动画” |
| `fonts/` | 思源黑体 Heavy、得意黑（woff2）+ 各自的 OFL 许可 |

写法约定：

- 函数签名一律 `CNP.xxx(tl, 元素或选择器, 时间, 参数)`；时间是**这条时间线自己的秒数**（子合成里就是场景内时间）。
- 组件元素写在 HTML 里（有固定 id，方便在剪辑台里改字），函数只负责动。字幕是例外：按 cues 自动生成。
- 组件出场前自动隐藏（`CNP.hideUntil`），HTML 里不用写初始 `opacity:0`，**也不要在 HTML 里写 `transform`**（GSAP 会接管）。
- 没有 `Date.now`、定时器、无种子随机数；同一帧随便 seek 都一样。
- 尺寸按 1080×1920 写死；横屏片不要用本包。

---

## 1. 主字幕 `CNP.captions(tl, container, cues, opts)`

```html
<div id="caps-box" class="cnp-caps"></div>
<script>CNP.captions(tl, '#caps-box', window.KV_SUBS, { kwStyle: 'block' });</script>
```

- `cues`：`[{text, start, end, keywords?, top?}]`。`tools/episode_tracks.py` 生成的 `subs.js`（`window.KV_SUBS = [...]`）就是这个格式；`keywords` 是要高亮的词（必须是 text 里原样出现的字），`top` 可单独改这句的位置。
- `opts.kwStyle`：`'block'`（默认，主色色块白字）或 `'color'`（强调色字）。
- `opts.top`：字幕顶端 y，默认 1240。`opts.size` 默认 80，字多时自动缩到 `opts.minSize`（52）。
- 常规标点自动去掉。花字已经写出的句子，不要放进 cues。
- 放在 `data-track-kind="captions"` 的子合成里。

## 2. 花字 `CNP.burst(tl, el, t, opts)`

```html
<div id="b1" class="cnp-burst" style="top:1150px;--cnp-burst-size:200px">
  <div class="cnp-burst-in">最怕什么？<div class="cnp-zap"><i></i><i></i><i></i></div></div>
</div>
```

- 类名加 `alarm`（白字警示红投影，给痛点）或 `white`（白字）。默认强调色字。
- `--cnp-burst-size`：字号，默认 230px；5 字以上用 200px，保证不超 1000px 宽。
- `.cnp-zap` 是爆炸线，加 `left` 类挂到左上。可以不要。
- opts：`hold` 停留秒数（默认 1.1；`null` 不消失），`tilt` 整体歪斜度数（默认 -6），`shake` 落地震（默认 true），`seed` 随机种子，`stagger` 逐字间隔（0.05）。
- 返回落地时间（放打击音效用）。

## 3. 贴纸 / 印章 / 叉号

```html
<div id="s1" class="cnp-sticker primary" style="left:500px;top:930px">暖岛 NUANDAO</div>
<div id="s2" class="cnp-stamp primary" style="left:800px;top:1010px;width:250px;height:250px"><span>0滴<small>倒扣实测</small></span></div>
<div id="s3" class="cnp-cross" style="left:430px;top:690px"><i></i><i></i></div>
```

- `CNP.sticker(tl, el, t, {rot, from, hold, dur})`：贴纸和印章都用它。`rot` 最终角度，`from` 起始多转多少度，`hold` 停留后缩回（不给就一直留）。
- `.cnp-sticker` 变体：默认白、`primary`、`accent`、`alarm`；里面可以放 emoji（Mac 渲染正常；Linux 渲染机需装彩色 emoji 字体，没有就别用）。
- `.cnp-stamp` 是 24 角爆炸形，变体 `primary`；`<small>` 写小字。
- `CNP.cross(tl, el, t, {hold})`：红叉两笔划出，指错误做法。

## 4. 标题条 `CNP.title(tl, el, t, opts)`

```html
<div id="title" class="cnp-title">
  <span class="cnp-title-tag">通勤党必看</span>
  <span class="cnp-title-main">倒过来<em>都不漏</em>的杯子</span>
</div>
```

- `<em>` 里的字是主色。主标题 ≤10 字（96px），标签 ≤6 字。
- opts：`compactAt` 在这个时间缩小上移（建议第一次换镜头时），`compactScale`（0.6），`compactY`（-40）。
- 标题全片常驻：时长跟整片一样。

## 5. 卖点砸卡 `CNP.slam(tl, el, t, opts)`

```html
<div class="layer">  <!-- 整张卡是一个全屏层，转场作用在 .cam 上 -->
  <div id="card1-cam" class="cam">
    <div class="cnp-stage"><div class="cnp-rays"></div><div class="cnp-dots"></div></div>
    <div id="card1" class="cnp-card">
      <div class="cnp-card-word" style="top:300px"><span>单手</span><span class="hi">秒开</span></div>
      <div class="cnp-card-frame" style="top:540px;height:650px">
        <video class="clip" src="assets/video/broll1.mp4" data-start="5.95" data-media-start="3.45" data-duration="2.09" muted playsinline></video>
      </div>
      <div class="cnp-stamp cnp-card-badge" style="left:24px;top:420px"><span>卖点<small>NO.1</small></span></div>
    </div>
  </div>
</div>
```

- 大字拆成 1–3 个 `<span>`，逐个砸；`hi` 用强调色。合计 2–6 字。
- 画框里放**正在播放的产品视频**（不要静态图）；`object-position` 调取景。
- opts：`dur` 卡片停留（用于画框慢推），`tilt` 画框角度（-2.5），`seed`。返回大字落地时间。
- 舞台底用 `CNP.stage` 让放射线转起来。

## 6. 价格牌 `CNP.price(tl, el, t, opts)`

```html
<div style="position:absolute;left:24px;top:800px;transform:scale(.82);transform-origin:0 0">  <!-- 要缩放就包一层 -->
  <div id="price" class="cnp-price" style="left:0;top:0">
    <div class="cnp-price-string"></div>
    <div class="cnp-price-body">
      <div class="cnp-price-hole"></div>
      <span class="cnp-price-label">到手价</span>
      <span class="cnp-price-num"><small>¥</small><b>159</b></span>
      <span class="cnp-price-old">¥159<i></i></span>
      <span class="cnp-price-note">示范价格</span>
    </div>
    <div class="cnp-stamp"><span>限时</span></div>
  </div>
</div>
```

- opts：`from` 原价、`to` 现价、`countDur` 跳数时长（0.45）、`decimals` 小数位。返回跳完的时间（放收银音）。
- 价格要真实；示范、虚构产品必须写 `cnp-price-note`（如“示范价格”）。
- 出场自己写一句：`tl.to('#price', {y:-1400, rotation:20, duration:.22, ease:'power3.in'}, 出场时间)`。

## 7. 结尾提问 `CNP.cta(tl, el, t, opts)`

```html
<div id="cta" class="cnp-cta" style="--cnp-cta-top:1050px">
  <div class="cnp-cta-q"><span class="cnp-ch">漏</span><span class="cnp-ch">过</span><span class="cnp-ch hi">几</span><span class="cnp-ch hi">次</span><span class="cnp-ch">？</span></div>
  <div class="cnp-cta-bubble">评论区告诉我</div>
  <div class="cnp-cta-arrow" style="left:800px;top:1410px"><i></i></div>
</div>
```

- 问句 ≤6 字，疑问词加 `hi`。气泡 ≤7 字。箭头可以放多个。
- opts：`end` 片尾时间（箭头和最后一个字一直动到这里），`bubbleAt` 气泡出现时间（默认问句出完 0.1 秒后）。
- 行动号召版：把问句换成“点左下角”“库存不多”，气泡换成价格提示，可再叠一个价格牌。

## 8. 舞台底 `CNP.stage(tl, el, t0, t1, opts)`

```html
<div class="cnp-stage">
  <div class="cnp-stripes"></div>            <!-- 或 <div class="cnp-rays"></div> 放射线 -->
  <div class="cnp-dots"></div>
  <div class="cnp-backword" style="top:470px">怕漏怕漏怕漏怕漏怕漏</div>   <!-- 可选：人身后的空心大字 -->
</div>
<div class="cut"><video class="clip cnp-cutout" src="assets/video/talk1_cut.webm" ...></video></div>
```

- opts：`stripeSpeed`（px/秒）、`raySpeed`（度/秒）、`wordSpeed`（走马灯 px/秒）。多行 `.cnp-backword` 方向交替。
- `.cnp-cutout`：抠像人物/产品的白色贴纸边 + 硬投影。

## 9. 镜头运动

- `CNP.shake(tl, el, t, {dur, amp, rot, steps, seed})`：衰减震动。
- `CNP.handheld(tl, el, t0, t1, {amp, rot, period, seed})`：手持漂移。
- 都作用在**包着视频的 div**（`.cam`）上，不要直接动 `<video>`。

## 10. 转场 `CNP.tr.*`

都作用在镜头包裹层（`.cam`）上；`t` 是切点（新镜头开始的时间）。

| 函数 | 参数 | 要求 |
|---|---|---|
| `punch(tl, inEl, t, {from:1.22, dur:0.22})` | 新镜头从 from 倍回到 1 | — |
| `punchIn(tl, el, t, {scale:1.18, until})` | 硬切放大，until 时恢复 | 先 `tl.set(el,{transformOrigin})` 定放大中心 |
| `flash(tl, flashEl, t, {inEl, peak:1})` | 白闪 2 帧起、0.22 秒退 | `flashEl` = `<div class="cnp-flash">`，放最上层 |
| `whip(tl, outEl, inEl, t, {dir:-1, dist:900, dur:0.24})` | 甩出甩入带斜切 | 两个镜头层之间有深色底（`--cnp-deep`），别露黑 |
| `slide(tl, outEl, inEl, t, {dur:0.34, push:360})` | 新画面带色带从右推入 | 旧镜头的片段要比切点多留 `dur` 秒；新层左边放一条色带 |
| `wipe(tl, wipeEl, t, {dur:0.56})` | 三条斜带扫过，t 时刻满屏 | `wipeEl` = `<div class="cnp-wipe"><i></i><i></i><i></i></div>`，放最上层 |
| `zoomThrough(tl, outEl, inEl, t, {origin, dur:0.24, to:2.8})` | 冲向 origin 点，新镜头从 1.4 倍收回 | origin 设在产品位置，如 `'50% 62%'` |

## 已知限制

- 只在 HyperFrames 0.9.7 上验证过一条 15 秒示范；Studio 里拖动修改、长片、多场景串联没测。
- 根元素开 `data-motion-blur="on"` 时，被缩放的镜头层会盖住上层子合成（标题、花字、字幕全不见），**不要开**。甩镜的拖影用斜切代替。
- 字幕、花字的字是逐字 span，剪辑台里改字要改 HTML 源码里的文字或 cues。
