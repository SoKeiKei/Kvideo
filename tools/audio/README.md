# tools/audio：配乐试听混音 + 节拍表

入口都是 `mix.sh`，内部用 `tools/.venv/bin/python`，ffmpeg 路径从 `local/config.json`（`tools/kvconfig.py`）读。

## 命令

```bash
# 试听（输出 <集目录>/build/audio_preview.mp3，96k mp3）
tools/audio/mix.sh mixdown <集目录绝对路径> --cues <cues.json> --preview
# 混成一条 wav（默认 <集目录>/assets/audio/mix.wav，已存在则出 _v2、_v3，不覆盖）。平常做片用不到：
# 声音是分轨放进剪辑台、由剪辑台导出的；只在要单独一条混音文件时用
tools/audio/mix.sh mixdown <集目录绝对路径> --cues <cues.json> [--out 路径] [--end 秒]
# 节拍表（输出 <输出目录>/beats.json 和 beats.js；已有手写 events 会保留）
tools/audio/mix.sh beats <曲子> <输出目录> [--bpm-range 70:180] [--beats-per-bar 4] [--in <曲子入点秒> --start <片中开始秒> [--dur <秒>]]
```

节拍表里的 `beats`/`downbeats`/`onsets`/`sections` 都是“曲子内时间”。给了 `--in`/`--start`（`--dur` 可选）会把它们写进 json，并额外输出 `filmBeats`、`filmDownbeats`（片中时间 = 拍点 − in + start，只留落在 [start, start+dur) 内的），制作时踩点用这两个。不给参数时输出和以前完全一样（旧文件按这个公式自己换算）。`onsets`、`sections` 不换算。

不依赖 project.json，集目录只要存在即可。`--cues` 必填；相对路径先按当前目录找，再按集目录找。

## cues.json（时间都是“片中秒”，路径写绝对路径）

```json
{"voice": "<集目录>/assets/audio/vo.wav", "end": 20, "tail": 2,
 "voiceLines": [{"in": 0, "dur": 22.08, "at": 0.5}],
 "music": [{"file": "<曲子绝对路径>", "start": 0, "end": 22, "in": 16, "gain": -20, "fadeIn": 0.3, "fadeOut": 1.0}],
 "duck": {"db": -6}}
```

- `voice`：人声文件，先归一到峰值 -1 dB 再加 `voiceGain`（dB）。文件不存在时没有人声，会提醒。
- `voiceLines`：配音摆放，`in` 是 vo.wav 里的起点，`dur` 时长，`at` 放进片子的时间。不写则整条人声从 0 秒放。写了才能让压低对准真实人声。
- `end` 正片时长（可省，省了用人声长度）；`tail` 片尾多留秒数（默认 3），总时长 = end + tail。
- `music[]`：`file`、`start`/`end`、`in`（曲内起点）、`gain`（该段目标 RMS dBFS，默认 `norm` 开：脚本会把实际铺进片里的那一段（跳过开头 2 秒）缩放到这个值，所以几首候选用同一个 `gain` 就对齐了，不要再按响度差值补偿；`"norm": false` 时当普通增减 dB，才需要手动对齐）、`fadeIn`/`fadeOut`、`xfade`（与上一段交叉淡化秒数）、`dips`（`[起,止,压低dB]`）。曲子不够长不会循环，只提醒。
- `duck`：`db`（默认 -6）、`attack`、`release`、`threshold`，人声出现时压低配乐。
- 还支持 `sfx`（音效）、`segAudio`（插入素材段的声音）、`lib`（相对路径的备用根目录），格式见 `mix.py` 文件头。
- 最后 ffmpeg loudnorm 两遍归一到 -15 LUFS，真峰值余量 -1.2 dBTP，48 kHz 立体声。同样输入得到逐字节相同的输出。

## 配乐剪辑（mix.sh edit）

```bash
tools/audio/mix.sh edit <配乐结构.json> [--out 目录] [--duck 全片duck.json] [--track 3]
```

