# 镜头配方

**是什么**：一个个**做好、调好、验过的完整镜头**，留出文字、图片、视频的空位。换上本片的内容就能用，节奏卡在拍上，首尾状态设计成能互相接。

和别的画面资源的区别（全表见 [docs/画面资源.md](../../docs/画面资源.md)）：风格包管“整条片长什么样”，零件是“一个现成效果”，模板是“一整条现成的片”，**配方是“一个现成的好镜头”**——比零件大、比模板小，可以像积木一样拼。

## 现有配方

| id | 用途 | 开头 → 结尾 |
|---|---|---|
| [type-beat](type-beat/README.md) | 大字卡点：开场钩子、段落标题、一问一答 | 底色满屏 → 最后一句静止 |
| [ui-push](ui-push/README.md) | 真实界面推近：产品在哪、成果从哪出来 | 界面落定 → 成片在正中顶满高 |
| [reel-wall](reel-wall/README.md) | 成片墙：一排真实成片流过 + 逐拍快切 | 成片在正中顶满高 → 某条成片 |
| [end-card](end-card/README.md) | 落版：品牌标 + 口号 | 底色 → 静止 2 秒左右 |
| [big-number](big-number/README.md) | 卖点大数字：产能、年头、销量（竖横屏） | 背景满屏 → 数字落定、说明 |
| [product-points](product-points/README.md) | 产品卖点标注：材质、做工、结构（竖横屏） | 产品照满屏 → 全景带所有标注 |
| [compare](compare/README.md) | 前后对比：以前/现在、外面/里面（竖横屏） | 左边满屏 → 右边满屏 + 结论 |
| [contact-card](contact-card/README.md) | 带电话的落版：小商家、工厂、门店（竖横屏） | 底色或虚化背景 → 静止 2 秒左右 |
| [chat-live](chat-live/README.md) | 会动的 AI 助手对话界面（软件类宣传片） | 窗口落定 → 成片在正中满高（可选） |
| [editor-live](editor-live/README.md) | 会动的剪辑台（软件类、幕后段） | 贴着时间线 → 成片在正中满高（可选） |
| [name-tag](name-tag/README.md) | 人名条：口播、采访里交代“谁、干什么的”（简洁款，竖横屏，可透明叠加） | 干净画面 → 干净画面 |
| [steps](steps/README.md) | 步骤清单：教程、“三个方法”（简洁款，竖横屏） | 背景满屏 → 整张清单列全 |
| [map-pin](map-pin/README.md) | 地点标注：路线 + 推近 + 定位针 + 信息卡（竖横屏） | 地图全景 → 推近的地图 + 卡片 |

### 口播包装（抖音风，叠在真人口播上）

从抖音口播剪辑拆出来的做法，经验和“哪种内容配哪套”见 [docs/片型/口播包装.md](../../docs/片型/口播包装.md)。都是透明层，叠在口播主轨上面，原声留在主轨。

| id | 用途 | 要抠像 | 开头 → 结尾 |
|---|---|---|---|
| [huazi](huazi/README.md) | 花字：关键词立体金 / 立体黄 / 粉白宋体 | 不要 | 干净画面 → 干净画面 |
| [poster-hook](poster-hook/README.md) | 海报式开场：暗底光柱 + 人后英文 + 人前金字标题 | 要 | 原画面 → 闪光切回原画面 |
| [sticker-card](sticker-card/README.md) | 人缩角落（白边）+ 手账卡片列几条 | 要 | 原画面 → 原画面 |
| [behind](behind/README.md) | 字在人后：大字压在人身后，有纵深 | 要 | 原画面 → 原画面 |
| [callout](callout/README.md) | 产品标注：圆点 + 线 + 标签，指着产品部位讲卖点 | 不要 | 原画面 → 原画面 |
| [scan-swap](scan-swap/README.md) | 光柱扫屏换字：前后两层意思原地换词 | 不要 | 原画面 → 原画面 |
| [side-tags](side-tags/README.md) | 左右竖牌：两个并列短词翻牌出现在脸两边 | 不要 | 原画面 → 原画面 |
| [arc-title](arc-title/README.md) | 头顶弧形字：宣言、口号、小标题 | 不要 | 原画面 → 原画面 |
| [pip-card](pip-card/README.md) | 虚化口播 + 圆角画中画卡片 + 撕裂字 | 不要 | 原画面 → 原画面 |
| [price-tag](price-tag/README.md) | 价格卡：数字滚动、划原价、盖章、下单条 | 不要 | 原画面 → 原画面 |

**抠像**：poster-hook、sticker-card、behind 要一份“只有人、背景透明”的口播视频。用引擎自带的抠像（第一次会下载约 170MB 的人像模型，下载地址在 GitHub，网络不通要开代理）：

```bash
python3 $KV/tools/kv.py hf <集目录> remove-background <集目录>/project/assets/video/talk1.mp4 -o <集目录>/project/assets/video/talk1-cut.webm   # 路径写完整的
```

