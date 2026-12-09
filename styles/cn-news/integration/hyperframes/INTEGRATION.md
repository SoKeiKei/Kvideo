# 接入 HyperFrames 工程（集目录里的 project/）

2026-11-18 在 HyperFrames 0.9.7 上验证：示范场景 `hyperframes check` 连跑三次 0 错误（剩下的提示是“某些字停留不够久”的阅读时长提醒和转场中途的瞬时对比度，已看帧确认）；`render -q draft` 出 1080×1920、30fps、21 秒 MP4；`tools/check.py` 无黑帧、无定格、无静音，响度 -14.8 LUFS；成片音轨用语音转写确认主播的话听得清。**只验证了这一条示范，没在剪辑台里手动改过，也没做过长片。**

## 怎么接（4 步）

1. 复制字体和组件：

   ```sh
   cp -R styles/cn-news/elements/ <工程>/assets/cn-news/
   # 思源黑体 Heavy 和 cn-promo 共用，本包不重复放，复制过来：
   cp styles/cn-promo/elements/fonts/SourceHanSansCN-Heavy.woff2 <工程>/assets/cn-news/fonts/
   ```

   为什么共用：Heavy 有 6.5 MB，两个包都要用同一个文件，仓库里只放一份。缺了这个文件标题和字幕会退回系统字体——看帧能发现（字形变细变圆）。
2. `index.html` 的 `<head>`，GSAP 之后：

   ```html
   <script src="assets/gsap.min.js"></script>
   <link rel="stylesheet" href="assets/cn-news/cn-news.css" />
   <script src="assets/cn-news/cn-news.js"></script>
   <script src="assets/subs.js"></script>
   <style>
     @font-face { font-family: "CNW Heavy"; src: url("assets/cn-news/fonts/SourceHanSansCN-Heavy.woff2") format("woff2"); font-weight: 900; }
     @font-face { font-family: "CNW Bold"; src: url("assets/cn-news/fonts/SourceHanSansCN-Bold.woff2") format("woff2"); font-weight: 700; }
     @font-face { font-family: "CNW Num"; src: url("assets/cn-news/fonts/BarlowCondensed-ExtraBold.woff2") format("woff2"); font-weight: 800; }
     @font-face { font-family: "CNW Num"; src: url("assets/cn-news/fonts/BarlowCondensed-SemiBold.woff2") format("woff2"); font-weight: 600; }
   </style>
   ```
3. 根元素写配色：`<div id="main" ... data-cnw-palette="night|paper|wire">`。
4. 结构照 `demo-scene/`：
   - **根 index.html**：每个镜头一个 `.layer`（里面 `.cam` 包着画面和卡片，每个卡片台镜头自带一个 `.cnw-desk` 底，这样推、扫、开合时不透底）、转场遮罩层、全部声音。根时间线负责镜头显隐（`tl.set(visibility)`）、转场、镜头运动和卡片动画。
   - **compositions/fx.html**：频道条、标题底板、热点标题、名条——全片常驻的包装（`data-track-kind="graphics"`）。
   - **compositions/caps.html**：主字幕（`data-track-kind="captions"`），读 `window.KV_SUBS`。
   - **主播小窗层**（`.cnw-pip`，卡片台镜头的下半屏）：一个 z-index 45 的 `.layer`，换卡片时不动。
   - z-index：镜头层 1–10，转场遮罩 40，主播小窗 45，fx 50，caps 60。**遮罩在包装下面**，转场时频道条、标题、小窗不动。
   - **头不裁、脸不压**：主播窗加 `host` 类（贴顶取景，整个头在画里）；截一帧量下巴的 y，`fx.html` 里 `CNW.nameplate` 传 `chin`、`caps.html` 里 `CNW.captions` 传 `faces: [{start, end, chin}]`，名条和字幕就落到下巴下面。主播镜头不推近（会顶到头）。
   - **主播的声音**：素材自带原声时，把原声抽成 wav 用 `<audio>` 放，视频 `muted`；先做逐词转写（`hyperframes transcribe`），字幕按他实际说的话写，外语做双语（cue 的 `en`）。配乐在说话段压到约 22%，直接做进配乐文件。

## 踩到的坑（都已在组件和示范里处理）

