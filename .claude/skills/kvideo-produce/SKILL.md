---
name: kvideo-produce
description: 阶段 5：制作（含配乐）。稿子、配音都有了，要选曲、在集目录里建工程（kv.py project）、铺时间线、做画面、开剪辑台给用户看时用。 Kvideo stage 5: music and the HyperFrames project/timeline.
---

这是 Kvideo 的一个阶段入口，只负责把你带到对应文档，流程本身只写在文档里（只有一份）。

1. 在项目根目录运行 `python3 tools/kv.py status`，确认现在做的集和阶段对得上；对不上先和用户说清楚。
2. 完整读 `docs/阶段/5-制作.md`，照里面的步骤做；不凭记忆做，不跳步。文档里指到的其他文档，到那一步再读。
3. 做完更新集卡，再运行 `python3 tools/kv.py next`，按它的提示进入下一阶段。
4. **第 5 阶段不渲成片**：只渲自查草稿（放临时目录，不叫成片，不放 `review/`），自查后发剪辑台预览链接，**停下等用户看过、提意见**；用户没说“导出”不导出。详见 `docs/阶段/5-制作.md` 的“第 5 阶段不渲成片”。
5. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件；经验和用户偏好写到 `local/` 或频道的 `经验.md`（规则见 `docs/经验沉淀.md`）。
