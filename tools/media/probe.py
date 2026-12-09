#!/usr/bin/env python3
"""体检视频素材：分辨率、时长、帧率、有无音轨，以及画面里是否自带黑边（实际内容区域）。

AI 生成的视频有时把画面按别的比例构图，再补黑边填满固定画布（也有下载来的片子自带黑边）。
铺满画布后就会出现一条黑带，肉眼不一定马上发现，所以下载和生成的视频入库、导入工程前都先跑一次。

用法：
  python3 tools/media/probe.py <文件或目录…> [--json] [--min-bar 8]
    目录会批量扫（递归一层以下也扫），表格输出；--json 输出机器可读的结果。
    --min-bar：小于这个像素数的黑边当作没有（默认 8，压缩噪点和取整误差不报）。
别的脚本可以 import：probe_video(path) → dict，bars_hint(info) → 一句提示或 ''。
"""
from __future__ import annotations
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kvconfig import cfg  # noqa: E402

VIDEO_EXT = {'.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi', '.flv', '.ts'}
CROP_RE = re.compile(r'crop=(\d+):(\d+):(\d+):(\d+)')
SAMPLES = (0.1, 0.3, 0.5, 0.7, 0.9)      # 取样位置（占时长的比例）：头、中、尾多处
MIN_BAR = 8


def _tools() -> tuple[str, str]:
    return cfg('ffmpeg', 'ffmpeg'), cfg('ffprobe', 'ffprobe')


def _fps(rate: str) -> float:
    try:
        a, b = rate.split('/')
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def detect_content(path: Path, w: int, h: int, dur: float) -> tuple[int, int, int, int] | None:
    """多处取样 cropdetect，返回内容区域 (x, y, cw, ch)。取各样本的并集：黑边必须在所有样本里都存在才算，
    避免某一镜头本身偏暗被误判成黑边。一个样本都读不到就返回 None。"""
    ffmpeg, _ = _tools()
    rects = []
    for frac in SAMPLES:
        t = max(0.0, min(dur * frac, dur - 0.6)) if dur > 0.6 else 0.0
        r = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-ss', f'{t:.2f}', '-i', str(path), '-t', '0.5', '-an',
                            '-vf', 'cropdetect=limit=24:round=2:reset=0', '-f', 'null', '-'],
                           capture_output=True, text=True, errors='replace')
        last = CROP_RE.findall(r.stderr)
        if last:
            cw, ch, x, y = map(int, last[-1])
            rects.append((x, y, x + cw, y + ch))
    if not rects:
        return None
    x0 = min(r[0] for r in rects); y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects); y1 = max(r[3] for r in rects)
    return x0, y0, min(x1, w) - x0, min(y1, h) - y0


def probe_video(path: Path, min_bar: int = MIN_BAR, detect: bool = True) -> dict:
    _, ffprobe = _tools()
    r = subprocess.run([ffprobe, '-v', 'error', '-show_entries',
                        'stream=index,codec_type,codec_name,width,height,r_frame_rate:stream_tags=rotate:stream_side_data=rotation:format=duration',
                        '-of', 'json', str(path)], capture_output=True, text=True, errors='replace')
    try:
        data = json.loads(r.stdout)
        streams = data.get('streams', [])
        v = next(s for s in streams if s.get('codec_type') == 'video')
    except (ValueError, StopIteration):
        return {'file': str(path), 'error': '读不出视频流：文件损坏或不是视频'}
    w, h = int(v['width']), int(v['height'])
    rot = 0
    for sd in v.get('side_data_list', []) or []:
        if 'rotation' in sd:
            rot = int(sd['rotation'])
    if abs(rot) in (90, 270):      # ffmpeg 解码后会自动转正，cropdetect 看到的是转正后的画面
        w, h = h, w
    try:
        dur = float(data.get('format', {}).get('duration') or 0)
    except ValueError:
        dur = 0.0
    info = {'file': str(path), 'width': w, 'height': h, 'duration': round(dur, 2), 'fps': round(_fps(v.get('r_frame_rate', '0/1')), 2),
            'audio': any(s.get('codec_type') == 'audio' for s in streams), 'content': None, 'bars': None}
    if detect:
        c = detect_content(path, w, h, dur)
        if c:
            x, y, cw, ch = c
            bars = {'top': y, 'bottom': h - y - ch, 'left': x, 'right': w - x - cw}
            if all(b < min_bar for b in bars.values()):
                bars = {k: 0 for k in bars}; x = y = 0; cw, ch = w, h
            info['content'] = {'x': x, 'y': y, 'w': cw, 'h': ch}
            info['bars'] = bars
    return info


