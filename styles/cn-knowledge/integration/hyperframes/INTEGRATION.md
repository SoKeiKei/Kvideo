# 接入 HyperFrames 工程（集目录里的 project/）

2026-11-18 在 HyperFrames 0.9.7 上验证：示范场景 `hyperframes check` 连跑三次 0 错误（有 `line_unread` 警告，见 elements/README.md 已知限制）；`render -q draft` 出 1080×1920、30fps、20.6 秒 MP4；`tools/check.py` 无黑帧、无定格、无静音。**只验证了这一条示范，没在剪辑台里手动改过，也没做过长片。**

## 怎么接（4 步）

1. 把 `elements/` 整个复制到工程的 `assets/cn-knowledge/`，再补一个共用字体：

   ```sh
   cp styles/cn-promo/elements/fonts/SourceHanSansCN-Heavy.woff2 <工程>/assets/cn-knowledge/fonts/
   ```
2. `index.html` 的 `<head>`，GSAP 之后：

   ```html
   <script src="assets/gsap.min.js"></script>
   <link rel="stylesheet" href="assets/cn-knowledge/cn-knowledge.css" />
   <script src="assets/cn-knowledge/cn-knowledge.js"></script>
   <script src="assets/subs.js"></script>   <!-- 有字幕时：tools/episode_tracks.py 生成 -->
   <style>
     /* lint 要求用到字体的文件自己声明 @font-face，路径相对 index.html */
     @font-face { font-family: "CNK Serif"; src: url("assets/cn-knowledge/fonts/SourceHanSerifSC-Heavy.woff2") format("woff2"); font-weight: 900; }
     @font-face { font-family: "CNK Kai"; src: url("assets/cn-knowledge/fonts/LXGWWenKai-Medium.woff2") format("woff2"); font-weight: 500; }
     @font-face { font-family: "CNK Sans"; src: url("assets/cn-knowledge/fonts/SourceHanSansCN-Heavy.woff2") format("woff2"); font-weight: 900; }
   </style>
   ```
3. 根元素写配色：`<div id="main" ... data-cnk-palette="note|board|print">`。
4. 结构照 `demo-scene/`：
   - **根 index.html**：镜头层（每个场景一个 `.layer`，里面一个 `.cam`；真人镜头里是 `<video class="clip">`，笔记场景里是 `.cnk-desk` 大底 + 图解 SVG + 卡片 + 标注）、转场层（`.cnk-wipe`、`.cnk-ring`）、全部声音。根时间线负责场景显隐（`tl.set(visibility)`）、转场、镜头运动和场景里的组件。
   - **compositions/fx.html**：常驻标题卡（`data-track-kind="graphics"`）。
   - **compositions/caps.html**：主字幕（`data-track-kind="captions"`），读 `window.KV_SUBS`。
   - 子合成宿主写 `style="z-index:50"`（fx）、`60`（caps），转场层 `80`，镜头层 1–10。
   - **会跟着转场一起动的东西（图解、卡片、场景里的圈画）放在场景的 `.cam` 里**，不放 fx：比如“推进细节”时，圈住杯子的红圈要跟着画面一起冲进去。

## 踩到的坑（都已在组件和示范里处理）

- **字幕和卡片不挡脸、下半屏不空**：见 DESIGN.md“版式与安全区”。示范里真人镜头的标题卡在头顶、字幕在胸口以下、结论卡在下巴以下；全屏图解场景字幕下面放了主讲人圆形小窗（小窗里的 `<video>` 下面垫一张同一人的静态截图，视频播完或换场时不露空）。

