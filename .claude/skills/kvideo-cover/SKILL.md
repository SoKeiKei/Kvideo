---
name: kvideo-cover
description: 封面（阶段 6 里审片通过后、导出前的一步）。要做封面时用。不需要封面的片跳过。 Kvideo: cover image, made after review approval and before export.
---

这是 Kvideo 的一个阶段入口，只负责把你带到对应文档，流程本身只写在文档里（只有一份）。

1. 在项目根目录运行 `python3 tools/kv.py status`，确认现在做的集和阶段对得上；对不上先和用户说清楚。
2. 完整读 `docs/封面.md`，照里面的步骤做；不凭记忆做，不跳步。文档里指到的其他文档，到那一步再读。
3. 封面只是阶段 6 里的一步：做完**回到 `docs/阶段/6-审改与导出.md` 的“导出”接着做**（导出仍要等用户明确说“导出”），不要跑 `kv.py next` 跳过导出。集卡记封面路径。
4. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件；经验和用户偏好写到 `local/` 或频道的 `经验.md`（规则见 `docs/经验沉淀.md`）。
