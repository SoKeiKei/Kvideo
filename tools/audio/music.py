#!/usr/bin/env python3
"""选曲和剪曲：助手自己去找配乐、自己分析、自己定一首、自己剪好。用户不用挑，觉得不好再说换。

入口：tools/audio/mix.sh music <子命令> …（Windows 见 AGENTS.md 的替换写法）

  find   按片子的情绪和长度找曲：网上免费曲库（incompetech、Openverse）+ 本机曲库（配了 music_library 就查），
         下载候选到缓存，逐首分析（节拍清不清楚、热不热闹、有没有长时间安静、前奏多长），打分排序。
         给了 --episode 时排掉往期用过的、用户说过不喜欢的，结果写进 <集目录>/audio/选曲.json。
  take   定曲：选曲.json 里排第一（或 --rank N）的那首，曲库索引记上用在哪一集，打印署名文字。
         （find 时分析合格的网上曲子都已放进曲库 网上下载/，索引标“没用过、没听过”；不合格的下载完就删）
         用户说“换一首”：先 reject 记下原因，再 take（自动跳过被否的）。
  fit    剪曲：把定下的曲子剪到片长——从一个有力度的小节头进，曲子的结尾正好落在片尾；
         曲子太长就在小节头跳过中间一段，太短就在小节头重复一段（接缝优先放在 --cuts 给的换镜头处）。
         产出 music_edit.json / music_tracks.html（时间线片段，给了 --duck 就带压低包络）。
  reject 记下用户不喜欢的曲子和原因（local/配乐评价.jsonl），以后 find 都排掉。

情绪（--mood）：律动（讲解默认）、欢快、推进、悬疑、史诗、温情、抒情。只有“抒情”允许安静、没鼓点的曲子；
其余都要求节拍清楚、一直有动静、没有长段安静。

这里只按节拍、响度、起音密度算；能原生听音频的助手自己再听（docs/看和听.md），不能的写“没听过”。好不好听最后由用户定。
"""
import argparse
import hashlib
import json
import random
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import beats as bt  # noqa: E402
import musicedit as me  # noqa: E402
from kvconfig import cfg  # noqa: E402

UA = 'Kvideo-music/1.0 (+video tool)'
AUDIO_EXT = {'.mp3', '.wav', '.m4a', '.ogg', '.flac', '.aac'}
RATINGS = ROOT / 'local' / '配乐评价.jsonl'

# 每种情绪：incompetech 的 feel 标签（想要 / 不要）、BPM 范围、网上搜索词、是否必须有鼓点
MOODS = {
    '律动': dict(want={'Grooving', 'Bouncy', 'Driving'}, avoid={'Calming', 'Relaxed', 'Somber', 'Eerie', 'Unnerving', 'Mystical', 'Medieval'},
               bpm=(88, 132), q=['funk groove', 'hip hop instrumental', 'upbeat groove'], pulse=True),
    '欢快': dict(want={'Bright', 'Bouncy', 'Uplifting', 'Humorous'}, avoid={'Calming', 'Somber', 'Dark', 'Eerie', 'Unnerving'},
               bpm=(96, 145), q=['happy upbeat', 'cheerful ukulele', 'upbeat pop instrumental'], pulse=True),
    '推进': dict(want={'Driving', 'Intense', 'Action'}, avoid={'Calming', 'Relaxed', 'Somber'},
               bpm=(100, 160), q=['energetic rock instrumental', 'driving electronic', 'action beat'], pulse=True),
    '悬疑': dict(want={'Mysterious', 'Suspenseful', 'Dark', 'Grooving'}, avoid={'Calming', 'Relaxed', 'Bright', 'Humorous'},
               bpm=(80, 130), q=['suspense beat', 'dark hip hop instrumental', 'mystery groove'], pulse=True),
    '史诗': dict(want={'Epic', 'Intense', 'Action', 'Uplifting'}, avoid={'Calming', 'Relaxed', 'Humorous'},
               bpm=(80, 150), q=['epic cinematic', 'trailer epic', 'heroic orchestral'], pulse=True),
    '温情': dict(want={'Uplifting', 'Bright', 'Relaxed'}, avoid={'Dark', 'Eerie', 'Unnerving', 'Aggressive'},
               bpm=(80, 125), q=['warm acoustic upbeat', 'inspiring acoustic', 'feel good acoustic'], pulse=True),
    '抒情': dict(want={'Calming', 'Relaxed', 'Somber', 'Uplifting'}, avoid={'Aggressive', 'Action', 'Humorous'},
               bpm=(50, 110), q=['emotional piano', 'cinematic ambient', 'sad strings'], pulse=False),
}
VOCAL = re.compile(r'choir|vocal|voice|vox|singer|sung|chant|合唱|人声', re.I)
# 老派、带强烈年代或场景感的风格：除非片子要，否则降分
OLD_STYLE = re.compile(r'medieval|renaissance|baroque|polka|waltz|christmas|holiday|circus|ragtime|tavern|march|'
                       r'carnival|minuet|ren faire|silent film|vaudeville|western', re.I)
# 判“太安静、太平”的门槛（抒情不查），用一批人工评过的曲子标定：
# 鼓点力度 punch 最能分开——认可的 5.4–11.7（平均 8.7），嫌“想睡”和不喜欢的多在 2–5。样本少，只是保底
GATE = dict(pulse=0.30, activity=2.3, punch=5.0, quiet=0.22, gap=10.0)


# ---------- 小工具 ----------

def cache_dir():
    base = cfg('tmp_root') or str(Path.home() / '.cache')
    d = Path(base).expanduser() / 'kvideo-music'
    d.mkdir(parents=True, exist_ok=True)
    return d


