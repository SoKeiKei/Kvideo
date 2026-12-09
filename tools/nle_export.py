#!/usr/bin/env python3
"""把一集的工程（集目录 project/）导成 FCPXML 1.10 粗剪工程（Final Cut Pro 直接导入，达芬奇可导入）。
定位：给用户看整条片的结构，精剪、调色、磨皮在专业软件里做。所以——

  * 实拍一律链回原片源文件，不套 LUT、不烘任何画面处理；
  * 做：入点出点、片中位置、变速、放大和位移、叠层轨道（混合模式、不透明度）、配乐和音效、段落标记；
  * 不做：花字和文字动画、转场、稳定、调色。工程里的这些东西导出时在清单里列出来，说明没带过去。

时间线从 project/index.html 和 compositions/*.html 里读（data-start / data-duration / data-media-start /
data-track-index / data-playback-rate / data-volume，以及 CSS 里的 mix-blend-mode、opacity），不用手抄镜头表。

来源登记 project/sources.json：工程里的素材常常是“中间件”（从原片切一段、变速、放大后另存的小文件）。
中间件要链回原片，就得知道它来自哪、入点多少、速度多少，登记在这里：
  {"assets/video/w_h1.mp4": {"src": "/绝对路径/原片.MP4", "in": 12.5, "speed": 0.5,
                             "zoom": 1.2, "cx": 0.5, "cy": 0.4, "note": "说明", "role": "shot|fx", "skip": false}}
  - in：原片里的入点（秒），对应中间件的第 0 秒；speed：相对原片的速度（0.5 = 慢放一半），也可以是
    [[0, 0.8], [1, 1.6]] 这样的变速曲线（取平均，导出时提醒）；zoom/cx/cy：放大倍数和裁切中心（0–1）。
  - 没登记的素材：链工程里这份文件本身。`kv.py project import` 会自动登记原路径。

用法：python3 tools/kv.py project xml <集> [--out 文件] [--resolve]
"""
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

SOURCES = 'sources.json'
FX_HINT = re.compile(r'fx|burn|grain|dust|spark|particle|overlay|glow|leak|bokeh|flare', re.I)
BLEND = {'overlay': '14 (叠加)', 'screen': '10 (滤色)'}   # 叠加=14 来自 FCP 自己导出的样本；滤色=10 是按菜单顺序推的，没验证
STILL_EXT = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
DTD_REL = 'Contents/Frameworks/Interchange.framework/Versions/A/Resources/FCPXMLv1_10.dtd'


def find_dtd():
    """FCP 应用自带的 FCPXML 格式文件（名字随版本变，比如“Final Cut Pro Creator Studio.app”）；环境变量 KV_FCP_DTD 可指定。"""
    env = os.environ.get('KV_FCP_DTD')
    if env and Path(env).exists():
        return Path(env)
    for app in sorted(Path('/Applications').glob('Final Cut Pro*.app')):
        if (app / DTD_REL).exists():
            return app / DTD_REL
    return None


# ---------- 读工程 ----------
class _Tags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags, self.css, self.texts, self._in_style, self._skip = [], [], [], False, 0

    def handle_starttag(self, tag, attrs):
        if tag == 'style':
            self._in_style = True
        if tag in ('script', 'style', 'title', 'head'):
            self._skip += 1
        self.tags.append((tag, {k: (v if v is not None else '') for k, v in attrs}))

    def handle_endtag(self, tag):
        if tag == 'style':
            self._in_style = False
        if tag in ('script', 'style', 'title', 'head') and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_style:
            self.css.append(data)
        elif not self._skip and data.strip():
            self.texts.append(data.strip())


def parse_html(path):
    p = _Tags()
    p.feed(Path(path).read_text(encoding='utf-8', errors='replace'))
    return p


def css_rules(css_text):
    """[(类名集合, id, 属性字典)]：只认 .类 和 #id 组成的选择器（取每个选择器的最后一段）。"""
    rules = []
    for m in re.finditer(r'([^{}@]+)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', css_text, flags=re.S)):
        props = {}
        for decl in m.group(2).split(';'):
            if ':' in decl:
                k, v = decl.split(':', 1)
                props[k.strip().lower()] = v.strip()
        for sel in m.group(1).split(','):
            last = sel.strip().split()[-1] if sel.strip() else ''
            classes = set(re.findall(r'\.([\w-]+)', last))
            ids = re.findall(r'#([\w-]+)', last)
            if classes or ids:
                rules.append((classes, ids[0] if ids else None, props))
    return rules


