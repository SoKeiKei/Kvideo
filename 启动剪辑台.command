#!/bin/bash
# 双击启动 Kvideo 剪辑台（浏览器会自动打开）。关闭：再双击「关闭剪辑台.command」。
cd "$(dirname "$0")" || exit 1
python3 tools/kv.py studio start
echo
echo "可以关掉这个窗口，剪辑台继续在后台运行。"
