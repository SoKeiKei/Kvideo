# 接入 HyperFrames 工程（集目录里的 project/）

2026-11-18 在 HyperFrames 0.9.7 上验证：示范场景 `hyperframes check` 连跑三次 0 错误（剩 10 条 `line_unread` 提醒和 3 条 lint 提醒，见下面“已知提醒”）；`render` 出 1080×1920、30fps、17.0 秒 MP4；`tools/check.py` 无黑帧、无定格、无静音，响度 -15.7 LUFS。**只验证了这一条无口播示范，没在剪辑台里手动改过，也没做过长片和真人口播。**

## 怎么接（4 步）

1. 把 `elements/` 整个复制到工程的 `assets/cn-vlog/`（`cn-vlog.css`、`cn-vlog.js`、`fonts/`）。
2. `index.html` 的 `<head>`，GSAP 之后：

   ```html
   <script src="assets/gsap.min.js"></script>
   <link rel="stylesheet" href="assets/cn-vlog/cn-vlog.css" />
   <script src="assets/cn-vlog/cn-vlog.js"></script>
   <script src="assets/subs.js"></script>   <!-- 有字幕时：tools/episode_tracks.py 生成，可手加 note -->
   <style>
     /* lint 要求用到字体的文件自己声明 @font-face，路径相对 index.html */
     @font-face { font-family: "CNV Hand"; src: url("assets/cn-vlog/fonts/ZCOOLKuaiLe-Regular.woff2") format("woff2"); }
     @font-face { font-family: "CNV Body"; src: url("assets/cn-vlog/fonts/LXGWWenKai-Medium-GB.woff2") format("woff2"); font-weight: 500; }
   </style>
   ```
3. 根元素写配色：`<div id="main" ... data-cnv-palette="tomato|matcha|soda">`。
4. 结构照 `demo-scene/`：
   - **根 index.html**：镜头层（每个镜头一个 `.layer`，里面一个 `.cam` 包着 `<video class="clip">` 或 `<img class="clip">`）、贴在镜头上的东西（定格照片的胶带和日期戳、照片上的章和评分、结尾拍立得）、转场遮罩（`.cnv-tear`、`.cnv-shutter`、`.cnv-flash`）、全部声音。根时间线负责镜头显隐（`tl.set(visibility)`）、转场和镜头运动。
   - **compositions/fx.html**：手写标题、批注、定位标签、路线小条、菜单小票、结尾（`data-track-kind="graphics"`）。
   - **compositions/caps.html**：主字幕（`data-track-kind="captions"`），读 `window.KV_SUBS`。
   - 子合成的宿主 div 写 `style="z-index:50"`（fx）、`60`（caps），转场遮罩 `80`，镜头层 1–10。
   - **会跟着镜头动的东西放根合成**（和镜头在同一个 `.cam` 里，或同一个 world 层），不会的放 fx。示范里“必点”章和评分条放在根的 `s2-world` 里，这样整页慢推时它们一起推。

## 招牌镜头怎么做（快门定格成拍立得）

1. 选全片最馋的一个视频镜头，定好它在片中的起止（示范：0–2.7 秒，源时间 1.2–3.9 秒）。
2. 取它最后一帧：`ffmpeg -ss 3.9 -i 视频.mp4 -frames:v 1 freeze.jpg`（源时间 = data-media-start + 片中时长）。
3. 下一层写 `.cnv-page`（手账页底）+ 一个 `.cam`，里面 `.cnv-pframe`（相纸，带底边手写）+ `.shot > img`（这张图）+ 日期戳 + 两条胶带。
4. 时间线：`CNV.tr.shutter(tl, '#shutter', 切点, {flash:'#flash'})`，切点硬切到定格层，`CNV.freeze(tl, '#s2-cam', 切点+0.04, {scale:0.5, rot:-4, y:-150})`，之后 `CNV.stars`、`CNV.stamp`、`CNV.shake`，外层 `CNV.kenburns` 慢推 1→1.04。
5. 声音：快门（对准黑闸合上）→ 写字（照片说明）→ 胶带 → 叮（星星）→ 闷敲（章）。

## 踩到的坑（都已在组件和示范里处理）

