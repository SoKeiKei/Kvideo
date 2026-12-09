# 接入 HyperFrames 工程（集目录里的 project/）

2026-11-19 验证（HyperFrames 随剪辑台版本）：

- 示范场景 `demo-scene/` 用占位视频 `hyperframes check` 0 错误、0 版面警告（只剩收尾快切的 `line_unread` 提醒和占位视频无声提醒），渲染 17 秒 1080×1920 30fps 正常，接触表 `demo/contact_placeholder.jpg`。
- 同一套视觉在一条 56 秒真人服装口播上整片做完并导出（时间线 17 个场景、4 个跟踪放大镜、45 个音效）。那条片子的组件是逐场景手写的，本包是从它抽出来的函数库；**函数库本身只在 17 秒示范上验证过**，第一次用于整片时要按 MOTION.md 末尾的自查走一遍。

## 怎么接（4 步）

1. 把 `elements/` 整个复制到工程 `assets/cn-tagpop/`（`cn-tagpop.css`、`cn-tagpop.js`、`fonts/`）。直接 `cp -R` 进 `<集目录>/project/assets/`（`kv.py project import` 只管媒体素材）。
2. `index.html` 的 `<head>`，GSAP 之后：

   ```html
   <script src="assets/gsap.min.js"></script>
   <link rel="stylesheet" href="assets/cn-tagpop/cn-tagpop.css">
   <script src="assets/cn-tagpop/cn-tagpop.js"></script>
   <style>
   @font-face{font-family:"TP Sans";src:url("assets/cn-tagpop/fonts/SourceHanSansCN-Heavy.woff2") format("woff2");font-weight:900}
   @font-face{font-family:"TP Sans";src:url("assets/cn-tagpop/fonts/SourceHanSansCN-Heavy.woff2") format("woff2");font-weight:700}
   @font-face{font-family:"TP Display";src:url("assets/cn-tagpop/fonts/ZCOOLQingKeHuangYou-Regular.woff2") format("woff2")}
   @font-face{font-family:"TP Num";src:url("assets/cn-tagpop/fonts/Anton-Regular.woff2") format("woff2")}
   </style>
   ```
   用到字体的子合成也要在自己的 `<style>` 里写同样的 `@font-face`（lint 按文件查）。
3. 结构照 `demo-scene/`：
   - **根 index.html**：原片 `<video class="clip">` 包在 `#camwrap` 里（镜头运动只动包层）；放大镜 `#loupes`（z-index 24）；场景宿主；所有声音。根时间线：`TP.cam` 镜头运动 + `TP.loupe`。
   - **compositions/fx.html**（或按段落拆成多个）：吊牌、大字、卡片、贴纸。宿主 `z-index:20` 起。
   - **compositions/caps.html**：`TP.captions`，宿主 `data-track-kind="captions"`、`z-index:25`。
   - **compositions/wipe.html**：螺纹擦除，宿主 `z-index:30`，`data-start` = 转场起点、`data-duration` 0.72。
4. 子合成宿主的 `data-start` 不是 0 时，场景里的时间要减去它。整片做时可以写个小函数 `at(t)` 统一减（参考做法：把所有时间写成片中绝对时间，场景脚本里减去宿主起点）。

## 放大镜跟踪

```sh
python tools/track.py 原片.mp4 track.json lpA=19.45,20.48,560,720 lpB=22.95,24.08,540,690,0.12
```

- 坐标是 1080×1920 画布坐标（原片 cover 铺满后的位置），可以在 `snapshot` 截图上量。
- 需要 opencv-python、numpy。
- 跑完**一定要核对**：按轨迹每隔几帧裁一块 300×300 看是不是一直是目标。常见问题：拉领口时跟踪跳到手和袖子上（把起点放到脖子/领口、更新率 0.1–0.15）；镜头推近时跟丢漂到皮肤（起点换到身上大面积面料）。
- 结果 `[[t,x,y],...]` 直接传给 `TP.loupe(tl, "#lp1", t0, t1, {k:1.8, r:240, track: 结果.lpA})`。

## 踩到的坑

- **`fromTo` + `immediateRender:false` 出场前是 CSS 的样子**：本包组件 CSS 默认 `opacity:0`，自己加的元素也要这样，否则会提前露出来。
- **甩出画面的元素要顺手设 `opacity:0`**（`TP.out` 已处理），否则一直停在画外，`check` 报 `escaped_container`。
- **放大镜的 `<video>` 不能和外层同时计时**：只给 video 写 `data-start`，外面的 `.tp-loupe` 不要写。
- 同一份原片放两路（主画面 + 放大镜）渲染正常；放大镜 video 要 `muted`。
- 庆科黄油体部分字形像别的字（“立/豆”“入/八”），卖点和按钮用 `TP Sans`。
- 用到 `✓`、`°`、中文的标签不能用 `TP Num`（Anton 没这些字），包一层 `TP Sans`。
- 思源黑体 Heavy 6.5MB，渲染时会提示 `Kept large local font file-backed`，正常。

## 示范场景 `demo-scene/`

17 秒，演示全部组件：吊牌标题、哇塞贴纸、放射线 + 内搭/决定/穿搭、工牌 + 严选章、螺纹擦除、闪白 + 取景框 + NEW IN 吊牌、01 卖点 + 小立领/设计 + 放大镜、软尺 + NECK LINE、检测清单打勾、弹力箭头、3-5 年大数字、结尾吊牌 + 按钮 + GET 章；4 句织唛字幕；镜头 punch / 甩镜 / 错位推入。

| 时间 | 包装 |
|---|---|
| 0–2.0 | 吊牌标题挂着，哇塞贴纸，字幕 |
| 2.0–3.9 | 放射线 + 冲击环 + 内搭砸下、决定弹出、穿搭撞入，punch |
| 4.0–5.9 | 甩镜进，工牌甩入、OOTD、严选章 |
| 6.0–6.7 | 螺纹擦除 |
| 6.9–8.6 | 闪白、取景框、NEW IN 吊牌甩入 |
| 8.75–10.2 | 01 卖点、小立领/设计、放大镜（示范里用固定点，实际用跟踪） |
| 10.3–11.8 | 软尺、NECK LINE |
| 11.9–13.9 | 检测清单打勾、弹力箭头 + 大字 |
| 13.95–14.9 | 反复穿个 + 3-5 年逐字砸 + 没啥问题 |
| 15.0–17.0 | 产品吊牌掉下、按钮跳动、手指、GET 章 |

**不含素材**：把任意一条竖屏口播放到 `demo-scene/assets/demo-talk.mp4`，再把 `elements/` 复制成 `assets/cn-tagpop/`、放一份 `gsap.min.js`，就能 `check` 和 `render`。没有口播素材时可以用纯色视频占位（接触表就是这么出的）。示范片没有配乐和音效。
