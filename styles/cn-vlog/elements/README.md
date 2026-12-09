# cn-vlog 组件说明

两份文件 + 字体：

| 文件 | 是什么 |
|---|---|
| `cn-vlog.css` | 配色变量（三套）、字体声明、所有组件的外观 |
| `cn-vlog.js` | 动效函数 `window.CNV`，全部是“往一条暂停的 GSAP 时间线上加动画” |
| `fonts/` | 站酷快乐体、霞鹜文楷 Medium（GB2312 子集）的 woff2 + 各自的 OFL 许可 |

写法约定（和 cn-promo 一样）：

- 函数签名一律 `CNV.xxx(tl, 元素或选择器, 时间, 参数)`；时间是**这条时间线自己的秒数**。
- 组件元素写在 HTML 里（有固定 id，方便在剪辑台里改字），函数只负责动。字幕和评分星是例外：按数据自动生成。
- 组件出场前自动隐藏（`CNV.hideUntil`），HTML 里不用写初始 `opacity:0`，**也不要在 HTML 里写 `transform`**——要歪的角度用参数 `rot` 或胶带的 `data-rot`。
- 没有 `Date.now`、定时器、无种子随机数；同一帧随便 seek 都一样。
- 尺寸按 1080×1920 写死；横屏片不要用本包。

---

## 1. 主字幕 `CNV.captions(tl, container, cues, opts)`

```html
<div id="caps-box" class="cnv-caps"></div>
<script>CNV.captions(tl, '#caps-box', window.KV_SUBS, { top: 1210 });</script>
```

- `cues`：`[{text, start, end, keywords?, note?, noteAt?, top?}]`，和 `tools/episode_tracks.py` 生成的 `subs.js` 兼容；`note` 是本包加的：字幕下一行的括号手写小字（画外音、吐槽），自动补括号；`noteAt` 是它比句子晚出现的秒数（默认 0.32）。
- 关键词：墨色字 + 荧光黄底，从左往右划出。一句最多 1–2 个。
- `opts.size` 默认 70，字多自动缩到 `opts.minSize`（50）。常规标点自动去掉。
- 放在 `data-track-kind="captions"` 的子合成里，宿主写 `z-index:60`。

## 2. 手写标题 `CNV.title(tl, el, t, {hold, stagger})`

```html
<div id="fx-title" class="cnv-htitle" style="top:220px">
  <span class="cnv-htitle-line small">藏在巷尾的</span>
  <span class="cnv-htitle-line">一碗<em>牛肉面</em></span>
  <svg class="cnv-uline" viewBox="0 0 560 54"><path d="M250 30 C 320 14, 400 40, 470 22 S 540 26, 552 18" style="stroke:var(--cnv-marker);stroke-width:12;fill:none;stroke-linecap:round"/></svg>
</div>
```

- 一行 ≤7 字（128px），小行 72px。`<em>` 是荧光黄字。`.cnv-uline` 可选，路径画在 em 下面。
- `hold`：写完后多少秒（从 t 起算）上飘消失；不给就一直留着。返回写完的时间。

## 3. 地点定位标签 `CNV.loc(tl, el, t, {rot, hold})`

```html
<div id="fx-loc" class="cnv-loc" style="left:60px;top:780px">
  <div class="cnv-loc-pin"><svg viewBox="0 0 120 150"><path d="M60 146 C 60 146, 10 88, 10 56 A 50 50 0 1 1 110 56 C 110 88, 60 146, 60 146 Z" fill="var(--cnv-primary)"/><circle cx="60" cy="56" r="20" fill="#FFFBF3"/></svg></div>
  <div class="cnv-loc-card">
    <div class="cnv-loc-name">巷尾牛肉面</div>
    <div class="cnv-loc-addr">东门老巷 12 号</div>
    <div class="cnv-loc-meta"><span class="cnv-chip">人均 ¥28</span><span class="cnv-chip ok">营业中</span><span class="cnv-chip line">10:00–20:00</span></div>
  </div>
  <div class="cnv-tape" data-rot="12" style="left:600px;top:-26px;width:170px;height:54px"></div>
</div>
```

- 店名 ≤6 字；地址一行 ≤16 字；胶囊 2–3 个：`.cnv-chip`（主色）、`.alt`（荧光黄）、`.ok`（第二色）、`.line`（描边）。
- 定位针中心约在标签左上角 (46, 18) 偏移处（相对 `left/top`），圆形展开转场可以从这里开。
- `hold` 后向左抽走。返回最后一个胶囊出现的时间。

## 4. 路线 / 时间小条 `CNV.route(tl, el, t, {step, hold})`

```html
<div id="fx-route" class="cnv-route">
  <span class="cnv-rt-node"><i></i><b>11:40</b>出发</span><span class="cnv-rt-seg"></span>
  <span class="cnv-rt-node"><i></i>步行 6 分钟</span><span class="cnv-rt-seg"></span>
  <span class="cnv-rt-node end"><i></i>到店</span>
</div>
```

