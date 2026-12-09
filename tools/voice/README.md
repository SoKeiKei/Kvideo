# tools/voice：配音、字幕切分、整条对齐、语音识别

配音（内置 VoxCPM2 MLX、`import` 逐句录音，以及 local/ 里接入的外部引擎）、字幕切分、整条录音切句对齐、语音识别接口。路径从 `local/config.json` 读（经 tools/kvconfig.py）。

## 用法
```
tools/voice/voice.sh status
tools/voice/voice.sh plan   <集目录>
tools/voice/voice.sh render <集目录> [--force] [--only 3,5]
tools/voice/voice.sh line   <集目录> --text "..." [--seed-offset N] [--line N] --out /绝对路径/x.wav
tools/voice/voice.sh subs   <集目录> [--max 14] [--from-clips]
tools/voice/voice.sh align  <集目录> --audio <整条录音> [--asr <识别结果.json>] [--force] [--keep-gaps] [--keep-timing]
tools/voice/voice.sh clips  <集目录> --clip <视频或音频>=<行范围> [--clip …] [--asr <片段文件>=<识别结果.json> …]
tools/voice/voice.sh transcribe <音频或视频> --engine <名字> [--out <路径.json>] [--lang zh]
```
`voice.sh` 用 tools/.venv/bin/python 调 voiceover.py。集目录写绝对路径，不需要 project.json。

## 输入输出
- 读：`<集目录>/script/voice.json`（schema adu-voice/1，可由 tools/voice_profile.py 从声线档案展开），其中 `script`、`subs` 指向的稿子（默认 script/vo_yue.txt；档案展开的是 script/vo_tts.txt、script/subs.txt）。
- plan：写 `<集目录>/build/voiceover/tts_lines.txt`。
- render：缓存 `build/voiceover/lines/`；输出 `assets/audio/vo.wav`、`vo.srt`、`vo_timings.json`。
- line：只写 --out 指定的新 wav，不碰 vo.wav 等（拒绝覆盖它们）；会在 build/voiceover/ 下建目录。
- subs：读 `assets/audio/vo_timings.json`，写 `assets/audio/subs_units.json/.js/.srt`。
- voice.json 里 ref_wav 相对路径是相对集目录；档案展开后是绝对路径。

## 引擎
voice.json 的 `engine`（没有就是 `voxcpm2-mlx`）：
- `voxcpm2-mlx`：本机 VoxCPM2。
- `import`：不生成，读 `<集目录>/assets/audio/lines/001.wav…`（任意采样率/声道，mp3/m4a 也行），转 48k 单声道后拼接。不缓存、不能 `line`。
- 其他名字：读 `local/voice_engines/<名字>/engine.json`（`command` 列表，`{dir}` = 引擎目录），调用 `<command> jobs.json results.json`，协议同 voxcpm_render.py。缓存键含引擎名、engine.json 和引擎报的版本。
接入方法、协议细节、示例见 docs/接入指引.md。`voice.sh status` 列出内置和已接入的引擎。

## 整条录音对齐（align）和语音识别（transcribe）
代码在 `align.py`，由 voiceover.py 转发。
- `align`：整条配音 + 已有稿子（配音稿，没有 voice.json 时用 script/vo_tts.txt 或 vo_master.txt）→ 逐句 `assets/audio/lines/001.wav…`、`voice.json` 设 `engine: import`、再调 render 出 `vo.wav`、`vo_timings.json`、`vo.srt`。
  - 不给 `--asr`：用能量检测找停顿，在候选停顿里按“每段时长 ∝ 配音稿字数、且切在长停顿上”选 N-1 个切点；某行秒/字偏离中位数过大（>1.6 倍，不足 4 字的行 >3 倍）或停顿不够 → 报“对不上”，不写任何文件。
  - 给 `--asr`（`transcribe` 的输出，`timestamps` 须为 word 或 segment）：识别文字和配音稿逐字对齐（忽略标点空格，允许错字），段级时间按字数插值，再把切点吸到附近的静音；匹配率 <70% 报错，不写文件。
  - 切点两侧留 0.08 秒余量；之后 import 引擎会再裁头尾静音（`trim_pad_s`，默认 0.05 秒），所以 `vo_timings.json` 里每句的起止比真实说话各宽约 0.05 秒。原录音开头的静音在 `vo.wav` 里被去掉，`align` 打印的起止是原录音里的时间。
  - `lines/` 已有文件不覆盖（加 `--force` 才覆盖）。voice.json 不存在：新建，并把原录音的句间停顿写进 `gaps`；已存在且是 import：不改，句间停顿沿用它的设置（加 `--keep-gaps` 才写入原停顿）；已存在但不是 import：只提示，不出 vo.wav（`--force` 改成 import）。
