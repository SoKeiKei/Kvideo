#!/usr/bin/env python3
"""参考视频拆解：把一条本地视频拆成“拆解包”（镜头表、接触表、配色、运动、节拍、响度、转写、报告模板）。
不建工程，不联网，不改原视频。

用法：python3 tools/media/breakdown.py <视频文件> [--out 目录] [--name 名字] [--threshold 0.3] [--no-asr] [--motion]
  --out        输出目录；默认 local/参考库/<名字>/（local/ 不进 git）
  --name       拆解包名字；默认取文件名
  --threshold  场景检测阈值（0~1）；不写 = 自动：先用 0.3，镜头明显偏少再自动试 0.15（采用与否会写进“注意”）；
               手动指定则固定用它。切点漏检调低，误检（闪光、擦除转场）调高
  --no-asr     不调识别引擎
  --motion     给每个镜头做运动粗分类（要 OpenCV；没装就跳过并注明）

另外一遍低清晰度解码检出黑场、定格；音频一遍检出静音停顿。结果写进 shots.json 的 video_events / audio.silence，
并在报告模板的“运镜/转场”列预填提示。长镜头（≥6 秒）会多抽中间帧，避免运镜和字幕变化被漏掉。

产出：info.json shots.json shots_sheet_<n>.jpg overview.jpg report_template.md frames/（每镜头关键帧）
脚本会自动改用 tools/.venv 里的 Python（有 Pillow、OpenCV、numpy）。
"""
import argparse, json, os, re, statistics, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
ROOT = TOOLS.parent


def _venv_python():
    for rel in ('bin/python', 'Scripts/python.exe'):
        p = TOOLS / '.venv' / rel
        if p.exists():
            return p
    return None


# 优先用项目自己的 Python 环境（有 Pillow / OpenCV / numpy）
_vp = _venv_python()
if _vp and Path(sys.prefix).resolve() != (TOOLS / '.venv').resolve() and not os.environ.get('KV_BD_NOREEXEC'):
    os.environ['KV_BD_NOREEXEC'] = '1'
    os.execv(str(_vp), [str(_vp), '-X', 'utf8', *sys.argv])

sys.path.insert(0, str(TOOLS))
try:
    from kvconfig import cfg
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
except ImportError as exc:
    sys.exit(f'缺少依赖：{exc}。请先建 tools/.venv 并安装 tools/requirements.txt（见 docs/阶段/0-初始化.md）。')

FFMPEG, FFPROBE = cfg('ffmpeg', 'ffmpeg'), cfg('ffprobe', 'ffprobe')
ALIGN_TOL = 0.08          # 切点离最近拍点小于这个秒数算对齐
PER_SHEET = 24
COLS = 6


def die(msg):
    sys.exit(msg)


def run(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)
    except FileNotFoundError:
        die(f'找不到程序：{cmd[0]}（请在 local/config.json 里配置 ffmpeg / ffprobe）')


def probe(path):
    r = run([FFPROBE, '-v', 'error', '-show_entries',
             'format=duration,size:stream=codec_type,codec_name,width,height,avg_frame_rate,r_frame_rate,duration,nb_frames:stream_side_data=rotation:stream_tags=rotate',
             '-of', 'json', str(path)])
    try:
        j = json.loads(r.stdout)
    except ValueError:
        die('读不出视频信息：文件可能损坏，或不是视频。' + r.stderr[-200:])
    streams = j.get('streams', [])
    v = next((s for s in streams if s.get('codec_type') == 'video'), None)
    if not v:
        die('这个文件里没有画面（可能只是音频）。拆解只处理视频。')
    fps = 0.0
    for k in ('avg_frame_rate', 'r_frame_rate'):
        a, _, b = (v.get(k) or '').partition('/')
        try:
            if float(a) and float(b):
                fps = float(a) / float(b); break
        except ValueError:
            pass
    fps = fps or 30.0
    w, h = int(v.get('width') or 0), int(v.get('height') or 0)
    rot = 0
    for sd in v.get('side_data_list', []) or []:
        rot = int(sd.get('rotation', rot) or 0)
    rot = int((v.get('tags') or {}).get('rotate', rot) or 0) if not rot else rot
    if abs(rot) % 180 == 90:
        w, h = h, w
    try:
        dur = float(j['format']['duration'])
    except (KeyError, ValueError):
        die('读不出视频时长。')
    return {'duration': round(dur, 3), 'width': w, 'height': h, 'fps': round(fps, 3),
            'size_bytes': int(j['format'].get('size') or 0), 'video_codec': v.get('codec_name'),
            'has_audio': any(s.get('codec_type') == 'audio' for s in streams)}


