#!/bin/bash
# 配乐试听混音 / 节拍表。用法见 tools/audio/README.md
#   mix.sh mixdown <集目录> --cues <cues.json> [--preview | --out 路径] [--end 秒]
#   mix.sh beats <曲子> <输出目录> [--bpm-range 70:180] [--beats-per-bar 4] [--in 秒 --start 秒 [--dur 秒]]
#   mix.sh edit <配乐结构表.json> [--out 目录] [--duck 全片duck.json] [--track 3]
#   mix.sh music find|take|fit|reject …（选曲和剪曲，见 music.py 文件头）
#   mix.sh sfx info|layer|vary|clean …（音效加工，见 sfx.py 文件头）
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$HERE/../.venv/bin/python"
[ -x "$PY" ] || { echo "找不到 $PY：请先建 tools/.venv（见 tools/requirements.txt）" >&2; exit 1; }
cmd="$1"; [ $# -gt 0 ] && shift
case "$cmd" in
  mixdown) exec "$PY" -X utf8 "$HERE/mix.py" "$@" ;;
  beats)   exec "$PY" -X utf8 "$HERE/beats.py" "$@" ;;
  edit)    exec "$PY" -X utf8 "$HERE/musicedit.py" "$@" ;;
  music)   exec "$PY" -X utf8 "$HERE/music.py" "$@" ;;
  sfx)     exec "$PY" -X utf8 "$HERE/sfx.py" "$@" ;;
  *) echo "用法：mix.sh mixdown <集目录> --cues <cues.json> [--preview|--out 路径] [--end 秒]" >&2
     echo "      mix.sh beats <曲子> <输出目录> [--bpm-range 70:180] [--beats-per-bar 4]" >&2
     echo "      mix.sh edit <配乐结构表.json> [--out 目录] [--duck 全片duck.json]" >&2
     echo "      mix.sh music find --mood 律动 --dur <片长> [--episode <集目录>] | take | fit | reject" >&2; exit 2 ;;
esac
