"""网页动效片混音：人声 + 按情绪段落换曲的配乐（人声处自动闪避）+ 设计过的音效，最后归一到 -15 LUFS。

用法：
  tools/audio/mix.sh mixdown <集目录> --cues <cues.json> [--preview | --out 路径] [--end 秒]

选项：
  --cues 路径      配置文件（必填）。相对路径先按当前目录找，再按集目录找
  --out 路径       输出 wav，默认 <集目录>/assets/audio/mix.wav（已存在则自动出 _v2、_v3，不覆盖）
  --preview        只出低码率试听 mp3 到 <集目录>/build/audio_preview.mp3（先给用户听，不写正式混音）
  --end 秒         正片时长（不填则读 cues.end，再用人声长度）

只走 cues.json，不读写 project.json。

cues.json 格式（时间单位都是"片中秒"；路径可以是绝对路径，或项目相对路径，或相对 "lib"）：
{
  "voice":  "assets/audio/vo.wav",      // 人声，默认就是这个；文件不存在则无人声
  "voiceGain": 0,                        // 人声增益 dB（人声先归一到峰值 -1 dB 再加这个值）
  "end": 60.0,                           // 正片时长，可省
  "tail": 3.0,                           // 片尾多留几秒让音乐自然收尾；总时长 = end + tail
  "lib": "<music_library 或 sfx_library 的路径>",   // 可省：相对路径的备用根目录
  "music": [                             // 按情绪段落换曲，按 start 顺序
    {"file": "a.mp3", "start": 0, "end": 30, "in": 6.2,
     "gain": -20,                        // 该段配乐的目标电平（RMS dBFS，取曲子正文部分）；"norm": false 时当作普通增减 dB
     "fadeIn": 0.5, "fadeOut": 1.0,
     "xfade": 0,                         // >0：与上一段交叉淡化这么多秒（上一段在 start+xfade 处结束，等功率交叉）
     "dips": [[155.9, 156.3, -22]]}      // 可省：[起, 止, 压低 dB]，0.15 秒缓入缓出
  ],
  "duck": {"db": -6, "attack": 0.08, "release": 0.35, "threshold": 0.12},   // 人声闪避；只在人声出现时压低配乐
  "sfx": [                               // 音效；gain 是该音效峰值电平 dB
    {"file": "x.wav", "t": 1.6, "gain": -20, "pan": 0, "rate": 1.0,
     "start": 0, "dur": 0.5, "fade": 0.05, "fadeIn": 0.004}   // start/dur 取文件中的一段，rate 变速变调，pan -1..1
  ]
}
最后用 ffmpeg loudnorm 两遍归一到 -15 LUFS、真峰值 ≤ -1 dBTP，并检查不削波。输出 48 kHz 立体声。
同一音效文件全片出现超过 10 次会提醒（别一直重复同一个声音）。结果是确定的，同样输入同样输出。"""
import argparse, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, time
from collections import Counter
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))   # tools/（kvconfig.py）
from kvconfig import cfg

FFMPEG = cfg('ffmpeg', 'ffmpeg')

SR = 48000
TARGET_I, TARGET_TP = -15.0, -1.2   # 仓库交付目标：I -15～-16 LUFS，混音峰值预留 -1.2 dBTP（docs/reference/audio.md）
MAX_REPEAT = 10
CACHE = None            # 解码缓存目录（<集目录>/build/audio_cache/），main 里设置
CACHE_LIMIT = 3 << 30   # 超过 3 GB 就按最久没用的删，删到 2 GB


def db(x):
    return 10 ** (x / 20)


def load(path, start=0.0, dur=None, rate=1.0):
    """解码成 48 kHz 立体声 float32；有缓存目录时按 路径、修改时间、start、dur、rate 缓存。"""
    cached = None
    if CACHE:
        st = os.stat(path)
        key = hashlib.sha1(f'{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{start}|{dur}|{rate}'.encode()).hexdigest()[:24]
        cached = CACHE / f'{key}.npy'
        if cached.is_file():
            try:
                arr = np.load(cached)
                os.utime(cached)
                return arr
            except (OSError, ValueError):
                pass
    arr = decode(path, start, dur, rate)
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        tmp = cached.with_suffix('.tmp.npy')
        np.save(tmp, arr)
        os.replace(tmp, cached)
    return arr


