---
name: kvideo-music
description: 配乐（阶段 5 制作里的一步，审改中定曲后也用）。要选背景音乐、找曲、出试听或节拍表，或要剪配乐、把几首曲子接起来时用。不配乐的片跳过。 Kvideo: choosing and editing background music inside stage 5.
---

这是 Kvideo 的一个阶段入口，只负责把你带到对应文档，流程本身只写在文档里（只有一份）。

1. 在项目根目录运行 `python3 tools/kv.py status`，确认现在做的集和阶段对得上；对不上先和用户说清楚。
2. 完整读 `docs/配乐.md`，照里面的步骤做；不凭记忆做，不跳步。文档里指到的其他文档，到那一步再读。
3. 配乐只是阶段 5 制作里的一步（审改中定曲后剪配乐属于阶段 6）：做完**回到 `docs/阶段/5-制作.md`（或 `6-审改与导出.md`）刚才那一步接着做**，不要跑 `kv.py next` 跳去下一阶段。
4. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件；经验和用户偏好写到 `local/` 或频道的 `经验.md`（规则见 `docs/经验沉淀.md`）。
