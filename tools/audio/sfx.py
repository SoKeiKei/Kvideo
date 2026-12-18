#!/usr/bin/env python3
"""音效加工：让音效“厚而不糊、干净、有空间”。只用 numpy / scipy + ffmpeg。

入口：tools/audio/mix.sh sfx <子命令> …

  info   查音效：峰值在第几秒、起势多长、尾巴多长、底噪（连续声量不了就不报）、削波、过满、文件里有几下；给出对位写法
  layer  叠层做一个音效：每层标角色 low（低频重量）/ body（主体，决定是什么声）/ detail（高频细节）/ tail（尾巴、空间）。
         各层峰值对齐到同一帧（峰值前的起势都保留，--delay detail=0.015 让某层晚一点）；只有 low 层留低频，其余切掉 150 Hz 以下（不糊的关键）；detail 只留 2.5 kHz 以上；
         整体加一点短空间（--room，默认 0.25），峰值归一到 -3 dBFS，只裁掉开头的静音。
         例：mix.sh sfx layer out.wav --low 低沉撞击.wav --body 木门关.wav --detail 金属碰.wav
  vary   同一个音效要用好几次：出几条变体（音高 ±0.5–2 个半音、亮度略变），每次用不同的一条，不机械。
         变体听着还是同一个声音：一种动作出现 4 次以上，要 2–3 个不同的原始素材混着用
         例：mix.sh sfx vary 盖章.wav --n 4 --out <目录>
  clean  修素材的小毛病：去直流、切 30 Hz 以下、开头空白裁到峰值前 30 毫秒、尾巴底噪淡掉、峰值归一

产出都是 48 kHz 16 位 wav，放在你指定的位置（一般是 <集目录>/assets/audio/sfx/），再导入工程。
这些只保证“对齐、干净、不糊”这些能量出来的指标；好不好听、像不像，能听音频的助手自己听，不能的要用户听（docs/看和听.md）。
"""
import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kvconfig import cfg  # noqa: E402

FFMPEG = cfg('ffmpeg', 'ffmpeg')
SR = 48000
LEAD = 0.01          # 处理后起音前留多少秒


def load(path):
    cmd = [FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-']
    try:
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise SystemExit(f'找不到 ffmpeg：{FFMPEG}')
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f'解码失败 {path}：' + exc.stderr.decode('utf-8', 'replace')[:200])
    y = np.frombuffer(out, dtype='<f4').astype(np.float64).reshape(-1, 2)
    if len(y) < 64:
        raise SystemExit(f'太短：{path}')
    return y


def save(path, y):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(y, -1, 1) * 32767).astype('<i2').tobytes()
    cmd = [FFMPEG, '-v', 'error', '-y', '-f', 's16le', '-ar', str(SR), '-ac', '2', '-i', '-', str(path)]
    subprocess.run(cmd, input=pcm, check=True)


def env_db(y, win=0.005):
    n = max(1, int(win * SR))
    m = np.abs(y).max(axis=1)
    k = len(m) // n
    blocks = m[:k * n].reshape(k, n).max(axis=1) if k else m[:1]
    return 20 * np.log10(blocks + 1e-9), n


def peak_time(y):
    """主峰位置（秒）：取包络里第一个达到最大值 -3 dB 的点，比绝对最大值更接近“听到的那一下”。"""
    db, n = env_db(y)
    top = db.max()
    i = int(np.argmax(db >= top - 3))
    return i * n / SR


def tail_len(y, below=-40):
    db, n = env_db(y)
    top = db.max()
    pk = int(np.argmax(db))
    after = np.where(db[pk:] > top + below)[0]
    return (after[-1] + 1) * n / SR if len(after) else 0.0


