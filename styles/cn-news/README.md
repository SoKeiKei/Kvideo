# cn-news · 热点资讯解读默认风格包

给抖音、视频号、小红书的**竖屏热点解读口播**用的原创默认风格：新闻热点、财经、科技、社会事件、政策解读。片子没有频道风格包时，热点解读片型默认用它（优先级见 `docs/片型/README.md`）。

状态：**0.1.0**。在 HyperFrames 0.9.7 上做过一条约 20 秒示范，check 连跑三次 0 错误、渲染和成片检查通过；没在剪辑台里手动改过，没做过长片，用户还没审过。

## 长什么样

“夜间编辑部”：深墨底 + 细网格，一个快讯红 + 一个荧光黄（只给高亮）+ 黑白；方角、细线、不描粗边。顶部常驻频道条（今日热点标签、逐秒走的时钟、滚动快讯），标题停靠在下面，内容在底下换；主播说话时卡片镜头下半屏挂主播小窗；**头不裁、脸不压**（名条、字幕跟着下巴放到胸口）；“揭开”靠一块红色色块盖住再抽走，不靠弹跳。

和 cn-promo（贴纸综艺）的区别：cn-promo 是圆角贴纸、粗黑描边、硬投影、斜体花字、回弹砸入、高饱和满底；cn-news 是方角、无描边卡片、等宽窄体数字、快进准停不回弹、深色底留出层次，“热闹”靠信息在动（数字跑、柱子长、荧光笔扫、快讯滚），不靠颜色和弹跳。

示范：接触表 `integration/hyperframes/demo/contact_24.jpg`，三套配色对比 `integration/hyperframes/demo/palettes.jpg`。带声音的示范 MP4 只在本机（见 `integration/hyperframes/INTEGRATION.md` 末尾）。

## 适合 / 不适合

- 适合：热点、财经、科技、社会事件、政策的口播解读，真人或 AI 主播出镜、或纯配音 + 素材，15–90 秒竖屏。
- 不适合：带货（用 cn-promo）、品牌形象片、横屏片（尺寸写死 1080×1920）、纯娱乐搞笑段子。

## 里面有什么

| 位置 | 内容 |
|---|---|
| `SKILL.md` | 给制作员（AI 助手）的用法和顺序 |
| `DESIGN.md` | 三套配色、字体、安全区、主字幕规范、组件外观、真实性标注 |
| `MOTION.md` | 节奏、入场出场、转场清单、镜头运动、音效分类、自查 |
| `elements/` | `cn-news.css`、`cn-news.js`（主字幕、频道条、热点标题、大数字、画面窗、来源引用卡、数据对比条+折线、时间线、名条、观点卡、结尾、编辑部底、镜头运动、7 种转场）+ 字体；参数见 `elements/README.md` |
| `integration/hyperframes/` | 接入说明、示范场景代码、接触表、配色对比图 |
| `motion-package.json` | 文件清单和哈希（Motion Package v0.2） |

## 怎么接进工程

见 `integration/hyperframes/INTEGRATION.md`：复制 `elements/` 到工程 `assets/cn-news/`，**再把 cn-promo 的思源黑体 Heavy 复制进去**（两个包共用，本包不重复带），在 `index.html` 里加载 css/js、声明字体、选配色，照示范场景分层。

## 检查包

```sh
node tools/motion-package/cli.mjs check styles/cn-news
```

改过文件后先 `lock` 再 `check`。

## 许可

本包原创部分（文档、css、js、示范代码）按 Apache-2.0 授权（见 `LICENSE`）；字体各自按 SIL OFL 1.1，许可文本在 `elements/fonts/`。