- **父元素已显示、子元素晚一点入场时，子元素会提前露出来**（`fromTo` 加了 `immediateRender:false` 以后，入场前是 CSS 的默认样子）。组件里的入场动画都在 0 秒先把元素摆到起始姿态；自己写的入场动画也要这样做。
- **`clip-path` 会把伸出去的子元素一起裁掉**：对比条的数字在柱顶上方，图表区用 clip-path 揭开会把它切掉一半。要揭开的容器里有伸出去的东西时，改用透明度。
- **场景里的通用类名会撞**：比如压暗层的 `.dim` 和来源卡正文的 `.dim` 撞在一起，整张卡会被盖灰。组件类名一律带 `cnw-` 前缀，自己写的类名别用 `dim`、`card`、`title` 这种。
- **标题停靠后，推近的卡片会钻到标题下面**：用 `.cnw-head-plate` 底板挡住（`CNW.headline` 的 `plate` 参数），卡片加 `data-layout-allow-overlap`。
- **`z-index:-1` 的下划线会被 lint 警告**：观点卡的荧光下划线改用 `background-size` 动画实现。
- **不要开 `data-motion-blur="on"`**；子合成宿主写 z-index（同 cn-promo 的坑）。
- **名条别压主播的嘴，也别为了让位把头顶裁掉**：视频贴顶取景保住整个头，量下巴，把名条和字幕往下挪到胸口。平台底部文案区只当发布前的提醒。
- **卡片台镜头下半屏别空着一大片暗网格**：主播说话的段落挂主播小窗；没声音的段落把图表、时间线往下铺大，观点卡和结尾用压暗的示意画面做底。
- **主播嘴在动就要有声音**：用素材自带的原声，字幕写他实际说的话。
- **年份别照抄示例**：时间线、对比条的年份按制作当天的日期写。
- **对比条的年份标签放在图表区外面时渲染里会丢**（普通浏览器里在，HyperFrames 渲染里不见，原因没查清）：现在贴在柱子里面底部。
- 视频先用 `-g 12` 重新编码，关键帧太稀会在 seek 时卡帧；AI 生成的 720p 素材统一放大到 1080×1920 再用。

## 示范场景 `demo-scene/`

21 秒。主播有声音（AI 生成视频时自带的英文口播，配中英双语字幕），其余段落是配乐和音效。演示全部核心组件和 7 种转场里的 6 种（开合、条带、扫描、上推、信号干扰、压暗）+ 镜头内推近（zoomTo）；音效 9 类 23 个位置、同一文件最多 3 次。

| 时间 | 镜头 | 包装 |
|---|---|---|
| 0–3.40 | B 全屏示意画面（数据中心航拍，慢推） | 频道条、热点标题“AI 开始抢电了”、大数字 +38% |
| 3.40–7.90 | A 主播窗（开合，贴顶取景，主播开口说） | 标题停靠、名条和双语字幕都在下巴下面 |
| 7.90–11.40 | C 来源引用卡（条带切换）+ 下半屏主播小窗（他接着说） | 荧光笔扫关键句、来源条、推向关键句、双语字幕 |
| 11.40–14.10 | C 数据对比条（扫描切入），往下铺到 y≈1500 | 柱子 + 折线 + “三年 ×2.8” |
| 14.10–16.60 | C 时间线，示意画面做底（上推） | 三个节点，“现在”扩散圈 |
| 16.60–18.80 | C 观点卡，压暗的示意画面做底（信号干扰） | “我的看法 / 缺的不是芯片 是电”、大引号 |
| 18.80–21.00 | 结尾，压暗的示意画面做底（压暗切） | 站队提问、选项、评论框光标、关注条 |

主播说的话（逐词转写）：“The recent economic indicators suggest a significant shift in the global landscape. We are monitoring the situation closely as the details continue to emerge.” 字幕中文是译文。这段话是生成视频时模型自己说的，和“AI 抢电”话题只是大致相关。

**不含素材**：`demo-scene/` 只有代码和 `subs.js`。示范用的主播、航拍、机房图都是 AI 生成的示意素材，报道“示例财经”、人物“林舟”、所有数字都是虚构的示范内容，画面上已逐一标注；音效和配乐来自用户本机的库，都不随包分发。要重跑示范，把素材按 `index.html` 里的文件名放进 `assets/`（`video/broll_dc.mp4`、`video/host.mp4`、`img/servers.jpg`、`audio/host1.wav`、`bgm_v3.mp3`、`sfx/*.wav`）。

**成片位置**：示范成片和重跑用的素材不随包分发，按上面的文件名把素材放进工程 `assets/` 就能渲染。仓库里只放无声的接触表 `demo/contact_24.jpg` 和三套配色对比 `demo/palettes.jpg`。