def library_dir():
    lib = cfg('music_library')
    d = Path(lib).expanduser() if lib else ROOT / 'local' / '曲库'
    d.mkdir(parents=True, exist_ok=True)
    return d


def http(url, timeout=40):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def norm(s):
    return re.sub(r'[^0-9a-z一-鿿]+', '', str(s or '').lower())


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]+', '_', str(s)).strip()[:80] or 'track'


def read_jsonl(p):
    out = []
    if p.exists():
        for line in p.read_text('utf-8').splitlines():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


# ---------- 曲子分析（只用 numpy） ----------

def analyse(path):
    """返回节拍、热闹程度、安静比例、最长安静段、前奏长度、段落和响度曲线。结果按文件缓存。"""
    p = Path(path)
    key = hashlib.sha1(f'{p.resolve()}|{p.stat().st_size}|{int(p.stat().st_mtime)}'.encode()).hexdigest()
    cf = cache_dir() / 'analysis' / f'{key}.json'
    if cf.exists():
        try:
            return json.loads(cf.read_text('utf-8'))
        except ValueError:
            pass
    y = bt.decode(p)
    a = bt.analyse(y, 70, 180, 4)
    end = me.musical_end(y)
    win = int(0.5 * bt.SR)
    n = len(y) // win
    rms = np.sqrt((y[:n * win].reshape(n, win) ** 2).mean(axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    use = db[:max(1, int(end / 0.5))]
    ref = float(np.percentile(use, 95))
    quiet = use < ref - 14
    # 前奏：2 秒滑动平均第一次到“正常响度”（比峰值段低 8 dB 以内）
    sm = np.convolve(use, np.ones(4) / 4, mode='same')
    loud_i = np.where(sm >= ref - 8)[0]
    intro = float(loud_i[0] * 0.5) if len(loud_i) else end
    # 前奏之后最长的连续安静段
    gap, run = 0, 0
    for q in quiet[int(intro / 0.5):]:
        run = run + 1 if q else 0
        gap = max(gap, run)
    # 起音密度（每秒多少个明显的起音）和鼓点力度（短帧能量 95 分位比中位高几 dB：击打越分明越大）
    seg = y[int(intro * bt.SR):int(end * bt.SR)]
    mag = bt.stft_mag(seg if len(seg) > bt.N_FFT * 8 else y)
    env = bt.normalise_env(bt.flux(mag))
    fps = bt.SR / bt.HOP
    pk, _ = find_peaks(env, height=0.3, distance=max(1, int(0.06 * fps)))
    act = len(pk) / max(len(env) / fps, 1)
    fdb = 10 * np.log10((mag ** 2).sum(axis=1) + 1e-12)
    punch = float(np.percentile(fdb, 95) - np.percentile(fdb, 50))
    out = dict(bpm=a['bpm'], pulse=a['confidence'], activity=round(act, 2), punch=round(punch, 1), quiet=round(float(quiet.mean()), 3),
               gap=gap * 0.5, intro=round(intro, 1), end=end, dur=round(len(y) / bt.SR, 2),
               downbeats=a['downbeats'], sections=a['sections'], db=[round(float(v), 1) for v in db])
    cf.parent.mkdir(parents=True, exist_ok=True)
    cf.write_text(json.dumps(out), 'utf-8')
    return out


def gate(a, mood):
    """不合格的原因列表（空 = 合格）。抒情不查安静。"""
    if not MOODS[mood]['pulse']:
        return []
    why = []
    if a['pulse'] < GATE['pulse']:
        why.append(f'节拍不清楚（{a["pulse"]:.2f}）')
    if a['activity'] < GATE['activity']:
        why.append(f'太平、起音太少（每秒 {a["activity"]:.1f} 个）')
    if a.get('punch', 99) < GATE['punch']:
        why.append(f'鼓点没力度、听着平（{a["punch"]:.1f} dB）')
    if a['quiet'] > GATE['quiet']:
        why.append(f'安静的地方占 {a["quiet"]:.0%}')
    if a['gap'] > GATE['gap']:
        why.append(f'中间有 {a["gap"]:.0f} 秒安静段')
    return why


def score(a, mood, meta_fit):
    m = MOODS[mood]
    lo, hi = m['bpm']
    b = a['bpm']
    bpm_fit = 1.0 if lo <= b <= hi else max(0.0, 1 - min(abs(b - lo), abs(b - hi)) / 25)
    s = 2.0 * min(a['pulse'], 0.8) + 1.0 * min(a['activity'] / 5, 1) + 0.25 * min(a['punch'], 12) + 1.0 * bpm_fit + 0.8 * meta_fit
    s -= 1.5 * a['quiet'] + 0.05 * min(a['intro'], 20) + 0.1 * max(a['gap'] - 4, 0)
    if not m['pulse']:   # 抒情：反过来，太热闹的扣分
        s = 1.0 * bpm_fit + 0.8 * meta_fit - 0.3 * max(a['activity'] - 4, 0)
    return round(s, 3)


# ---------- 来源 ----------

def src_incompetech(mood, dur):
    cf = cache_dir() / 'incompetech.json'
    if not cf.exists() or time.time() - cf.stat().st_mtime > 7 * 86400:
        cf.write_bytes(http('https://incompetech.com/music/royalty-free/pieces.json', 60))
    m = MOODS[mood]
    out = []
    for x in json.loads(cf.read_text('utf-8')):
        feels = {f.strip() for f in (x.get('feel') or '').split(',') if f.strip()}
        try:
            mm, ss = x['length'].split(':')[-2:]
            length = int(x['length'].split(':')[0]) * 3600 * (x['length'].count(':') == 2) + int(mm) * 60 + int(ss)
            bpm = float(x.get('bpm') or 0)
        except (ValueError, KeyError, AttributeError):
            continue
        if length < max(60, dur * 0.45) or feels & m['avoid'] or not feels & m['want']:
            continue
        lo, hi = m['bpm']
        if bpm and not (lo - 8 <= bpm <= hi + 8):
            continue
        fit = len(feels & m['want']) / len(m['want'])
        inst = (x.get('instruments') or '') + ' ' + (x.get('description') or '')
        if VOCAL.search(inst):
            continue   # 带人声、合唱的不要（压在口播下面会打架）
        old = OLD_STYLE.search(inst + ' ' + (x.get('feel') or '') + ' ' + x['title'])
        if old and mood not in ('抒情', '史诗'):
            fit -= 0.5
        out.append(dict(source='incompetech', style=old.group(0) if old else '', instruments=x.get('instruments') or '', title=x['title'], author='Kevin MacLeod', length=length, bpm=bpm,
                        tags=', '.join(sorted(feels)), metaFit=round(fit, 2),
                        url='https://incompetech.com/music/royalty-free/mp3-royaltyfree/' + urllib.parse.quote(x['filename']),
                        page='https://incompetech.com/music/royalty-free/', license='CC BY 4.0',
                        license_url='https://creativecommons.org/licenses/by/4.0/',
                        attribution=f'"{x["title"]}" Kevin MacLeod (incompetech.com) Licensed under Creative Commons: '
                                    'By Attribution 4.0 License http://creativecommons.org/licenses/by/4.0/'))
    return out


def src_openverse(mood, dur, allow_sa):
    m = MOODS[mood]
    lic = 'by,cc0,pdm' + (',by-sa' if allow_sa else '')
    out, seen = [], set()
    for q in m['q']:
        url = ('https://api.openverse.org/v1/audio/?' + urllib.parse.urlencode(
            dict(q=q, category='music', license=lic, page_size=20, mature='false')))
        try:
            res = json.loads(http(url)).get('results') or []
        except Exception as exc:  # noqa: BLE001 网络问题不致命，换下一个来源
            print(f'  Openverse 搜“{q}”失败：{exc}', file=sys.stderr)
            continue
        for x in res:
            tags = {t.get('name', '') for t in x.get('tags') or []}
            length = (x.get('duration') or 0) / 1000
            if x['id'] in seen or not x.get('url') or length < max(60, dur * 0.45) or length > 600:
                continue
            if 'instrumental' not in tags and x.get('source') == 'jamendo':
                continue   # Jamendo 有“instrumental”标签才要，免得带人声
            if VOCAL.search(' '.join(tags) + ' ' + ' '.join(x.get('genres') or []) + ' ' + (x.get('title') or '')):
                continue
            seen.add(x['id'])
            speed = next((t[6:] for t in tags if t.startswith('speed_')), '')
            fit = 0.6 + (0.2 if speed in ('medium', 'high', 'veryhigh') else 0) if m['pulse'] else 0.6
            out.append(dict(source='openverse/' + x.get('source', ''), title=x.get('title') or '无题', author=x.get('creator') or '',
                            length=round(length), bpm=0, tags=', '.join(x.get('genres') or []) + (f'; speed {speed}' if speed else ''),
                            metaFit=round(fit, 2), url=x['url'], page=x.get('foreign_landing_url') or '',
                            license=f'CC {x["license"].upper()} {x.get("license_version") or ""}'.strip(),
                            license_url=x.get('license_url') or '', attribution=x.get('attribution') or ''))
    return out


def src_local(mood, dur):
    lib = cfg('music_library')
    if not lib or not Path(lib).expanduser().is_dir():
        return []
    root = Path(lib).expanduser()
    idx = {norm(r.get('file')): r for r in read_jsonl(root / 'index.jsonl')}
    m = MOODS[mood]
    want = {w.lower() for w in m['want']} | {'律动', '节奏', '欢快', '紧张', '推进', '放克', 'funk', 'groove'}
    out = []
    for f in root.rglob('*'):
        if f.suffix.lower() not in AUDIO_EXT or f.name.startswith('.'):
            continue
        rel = f.relative_to(root).as_posix()
        r = idx.get(norm(rel), {})
        tags = ' '.join(str(r.get(k) or '') for k in ('mood_tags', 'tags', 'category')) + ' ' + rel
        fit = 0.5 + 0.1 * sum(1 for w in want if w in tags.lower())
        out.append(dict(source='本机曲库', title=r.get('title') or f.stem, author=r.get('author') or r.get('creator') or '',
                        length=r.get('duration_sec') or r.get('duration') or 0, bpm=r.get('bpm') or 0, tags=tags.strip()[:80],
                        metaFit=round(min(fit, 1.0), 2), path=str(f), license=r.get('license') or '许可未写明',
                        license_url=r.get('license_url') or '', attribution=r.get('attribution') or '',
                        rating=r.get('rating') or ''))
    return out


# ---------- 排除：往期用过的、用户不喜欢的 ----------

def used_titles(ep):
    """同一频道往期（以及单条影片）credits.md 和集卡里提到的曲名。越近的集越要避开。"""
    if not ep:
        return {}
    ep = Path(ep).resolve()
    used = {}
    sibs = sorted([d for d in ep.parent.iterdir() if d.is_dir() and d != ep], key=lambda d: d.stat().st_mtime, reverse=True)
    for rank, d in enumerate(sibs):
        txt = ''
        for name in ('credits.md', 'README.md'):
            if (d / name).exists():
                txt += (d / name).read_text('utf-8', 'replace')
        used[d.name] = (rank, norm(txt))
    return used


def bad_titles():
    out = {norm(r.get('title')): r.get('why', '') for r in read_jsonl(RATINGS) if r.get('rating') == 'bad'}
    lib = cfg('music_library')
    if lib:
        for r in read_jsonl(Path(lib).expanduser() / 'index.jsonl'):
            if '不喜欢' in str(r.get('rating')) or '要求换' in str(r.get('rating')) or '想睡' in str(r.get('rating')):
                out[norm(r.get('title'))] = str(r.get('rating'))
    return out


# ---------- find ----------

def download(c):
    if c.get('path'):
        return c
    ext = '.mp3'
    f = cache_dir() / 'dl' / f'{safe_name(c["title"])}_{hashlib.sha1(c["url"].encode()).hexdigest()[:8]}{ext}'
    if not f.exists() or f.stat().st_size < 50_000:
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = http(c['url'], 120)
        except Exception as exc:  # noqa: BLE001
            c['error'] = f'下载失败：{exc}'
            return c
        if len(data) < 50_000:
            c['error'] = '下载到的文件太小'
            return c
        f.write_bytes(data)
    c['path'] = str(f)
    return c


def cmd_find(a):
    mood = a.mood
    if mood not in MOODS:
        raise SystemExit(f'不认识的情绪“{mood}”，可选：{"、".join(MOODS)}')
    ep = Path(a.episode).expanduser().resolve() if a.episode else None
    srcs = a.source.split(',')
    pool = []
    if 'incompetech' in srcs or 'all' in srcs:
        try:
            pool += src_incompetech(mood, a.dur)
        except Exception as exc:  # noqa: BLE001
            print(f'  incompetech 目录取不到：{exc}', file=sys.stderr)
    if 'openverse' in srcs or 'all' in srcs:
        pool += src_openverse(mood, a.dur, a.allow_sa)
    if 'local' in srcs or 'all' in srcs:
        pool += src_local(mood, a.dur)
    if a.q:   # 助手自己给的关键词：标题、标签里有的加分
        words = [w.lower() for w in a.q.split()]
        for c in pool:
            hay = (c['title'] + ' ' + c['tags']).lower()
            c['metaFit'] = round(min(1.0, c['metaFit'] + 0.15 * sum(w in hay for w in words)), 2)
    bad = bad_titles()
    used = used_titles(ep)
    keep, skipped = [], []
    for c in pool:
        t = norm(c['title'])
        if t in bad or '不喜欢' in str(c.get('rating', '')):
            skipped.append((c['title'], '用户说过不喜欢'))
            continue
        hit = [(r, n) for n, (r, txt) in used.items() if t and len(t) >= 4 and t in txt]
        if hit:
            r, n = min(hit)
            if r < 6:
                skipped.append((c['title'], f'往期用过（{n}）'))
                continue
            c['metaFit'] = round(c['metaFit'] - 0.3, 2)
        if '认可' in str(c.get('rating', '')):
            c['metaFit'] = round(c['metaFit'] + 0.2, 2)
        keep.append(c)
    if not keep:
        raise SystemExit('一首合适的都没找到（来源都取不到，或全被排掉了）。换个情绪或加 --source 再试')
    # 先按标签粗排，同分随机（按集名定种子：同一集重跑结果一样，不同集换着用）
    rng = random.Random(a.seed or (ep.name if ep else str(a.dur)))
    rng.shuffle(keep)
    keep.sort(key=lambda c: -c['metaFit'])
    by_src = {}
    for c in keep:
        by_src.setdefault(c['source'].split('/')[0], []).append(c)
    picks, i = [], 0
    while len(picks) < a.n and any(by_src.values()):   # 各来源轮流取，别全是一家的
        for k in list(by_src):
            if by_src[k] and len(picks) < a.n:
                picks.append(by_src[k].pop(0))
        i += 1
    print(f'情绪“{mood}”，片长 {a.dur:.0f} 秒：候选 {len(pool)} 首，排掉 {len(skipped)} 首，下载分析前 {len(picks)} 首…')
    with ThreadPoolExecutor(4) as ex:
        picks = list(ex.map(download, picks))
    rows = []
    for c in picks:
        if c.get('error'):
            print(f'  跳过《{c["title"]}》：{c["error"]}')
            continue
        try:
            an = analyse(c['path'])
        except SystemExit as exc:
            print(f'  跳过《{c["title"]}》：{exc}')
            continue
        why = gate(an, mood)
        if an['end'] < a.dur * 0.6:
            why.append(f'太短（{an["end"]:.0f} 秒，片子 {a.dur:.0f} 秒，要循环好几遍）')
        c.update(analysis={k: an[k] for k in ('bpm', 'pulse', 'activity', 'punch', 'quiet', 'gap', 'intro', 'end')},
                 score=round(score(an, mood, c['metaFit']) - (0.6 if an['end'] < a.dur else 0), 3), reject=why)
        rows.append(c)
    ok = sorted([r for r in rows if not r['reject']], key=lambda r: -r['score'])
    no = [r for r in rows if r['reject']]
    print(f'\n合格 {len(ok)} 首（按分数排）：')
    for k, r in enumerate(ok, 1):
        an = r['analysis']
        flag = (f'｜风格偏 {r["style"]}' if r.get('style') else '') + ('｜比片子短，要重复一段' if an['end'] < a.dur else '')
        print(f'  {k}. 《{r["title"]}》{r["author"]}｜{r["source"]}｜{an["bpm"]:.0f} BPM，节拍 {an["pulse"]:.2f}，'
              f'每秒起音 {an["activity"]:.1f}，鼓点力度 {an["punch"]:.1f}，安静 {an["quiet"]:.0%}，前奏 {an["intro"]:.0f} 秒，长 {an["end"]:.0f} 秒｜{r["license"]}｜分 {r["score"]}{flag}')
        if r.get('instruments'):
            print(f'       乐器：{r["instruments"]}')
    if no:
        print(f'\n不合格 {len(no)} 首：')
        for r in no:
            print(f'  ✗《{r["title"]}》：' + '；'.join(r['reject']))
    if not ok:
        print('\n没有合格的：换个 --q 关键词、换情绪，或 --n 多取几首再试')
    # 合格的移进曲库（以后本机就能找到，不用再下载）；不合格的下载文件马上删掉
    kept = 0
    for r in ok:
        if r['source'] != '本机曲库':
            r['path'] = str(keep_in_library(r, mood)); kept += 1
    for r in no:
        if r['source'] != '本机曲库' and r.get('path') and Path(r['path']).exists():
            Path(r['path']).unlink()
    if kept:
        print(f'\n合格的 {kept} 首网上曲子已放进曲库 {library_dir() / "网上下载"}（索引标“没用过、没听过”）；不合格的已删')
    skipped = list(dict.fromkeys(skipped))
    res = dict(mood=mood, dur=a.dur, date=str(date.today()), episode=ep.name if ep else '', ranked=ok, rejected=no, skipped=skipped)
    out = Path(a.out).expanduser() if a.out else (ep / 'audio' / '选曲.json' if ep else cache_dir() / '选曲.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', 'utf-8')
    print(f'\n已写 {out}。下一步：mix.sh music take {out}')


# ---------- 入库 ----------

def keep_in_library(c, mood):
    """把分析合格的网上曲子移进曲库 网上下载/，补一条索引（没用过、没听过）。返回库里的路径。"""
    src = Path(c['path'])
    if c['source'] == '本机曲库':
        return src
    lib = library_dir()
    sub = lib / '网上下载'
    sub.mkdir(parents=True, exist_ok=True)
    dest = sub / f'{safe_name(c["title"])}_{safe_name(c["author"] or "佚名")}{src.suffix}'
    if not dest.exists():
        shutil.move(str(src), dest) if src.exists() else None
    elif src.exists() and src != dest:
        src.unlink()
    idx = lib / 'index.jsonl'
    rel = dest.relative_to(lib).as_posix()
    if not any(norm(r.get('file')) == norm(rel) for r in read_jsonl(idx)):
        an = c['analysis']
        row = dict(title=c['title'], author=c['author'], file=rel, source_url=c.get('page') or c.get('url'),
                   license=c['license'], license_url=c.get('license_url', ''), attribution=c.get('attribution', ''),
                   duration_sec=round(an['end']), bpm=round(an['bpm']), mood_tags=f'{mood} {c["tags"]}',
                   analysis={k: an[k] for k in ('pulse', 'activity', 'punch', 'quiet', 'gap', 'intro')},
                   downloaded=str(date.today()), rating='', listened=False, used_in='')
        with idx.open('a', encoding='utf-8') as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + '\n')
    return dest


def mark_used(dest, episode):
    """定曲后在曲库索引那一条的 used_in 记上集名。"""
    lib = library_dir()
    idx = lib / 'index.jsonl'
    try:
        rel = Path(dest).resolve().relative_to(lib.resolve()).as_posix()
    except ValueError:
        return
    rows = read_jsonl(idx)
    hit = False
    for r in rows:
        if norm(r.get('file')) == norm(rel):
            used = [x for x in str(r.get('used_in') or '').split('、') if x]
            if episode and episode not in used:
                used.append(episode)
            r['used_in'] = '、'.join(used)
            hit = True
    if hit:
        idx.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), 'utf-8')


