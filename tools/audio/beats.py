#!/usr/bin/env python3
"""从配乐自动生成节拍表 beats.json / beats.js（给 MC.beats 用）。

用法：tools/audio/mix.sh beats <音频文件> <输出目录>（等价 python beats.py <音频文件> <输出目录> [--bpm-range 70:180] [--beats-per-bar 4] [--in 曲子入点秒 --start 片中开始秒 [--dur 秒]]）
beats/downbeats 是曲子内时间；给了 --in/--start 会多出 filmBeats/filmDownbeats（片中时间 = 拍点 - in + start）。
已有节拍表时：保留里面手写的 events，其余字段重算。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # tools/（kvconfig.py）
from kvconfig import cfg

FFMPEG = cfg('ffmpeg', 'ffmpeg')

SR = 22050
N_FFT = 1024
HOP = 256


def decode(path):
    cmd = [FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-']
    try:
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise SystemExit(f'找不到 ffmpeg：{FFMPEG}（请在 local/config.json 里配置 ffmpeg）')
    except subprocess.CalledProcessError as exc:
        raise SystemExit('音频解码失败：' + exc.stderr.decode('utf-8', 'replace')[:300])
    y = np.frombuffer(out, dtype='<f4').astype(np.float64)
    if y.size < N_FFT * 2:
        raise SystemExit('音频太短，无法分析')
    return y


def stft_mag(y):
    pad = N_FFT // 2
    yp = np.pad(y, (pad, pad), mode='reflect')
    n = 1 + (len(yp) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    win = np.hanning(N_FFT)
    return np.abs(np.fft.rfft(yp[idx] * win, axis=1))  # (frames, bins)


def flux(mag, lo_hz=0, hi_hz=SR / 2):
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    sel = (freqs >= lo_hz) & (freqs < hi_hz)
    lm = np.log1p(100.0 * mag[:, sel])
    d = np.diff(lm, axis=0, prepend=lm[:1])
    f = np.maximum(d, 0).sum(axis=1)
    return f


def normalise_env(f):
    k = int(0.5 * SR / HOP)
    local = np.convolve(f, np.ones(k) / k, mode='same')
    e = np.maximum(f - local, 0)
    top = np.percentile(e, 99.5) if e.size else 0
    return e / top if top > 1e-9 else e


def estimate_tempo(env, lo, hi):
    """返回 (粗略 bpm, 置信度)。自相关 + 谐波叠加 + 对 80-160 的偏好。"""
    x = env - env.mean()
    if x.std() < 1e-6:
        return 120.0, 0.0
    n = len(x)
    size = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(x, size)
    ac = np.fft.irfft(spec * np.conj(spec))[:n]
    ac = ac / ac[0]
    fps = SR / HOP

    def ac_at(lag):
        lag = np.asarray(lag, dtype=float)
        ok = (lag >= 1) & (lag < n - 1)
        out = np.zeros_like(lag)
        out[ok] = np.interp(lag[ok], np.arange(n), ac)
        return out

    bpms = np.arange(max(lo * 0.9, 40), min(hi * 1.1, 260), 0.25)
    lags = fps * 60.0 / bpms
    score = ac_at(lags) + 0.5 * ac_at(2 * lags) + 0.25 * ac_at(4 * lags) + 0.5 * ac_at(lags / 2) * (bpms * 2 <= hi * 1.2)
    prior = np.exp(-0.5 * (np.log2(bpms / 115.0) / 0.75) ** 2)
    score = score * prior
    inr = (bpms >= lo) & (bpms <= hi)
    score = np.where(inr, score, -np.inf)
    best = int(np.argmax(score))
    bpm = float(bpms[best])
    # 半拍/倍拍歧义：偏好 80-160。低于 80 且倍速处自相关也明显时，取倍速
    if bpm < 80 and bpm * 2 <= min(hi, 160):
        a1, a2 = ac_at([fps * 60.0 / bpm])[0], ac_at([fps * 30.0 / bpm])[0]
        if a2 >= 0.5 * a1:
            bpm *= 2
    conf = float(np.clip(ac_at([fps * 60.0 / bpm])[0] * 1.8, 0, 1))
    return bpm, conf


def fold_score(env, period, nbins=None):
    """把包络按周期折叠，返回 (峰值得分, 相位(帧))。"""
    nb = nbins or max(8, int(round(period)))
    i = np.arange(len(env))
    pos = np.floor(((i % period) / period) * nb).astype(int) % nb
    hist = np.bincount(pos, weights=env, minlength=nb)
    cnt = np.bincount(pos, minlength=nb).clip(1)
    prof = hist / cnt
    prof = np.convolve(np.r_[prof[-1:], prof, prof[:1]], [0.25, 0.5, 0.25], mode='valid')
    k = int(np.argmax(prof))
    return float(prof[k]), (k + 0.5) / nb * period, prof


def refine(env, bpm0):
    fps = SR / HOP
    best = None
    for bpm in np.arange(bpm0 * 0.96, bpm0 * 1.04, 0.02):
        period = fps * 60.0 / bpm
        s, ph, _ = fold_score(env, period, nbins=int(round(period)) * 2)
        if best is None or s > best[0]:
            best = (s, bpm, ph)
    return best[1], best[2]


def sample_env(env, frames):
    return np.interp(frames, np.arange(len(env)), env, left=0, right=0)


def analyse(y, lo, hi, bpb):
    fps = SR / HOP
    dur = len(y) / SR
    mag = stft_mag(y)
    env = normalise_env(flux(mag))
    env_low = normalise_env(flux(mag, 0, 200))
    coarse, conf = estimate_tempo(env, lo, hi)
    bpm, phase = refine(env, coarse)
    period = fps * 60.0 / bpm
    # 相位修正：折叠峰是平滑后的中心，用局部峰值精化到起音位置
    nbeats = int((len(env) - phase) / period) + 1
    frames = phase + period * np.arange(max(nbeats, 1))
    best_shift, best_val = 0.0, -1
    for sh in np.arange(-3, 3.01, 0.25):
        v = sample_env(env, frames + sh).sum()
        if v > best_val:
            best_val, best_shift = v, sh
    phase = phase + best_shift
    # 起音峰值略早于/晚于帧中心，整体平移保持网格稳定
    t0 = phase / fps
    sec = 60.0 / bpm
    while t0 - sec >= -1e-6:
        t0 -= sec
    beat_t = np.arange(t0, dur, sec)
    # 小节头：每个相位上 onset（含低频）强度总和
    bf = beat_t * fps
    def near_max(e):
        return np.max([sample_env(e, bf + d) for d in (-3, -2, -1, 0, 1, 2, 3)], axis=0)
    strength = near_max(env) + 2.5 * near_max(env_low)  # 底鼓（低频）通常落在小节头
    sums = [strength[j::bpb].sum() / max(len(strength[j::bpb]), 1) for j in range(bpb)]
    j = int(np.argmax(sums))
    downs = beat_t[j::bpb]
    offset = float(downs[0]) if len(downs) else float(beat_t[0])
    # onsets
    pk, _ = find_peaks(env, height=0.25, distance=max(1, int(0.06 * fps)))
    keep = max(16, int(dur * 3))
    if len(pk) > keep:
        pk = pk[np.argsort(env[pk])[::-1][:keep]]
    pk = np.sort(pk)
    onsets = [[round(float(p / fps), 3), round(float(min(env[p], 1.0)), 3)] for p in pk]
    sections = find_sections(y, downs if conf > 0.3 else None, dur)
    return dict(bpm=round(float(bpm), 2), offset=round(offset, 3), beatsPerBar=bpb, end=round(dur, 3),
                confidence=round(conf, 2), beats=[round(float(t), 3) for t in beat_t],
                downbeats=[round(float(t), 3) for t in downs], onsets=onsets, sections=sections)


def find_sections(y, downs, dur):
    """按各频段能量变化切段；落在小节头 1 秒内的边界吸附到小节头。"""
    hop = 0.5
    seg = int(hop * SR)
    nseg = len(y) // seg
    if nseg < 4:
        return [dict(name='A', start=0.0, end=round(dur, 3), energy=1.0)]
    freqs = np.fft.rfftfreq(seg, 1 / SR)
    win = np.hanning(seg)
    feats, rms = [], []
    for i in range(nseg):
        chunk = y[i * seg:(i + 1) * seg]
        p = np.abs(np.fft.rfft(chunk * win)) ** 2 / seg
        bands = [p[(freqs >= a) & (freqs < b)].sum() for a, b in ((0, 250), (250, 2000), (2000, 11025))]
        feats.append([10 * np.log10(v + 1e-9) for v in bands] + [10 * np.log10(np.mean(chunk ** 2) + 1e-9)])
        rms.append(np.sqrt(np.mean(chunk ** 2)))
    feats = np.maximum(np.array(feats), -60)
    rms = np.array(rms)
    w = int(round(np.clip(dur / 6, 1.5, 4) / hop))
    nov = np.zeros(nseg)
    for i in range(w, nseg - w + 1):
        a = feats[i - w:i].mean(axis=0)
        b = feats[i:i + w].mean(axis=0)
        nov[i] = np.sqrt(np.mean((a - b) ** 2))
    pk, _ = find_peaks(nov, height=4.0, distance=max(2, 2 * w))
    bounds = [float(i * hop) for i in pk]
    if downs is not None and len(downs):
        snapped = []
        for b in bounds:
            d = downs[np.argmin(np.abs(downs - b))]
            snapped.append(float(d) if abs(d - b) <= 1.0 else b)
        bounds = snapped
    edges = [0.0] + sorted(set(bounds)) + [dur]
    ref = np.percentile(rms, 98) or 1.0
    out = []
    for k in range(len(edges) - 1):
        s, e = edges[k], edges[k + 1]
        m = rms[int(s / hop):max(int(e / hop), int(s / hop) + 1)]
        out.append(dict(name=chr(ord('A') + k % 26), start=round(s, 3), end=round(e, 3),
                        energy=round(float(np.clip(m.mean() / ref, 0, 1)), 3)))
    return out


def read_events(out_dir):
    """读已有 beats.json / beats.js 里的 events，较新的文件优先。"""
    found = []
    pj, pjs = out_dir / 'beats.json', out_dir / 'beats.js'
    if pj.exists():
        try:
            found.append((pj.stat().st_mtime, json.loads(pj.read_text(encoding='utf-8')).get('events') or {}))
        except (ValueError, OSError):
            pass
    if pjs.exists():
        try:
            txt = pjs.read_text(encoding='utf-8')
            body = txt[txt.index('window.BEATS'):]
            body = body[body.index('=') + 1:].strip().rstrip(';')
            found.append((pjs.stat().st_mtime, json.loads(body).get('events') or {}))
        except (ValueError, OSError):
            pass
    merged = {}
    for _, ev in sorted(found, key=lambda x: x[0]):
        merged.update(ev)
    return merged


def dump(data):
    lines = []
    for k, v in data.items():
        if k in ('sections', 'events') and v:
            if isinstance(v, list):
                inner = ',\n'.join('    ' + json.dumps(x, ensure_ascii=False) for x in v)
            else:
                inner = ',\n'.join('    ' + json.dumps(a, ensure_ascii=False) + ': ' + json.dumps(b) for a, b in v.items())
            open_, close = ('[', ']') if isinstance(v, list) else ('{', '}')
            lines.append('  ' + json.dumps(k) + ': ' + open_ + '\n' + inner + '\n  ' + close)
        else:
            lines.append('  ' + json.dumps(k) + ': ' + json.dumps(v, ensure_ascii=False))
    return '{\n' + ',\n'.join(lines) + '\n}'


def main(argv=None):
    ap = argparse.ArgumentParser(description='从配乐生成节拍表 beats.json / beats.js')
    ap.add_argument('audio', help='配乐文件（wav/mp3/m4a 等）')
    ap.add_argument('out_dir', help='输出目录（例如 <集目录>/audio）')
    ap.add_argument('--bpm-range', default='70:180', help='BPM 范围，默认 70:180')
    ap.add_argument('--beats-per-bar', type=int, default=4, help='每小节几拍，默认 4')
    ap.add_argument('--in', dest='in_', type=float, default=None, help='曲子入点（曲内秒），即配乐 cues 里的 in')
    ap.add_argument('--start', type=float, default=None, help='这段配乐在片中开始的秒数，即 cues 里的 start')
    ap.add_argument('--dur', type=float, default=None, help='这段配乐在片中持续多少秒，超出的拍点不输出；不写则不截尾')
    raw = sys.argv[1:] if argv is None else argv
    if len(raw) < 2 and not any(x in ('-h', '--help') for x in raw):
        print('用法：tools/audio/mix.sh beats <配乐文件> <输出目录> [--bpm-range 70:180] [--beats-per-bar 4] [--in 曲子入点秒 --start 片中开始秒 [--dur 秒]]\n'
              '例子：tools/audio/mix.sh beats music.mp3 /绝对路径/集目录/audio\n'
              '会在输出目录生成 beats.json 和 beats.js；已有的手写 events 会保留。')
        raise SystemExit(0 if not raw else 2)
    a = ap.parse_args(argv)
    try:
        lo, hi = [float(x) for x in a.bpm_range.split(':')]
        assert 0 < lo < hi
    except (ValueError, AssertionError):
        raise SystemExit('--bpm-range 格式应为 70:180')
    if a.beats_per_bar < 1:
        raise SystemExit('--beats-per-bar 要 >= 1')
    audio = Path(a.audio).expanduser()
    if not audio.exists():
        raise SystemExit('找不到音频文件：' + str(audio))
    out_dir = Path(a.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    data = analyse(decode(audio), lo, hi, a.beats_per_bar)
    old = read_events(out_dir)
    result = {k: data[k] for k in ('bpm', 'offset', 'beatsPerBar', 'end', 'confidence', 'beats', 'downbeats', 'onsets', 'sections')}
    result['events'] = old
    result['source'] = audio.name
    if a.in_ is not None or a.start is not None or a.dur is not None:
        # beats/downbeats 是“曲子内时间”；片中时间 = 拍点 - in + start，只留落在 [start, start+dur) 内的
        t_in, t_start = a.in_ or 0.0, a.start or 0.0
        result['in'], result['start'] = t_in, t_start
        if a.dur is not None:
            result['dur'] = a.dur
        t_end = t_start + a.dur if a.dur is not None else float('inf')
        for src, dst in (('beats', 'filmBeats'), ('downbeats', 'filmDownbeats')):
            result[dst] = [round(t - t_in + t_start, 3) for t in data[src] if t_start <= t - t_in + t_start < t_end]
    (out_dir / 'beats.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (out_dir / 'beats.js').write_text('// 由 beats.py 从 %s 生成，可手改 events\nwindow.BEATS = %s;\n' % (audio.name, dump(result)), encoding='utf-8')
    note = '（把握不大，建议听一遍核对）' if data['confidence'] < 0.35 else ''
    print('节拍表已生成：BPM %.2f，第一个小节头 %.3f 秒，%d 个段落，置信度 %.2f%s，保留了 %d 个手写 events -> %s'
          % (data['bpm'], data['offset'], len(data['sections']), data['confidence'], note, len(old), out_dir))


if __name__ == '__main__':
    main()