def detect_cuts(path, thr, dur, fps=30.0):
    r = run([FFMPEG, '-hide_banner', '-nostats', '-i', str(path), '-an', '-sn',
             '-vf', f"scale=320:-2,select='gt(scene,{thr})',showinfo", '-f', 'null', '-'])
    cuts = []
    for m in re.finditer(r'pts_time:([0-9.]+)', r.stderr):
        t = float(m.group(1))
        if 2.5 / fps < t < dur - 2.5 / fps and (not cuts or t - cuts[-1] > 1e-3):
            cuts.append(round(t, 3))
    return cuts


def video_events(path, dur):
    """黑场、定格（一遍低清晰度解码）。返回 {'black': [[起,止]…], 'freeze': [[起,止]…]}。
    定格：画面几乎不变超过 0.5 秒（静帧、PPT 式画面、卡住）；黑场：全黑 0.04 秒以上（闪黑转场、片头片尾）。"""
    r = run([FFMPEG, '-hide_banner', '-nostats', '-i', str(path), '-an', '-sn', '-vf',
             'scale=320:-2,blackdetect=d=0.04:pix_th=0.10,freezedetect=n=-50dB:d=0.5', '-f', 'null', '-'])
    black = [[round(float(a), 3), round(float(b), 3)] for a, b in re.findall(r'black_start:([0-9.]+)\s+black_end:([0-9.]+)', r.stderr)]
    freeze, cur = [], None
    for kind, val in re.findall(r'freeze_(start|end):\s*([0-9.]+)', r.stderr):
        if kind == 'start':
            cur = float(val)
        elif cur is not None:
            freeze.append([round(cur, 3), round(float(val), 3)]); cur = None
    if cur is not None:                      # 定格一直持续到片尾
        freeze.append([round(cur, 3), round(dur, 3)])
    return {'black': black, 'freeze': freeze}


def overlap(iv, a, b):
    return sum(max(0.0, min(e, b) - max(s, a)) for s, e in iv)


def grab(path, t, out, height):
    run([FFMPEG, '-v', 'error', '-ss', f'{max(0.0, t):.4f}', '-i', str(path), '-frames:v', '1',
         '-vf', f'scale=-2:{height}', '-q:v', '3', '-y', str(out)])
    return Path(out).exists()


_font_cache = {}


def font(size):
    if size not in _font_cache:
        f = None
        for name in ('DejaVuSans-Bold.ttf', 'Arial Bold.ttf', 'Arial.ttf', 'Helvetica.ttc'):
            try:
                f = ImageFont.truetype(name, size); break
            except OSError:
                pass
        if f is None:
            try:
                f = ImageFont.load_default(size)
            except TypeError:
                f = ImageFont.load_default()
        _font_cache[size] = f
    return _font_cache[size]