# ---------- take / reject ----------

def cmd_take(a):
    p = Path(a.result).expanduser()
    res = json.loads(p.read_text('utf-8'))
    bad = bad_titles()
    cands = [r for r in res.get('ranked') or [] if norm(r['title']) not in bad]
    if not cands:
        raise SystemExit('选曲结果里没有可用的了（都被否了）。重新 find，换情绪或关键词')
    if a.rank > len(cands):
        raise SystemExit(f'只有 {len(cands)} 首可用')
    c = cands[a.rank - 1]
    if not Path(c['path']).exists():
        raise SystemExit(f'找不到《{c["title"]}》的文件 {c["path"]}（被删了？）。重新 find')
    dest = keep_in_library(c, res['mood'])
    mark_used(dest, res.get('episode') or '')
    res['taken'] = dict(title=c['title'], file=str(dest), rank=a.rank, date=str(date.today()))
    p.write_text(json.dumps(res, ensure_ascii=False, indent=1) + '\n', 'utf-8')
    an = c['analysis']
    print(f'定曲：《{c["title"]}》{c["author"]}（{an["bpm"]:.0f} BPM，长 {an["end"]:.0f} 秒）')
    print(f'文件：{dest}')
    print(f'许可：{c["license"]}  {c.get("license_url", "")}')
    if c.get('attribution'):
        print(f'署名（写进 credits.md 和发布文案）：{c["attribution"]}')
    print(f'下一步：mix.sh music fit "{dest}" --dur {res["dur"]} --out <集目录>/audio [--cuts 换镜头时间…] [--duck duck.json]')


