---
name: kvideo-review-export
description: 阶段 6：审改、封面与导出。整片已在时间线上，要审片、改画面、做封面、导出成片时用；用户说“看意见”“我提交了”“改一下”，或 kv.py status 报有审片意见待处理时也用。导出必须等用户明确说“导出”。用户要“导出 FCP / 达芬奇 / XML / 时间线 / 粗剪工程”时也用这个入口，但那不是出成片，读 docs/导出时间线.md。 Kvideo stage 6: review, cover and export. Export only when the user explicitly says so.
---

这是 Kvideo 的一个阶段入口，只负责把你带到对应文档，流程本身只写在文档里（只有一份）。

1. 在项目根目录运行 `python3 tools/kv.py status`，确认现在做的集和阶段对得上；对不上先和用户说清楚。
2. 用户说“看意见”“我提交了”时，先运行 `python3 tools/kv.py review <集目录>` 看剪辑台里记的意见（不写集目录会列出所有有意见的集）。
3. 完整读 `docs/阶段/6-审改与导出.md`，照里面的步骤做；不凭记忆做，不跳步。文档里指到的其他文档，到那一步再读。
4. 用户要的是给 Final Cut Pro / 达芬奇的时间线工程（XML、粗剪工程）：读 `docs/导出时间线.md`，用 `python3 tools/kv.py project xml <集目录>`，随时可以出，不用等审片通过。
5. 成片只在用户明确说“导出”之后才渲；改稿在剪辑台时间线上改，改完让用户再看，不为每次修改渲整片。做完更新集卡，再运行 `python3 tools/kv.py next`，按它的提示进入下一阶段。
6. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件；经验和用户偏好写到 `local/` 或频道的 `经验.md`（规则见 `docs/经验沉淀.md`）。
