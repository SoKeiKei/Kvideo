# cn-promo · 带货营销口播默认风格包

给抖音、视频号、小红书的**竖屏带货 / 产品介绍 / 门店推广口播**用的原创默认风格。片子没有频道风格包时，营销口播片型默认用它（优先级见 `docs/片型/README.md`）。

状态：**0.1.0**。在 HyperFrames 0.9.7 上做过一条 15 秒示范，check 0 错误、渲染和成片检查通过；没在剪辑台里手动改过，没做过长片，用户还没审过。

## 长什么样

“贴纸综艺”：一个高饱和主色 + 一个亮强调色 + 黑白；所有字和卡片都是粗黑描边 + 硬投影，像贴纸；人物抠出来站在会动的条纹/放射线舞台上，身后有空心大字；字幕关键词是歪着盖章的色块；卖点是“画框里在播的产品 + 砸下来的大字 + 爆炸形角标”。

和“高级品牌片”的区别：不用米色、低饱和、衬线、细字、大留白、慢推空镜；画面每 0.7–1.5 秒变一次；转场 6 种按内容选；音效按 9 类配、同一文件不超过 2–3 次；结尾 1.5 秒内收在一个还在动的提问上，没有静止品牌卡。

示范：接触表 `integration/hyperframes/demo/contact_24.jpg`，三套配色对比 `integration/hyperframes/demo/palettes.jpg`。带声音的示范 MP4 只在本机（见 `integration/hyperframes/INTEGRATION.md` 末尾）。

## 适合 / 不适合

- 适合：真人或 AI 人物出镜口播、产品演示、测评、门店推广，15–60 秒竖屏。
- 不适合：知识科普、新闻解读、品牌形象片、横屏片（尺寸写死 1080×1920）。

## 里面有什么

| 位置 | 内容 |
|---|---|
| `SKILL.md` | 给制作员（AI 助手）的用法和顺序 |
| `DESIGN.md` | 三套配色、字体、安全区、主字幕和花字规范、组件外观 |
| `MOTION.md` | 节奏、入场出场、转场清单、镜头运动、音效分类、自查 |
| `elements/` | `cn-promo.css`、`cn-promo.js`（主字幕、花字、贴纸/印章/叉号、标题条、卖点砸卡、价格牌、结尾提问、舞台底、镜头运动、7 种转场）+ 字体；参数见 `elements/README.md` |
| `integration/hyperframes/` | 接入说明、示范场景代码、抠像补全脚本 `tools/rematte.py`、接触表 |
| `motion-package.json` | 文件清单和哈希（Motion Package v0.2） |

## 怎么接进工程

见 `integration/hyperframes/INTEGRATION.md`：复制 `elements/` 到工程 `assets/cn-promo/`，在 `index.html` 里加载 css/js、声明字体、选配色，照示范场景分层。

## 检查包

```sh
node tools/motion-package/cli.mjs check styles/cn-promo
```

改过文件后先 `lock` 再 `check`。

## 许可

本包原创部分（文档、css、js、示范代码）按 Apache-2.0 授权（见 `LICENSE`）；字体各自按 SIL OFL 1.1，许可文本在 `elements/fonts/`。
