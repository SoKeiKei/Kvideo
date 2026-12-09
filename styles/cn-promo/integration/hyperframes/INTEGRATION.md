# 接入 HyperFrames 工程（集目录里的 project/）

2026-11-18 在 HyperFrames 0.9.7 上验证：示范场景 `hyperframes check` 连跑三次 0 错误；`render` 出 1080×1920、30fps、15.45 秒 MP4；`tools/check.py` 无黑帧、无定格、无静音。**只验证了这一条 15 秒示范，没在剪辑台里手动改过，也没做过长片。**

## 怎么接（4 步）

1. 把 `elements/` 整个复制到工程的 `assets/cn-promo/`（`cn-promo.css`、`cn-promo.js`、`fonts/`）。
2. `index.html` 的 `<head>`，GSAP 之后：

   ```html
   <script src="assets/gsap.min.js"></script>
   <link rel="stylesheet" href="assets/cn-promo/cn-promo.css" />
   <script src="assets/cn-promo/cn-promo.js"></script>
   <script src="assets/subs.js"></script>   <!-- 有字幕时：tools/episode_tracks.py 生成 -->
   <style>
     /* lint 要求用到字体的文件自己声明 @font-face，路径相对 index.html */
     @font-face { font-family: "CNP Heavy"; src: url("assets/cn-promo/fonts/SourceHanSansCN-Heavy.woff2") format("woff2"); font-weight: 900; }
     @font-face { font-family: "CNP Fun"; src: url("assets/cn-promo/fonts/SmileySans-Oblique.woff2") format("woff2"); }
   </style>
   ```
3. 根元素写配色：`<div id="main" ... data-cnp-palette="hot|volt|candy">`。
4. 结构照 `demo-scene/`：
   - **根 index.html**：镜头层（每个镜头一个 `.layer`，里面一个 `.cam` 包着 `<video class="clip">`）、舞台底、卖点卡、转场遮罩（`.cnp-wipe`、`.cnp-flash`）、全部声音。根时间线负责镜头显隐（`tl.set(visibility)`）、转场和镜头运动。
   - **compositions/fx.html**：标题条、花字、贴纸、价格牌、结尾提问（`data-track-kind="graphics"`）。
   - **compositions/caps.html**：主字幕（`data-track-kind="captions"`），读 `window.KV_SUBS`。
   - 子合成的宿主 div 写 `style="z-index:50"`（fx）、`60`（caps），转场遮罩 `80`，镜头层 1–10。

## 踩到的坑（都已在组件和示范里处理）

- **不要开 `data-motion-blur="on"`。** 开了以后被缩放的镜头层（punch、缩放穿越）会画到所有子合成上面，标题、花字、字幕整段消失（check 不报错）。甩镜的拖影用 `skewX` 代替。
- **子合成宿主不写 z-index 会被镜头层盖住**（同上，check 不报错，只能看帧发现）。
- **`fromTo` 加 `immediateRender:false` 以后，出场前元素是 CSS 的默认样子（可见）。** 组件里统一用 `CNP.hideUntil` 在 0 秒隐藏、出场时显示；自己写的元素也要这样处理，否则会提前露出来。
- **遮罩擦除的斜带初始位置**要在 0 秒设到画面外，不然一开始就挡在画面上。
- **抠像人物手里的东西会被抠掉**（`npx hyperframes remove-background` 的模型只认人，手里的本子、杯子会缺块）。纯色背景的素材用 `tools/rematte.py` 补：模型 alpha 和“背景色键”取最大值，再把贴边的背景色压暗去色（去粉边/绿边）。用法：`python3 tools/rematte.py 原片.mp4 模型抠像.webm 输出.webm`，脚本里的色键按“粉色背景 B-G≈27”写的，换背景色要改那一行阈值。
- 抠像视频播完后要定格：用 `ffmpeg -c:v libvpx-vp9 -ss <末尾> -i x.webm -frames:v 1 last.png` 取带透明的最后一帧，接一个 `<img class="clip">`。
- 视频要先用 `-g 12` 重新编码，关键帧太稀会在 seek 时卡帧。
- 只有 `<video>` 原声的口播：把原声抽成 wav，用 `<audio>` 按句放，视频全部 `muted`；这样画面换成 B-roll 时声音不断。

## 示范场景 `demo-scene/`

15.45 秒，演示：钩子标题条、主字幕（关键词色块）、2 个花字、品牌贴纸、2 张卖点砸卡、拟声贴纸、印章、价格牌、结尾提问 + 评论气泡 + 箭头；转场 6 种（punch ×2、闪白、遮罩擦除、缩放穿越、错位滑入、甩镜），镜头内推近 2 次；音效 9 类 17 个文件位、同一文件最多 2 次。

| 时间 | 镜头 | 包装 |
|---|---|---|
| 0–1.10 | 舞台底 + 抠像人物 + 身后空心字 | 标题条砸入、花字“最怕什么？” |
| 1.10–2.54 | 同上（跳切，punch） | 字幕“咖啡装进包里” |
| 2.54–4.30 | 原片（闪白揭晓） | 字幕“到公司”、警示花字“漏了一半！”+ 推近 |
| 4.30–5.95 | 原片（遮罩擦除） | 字幕关键词“暖岛”、品牌贴纸 |
| 5.95–7.70 | 卖点卡 1（缩放穿越） | “单手秒开”砸入、角标、“啪！” |
| 7.70–9.35 | 卖点卡 2（错位滑入） | “倒扣不漏”砸入、角标、“0 滴”印章 |
| 9.35–12.15 | 原片（甩镜） | 字幕、推近、价格牌 159→89 |
| 12.15–15.45 | 舞台底 + 抠像（punch） | 字幕、品牌标、提问“漏过几次？”、评论气泡、箭头 |

**不含素材**：`demo-scene/` 只有代码和 `subs.js`。示范用的人物和产品视频是 AI 生成的虚构产品“暖岛”保温杯（本机试做片的素材），音效和配乐来自用户本机的音效库，都不随包分发。要重跑示范，把素材按 `index.html` 里的文件名放进 `assets/`。价格是“示范价格”，不对应任何真实产品。

**成片位置**：示范 MP4（13.9 MB，含音效和配乐）放在本机 `local/风格示范/cn-promo/cn-promo-demo.mp4`，不进仓库——里面的音效来自本机音效库，授权不明，不随项目分发。仓库里只放无声的接触表 `demo/contact_24.jpg` 和三套配色对比 `demo/palettes.jpg`。
