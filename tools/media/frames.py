#!/usr/bin/env python3
"""把视频均匀抽 N 帧拼成一张接触表（每格左下角标时间），用来快速看素材内容。只依赖 ffmpeg/ffprobe。
用法：python3 frames.py <视频> <输出.jpg> [--n 12] [--cols 4] [--height 360]
      python3 frames.py <图片文件夹> <输出.jpg> [--cols 4] [--height 360]   （图文作品下载下来的整组图，按文件名顺序从左到右、从上到下；最多 60 张）
"""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kvconfig import cfg
sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe import probe_video, bars_hint, suggestion

ap = argparse.ArgumentParser()
ap.add_argument('video'); ap.add_argument('out')
ap.add_argument('--n', type=int, default=12); ap.add_argument('--cols', type=int, default=4); ap.add_argument('--height', type=int, default=360)
a = ap.parse_args()
ffmpeg, ffprobe = cfg('ffmpeg', 'ffmpeg'), cfg('ffprobe', 'ffprobe')
IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp'}


def image_sheet(folder, out, cols, height):
    """文件夹里的图片按文件名顺序拼成接触表：每格统一大小（等比缩放，空处补黑），顺序同文件名；本机 ffmpeg 支持 drawtext 时左下角标文件名。"""
    imgs = sorted(f for f in Path(folder).iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT and not f.name.startswith('.'))[:60]
    if not imgs:
        sys.exit(f'文件夹里没有图片：{folder}')
    cols = max(1, min(cols, len(imgs)))
    w = height * 4 // 3 // 2 * 2
    box = f'scale={w}:{height}:force_original_aspect_ratio=decrease,pad={w}:{height}:(ow-iw)/2:(oh-ih)/2:color=black'
    rows = -(-len(imgs) // cols)
    with tempfile.TemporaryDirectory() as td:
        for i, f in enumerate(imgs):
            dst = f'{td}/{i:03d}.jpg'
            label = f.stem.replace("'", '').replace(':', '').replace('\\', '')
            subprocess.run([ffmpeg, '-v', 'error', '-i', str(f), '-frames:v', '1',
                            '-vf', f"{box},drawtext=text='{label}':x=8:y=h-28:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.5", '-y', dst], capture_output=True)
            if not Path(dst).exists():  # drawtext 不可用时退回不加字
                subprocess.run([ffmpeg, '-v', 'error', '-i', str(f), '-frames:v', '1', '-vf', box, '-y', dst], capture_output=True)
        r = subprocess.run([ffmpeg, '-v', 'error', '-framerate', '1', '-i', f'{td}/%03d.jpg', '-vf', f'tile={cols}x{rows}:padding=4:color=black',
                            '-frames:v', '1', '-y', out], capture_output=True, text=True)
        if r.returncode:
            sys.exit('拼接触表失败：' + r.stderr[-300:])
    print(f'已生成 {out}（{len(imgs)} 张图，按文件名顺序，从左到右、从上到下）')


if Path(a.video).is_dir():
    image_sheet(a.video, a.out, a.cols, a.height)
    sys.exit(0)
if not Path(a.video).is_file():
    sys.exit(f'找不到视频：{a.video}')
r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', a.video], capture_output=True, text=True)
try:
    dur = float(json.loads(r.stdout)['format']['duration'])
except Exception:
    sys.exit('读不出视频时长：文件可能损坏或不是视频。' + r.stderr[-200:])
n = max(1, a.n)
rows = -(-n // a.cols)
with tempfile.TemporaryDirectory() as td:
    for i in range(n):
        t = dur * (i + 0.5) / n
        out = f'{td}/{i:03d}.jpg'
        subprocess.run([ffmpeg, '-v', 'error', '-ss', f'{t:.2f}', '-i', a.video, '-frames:v', '1',
                        '-vf', f"scale=-2:{a.height},drawtext=text='{t:.1f}s':x=8:y=h-28:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.5",
                        '-y', out], capture_output=True)
        if not Path(out).exists():  # drawtext 不可用时退回不加字
            subprocess.run([ffmpeg, '-v', 'error', '-ss', f'{t:.2f}', '-i', a.video, '-frames:v', '1', '-vf', f'scale=-2:{a.height}', '-y', out], capture_output=True)
    r = subprocess.run([ffmpeg, '-v', 'error', '-framerate', '1', '-i', f'{td}/%03d.jpg', '-vf', f'tile={a.cols}x{rows}:padding=4:color=black', '-frames:v', '1', '-y', a.out], capture_output=True, text=True)
    if r.returncode:
        sys.exit('拼接触表失败：' + r.stderr[-300:])
print(f'已生成 {a.out}（{n} 帧，视频 {dur:.1f} 秒）')
try:   # 顺带查黑边（只提示，查不出来不影响接触表）
    info = probe_video(Path(a.video))
    hint = bars_hint(info)
    if hint:
        print(f'提醒：{hint}（画面 {info["width"]}x{info["height"]}，内容区 {info["content"]["w"]}x{info["content"]["h"]}）。'
              f'铺满画布会出现黑带，先处理：python3 {Path(__file__).with_name("probe.py")} "{a.video}" 看裁切办法')
    if not info.get('audio', True):
        print('提示：这条视频没有音轨。')
except Exception:
    pass
