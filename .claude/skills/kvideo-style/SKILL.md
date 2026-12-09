---
name: kvideo-style
description: 新建或检查自己的风格包（动效包装的配色、字体、字幕、版式、节奏）。用户要“做一个新风格”“把这套效果存成风格包”时用。 Kvideo: create or check a custom style package.
---

1. 完整读 `docs/风格包规范.md`，照它做；不凭记忆搭目录。
2. 用户要调整某个 `cn-*` 默认包（配色、字幕、转场、系列固定风格）：**不改原包**，先 `python3 tools/style.py fork <来源包> <新包名>`，把频道档案的“风格包”指到新包，之后只改新包，改动记进它的 `派生记录.md`。
3. 从零新建：`python3 tools/style.py new <包名>`（建到 `styles/<包名>/`，不用 `cn-` 开头，不改 `styles/cn-*`），再按用户的口味填内容；字幕位置默认按规范，不自己改。
4. 改完刷新清单：`node tools/motion-package/cli.mjs lock styles/<包名>`，再 `python3 tools/style.py check <包名>`，把提醒项补齐或向用户说明。
5. 画幅不设限制：包里只写验证过的画幅。引擎相关内容放 `integration/<引擎>/`。
6. 不改 `docs/`、`tools/`、`.claude/skills/`。