- **不要开 `data-motion-blur="on"`**（cn-promo 踩过：缩放的镜头层会画到子合成上面，字全不见，check 不报错）。
- **子合成宿主不写 z-index 会被镜头层盖住**（同上）。
- **撕纸遮罩的初始位置**写在 CSS 里（`top:1980px`，画面下方），不靠时间线 0 秒去设——一开始忘了调用 `tear` 时整张纸会盖住全片。
- **震动要用相对位移**：震完把 x/y 归零会冲掉 `freeze` 设的 `y:-150`，照片在盖章那一刻往下跳。`CNV.shake` 全用 `+=`，自己写震动也一样。
- **慢推和转场抢 x/y**：`CNV.kenburns` 只给 scale 时不碰 x/y；同一层既慢推又要翻页推时，慢推别给 x/y。
- **章压在日期戳上**会报 `content_overlap` 错误：章、评分、日期戳各占一块，别叠。
- 墨章的小字和合计金额用主色压暗（`--cnv-deep`），主色原色放在纸白/荧光黄上对比度不够 3:1。
- 视频要先用 `-g 12` 重新编码到 1080×1920、30fps，关键帧太稀会在 seek 时卡帧。生成的 720p 素材也这样放大。
- 一个镜头层被下一个转场带走时（圆形展开、照片飞入、翻页推），旧镜头的 `show()` 结束时间和素材 `data-duration` 都要留到转场结束。

## 已知提醒（check 不算错，记在这里）

- `line_unread`：手写字是一字一字出来的，检查器把“写字过程”算成文字很快变化，报标题、店名、地址在屏时间不够。实际停留 2–2.5 秒，看帧确认过能读。结尾大字它要求 ≥2 秒，示范给了 2.1 秒。
- `negative_z_index`：荧光笔底用 `z-index:-1` 垫在字下面，外层有 `isolation:isolate`，不会被背景盖住。
- `timeline_track_too_dense`：示范把多个镜头放在同一条剪辑台轨道，只影响剪辑台里看轨道的整洁度。

## 示范场景 `demo-scene/`

17.0 秒，无口播（字幕当“文字旁白”），演示：手写标题、主字幕（荧光笔关键词 + 括号小字）、热气手绘、快门定格成拍立得（招牌）、评分条、必点章、路线小条、定位标签、菜单小票、手写批注（圈卤蛋）、照片飞入展开、踩雷章、结尾手账页 + 两张拍立得 + 收藏按钮 + 箭头 + 页脚手绘；转场 6 次 5 种（快门定格、撕纸 ×2、圆形展开、照片飞入展开、翻页推）；音效 9 类 18 个文件、26 个音效位，同一文件最多 2 次。

| 时间 | 镜头 | 包装 |
|---|---|---|
| 0–2.7 | 筷子挑面（视频） | 手写标题“藏在巷尾的 一碗牛肉面”、热气手绘、字幕“二十分钟” |
| 2.7–5.0 | 快门 → 定格成拍立得，落在手账页上 | 照片说明“第一口就爱了”、胶带、日期戳、4.5 星、必点章 |
| 5.0–8.1 | 巷子里走向店门（视频，撕纸进） | 路线小条、定位标签（店名、地址、人均、营业中）、括号小字 |
| 8.1–10.6 | 店里（照片慢推，从定位针圆形展开） | 菜单小票（打勾、合计荧光笔、示范价格） |
| 10.6–13.0 | 小菜（照片飞入 → 展开） | 字幕上移到顶部（卤蛋在下半屏）、圈卤蛋 + 箭头 + “溏心的！” |
| 13.0–14.2 | 甜品（翻页推） | 踩雷章、括号小字“甜到齁” |
| 14.2–17.0 | 手账页（撕纸进） | 两张拍立得甩下来轻摆、“下次还来！”、收藏按钮轻鼓、箭头指向收藏键 |

**不含素材**：`demo-scene/` 只有代码和 `subs.js`。示范用的画面是 AI 生成的示意图和示意视频（虚构店铺“巷尾牛肉面”，标了“示范店铺”“示范价格”，不对应任何真实店铺），音效和配乐来自用户本机的库，都不随包分发。要重跑示范，把素材按 `index.html` 里的文件名放进 `assets/`（`video/v2_noodle.mp4`、`video/v1_alley.mp4`、`img/noodle_freeze.jpg`、`img/interior.jpg`、`img/sides.jpg`、`img/dessert.jpg`、`img/storefront.jpg`、`img/bowl.jpg`、`bgm.mp3`、`sfx/*.wav`）。本机做示范时用的画面留在 `local/风格示范/cn-vlog/assets/`（不进仓库）。

**成片位置**：示范 MP4（27.8 MB，含音效和配乐）放在本机 `local/风格示范/cn-vlog/cn-vlog-demo.mp4`，不进仓库——里面的音效来自本机音效库，授权不明，不随项目分发。仓库里只放无声的接触表 `demo/contact_24.jpg` 和三套配色对比 `demo/palettes.jpg`（每行一套：tomato / matcha / soda；每列：定格照片、定位标签、菜单小票、结尾）。