def sheet(items, out, cell_h):
    """items: [(图片路径, 标注)]，拼成 COLS 列的接触表，标注写在每格左下角。"""
    imgs = [(Image.open(p).convert('RGB'), lab) for p, lab in items]
    cw = max(i.width for i, _ in imgs); ch = max(i.height for i, _ in imgs)
    rows = -(-len(imgs) // COLS)
    pad = 4
    canvas = Image.new('RGB', (COLS * (cw + pad) + pad, rows * (ch + pad) + pad), (0, 0, 0))
    d = ImageDraw.Draw(canvas)
    fs = max(12, cell_h // 16)
    for k, (im, lab) in enumerate(imgs):
        x, y = pad + (k % COLS) * (cw + pad), pad + (k // COLS) * (ch + pad)
        canvas.paste(im, (x, y))
        box = d.textbbox((0, 0), lab, font=font(fs))
        tw, th = box[2] - box[0], box[3] - box[1]
        d.rectangle([x, y + im.height - th - 8, x + tw + 10, y + im.height], fill=(0, 0, 0))
        d.text((x + 5, y + im.height - th - 6 - box[1]), lab, fill=(255, 255, 255), font=font(fs))
    canvas.save(out, quality=88)


def dominant(img_path):
    im = Image.open(img_path).convert('RGB')
    small = im.resize((64, 64))
    q = small.quantize(5, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    cols = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in cols)
    out = [{'hex': '#%02x%02x%02x' % tuple(pal[i * 3:i * 3 + 3]), 'share': round(c / total, 2)} for c, i in cols[:3]]
    arr = np.asarray(small, dtype=float)
    luma = float((0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]).mean() / 255)
    return out, round(luma, 2)


# ---------------- 运动（OpenCV 可选） ----------------

def motion_of_shot(path, s, e, fps, cv2):
    """在镜头中段取若干对相邻帧，算整体平移、缩放（径向发散）和残余运动，粗分类。简化版光流，只作粗判。"""
    n_frames = int(round((e - s) * fps))
    if n_frames < 5:
        return {'class': '过短，未判断'}
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return {'class': '无法打开视频，未判断'}
    first = int(round(s * fps)) + 2           # 避开切点附近的转场
    last = int(round(e * fps)) - 3
    if last - first < 2:
        first, last = int(round(s * fps)), int(round(e * fps)) - 2
    pairs = max(1, min(12, last - first))
    starts = sorted({int(first + (last - first) * k / max(1, pairs)) for k in range(pairs)})
    rows = []
    for f0 in starts:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f0)
        ok1, a = cap.read(); ok2, b = cap.read()
        if not (ok1 and ok2):
            continue
        g = [cv2.cvtColor(cv2.resize(x, (160, max(2, int(160 * x.shape[0] / x.shape[1])))), cv2.COLOR_BGR2GRAY) for x in (a, b)]
        flow = cv2.calcOpticalFlowFarneback(g[0], g[1], None, 0.5, 3, 15, 3, 5, 1.2, 0)
        H, W = g[0].shape
        mdx, mdy = float(np.median(flow[..., 0])), float(np.median(flow[..., 1]))
        yy, xx = np.mgrid[0:H, 0:W]
        rx, ry = xx - W / 2, yy - H / 2
        r2 = rx ** 2 + ry ** 2 + 1e-6
        div = float(((flow[..., 0] * rx + flow[..., 1] * ry) / r2).mean())
        resid = float(np.hypot(flow[..., 0] - mdx, flow[..., 1] - mdy).mean())
        rows.append((mdx, mdy, div, resid))
    cap.release()
    if not rows:
        return {'class': '无法读帧，未判断'}
    a = np.array(rows)
    W = 160.0
    pan = float(np.hypot(np.median(a[:, 0]), np.median(a[:, 1])) / W * fps)     # 整体平移，画面宽度/秒
    zoom = float(np.median(a[:, 2]) * fps)                                       # 缩放率，1/秒
    resid = float(a[:, 3].mean() / W * fps)                                      # 局部/物体运动
    amp = float(np.hypot(a[:, 0], a[:, 1]).mean() / W * fps)
    flips = 0
    for c in (0, 1):
        sg = np.sign(a[:, c][np.abs(a[:, c]) > 0.02])
        flips += int((sg[1:] != sg[:-1]).sum()) if len(sg) > 1 else 0
    jitter = len(a) >= 4 and flips >= len(a) * 0.5 and amp > 0.02 and pan < amp * 0.6
    if jitter:
        cls = '抖动'
    elif max(pan, abs(zoom) * 2, resid) > 0.6:
        cls = '快速运动'
    elif max(pan, abs(zoom) * 2) > 0.04:
        cls = '慢推拉/慢摇'
    elif resid > 0.08:
        cls = '画面内有运动（镜头不动）'
    else:
        cls = '静止'
    return {'class': cls, 'pan_width_per_s': round(pan, 3), 'zoom_per_s': round(zoom, 3),
            'local_motion_width_per_s': round(resid, 3), 'samples': len(a)}


# ---------------- 声音 ----------------

def audio_analysis(path, info, cuts, work):
    res = {'has_audio': False}
    if not info['has_audio']:
        return res
    wav = work / 'audio.wav'
    run([FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', '22050', '-c:a', 'pcm_s16le', '-y', str(wav)])
    if not wav.exists() or wav.stat().st_size < 1000:
        return res
    res['has_audio'] = True
    # 响度
    r = run([FFMPEG, '-hide_banner', '-nostats', '-i', str(path), '-map', '0:a:0', '-af',
             'silencedetect=n=-35dB:d=0.3,ebur128=peak=true', '-f', 'null', '-'])
    res['silence'] = silence_stats(r.stderr, info['duration'])
    tail = r.stderr[r.stderr.rfind('Summary:'):] if 'Summary:' in r.stderr else ''
    m = re.search(r'I:\s*(-?[0-9.]+)\s*LUFS', tail); res['lufs'] = float(m.group(1)) if m else None
    m = re.search(r'Peak:\s*(-?[0-9.]+)\s*dBFS', tail); res['true_peak_db'] = float(m.group(1)) if m else None
    # 声音突变密度
    raw = run_bytes([FFMPEG, '-v', 'error', '-i', str(wav), '-f', 's16le', '-'])
    y = np.frombuffer(raw, dtype='<i2').astype(float) / 32768
    hop = 441                                           # 20ms
    nfr = len(y) // hop
    if nfr > 10:
        rms = np.sqrt((y[:nfr * hop].reshape(nfr, hop) ** 2).mean(axis=1)) + 1e-9
        db = 20 * np.log10(rms)
        cnt, last = 0, -99
        for i in range(5, nfr):
            if db[i] > -45 and db[i] - np.median(db[i - 5:i]) > 9 and i - last >= 4:
                cnt += 1; last = i
        res['onsets'] = cnt
        res['onset_density_per_s'] = round(cnt / (len(y) / 22050), 2)
    # 节拍
    td = work / 'beats'
    r = subprocess.run([sys.executable, '-X', 'utf8', str(TOOLS / 'audio' / 'beats.py'), str(wav), str(td)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    bj = td / 'beats.json'
    if r.returncode == 0 and bj.exists():
        b = json.loads(bj.read_text('utf-8'))
        beats = b.get('beats', [])
        res.update(bpm=round(float(b['bpm']), 1), beat_confidence=round(float(b.get('confidence', 0)), 2), beats_count=len(beats))
        if cuts and beats:
            near = [min(abs(c - x) for x in beats) for c in cuts]
            ok = sum(1 for d in near if d < ALIGN_TOL)
            res.update(cuts_aligned=ok, cuts_total=len(cuts), cut_beat_align_ratio=round(ok / len(cuts), 2),
                       cut_beat_distances=[round(d, 3) for d in near])
        if res['beat_confidence'] < 0.35:
            res['beat_note'] = '节拍把握不大（可能是口播为主或没有明显节拍），BPM 和对拍比例仅供参考'
    else:
        res['beat_note'] = '节拍分析失败：' + (r.stderr or r.stdout)[-160:].strip()
    return res


def silence_stats(log, dur):
    """从 silencedetect 日志算停顿：静音 ≥0.3 秒算一次停顿。有配乐垫底时测不到停顿，只作粗估。"""
    iv, cur = [], None
    for kind, val in re.findall(r'silence_(start|end):\s*(-?[0-9.]+)', log):
        if kind == 'start':
            cur = max(0.0, float(val))
        elif cur is not None:
            iv.append([round(cur, 3), round(float(val), 3)]); cur = None
    if cur is not None:
        iv.append([round(cur, 3), round(dur, 3)])
    total = sum(e - s for s, e in iv)
    out = {'pause_count': len(iv), 'silent_s': round(total, 2), 'silent_ratio': round(total / dur, 2) if dur else None,
           'avg_pause_s': round(total / len(iv), 2) if iv else 0, 'long_pauses_ge_0.8s': sum(1 for s, e in iv if e - s >= 0.8),
           'intervals': iv[:60]}
    if not iv:
        out['note'] = '没检测到 0.3 秒以上的静音：连续口播，或有配乐/环境声垫底（此时测不到停顿）'
    return out


def run_bytes(cmd):
    try:
        return subprocess.run(cmd, capture_output=True).stdout
    except FileNotFoundError:
        die(f'找不到程序：{cmd[0]}')


def asr_analysis(wav_src, work, out, dur):
    eng_dir = ROOT / 'local' / 'asr_engines'
    engines = sorted(p.name for p in eng_dir.iterdir() if p.is_dir()) if eng_dir.is_dir() else []
    if not engines:
        return {'status': 'not_available',
                'note': '未转写：可让能听音频的助手转写，或按 docs/接入指引.md 接识别引擎'}
    out_json = out / 'transcript.json'
    r = subprocess.run([sys.executable, '-X', 'utf8', str(TOOLS / 'voice' / 'voiceover.py'), 'transcribe', str(wav_src),
                        '--engine', engines[0], '--out', str(out_json)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0 or not out_json.exists():
        return {'status': 'failed', 'engine': engines[0], 'note': '识别失败：' + (r.stdout + r.stderr)[-300:].strip()}
    return summarize_asr(json.loads(out_json.read_text('utf-8')), engines[0], dur)


def summarize_asr(data, engine, dur):
    segs = data.get('segments') or []
    text = ''.join(str(s.get('text', '')) for s in segs) or str(data.get('text', ''))
    chars = len(re.sub(r'[\s，。！？、；：,.!?;:“”"\'…—\-（）()《》]', '', text))
    spans = [(s.get('start'), s.get('end')) for s in segs if isinstance(s.get('start'), (int, float)) and isinstance(s.get('end'), (int, float))]
    spoken = sum(max(0.0, e - s) for s, e in spans)
    res = {'status': 'ok', 'engine': engine, 'chars': chars, 'text': text}
    if spoken > 0:
        res['speech_seconds'] = round(spoken, 2)
        res['chars_per_s_speaking'] = round(chars / spoken, 2)
    res['chars_per_s_overall'] = round(chars / dur, 2) if dur else None
    return res


# ---------------- 主流程 ----------------

def fmt(t):
    return f'{t:.2f}s'


def main():
    ap = argparse.ArgumentParser(description='参考视频拆解', usage='python3 tools/media/breakdown.py <视频文件> [--out 目录] [--name 名字] [--threshold 0.3] [--no-asr] [--motion]')
    ap.add_argument('video'); ap.add_argument('--out'); ap.add_argument('--name')
    ap.add_argument('--threshold', type=float, default=None)
    ap.add_argument('--no-asr', action='store_true'); ap.add_argument('--motion', action='store_true')
    a = ap.parse_args()

    if re.match(r'^https?://', a.video.strip(), re.I):
        die('这是链接，本工具不下载。先用 python3 tools/media/download.py "<链接>" --out <目录> 下载'
            '（抖音、B站、YouTube、小红书等，见 tools/media/README.md）；下不了就请用户提供视频文件。拿到文件后再跑本工具。')
    src = Path(a.video).expanduser()
    if not src.is_file():
        die(f'找不到视频文件：{src}')
    if a.threshold is not None and not 0 < a.threshold < 1:
        die('--threshold 要在 0 到 1 之间，例如 0.3')
    src = src.resolve()
    name = re.sub(r'[\\/:*?"<>|]', '_', a.name or src.stem).strip() or 'ref'
    out = Path(a.out).expanduser() if a.out else ROOT / 'local' / '参考库' / name
    out = out.resolve()
    (out / 'frames').mkdir(parents=True, exist_ok=True)

    info = probe(src)
    dur, fps = info['duration'], info['fps']
    print(f'读取：{src.name}（{info["width"]}x{info["height"]}，{fps} 帧/秒，{dur} 秒）')

    # 软链接
    link = out / ('source' + src.suffix.lower())
    try:
        if link.exists() and link.resolve() == src.resolve():
            link_note = '源文件就在拆解包里，不另建链接'   # 源文件本身就是这个路径：绝不能删
        elif link.exists() and not link.is_symlink():
            link_note = f'{link.name} 已是一个真文件，没有覆盖（只记录了原路径）'
        else:
            if link.is_symlink():
                link.unlink()
            link.symlink_to(src)
            link_note = 'symlink'
    except OSError:
        link_note = '未能建软链接（只记录了原路径）'
    info.update(source_path=str(src), source_name=src.name, link=link.name, link_note=link_note, name=name)

    # 镜头
    thr = 0.3 if a.threshold is None else a.threshold
    cuts = detect_cuts(src, thr, dur, fps)
    auto_note, auto_tried = None, False
    if a.threshold is None and dur >= 6 and (not cuts or dur / (len(cuts) + 1) > 12):
        auto_tried = True
        c2 = detect_cuts(src, 0.15, dur, fps)
        b2 = [0.0] + c2 + [dur]
        med2 = statistics.median([b2[i + 1] - b2[i] for i in range(len(b2) - 1)])
        if len(c2) > len(cuts) and med2 >= 0.5:
            auto_note = '镜头偏少，自动把阈值从 %s 降到 0.15，切点 %d → %d 个；多出来的可能是运镜或光线变化，请对照接触表核对（嫌多就手动 --threshold 0.3）。' % (thr, len(cuts), len(c2))
            cuts, thr = c2, 0.15
    bounds = [0.0] + cuts + [dur]
    shots = [{'n': i + 1, 'start': round(bounds[i], 3), 'end': round(bounds[i + 1], 3), 'dur': round(bounds[i + 1] - bounds[i], 3)}
             for i in range(len(bounds) - 1)]
    durs = [s['dur'] for s in shots]
    stats = {'shot_count': len(shots), 'cut_count': len(cuts), 'avg_shot_s': round(statistics.mean(durs), 2),
             'median_shot_s': round(statistics.median(durs), 2), 'min_shot_s': round(min(durs), 2), 'max_shot_s': round(max(durs), 2),
             'threshold': thr, 'threshold_auto': a.threshold is None}
    warn = [auto_note] if auto_note else []
    if not cuts:
        warn.append('没检测到切点（已自动试过 0.15 也没有）：多半是一镜到底；还不放心可试 --threshold 0.1。' if auto_tried
                    else '没检测到切点：可能是一镜到底，或阈值偏高（当前 %s，可试 --threshold 0.1）。' % thr)
    elif len(shots) >= 8 and statistics.median(durs) < 0.5:
        warn.append('镜头很碎（中位数 %.2f 秒）：可能有闪光、擦除转场被当成切点，阈值可调高后对照接触表核对。' % statistics.median(durs))

    # 黑场、定格
    ev = video_events(src, dur)
    for s in shots:
        s['black_s'] = round(overlap(ev['black'], s['start'] - 0.15, s['end'] + 0.15), 2)
        s['freeze_s'] = round(overlap(ev['freeze'], s['start'], s['end']), 2)
        s['hints'] = (['黑场（工具检出）'] if s['black_s'] > 0 else []) + (['定格/静帧（工具检出）'] if s['dur'] > 0 and s['freeze_s'] / s['dur'] > 0.6 else [])
    if ev['freeze'] and sum(e - b for b, e in ev['freeze']) / dur > 0.3:
        warn.append('定格/静帧占整片 %d%%：多半是图文、PPT 式画面，或画面本身变化很小，镜头数可能不代表剪辑节奏。' % round(100 * sum(e - b for b, e in ev['freeze']) / dur))

    # 关键帧 + 配色
    ph = 320
    frame_items = []
    one_frame = 1.0 / fps
    for s in shots:
        s['frames'] = []
        roles = [('mid', (s['start'] + s['end']) / 2)]
        if s['dur'] >= 0.4:
            roles = [('head', s['start'] - 0.001), ('mid', (s['start'] + s['end']) / 2), ('tail', s['end'] - 1.5 * one_frame)]
        # 长镜头多抽几帧，免得中间的运镜、字幕变化被漏掉
        extra = [0.17, 0.33, 0.67, 0.83] if s['dur'] >= 12 else [0.25, 0.75] if s['dur'] >= 6 else []
        roles += [(f'p{round(f * 100)}', s['start'] + s['dur'] * f) for f in extra]
        roles.sort(key=lambda x: x[1])
        for role, t in roles:
            fn = f'frames/s{s["n"]:03d}_{role}.jpg'
            if grab(src, t, out / fn, ph):
                s['frames'].append(fn)
                lab = f'#{s["n"]} {role} {max(t, 0):.2f}s'
                frame_items.append((out / fn, lab))
                if role == 'mid':
                    s['colors'], s['luma'] = dominant(out / fn)
        if 'colors' not in s:
            s['colors'], s['luma'] = [], None

    # 接触表（旧表清掉）
    for old in list(out.glob('shots_sheet_*.jpg')):
        old.unlink()
    sheets = []
    for k in range(0, len(frame_items), PER_SHEET):
        fn = f'shots_sheet_{k // PER_SHEET + 1}.jpg'
        sheet(frame_items[k:k + PER_SHEET], out / fn, ph)
        sheets.append(fn)
    with tempfile.TemporaryDirectory(prefix='kv-bd-') as td:
        ov = []
        for i in range(PER_SHEET):
            t = dur * (i + 0.5) / PER_SHEET
            p = Path(td) / f'{i:02d}.jpg'
            if grab(src, t, p, 240):
                ov.append((p, f't {t:.1f}s'))
        if ov:
            sheet(ov, out / 'overview.jpg', 240)

    # 运动
    motion_note = None
    if a.motion:
        try:
            import cv2
            for s in shots:
                s['motion'] = motion_of_shot(src, s['start'], s['end'], fps, cv2)
        except ImportError:
            motion_note = '运动分析已跳过：没装 OpenCV（pip install opencv-python-headless，见 tools/requirements.txt）。'
            warn.append(motion_note)

    # 声音、口播
    with tempfile.TemporaryDirectory(prefix='kv-bd-') as td:
        work = Path(td)
        aud = audio_analysis(src, info, cuts, work)
        if aud['has_audio'] and not a.no_asr:
            asr = asr_analysis(work / 'audio.wav', work, out, dur)
        elif not aud['has_audio']:
            asr = {'status': 'no_audio', 'note': '没有音轨，无口播'}
        else:
            asr = {'status': 'skipped', 'note': '按 --no-asr 跳过'}
    if not aud['has_audio']:
        warn.append('没有音轨：声音相关项已跳过。')

    # 保存
    # 每镜头与最近拍点距离
    (out / 'info.json').write_text(json.dumps(info, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (out / 'shots.json').write_text(json.dumps({'stats': stats, 'cuts': cuts, 'shots': shots, 'audio': aud, 'speech': asr,
                                                'warnings': warn, 'sheets': sheets, 'video_events': ev}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (out / 'report_template.md').write_text(make_template(info, stats, shots, aud, asr, a.motion and not motion_note, ev), encoding='utf-8')

    # 摘要
    print('\n拆解完成：' + str(out))
    print(f'  镜头 {stats["shot_count"]} 个（平均 {stats["avg_shot_s"]} 秒，中位数 {stats["median_shot_s"]} 秒，最短 {stats["min_shot_s"]}，最长 {stats["max_shot_s"]}）')
    if aud['has_audio']:
        bits = []
        if aud.get('lufs') is not None: bits.append(f'响度 {aud["lufs"]} LUFS')
        if 'bpm' in aud: bits.append(f'BPM {aud["bpm"]}（置信度 {aud["beat_confidence"]}）')
        if 'cut_beat_align_ratio' in aud: bits.append(f'切点对拍 {aud["cuts_aligned"]}/{aud["cuts_total"]}')
        if 'onset_density_per_s' in aud: bits.append(f'声音突变 {aud["onset_density_per_s"]} 次/秒')
        sl = aud.get('silence')
        if sl and sl['pause_count']:
            bits.append(f'停顿 {sl["pause_count"]} 次（平均 {sl["avg_pause_s"]} 秒，静音占 {round(sl["silent_ratio"] * 100)}%）')
        print('  声音：' + '，'.join(bits))
    if ev['black'] or ev['freeze']:
        print(f'  画面：黑场 {len(ev["black"])} 处，定格 {len(ev["freeze"])} 处')
    if asr.get('status') == 'ok' and 'chars_per_s_speaking' in asr:
        print(f'  语速：{asr["chars_per_s_speaking"]} 字/秒（说话时段内）')
    elif asr.get('note'):
        print('  口播：' + asr['note'])
    for w in warn:
        print('  注意：' + w)
    print(f'  接触表：{", ".join(sheets)}、overview.jpg')
    print('\n下一步：派能看图的模型读 shots_sheet_*.jpg、overview.jpg 和 shots.json，填 report_template.md，存成 报告.md（放在同一目录）。')


def make_template(info, st, shots, aud, asr, motion_ok, ev=None):
    def v(x, unit=''):
        return '未测到' if x is None else f'{x}{unit}'
    ratio = '无音轨' if not aud['has_audio'] else (f'{aud["cuts_aligned"]}/{aud["cuts_total"]}（{round(aud["cut_beat_align_ratio"] * 100)}%，容差 {ALIGN_TOL} 秒）' if 'cut_beat_align_ratio' in aud else '未测到')
    if asr.get('status') == 'ok' and 'chars_per_s_speaking' in asr:
        rate = f'{asr["chars_per_s_speaking"]} 字/秒（说话时段），整片平均 {asr["chars_per_s_overall"]} 字/秒'
    else:
        rate = asr.get('note', '未转写')
    sl = aud.get('silence')
    if not aud['has_audio']:
        pause = '无音轨'
    elif sl and sl['pause_count']:
        pause = f'{sl["pause_count"]} 次（≥0.8 秒的 {sl["long_pauses_ge_0.8s"]} 次，平均 {sl["avg_pause_s"]} 秒，静音共占 {round(sl["silent_ratio"] * 100)}%）；有配乐垫底时偏少'
    else:
        pause = (sl or {}).get('note', '未测到')
    ev = ev or {}
    vev = f'黑场 {len(ev.get("black", []))} 处，定格 {len(ev.get("freeze", []))} 处' if ev else '未测'
    rows = []
    for s in shots:
        cols = ' '.join(c['hex'] for c in s.get('colors', []))
        mo = s.get('motion', {}).get('class', '') if motion_ok else ''
        black = '黑场（工具检出）' if s.get('black_s') else ''
        frozen = '定格/静帧（工具检出）' if '定格/静帧（工具检出）' in s.get('hints', []) else ''
        mo = '；'.join(x for x in (mo, frozen) if x)
        rows.append(f'| {s["n"]} | {s["start"]:.2f}–{s["end"]:.2f} | {s["dur"]:.2f} | （填） | （填） | {mo or "（填）"} | （填） | {black or "（填）"} | {cols} |')
    L = [
        '# 参考视频拆解报告', '',
        f'> 来源：{info["source_name"]}。数字由 breakdown.py 量出；带“（填）”的由看图模型对照接触表填写。看不清的写“看不清”，不要猜。', '',
        '## 总览（工具已填）', '',
        f'- 时长：{info["duration"]} 秒；画幅：{info["width"]}x{info["height"]}；帧率：{info["fps"]}',
        f'- 镜头数：{st["shot_count"]}；平均镜头时长：{st["avg_shot_s"]} 秒（中位数 {st["median_shot_s"]}，最短 {st["min_shot_s"]}，最长 {st["max_shot_s"]}）',
        f'- BPM：{v(aud.get("bpm"))}' + (f'（置信度 {aud["beat_confidence"]}）' if 'beat_confidence' in aud else '') + f'；切点对拍比例：{ratio}',
        f'- 响度：{v(aud.get("lufs"), " LUFS")}；声音突变密度：{v(aud.get("onset_density_per_s"), " 次/秒")}（粗估，含说话起音）',
        f'- 语速：{rate}',
        f'- 停顿：{pause}',
        f'- 黑场/定格：{vev}', '',
        '## 结构', '',
        '- 钩子（前 3 秒做了什么）：（填）', '- 段落（每段起止时间 + 在讲什么）：（填）', '- 结尾（收束方式、有无行动号召）：（填）', '',
        '## 镜头表', '',
        '| 镜 | 起止(s) | 时长(s) | 画面内容 | 构图 | 运镜 | 文字/花字动效 | 转场 | 主色 |',
        '|---|---|---|---|---|---|---|---|---|', *rows, '',
        '## 视觉', '',
        '- 配色（整片主基调，可参考上表主色）：（填）', '- 字体感觉（粗细、圆/方、有无描边投影）：（填）', '- 版式（字幕位置、安全区、留白、画面分层）：（填）', '',
        '## 声音', '',
        '- 配乐风格（类型、情绪、有无变化）：（填）', '- 音效种类和用法（转场声、强调声、环境声）：（填）', '- 口播语气（语速、情绪、停顿习惯；无口播写“无”）：（填）', '',
        '## 可复用手法清单（5–10 条，每条写“怎么做 + 用在哪类片”）', '',
        '1. （填）', '2. （填）', '3. （填）', '4. （填）', '5. （填）', '',
        '## 这条片的片型判断', '',
        '- 对应 docs/片型/ 里哪张卡，或建议新建什么：（填）', '',
    ]
    return '\n'.join(L)


if __name__ == '__main__':
    main()