- `align --keep-timing`：整条录音照样对齐，但**时间保持原录音**：不裁开头静音、不改句间停顿、不切 `lines/`、不动 `voice.json`。`vo_timings.json`、`vo.srt` 用原录音时间（`keepTiming: true`）；`vo.wav` 是原录音转 48k 单声道的**整条同时间轴副本**（选择副本而不是不出 `vo.wav`：阶段 5 和 `episode_tracks.py` 原样可用）。已有 `vo.wav/vo_timings.json/vo.srt` 时拒绝覆盖，加 `--force`；之后别再跑 `render`。
- `transcribe`：读 `local/asr_engines/<名字>/engine.json`（`command`、`timestamps`、`note`），调用 `<command> <16k单声道.wav> <输出.json>`，语言走环境变量 `KV_ASR_LANG`；输出统一格式 `kv-asr/1`，另写同名 `.txt`，有时间时再写 `.srt`。没给 `--out` 时写在输入文件旁 `<输入文件名>.<引擎名>.asr.json`。格式和接入方法见 docs/接入指引.md 第三节。
- `status` 同时列出已接入的识别引擎。

## 多段视频原声（clips）：口播来自“带画面的视频原声”
用户自己拍的口播视频（剪好的一段或几段），或视频模型直接生成人物开口说台词的多段视频时，声音就用视频自带的原声，**不出 `vo.wav`**（它会裁头、改停顿，和口型对不上）。
```
tools/voice/voice.sh clips <集目录> --clip assets/video/talk1.mp4=1-2 --clip assets/video/talk2.mp4=3-5 [--asr assets/video/talk1.mp4=<识别结果.json>]
tools/voice/voice.sh subs  <集目录> --from-clips      # 没有 vo_timings.json 但有 clip_timings.json 时自动
```
- `--clip <文件>=<行范围>`（`1-2` 或 `3`，行号对应配音稿/字幕稿，逐行一致；文件相对集目录或当前目录）。每段抽音轨，复用 align 的停顿/识别对齐，只对这几行，找每句在**该片段原始时间**里的起止（说话边缘，不加余量）。
- 容忍段首段尾的非台词声音：把有声部分按 ≥0.25 秒静音分块，试着丢掉头尾各至多 2 个**短于 0.9 秒**的块，选“每段时长 ∝ 字数”最合理的那种；丢与不丢差别不大时不丢。更长的块一律当台词。这是启发式：行范围分多了/少了、杂音和台词连在一起时可能不报错，给 `--asr` 更稳。
- 给 `--asr`：识别时间对齐到各句，再吸附到附近的声音起止。任何一段对不上都报原因、不写任何文件。
- 产出 `assets/audio/clip_timings.json`：`{"schema":"kv-clip-timings/1","clips":[{"file","duration","lines":[{"line","start","end","subtitle"}]}]}`，时间是片段内秒数。每次整份重写。
- `subs --from-clips` 产出 `subs_units.json/.js`，每个 unit 带 `clip` 和片段内 `t0/t1`（没有 `.srt`）。铺到片中用 `tools/episode_tracks.py --place <片段>=<片中起点秒>`。

## 依赖与路径
- 配音：local/config.json 的 `voxcpm_python`（MLX VoxCPM2 8-bit 环境）、`voxcpm_hf_home`（权重缓存）；`ffmpeg`（只在 voice.json 写了 ref_start/ref_end 截参考音时用）；临时文件放 `tmp_root`。
- 环境变量覆盖：`VOXCPM_PYTHON`、`VOXCPM_HF_HOME`；ffmpeg 可用 `KV_FFMPEG`。
- 本脚本自己用 numpy、scipy（tools/.venv 已有）。plan、subs 不需要模型。
- 模型吃 6–11GB 内存，同一时间只开一个；跑完确认 `pgrep -fl voxcpm` 无残留。

## 其他
- HF 缓存优先级：VOXCPM_HF_HOME > config.voxcpm_hf_home > HF_HOME > 按 python 路径推断。
- 模型临时目录放 `tmp_root`，前缀 om-voxcpm-。
