# cn-tagpop 组件说明

| 文件 | 是什么 |
|---|---|
| `cn-tagpop.css` | 配色变量（`:root`）和所有组件外观，类名都以 `tp-` 开头 |
| `cn-tagpop.js` | 动效函数 `window.TP`：全部是“往一条暂停的 GSAP 时间线上加动画”，外加几个生成 SVG 的小工具 |
| `fonts/` | 思源黑体 CN Heavy、站酷庆科黄油体、Anton（woff2）+ 各自 OFL 许可 |

写法约定：

- 签名一律 `TP.xxx(tl, 元素或选择器, 时间, 参数)`；时间是**这条时间线自己的秒数**（子合成里 = 场景内时间；宿主从 0 开始铺满全片时就等于片中时间，最省事）。
- 组件元素写在 HTML 里（固定 id，方便剪辑台里改字），CSS 默认 `opacity:0`，函数让它出场。**HTML 里不要写 `transform`**（GSAP 接管），位置用 `left/top`。
- 字幕是例外：`TP.captions` 按 cues 自动生成。
- 尺寸按 1080×1920 写死，横屏不要用。

## 生成小件（返回 SVG 字符串，填进元素）

| 函数 | 说明 |
|---|---|
| `TP.barcode(h, unit, color)` | 固定图案条码 |
| `TP.starburst(r1, r2, n, fill)` | 爆炸形贴纸底，放进 `.tp-burst` |
| `TP.stroke(d, color, w)` | 黑底彩芯双层线（箭头、直角、勾） |
| `TP.rays(n, color)` | 放射线，放进 `.tp-rays` |
| `TP.buildTape(el, width)` | 往 `.tp-tape` 里填刻度 |

## 动作

| 函数 | 参数 | 说明 |
|---|---|---|
| `TP.hangTag(tl, el, {end, bumps})` | `bumps` 段落切换时间 | 常驻吊牌：0 秒挂上、轻摆到 `end`，段落切换时弹一下 |
| `TP.captions(tl, box, cues, {top})` | cues `[{text,start,end,keywords}]` | 织唛字幕，`window.KV_SUBS` 格式直接可用 |
| `TP.slam(tl, el, t, {rot, from})` | | 砸下 |
| `TP.slideIn(tl, el, t, {dir, rot, dist})` | `dir:"left"/"right"` | 侧撞入 + 回弹 |
| `TP.pop(tl, el, t, {rot})` | | 弹出 |
| `TP.stamp(tl, el, t, {rot, hit})` | `hit` 被盖的元素 | 盖章 |
| `TP.seq(tl, els, times)` | | 一组字按时间逐个砸 |
| `TP.swing(tl, el, t, {from, rot, settle})` | `from:"left"/"right"/"top"` | 挂件甩入并摆停（挂点 = CSS transform-origin） |
| `TP.out(tl, el, t, {mode, dir})` | `fade/whip/yank/drop/shrink` | 退场 |
| `TP.wobble / TP.shakeEl / TP.pulse / TP.blink` | | 待机小动作 |
| `TP.checks(tl, els, times)` | `.ck` 列表 | 清单打勾 |
| `TP.meter(tl, el, t, {fill})` | | 指数条涨满 + MAX |
| `TP.tape(tl, el, t, {dur, rot})` | | 软尺拉出 |
| `TP.draw(tl, paths, t)` | | 描线（直角、勾） |
| `TP.arrows(tl, a, b, t, {mode})` | `out` 扯开 / `in` 收紧 | 一对箭头 |
| `TP.rayBurst(tl, el, t, {peak, hold})` | `hold` 秒数则持续转 | 放射线 |
| `TP.ring / TP.flash / TP.viewfinder` | | 冲击环、闪白、取景框 |
| `TP.ribWipe(tl, el, t, {colors, n})` | | 螺纹擦除（招牌转场），t+0.25 秒全满 |
| `TP.loupe(tl, el, t0, t1, {k, r, track, point})` | `track` 来自 `tools/track.py` | 放大镜/布样，镜内画面逐帧跟随目标 |
| `TP.loupeHandle(el, tx, ty, ang)` | | 给圆形放大镜加手柄（朝背离目标的方向） |
| `TP.cam(tl, "#camwrap")` | 返回 `{reset, push, punch, shove, whip, shake}` | 镜头运动（只动原片包层） |

## 放大镜的 HTML

```html
<div id="lp1" class="tp-loupe circle" style="left:320px;top:760px;width:480px;height:480px">
  <div class="m"><div class="in">
    <video id="lp1v" class="clip" src="assets/原片.mp4" data-start="8.8" data-duration="1.4" data-media-start="8.8" data-track-index="8" muted playsinline></video>
  </div></div>
  <i class="ring"></i><i class="ring2"></i>
  <div class="lab" style="top:-80px">NECK LINE</div>   <!-- 可选 -->
</div>
```

- 放在**根 index.html**（和原片同一层），`data-start` 必须等于 `data-media-start`，否则镜内画面和外面不同步。
- `style` 里写 `left/top/width/height`（`TP.loupeHandle` 从这里读位置）。方形布样把 `circle` 换成 `square`，不加手柄。