结构表格式写在 `musicedit.py` 文件头。每段 `file`、`start`、`end`（片中秒），可选 `in`（入点提示，吸附到最近小节头）、`hit`（`{"film": 片中秒, "song": 曲内秒 | "end" | "section:N"}`，让曲子这一点落在片中这一刻，入点倒推）、`join`（`cut` / `xfade` / `gap`）、`xfade`、`gain`、`fadeIn`、`fadeOut`、`volume`。没给 `in` 和 `hit` 时自动挑第一个有力度的小节头。

它会：分析每首（节拍、小节头、段落、真正结束的地方、调）；算入点出点；查入点出点在不在小节头（不在就给“把片中这一刀挪到几秒”）、相邻两首调和速度差、片中有没有空档或重叠、片尾是不是停在曲子中间。倒推出入点小于 0、要用到曲子之外的部分时直接报错，不写文件。

产出（默认在结构表旁边）：`music_edit.json`（明细）、`music_cues.json`（`music` 列表，并进 cues 用 `mixdown --preview` 出试听）、`music_tracks.html`（时间线 `<audio>` 片段：`data-media-start` 是入点，相邻段交替放两条轨以便交叉淡化重叠，`--duck` 给了就每段带切好的 `data-automation`）。

测调：色度特征 + Krumhansl 调式模板，纯三和弦能测对，真实曲子没系统验证，大约七成、大小调容易混，只当提醒。

## 选曲和剪曲（mix.sh music）

```bash
tools/audio/mix.sh music find --mood 律动 --dur <片长> [--episode <集目录>] [--q "关键词"] [--source all|incompetech,openverse,local] [--n 10]
tools/audio/mix.sh music take <选曲.json> [--rank N]
tools/audio/mix.sh music fit <曲子> --dur <片长> --out <目录> [--cuts "秒 秒…"] [--climax 秒] [--land 秒] [--duck duck.json] [--voice vo.wav [--voice-at 0.5] [--rel -1]] [--project 工程目录]
tools/audio/mix.sh music reject "<曲名>" --why "<原因>"
```

`find` 去 incompetech（目录 JSON）、Openverse（API，不用密钥）、本机曲库找，下载到 `<tmp_root>/kvideo-music/`，逐首分析：节拍置信度、每秒起音数、鼓点力度（短帧能量 95 分位减中位，dB）、安静比例、最长安静段、前奏长度；除“抒情”外不合格的排掉，其余打分排序。`take` 把选中的复制进曲库（`music_library`，没配是 `local/曲库/`）的 `网上下载/` 并补 `index.jsonl`。`fit` 生成配乐结构表交给 `musicedit` 算：一段直接合适就一段；否则在小节头跳过（或重复）一段，接缝挑 `--cuts` 附近、两边响度接近、跳到段落开头的位置；落点时曲子没完就淡出。`--voice` 按配音响度算音量、接缝避开说话；`--project` 自动选空轨号。用户评价记在 `local/配乐评价.jsonl`（`reject`）和曲库 `index.jsonl` 的 `rating`。说明在 `music.py` 文件头。

## 音效加工（mix.sh sfx）

`info`（峰值位置、底噪、削波、对位建议）、`layer`（low/body/detail/tail 叠层，峰值对齐、分频、短空间、归一）、`vary`（变调变体）、`clean`（去直流、裁开头、淡尾巴底噪）。说明在 `sfx.py` 文件头。输出 48 kHz 16 位 wav。

## 依赖

numpy、scipy（beats）、ffmpeg（`local/config.json` 的 `ffmpeg`，或环境变量 `KV_FFMPEG`）。解码缓存放 `<集目录>/build/audio_cache/`（超过 3 GB 自动清理）。

## 其他

- 只走 `--cues`，必填；缓存目录 `build/audio_cache`。
- 找不到 cues / 集目录 / 非法 JSON / 解码失败 / 没有 ffmpeg，都给中文报错；找不到人声文件只提醒（有的片没有配音）。
