---
name: kvideo-update
description: Kvideo 更新：用户给了更新包或定制包（zip），说“查更新”，或问怎么更新、升级版本时用。先检查、对比用户本机改动，有冲突先出方案，再安装。 Kvideo update: check for and install update or custom packages safely, comparing against the user's own modifications first.
---

这是 Kvideo 的更新入口，只负责把你带到 `docs/更新指引.md`，流程只在文档里写一份。

1. 完整读 `docs/更新指引.md` 的“一、放哪里”和“二、给助手”，照做；不跳步。
2. 用户说“查更新”、手上没有 zip：Kvideo 目录里有 `.git`（从 GitHub 装的）就跑 `python3 tools/update.py git` 查通用更新，用户同意再 `--pull`，不要自己 `git pull`；激活过服务码的再跑 `python3 tools/update.py online`（转述能拿什么），用户要了再加 `--download`。
3. 装任何 zip 第一步永远是 `python3 tools/update.py check <包.zip>`，只检查不改文件。有冲突先给用户方案，用户选了再 `apply`。
4. 不改系统文件；用户自己新增的东西放 `local/` 等用户目录。
5. 装完运行 `python3 tools/kv.py doctor`，用简单中文告诉用户升到了哪个版本、改了什么、备份在哪。
