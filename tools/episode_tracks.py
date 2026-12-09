#!/usr/bin/env python3
"""把配音阶段的输出转成工程（集目录 project/）能直接用的两样东西（只读集目录，只写 --out 目录）：

1. subs.js：window.<变量名> = [{text, start, end, keywords}]（变量名默认 KV_SUBS，用 --var 改），
   给画面里的字幕组件当 cues 用（时间已加上配音在片中的起点）。
2. duck.json：配乐的 data-automation 音量包络（人声处压低），时间按配乐 clip 自己的起点算。

用法：
  python3 tools/episode_tracks.py <集目录> --out <输出目录> [--vo-start 0] [--bgm-start 0]
        [--bgm-end 秒] [--duck 0.5] [--attack 0.12] [--release 0.4] [--merge-gap 0.6]
多段视频原声（assets/audio/clip_timings.json，由 voice.sh clips 产出；不用 vo.wav）：
  python3 tools/episode_tracks.py <集目录> --out <输出目录> --place assets/video/talk1.mp4=0.5 --place assets/video/talk2.mp4=6.0 ...
        或 --clips-placement <json>，内容 {"assets/video/talk1.mp4": 0.5, ...}（键是 clip_timings.json 里的 file，也可只写文件名；值是该段在片中的起点秒，
        即该段视频 data-start 减去它的入点）。字幕、压低包络都按“放置点 + 片段内时间”换算。
写进 index.html 时：<audio id="bgm" ... data-volume="0.5" data-automation='<duck.json 内容>'>
"""
import argparse, json
from pathlib import Path


def load_placement(a):
    """--place / --clips-placement → {片段文件: 片中起点秒}；都没给返回 None（走单条 vo.wav 的老用法）。"""
    if not a.place and not a.clips_placement:
        return None
    place = {}
    if a.clips_placement:
        raw = json.loads(Path(a.clips_placement).read_text('utf-8-sig'))
        if not isinstance(raw, dict): raise SystemExit('--clips-placement 的 json 要是 {"片段文件": 起点秒}')
        place.update({k: float(v) for k, v in raw.items()})
    for sp in a.place:
        if '=' not in sp: raise SystemExit(f'--place 要写成 <片段文件>=<秒>，现在是 {sp!r}')
        k, v = sp.rsplit('=', 1)
        try: place[k] = float(v)
        except ValueError: raise SystemExit(f'--place 的秒数不是数字：{sp!r}')
    return place


def clip_lines_and_units(audio, units, place):
    """clip_timings.json + 带 clip 的 subs_units → 各句（带 _at 放置点）、各字幕段（带 _at），按片中时间排序。"""
    cpath = audio / 'clip_timings.json'
    if not cpath.is_file(): raise SystemExit(f'找不到 {cpath}，先跑 voice.sh clips')
    clips = json.loads(cpath.read_text('utf-8'))['clips']
    def at(file):
        for k in (file, Path(file).name):
            if k in place: return place[k]
        for k, v in place.items():
            if Path(k).name == Path(file).name: return v
        raise SystemExit(f'没给片段 {file} 的放置点（--place {file}=<秒>）。已给：' + '、'.join(place))
    lines = [{**ln, '_at': at(c['file'])} for c in clips for ln in c['lines']]
    if any('clip' not in u for u in units):
        raise SystemExit('subs_units.json 里没有 clip 字段：它不是从 clip_timings 切出来的，请先跑 voice.sh subs --from-clips')
    us = [{**u, '_at': at(u['clip'])} for u in units]
    lines.sort(key=lambda l: l['start'] + l['_at']); us.sort(key=lambda u: u['t0'] + u['_at'])
    return lines, us


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('episode'); ap.add_argument('--out', required=True, help='输出目录（不是文件名）：里面写 subs.js 和 duck.json')
    ap.add_argument('--place', action='append', default=[], help='多段原声：<片段文件>=<片中起点秒>，可多次')
    ap.add_argument('--clips-placement', help='多段原声：{"<片段文件>": 片中起点秒} 的 json 文件')
    ap.add_argument('--vo-start', type=float, default=0.0, help='vo.wav 在片中的起点（秒）')
    ap.add_argument('--bgm-start', type=float, default=0.0, help='配乐 clip 的 data-start（秒）')
    ap.add_argument('--bgm-end', type=float, help='配乐 clip 结束（片中秒），不填用最后一句+3 秒')
    ap.add_argument('--duck', type=float, default=0.5, help='人声处配乐乘以这个系数（默认 0.5≈-6 dB，和文档“说话时再压约 6 dB”一致）')
    ap.add_argument('--attack', type=float, default=0.12); ap.add_argument('--release', type=float, default=0.4)
    ap.add_argument('--var', default='KV_SUBS', help='subs.js 里的全局变量名')
    ap.add_argument('--merge-gap', type=float, default=0.6, help='两句间隔小于这个就不回升')
    a = ap.parse_args()
    ep, out = Path(a.episode), Path(a.out); out.mkdir(parents=True, exist_ok=True)
    audio = ep / 'assets' / 'audio'
    units = json.loads((audio / 'subs_units.json').read_text('utf-8'))
    place = load_placement(a)
    if place is not None:
        lines, units = clip_lines_and_units(audio, units, place)
        off = lambda u: u['_at']
    else:
        lines = json.loads((audio / 'vo_timings.json').read_text('utf-8'))['lines']
        off = lambda u: a.vo_start
    cues = [{'text': u['text'], 'start': round(u['t0'] + off(u), 3), 'end': round(u['t1'] + off(u), 3),
             **({'keywords': u['keywords']} if u.get('keywords') else {})} for u in units]
    (out / 'subs.js').write_text('window.' + a.var + ' = ' + json.dumps(cues, ensure_ascii=False) + ';\n', 'utf-8')

    spans = []
    for ln in lines:
        base = ln.get('_at', a.vo_start)
        s, e = ln['start'] + base - a.bgm_start, ln['end'] + base - a.bgm_start
        # 间隔小于 merge-gap，或压低/回升的曲线会互相交叉（s-attack <= 上一段 e+release），都并成一段，保证时间点递增
        if spans and (s - spans[-1][1] < a.merge_gap or s - a.attack <= spans[-1][1] + a.release): spans[-1][1] = e
        else: spans.append([s, e])
    end = (a.bgm_end - a.bgm_start) if a.bgm_end is not None else spans[-1][1] + 3
    pts = [{'t': 0, 'v': 1}]
    for s, e in spans:
        s0 = max(0.0, s - a.attack)
        if s0 > pts[-1]['t']: pts.append({'t': round(s0, 3), 'v': 1})
        pts += [{'t': round(max(s, s0), 3), 'v': a.duck}, {'t': round(e, 3), 'v': a.duck}]
        if e + a.release < end: pts.append({'t': round(e + a.release, 3), 'v': 1})
    truncated = len(pts) > 512
    if truncated:   # 截断后补一个回到 1 的结尾点，别让配乐停在压低状态
        pts = pts[:511] + [{'t': round(pts[510]['t'] + a.release, 3), 'v': 1}]
    lane = {'version': 1, 'lanes': [{'target': 'volume', 'points': pts}]}
    (out / 'duck.json').write_text(json.dumps(lane, separators=(',', ':')), 'utf-8')
    print(f'字幕 {len(cues)} 段 → {out / "subs.js"}；人声段 {len(spans)} 个，包络 {len(pts)} 点 → {out / "duck.json"}')
    if truncated: print('提醒：包络超过 512 点被截断，请调大 --merge-gap')


if __name__ == '__main__':
    main()