- 默认顶部居中（`top:196px`，函数自动做水平居中）。2–3 个节点，总长 ≤ 900px。`<b>` 是手写主色字（时间、站名）。
- `step` 每个节点的间隔（0.32 秒）。

## 5. 菜单 / 价格小票 `CNV.menu(tl, el, t, {rot, hold, rowGap})`

```html
<div id="fx-menu" class="cnv-menu-wrap" style="left:70px;top:430px">
  <div class="cnv-menu">
    <div class="cnv-menu-head"><b>点单 · 两人</b><span>11:52</span></div>
    <div class="cnv-menu-row"><svg class="tick" viewBox="0 0 46 46"><path d="M6 24 L18 36 L42 6" fill="none" stroke="var(--cnv-second)" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/></svg>
      <span class="n">红烧牛肉面</span><span class="d"></span><span class="p">¥22</span></div>
    <div class="cnv-menu-row"><span class="n">拍黄瓜</span><span class="d"></span><span class="p">¥8</span></div>
    <div class="cnv-menu-total"><span>合计</span><b><i></i>¥56</b></div>
    <div class="cnv-menu-note">示范价格</div>
  </div>
</div>
```

- 3–5 行，菜名 ≤6 字。点了的行加 `svg.tick`（会画出来）。
- 价格要真实；示范或没核实的写 `cnv-menu-note`（“示范价格”“以店内为准”）。
- 外层 `.cnv-menu-wrap` 负责软投影（锯齿边要靠它的 drop-shadow），动画也作用在它上面。

## 6. 墨章 `CNV.stamp(tl, el, t, {rot, shakeEl, hold})`

```html
<div id="s2-stamp" class="cnv-stamp" style="left:600px;top:1060px"><b>必点</b><small>MUST TRY</small><i class="cnv-stamp-ring"></i></div>
<div class="cnv-stamp meh" ...><b>踩雷</b><small>TOO SWEET</small><i class="cnv-stamp-ring"></i></div>
```

- 变体：默认主色（必点）、`meh` 灰蓝（踩雷/慎点）、`ok` 第二色（推荐/回购）。两个字最好，最多三个。
- `shakeEl`：盖章时一起轻震的元素（同一个合成里的）。别的合成里的东西用 `CNV.shake` 自己在那条时间线上震。返回落地时间（放盖章声）。

## 7. 评分条 `CNV.stars(tl, el, t, {score, max, hold})`

```html
<div id="s2-stars" class="cnv-stars" style="left:250px;top:172px"><span class="cnv-score">4.5<small> 分</small></span></div>
```

- 星星自动生成（支持半颗）。整条要歪就 `tl.set(el, {rotation: 3}, 0)`。

## 8. 手写批注 `CNV.scribble(tl, el, t, {dur, noteAt, hold})`

```html
<div id="fx-egg" class="cnv-scrib marker" style="left:300px;top:560px;width:560px;height:520px">
  <svg width="560" height="520" viewBox="0 0 560 520">
    <path d="M300 300 C 180 290, ..."/>                 <!-- 圈 -->
    <path d="M150 120 C 170 200, ..." data-dur="0.3"/> <!-- 箭身 -->
    <path d="M195 270 L 232 304 L 236 255" data-dur="0.14"/> <!-- 箭头 -->
  </svg>
  <div class="cnv-scrib-note marker" style="left:20px;top:20px">溏心的！</div>
</div>
```

- 线的颜色：默认白，`marker` 荧光黄，`pri` 主色，`ink` 暖墨（画在纸上时用）。`data-dur` 单独设某一笔的时长。
- 路径按笔顺写，一个圈 / 一条箭身 / 一个箭头各一笔。热气、闪光、爱心都是这样画几笔。
- 批注字 ≤6 字。

## 9. 拍立得 `CNV.polaroid(tl, el, t, opts)` 和日期戳

```html
<div id="pol-a" class="cnv-pol" style="left:70px;top:440px;--cnv-pol-w:480px;--cnv-pol-h:540px">
  <div class="cnv-pol-photo"><img class="clip" src="assets/img/x.jpg" data-start=".." data-duration=".." alt="" /><div class="cnv-pol-dev"></div></div>
  <div class="cnv-pol-cap">巷尾牛肉面</div>
  <div class="cnv-tape" data-rot="-10" style="left:150px;top:-30px"></div>
</div>
<div class="cnv-date" style="left:640px;top:1790px">2026.11.18</div>
```

- 尺寸变量：`--cnv-pol-w` 宽、`--cnv-pol-h` 照片高、`--cnv-pol-pad` 边、`--cnv-pol-bottom` 底边、`--cnv-pol-cap` 说明字号。
- opts：`rot` 最终角度、`fromX/fromY` 从哪甩进来、`spin` 多转几度、`develop` 显影秒数（0 = 不显影）、`hold`。
- 照片里可以放 `<video>`（画面在动更好）。
- 胶带 `.cnv-tape`（荧光黄）、`.pink`（第二色）、`.pri`（主色），角度写 `data-rot`。

