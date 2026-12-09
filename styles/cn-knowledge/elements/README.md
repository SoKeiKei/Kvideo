# cn-knowledge 组件说明

| 文件 | 是什么 |
|---|---|
| `cn-knowledge.css` | 三套配色变量、字体声明、所有组件的外观 |
| `cn-knowledge.js` | 动效函数 `window.CNK`，全部是“往一条暂停的 GSAP 时间线上加动画” |
| `fonts/` | 思源宋体 Heavy、霞鹜文楷 Medium（子集）+ 各自 OFL 许可。思源黑体 Heavy 从 cn-promo 复制（见 DESIGN.md） |

写法约定（和 cn-promo 一致）：

- 函数签名一律 `CNK.xxx(tl, 元素或选择器, 时间, 参数)`；时间是这条时间线自己的秒数。
- 组件元素写在 HTML 里（有固定 id，方便剪辑台里改字），函数只负责动。字幕例外：按 cues 自动生成。
- 组件出场前自动隐藏，HTML 里不用写初始 `opacity:0`，**也不要在 HTML 里写 `transform`**。
- 手绘线条的抖动带种子（`seed`），同一帧随便 seek 都一样。
- 尺寸按 1080×1920 写死；横屏片不要用本包。

---

## 1. 主字幕 `CNK.captions(tl, container, cues, opts)`

```html
<div id="caps-box" class="cnk-caps"></div>
<script>CNK.captions(tl, '#caps-box', window.KV_SUBS, { kw: 'marker', top: 1210 });</script>
```

- `cues`：`[{text, start, end, keywords?, top?, bare?}]`，`tools/episode_tracks.py` 生成的 `subs.js` 就是这个格式。`keywords` 必须是 text 里原样出现的字。
- `opts.kw`：`'marker'`（荧光笔，默认）或 `'pen'`（红色淡底）。`opts.size` 64，字多自动缩到 `minSize` 44。
- 画面里已经写出整句的（标题卡、要点条），那句不要放进 cues。
- 放在 `data-track-kind="captions"` 的子合成里。

## 2. 标题卡 `CNK.headline(tl, el, t, opts)`

```html
<div id="fx-head" class="cnk-head" style="--cnk-head-top:250px">
  <div class="cnk-head-card">
    <span class="cnk-head-kicker">今天拆一个</span>
    <span class="cnk-head-main">保温杯<span class="cnk-hl">为什么</span>能保温？</span>
  </div>
</div>
```

- 主标题 ≤11 字（86–92px），`.cnk-hl` 里的词会被荧光笔刷出来。标签 ≤6 字。
- opts：`compactAt` 缩小贴顶的时间（建议第一次换场），`compactScale` 0.56，`compactY` -64，`hideAt` 淡出时间（结尾前）。

## 3. 荧光笔、手写、滚动数字（小工具）

- `CNK.hl(tl, el, t, {dur, gap})`：把 el（或它里面所有 `.cnk-hl`）从左刷到右。色条是 `.cnk-hl` 自己的背景（变量 `--cnk-hl` 0%→100%）。
- `CNK.write(tl, el, t, {speed, y, hide})`：逐字写出（楷体批注、结论）。返回写完时间。
- `CNK.roll(tl, el, t, {from, to, dur})`：把 el 的数字换成一列列滚轮，从 from 滚到 to（位数一样）。

## 4. 手绘标注 `CNK.mark(tl, el, t, opts)`

```html
<div id="m1" class="cnk-mark" style="left:540px;top:1080px;width:320px;height:660px"></div>         <!-- 圈住这个框 -->
<div id="m2" class="cnk-mark" style="left:0;top:0;width:1080px;height:1920px"></div>                <!-- 箭头用全画布坐标 -->
<script>
  CNK.mark(tl, '#m1', 0.55, { kind: 'circle', width: 11, seed: 3 });
  CNK.mark(tl, '#m2', 1.05, { kind: 'arrow', from: [340, 1050], to: [560, 1210], bend: -0.25 });
</script>
```

