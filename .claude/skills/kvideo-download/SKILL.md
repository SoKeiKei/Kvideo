---
name: kvideo-download
description: 下载视频、抖音图文（一组图片）或在抖音搜素材。用户给了视频或抖音图文链接（抖音、B站、YouTube、小红书、分享文本）要下载，或说“去抖音搜一下”“找某某素材”“下载这个视频”“取字幕”时用，任何阶段都适用。 Kvideo: download videos and Douyin image posts from links, and search Douyin for footage.
---

这是 Kvideo 的一个入口，只负责把你带到文档，流程本身只写在文档里（只有一份）。

1. 完整读 `tools/media/README.md` 里“视频下载”“抖音图文作品”和“抖音搜索加下载”几节，照里面的命令做；不要自己拼 yt-dlp 或浏览器命令。
2. 统一入口是 `python3 tools/media/download.py`：给链接就下载（`--subs` 同时取平台字幕），`--search "<关键词>"` 搜抖音（`--top N` 直接下前 N 条）。输出目录按场景选：系列里某一集的素材放频道素材库 `channels/<频道id>/素材/video/<集目录名>/`（图文放 `images/<集目录名>/`）并登记索引，单条影片放本集 `assets/video/`（见阶段 2“频道素材库”）；和哪一集都没关系的放 `<tmp_root>/下载/`，用完再清。
3. 抖音搜索会开一个**独立**浏览器窗口，第一次可能要用户在窗口里过验证或登录；告诉用户“请在弹出的窗口里过一下验证”，不要替用户登录，也不要尝试破解，不要碰用户日常的 Chrome。
4. 下载完用 `python3 tools/media/frames.py` 抽帧看画面（图文下的是一个图片文件夹，同样用 `frames.py <文件夹> <接触表.jpg>` 看；宽度不到 800 的图会标“偏糊”），文件名和标题不可信；入库和登记来源按 `docs/阶段/2-资料收集.md`。
5. 想拆解、学风格、照着做：下载后转 `docs/参考视频.md`。
6. 只下公开、用户有权访问的内容；要账号、登录、付费的一律不做，告诉用户。失败把完整报错告诉用户，不改脚本绕过。
7. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件。
