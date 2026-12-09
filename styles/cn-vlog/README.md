# cn-vlog · 探店种草 / 生活 Vlog 默认风格包

给抖音、视频号、小红书的**竖屏探店、美食、好去处、生活记录**用的原创默认风格。片子没有频道风格包时，探店种草片型默认用它（优先级见 `docs/片型/README.md`）。

状态：**0.1.0**。在 HyperFrames 0.9.7 上做过一条约 17 秒无口播示范，check 0 错误、渲染和成片检查通过；没在剪辑台里手动改过，没做过长片和真人口播，用户还没审过。

## 长什么样

“手账日记”：实拍铺满画面，上面贴的是纸——拍立得、横格小票、标签纸、和纸胶带、墨章，配手写字和手绘线。暖、亮、有烟火气。招牌镜头是**“咔嚓”一声把最馋的那一口定格成拍立得**，落在格子手账页上，再贴胶带、写一句、点星、盖“必点”章。

和 cn-promo（贴纸综艺）是同一系列的两个产品：结构、写法、函数签名一样；视觉相反——这里没有粗黑描边、硬投影、条纹舞台和砸字，改用纸白软影、手写体、荧光笔和轻回弹。

示范：接触表 `integration/hyperframes/demo/contact_24.jpg`，三套配色对比 `integration/hyperframes/demo/palettes.jpg`。带声音的示范 MP4 只在本机（见 `integration/hyperframes/INTEGRATION.md` 末尾）。

## 适合 / 不适合

- 适合：探店、美食测评、咖啡甜品、市集、好去处、旅行和日常记录，15–90 秒竖屏；有没有口播都行。
- 不适合：带货硬广（用 cn-promo）、知识讲解、新闻解读、横屏片（尺寸写死 1080×1920）。

## 里面有什么

| 位置 | 内容 |
|---|---|
| `SKILL.md` | 给制作员（AI 助手）的用法和顺序 |
| `DESIGN.md` | 三套配色、字体、安全区、主字幕和批注规范、组件外观 |
| `MOTION.md` | 节奏、入场出场、转场清单、镜头运动、音效分类、自查 |
| `elements/` | `cn-vlog.css`、`cn-vlog.js`（主字幕、手写标题、定位标签、路线小条、菜单小票、墨章、评分星、手写批注、拍立得、定格成拍立得、结尾收藏、镜头运动、6 种转场）+ 字体；参数见 `elements/README.md` |
| `integration/hyperframes/` | 接入说明、示范场景代码、接触表、配色对比图 |
| `motion-package.json` | 文件清单和哈希（Motion Package v0.2） |

## 怎么接进工程

见 `integration/hyperframes/INTEGRATION.md`：复制 `elements/` 到工程 `assets/cn-vlog/`，在 `index.html` 里加载 css/js、声明字体、选配色，照示范场景分层。

## 检查包

```sh
node tools/motion-package/cli.mjs check styles/cn-vlog
```

改过文件后先 `lock` 再 `check`。

## 许可

本包原创部分（文档、css、js、示范代码）按 Apache-2.0 授权（见 `LICENSE`）；字体各自按 SIL OFL 1.1，许可文本在 `elements/fonts/`。
