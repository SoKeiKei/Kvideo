#!/usr/bin/env python3
"""素材盘点：一大堆素材（视频、图片）一次扫完，出共用的素材日志和接触表，给“一堆素材出多条片”用。

不复制、不改原素材，只记原路径。流程见 docs/多素材出片.md。

用法：
  python3 tools/media/inventory.py <素材目录或文件…> --out <批次目录> [--n 6] [--gap 2] [--jobs 2] [--bars]
    --out    批次目录，一般是 episodes/<频道id 或 单条影片>/_批次/<YYYYMMDD-名字>/（下划线开头，kv.py status 不当成一集）
    --n      每条视频抽几帧拼接触表（默认 6；长于 60 秒的自动加到 2 倍）
    --gap    拍摄时间相隔超过几小时算新的一场（默认 2），用来按场次分组
    --jobs   同时处理几条（默认 2；机器内存小就用 1）
    --bars   顺带查黑边（每条多跑 5 次解码，下载或 AI 生成的素材才需要）

产出（都在批次目录里）：
  inventory.json   机器读：每条素材的编号、原路径、时长、分辨率、拍摄时间、场次、音轨响度、是否 Log、接触表
  素材日志.md       人和助手看：汇总 + 一条一行的表，画面内容、景别、情绪、可用等几列留给看过接触表后填
  sheets/          每条视频一张接触表 V001.jpg…；图片每 24 张一张 P001-P024.jpg…

再跑一次（加了新素材）：已有的编号和接触表不变，只给新文件编号、补表格行；素材日志.md 里已经填的内容不会被覆盖。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kvconfig import cfg  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from probe import VIDEO_EXT, probe_video, bars_hint  # noqa: E402

IMG_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.tif', '.tiff'}
LOG_TRANSFERS = {'arib-std-b67', 'smpte2084'}   # HLG / PQ；真正的 Log（S-Log、V-Log、F-Log）多数标成 bt709 或空，要看画面
IMG_PER_SHEET = 24
LOG_NAME = '素材日志.md'
COLS = '| 编号 | 文件 | 时长 | 画幅 | 拍摄时间 | 场次 | 声音 | 接触表 | 画面内容 | 景别和运动 | 情绪 | 可用 | 备注 |'


def ff() -> tuple[str, str]:
    return cfg('ffmpeg', 'ffmpeg'), cfg('ffprobe', 'ffprobe')


def collect(paths: list[str]) -> tuple[list[Path], list[Path]]:
    vids, imgs = [], []
    for p in paths:
        pp = Path(p).expanduser()
        files = sorted(f for f in pp.rglob('*') if f.is_file()) if pp.is_dir() else [pp] if pp.is_file() else []
        if not files:
            print(f'找不到或是空目录：{p}', file=sys.stderr)
        for f in files:
            if f.name.startswith('.'):
                continue
            ext = f.suffix.lower()
            (vids if ext in VIDEO_EXT else imgs if ext in IMG_EXT else []).append(f.resolve())
    return vids, imgs


def meta(path: Path) -> dict:
    """拍摄时间、色彩传递特性、机型（有就读）。"""
    _, ffprobe = ff()
    r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format_tags:stream=codec_type,color_transfer,color_primaries',
                        '-of', 'json', str(path)], capture_output=True, text=True, errors='replace')
    try:
        d = json.loads(r.stdout or '{}')
    except ValueError:
        d = {}
    tags = {k.lower(): v for k, v in (d.get('format', {}).get('tags') or {}).items()}
    v = next((s for s in d.get('streams', []) if s.get('codec_type') == 'video'), {})
    shot = tags.get('com.apple.quicktime.creationdate') or tags.get('creation_time') or tags.get('date')
    model = tags.get('com.apple.quicktime.model') or tags.get('model') or ''
    return {'shot_at': norm_time(shot), 'transfer': v.get('color_transfer') or '', 'model': model}


def norm_time(s: str | None) -> str | None:
    if not s:
        return None
    try:
        t = datetime.fromisoformat(s.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if t.tzinfo:
        t = t.astimezone()   # 换成本机时区，方便按天和场次看
    return t.strftime('%Y-%m-%d %H:%M:%S')


def file_time(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S')


def loudness(path: Path) -> float | None:
    """整条音轨的平均响度（dB）。只解码音频，快。"""
    ffmpeg, _ = ff()
    r = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-i', str(path), '-vn', '-af', 'volumedetect', '-f', 'null', '-'],
                       capture_output=True, text=True, errors='replace')
    m = re.search(r'mean_volume:\s*(-?[\d.]+) dB', r.stderr)
    return float(m.group(1)) if m else None


def sheet_count(dur: float, n: int) -> int:
    return max(1, n * 2 if dur > 60 else n)


def sheet_times(dur: float, n: int) -> list[float]:
    """接触表每格取的时间点（秒），从左到右、从上到下。本机 ffmpeg 不支持 drawtext 时格子上没字，靠这个对时间。"""
    k = sheet_count(dur, n)
    return [round(dur * (i + 0.5) / k, 1) for i in range(k)]


def video_sheet(path: Path, dur: float, out: Path, n: int) -> bool:
    ffmpeg, _ = ff()
    n = sheet_count(dur, n)
    cols = min(n, 6)
    rows = -(-n // cols)
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            t = dur * (i + 0.5) / n
            f = f'{td}/{i:03d}.jpg'
            base = ['-v', 'error', '-ss', f'{t:.2f}', '-i', str(path), '-frames:v', '1']
            label = f'{int(t // 60)}\\:{t % 60:04.1f}'
            subprocess.run([ffmpeg, *base, '-vf', f"scale=-2:200,pad=ceil(iw/2)*2:200,drawtext=text='{label}':x=6:y=h-24:fontsize=18:"
                            "fontcolor=white:box=1:boxcolor=black@0.5", '-y', f], capture_output=True)
            if not Path(f).exists():
                subprocess.run([ffmpeg, *base, '-vf', 'scale=-2:200', '-y', f], capture_output=True)
        if not any(Path(td).glob('*.jpg')):
            return False
        r = subprocess.run([ffmpeg, '-v', 'error', '-framerate', '1', '-i', f'{td}/%03d.jpg', '-vf',
                            f'scale=-2:200,tile={cols}x{rows}:padding=3:color=black', '-frames:v', '1', '-y', str(out)],
                           capture_output=True, text=True)
        return r.returncode == 0 and out.exists()


def image_sheet(items: list[dict], out: Path) -> bool:
    ffmpeg, _ = ff()
    cols = min(len(items), 6)
    rows = -(-len(items) // cols)
    box = 'scale=240:180:force_original_aspect_ratio=decrease,pad=240:180:(ow-iw)/2:(oh-ih)/2:color=black'
    with tempfile.TemporaryDirectory() as td:
        for i, it in enumerate(items):
            f = f'{td}/{i:03d}.jpg'
            subprocess.run([ffmpeg, '-v', 'error', '-i', it['path'], '-frames:v', '1', '-vf',
                            f"{box},drawtext=text='{it['id']}':x=6:y=h-24:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.5", '-y', f],
                           capture_output=True)
            if not Path(f).exists():
                subprocess.run([ffmpeg, '-v', 'error', '-i', it['path'], '-frames:v', '1', '-vf', box, '-y', f], capture_output=True)
            if not Path(f).exists():   # 读不出的图（如本机 ffmpeg 不认 HEIC）用黑格占位，顺序不乱
                subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=240x180', '-frames:v', '1', '-y', f],
                               capture_output=True)
        r = subprocess.run([ffmpeg, '-v', 'error', '-framerate', '1', '-i', f'{td}/%03d.jpg', '-vf',
                            f'tile={cols}x{rows}:padding=3:color=black', '-frames:v', '1', '-y', str(out)], capture_output=True, text=True)
        return r.returncode == 0 and out.exists()


def scan_video(path: Path, bars: bool) -> dict:
    info = probe_video(path, detect=bars)
    if info.get('error'):
        return {'kind': 'video', 'path': str(path), 'error': info['error']}
    m = meta(path)
    it = {'kind': 'video', 'path': str(path), 'duration': info['duration'], 'width': info['width'], 'height': info['height'],
          'fps': info['fps'], 'audio': info['audio'], 'loudness': loudness(path) if info['audio'] else None,
          'shot_at': m['shot_at'], 'time_from': 'meta' if m['shot_at'] else 'file', 'transfer': m['transfer'],
          'hdr_or_log': m['transfer'] in LOG_TRANSFERS, 'model': m['model']}
    if not it['shot_at']:
        it['shot_at'] = file_time(path)
    if bars:
        it['bars'] = bars_hint(info)
    return it


def scan_image(path: Path) -> dict:
    m = meta(path)
    return {'kind': 'image', 'path': str(path), 'shot_at': m['shot_at'] or file_time(path),
            'time_from': 'meta' if m['shot_at'] else 'file', 'model': m['model']}


def assign_sessions(items: list[dict], gap_h: float) -> None:
    """按拍摄时间排序，相隔超过 gap_h 小时就算新的一场（S1、S2…）。"""
    order = sorted((it for it in items if not it.get('error')), key=lambda x: x['shot_at'])
    sid, last = 0, None
    for it in order:
        t = datetime.strptime(it['shot_at'], '%Y-%m-%d %H:%M:%S')
        if last is None or (t - last).total_seconds() > gap_h * 3600:
            sid += 1
        it['session'] = f'S{sid}'
        last = t


def fmt_dur(s: float | None) -> str:
    if not s:
        return '—'
    return f'{int(s // 60)}:{s % 60:04.1f}'


def shape(it: dict) -> str:
    if it['kind'] != 'video':
        return '图'
    w, h = it['width'], it['height']
    return f'{"竖" if h > w else "横" if w > h else "方"} {w}x{h}'


def sound(it: dict) -> str:
    if it['kind'] != 'video':
        return '—'
    if not it['audio']:
        return '无音轨'
    lv = it.get('loudness')
    if lv is None:
        return '有音轨'
    if lv < -60:
        return f'{lv:.0f}dB（几乎无声）'
    return f'{lv:.0f}dB' + ('（较响，可能有人说话或现场声）' if lv > -35 else '')


def sheet_cell(it: dict) -> str:
    s = it.get('sheet', '')
    ts = it.get('sheet_times')
    if s and ts:
        step = ts[1] - ts[0] if len(ts) > 1 else 0
        return f'{s}（{len(ts)} 格，{fmt_dur(ts[0])} 起每 {step:.1f} 秒）' if step else f'{s}（1 格）'
    return s


def row(it: dict) -> str:
    name = Path(it['path']).name.replace('|', '／')
    if it.get('error'):
        return f'| {it["id"]} | {name} | 读不出 | | | | | | {it["error"]} | | | 否 | |'
    note = '；'.join(x for x in (('HDR/HLG' if it.get('hdr_or_log') else ''), it.get('bars') or '',
                                  ('时间取自文件修改时间' if it.get('time_from') == 'file' else '')) if x)
    return (f'| {it["id"]} | {name} | {fmt_dur(it.get("duration"))} | {shape(it)} | {it["shot_at"][5:16]} | {it.get("session", "")} | '
            f'{sound(it)} | {sheet_cell(it)} |  |  |  |  | {note} |')


def summary(items: list[dict], out: Path) -> list[str]:
    ok = [i for i in items if not i.get('error')]
    vids = [i for i in ok if i['kind'] == 'video']
    imgs = [i for i in ok if i['kind'] == 'image']
    total = sum(i['duration'] for i in vids)
    lines = [f'- 视频 {len(vids)} 条，共 {fmt_dur(total)}；图片 {len(imgs)} 张；读不出 {len(items) - len(ok)} 个']
    if vids:
        v = sum(1 for i in vids if i['height'] > i['width'])
        lines.append(f'- 画幅：竖 {v} 条，横或方 {len(vids) - v} 条')
        talk = sum(1 for i in vids if (i.get('loudness') or -99) > -35)
        lines.append(f'- 声音较响的 {talk} 条（可能有人说话或现场声，要转写的先听或转写确认）；没音轨的 {sum(1 for i in vids if not i["audio"])} 条')
        hdr = sum(1 for i in vids if i.get('hdr_or_log'))
        if hdr:
            lines.append(f'- 标成 HDR/HLG 的 {hdr} 条：调色前要先转成普通画面（见 docs/实拍剪辑.md 第 6 节）')
    if ok:
        sess: dict[str, list[dict]] = {}
        for i in ok:
            sess.setdefault(i.get('session', '?'), []).append(i)
        lines.append('- 场次（按拍摄时间相隔分组）：')
        for k in sorted(sess, key=lambda s: int(s[1:]) if s[1:].isdigit() else 0):
            g = sess[k]
            ts = sorted(x['shot_at'] for x in g)
            d = sum(x.get('duration') or 0 for x in g)
            lines.append(f'  - {k}：{ts[0][:16]} 到 {ts[-1][11:16]}，{len(g)} 个（视频 {fmt_dur(d)}）')
    lines.append(f'- 接触表：`{out / "sheets"}`')
    return lines


def write_log(items: list[dict], out: Path, sources: list[str]) -> Path:
    """汇总每次重写；逐条表格保留已有内容（用户和助手填过的列），只在末尾补新文件的行。"""
    log = out / LOG_NAME
    head = ['# 素材日志', '',
            f'盘点时间：{datetime.now():%Y-%m-%d %H:%M}；素材位置（只记原路径，不复制）：' + '、'.join(f'`{s}`' for s in sources), '',
            '## 汇总', '', *summary(items, out), '']
    table_head = ['## 逐条（看过接触表后填“画面内容”到“备注”几列；可用：是 / 否 / 备用；备注写 招牌 / 插入 / 备用）', '', COLS,
                  '|' + '---|' * 13]
    old = log.read_text('utf-8') if log.exists() else ''
    if '\n## 逐条' in old:
        table = ['## 逐条' + old.split('\n## 逐条', 1)[1].rstrip('\n')]
        have = set(re.findall(r'^\| ([VP]\d{3,}) \|', old, flags=re.M))
    else:
        table, have = table_head, set()
    rows = [row(i) for i in items if i['id'] not in have]
    log.write_text('\n'.join(head + table + rows) + '\n', 'utf-8')
    return log


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--n', type=int, default=6)
    ap.add_argument('--gap', type=float, default=2.0)
    ap.add_argument('--jobs', type=int, default=2)
    ap.add_argument('--bars', action='store_true')
    a = ap.parse_args()

    out = Path(a.out).expanduser().resolve()
    sheets = out / 'sheets'
    sheets.mkdir(parents=True, exist_ok=True)
    inv_path = out / 'inventory.json'
    old = json.loads(inv_path.read_text('utf-8')) if inv_path.exists() else {'items': []}
    known = {i['path']: i for i in old.get('items', [])}

    vids, imgs = collect(a.paths)
    if not vids and not imgs:
        print('没找到视频或图片。', file=sys.stderr)
        return 1
    new_v = [p for p in vids if str(p) not in known]
    new_i = [p for p in imgs if str(p) not in known]
    print(f'找到视频 {len(vids)} 条、图片 {len(imgs)} 张；其中新的 {len(new_v)} 条视频、{len(new_i)} 张图片。')

    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        scanned_v = list(ex.map(lambda p: scan_video(p, a.bars), new_v))
        scanned_i = list(ex.map(scan_image, new_i))

    def next_id(prefix: str) -> int:
        nums = [int(i['id'][1:]) for i in known.values() if i['id'].startswith(prefix)]
        return max(nums) + 1 if nums else 1

    nv, ni = next_id('V'), next_id('P')
    for it in sorted(scanned_v, key=lambda x: (bool(x.get('error')), x.get('shot_at') or '', x['path'])):
        it['id'] = f'V{nv:03d}'; nv += 1
        known[it['path']] = it
    for it in sorted(scanned_i, key=lambda x: (x.get('shot_at') or '', x['path'])):
        it['id'] = f'P{ni:03d}'; ni += 1
        known[it['path']] = it

    todo = [it for it in scanned_v if not it.get('error')]

    def make(it: dict) -> None:
        f = sheets / f'{it["id"]}.jpg'
        if video_sheet(Path(it['path']), it['duration'], f, a.n):
            it['sheet'] = f'sheets/{f.name}'
            it['sheet_times'] = sheet_times(it['duration'], a.n)
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        list(ex.map(make, todo))

    new_imgs = sorted((it for it in scanned_i if not it.get('error')), key=lambda x: x['id'])
    for k in range(0, len(new_imgs), IMG_PER_SHEET):
        grp = new_imgs[k:k + IMG_PER_SHEET]
        name = f'{grp[0]["id"]}-{grp[-1]["id"]}.jpg'
        if image_sheet(grp, sheets / name):
            for it in grp:
                it['sheet'] = f'sheets/{name}'

    items = sorted(known.values(), key=lambda x: (x['kind'] != 'video', x['id']))
    assign_sessions(items, a.gap)
    sources = sorted(set(old.get('sources', [])) | {str(Path(p).expanduser().resolve()) for p in a.paths})
    inv_path.write_text(json.dumps({'updated': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'sources': sources,
                                    'items': items}, ensure_ascii=False, indent=1), 'utf-8')
    log = write_log(items, out, sources)
    bad = [i for i in items if i.get('error')]
    print('\n'.join(summary(items, out)))
    if bad:
        print('读不出：' + '、'.join(Path(i['path']).name for i in bad))
    print(f'已写：{log}\n      {inv_path}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