def probe_image(path: Path) -> dict:
    """读一张图片的宽高（ffprobe）。读不出来抛 ValueError。"""
    _, ffprobe = _tools()
    r = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height',
                        '-of', 'csv=p=0:s=x', str(path)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    m = re.match(r'^(\d+)x(\d+)', (r.stdout or '').strip())
    if r.returncode != 0 or not m:
        raise ValueError(f'读不出图片尺寸：{(r.stderr or "").strip()[-200:]}')
    return {'width': int(m.group(1)), 'height': int(m.group(2))}


def has_bars(info: dict) -> bool:
    return bool(info.get('bars')) and any(info['bars'].values())


def bars_hint(info: dict) -> str:
    """frames.py 等用的一句提示；没黑边或没检测就返回空串。"""
    if not has_bars(info):
        return ''
    b = info['bars']
    return '疑似黑边：' + ' '.join(f'{n} {b[k]}' for n, k in (('上', 'top'), ('下', 'bottom'), ('左', 'left'), ('右', 'right')) if b[k])


def suggestion(info: dict) -> list[str]:
    """有黑边时的处理办法：ffmpeg 裁切 + 画面里（HyperFrames/CSS）放大裁切。"""
    if not has_bars(info):
        return []
    W, H, c = info['width'], info['height'], info['content']
    cw, ch, x, y = c['w'], c['h'], c['x'], c['y']
    s = max(W / cw, H / ch)                       # 内容区放大到刚好铺满原画布所需的倍数
    left = W / 2 - (x + cw / 2) * s               # 放大后让内容区中心对准画布中心
    top = H / 2 - (y + ch / 2) * s
    return [
        f'裁掉黑边（只得到内容区，比例会变成 {cw}x{ch}）：ffmpeg -i 输入.mp4 -vf "crop={cw}:{ch}:{x}:{y}" -c:a copy 输出.mp4',
        f'裁掉后放大铺满原画布（{W}x{H}，会切掉内容区两侧一点）：ffmpeg -i 输入.mp4 -vf "crop={cw}:{ch}:{x}:{y},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}" -c:a copy 输出.mp4',
        f'不重新编码、在画面里裁：容器 {W}x{H}（或同比例）设 overflow:hidden；<video> 设 position:absolute; '
        f'width:{s * 100:.2f}%; height:{s * 100:.2f}%; left:{left / W * 100:.2f}%; top:{top / H * 100:.2f}%（放大 {s:.3f} 倍）',
        '导入工程前先处理，别把带黑边的原片直接铺满。',
    ]


def collect(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            out += sorted(f for f in pp.rglob('*') if f.is_file() and f.suffix.lower() in VIDEO_EXT and not f.name.startswith('.'))
        elif pp.is_file():
            out.append(pp)
        else:
            print(f'找不到：{p}', file=sys.stderr)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--min-bar', type=int, default=MIN_BAR)
    a = ap.parse_args()
    files = collect(a.paths)
    if not files:
        print('没找到视频文件', file=sys.stderr)
        return 1
    infos = [probe_video(f, a.min_bar) for f in files]
    if a.json:
        print(json.dumps(infos, ensure_ascii=False, indent=1))
        return 0
    base = Path(a.paths[0]) if len(a.paths) == 1 and Path(a.paths[0]).is_dir() else None
    print(f'{"文件":<28} {"分辨率":>10} {"时长":>7} {"帧率":>6} {"音轨":>4}  {"内容区域":<22} 黑边')
    for i in infos:
        name = i['file']
        if base:
            try:
                name = str(Path(i['file']).relative_to(base))
            except ValueError:
                pass
        else:
            name = Path(name).name
        if 'error' in i:
            print(f'{name:<28} {i["error"]}')
            continue
        c = i['content']
        area = f'{c["w"]}x{c["h"]} @({c["x"]},{c["y"]})' if c else '（没检测出）'
        bar = bars_hint(i).replace('疑似黑边：', '') or ('无' if c else '-')
        print(f'{name:<28} {i["width"]}x{i["height"]:>5} {i["duration"]:>6.1f}s {i["fps"]:>6.2f} {"有" if i["audio"] else "无":>4}  {area:<22} {bar}')
    for i in infos:
        if 'error' in i:
            continue
        notes = suggestion(i)
        if notes:
            print(f'\n{Path(i["file"]).name} 有黑边（{bars_hint(i)}）。处理办法：')
            for n in notes:
                print('  - ' + n)
    if any('error' not in i and not i['audio'] for i in infos):
        print('\n提示：「音轨 无」的视频没有声音。要用它的原声当口播的话请先确认。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