def noise_floor(y):
    """底噪（相对峰值 dB）。只在真有“安静段”时量：取最安静的 10% 块，但如果文件结尾还在明显衰减（是尾巴不是底噪），
    或全程没有比峰值低 35 dB 的地方（连续摩擦声、截出来的片段），返回 None = 量不了。"""
    db, n = env_db(y, 0.02)
    top = db.max()
    quiet = db[db < top - 35]
    if len(quiet) < max(3, 0.08 * len(db)):
        return None
    floor = float(np.median(quiet) - top)
    last = db[-max(3, int(0.3 / 0.02)):]
    if last[0] - last[-1] > 6:          # 结尾还在往下掉：是尾巴，按结尾最低处算
        floor = float(min(floor, last.min() - top))
    return floor


def clips(y):
    """削波：满格采样，或连续 3 个以上采样贴在同一个最大值（归一过的削波文件）。"""
    a = np.abs(y).max(axis=1)
    pk = a.max()
    flat = a >= pk * 0.999
    runs = np.diff(np.r_[0, flat.astype(int), 0])
    starts, ends = np.where(runs == 1)[0], np.where(runs == -1)[0]
    long_runs = int(((ends - starts) >= 3).sum())
    return int((a >= 0.999).sum()) + long_runs


def hits(y):
    """文件里有几下明显的击打（离最大值 10 dB 以内、相隔 0.15 秒以上的峰）。"""
    db, n = env_db(y, 0.01)
    from scipy.signal import find_peaks
    pk, _ = find_peaks(db, height=db.max() - 10, distance=max(1, int(0.15 / 0.01)), prominence=6)
    return len(pk)


def hp(y, hz, order=4):
    return sosfiltfilt(butter(order, hz, 'highpass', fs=SR, output='sos'), y, axis=0)


def lp(y, hz, order=4):
    return sosfiltfilt(butter(order, hz, 'lowpass', fs=SR, output='sos'), y, axis=0)


def onset_time(y, below=-30):
    """起音：包络第一次到峰值 below dB 以内的地方。"""
    db, n = env_db(y)
    return int(np.argmax(db >= db.max() + below)) * n / SR


def align(y, pre=LEAD):
    """只裁掉开头的静音：起音前留 pre 秒。峰值前的起势（铅笔划、纸滑、吸气）原样保留。"""
    on = onset_time(y)
    shift = int(round((on - pre) * SR))
    if shift > 0:
        y = y[shift:]
    elif shift < 0:
        y = np.r_[np.zeros((-shift, 2)), y]
    f = min(len(y), int(0.003 * SR))
    y = y.copy()
    y[:f] *= np.linspace(0, 1, f)[:, None]
    return y


def pad_front(y, sec):
    n = int(round(sec * SR))
    return np.r_[np.zeros((n, 2)), y] if n > 0 else y


def fade_tail(y, floor_db=-55):
    """峰值之后掉到 floor_db 以下的部分淡掉、裁掉（去掉尾巴里的底噪）。"""
    db, n = env_db(y, 0.01)
    top = db.max()
    pk = int(np.argmax(db))
    loud = np.where(db[pk:] > top + floor_db)[0]
    end = min(len(y), (pk + (loud[-1] + 1 if len(loud) else 1)) * n + int(0.05 * SR))
    y = y[:end].copy()
    f = min(len(y), int(0.08 * SR))
    y[-f:] *= np.linspace(1, 0, f)[:, None] ** 2
    return y


def norm_peak(y, db=-3.0):
    pk = np.abs(y).max()
    return y * (10 ** (db / 20) / pk) if pk > 0 else y


def room(y, amount):
    """短空间：用指数衰减的噪声当冲激响应（约 0.35 秒），左右不同，湿声按 amount 混入。"""
    if amount <= 0:
        return y
    rng = np.random.default_rng(7)
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal((n, 2)) * np.exp(-t / 0.07)[:, None]
    ir = lp(hp(ir, 300), 7000)
    ir[:int(0.012 * SR)] = 0           # 12 毫秒预延迟，干声的起音不被糊掉
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    wet = np.stack([fftconvolve(y[:, c], ir[:, c]) for c in range(2)], axis=1)
    out = np.zeros_like(wet)
    out[:len(y)] = y
    return out + wet * amount * 0.5