def layer_style(attrs, rules):
    classes = set((attrs.get('class') or '').split())
    props = {}
    for cls, i, pr in rules:
        if (not cls or cls <= classes) and (i is None or i == attrs.get('id')):
            props.update(pr)
    for decl in (attrs.get('style') or '').split(';'):
        if ':' in decl:
            k, v = decl.split(':', 1)
            props[k.strip().lower()] = v.strip()
    return props


def fnum(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def zval(style):
    try:
        return int(float(style.get('z-index', 0)))
    except (TypeError, ValueError):
        return 0


def read_timeline(prj):
    """→ (总览, 图层列表, 段落列表)。图层的 start 是整片时间（秒）。
    dur 为 None 表示工程里没写时长（引擎按素材全长播，图片 3 秒），由 build 补上；
    stack 是上下顺序（引擎按 z-index 叠，一样就按文件里的先后，后写的在上）。"""
    idx = parse_html(prj / 'index.html')
    root = next((a for t, a in idx.tags if a.get('data-composition-id') and not a.get('data-composition-src')), {})
    info = dict(w=int(fnum(root.get('data-width'), 1920)), h=int(fnum(root.get('data-height'), 1080)),
                fps=fnum(root.get('data-fps'), 30), dur=fnum(root.get('data-duration'), 0))
    layers, parts, texts = [], [], list(idx.texts)

    def collect(parsed, offset, comp, rules, host=None, slot_end=None):
        for i, (tag, a) in enumerate(parsed.tags):
            if tag in ('video', 'audio', 'img') and a.get('src') and ('data-start' in a or 'data-duration' in a):
                style = layer_style(a, rules)
                stack = (zval(style), i, 0, 0) if host is None else host + (zval(style), i)
                src = a['src']
                while src.startswith('./'):
                    src = src[2:]
                layers.append(dict(
                    kind={'video': 'video', 'audio': 'audio', 'img': 'image'}[tag], src=src, id=a.get('id', ''),
                    start=offset + fnum(a.get('data-start')), dur=fnum(a.get('data-duration')) if a.get('data-duration') else None,
                    stack=stack, slot_end=slot_end, has_audio=(a.get('data-has-audio') or '').lower() == 'true',
                    media_start=fnum(a.get('data-media-start')), rate=fnum(a.get('data-playback-rate'), 1.0),
                    track=int(fnum(a.get('data-track-index'), 1)), volume=a.get('data-volume'),
                    muted='muted' in a, comp=comp, style=style,
                    fade_in=a.get('data-fade-in'), fade_out=a.get('data-fade-out')))

    base_rules = css_rules('\n'.join(idx.css))
    collect(idx, 0.0, 'main', base_rules)
    for hi, (tag, a) in enumerate(idx.tags):
        src = a.get('data-composition-src')
        if not src:
            continue
        f = prj / src
        if not f.exists():
            continue
        start = fnum(a.get('data-start'))
        name = a.get('data-composition-id') or Path(src).stem
        slot = fnum(a.get('data-duration'))
        parts.append((start, slot, name))
        sub = parse_html(f)
        texts += sub.texts
        collect(sub, start, name, base_rules + css_rules('\n'.join(sub.css)),
                host=(zval(layer_style(a, base_rules)), hi), slot_end=start + slot if slot else None)
    info['texts'] = len(texts)
    info['script_text'] = any(re.search(r'textContent|innerText|innerHTML', (prj / src).read_text(encoding='utf-8', errors='replace'))
                              for src in [a.get('data-composition-src') for _, a in idx.tags] if src and (prj / src).exists())
    return info, layers, sorted(parts)


# ---------- 来源登记 ----------
def sources_path(prj):
    return prj / SOURCES


def load_sources(prj):
    p = sources_path(prj)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except ValueError:
            sys.exit(f'{p} 不是合法的 JSON，先修好它')
    return {}


def save_sources(prj, data):
    sources_path(prj).write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def asset_key(prj, asset):
    """工程里的素材 → 登记用的名字（相对 project/，如 assets/video/a.mp4）。
    完整路径、相对当前目录的路径、相对工程的路径都认；返回 (名字, 文件在不在)。"""
    prj_r = Path(prj).resolve()
    p = Path(os.path.expanduser(str(asset)))
    cands = [p] if p.is_absolute() else [prj_r / p, Path.cwd() / p]
    for c in cands:
        try:
            rel = c.resolve().relative_to(prj_r).as_posix()
        except ValueError:
            continue
        if c.exists():
            return rel, True
    if p.is_absolute():
        try:
            return p.resolve().relative_to(prj_r).as_posix(), False
        except ValueError:
            return None, False
    key = p.as_posix()
    while key.startswith('./'):
        key = key[2:]
    return key, (prj_r / key).exists()


def register(prj, asset, **fields):
    """登记一条来源；已有的字段被新值覆盖，没提到的字段保留。"""
    data = load_sources(prj)
    key, _ = asset_key(prj, asset)
    if not key:
        sys.exit(f'{asset} 不在这一集的工程（{prj}）里：登记的是工程里的素材，原片写在 --src')
    row = data.get(key, {})
    row.update({k: v for k, v in fields.items() if v is not None})
    data[key] = row
    save_sources(prj, data)
    return key, row


def avg_speed(curve):
    """变速曲线 [[u, 速度], ...]（u = 0–1 的时间位置）→ 平均速度（梯形积分）。"""
    pts = sorted((float(u), float(s)) for u, s in curve)
    if len(pts) < 2:
        return pts[0][1] if pts else 1.0
    tot = sum((pts[i + 1][0] - pts[i][0]) * (pts[i][1] + pts[i + 1][1]) / 2 for i in range(len(pts) - 1))
    span = pts[-1][0] - pts[0][0]
    return tot / span if span else pts[0][1]


# ---------- 素材探测 ----------
def probe(path):
    ff = shutil.which('ffprobe')
    if not ff:
        sys.exit('找不到 ffprobe（ffmpeg 自带），先装 ffmpeg')
    r = subprocess.run([ff, '-v', 'error', '-show_entries',
                        'stream=codec_type,r_frame_rate,width,height,sample_rate,channels:stream_tags=timecode:format=duration',
                        '-of', 'json', str(path)], capture_output=True, text=True)
    j = json.loads(r.stdout or '{}')
    v = next((s for s in j.get('streams', []) if s['codec_type'] == 'video'), None)
    a = next((s for s in j.get('streams', []) if s['codec_type'] == 'audio'), None)
    tc = next((s['tags']['timecode'] for s in j.get('streams', []) if 'timecode' in s.get('tags', {})), None)
    dur = j.get('format', {}).get('duration')
    return dict(dur=Fraction(dur).limit_denominator(100000) if dur else Fraction(0),
                fps=Fraction(v['r_frame_rate']) if v and v.get('r_frame_rate', '0/0') != '0/0' else None,
                w=int(v['width']) if v else 0, h=int(v['height']) if v else 0, tc=tc, audio=a)


def t(frac):
    frac = Fraction(frac)
    return '0s' if frac == 0 else (f'{frac.numerator}s' if frac.denominator == 1 else f'{frac.numerator}/{frac.denominator}s')


def snap(sec, fps):
    return Fraction(round(Fraction(sec).limit_denominator(1000) * fps)) / fps


def tc_to_sec(tc, fps):
    if not tc:
        return Fraction(0)
    h, m, s, f = [int(x) for x in tc.replace(';', ':').split(':')]
    return Fraction(((h * 60 + m) * 60 + s) * round(float(fps)) + f) / fps


def file_url(path):
    return 'file://' + quote(str(Path(path).resolve()), safe='/')


def db(vol):
    return -96.0 if vol <= 0 else 20 * math.log10(vol)


# ---------- 生成 ----------
def build(ep_dir, out=None, resolve=False):
    ep = Path(ep_dir)
    prj = ep / 'project' if (ep / 'project' / 'index.html').exists() else ep
    if not (prj / 'index.html').exists():
        sys.exit(f'{ep_dir} 里没有工程（没有 project/index.html）')
    info, layers, parts = read_timeline(prj)
    sources = load_sources(prj)
    W, H = info['w'], info['h']
    fps = Fraction(info['fps']).limit_denominator(1001) if info['fps'] else Fraction(30)
    F = float(fps)
    warns, skipped = [], []

    def frames(sec):
        return round(sec * F)

    # --- 每个图层 → 一个镜头段 ---
    rows = []
    for l in layers:
        sc = dict(sources.get(l['src'], {}))
        if sc.get('skip'):
            skipped.append(f'{l["src"]}（来源登记里标了 skip）')
            continue
        proj_file = prj / l['src']
        rate = float(l['rate'] or 1.0)
        if l['dur'] is None:              # 没写时长：引擎按素材全长播（图片 3 秒）
            if l['kind'] == 'image':
                l['dur'] = 3.0
            elif proj_file.exists():
                l['dur'] = max(0.0, (float(probe(proj_file)['dur']) - l['media_start']) / rate)
                warns.append(f'{l["src"]}（{l["start"]:.2f}s）没写时长，按素材长度算 {l["dur"]:.2f} 秒')
            else:
                l['dur'] = 0.0
        end = l['start'] + l['dur']       # 超出所在段落或整片的部分引擎不放，这里也截掉
        for lim in (l.get('slot_end'), info['dur'] or None):
            if lim is not None and end > lim:
                end = lim
        l['dur'] = end - l['start']
        if l['dur'] <= 1e-6:
            continue
        orig = sc.get('src')
        if orig and not Path(orig).exists():
            warns.append(f'{l["src"]} 的原片 {orig} 找不到，改链工程里的这份')
            orig = None
        media = Path(orig) if orig else proj_file
        if not media.exists():
            warns.append(f'{l["src"]} 文件不存在，已跳过')
            continue
        # 速度 = 中间件相对原片的速度（登记的）× 工程里再加的速度（data-playback-rate）
        reg = sc.get('speed', 1.0) if orig else 1.0
        if isinstance(reg, list):
            reg = avg_speed(reg)
            warns.append(f'{l["src"]} 是变速曲线，导出取平均速度 {reg:.2f}×（FCP 里要自己重做曲线）')
        reg = float(reg) or 1.0
        spd = reg * rate
        blend = l['style'].get('mix-blend-mode', 'normal')
        role = sc.get('role')
        if not role:
            role = 'fx' if (l['kind'] == 'video' and (blend not in ('normal', '') or FX_HINT.search(l['id'] + ' ' + l['src']))) else 'shot'
        if l['kind'] == 'image':
            role = 'still'
        elif l['kind'] == 'audio':
            role = 'audio'
        # 链原片：登记的入点 + 中间件内部的 media-start（按速度折算）；链工程里的文件：media-start 就是入点
        s_in = float(sc.get('in', 0)) + l['media_start'] * reg if orig else l['media_start']
        rows.append(dict(l=l, sc=sc, media=media, spd=spd, s_in=s_in, role=role, blend=blend,
                         opacity=fnum(l['style'].get('opacity'), 1.0) or 1.0))   # CSS 里 0 多半是进场动画的起点，不当成“全透明”

    # 同一镜头在同一时刻叠了两层（比如虚化背景 + 前景），只留时间更长的一层
    keep = []
    for r in sorted(rows, key=lambda r: (r['l']['start'], r['l']['track'])):
        dup = next((k for k in keep if k['l']['src'] == r['l']['src'] and r['role'] == 'shot' and k['role'] == 'shot'
                    and abs(k['l']['start'] - r['l']['start']) < 0.01), None)
        if dup:
            if r['l']['dur'] > dup['l']['dur']:
                keep.remove(dup)
                keep.append(r)
            warns.append(f'{r["l"]["src"]} 在 {r["l"]["start"]:.2f}s 叠了两层同镜头，只导出较长的一层')
            continue
        keep.append(r)
    rows = keep

    # --- 轨道 ---
    # 画面：按工程里的上下顺序（z-index，再按文件里的先后）从下往上放；每层放在“和它时间重叠、又在它下面的层”的上一条轨，
    # 这样工程里垫在底下的背景图在 FCP 里也在底下，不会把镜头盖住；不重叠的镜头都在 1 号轨。
    placed = []
    for r in sorted((r for r in rows if r['role'] != 'audio'), key=lambda r: r['l']['stack']):
        s, e = frames(r['l']['start']), frames(r['l']['start'] + r['l']['dur'])
        r['lane'] = 1 + max([ln for (ps, pe, ln) in placed if s < pe and ps < e] or [0])
        placed.append((s, e, r['lane']))
    # 声音：-1 起往下，放进第一条不冲突的轨
    busy = {}
    for r in sorted((r for r in rows if r['role'] == 'audio'), key=lambda r: (r['l']['start'], r['l']['track'])):
        s, e = frames(r['l']['start']), frames(r['l']['start'] + r['l']['dur'])
        ln = -1
        while any(s < be and bs < e for bs, be in busy.get(ln, [])):
            ln -= 1
        busy.setdefault(ln, []).append((s, e))
        r['lane'] = ln

    # --- 资源 ---
    fmts, assets, probes = {}, {}, {}

    def fmt(w, h, f):
        key = (w, h, f)
        if key not in fmts:
            fid = f'r{len(fmts) + 1}'
            if f.denominator == 1:
                fd, tag = f'100/{int(f) * 100}s', str(int(f))
            else:
                g = 1 / f
                fd, tag = f'{g.numerator}/{g.denominator}s', '2398' if abs(float(f) - 23.976) < 0.01 else None
            nm = f' name="FFVideoFormat{h}p{tag}"' if tag and (w * 9 == h * 16 or h == 720) else ''
            fmts[key] = (fid, f'<format id="{fid}"{nm} frameDuration="{fd}" width="{w}" height="{h}" colorSpace="1-1-1 (Rec. 709)"/>')
        return fmts[key][0]

    seq_fmt = fmt(W, H, fps)
    still_fmt = f'r{len(fmts) + 1}'
    fmts[('still',)] = (still_fmt, f'<format id="{still_fmt}" name="FFVideoFormatRateUndefined" width="{W}" height="{H}" '
                                   f'colorSpace="1-1-1 (Rec. 709)"/>')

    def asset_for(path, still=False):
        key = str(path)
        if key not in assets:
            p = probes.setdefault(key, probe(path))
            aid = f'a{len(assets) + 1}'
            if still:
                f = still_fmt
            elif p['fps']:
                f = fmt(p['w'], p['h'], p['fps'])
            else:
                f = None
            start = tc_to_sec(p['tc'], p['fps']) if (resolve and p['fps']) else Fraction(0)
            assets[key] = dict(id=aid, name=Path(path).name, start=start, p=p, fmt=f, path=path, still=still)
        return assets[key]

    for r in rows:
        r['a'] = asset_for(r['media'], still=r['l']['kind'] == 'image')

    # --- 写 XML ---
    total = frames(info['dur'])
    clips = []
    for r in sorted(rows, key=lambda r: (r['lane'] < 0, r['lane'] if r['lane'] > 0 else -r['lane'], r['l']['start'])):
        l, a, p = r['l'], r['a'], r['a']['p']
        st = frames(l['start'])
        nf = max(1, frames(l['start'] + l['dur']) - st)
        if l['kind'] == 'image':
            clips.append((r, st, nf, None, None, False))
            continue
        spd = Fraction(r['spd']).limit_denominator(1000)
        src_in = snap(r['s_in'], p['fps']) if p['fps'] else Fraction(r['s_in']).limit_denominator(1000)
        src_len = Fraction(nf, 1) / fps * spd
        if p['dur'] and src_in + src_len > p['dur'] and src_in + src_len - p['dur'] <= Fraction(2, 1) / fps:
            nf = max(1, int((p['dur'] - src_in) / spd * fps))          # 只差一两帧：缩短，不动入点
            src_len = Fraction(nf, 1) / fps * spd
        elif p['dur'] and src_in + src_len > p['dur']:
            warns.append(f'{a["name"]}（{l["start"]:.2f}s）入点 {float(src_in):.2f}+{float(src_len):.2f} 超出素材长度 {float(p["dur"]):.2f}，自动前移')
            src_in = max(Fraction(0), snap(float(p['dur'] - src_len) - 0.04, p['fps'] or fps))
        clips.append((r, st, nf, src_in, src_len, abs(float(spd) - 1.0) > 1e-6))

    out_lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<!DOCTYPE fcpxml>', '<fcpxml version="1.10">', '  <resources>']
    for _, line in fmts.values():
        out_lines.append('    ' + line)
    for a in assets.values():
        p = a['p']
        if a['still']:
            out_lines.append(f'    <asset id="{a["id"]}" name={quoteattr(a["name"])} start="0s" duration="0s" hasVideo="1" format="{a["fmt"]}">')
        else:
            extra = ''
            if p['audio']:
                extra = f' hasAudio="1" audioSources="1" audioChannels="{int(p["audio"].get("channels", 2))}" audioRate="{int(p["audio"].get("sample_rate", 48000))}"'
            vid = f' hasVideo="1" format="{a["fmt"]}"' if a['fmt'] else ''
            out_lines.append(f'    <asset id="{a["id"]}" name={quoteattr(a["name"])} start="{t(a["start"])}" duration="{t(p["dur"])}"{vid}{extra}>')
        out_lines.append(f'      <media-rep kind="original-media" src="{file_url(a["path"])}"/>')
        out_lines.append('    </asset>')
    out_lines.append('  </resources>')
    title = ep.name if ep.name != 'project' else ep.parent.name
    out_lines += ['  <library>', f'    <event name={quoteattr(title)}>', f'      <project name={quoteattr(title + "_粗剪")}>',
                  f'        <sequence format="{seq_fmt}" duration="{t(Fraction(total) / fps)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
                  '          <spine>', f'            <gap name="粗剪" offset="0s" start="0s" duration="{t(Fraction(total) / fps)}">']
    fr = lambda n: t(Fraction(n) / fps)
    for (r, st, nf, src_in, src_len, retimed) in clips:
        l, a, p, sc = r['l'], r['a'], r['a']['p'], r['sc']
        name = quoteattr(Path(l['src']).stem)
        note = sc.get('note', '')
        if l['kind'] == 'image':
            out_lines.append(f'              <video ref="{a["id"]}" lane="{r["lane"]}" offset="{fr(st)}" name={name} start="0s" duration="{fr(nf)}"')
            inner = []
        else:
            start = a['start'] + src_in
            end = start + src_len
            cs = Fraction(0) if retimed else start
            role = ''
            if l['kind'] == 'audio':
                role = ' audioRole="' + ('effects' if re.search(r'sfx|音效', l['src'], re.I) else 'dialogue' if re.search(r'vo|旁白|配音|narr', l['src'], re.I) else 'music') + '"'
            fmt_attr = f' format="{a["fmt"]}"' if a['fmt'] else ''
            out_lines.append(f'              <asset-clip ref="{a["id"]}" lane="{r["lane"]}" offset="{fr(st)}" name={name} start="{t(cs)}" '
                             f'duration="{fr(nf)}"{fmt_attr} tcFormat="NDF"{role}')
            inner = []
            if retimed:
                inner += ['<timeMap>', f'  <timept time="0s" value="{t(start)}" interp="linear"/>',
                          f'  <timept time="{fr(nf)}" value="{t(end)}" interp="linear"/>', '</timeMap>']
        # 画面比例不同时：工程里 object-fit: cover（放大填满）→ FCP 的“填充”；其余按 FCP 默认“适合”（和引擎默认 contain 一样）
        sw, sh = p.get('w') or W, p.get('h') or H
        fill = l['kind'] != 'audio' and l['style'].get('object-fit', '').strip() == 'cover'
        k = (max if fill else min)(W / sw, H / sh)
        Wd, Hd = sw * k, sh * k                      # 素材放进画面后的显示大小
        if fill and abs(sw * H - sh * W) > 1:
            inner.append('<adjust-conform type="fill"/>')
        # 放大 / 位移（登记里写了 zoom、cx、cy）
        z = float(sc.get('zoom') or 1.0)
        if z > 1.0001 and l['kind'] != 'audio':
            cx, cy = sc.get('cx'), sc.get('cy')

            def clamp(c, disp, frame):
                if disp * z <= frame:
                    return 0.5
                half = frame / (2 * disp * z)
                return min(max(0.5 if c is None else c, half), 1 - half)
            cxc, cyc = clamp(cx, Wd, W), clamp(cy, Hd, H)
            dx, dy = -(cxc - 0.5) * Wd * z, (cyc - 0.5) * Hd * z
            inner.append(f'<adjust-transform position="{dx * 100 / H:.4f} {dy * 100 / H:.4f}" scale="{z:.4f} {z:.4f}"/>')
        if r['role'] == 'fx' and r['blend'] in BLEND or (r['role'] == 'fx' and r['opacity'] < 1):
            md = f' mode="{BLEND[r["blend"]]}"' if r['blend'] in BLEND else ''
            inner.append(f'<adjust-blend amount="{r["opacity"]:g}"{md}/>')
        elif r['role'] == 'fx' and r['blend'] not in ('normal', ''):
            warns.append(f'{l["src"]} 的混合模式 {r["blend"]} 没有对应写法，已按普通叠放导出，请在 FCP 里自己设')
        if l['kind'] == 'audio':
            vol = fnum(l['volume'], 1.0)
            if abs(vol - 1) > 1e-6:
                inner.append(f'<adjust-volume amount="{db(vol):.1f}dB"/>')
        elif p.get('audio') and (l['muted'] or not l['has_audio']):
            inner.append('<adjust-volume amount="-96dB"/>')      # 工程里这层不出声（引擎：没写 data-has-audio 就静音）
        elif p.get('audio'):
            vol = fnum(l['volume'], 1.0)
            if abs(vol - 1) > 1e-6:
                inner.append(f'<adjust-volume amount="{db(vol):.1f}dB"/>')
        spd_txt = '' if not retimed and abs(r['spd'] - 1) < 1e-6 else f'速度 {r["spd"] * 100:.0f}%'
        mk = '；'.join(x for x in (spd_txt, note) if x)
        if mk and l['kind'] != 'audio':
            inner.append(f'<marker start="{t(Fraction(0) if (retimed or l["kind"] == "image") else a["start"] + src_in)}" duration="{t(1 / fps)}" value={quoteattr(mk)}/>')
        closing = '/>' if not inner else '>'
        out_lines[-1] += closing
        for x in inner:
            out_lines.append('                ' + x)
        if inner:
            out_lines.append('              </video>' if l['kind'] == 'image' else '              </asset-clip>')
    # 段落标记
    for (s, d, name) in parts:
        out_lines.append(f'              <marker start="{fr(frames(s))}" duration="{t(1 / fps)}" value={quoteattr("段：" + name)}/>')
    out_lines += ['            </gap>', '          </spine>', '        </sequence>', '      </project>', '    </event>', '  </library>', '</fcpxml>']

    dest = Path(out) if out else (ep / 'review' / f'{title}_粗剪.fcpxml')
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text('\n'.join(out_lines) + '\n', encoding='utf-8')

    shots = sum(1 for r in rows if r['role'] == 'shot' and r['l']['kind'] == 'video')
    linked = sum(1 for r in rows if r['sc'].get('src') and r['media'] != prj / r['l']['src'])
    not_carried = []
    if info.get('texts'):
        not_carried.append(f'花字和文字动画（工程里有 {info["texts"]} 处文字，粗剪稿里没有；要对照就看草稿成片）')
    elif info.get('script_text'):
        not_carried.append('花字和文字动画（段落里用程序生成的字，粗剪稿里没有；要对照就看草稿成片）')
    if any(f.suffix == '.html' for f in (prj / 'compositions').glob('*.html')):
        not_carried.append('转场、逐字升起、擦入、运动模糊这类动画效果')
    return dict(out=str(dest), shots=shots, layers=len(rows), linked=linked, warns=warns, skipped=skipped,
                not_carried=not_carried, fps=float(fps), size=f'{W}x{H}', frames=total)


def validate(path):
    """有 xmllint 和 FCP 自带的格式文件就检查一遍；没有就返回 None。"""
    x, src = shutil.which('xmllint'), find_dtd()
    if not x or not src:
        return None
    with tempfile.TemporaryDirectory() as d:
        dtd = Path(d) / 'f.dtd'
        shutil.copy(src, dtd)       # 复制到没有空格的路径再检查
        r = subprocess.run([x, '--noout', '--dtdvalid', str(dtd), str(path)], capture_output=True, text=True)
    return (r.returncode == 0, (r.stderr or '').strip()[:600])


def main(ns):
    res = build(ns.dir, out=ns.out, resolve=ns.resolve)
    print(f'已导出：{res["out"]}')
    print(f'  {res["size"]} · {res["fps"]:g}fps · {res["frames"]} 帧；镜头 {res["shots"]} 个，共 {res["layers"]} 层'
          f'（其中 {res["linked"]} 个链回原片）')
    ok = validate(res['out'])
    print('  格式检查：' + ('通过' if ok and ok[0] else (f'没通过：{ok[1]}' if ok else '没检查（没找到 xmllint 或 Final Cut Pro 自带的格式文件）')))
    for w in res['warns']:
        print('  提醒：' + w)
    for s in res['skipped']:
        print('  跳过：' + s)
    for n in res['not_carried']:
        print('  没带过去：' + n)
    print('  素材文件是绝对路径链接，换电脑要保证原片路径还在；导入时不用先拉素材。')
    return 0 if not ok or ok[0] else 1