def cmd_reject(a):
    RATINGS.parent.mkdir(parents=True, exist_ok=True)
    with RATINGS.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(dict(title=a.title, rating='bad', why=a.why or '', date=str(date.today())), ensure_ascii=False) + '\n')
    print(f'记下了：《{a.title}》以后不再选（{RATINGS}）')


# ---------- fit：剪到片长 ----------

def plan_fit(an, dur, cuts=(), climax=None, land=None, talk=()):
    """返回 segments（给 musicedit.plan 用）和说明。
    思路：从一个有力度的小节头 d0 进；曲子“真正结尾”落在片尾（允许差半小节，晚了就淡出）。
    曲子长度正好 → 一段；太长 → 在小节头跳过中间；太短 → 在小节头往回跳重复一段。接缝选在换镜头处、两边响度接近的小节头。"""
    D = np.array(an['downbeats'])
    if len(D) < 8:
        raise SystemExit('这首曲子的小节头找不全（节拍不清楚），不适合自动剪')
    bar = float(np.median(np.diff(D)))
    db = np.array(an['db'])
    end = an['end']

    def lvl(t, span=2.0):
        i, j = int(max(t, 0) / 0.5), int((max(t, 0) + span) / 0.5) + 1
        seg = db[i:j]
        return float(seg.mean()) if len(seg) else -60.0

    ref = float(np.percentile(db[:int(end / 0.5)], 95))
    strong = [d for d in D if lvl(d) >= ref - 9]
    d0 = next((d for d in strong if d >= an['intro'] - 0.3), strong[0] if strong else D[0])
    if d0 > 20:   # 前奏太长，从更早的小节头进，宁可有一点前奏
        d0 = next((d for d in D if d >= min(an['intro'], 12) - 0.3), D[0])
    music_dur = land if land else dur          # 曲子的结尾落在片中这一刻（默认片尾）
    finish = _finish(an, music_dur, dur)
    secs = [s['start'] for s in an['sections']]
    # 记号：late = 到“结尾落点”那一刻曲子已经播过真正结尾几秒（>0 曲子先收住，剩余音；<0 曲子还没完，要淡出）
    # 不用剪：从某个有力度的小节头进，结尾正好落在落点（优先段落开头、越早越好）
    single = [d for d in strong if d >= d0 - 0.01 and -bar * 0.6 <= d + music_dur - end <= bar * 0.6 and d <= 45]
    if single:
        s0 = min(single, key=lambda d: (0 if secs and min(abs(d - s) for s in secs) < 0.3 else 1, d))
        return finish([dict(name='全曲', start=0, end=dur, **{'in': round(s0, 3)})], s0 + music_dur - end,
                      f'从曲内 {s0:.1f} 秒的小节头进，不用剪' + (f'；曲子最响的一段在片中 {max(an["sections"], key=lambda x: x["energy"])["start"] - s0:.1f} 秒（要求 {climax:.1f}）' if climax is not None else ''))
    # 一刀：片中 T = Dk - d0（第 k 个小节头），之后跳到曲内 Dj，Dj + (music_dur - T) ≈ end
    best = None
    for dk in D[(D > d0 + 4 * bar)]:
        T = dk - d0
        if T < 6 or T > music_dur - 6:
            continue
        want = end - (music_dur - T)
        j = int(np.argmin(np.abs(D - want)))
        dj = D[j]
        over = dj + (music_dur - T) - end      # 同上面的 late
        if over < -bar * 0.6 or over > bar * 0.6 or abs(dj - dk) < 2 * bar:
            continue
        cost = abs(lvl(dk) - lvl(dj)) * 0.5 + abs(lvl(dk - 2) - lvl(dj - 2)) * 0.3   # 接缝两边响度接近
        cost += abs(over) / bar
        if cuts:
            near = min(abs(T - c) for c in cuts)
            cost += 0 if near < 0.15 else min(near, 4) * 1.5
        if talk and any(s0 + 0.1 < T < s1 - 0.1 for s0, s1 in talk):
            cost += 2.5                          # 接缝落在说话中间：尽量挪到句间
        secs = [s['start'] for s in an['sections']]
        if secs and min(abs(dj - s) for s in secs) < 0.3:
            cost -= 0.8                         # 跳到段落开头，听着像编好的
        if climax is not None:                 # 让曲子一个“打开”的段落开头落在高潮附近
            fl = climax_land(an, d0, dk, dj, T, climax)
            cost += 2 if fl is None else min(abs(fl - climax), 15) * 0.25
        cost += 0.3 if dj < dk else 0           # 往回跳（重复）比往前跳略差
        cost += 3 if dj < d0 + 4 * bar else 0    # 别把开头前奏再放一遍
        if best is None or cost < best[0]:
            best = (cost, T, dk, dj, over)
    if best is None:
        raise SystemExit('找不到合适的接缝（曲子和片长差太多，或小节头不稳）。换一首，或用 mix.sh edit 手写结构表')
    _, T, dk, dj, over = best
    extra = []
    if cuts:
        near = min(cuts, key=lambda c: abs(T - c))
        extra.append(f'接缝离最近的换镜头 {near:.2f} 秒差 {T - near:+.2f} 秒' + ('（这首曲子的小节头和这处换镜头对不上，想对齐就把换镜头挪到接缝上）' if abs(T - near) > 0.3 else ''))
    if talk and any(s0 + 0.1 < T < s1 - 0.1 for s0, s1 in talk):
        extra.append('接缝落在说话中间（句间没有合适的小节头），用一个转场音效盖一下')
    if climax is not None:
        fl = climax_land(an, d0, dk, dj, T, climax)
        extra.append('曲子一个响的段落开头' + (f'落在片中 {fl:.1f} 秒（要求 {climax:.1f}）' if fl is not None else '没能落进片子'))
    segs = [dict(name='第一段', start=0, end=round(T, 3), **{'in': round(d0, 3)}),
            dict(name='接缝后', start=round(T, 3), end=dur, **{'in': round(dj, 3)}, join='xfade', xfade=0.06)]
    kind = '跳过' if dj > dk else '重复'
    segs_how = f'从曲内 {d0:.1f} 秒进；片中 {T:.2f} 秒在小节头接到曲内 {dj:.1f} 秒（{kind}了 {abs(dj - dk):.1f} 秒）'
    segs, how = finish(segs, over, segs_how)
    return segs, how + ''.join('；' + e for e in extra)


