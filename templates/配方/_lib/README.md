# 动作库 kv-motion（底座）

**和风格无关，只管“怎么动”**：缓动、时长、错峰、镜头、转场这些调好的手法做成现成调用，颜色字体由风格包或配方决定。弱模型照着调，动起来就合格；强模型可以不用，直接写 GSAP——不管哪种写法，交片前都要过草稿体检（`tools/check_draft.py`）。

样子：`preview.jpg`（竖屏门店宣传片示例，16 秒，全部用这个库写的）；代码：[样片/shop.html](样片/shop.html)。

## 装

```bash
python3 $KV/tools/recipe.py setup <工程目录>     # 放好 assets/kv-motion.js、字体、GSAP，并在 index.html 里接上
```

装任何配方时也会自动放好。

## 起手镜头（自己写镜头从这里开始）

```bash
python3 $KV/tools/recipe.py scene <工程目录> --as <这一镜的名字> --media assets/video/xx.mp4 --duration 4 --bpm 120
```

生成 `compositions/<名字>.html`：画幅按工程（竖屏就是竖屏版式），背景整段慢推，小标题、主标题、说明按拍用三种不同的方式进来，关键词刷荧光笔，最后 `M.done`。样子见 `起手镜头.jpg`。在这个文件上改字、改位置、换动作，比从白纸写稳；文件里注释写了数字滚动、标注、转场怎么加。

## 用

在场景脚本里：

```js
const tl = gsap.timeline({ paused: true });
const M = KV.motion(tl, { bpm: 120, root: '[data-composition-id="shop"]' });   // bpm 填配乐的；root 是场景根元素
const B = M.beat;                                                              // B(4) = 第 4 拍的秒数
M.enter(M.chars('#title', { mask: true }), B(2), 'rise');                     // 店名逐字从下升起
M.cross('#sceneA', '#sceneB', B(8), 'iris', { at: [540, 720] });              // 从一点圆形展开到下一层
M.done('shop');                                                                // 最后一行：注册时间线
```

## 有哪些

| 调用 | 做什么 | 要点 |
|---|---|---|
| `M.beat(n)` / `M.bar(n)` / `M.snap(t)` / `M.hit(t)` | 第 n 拍 / 第 n 小节的秒数；吸到最近的拍；“落在拍上”要提前 1–2 帧起步 | 场景起点放在小节头上 |
| `M.hold(文字, 是否最后一句)` | 这句话至少要停多久 | 0.5 秒 + 每词 0.3 秒，最后一句 ≥ 2 秒 |
| `M.enter(元素, t, 方式)` | 入场。方式：`settle` 稍大落定、`rise` 从下升起（配 `M.chars(..., {mask:true})`）、`blur` 模糊显现、`slam` 压下、`wipe` 划出、`pop` 弹出、`slide` 上移淡入、`fade` | 起始状态自动设好；多个元素自动错峰；**一条片里换着用** |
| `M.exit(元素, t, 方式)` | 出场：`blur` `fly` `drop` `wipe` `fade` `scale` | 比入场短 |
| `M.show(元素, t0, t1)` | 只在这段时间可见（无动画） | |
| `M.chars(元素)` / `M.words(元素)` | 拆成一个个字 / 词，返回可以做动画的元素 | |
| `M.type(元素, t, {cps})` | 打字效果，返回打完的时刻 | |
| `M.count(元素, t, 时长, 从, 到, {decimals, prefix, suffix})` | 数字滚动 | 1.2–1.6 秒最好，落在拍上 |
| `M.marker(元素, t, {color})` | 荧光笔刷一道 | 颜色默认取 `--kv-accent` |
| `M.camera(层)` → `cam.frame(t, [x,y,w,h])` / `cam.to(t, {x,y,scale})` / `cam.punch(t, 状态)` / `cam.wide(t)` | 镜头：推近到区域填满画面（两头缓 0.75 秒）、移到某状态、拍点上猛推、拉回全景 | 界面、产品、文档要推近到字看得清 |
| `M.drift(层, t, 时长, {x, y, scale})` | 慢漂：背景或整层慢慢推 3–10% | 让画面“一直在走”，别用在 camera 同一层 |
| `M.kenburns(元素, t, 时长, 从, 到)` | 照片、视频推拉，两头缓 | |
| `M.cross(A层, B层, t, 方式, {at, dir})` | 两层之间转场：`iris` 圆形展开、`wipe` 划过、`zoom` 扎进去、`whip` 甩、`settle` 稍大盖上、`dip` 压暗硬切、`cut` 硬切 | 叠着过渡，中间不出空帧；全片 3–5 种换着用 |
| `M.callout(容器, t, {at, to, label})` | 标注：点 + 引线 + 名签，放在和被标的东西同一层，推拉时一起走 | 颜色字体取 `--kv-accent`、`--kv-ink`、`--kv-paper`、`--kv-font` |
| `M.done(id)` | 走一遍首尾让起始状态生效，并注册时间线 | 每个场景最后一行 |

## 规矩（已经做在库里）

- 起始状态先设好、动画 `immediateRender:false`：后出场的东西不会在第一帧露出来，在剪辑台里往回跳也不会。
- 缓动按角色：到达用长尾（`expo.out`），镜头两头缓（`power3.inOut`），离开加速（`power3.in`）；只有慢漂是匀速，并标了 `data:'constant'`。
- 多个元素自动错峰：字 1–2 帧、条目 0.06 秒。

## 库管不到的（要自己注意，体检会提醒）

- 画面里每隔几秒要有新东西或镜头在走；落定后长时间不动会被体检拦下——加 `M.drift` 或下一个动作。
- 字要停够读完的时间（`M.hold`）；一屏字别太多。
- 风格：配色、字体、版式是风格包和配方的事，库不管。