def cmd_info(a):
    print('文件｜峰值在｜起势｜尾巴｜底噪｜问题｜对位建议')
    for f in a.files:
        y = load(f)
        p, on = peak_time(y), onset_time(y)
        nf = noise_floor(y)
        bad = []
        top = 20 * np.log10(np.abs(y).max() + 1e-12)
        if top > 0.05:
            bad.append(f'过满 +{top:.1f} dBFS')
        c = clips(y)
        if c > 3:
            bad.append(f'削波 {c} 处')
        if nf is not None and nf > -50:
            bad.append(f'底噪高（{nf:.0f} dB）')
        h = hits(y)
        note = f'有 {h} 下/段（只要一下就截）' if h > 1 else ''
        nf_s = '量不了（连续声）' if nf is None else f'{nf:.0f} dB'
        tip = f'data-media-start={max(0, on - 0.01):.3f}，峰值对准动作：data-start = 动作时间 + 0.033 − {p - max(0, on - 0.01):.3f}'
        print(f'{Path(f).name}｜{p:.3f} 秒｜{p - on:.2f} 秒｜{tail_len(y):.2f} 秒｜{nf_s}｜'
              + ('✗ ' + '、'.join(bad) if bad else '—') + (f'；{note}' if note else '') + f'｜{tip}')


def parse_delays(items):
    out = {}
    for it in items or []:
        k, _, v = it.partition('=')
        if k not in ('low', 'body', 'detail', 'tail'):
            raise SystemExit(f'--delay 写法：层名=秒，如 detail=0.02（层名 low/body/detail/tail）：{it}')
        out[k] = float(v)
    return out


def cmd_layer(a):
    roles = [('low', a.low), ('body', a.body), ('detail', a.detail), ('tail', a.tail)]
    roles = [(r, Path(f)) for r, f in roles if f]
    if not roles:
        raise SystemExit('至少给一层：--low / --body / --detail / --tail')
    gains = {'low': a.low_gain, 'body': 0.0, 'detail': a.detail_gain, 'tail': a.tail_gain}
    delays = parse_delays(a.delay)
    parts = []
    for r, f in roles:
        y = load(f)
        y = y - y.mean(axis=0)
        if r == 'low':
            y = lp(hp(y, 30), 220)
        elif r == 'detail':
            y = hp(y, 2500)
        else:
            y = hp(y, 150)            # 只让 low 层管低频
        y = norm_peak(align(fade_tail(y)), gains[r])
        parts.append((r, y, peak_time(y)))
    # 峰值对齐：起势最长的那层不动，其余往后挪，峰值落在同一时刻；--delay 再单独往后挪
    P = max(pk for _, _, pk in parts)
    padded = [pad_front(y, P - pk + delays.get(r, 0)) for r, y, pk in parts]
    mix = np.zeros((max(len(y) for y in padded), 2))
    for y in padded:
        mix[:len(y)] += y
    mix = room(mix, a.room)
    mix = norm_peak(fade_tail(mix), a.peak)
    save(a.out, mix)
    pk = peak_time(mix)
    print(f'叠好了：{a.out}（{len(mix) / SR:.2f} 秒，{"、".join(r for r, _, _ in parts)} {len(parts)} 层，峰值在 {pk:.3f} 秒，'
          f'起势 {pk - onset_time(mix):.2f} 秒）')
    print(f'铺时间线（让峰值对准动作）：data-media-start="0"，data-start = 动作时间 + 0.033 − {pk:.3f}；'
          '起势长的声音（划线、滑动）要让起势和动作一起开始的，就 data-start = 动作开始时间')
    if len(parts) > 4:
        print('  层数超过 4：主角级重击 3–4 层就够，多了会糊')


