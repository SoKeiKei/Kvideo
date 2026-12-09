#!/usr/bin/env python3
"""【可选工具，默认不用】成片响度归一：两遍 loudnorm，画面不重编码，输出新文件，不覆盖原片。
声音默认就用引擎导出的；只有用户觉得整体偏小声时，才出一个归一版给他比较。

用法：python3 tools/loudnorm.py <导出的.mp4> <输出.mp4> [--target -15]
原因：HyperFrames 导出只按各轨音量混合，不做整体响度归一；
常用交付目标 -15～-16 LUFS、峰值 ≤ -1 dB（可用 --target 改）。
"""
import json, re, subprocess, sys
from pathlib import Path


def measure(path, extra=''):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(path), '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                         capture_output=True, text=True, errors='replace').stderr
    i = re.findall(r'^\s+I:\s+(-?[\d.]+) LUFS', out, re.M)
    p = re.findall(r'^\s+Peak:\s+(-?[\d.]+) dBFS', out, re.M)
    return (float(i[-1]) if i else None, float(p[-1]) if p else None)


def main():
    args = sys.argv[1:]
    target = -15.0
    if '--target' in args:
        k = args.index('--target'); target = float(args[k + 1]); del args[k:k + 2]
    if len(args) != 2:
        raise SystemExit(__doc__)
    src, dst = Path(args[0]).resolve(), Path(args[1]).resolve()
    if src == dst or dst.exists():
        raise SystemExit(f'输出文件已存在或与原片相同，不覆盖：{dst}')
    base = f'loudnorm=I={target}:TP=-1.5:LRA=11'
    first = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(src), '-vn', '-af', base + ':print_format=json', '-f', 'null', '-'],
                           capture_output=True, text=True, errors='replace').stderr
    m = json.loads(first[first.rindex('{'):first.rindex('}') + 1])
    second = (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
              f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(src), '-map', '0:v:0', '-map', '0:a:0', '-c:v', 'copy',
                    '-af', second, '-ar', '48000', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(dst)], check=True)
    before, after = measure(src), measure(dst)
    print(f'原片：{before[0]} LUFS，峰值 {before[1]} dB')
    print(f'新片：{after[0]} LUFS，峰值 {after[1]} dB → {dst}')
    if after[0] is None or not (target - 1.5 <= after[0] <= target + 0.5):
        print('提醒：响度没落在目标附近（多半是峰值限制了提升），请如实告诉用户，必要时用 tools/audio/mix.sh mixdown 出整条混音再合成。')


if __name__ == '__main__':
    main()