一段口播素材抠一次，所有镜头共用（50 秒素材在 M 系列 Mac 上约 2–3 分钟）。抠像模型只认人：**人手里拿着的产品会被抠成半透明**，拿着产品的镜头别用要抠像的配方。`--set cutStart=` 填“这一镜开始时抠像视频该播到第几秒”：`这一镜开始秒 − 口播片段开始秒 + 口播片段入点`。算对了人和下面的原片完全重合，看不出接缝；算错了会看到两个人（重影），先查这个数。

底座 **动作库** 在 [_lib](_lib/README.md)：所有配方都能和它一起用。**没有配方能用的段落，用 `recipe.py scene` 生成起手镜头再改**（样子见 `_lib/起手镜头.jpg`），不从白纸写。

每个配方目录里：`<id>.html`（配方本身）、`README.md`（什么时候用、素材要求、接法、为什么好看）、`preview.jpg`（样片接触表，**先看这张图，知道做出来应该是什么水平**）。

四个配方拼成的一条 21.5 秒样片：[样片/index.html](样片/index.html)（里面写了生成每一镜的命令、怎么接、素材怎么准备）。

## 怎么用

```bash
python3 $KV/tools/recipe.py list                 # 有哪些
python3 $KV/tools/recipe.py show reel-wall       # 变量和默认值
python3 $KV/tools/recipe.py ui-check <界面截图>   # 截图能不能用、推近到哪（界面以美观为准）
python3 $KV/tools/recipe.py scene <工程目录> --as factory --media assets/video/line.mp4 --duration 4 --bpm 120   # 没有配方能用时：起手镜头
python3 $KV/tools/recipe.py add ui-push <工程目录或临时开发目录> --as ui-chat \
    --set ui=assets/images/chat.png --set focus=420,160,820,460 --set pushAt=4 --set "title=先想清楚/再动手" \
    --start 3.9 --duration 4.8
```

`add` 按 `--set` 把变量**写死**进一份新文件 `compositions/<--as 的名字>.html`（内部元素名自动加前缀），补齐字体（`assets/fonts/kv-heavy.woff2`、`kv-bold.woff2`）和 `assets/gsap.min.js`，检查用到的素材在不在，然后打印要贴进 `index.html` 的那一行（不用再写 `data-variable-values`）。之后：

1. **每一镜 add 一次，起一个名字**（`--as hook`、`--as ui-chat`、`--as ui-studio`、`--as wall`、`--as end`）；同一个配方用两次就 add 两次、起两个名字。要改参数：改 `--set`，加 `--force` 重新生成，不要手改生成的文件。
2. 宿主的 `data-start` 放在配乐的**小节头**上，`--set bpm=<配乐 BPM>`，配方里的动作就自动落在拍上。
3. 相邻两个配方：上一个的结尾状态要等于下一个的开头状态（见各 README 的“接法”），否则就在拍上硬切。
4. 渲草稿后对照 `preview.jpg` 看帧：**明显不如样片，就是素材或参数有问题**（字太多、视频太亮、片子太短），先改这些，不要去改配方的动作。
5. 跑草稿体检：`python3 $KV/tools/check_draft.py <集目录>`，有 ✗ 先改。

## 规矩

- **有配方能用的段落，先用配方。** 自己从零设计的镜头，招牌段要和配方样片并排给用户看，用户认为更好才继续用。
- 配方的动作、时长、缓动是调过的，**只改内容和颜色**。觉得哪里不对，先记下来告诉用户，不在单条片里改坏配方。
- 一个配方的 README 写着“不适合”的情况，就别硬用。
- 素材必须真实、画面以美观为准：界面用真截图，截图难看就重截好看的状态或照真界面重画（功能文字不编）；成片墙用真成片；品牌标用品牌原文件。

## 已知限制

- huazi、poster-hook、sticker-card、behind 在竖屏 1080×1920 的 AI 真人口播示意素材上做了整段样片；callout、scan-swap、side-tags、arc-title、pip-card、price-tag 在一条 49 秒的真人带货口播（720×1280 放大到 1080×1920）上做了整段样片。这 6 个的预览图用的是第三方真人素材，暂不随仓库发布，README 里写着“预览图待补”。横屏都只算了版式。
- name-tag、steps、map-pin 在竖屏 1080×1920 下做了样片，横屏看过帧；样片画面是 AI 生成的示意素材，不是真人口播。name-tag 不填视频时是透明层，叠在口播轨上面用（口播声音留在主轨）。
- big-number、product-points、compare、contact-card 在竖屏 1080×1920 下验证过（保温杯厂示例片，30 秒），横屏按比例算、没实测；其余配方只在横屏验证过。`add` 会按工程画幅改配方的宽高，但横屏配方装进竖屏工程版式不一定好看，先渲草稿看帧。
- 字体默认用思源黑体 Heavy/Bold，口播包装配方按需多带几个（`kv-serif` 宋体、`kv-cute` 黄油体、`kv-en` 英文），用到才复制。**要换字体**：全片用 `python3 tools/fonts.py use <集目录> 标题=<字体id> …`，单个镜头在 `add` 后面加 `--font 标题=<字体id>`；字体清单、角色和搭配见 [字体](../../docs/字体.md)。