def climax_land(an, d0, dk, dj, T, climax):
    """响度接近最大（≥85%）的段落开头里，落在片中离 climax 最近的那个的片中时间；没有就 None。"""
    secs = an['sections']
    top = max(s['energy'] for s in secs)
    best = None
    for s in secs:
        if s['energy'] < 0.85 * top or s['start'] <= 0:
            continue
        st = s['start']
        fl = st - d0 if d0 <= st < dk else (T + st - dj if st >= dj else None)
        if fl is not None and 0 < fl and (best is None or abs(fl - climax) < abs(best - climax)):
            best = fl
    return best


def _finish(an, music_dur, dur):
    def finish(segs, late, how):
        last = segs[-1]
        if late < -0.15:     # 落点时曲子还没完：淡出
            last['fadeOut'] = round(min(2.0, max(0.8, -late + 0.5)), 2)
            how += f'；落点时曲子还差 {-late:.1f} 秒才收尾，淡出 {last["fadeOut"]} 秒'
        elif late > 0.15:
            how += f'；曲子在落点前 {late:.1f} 秒收住，之后是余音'
        else:
            how += '；曲子正好收在落点'
        if music_dur < dur - 0.05:
            how += f'（落点 {music_dur:.1f} 秒，片长 {dur:.1f} 秒）'
        # 别用到文件之外：最后一段按文件长度截短（之后没有配乐，是余音之后的空白）
        room = an['dur'] - 0.05 - last['in']
        if last['end'] - last['start'] > room:
            last['end'] = round(last['start'] + room, 3)
            last.pop('fadeOut', None)
        return segs, how
    return finish


