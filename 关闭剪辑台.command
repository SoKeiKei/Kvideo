#!/bin/bash
# 双击关闭 Kvideo 剪辑台。
cd "$(dirname "$0")" || exit 1
python3 tools/kv.py studio stop
