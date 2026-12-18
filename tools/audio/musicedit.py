#!/usr/bin/env python3
"""配乐剪辑计算：按“配乐结构表”算每段的曲内入点，对齐小节头，倒推结尾，查接缝，出时间线和试听用的文件。

用法（入口 tools/audio/mix.sh edit）：
  mix.sh edit <结构表.json> [--out <输出目录>] [--duck <全片 duck.json>] [--track 3]

结构表（时间都是秒；start/end 是片中时间，in/song 是曲内时间；路径写绝对路径）：
{
  "end": 125.0,                       // 片长（可省，省了用最后一段的 end）
  "beatsPerBar": 4,                   // 可省，默认 4
  "segments": [
    {"name": "开场铺垫", "file": "/…/曲A.mp3", "start": 0, "end": 18.5,
     "in": 12.0,                      // 可省：入点提示，会吸附到最近的小节头；不写就自动找一个有力度的小节头
     "hit": {"film": 16.0, "song": "section:3"},   // 可省：让曲子里的这个点落在片中这个时间（入点由它倒推）
                                      //   song 可写秒数、"end"（曲子真正结束的地方）、"section:N"（第 N 段开头，见节拍表 sections）
     "join": "cut",                   // 和上一段怎么接：cut（小节头硬切）/ xfade（交叉淡化）/ gap（留静音或空隙）
     "xfade": 0.8,                    // join 是 xfade 时的淡化秒数（上一段延长这么多秒和这一段重叠）
     "gain": -20, "fadeIn": 0.3, "fadeOut": 1.0, "volume": 0.5}
  ]
}
最后一段想让曲子的结尾正好落在片尾：写 "hit": {"film": <片长>, "song": "end"}（倒推入点）。

输出（默认写在结构表旁边）：
- music_edit.json：算好的每段（入点、出点、对齐情况、调和速度）；
- music_cues.json：给 mix.sh mixdown --cues 用的 music 列表（可以并进已有 cues 出试听）；
- music_tracks.html：时间线上的 <audio> 片段（相邻两段放在两条轨上，交叉淡化能重叠）；给了 --duck 时每段带上切好的压低包络。
这里只按节拍网格和响度算；接得顺不顺，能听音频的助手自己听，不能的要用户听（docs/看和听.md）。
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import beats as bt  # noqa: E402

NOTES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
NOTES_CN = {'C': 'C', 'C#': '升C', 'D': 'D', 'Eb': '降E', 'E': 'E', 'F': 'F', 'F#': '升F', 'G': 'G', 'Ab': '降A', 'A': 'A', 'Bb': '降B', 'B': 'B'}
# Krumhansl-Kessler 调式模板
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def estimate_key(y, sr=bt.SR):
    """色度特征 + 调式模板，返回 (主音序号 0-11, 'major'|'minor', 置信度 0-1)。常见流行曲大约七成准，大小调容易混。"""
    n = 8192
    hop = n // 2
    if len(y) < n:
        return None
    frames = 1 + (len(y) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(min(frames, 2000))[:, None]
    mag = np.abs(np.fft.rfft(y[idx] * np.hanning(n), axis=1))
    freqs = np.fft.rfftfreq(n, 1 / sr)
    ok = (freqs >= 55) & (freqs <= 2000)
    pc = (np.round(12 * np.log2(freqs[ok] / 440.0)) + 9) % 12   # A=9
    frames_pc = np.zeros((mag.shape[0], 12))
    np.add.at(frames_pc.T, pc.astype(int), mag[:, ok].T)          # 每帧按音级累加幅度
    peak = frames_pc.max(axis=1, keepdims=True)
    loud = peak[:, 0] > 1e-6
    if not loud.any():
        return None
    chroma = (frames_pc[loud] / peak[loud]).mean(axis=0)            # 每帧归一后平均，响的段落不压过别的段落
    best = (-2.0, 0, 'major')
    scores = []
    for tonic in range(12):
        for mode, prof in (('major', MAJOR), ('minor', MINOR)):
            r = float(np.corrcoef(chroma, np.roll(prof, tonic))[0, 1])
            scores.append(r)
            if r > best[0]:
                best = (r, tonic, mode)
    scores.sort(reverse=True)
    conf = max(0.0, min(1.0, (scores[0] - scores[1]) * 5 + 0.3 * scores[0]))
    return best[1], best[2], round(conf, 2)


def key_name(k):
    if not k:
        return '没测出'
    return f'{NOTES_CN[NOTES[k[0]]]}{"大调" if k[1] == "major" else "小调"}'


def fifths_distance(a, b):
    """两个调在五度圈上的距离；关系大小调（如 C 大调和 A 小调）算同一位置。"""
    def pos(k):
        tonic = k[0] if k[1] == 'major' else (k[0] + 3) % 12   # 小调换成关系大调
        return (tonic * 7) % 12
    d = abs(pos(a) - pos(b))
    return min(d, 12 - d)


def musical_end(y, sr=bt.SR):
    """曲子真正结束的地方：去掉结尾的静音和极弱的尾巴（比全曲 98 百分位响度低 40 dB 以下）。"""
    win = int(0.1 * sr)
    n = len(y) // win
    if n == 0:
        return len(y) / sr
    rms = np.sqrt((y[:n * win].reshape(n, win) ** 2).mean(axis=1)) + 1e-12
    ref = np.percentile(rms, 98)
    loud = np.where(20 * np.log10(rms / ref) > -40)[0]
    return round(float((loud[-1] + 1) * win / sr), 3) if len(loud) else round(len(y) / sr, 3)


def analyse_file(path, bpb, cache):
    if path in cache:
        return cache[path]
    y = bt.decode(path)
    a = bt.analyse(y, 70, 180, bpb)
    a['musicalEnd'] = musical_end(y)
    a['key'] = estimate_key(y)
    win = int(0.5 * bt.SR)
    n = len(y) // win
    a['rms'] = (np.sqrt((y[:n * win].reshape(n, win) ** 2).mean(axis=1)) if n else np.zeros(1)).tolist()
    cache[path] = a
    return a


def nearest(arr, t):
    arr = np.asarray(arr)
    if not len(arr):
        return None
    return float(arr[np.argmin(np.abs(arr - t))])


def song_point(spec, a):
    if isinstance(spec, (int, float)):
        return float(spec)
    s = str(spec)
    if s == 'end':
        return a['musicalEnd']
    if s.startswith('section:'):
        k = int(s.split(':', 1)[1])
        secs = a['sections']
        if not 1 <= k <= len(secs):
            raise SystemExit(f'没有第 {k} 段：这首曲子分出 {len(secs)} 段（见节拍表 sections）')
        return float(secs[k - 1]['start'])
    raise SystemExit(f'hit.song 写法不对：{spec!r}（写秒数、"end" 或 "section:N"）')


def auto_in(a, dur):
    """自动找入点：从第一个“有力度”的小节头进（跳过弱引子），并优先让出点也落在小节头附近。"""
    downs = [d for d in a['downbeats'] if d + dur <= a['musicalEnd'] + 0.05]
    if not downs:
        return 0.0
    rms = np.array(a['rms'])
    ref = np.median(rms[rms > 0]) if (rms > 0).any() else 1.0
    def strong(t):
        i = int(t / 0.5)
        return rms[i:i + 4].mean() >= 0.6 * ref if i < len(rms) else False
    bar = 60.0 / a['bpm'] * a['beatsPerBar']
    cands = [d for d in downs if strong(d)] or downs
    def score(d):
        out = d + dur
        off = abs(out - nearest(a['downbeats'], out)) / bar
        return off + 0.02 * cands.index(d)   # 越早越好，出点离小节头越近越好
    return min(cands[:24], key=score)


def plan(spec, bpb_default=4):
    segs = spec.get('segments') or []
    if not segs:
        raise SystemExit('结构表里没有 segments')
    bpb = int(spec.get('beatsPerBar', bpb_default))
    cache, out, warns = {}, [], []
    film_end = float(spec.get('end', segs[-1].get('end', 0)))
    for i, s in enumerate(segs):
        name = s.get('name') or f'第{i + 1}段'
        path = Path(s['file']).expanduser()
        if not path.is_file():
            raise SystemExit(f'{name}：找不到曲子 {path}')
        start = float(s['start'])
        end = float(s.get('end', segs[i + 1]['start'] if i + 1 < len(segs) else film_end))
        if end <= start:
            raise SystemExit(f'{name}：end 要大于 start')
        a = analyse_file(str(path), bpb, cache)
        dur = end - start
        bar = 60.0 / a['bpm'] * bpb
        if s.get('hit'):
            h = s['hit']
            t_in = song_point(h['song'], a) - (float(h['film']) - start)
            how = f'倒推：曲内 {song_point(h["song"], a):.2f} 秒落在片中 {float(h["film"]):.2f} 秒'
        elif s.get('in') is not None:
            want = float(s['in'])
            t_in = nearest(a['downbeats'], want)
            t_in = want if t_in is None or abs(t_in - want) > bar / 2 else t_in
            how = f'入点 {want:.2f} 吸附到小节头 {t_in:.2f}' if abs(t_in - want) > 0.005 else '按给定入点'
        else:
            t_in = auto_in(a, dur)
            how = '自动：第一个有力度的小节头'
        t_in = round(t_in, 3)
        t_out = round(t_in + dur, 3)
        if t_in < -0.01:
            raise SystemExit(f'{name}：倒推出来入点是 {t_in:.2f} 秒（曲子前面不够长）。把这一段的 start 往后挪 {-t_in:.2f} 秒，或换更长的曲子')
        if t_out > a['end'] + 0.05:
            raise SystemExit(f'{name}：要用到曲内 {t_out:.2f} 秒，曲子只有 {a["end"]:.2f} 秒（不循环）。缩短这一段、提前入点或换曲')
        if t_out > a['musicalEnd'] + 0.3 and not (s.get('hit') and s['hit'].get('song') == 'end'):
            warns.append(f'{name}：出点 {t_out:.2f} 已过曲子真正的结尾 {a["musicalEnd"]:.2f}，末尾会是静音或余音')
        d_in = abs(t_in - nearest(a['downbeats'], t_in)) if a['downbeats'] else 0
        d_out_song = nearest(a['downbeats'], t_out)
        d_out = abs(t_out - d_out_song) if d_out_song is not None else 0
        row = dict(name=name, file=str(path), start=round(start, 3), end=round(end, 3), **{'in': t_in}, out=t_out,
                   how=how, bpm=a['bpm'], key=key_name(a['key']), keyConfidence=a['key'][2] if a['key'] else 0,
                   inOnDownbeat=d_in <= 0.06, outOnDownbeat=d_out <= 0.06, bar=round(bar, 3),
                   join=s.get('join', 'cut' if i else 'start'), xfade=float(s.get('xfade', 0) if s.get('join') == 'xfade' else 0),
                   gain=s.get('gain', -20), fadeIn=s.get('fadeIn'), fadeOut=s.get('fadeOut'), volume=s.get('volume', 0.5),
                   musicalEnd=a['musicalEnd'], _key=a['key'])
        if not row['inOnDownbeat'] and i and row['join'] == 'cut':
            d_near = nearest(a['downbeats'], t_in)
            tip = f'。入点由对齐点倒推定死了，把片中这一刀挪到 {round(start + d_near - t_in, 3):.2f} 秒（上一段的 end 跟着改），入点就落在小节头' if s.get('hit') and d_near is not None else ''
            warns.append(f'{name}：硬切进来的入点 {t_in:.2f} 不在小节头上（差 {d_in:.2f} 秒），接缝容易“跳”{tip}')
        if d_out_song is not None and not row['outOnDownbeat'] and i + 1 < len(segs) and segs[i + 1].get('join', 'cut') == 'cut':
            film_fix = round(end + (d_out_song - t_out), 3)
            warns.append(f'{name}：出点不在小节头（差 {d_out:.2f} 秒）。把片中这一刀挪到 {film_fix:.2f} 秒就落在小节头上，或者改成 xfade、用冲击声盖住接缝')
        out.append(row)
    for prev, cur in zip(out, out[1:]):
        gap = cur['start'] - prev['end']
        if gap < -0.01:
            raise SystemExit(f'{prev["name"]} 和 {cur["name"]} 在片中重叠了 {-gap:.2f} 秒：要交叉淡化请写 join:"xfade" 和 xfade 秒数，start/end 仍然首尾相接')
        if gap > 0.01 and cur['join'] != 'gap':
            warns.append(f'{prev["name"]} → {cur["name"]}：中间空了 {gap:.2f} 秒没有配乐（有意留静就把 join 写成 gap）')
        if prev['file'] != cur['file']:
            if prev['_key'] and cur['_key'] and fifths_distance(prev['_key'], cur['_key']) > 1:
                warns.append(f'{prev["name"]}（{prev["key"]}）→ {cur["name"]}（{cur["key"]}）：两首调差得远，直接接容易打架。在静音、冲击声或人声处接，或换同调/近关系调的曲（测调大约七成准）')
            ratio = max(prev['bpm'], cur['bpm']) / max(min(prev['bpm'], cur['bpm']), 1e-6)
            if min(abs(ratio - 1), abs(ratio - 2)) > 0.08:
                warns.append(f'{prev["name"]}（{prev["bpm"]:.0f} BPM）→ {cur["name"]}（{cur["bpm"]:.0f} BPM）：速度差 8% 以上，硬切会感觉“踩空”，建议 xfade 或在静音处接')
    last = out[-1]
    if abs(last['end'] - film_end) > 0.05:
        warns.append(f'最后一段在 {last["end"]:.2f} 秒结束，片长 {film_end:.2f} 秒')
    elif last['out'] < last['musicalEnd'] - 1.0 and not last.get('fadeOut'):
        warns.append(f'{last["name"]}：片尾停在曲子中间（曲内 {last["out"]:.2f}，曲子 {last["musicalEnd"]:.2f} 才结束）。'
                     f'想让音乐自然收尾就写 "hit": {{"film": {film_end}, "song": "end"}} 倒推入点；或者给 fadeOut')
    for r in out:
        r.pop('_key', None)
    return out, warns, film_end


def slice_duck(lane, t0, t1):
    """把“片中时间”的压低包络切成某一段自己的（时间从这段的起点算）。"""
    pts = lane['lanes'][0]['points']
    ts = np.array([p['t'] for p in pts]); vs = np.array([p['v'] for p in pts])
    inner = [p for p in pts if t0 < p['t'] < t1]
    keep = [{'t': 0, 'v': round(float(np.interp(t0, ts, vs)), 3)}] + [{'t': round(p['t'] - t0, 3), 'v': p['v']} for p in inner]
    keep.append({'t': round(t1 - t0, 3), 'v': round(float(np.interp(t1, ts, vs)), 3)})
    return {'version': 1, 'lanes': [{'target': 'volume', 'points': keep}]}


def outputs(rows, out_dir, duck=None, track=3):
    cues = []
    html = []
    for i, r in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        x_out = nxt['xfade'] if nxt else 0
        clip_end = r['end'] + x_out
        c = {'file': r['file'], 'start': r['start'], 'end': round(clip_end, 3), 'in': r['in'], 'gain': r['gain']}
        if r['xfade']:
            c['xfade'] = r['xfade']
        if r.get('fadeIn') is not None:
            c['fadeIn'] = r['fadeIn']
        if r.get('fadeOut') is not None:
            c['fadeOut'] = r['fadeOut']
        cues.append(c)
        fi = r['xfade'] or r.get('fadeIn') or 0
        fo = x_out or r.get('fadeOut') or 0
        attrs = [f'id="bgm-{i + 1}"', 'class="clip"', f'src="<导入后 {Path(r["file"]).name} 的路径>"',
                 f'data-start="{r["start"]}"', f'data-duration="{round(clip_end - r["start"], 3)}"',
                 f'data-media-start="{r["in"]}"', f'data-track-index="{track + (i % 2)}"', f'data-volume="{r["volume"]}"']
        if fi:
            attrs.append(f'data-fade-in="{fi}"')
        if fo:
            attrs.append(f'data-fade-out="{fo}"')
        if duck:
            attrs.append("data-automation='" + json.dumps(slice_duck(duck, r['start'], clip_end), separators=(',', ':')) + "'")
        html.append(f'<!-- {r["name"]}：曲内 {r["in"]}–{round(r["in"] + clip_end - r["start"], 3)} 秒 -->\n<audio {" ".join(attrs)}></audio>')
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'music_edit.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1) + '\n', 'utf-8')
    (out_dir / 'music_cues.json').write_text(json.dumps({'music': cues}, ensure_ascii=False, indent=1) + '\n', 'utf-8')
    (out_dir / 'music_tracks.html').write_text('\n'.join(html) + '\n', 'utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser(description='配乐剪辑计算：入点、小节对齐、倒推结尾、接缝检查')
    ap.add_argument('plan', help='配乐结构表 json')
    ap.add_argument('--out', help='输出目录（默认结构表所在目录）')
    ap.add_argument('--duck', help='全片的压低包络（episode_tracks.py 用 --bgm-start 0 生成的 duck.json），会按段切好')
    ap.add_argument('--track', type=int, default=3, help='配乐用的第一条轨号（相邻段交替用这条和下一条）')
    a = ap.parse_args(argv)
    p = Path(a.plan).expanduser()
    try:
        spec = json.loads(p.read_text('utf-8-sig'))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f'读不了结构表 {p}：{exc}')
    duck = None
    if a.duck:
        duck = json.loads(Path(a.duck).read_text('utf-8'))
        if duck.get('lanes') is None:
            raise SystemExit('--duck 不是 duck.json 格式（要有 lanes）')
    rows, warns, film_end = plan(spec)
    out_dir = Path(a.out).expanduser() if a.out else p.parent
    outputs(rows, out_dir, duck, a.track)
    print(f'配乐剪辑：{len(rows)} 段，片长 {film_end:.2f} 秒')
    for r in rows:
        flag = ('入点在小节头' if r['inOnDownbeat'] else '入点不在小节头') + '，' + ('出点在小节头' if r['outOnDownbeat'] else '出点不在小节头')
        print(f'  {r["name"]}：片中 {r["start"]:.2f}–{r["end"]:.2f}，曲内 {r["in"]:.2f}–{r["out"]:.2f}（{r["how"]}；{flag}；'
              f'{r["bpm"]:.0f} BPM，{r["key"]}，接法 {r["join"]}）《{Path(r["file"]).stem}》')
    if warns:
        print('要看的地方：')
        for w in warns:
            print('  - ' + w)
    else:
        print('没有发现接缝问题（只按节拍和响度算的，好不好听要用户听）')
    print(f'已写：{out_dir / "music_edit.json"}、{out_dir / "music_cues.json"}（试听用）、{out_dir / "music_tracks.html"}（时间线片段）')


if __name__ == '__main__':
    main()
