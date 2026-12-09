---
name: kvideo-init
description: 阶段 0：初始化。第一次用、换新机器、环境没装好、没有频道、要新开一个号或改频道档案时用。装环境、写本机配置、装视频引擎、问问题建频道。 Kvideo stage 0: first-time setup on a new machine, environment check, video engine install, creating a channel.
---

这是 Kvideo 的一个阶段入口，只负责把你带到对应文档，流程本身只写在文档里（只有一份）。

1. 在项目根目录运行 `python3 tools/kv.py status`，确认现在做的集和阶段对得上；对不上先和用户说清楚。
2. 完整读 `docs/阶段/0-初始化.md`，照里面的步骤做；不凭记忆做，不跳步。文档里指到的其他文档，到那一步再读。
3. 做完更新集卡，再运行 `python3 tools/kv.py next`，按它的提示进入下一阶段。
4. 不改 `docs/`、`tools/`、`.claude/skills/` 里的文件；经验和用户偏好写到 `local/` 或频道的 `经验.md`（规则见 `docs/经验沉淀.md`）。