- `kind`：`circle` 圈、`underline` 下划线、`double` 双下划线、`wave` 波浪线、`box` 框、`strike` 划掉、`cross` 叉、`tick` 勾、`arrow` 箭头；不传就读 `data-kind`。
- 颜色看类名：默认红笔，`.blue` 第二支笔，`.ink` 卡片墨色，`.chalk` 大底字色（画在大底上的线用它），`.marker` 荧光笔。
- opts：`width` 笔宽（9）、`dur`、`seed`、`hold`（停留后淡出）；箭头 `from/to`（相对 el 左上角的像素）、`bend` 弯曲、`head` 箭头长。
- 批注文字用 `<div class="cnk-note-text">就拆它</div>` + `CNK.write`。
- 自定义图解（剖面图、流程线）：在 SVG 里写好 path，用 `CNK.drawPaths(tl, [path…], t, {dur})` 一笔笔画出来。

## 5. 编号要点条 `CNK.points(tl, el, times, opts)`

```html
<div id="pts" class="cnk-points" style="--cnk-points-top:812px;--cnk-point-h:146px;--cnk-point-gap:18px">
  <div class="cnk-point"><div class="cnk-point-num">01</div>
    <div class="cnk-point-body"><div class="cnk-point-title">传导</div><div class="cnk-point-sub">贴着杯壁直接传出去</div></div>
    <div class="cnk-point-tick cnk-mark"></div></div>
  …
</div>
<script>CNK.points(tl, '#pts', [10.2, 10.75, 11.3]);</script>
```

- 每条一个时间（对准口播数到“一、二、三”的那一刻）。标题 ≤4 字，说明 ≤10 字。
- 3 条以内一屏；更多分屏，或配 `--cnk-point-h` 缩矮（最小 130）。
- opts：`dim` 旧条透明度（0.5），`tick` 旧条打勾（true）。

## 6. 数据卡 `CNK.stat(tl, el, t, opts)`

```html
<div id="st" class="cnk-stat" style="left:330px;top:925px;width:660px">
  <span class="cnk-stat-tag">真空瓶诞生</span>
  <div class="cnk-stat-num" style="font-size:150px"><b>1892</b><small>年</small></div>
  <div class="cnk-stat-label">英国化学家杜瓦发明</div>
  <div class="cnk-stat-bar" style="--cnk-bar:62%"><i></i></div>   <!-- 可选：比例条 -->
  <div class="cnk-stat-src">来源：公开科普资料</div>
</div>
<script>CNK.stat(tl, '#st', 7.98, { from: 1800, to: 1892 });</script>
```

- 数字必须有出处，`cnk-stat-src` 写来源；示意数字写“示意”。
- 返回数字滚完的时间（放计数音效的结尾）。

## 7. 对比卡 `CNK.compare(tl, el, t, {rowTimes, rot})`

两栏表头（`.a` 左、`.b` 右）+ 若干 `.cnk-cmp-row`，每行左右各一个 `<div class="cnk-mark" data-kind="cross|tick">`，中间 `.cnk-cmp-label`。行数 ≤4。

## 8. 资料照片 / 画中画 `CNK.photo(tl, el, t, {rot, dur, zoom, hold})`

```html
<div id="ph" class="cnk-photo" style="left:70px;top:330px;width:470px;height:560px">
  <div class="cnk-photo-img"><img src="assets/img/x.jpg" alt="" /></div>
  <i class="cnk-tape a"></i><i class="cnk-tape b"></i>
  <div class="cnk-photo-cap">早期真空瓶 · AI 示意图</div>
</div>
```

- 放视频（主讲人小窗、资料视频）：`<div class="cnk-photo-img"><div class="cnk-photo-zoom"><video class="clip" …></video></div></div>`——慢推作用在 `.cnk-photo-zoom` 上，不直接动 `<video>`。
- 图注里写来源或“AI 示意图”。`.round` 变体是圆形小窗。

