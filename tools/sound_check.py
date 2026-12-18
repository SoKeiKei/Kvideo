#!/usr/bin/env python3
"""声音体检（音轨 id 约定：配音 vo…，配乐 bgm…，环境声 amb…，其余算音效）：读工程 index.html 里的 <audio>，查配乐有没有定下来、有没有剪、说话时有没有压低、音效有没有乱重复。只读。

用法：python3 tools/sound_check.py <工程目录>（草稿体检 check_draft.py 会自动跑这一项）
只看时间线上的写法，不听声音：过了只说明配乐“定了、剪了、压了”；好不好听，能听音频的助手自己听，最后由用户定。
"""
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kvconfig import cfg  # noqa: E402

TAG = re.compile(r'<audio\b([^>]*)>', re.I)
ATTR = re.compile(r'([\w:-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def attrs(s):
    d = {m.group(1).lower(): (m.group(3) if m.group(3) is not None else m.group(4)) for m in ATTR.finditer(s)}
    if re.search(r'\sdata-hidden(\s|=|$)', s):
        d.setdefault('data-hidden', 'true')
    return d


def num(d, k, default=0.0):
    try:
        return float(d.get(k, default))
    except (TypeError, ValueError):
        return default


def file_dur(path):
    try:
        out = subprocess.run([cfg('ffprobe') or 'ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(path)],
                             capture_output=True, text=True, timeout=30).stdout
        return float(json.loads(out)['format']['duration'])
    except Exception:  # noqa: BLE001
        return None


def film_length(html, clips):
    m = re.search(r'data-composition-id="[^"]*"[^>]*?data-duration="([\d.]+)"', html) or \
        re.search(r'data-duration="([\d.]+)"[^>]*?data-composition-id=', html)
    end = max((c['start'] + c['dur'] for c in clips), default=0)
    return float(m.group(1)) if m else end


def sound_key(name):
    """同一个原始声音的几条变体算一个：去掉 mix.sh sfx vary 加的 _v3 尾巴（素材库里 01、02 这种是不同的录音，不合并）。"""
    stem = Path(name).stem.lower()
    stem = re.sub(r'_v\d+$', '', stem)
    return stem.strip(' _-') or stem


def check(prj):
    prj = Path(prj)
    html = (prj / 'index.html').read_text('utf-8', 'replace')
    clips = []
    for m in TAG.finditer(html):
        d = attrs(m.group(1))
        src = unquote(d.get('src', ''))
        clips.append(dict(id=d.get('id', ''), src=src, track=d.get('data-track-index', ''), name=Path(src).name, start=num(d, 'data-start'), dur=num(d, 'data-duration'),
                          media=num(d, 'data-media-start'), vol=num(d, 'data-volume', 1), hidden=d.get('data-hidden') not in (None, 'false'),
                          auto='data-automation' in d, fade_out=num(d, 'data-fade-out')))
    fails, warns = [], []
    if not clips:
        return fails, ['时间线上没有任何声音（不配乐、不配音的片子忽略这条）'], {}
    film = film_length(html, clips)
    is_vo = lambda c: c['id'].lower().startswith(('vo', 'voice', 'narr')) or '/vo' in c['src'].lower() or Path(c['src']).stem.lower() in ('vo', 'voice')
    voice = [c for c in clips if is_vo(c)]
    # 环境声 / 底噪按 id 认（amb、env、room、bed、环境）；配乐按 id 认（bgm、mus、music、配乐），都不是的按长度：≥15 秒算配乐
    AMB = ('amb', 'env', 'room', 'bed', 'atmo', 'bg-', 'noise', '环境', '底噪')
    MUS = ('bgm', 'mus', 'music', 'song', '配乐')
    is_amb = lambda c: any(k in c['id'].lower() for k in AMB)
    is_mus = lambda c: not is_vo(c) and not is_amb(c) and (any(k in c['id'].lower() for k in MUS) or c['dur'] >= 15)
    music = [c for c in clips if is_mus(c)]
    sfx = [c for c in clips if not is_vo(c) and not is_amb(c) and not is_mus(c) and not c['hidden']]
    live = [c for c in music if not c['hidden'] and c['vol'] > 0]
    hidden = [c for c in music if c['hidden'] or c['vol'] == 0]
    stats = {'配乐段': len(live), '音效': len(sfx), '环境声': len([c for c in clips if is_amb(c)])}

    if not live and film > 20:
        warns.append('没有配乐（不配乐的片子忽略）。要配就 mix.sh music find → take → fit')
    if hidden:
        warns.append(f'还留着 {len(hidden)} 条静音的配乐候选（{"、".join(c["id"] or Path(c["src"]).name for c in hidden[:4])}）：'
                     '配乐由助手直接定一首、剪好铺上，不留候选让用户挑；用户说换再换。删掉这些轨')
    # 同时响着两首（交叉淡化 2 秒以内不算）
    srcs = {}
    for c in live:
        srcs.setdefault(c['src'], []).append(c)
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            ov = min(a['start'] + a['dur'], b['start'] + b['dur']) - max(a['start'], b['start'])
            if ov > 2 and a['src'] != b['src']:
                fails.append(f'两首配乐同时响了 {ov:.0f} 秒（{Path(a["src"]).name} 和 {Path(b["src"]).name}）：只留定下的那首')
                break
    # 没剪：一条从曲子开头一直铺到片尾，片尾停在曲子中间又没淡出
    for c in live:
        f = (prj / c['src']) if c['src'] and not c['src'].startswith(('http:', 'https:')) else None
        total = file_dur(f) if f and f.exists() else None
        covers = c['dur'] >= 0.85 * film
        if total and c['media'] + c['dur'] < total - 3 and c['fade_out'] < 0.3 and c['start'] + c['dur'] >= film - 1:
            fails.append(f'配乐《{Path(c["name"]).stem}》在片尾停在曲子中间（曲内 {c["media"] + c["dur"]:.0f} 秒，曲子 {total:.0f} 秒），'
                         '没收尾也没淡出：用 mix.sh music fit 剪到片长，让曲子的结尾落在片尾')
        elif covers and c['media'] < 0.3 and len(srcs.get(c['src'], [])) == 1 and total and total > film + 10:
            warns.append(f'配乐《{Path(c["name"]).stem}》从曲子第 0 秒整条铺到底，看不出剪过：用 mix.sh music fit 从有力度的小节头进、结尾落在片尾')
    # 说话时压低
    if voice and live:
        talk = sum(c['dur'] for c in voice)
        if talk > 0.3 * film and not any(c['auto'] for c in live):
            warns.append('有口播，但配乐没有压低包络（data-automation）：说话时配乐要再压约 6 dB。'
                         'episode_tracks.py 生成 duck.json，再用 mix.sh music fit --duck 出带包络的片段')
    # 音效：同一个声音（同一个原始素材的变体算一个）用太多次
    if sfx:
        cnt = Counter(sound_key(c['name']) for c in sfx)
        limit = max(3, int(film / 60 * 3))
        many = [(n, k) for n, k in cnt.most_common() if k > limit]
        if many:
            warns.append('同一个声音用了很多次（同一素材出的变体算一个）：' + '、'.join(f'{n} ×{k}' for n, k in many[:4]) +
                         f'（{film:.0f} 秒的片子每个声音最多约 {limit} 次。变调变体听着还是同一个声音：'
                         '同一种动作出现多次，用 2–3 个不同的原始素材轮换）')
        # 同一条轨上重叠（后一条会把前一条截掉或叠成一团）
        by_track = {}
        for c in sfx:
            by_track.setdefault(c['track'], []).append(c)
        ov = 0
        for t, cs in by_track.items():
            cs.sort(key=lambda c: c['start'])
            ov += sum(1 for x, y in zip(cs, cs[1:]) if y['start'] < x['start'] + x['dur'] - 0.02)
        if ov:
            warns.append(f'同一条轨上有 {ov} 处音效重叠：重叠的放到不同轨')
        # 任意 5 秒里同时响的音效太多
        worst, at = 0, 0.0
        t = 0.0
        while t < film:
            k = sum(1 for c in sfx if c['start'] < t + 5 and c['start'] + c['dur'] > t)
            if k > worst:
                worst, at = k, t
            t += 1.0
        if worst > 8:
            warns.append(f'{at:.0f}–{at + 5:.0f} 秒里有 {worst} 个音效：同一类挤在一起听着就是“一片”，留最重要的几个')
    elif film > 20:
        warns.append('没有音效：主要画面动作（出现、转场、强调、数字跳动）要有对应的声音')
    return fails, warns, stats


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ('-h', '--help'):
        print(__doc__)
        sys.exit(0)
    f, w, st = check(sys.argv[1])
    print('声音体检：' + '，'.join(f'{k} {v}' for k, v in st.items()))
    for x in f:
        print('  ✗ ' + x)
    for x in w:
        print('  △ ' + x)
    if not f and not w:
        print('  通过（只看了时间线写法，好不好听要用户听）')
    sys.exit(1 if f else 0)


if __name__ == '__main__':
    main()
