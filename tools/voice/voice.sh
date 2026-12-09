#!/bin/bash
# 配音/字幕切分/整条对齐/语音识别入口：tools/voice/voice.sh <status|plan|render|line|subs|align|transcribe> <集目录或文件(绝对路径)> [参数]
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/../.venv/bin/python" -X utf8 "$HERE/voiceover.py" "$@"
