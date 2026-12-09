# cn-knowledge · 知识科普口播默认风格包

给抖音、视频号、小红书的**竖屏知识科普口播**用的原创默认风格：讲概念、原理、历史、数据，真人出镜或配音都行。片子没有频道风格包时，知识讲解片型默认用它（优先级见 `docs/片型/README.md`）。

状态：**0.1.0**。在 HyperFrames 0.9.7 上做过一条 20.6 秒示范，check 0 错误、渲染和成片检查通过；没在剪辑台里手动改过，没做过长片，用户还没审过。

## 长什么样

“课堂笔记”：方格笔记纸当讲台，宋体写题目和数字，楷体当手写批注；重点靠**红笔圈画、荧光笔刷、编号书签、印章**标出来；卡片和照片像贴在笔记上的纸（软阴影 + 胶带）。讲原理时画一张会“长”的图解（示范里是保温杯剖面），后面每讲一层就在同一张图上加箭头、打叉，全片围着它转。

和 cn-promo（贴纸综艺）的区别：不用高饱和纯色底、粗黑描边、硬投影、弹跳砸字；画面每 1.5–3 秒变一次（带货是 0.7–1.5 秒）；动作是“写出来、画出来、贴上来、滚出来”；转场 5 种全是纸笔动作（推进细节、换一页、圈出来、荧光笔擦除、笔记上滚）。

示范：接触表 `integration/hyperframes/demo/contact_24.jpg`，三套配色对比 `integration/hyperframes/demo/palettes.jpg`。带声音的示范 MP4 只在本机（见 `integration/hyperframes/INTEGRATION.md` 末尾）。

## 适合 / 不适合

- 适合：生活科学、冷知识、历史、原理拆解、数据解读，真人口播或纯配音，15–90 秒竖屏。
- 不适合：带货（用 cn-promo）、新闻快讯、情绪向故事片、横屏片（尺寸写死 1080×1920）。

## 里面有什么

| 位置 | 内容 |
|---|---|
| `SKILL.md` | 给制作员（AI 助手）的用法和顺序 |
| `DESIGN.md` | 三套配色、字体、安全区、字幕和标注规范、组件外观 |
| `MOTION.md` | 节奏、入场出场、5 种转场、镜头运动、音效分类、自查 |
| `elements/` | `cn-knowledge.css`、`cn-knowledge.js`（主字幕、标题卡、手绘标注、编号要点条、数据卡、对比卡、资料照片/画中画、提示章、便利贴、结尾、镜头运动、5 种转场）+ 字体；参数见 `elements/README.md` |
| `integration/hyperframes/` | 接入说明、示范场景代码、接触表、配色对比图 |
| `motion-package.json` | 文件清单和哈希（Motion Package v0.2） |

## 怎么接进工程

见 `integration/hyperframes/INTEGRATION.md`：复制 `elements/` 到工程 `assets/cn-knowledge/`，再从 cn-promo 复制思源黑体 Heavy，`index.html` 加载 css/js、声明字体、选配色，照示范场景分层。

## 检查包

```sh
node tools/motion-package/cli.mjs check styles/cn-knowledge
```

改过文件后先 `lock` 再 `check`。

## 许可

本包原创部分（文档、css、js、示范代码）按 Apache-2.0 授权（见 `LICENSE`）；字体各自按 SIL OFL 1.1，许可文本在 `elements/fonts/`。