- **片段的 `data-start` 要和所在镜头层的显示时间一致。** HyperFrames 会给到点的 `<video>`/`<img class="clip">` 直接设 `visibility: visible`，它会穿透父层的 `visibility: hidden`——示范里主讲人小窗的视频比所在场景早 0.1 秒开始、晚 0.25 秒结束，结果小窗贴到了别的场景上（check 不报错，只能看帧发现）。
- **逐字/逐个错开出场的东西，0 秒先设 `opacity:0`。** `fromTo` 加了 `immediateRender:false` 后，轮到它之前是 CSS 原样（可见），会先露一下再消失再出现。组件内部已处理；自己写的要照做。
- **荧光笔高亮不要用“子元素 + `z-index:-1`”。** check 会把色条当成盖住文字（报 `text_occluded` 错误）。本包用 `.cnk-hl` 自身的背景 + CSS 变量 `--cnk-hl` 做刷出动画。
- **画在大底上的线和字用 `--cnk-bg-ink`（标注类名 `.chalk`）**，画在卡片上的用 `--cnk-ink`。写反了在 `note` 配色下看不出来，换 `board/print` 就看不见。
- **标题卡缩小常驻后，小标签按缩小后算字号**：38px × 0.56 = 21px 会报 `text_below_floor`，所以标签用 50px。
- **不要开 `data-motion-blur="on"`**（cn-promo 踩过：被缩放的镜头层会盖住子合成）。
- 视频先用 `-g 12` 重新编码，关键帧太稀会在 seek 时卡帧；口播原声抽成 wav 用 `<audio>` 放，视频全部 `muted`，换到图解时声音不断。
- 配乐“人声处压低、空档回升”用 `data-automation`（格式见 `tools/episode_tracks.py` 生成的 duck.json）。

## 示范场景 `demo-scene/`

20.6 秒，题目“保温杯为什么能保温”。演示：标题卡、主字幕（荧光笔关键词）、红笔圈画/箭头/批注、一张会长的杯子剖面图（画线 → 标外壁内壁 → 涂夹层 → 圈真空层 → 加三条热量箭头 → 打叉 → 描镀层 → 辐射被弹回）、冷知识页（资料照片 + 印章 + 便利贴 + 滚动数字卡 1800→1892）、编号要点条（主讲人小窗）、对比卡 + 划重点章、一句话结论结尾；转场 5 种各 1 次（推进细节、换一页、圈出来、荧光笔擦除、笔记上滚）；音效 11 类 30 个文件位，铅笔和盖章是母题，其余同一文件最多 2 次。

| 时间 | 场景 | 内容 |
|---|---|---|
| 0–2.35 | 主讲人（真人） | 标题卡“保温杯为什么能保温？”，红笔圈杯子 +“就拆它” |
| 2.35–7.30 | 杯子剖面（推进细节进入） | 一笔笔画出杯子，标外壁内壁，热水升起，夹层涂黄，圈“真空层”；左下圆形小窗里主讲人继续在讲 |
| 7.30–9.40 | 冷知识页（换一页） | 资料照片（AI 示意图）+“冷知识”章 + 1892 数据卡 + 便利贴；无人声 |
| 9.40–11.75 | 三条路（圈出来） | 大字“热量逃走有 3 条路”+ 主讲人小窗 + 要点条 01/02/03 |
| 11.75–16.50 | 回到剖面（荧光笔擦除） | 传导、对流箭头被真空层打叉；蓝笔描镀层，辐射波被弹回；小窗里主讲人比“两条” |
| 16.50–18.00 | 剖面退后 + 对比卡 | 普通杯 ✗ / 保温杯 ✓ 三行 +“划重点”章；无人声 |
| 18.00–20.60 | 主讲人（笔记上滚） | 一句话结论卡 + 提问 + 箭头 + 再圈一次杯子 |

**不含素材**：`demo-scene/` 只有代码和 `subs.js`。示范里的主讲人画面、杯子、早期真空瓶照片都是 AI 生成的（照片在画面里标了“AI 示意图”），音效和配乐来自用户本机的音效库，都不随包分发。要重跑示范，把素材按 `index.html` 里的文件名放进 `assets/`。

**成片位置**：示范 MP4（含音效和配乐）放在本机 `local/风格示范/cn-knowledge/cn-knowledge-demo.mp4`，不进仓库。仓库里只放无声的接触表 `demo/contact_24.jpg` 和三套配色对比 `demo/palettes.jpg`。
