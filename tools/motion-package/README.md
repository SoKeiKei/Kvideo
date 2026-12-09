# motion-package：风格包清单工具

风格包（`styles/<包名>/`）用 Motion Package 格式：`motion-package.json` 里登记每个文件和它的 sha256。这个小工具只用 Node 自带模块，不用装依赖，`tools/style.py` 靠它检查风格包。

在项目根目录运行：

```sh
node tools/motion-package/cli.mjs check styles/<包名>     # 检查清单：字段、路径、文件类型、哈希
node tools/motion-package/cli.mjs lock styles/<包名>      # 改完文件后刷新哈希（只改清单，不会自动登记新文件）
node tools/motion-package/cli.mjs pack styles/<包名> <目标目录>   # 按清单复制一份干净的包（目标目录不能已存在）
```

- 新加的文件先在 `files` 里登记，`sha256` 可以先写 64 个 0，再跑 `lock`。
- 下载来的包不要直接 `lock`：先弄清楚哪里变了。
- 结果是 JSON，失败时退出码为 1。`check` 不检查创意文档写得好不好，也不保证渲染效果。
- 格式说明见 [风格包规范](../../docs/风格包规范.md)。来源和许可见根目录 [NOTICE.md](../../NOTICE.md)。