def speech_spans(duck):
    """从 duck.json 读出说话的时间段（包络 < 1 的地方）。"""
    if not duck:
        return []
    pts = duck['lanes'][0]['points']
    spans, s0 = [], None
    for p in pts:
        if p['v'] < 0.99 and s0 is None:
            s0 = p['t']
        elif p['v'] >= 0.99 and s0 is not None:
            spans.append((s0, p['t'])); s0 = None
    if s0 is not None:
        spans.append((s0, pts[-1]['t']))
    return spans


def voice_spans(path, at=0.5, gap=0.25):
    """从配音文件找“在说话”的时间段（片中时间 = 文件内时间 + at）：比说话段低 20 dB 以上、持续 gap 秒以上的算停顿。"""
    y = bt.decode(path)
    w = int(0.02 * bt.SR)
    n = len(y) // w
    d = 20 * np.log10(np.sqrt((y[:n * w].reshape(n, w) ** 2).mean(axis=1)) + 1e-9)
    on = d > np.percentile(d, 95) - 20
    spans, s0, quiet = [], None, 0
    for i, v in enumerate(on):
        if v:
            if s0 is None:
                s0 = i
            quiet = 0
        elif s0 is not None:
            quiet += 1
            if quiet * 0.02 >= gap:
                spans.append((s0 * 0.02 + at, (i - quiet + 1) * 0.02 + at)); s0, quiet = None, 0
    if s0 is not None:
        spans.append((s0 * 0.02 + at, n * 0.02 + at))
    return spans


