#!/usr/bin/env python3
"""量配乐“真正铺在人声底下那一段”的响度，用来对齐几首候选曲的 gain。
用法: python3 tools/bgm_level.py <曲子文件> --in <曲内起点秒> --dur <段长秒> [--gain <dB>]
输出该段积分响度 LUFS；--gain 给出时，同时打印加上 gain 后的响度。
整段响度不能用来对齐（有的曲子开头特别响，压低段会差 5 dB 以上）。"""
import argparse, re, subprocess, sys
ap = argparse.ArgumentParser()
ap.add_argument('file'); ap.add_argument('--in', dest='start', type=float, default=0)
ap.add_argument('--dur', type=float, required=True); ap.add_argument('--gain', type=float)
a = ap.parse_args()
r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-ss', str(a.start), '-t', str(a.dur), '-i', a.file,
                    '-af', 'ebur128=framelog=quiet', '-f', 'null', '-'], capture_output=True, text=True)
m = re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr)
if not m: sys.exit('没量到响度：' + r.stderr[-300:])
v = float(m[-1]); print(f'{a.file}  段 {a.start}s+{a.dur}s  积分响度 {v:.1f} LUFS')
if a.gain is not None: print(f'加 gain {a.gain} dB 后约 {v + a.gain:.1f} LUFS')