def cmd_vary(a):
    y0 = load(a.file)
    out = Path(a.out or Path(a.file).parent)
    rng = np.random.default_rng(a.seed)
    steps = [0.0] + list(rng.choice([-2, -1.5, -1, -0.5, 0.5, 1, 1.5], size=max(0, a.n - 1), replace=a.n - 1 > 7))
    for i, st in enumerate(steps[:a.n]):
        r = 2 ** (st / 12)
        # 变调（连带时长微变，像不同的一下），重采样回 48 kHz
        idx = np.arange(0, len(y0) - 1, r)
        y = np.stack([np.interp(idx, np.arange(len(y0)), y0[:, c]) for c in range(2)], axis=1)
        if i:
            tilt = rng.uniform(-1, 1)          # 亮度略变：混一点高通或低通
            y = y + 0.25 * tilt * (hp(y, 3000) if tilt > 0 else lp(y, 1500) - y)
        y = norm_peak(align(y), a.peak - (rng.uniform(0, 1.5) if i else 0))
        f = out / f'{Path(a.file).stem}_v{i + 1}.wav'   # 文件名带 _vN：声音体检把它们当同一个声音计数
        save(f, y)
        print(f'{f.name}：变调 {st:+.1f} 半音，峰值在 {peak_time(y):.3f} 秒')
    print('每次用不同的一条。注意：变体只是同一个声音微调，听着还是一个声音——同一种动作出现 4 次以上，'
          '要用 2–3 个不同的原始素材各出几条变体混着用（声音体检按原始素材计数）')


def cmd_clean(a):
    out = Path(a.out)
    for f in a.files:
        y = load(f)
        nf0 = noise_floor(y)
        y = hp(y - y.mean(axis=0), 30)
        y = norm_peak(fade_tail(align(y)), a.peak)
        dst = out / (Path(f).stem + '.wav') if out.suffix == '' else out
        save(dst, y)
        nfs = '量不了' if nf0 is None else f'{nf0:.0f} dB' + ('，太高，换一条更干净的' if nf0 > -45 else '')
        print(f'{Path(f).name} → {dst}（峰值在 {peak_time(y):.3f} 秒；原底噪 {nfs}）')


def main(argv=None):
    ap = argparse.ArgumentParser(description='音效加工：查、叠层、变体、清理')
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('info', help='查峰值位置、底噪、削波')
    i.add_argument('files', nargs='+')
    l = sub.add_parser('layer', help='叠层做一个音效')
    l.add_argument('out')
    l.add_argument('--low'); l.add_argument('--body'); l.add_argument('--detail'); l.add_argument('--tail')
    l.add_argument('--low-gain', type=float, default=-4, help='低频层比主体低几 dB（默认 -4）')
    l.add_argument('--detail-gain', type=float, default=-8)
    l.add_argument('--tail-gain', type=float, default=-10)
    l.add_argument('--room', type=float, default=0.25, help='空间感 0–1（默认 0.25；干脆的界面音用 0–0.1，大场面重击 0.4）')
    l.add_argument('--peak', type=float, default=-3)
    l.add_argument('--delay', action='append', help='某层晚一点，如 --delay detail=0.015（可写多次）')
    v = sub.add_parser('vary', help='出几条变体')
    v.add_argument('file')
    v.add_argument('--n', type=int, default=4)
    v.add_argument('--out')
    v.add_argument('--seed', type=int, default=1)
    v.add_argument('--peak', type=float, default=-3)
    c = sub.add_parser('clean', help='去直流、裁开头、淡尾巴底噪、归一')
    c.add_argument('files', nargs='+')
    c.add_argument('--out', required=True, help='输出目录（多个文件）或文件名（一个文件）')
    c.add_argument('--peak', type=float, default=-3)
    a = ap.parse_args(argv)
    {'info': cmd_info, 'layer': cmd_layer, 'vary': cmd_vary, 'clean': cmd_clean}[a.cmd](a)


if __name__ == '__main__':
    main()