def active_rms_db(y, win=0.05):
    """说话段的 RMS（去掉停顿）：比 95 分位低 25 dB 以内的窗。"""
    w = int(win * bt.SR)
    n = len(y) // w
    r = np.sqrt((y[:n * w].reshape(n, w) ** 2).mean(axis=1)) + 1e-9
    d = 20 * np.log10(r)
    act = r[d > np.percentile(d, 95) - 25]
    return float(20 * np.log10(np.sqrt((act ** 2).mean())))


def used_rms_db(f, segs):
    y = bt.decode(f)
    parts = [y[int(s['in'] * bt.SR):int((s['in'] + s['end'] - s['start']) * bt.SR)] for s in segs]
    z = np.concatenate([p for p in parts if len(p)]) if parts else y
    return float(20 * np.log10(np.sqrt((z ** 2).mean()) + 1e-9))


def free_tracks(prj):
    """工程 index.html 里用过的最大轨号 + 1（配乐占两条，交替放接缝两边）。"""
    html = (Path(prj).expanduser() / 'index.html').read_text('utf-8', 'replace')
    used = [int(x) for x in re.findall(r'data-track-index="(\d+)"', html)]
    return (max(used) + 1) if used else 1


def cmd_fit(a):
    f = Path(a.file).expanduser()
    an = analyse(f)
    cuts = [float(x) for x in (a.cuts or '').replace(',', ' ').split()] if a.cuts else []
    duck = json.loads(Path(a.duck).expanduser().read_text('utf-8')) if a.duck else None
    talk = voice_spans(Path(a.voice).expanduser(), a.voice_at) if a.voice else speech_spans(duck)
    segs, how = plan_fit(an, a.dur, cuts, a.climax, a.land, talk)
    # 音量：给了配音就按配音算——没人说话时配乐比人声低 --rel dB（默认 -1：实测用户认可过的成片约为 0），说话时再由 duck 压
    note_vol = ''
    if a.volume is not None:
        vol = a.volume
    elif a.voice:
        v = active_rms_db(bt.decode(Path(a.voice).expanduser()))
        m = used_rms_db(f, segs)
        vol = float(np.clip(10 ** ((v + a.rel - m) / 20), 0.05, 1.0))
        note_vol = f'音量 {vol:.2f}：人声说话段 {v:.1f} dB，这首用到的部分 {m:.1f} dB，没人说话时配乐比人声低 {-a.rel:.0f} dB' + \
                   ('（曲子本身太轻，音量顶到 1 了，还是偏小，考虑换一首）' if vol >= 1.0 else '')
    else:
        vol = 0.5
        note_vol = '音量按默认 0.5（没给 --voice，不知道人声多响；有口播的片子请加 --voice <vo.wav>）'
    for s in segs:
        s.update(file=str(f), gain=a.gain, volume=round(vol, 3))
    segs[0]['fadeIn'] = 0.05
    spec = dict(end=a.dur, segments=segs)
    out = Path(a.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    (out / '配乐结构.json').write_text(json.dumps(spec, ensure_ascii=False, indent=1) + '\n', 'utf-8')
    rows, warns, _ = me.plan(spec)
    if a.track is not None:
        track, tnote = a.track, ''
    elif a.project:
        track = free_tracks(a.project)
        tnote = f'轨号 {track}、{track + 1}（工程里已用到 {track - 1}，接在后面）'
    else:
        track, tnote = 20, '轨号默认 20、21（没给 --project，不知道工程用了哪些轨；贴进去前确认不和别的层撞）'
    me.outputs(rows, out, duck, track)
    print(f'剪好了：{how}')
    if note_vol:
        print('  ' + note_vol)
    if tnote:
        print('  ' + tnote)
    for w in warns:
        if '已过曲子真正的结尾' in w or '片尾停在曲子中间' in w or ('最后一段在' in w and a.land):
            continue   # 结尾落点是按片尾算好的，过一点点是余音
        print('  要看：' + w)
    print(f'已写 {out / "配乐结构.json"}、{out / "music_tracks.html"}（贴进 index.html，src 换成导入后的路径）')
    if not duck:
        print('  没给 --duck：有口播的片子要先用 episode_tracks.py 生成全片 duck.json 再跑一次，说话时才会压低')
    print('接缝和收尾是按小节和响度算的：能听音频的助手自己听一遍，不能的请用户听（docs/看和听.md）')


def main(argv=None):
    ap = argparse.ArgumentParser(description='选曲和剪曲（助手自己找、自己定、自己剪）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    f = sub.add_parser('find', help='找曲、分析、排序')
    f.add_argument('--mood', default='律动', help='、'.join(MOODS))
    f.add_argument('--dur', type=float, required=True, help='片长（秒）')
    f.add_argument('--episode', help='集目录：排掉往期用过的，结果写 <集目录>/audio/选曲.json')
    f.add_argument('--q', help='额外关键词（英文，如 "funk brass"），标题标签里有的加分')
    f.add_argument('--source', default='all', help='all 或 incompetech,openverse,local 任选')
    f.add_argument('--n', type=int, default=10, help='下载分析几首（默认 10）')
    f.add_argument('--allow-sa', action='store_true', help='也要 CC BY-SA 的曲子（默认只要 CC0、CC BY）')
    f.add_argument('--seed', help='随机种子（默认按集名）')
    f.add_argument('--out', help='结果写到哪（默认见 --episode）')
    t = sub.add_parser('take', help='定曲：放进曲库、补索引、打印署名')
    t.add_argument('result', help='find 写的 选曲.json')
    t.add_argument('--rank', type=int, default=1)
    r = sub.add_parser('reject', help='记下用户不喜欢的曲子')
    r.add_argument('title')
    r.add_argument('--why', default='')
    x = sub.add_parser('fit', help='把曲子剪到片长')
    x.add_argument('file')
    x.add_argument('--dur', type=float, required=True, help='片长（秒）')
    x.add_argument('--out', required=True, help='输出目录（一般是 <集目录>/audio）')
    x.add_argument('--cuts', help='片中换镜头 / 段落切换的时间（秒，空格或逗号隔开），接缝优先放这里')
    x.add_argument('--climax', type=float, help='片子高潮在第几秒：让曲子最响的一段落在附近')
    x.add_argument('--land', type=float, help='曲子的结尾落在片中第几秒（默认片尾；片尾有落版、想让最后一下打在落版出现时就填落版时间）')
    x.add_argument('--duck', help='全片 duck.json（episode_tracks.py --bgm-start 0 --bgm-end <片长>）')
    x.add_argument('--voice', help='配音 vo.wav：按人声多响自动算配乐音量（有口播一定要给）')
    x.add_argument('--voice-at', type=float, default=0.5, help='配音在片中从第几秒开始（默认 0.5，和 vo 的 data-start 一样）')
    x.add_argument('--rel', type=float, default=-1.0, help='没人说话时配乐比人声低几 dB（默认 -1；说话时再按 duck 压）')
    x.add_argument('--project', help='工程目录：自动挑没用过的轨号')
    x.add_argument('--gain', type=float, default=-20)
    x.add_argument('--volume', type=float, help='手动指定 data-volume（给了就不自动算）')
    x.add_argument('--track', type=int, help='手动指定第一条配乐轨号')
    a = ap.parse_args(argv)
    {'find': cmd_find, 'take': cmd_take, 'reject': cmd_reject, 'fit': cmd_fit}[a.cmd](a)


if __name__ == '__main__':
    main()