def prune_cache():
    if not CACHE or not CACHE.is_dir():
        return
    files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in CACHE.glob('*.npy')), key=lambda x: x[0])
    total = sum(f[1] for f in files)
    if total <= CACHE_LIMIT:
        return
    for _, size, f in files:
        if total <= CACHE_LIMIT * 2 // 3:
            break
        f.unlink(missing_ok=True)
        total -= size


def decode(path, start=0.0, dur=None, rate=1.0):
    cmd = [FFMPEG, '-v', 'error', '-ss', str(start)]
    if dur:
        cmd += ['-t', str(dur * rate)]
    cmd += ['-i', str(path)]
    if rate != 1.0:
        cmd += ['-af', f'asetrate={int(SR * rate)},aresample={SR}']
    cmd += ['-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
    try:
        raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise SystemExit(f'找不到 ffmpeg：{FFMPEG}（请在 local/config.json 里配置 ffmpeg）')
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f'音频解码失败：{path}\n' + exc.stderr.decode('utf-8', 'replace')[-300:])
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def resolve(p, proj, lib):
    p = pathlib.Path(p)
    if p.is_absolute():
        return p
    for base in (proj, lib):
        if base and (pathlib.Path(base) / p).exists():
            return pathlib.Path(base) / p
    return proj / p


def next_free(out):
    out = pathlib.Path(out)
    if not out.exists():
        return out
    base = re.sub(r'_v\d+$', '', out.stem)
    n = 2
    while (out.parent / f'{base}_v{n}{out.suffix}').exists():
        n += 1
    return out.parent / f'{base}_v{n}{out.suffix}'


