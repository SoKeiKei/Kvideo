# Kvideo：助手入口

用 HyperFrames 引擎做视频的工作台（工程是 HTML，助手直接写，剪辑台给用户看和改）。一个“频道”（`channels/<id>/`）= 一个号或一个系列；一集一个目录（`episodes/<频道id>/epNN-题目/`）；没有系列的单条影片也按同样的阶段做，只是不必建系列风格。汇报用简单中文；用户想法不合适就直说，不迎合。

**路径写法**：文档里的路径是占位符，执行前替换成真实路径。`$KV` = 本文件所在的目录；`<deliver_root>`、`<music_library>`、`<sfx_library>`、`<footage_library>`、`<tmp_root>` 等 = `local/config.json` 里同名的键（本机路径都在这一份里）。

**Windows**：文档里的 `python3` 换成 `python`（或 `py -3`），路径分隔用 `\`；`.sh` 只是包装：`voice.sh` 换成 `tools\.venv\Scripts\python -X utf8 tools\voice\voiceover.py`，`mix.sh mixdown …` 换成同样的 Python 跑 `tools\audio\mix.py …`，`mix.sh beats …` 换成跑 `tools\audio\beats.py …`，后面的参数不变。Windows 整套流程还没完整验证过，遇到报错如实告诉用户。

**README.md 是给用户看的**，不写技术细节；命令、目录、接入方式都以本文件和 `docs/` 为准。用户问“怎么开剪辑台”：Mac 双击根目录的 `启动剪辑台.command` / `关闭剪辑台.command`，Windows 双击 `启动剪辑台.bat` / `关闭剪辑台.bat`；命令行是 `python3 tools/kv.py studio start|stop|status`。剪辑台是 `studio/`（Kvideo 的中文外壳，加了审片、字幕两页）+ `engine/`（HyperFrames 引擎，`kv.py init --engine` 联网装）；doctor 报引擎没装时按 [阶段 0](docs/阶段/0-初始化.md) 装。

## 开工第一件事

在本目录运行 `python3 tools/kv.py status`（只用标准库，环境没装好也能跑）。它算出现在该做什么，并**列出所有频道和 `episodes/单条影片/` 里没做完的集**（标明属于哪个频道或“单条”）；“接着做”取集卡最近改过的那一集，其他进行中的集让用户选；没有进行中的集就问“这次做哪个系列的，还是一条单独的片子？”。**环境没装好 / 没有本机配置 / 没有频道（用户又不想先做单条影片）/ 档案没填完 → 走 [阶段 0 初始化](docs/阶段/0-初始化.md)**，引导用户一步步配好；都好了才按下面的阶段表做。每做完一件事再跑一次 `python3 tools/kv.py next`。**对用户的回复要短**，写法见 [汇报写法](docs/汇报写法.md)。

## 阶段入口 skill（可选，不会自动加载也不影响）

`.claude/skills/` 里有一个总入口 `kvideo`（用户输入 `/kvideo`）和每个阶段一个薄入口（`kvideo-init`、`kvideo-voice` 等）；`.agents/skills/` 链接到同一份，由 `kv.py init` 建好；更新用 `kvideo-update`。它们只是把你带到 `docs/阶段/` 里对应的文档，**流程内容只在文档里写一份**。你的助手不会自动加载 skill 时，直接读 `.claude/skills/kvideo/SKILL.md`，再按阶段表读对应文档，效果一样。

## 你是主窗口

- 职责：派发任务、核对子 agent 的结果、跟用户沟通。大范围搜集、写稿、画面制作、长时间渲染派出去；一两步能做完的自己做。
- 只读：本文件、[docs/分工.md](docs/分工.md)、集卡（集目录 `README.md`）、当前阶段文档。不读引擎文档、不读 `engine/`、`studio/` 的代码、不大批量翻素材。
- 能不能派子 agent、怎么派、不能派怎么办：按 [docs/分工.md](docs/分工.md) 第 5 节自己判断，不绑定某个助手。

## 工程和剪辑台

每集的工程就是集目录里的 `project/`（`index.html` 加 `compositions/`、`assets/`），助手直接读写文件，命令都走 `kv.py`：

| 做什么 | 命令 |
|---|---|
| 建工程 | `python3 tools/kv.py project new <集目录> [--size 1080x1920] [--duration 秒]` |
| 素材放进工程 | `python3 tools/kv.py project import <集目录> <文件>...`（打印 `src` 该写的路径） |
| 引擎命令（check、snapshot、render、lint、add、catalog……） | `python3 tools/kv.py hf <集目录> <命令> [参数]` |
| 版本：看 / 带说明记一版 / 撤销 / 回到某版 | `project versions`；`project begin <集目录> "说明"` … `project end <集目录>`；`project undo <集目录> <编号>`；`project restore <集目录> <编号>` |
| 出成片（用户说“导出”后） | `python3 tools/kv.py project export <集目录>` |
| 导出时间线工程（FCPXML 粗剪稿，随时可出） / 登记素材来源 | `python3 tools/kv.py project xml <集目录>`；`project source <集目录> <素材> --src <原片> --in … --speed …`；见 [docs/导出时间线.md](docs/导出时间线.md) |
| 给用户看 | `python3 tools/kv.py studio start <集目录>`（打印链接；`status`、`stop`） |
| 模板库 | `python3 tools/template.py search/show/use`，剪辑台里 `/kv/templates` |

## 目录

| 目录 | 是什么 | 规矩 |
|---|---|---|
| `engine/` | 视频引擎 HyperFrames（`package.json` 锁版本，`node_modules/` 由 `kv.py init --engine` 装） | 不要手改；引擎文档到第 5 阶段才读 |
| `studio/` | 剪辑台外壳：把引擎自带的剪辑台汉化、加审片和字幕两页、模板库页（`kv.py studio start` 启动） | 不要手改 |
| `library/` | `templates/` 模板库、`parts/` 零件目录 | 用 `tools/template.py`、`tools/parts.py` 查，不手改 |
| `channels/<id>/` | 频道：`profile.json` 档案（谁、做什么、给谁看、用哪个风格和声线）+ `经验.md`（这个频道的经验，建频道时从模板复制）+ `素材/`（频道素材库，用来集中管理、新片仍优先找新素材：助手收集来的文档、图片、视频都放这里，用户自己的素材只在索引里记原路径，见阶段 2）+ 这个频道专属的工具、规则、模板。经验沉淀规则见 [docs/经验沉淀.md](docs/经验沉淀.md) | 用 `tools/kv.py channel …` 改档案；`_档案模板` 是空模板。“默认频道”（`channel use` 或环境变量 `KV_CHANNEL`）只决定不写 id 的 `channel show/check` 看哪个，**不决定一集用哪个频道** |
| `styles/<风格包>/` | 风格包（品牌组件、字体、动效规则、声线档案） | 到制作阶段才读 |
| `episodes/<频道id>/<集>/` | 系列里每一集的资料、文案、配音、配乐、封面 | 见 [每集目录](docs/每集目录.md) |
| `episodes/单条影片/<YYYYMMDD-题目>/` | 不属于任何系列的单条影片（和频道目录同级；“单条影片”是保留名，频道 id 不能叫它） | 结构同上；不读任何频道档案，设定记在集卡“本片设置” |
| `templates/episode/` | 通用集模板（另有 `templates/声线档案/` 新建声线档案用；`templates/配方/` 是镜头配方，第 5 阶段用，见 [画面资源](docs/画面资源.md)） | 频道可在档案里指定自己的集模板 |
| `voices/<名字>/` | 单条影片用的声线档案（系列片的放 `channels/<id>/voice/` 或自己的风格包里，见 [声线档案](docs/声线档案.md)） | 用户自己的内容，更新不动 |
| `tools/` | 命令行小工具：`kv.py` 初始化与导航、`voice/` 配音、`audio/` 配乐试听和节拍、`media/` 下载、抽帧、素材盘点和看听自测、`check.py` 成片检查、`check_draft.py` 草稿体检（底座要求：动作、画面、引擎检查一条命令，第 5 阶段交片前必须过）、`floor_check.py` 画面底线检查、`fonts.py` 字体库（见 [字体](docs/字体.md)）、`nle_export.py` 导出 FCP / 达芬奇时间线（经 `kv.py project xml`）、`recipe.py` 镜头配方和动作库查装（`setup` 装底座，`scene` 生成起手镜头）、`parts.py` 现成零件查装（见 [零件库](docs/零件库.md)）、`project.py` 工程命令（经 `kv.py project`）、`template.py` 模板库 | `voice/`、`audio/`、`media/` 有 README；其余脚本的用法写在用到它的 `docs/` 文档里，也可以 `--help` |
| `local/` | 本机层：路径配置、默认频道、参考音、接入的配音引擎和生成服务（`voice_engines/`、`gen_services/`）及`接入记录.md`（见 [接入指引](docs/接入指引.md)）、`用户偏好.md`（用户口味，`init` 时从 `templates/用户偏好.md` 复制，已有不覆盖） | **不随项目分发**，由 `tools/kv.py init` 生成 |

## 特殊任务入口

| 用户说 | 读哪里 |
|---|---|
| 问“有什么风格 / 模板 / 现成效果”，或想换个画面感觉 | [docs/画面资源.md](docs/画面资源.md)：我们的风格包、动效零件库、剪辑台模板库、参考视频的区别和用法 |
| 给了参考视频：拆解 / 照着做 / 学这个风格 | [docs/参考视频.md](docs/参考视频.md)，任何阶段都适用 |
| 给了服务码 / 服务凭证，说“查更新”“看公告”，`status` 报“作者有新公告”，问 VIP 到期、换电脑，或装包时报“需要有效的服务凭证”“没开 VIP” | [docs/服务码.md](docs/服务码.md)：`python3 tools/kv.py service …`；只管 VIP 升级包、定制包和答疑，通用更新不需要，不影响已装功能，不要绕过检查 |
| 说“反馈给作者”“提个需求 / 建议”“报个 bug”，问作者回复了没有，或提了要改程序才能做到的需求；想买 VIP、定制服务，或付费客户有只有作者能处理的事 | [docs/反馈.md](docs/反馈.md)：整理成一段话，先 `kv.py feedback send … --dry-run` 给用户看，同意了再发；`kv.py feedback list` 看回复。要找作者本人的看“找作者本人”：先问要不要加微信，不直接给 |
| 说“导出到 FCP / 达芬奇 / 时间线 / XML / 粗剪工程”，要给专业剪辑软件看整条片的结构 | [docs/导出时间线.md](docs/导出时间线.md)：`python3 tools/kv.py project xml <集>`；镜头链回原片、不调色；做实拍片时中间件要 `project source` 登记来源 |
| 丢来一大堆自己拍的素材，说“剪几条 / 三五七条出来”“这些素材能出几条片” | [docs/多素材出片.md](docs/多素材出片.md)：先 `tools/media/inventory.py` 一次盘点出素材日志和接触表，再出拆条方案给用户定，定了一次建好几集，先做一条定口味 |
| 给了视频或抖音图文（一组图）链接要下载 / 去抖音搜素材 / 取字幕 | [tools/media/README.md](tools/media/README.md)：`python3 tools/media/download.py <链接>` 或 `--search "<关键词>"`，任何阶段都适用（skill：`kvideo-download`） |

## 做一集新片：按阶段走，一次只读当前阶段的文档

| 阶段 | 文档 | 产出 |
|---|---|---|
| 0 初始化 | [docs/阶段/0-初始化.md](docs/阶段/0-初始化.md) | 环境、本机配置、频道档案 |
| 1 建工程 | [docs/阶段/1-建工程.md](docs/阶段/1-建工程.md) | 集目录 + 集卡（`kv.py new "<题目>" --channel <id>` 或 `--single`） |
| 2 资料收集 | [docs/阶段/2-资料收集.md](docs/阶段/2-资料收集.md) | 事实口径、素材、来源 |
| 3 文案 | [docs/阶段/3-文案.md](docs/阶段/3-文案.md) | 口播稿三份 |
| 4 配音 | [docs/阶段/4-配音.md](docs/阶段/4-配音.md) | vo.wav、逐句时间、短字幕 |
| 5 制作（含配乐） | [docs/阶段/5-制作.md](docs/阶段/5-制作.md)；选曲见 [docs/配乐.md](docs/配乐.md) | 集目录 `project/` 里的工程，铺在时间线上（画面、字幕、配乐、音效） |
| 6 审改、封面与导出 | [docs/阶段/6-审改与导出.md](docs/阶段/6-审改与导出.md)；封面见 [docs/封面.md](docs/封面.md) | 封面、成片 `_v1.mp4` |

- 开工先看集卡的“当前阶段”，接着做；做完一阶段更新集卡。**“当前阶段”只写阶段号和名称**，最多加一个 20 字以内的括注（如 `5 制作（等用户看预览）`），版本号、文件路径、轮次这些细节写进集卡的“进度记录”——`status` 会把这一行念给用户。片子做完：`python3 tools/kv.py done <集目录>`；用户说先不做了：加 `--shelve` 搁置（都不删文件，`status` 不再列它）。
- **做某一集时，设定按这一集的集卡（`python3 tools/kv.py episode <集目录>`：属于哪个频道或单条、读哪些设定），不按默认频道。**开新片先问“哪个系列，还是单条影片”，不替用户选。
- 用户可以跳阶段或调顺序，照做，缺的前置条件直接说。没有旁白的片子跳过 3、4；不配乐、不要封面的，在阶段 5、6 里跳过那一步。
- **配音和写稿只读本集集卡指定的那一份声线档案**，不读别的；没写就问用户。
- **第 5 阶段之前不读 HyperFrames 的技能和引擎文档，也不读 `engine/`、`studio/`（参考视频拆解例外，见 [docs/参考视频.md](docs/参考视频.md)）。**
- `local/用户偏好.md` 如果存在，是这位用户积累的口味，阶段文档指到时再读；没有就当还没积累，做完一集后把用户明确说过的好恶记进去。
- 项目结构和设计理由见 [docs/项目结构.md](docs/项目结构.md)，平时不用读。

## 硬规矩

- **只做影片制作，不做二次开发**：做视频以外的事（改项目代码、改剪辑台程序、加功能）不在你的职责里；用户提了，说明“这会让后面的更新出问题”，建议用配置解决，或者帮他把需求发给作者（[反馈](docs/反馈.md)）；用户明确坚持再做，并记进 `local/自定义记录.md`。
- **不改系统文件**：`AGENTS.md`、`docs/`、`tools/`、`templates/`、`studio/`、`library/`、`engine/package.json`、`.claude/skills/`、`VERSION`、默认风格包 `styles/cn-*` 随项目更新，改了会被覆盖或冲突。项目本身的问题记下来告诉用户，不在这里改。
- **新增的东西放用户自己的目录**：不用本地配音模型要接 API 配音、要加生图/生视频服务、本机路径、口味偏好、自己的风格包，都放 `local/`、`channels/<自己的频道>/`、`styles/<自己的包名>/`，做法见 [更新指引](docs/更新指引.md) 第一节。新建风格包按 [风格包规范](docs/风格包规范.md)：`python3 tools/style.py new <包名>` 建骨架，`check` 检查；要调默认包 `cn-*`，先 `style.py fork <来源> <新名>` 派生成自己的，不直接改原包。
- **更新**：用户问“有没有更新”，从 GitHub 装的（目录里有 `.git`）跑 `python3 tools/update.py git`，不要自己 `git pull`；用户给了更新包或定制包（zip），先 `python3 tools/update.py check <包>`，按 [更新指引](docs/更新指引.md) 第二节做：有和用户改动冲突的文件，先出方案、用户选了再装。开工时 `kv.py doctor` 会报“系统文件被改过”；被改坏了用 `python3 tools/kv.py repair` 看清单，用户同意后加 `--yes` 还原（改过的版本先备份到 `local/备份/`）。

- 不覆盖用户已确认的配音、字幕、封面；新版用户确认后删被替代的旧版和中间件。
- 内容底线：不编造会误导人或伤害具体个人的具体事实；示意画面不冒充实拍。
- 汇报如实：分已验证 / 推断 / 未验证；写实际做过的——真听过、整段看过才说听过、看过，只量了数字、只看了抽帧就照实写“没听过”“没看过实际播放”；用户没说满意前不说“已验收”。
- **按真实能力干活**：能原生听音频、看视频的模型就直接听、直接看，不要降成只看数字和抽帧；没有这能力的不假装有。第一次用前自测一次，见 [docs/看和听.md](docs/看和听.md)。
- 导出要等用户明确说“导出”。**第 5 阶段不渲成片**：只渲自查草稿（放临时目录，不命名成片），做完把剪辑台预览链接给用户，等用户看过再说；修改在时间线上改，不反复渲整片。
- 用完就关：配音模型、剪辑台（`kv.py studio stop`）、HyperFrames 预热浏览器等自己开的进程按进程号关，不按名字批量杀；临时文件放 `<tmp_root>/`，用完删。