## 9. 提示章 `CNK.stamp(tl, el, t, {rot, shakeEl, hold})` 和便利贴 `CNK.sticky(tl, el, t, {rot, speed})`

```html
<div id="sp" class="cnk-stamp" style="left:36px;top:290px">冷知识</div>          <!-- .solid 是实心红底白字 -->
<div id="sk" class="cnk-sticky" style="left:596px;top:380px;width:420px">最早不是装热水<br />是装<b>液态气体</b>的</div>
```

- 印章字 2–4 个；`<small>` 可加一行小字。返回落下时间（放盖章声）。
- 通用“贴上来”：`CNK.pin(tl, el, t, {rot})`，任何卡片都能用。

## 10. 结尾 `CNK.outro(tl, el, t, {end, askAt})`

```html
<div id="end" class="cnk-end card" style="--cnk-end-top:840px">   <!-- 在真人画面上加 card；在大底上去掉 card -->
  <span class="cnk-end-tag">一句话记住</span>
  <div class="cnk-end-line"><span class="cnk-hl">真空</span>挡住传导和对流<br /><span class="cnk-hl">镀层</span>挡住辐射</div>
  <div class="cnk-end-ask">下一个拆什么？评论区点菜</div>
  <div class="cnk-end-arrow" style="left:700px;top:300px;width:200px;height:300px"></div>
</div>
```

- 结论 ≤2 行、每行 ≤10 字；提问 ≤12 字。`end` 填片尾时间，箭头和问号一直动到那里。

## 11. 镜头运动

- `CNK.push(tl, el, t0, t1, {s0, s1, origin})` 慢推；`CNK.lean(tl, el, t, {scale, origin, dur, until})` 凑近再回来；`CNK.handheld` 轻手持；`CNK.desk(tl, deskEl, t0, t1)` 方格大底慢漂；`CNK.nudge` 纸面轻震。
- 都作用在包着画面的 `.cam` 上。

大底：

```html
<div class="cnk-desk"><div class="cnk-grid" data-layout-ignore></div><div class="cnk-rule"></div><div class="cnk-grain"></div></div>
```

`.cnk-shade`：盖在大底和图解上、用 opacity 0→0.7 让它“退后”，上面再贴总结卡。

## 12. 转场 `CNK.tr.*`

`t` = 新画面成为主画面的时刻。都作用在镜头包裹层（`.cam`）上。

| 函数 | 参数 | 要求 |
|---|---|---|
| `zoomInto(tl, outEl, inEl, t, {origin, dur:0.5, to:3.4, lead:0.2})` | 旧镜头冲向 origin，新镜头从同一点长出来 | 新镜头层从 `t - lead` 起可见；origin 设在实物的位置 |
| `paper(tl, outEl, inEl, t, {dur:0.55})` | 新的一页从下推上来盖住，旧的退后 | 新层 z-index 更高，从 `t - 0.12` 起可见 |
| `iris(tl, ringEl, inEl, t, {cx, cy, r, dur:0.55, draw:0.3})` | 先画红圈，新画面从圈里扩开 | `ringEl` = `<div class="cnk-ring"></div>` 放最上层；新层从 t 起可见 |
| `marker(tl, wipeEl, t, {dur:0.7, width:900})` | 粗荧光笔之字形刷满屏，t 时刻盖满，再从起笔那头褪掉 | `wipeEl` = `<div class="cnk-wipe"></div>` 放最上层；t 时刻换镜头 |
| `scroll(tl, outEl, inEl, t, {dur:0.6})` | 两页一起往上滚 | 新层从 `t - dur/2` 起可见 |

## 已知限制

- 只在 HyperFrames 0.9.7 上验证过一条 20.6 秒示范；剪辑台里拖动修改、长片、横屏没测。
- `check` 会对滚动数字、逐字出现的说明报 `line_unread` 警告（滚轮里的 0–9 被当成要读的字、要点说明停留不够 2 秒），属于提示，不是错误；说明文字真要让人读完就把下一条往后排。
- 字幕、批注是逐字 span，剪辑台里改字要改 HTML 源码或 cues。