def place_voice(vo, lines, N, line_audio=None):
    """按 timeline 的句子把配音摆到成片时间上，每句首尾 5 ms 淡入淡出（剪切点处是 fadeIn / fadeOut，10 ms）。
    句子带 file（审片台单句重配）时从它自己的音频取，line_audio(file) 返回已经和整条配音归一到同一电平的数据。"""
    v = np.zeros((N, 2), np.float32)
    for ln in lines:
        src = line_audio(ln['file']) if ln.get('file') and line_audio else vo
        a = int(round(ln['in'] * SR)); seg = src[a:a + int(round(ln['dur'] * SR))].copy()
        ki = min(int(ln.get('fadeIn', 0.005) * SR), len(seg) // 2); ko = min(int(ln.get('fadeOut', 0.005) * SR), len(seg) // 2)
        if ki:
            seg[:ki] *= np.linspace(0, 1, ki)[:, None]
        if ko:
            seg[-ko:] *= np.linspace(1, 0, ko)[:, None]
        seg *= db(ln.get('gain', 0))
        i = int(round(ln['at'] * SR)); n = min(len(seg), N - i)
        if n > 0:
            v[i:i + n] += seg[:n]
    return v


def voice_duck(vo, N, d):
    """人声包络 -> 0..1 的闪避量（10ms 一格，快起慢落），再插值回采样。"""
    hop = SR // 100
    nf = N // hop + 2
    sq = np.zeros(nf * hop, np.float64)
    sq[:len(vo)] = (vo.astype(np.float64) ** 2).mean(1)[:nf * hop]
    win = max(1, int(0.06 * SR))
    e = np.sqrt(np.convolve(sq, np.ones(win) / win, 'same'))[::hop][:nf]
    if e.max() < 1e-6:
        return np.zeros(N)
    act = np.clip(e / (e.max() * d['threshold'] + 1e-9), 0, 1)
    a = np.exp(-0.01 / max(d['attack'], 1e-3)); r = np.exp(-0.01 / max(d['release'], 1e-3))
    sm = np.zeros(nf); v = 0.0
    for i in range(nf):
        c = a if act[i] > v else r
        v = act[i] + (v - act[i]) * c
        sm[i] = v
    return np.interp(np.arange(N) / hop, np.arange(nf), sm)


def build_music(segs, N, total, proj, lib, notes):
    segs = sorted(segs, key=lambda s: s['start'])
    ends = []
    for i, s in enumerate(segs):
        e = s.get('end', total if i == len(segs) - 1 else segs[i + 1]['start'])
        if i + 1 < len(segs) and segs[i + 1].get('xfade', 0) > 0:
            e = segs[i + 1]['start'] + segs[i + 1]['xfade']
        ends.append(min(e, total))
    bed = np.zeros((N, 2), np.float32)
    info = []
    for i, s in enumerate(segs):
        t0, t1 = s['start'], ends[i]
        path = resolve(s['file'], proj, lib)
        if not path.exists():
            raise SystemExit(f'找不到配乐文件：{path}')
        mu = load(path, s.get('in', 0.0), t1 - t0)
        want = int(round((t1 - t0) * SR))
        short = len(mu) < want - SR * 0.2
        if short:
            notes.append(f'提醒：第 {i + 1} 段配乐《{path.stem}》只有 {len(mu) / SR:.1f} 秒，不够 {t1 - t0:.1f} 秒（不自动循环，请换曲或调 in）')
        n = len(mu)
        if n == 0:
            continue
        gain = s.get('gain', -20)
        if s.get('norm', True):
            body = mu[SR * 2:] if n > SR * 4 else mu
            rms = np.sqrt((body.astype(np.float64) ** 2).mean()) + 1e-9
            mu = mu * (db(gain) / rms)
        else:
            mu = mu * db(gain)
        g = np.ones(n, np.float32)
        xin = s.get('xfade', 0) if i > 0 else 0
        xout = segs[i + 1].get('xfade', 0) if i + 1 < len(segs) else 0
        fi = int((xin or s.get('fadeIn', 0.5)) * SR); fo = int((xout or s.get('fadeOut', 1.0)) * SR)
        if fi:
            k = min(fi, n); ramp = np.linspace(0, 1, k)
            g[:k] *= np.sin(ramp * np.pi / 2) if xin else ramp
        if fo:
            k = min(fo, n); ramp = np.linspace(1, 0, k)
            g[-k:] *= np.sin(ramp * np.pi / 2) if xout else ramp
        for d0, d1, ddb in s.get('dips', []):
            tt = t0 + np.arange(n) / SR
            k = np.clip(np.minimum((tt - d0) / 0.15, (d1 - tt) / 0.15), 0, 1)
            g *= db(ddb * k)
        a = int(round(t0 * SR)); m = min(n, N - a)
        if m > 0:
            bed[a:a + m] += mu[:m] * g[:m, None]
        info.append((t0, t1, path.stem, short))
    return bed, info


def place_sfx(mix, sfx, proj, lib):
    N = len(mix); cache = {}; count = Counter(); placed = 0
    for ev in sfx:
        t = ev['t']; path = resolve(ev['file'], proj, lib)
        if not path.exists():
            raise SystemExit(f'找不到音效文件：{path}')
        key = (str(path), ev.get('start', 0), ev.get('dur'), ev.get('rate', 1.0))
        if key not in cache:
            cache[key] = load(path, ev.get('start', 0), ev.get('dur'), ev.get('rate', 1.0))
        x = cache[key].copy()
        if not len(x):
            continue
        x = x / max(1e-6, np.abs(x).max()) * db(ev.get('gain', -20))
        if ev.get('till') is not None:   # 超出所在连续片段的尾巴被剪掉：在段尾截断，再按 fade 淡出
            keep = max(0, int(round((float(ev['till']) - t) * SR)))
            x = x[:keep]
            if not len(x):
                continue
        f = min(int(ev.get('fade', 0.05) * SR), len(x)); fin = min(int(ev.get('fadeIn', 0.004) * SR), len(x))
        if f:
            x[-f:] *= np.linspace(1, 0, f)[:, None]
        if fin:
            x[:fin] *= np.linspace(0, 1, fin)[:, None]
        pan = float(ev.get('pan', 0.0))
        x[:, 0] *= np.sqrt((1 - pan) / 2) * 1.414; x[:, 1] *= np.sqrt((1 + pan) / 2) * 1.414
        i = int(round(t * SR)); j0 = max(0, -i); i = max(0, i); n = min(len(x) - j0, N - i)
        if n > 0:
            mix[i:i + n] += x[j0:j0 + n]; placed += 1
        count[str(path)] += 1
    return placed, count


def place_seg_audio(rows, N, proj, lib):
    """插进来的素材段的声音：成片时间，峰值归一到 gain，两头 10 ms 淡入淡出。返回一条和 mix 等长的轨（闪避和配乐同一套）。"""
    bed = np.zeros((N, 2), np.float32)
    for r in rows:
        path = resolve(r['file'], proj, lib)
        if not path.exists():
            raise SystemExit(f'找不到素材段的声音：{path}')
        x = load(path, r.get('in', 0.0), r['dur'])[:int(round(r['dur'] * SR))].copy()
        if not len(x):
            continue
        x = x / max(1e-6, np.abs(x).max()) * db(r.get('gain', -6))
        k = min(int(0.010 * SR), len(x) // 2)
        if k:
            x[:k] *= np.linspace(0, 1, k)[:, None]; x[-k:] *= np.linspace(1, 0, k)[:, None]
        i = int(round(r['t'] * SR)); n = min(len(x), N - i)
        if n > 0:
            bed[i:i + n] += x[:n]
    return bed


def loudnorm_json(args_in):
    r = subprocess.run([FFMPEG, '-hide_banner', '-nostats'] + args_in, capture_output=True, text=True)
    m = re.search(r'\{[^{}]*"input_i"[^{}]*\}', r.stderr, re.S)
    if not m:
        raise SystemExit('ffmpeg 响度测量失败：\n' + r.stderr[-800:])
    return json.loads(m.group(0))


def normalize(raw, out):
    src = ['-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', str(raw)]
    base = f'I={TARGET_I}:TP={TARGET_TP - 0.5}:LRA=11'   # 留 0.5 dB 余量，转 16 位后仍 <= -1
    m = loudnorm_json(src + ['-af', f'loudnorm={base}:print_format=json', '-f', 'null', '-'])
    af = (f'loudnorm={base}:measured_I={m["input_i"]}:measured_TP={m["input_tp"]}:measured_LRA={m["input_lra"]}'
          f':measured_thresh={m["input_thresh"]}:offset={m["target_offset"]}:linear=true')
    # 第二遍顺带让 loudnorm 报出输出的实测响度，省掉再读一遍成品的第三遍（三遍里这一遍最慢）
    r = subprocess.run([FFMPEG, '-hide_banner', '-nostats', '-y'] + src + ['-af', af + ':print_format=json', '-ar', str(SR), '-ac', '2', '-c:a', 'pcm_s16le', str(out)],
                       capture_output=True, text=True)
    m2 = re.search(r'\{[^{}]*"output_i"[^{}]*\}', r.stderr, re.S)
    if r.returncode or not m2:
        raise SystemExit('ffmpeg 归一失败：\n' + r.stderr[-800:])
    r = json.loads(m2.group(0))
    return float(r['output_i']), float(r['output_tp'])


def main(argv=None):
    ap = argparse.ArgumentParser(description='配乐试听混音：人声 + 分段换曲配乐（人声闪避）+ 音效，归一到 -15 LUFS。格式见本文件头注释。')
    ap.add_argument('project', help='集目录（写绝对路径）')
    ap.add_argument('--cues', required=True, help='cues.json 路径')
    ap.add_argument('--out', help='输出 wav，默认 assets/audio/mix.wav；已存在则自动出 _v2、_v3')
    ap.add_argument('--preview', action='store_true', help='只出低码率试听 mp3 到 build/audio_preview.mp3')
    ap.add_argument('--end', type=float, help='正片时长（秒）')
    a = ap.parse_args(argv)

    global CACHE
    proj = pathlib.Path(a.project).expanduser().resolve()
    if not proj.is_dir():
        raise SystemExit(f'找不到集目录：{proj}（请写绝对路径）')
    CACHE = proj / 'build' / 'audio_cache'
    cues_p = pathlib.Path(a.cues).expanduser()
    if not cues_p.is_absolute():
        cues_p = pathlib.Path.cwd() / cues_p if (pathlib.Path.cwd() / cues_p).exists() else proj / cues_p
    if not cues_p.is_file():
        raise SystemExit(f'找不到 cues 文件：{cues_p}')
    try:
        cues = json.loads(cues_p.read_text('utf-8'))
    except ValueError as exc:
        raise SystemExit(f'cues 文件不是合法 JSON：{cues_p}\n  {exc}')
    lib = cues.get('lib')
    notes = []

    vo = np.zeros((0, 2), np.float32)
    vp = resolve(cues.get('voice', 'assets/audio/vo.wav'), proj, lib)
    if vp.exists() and cues.get('voiceLines', True):   # voiceLines 为空（配音轨关了或没有句子）就不用解码配音
        vo = load(vp)
        vo_norm = db(-1.0) / max(1e-6, np.abs(vo).max()) * db(cues.get('voiceGain', 0))
        vo = vo * vo_norm
    else:
        vo_norm = None
        if not vp.exists():
            notes.append(f'提醒：找不到人声文件 {vp}，这次混音没有人声')
    line_files = {}   # 单句重配的音频：和整条配音用同一个归一系数（它们是同一个模型、同一个音色读出来的，电平本来就一致）

    def line_audio(f):
        if f not in line_files:
            x = load(resolve(f, proj, lib))
            line_files[f] = x * (vo_norm if vo_norm is not None else db(-1.0) / max(1e-6, np.abs(x).max()) * db(cues.get('voiceGain', 0)))
        return line_files[f]
    has_voice = bool(len(vo)) or any(ln.get('file') for ln in (cues.get('voiceLines') or []) if isinstance(cues.get('voiceLines'), list))
    end = a.end or cues.get('end')
    if end is None and len(vo):
        end = len(vo) / SR
    if end is None:
        raise SystemExit('不知道正片多长：请用 --end 秒数，或在 cues.json 写 end，或给一条有效的人声（voice）')
    tail = float(cues.get('tail', 3.0)); total = float(end) + tail
    N = int(round(total * SR))

    mix = np.zeros((N, 2), np.float32)
    if 'voiceLines' in cues:
        v = place_voice(vo, cues['voiceLines'], N, line_audio)
    else:
        v = np.zeros((N, 2), np.float32); v[:min(N, len(vo))] = vo[:N]
    mix += v
    music = cues.get('music') or []
    minfo = []
    d = {'db': -6, 'attack': 0.08, 'release': 0.35, 'threshold': 0.12, **(cues.get('duck') or {})}
    env = None
    if music:
        bed, minfo = build_music(music, N, total, proj, lib, notes)
        env = voice_duck(v, N, d) if has_voice else np.zeros(N)
        mix += bed * db(d['db'] * env)[:, None].astype(np.float32)
    if cues.get('segAudio'):
        seg = place_seg_audio(cues['segAudio'], N, proj, lib)
        if env is None:
            env = voice_duck(v, N, d) if has_voice else np.zeros(N)
        mix += seg * db(d['db'] * env)[:, None].astype(np.float32)
        notes.append(f"素材段声音 {len(cues['segAudio'])} 段")
    placed, count = place_sfx(mix, cues.get('sfx') or [], proj, lib)
    for p, c in count.most_common():
        if c > MAX_REPEAT:
            notes.append(f'提醒：音效《{pathlib.Path(p).name}》全片用了 {c} 次（超过 {MAX_REPEAT}），建议换质感或换文件')

    mix *= min(1.0, db(-1.5) / max(float(np.abs(mix).max()), 1e-6))   # 进归一前先留余量
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='mcmix_'))
    raw = tmp / 'mix.f32'; raw.write_bytes(mix.astype(np.float32).tobytes())
    try:
        if a.preview:
            wav = tmp / 'prev.wav'; I, TP = normalize(raw, wav)
            dst = proj / 'build' / 'audio_preview.mp3'; dst.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([FFMPEG, '-v', 'error', '-y', '-i', str(wav), '-c:a', 'libmp3lame', '-b:a', '96k', str(dst)], check=True)
            final = dst
        else:
            out = pathlib.Path(a.out).expanduser() if a.out else pathlib.Path('assets/audio/mix.wav')
            out = out if out.is_absolute() else proj / out
            final = next_free(out); final.parent.mkdir(parents=True, exist_ok=True)
            I, TP = normalize(raw, final)
    finally:
        for f in tmp.iterdir():
            f.unlink()
        tmp.rmdir()

    print('混音完成' + ('（试听版 mp3）' if a.preview else ''))
    print(f'  文件：{final}')
    print(f'  时长：{total:.2f} 秒（正片 {float(end):.2f} + 片尾 {tail:.2f}），48 kHz 立体声')
    print(f'  人声：{"有（" + vp.name + "）" if len(vo) else "无"}' + (f'，另有 {len(line_files)} 个单句重配的音频' if line_files else ''))
    for t0, t1, name, _ in minfo:
        print(f'  配乐：{t0:6.2f}s - {t1:6.2f}s  {name}')
    print(f'  音效：{placed} 个，用到 {len(count)} 个不同文件')
    ok = I > TARGET_I - 1 and I < TARGET_I + 1 and TP <= TARGET_TP + 0.3
    prune_cache()
    print(f'  响度：{I:.1f} LUFS（目标 {TARGET_I:.0f}），真峰值 {TP:.1f} dBTP（要求 ≤ {TARGET_TP:.1f}）' + ('  通过' if ok else '  偏离目标，请检查'))
    for n in notes:
        print('  ' + n)
    return {'file': str(final), 'lufs': I, 'tp': TP, 'total': total}


if __name__ == '__main__':
    main()