## 10. 定格成拍立得 `CNV.freeze(tl, cam, t, {scale, rot, x, y, dur, capAt})`（招牌镜头）

```html
<div id="s2-world" class="cam">
  <div class="cnv-page"></div>                                  <!-- 手账页底 -->
  <div id="s2-cam" class="cam">
    <div class="cnv-pframe"><div class="cnv-pframe-cap">第一口就爱了</div></div>   <!-- 相纸，1 倍时在画外 -->
    <div class="shot"><img class="clip" src="assets/img/freeze.jpg" ...></div>    <!-- 上一镜最后一帧 -->
    <div class="cnv-date" style="left:640px;top:1790px;font-size:80px">2026.11.18</div>
    <div class="cnv-tape" data-rot="-8" style="left:-40px;top:-90px;width:420px;height:120px"></div>
  </div>
</div>
```

- 上一镜最后一帧用 ffmpeg 取成图（`-ss <片中该帧对应的源时间> -frames:v 1`），快门合上的那一刻从视频硬切到这张图，再缩。
- 默认缩到 0.5 倍、转 -4°；`y` 往上提一点给底下字幕/章让位。`.shot` 负责裁掉画框外的部分。
- 返回落定时间。之后对外层 `s2-world` 做 `CNV.kenburns` 慢推，画面不死。

## 11. 结尾 `CNV.outro(tl, el, t, {end, saveAt})`

```html
<div id="fx-outro" class="cnv-outro">
  <div class="cnv-outro-title">下次<em>还来</em>！</div>
  <div class="cnv-save" style="left:110px;top:1218px"><svg viewBox="0 0 64 64"><path d="M14 6 H50 V58 L32 44 L14 58 Z" fill="#FFFBF3"/></svg>先收藏 周末去</div>
  <div class="cnv-outro-arrow cnv-scrib pri" style="left:560px;top:1180px;width:420px;height:360px">
    <svg ...><path d="M20 90 C 160 40, 320 90, 380 290"/><path d="M330 262 L 382 298 L 400 236" data-dur="0.14"/></svg>
  </div>
</div>
```

- 标题 ≤6 字；按钮 ≤7 字，放在 y<1330；箭头指向右侧收藏键（约 x 960、y 1480），箭头和按钮一直动到 `end`。
- 底下配手账页 + 2–3 张拍立得（`CNV.polaroid` + `CNV.sway`），在根合成里放。

## 12. 镜头运动

- `CNV.kenburns(tl, el, t0, t1, {from, to, x, y, origin})`：慢推，静物必加。只给 scale 时不碰 x/y，不会和转场抢。
- `CNV.handheld(tl, el, t0, t1, {amp, rot, period, seed})`：手持漂移。
- `CNV.sway(tl, el, t0, t1, {rot, base, period, y})`：照片轻摆（`base` = 照片原本的角度）。
- `CNV.shake(tl, el, t, {amp, rot, dur})`：轻震，全用相对位移，震完回原位。
- 都作用在**包着素材的 div**（`.cam`）上，不要直接动 `<video>`。

## 13. 转场 `CNV.tr.*`

`t` 是切点（新镜头开始的时间）。

| 函数 | 参数 | 要求 |
|---|---|---|
| `shutter(tl, shutterEl, t, {flash})` | 黑闸 0.09s 合上、0.16s 打开，t 后一下白闪 | `<div class="cnv-shutter"><i></i><i></i></div>` + `<div class="cnv-flash">`，放最上层 |
| `tear(tl, tearEl, t, {dur:0.7})` | 撕边手账纸从下往上扫过，t 时刻盖满 | `<div class="cnv-tear"><div class="cnv-tear-paper"></div></div>`，放最上层；同一个元素可以用多次 |
| `iris(tl, inEl, t, {x, y, dur:0.55})` | 新镜头层从 (x,y) 圆形扩开 | 作用在新镜头的 `.layer` 上；旧镜头要留到 t+dur |
| `polaroidIn(tl, inEl, t, {scale, rot, x, y, fly, pause, grow})` | 小拍立得飞入 → 停 → 放大成全屏 | inEl 里要有 `.cnv-pframe`；返回全屏时间，旧镜头留到那时 |
| `page(tl, outEl, inEl, t, {dur:0.5, dir:-1})` | 旧画面带旋转推出、新画面推入 | 旧镜头留到 t+dur |
| `dissolve(tl, inEl, t, {dur:0.4})` | 淡入 | — |

## 已知限制

- 只在 HyperFrames 0.9.7 上验证过一条约 17 秒的无口播示范；剪辑台里手改、长片、真人口播素材没测。
- 不要开 `data-motion-blur="on"`（cn-promo 踩过：缩放的镜头层会盖住子合成）。子合成宿主写 z-index。
- 霞鹜文楷是 GB2312 子集，生僻字会缺。
- 字幕、标题的字是逐字 span，剪辑台里改字要改 HTML 源码或 cues。
