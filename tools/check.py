#!/usr/bin/env python3
"""成片检查：完整解码一遍（有坏帧会报错），再量时长、分辨率、帧率、帧数、音轨，查黑帧、静音、定格，量响度和真峰值。不改任何文件。

用法：python3 tools/check.py <成片.mp4> [--require-audio] [--expect 1080x1920@30] [--expect-duration 秒]
                                       [--allow-freeze] [--json]
  --require-audio        没有音轨就算失败（有配音或配乐的片都该加）
  --expect WxH[@帧率]    分辨率（和帧率）不符就算失败，例：1080x1920@30
  --expect-duration 秒   时长和这个数相差超过 0.5 秒就算失败
  --allow-freeze         不查定格（片子本来就有长时间静止画面时用）
  --json                 输出 JSON（含 failures、warnings），方便脚本读

结果分两类：
  失败项（退出码 1）：读不了/解码出错、没有画面、缺时长、没有音轨且要求有（--require-audio）、
                      尺寸/帧率/时长与预期不符、整段（≥90%）黑屏/静音/定格；
  提醒项（不改变退出码）：局部黑帧（≥0.5 秒）、静音（≥2 秒，约 -50 dB 以下）、定格（≥2 秒）、
                      响度低于 -20 或高于 -12 LUFS、真峰值高于 -1 dBTP、没有音轨。
注意：量出来的是数字，不是“好不好听”；真听过才说听过，没听过就如实说没听过（docs/看和听.md）。
"""
import argparse, json, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kvconfig import cfg

BLACK_MIN, SILENCE_MIN, SILENCE_DB, FREEZE_MIN = 0.5, 2.0, -50, 2.0
LUFS_LOW, LUFS_HIGH, TP_MAX, DUR_TOL = -20.0, -12.0, -1.0, 0.5
WHOLE = 0.9     # 异常段占全片这么多以上，算“整段”，记为失败


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fps_of(s):
    for k in ('avg_frame_rate', 'r_frame_rate'):
        v = s.get(k) or ''
        if '/' in v:
            a, _, b = v.partition('/')
            a, b = num(a), num(b)
            if a and b:
                return a / b
        elif num(v):
            return num(v)
    return None


def pair_segments(starts_ends, total):
    """[(start, end|None)] → [{start,end,dur}]；没有 end 的算到片尾。"""
    out = []
    for s, e in starts_ends:
        e = total if e is None else e
        if total is not None:
            e = min(e, total)
        out.append({'start': round(s, 2), 'end': round(e, 2), 'dur': round(max(0.0, e - s), 2)})
    return out


def parse_pairs(text, start_re, end_re):
    res, cur = [], None
    for line in text.splitlines():
        m = re.search(start_re, line)
        if m:
            if cur is not None:
                res.append((cur, None))
            cur = float(m.group(1))     # blackdetect 把起止写在同一行，所以不能 continue
        m = re.search(end_re, line)
        if m and cur is not None:
            res.append((cur, float(m.group(1)))); cur = None
    if cur is not None:
        res.append((cur, None))
    return res


def main():
    ap = argparse.ArgumentParser(description='成片检查', usage='python3 tools/check.py <成片.mp4> [选项]')
    ap.add_argument('file', help='成片路径')
    ap.add_argument('--require-audio', action='store_true', help='没有音轨就算失败')
    ap.add_argument('--expect', help='预期分辨率和帧率，例 1080x1920@30')
    ap.add_argument('--expect-duration', type=float, help='预期时长（秒），容差 0.5 秒')
    ap.add_argument('--allow-freeze', action='store_true', help='不查定格')
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    a = ap.parse_args()
    exp = None
    if a.expect:
        m = re.fullmatch(r'(\d+)[xX](\d+)(?:@(\d+(?:\.\d+)?))?', a.expect.strip())
        if not m:
            sys.exit('--expect 格式应为 1080x1920@30（帧率可省）')
        exp = (int(m.group(1)), int(m.group(2)), float(m.group(3)) if m.group(3) else None)
    f = a.file
    if not Path(f).is_file():
        sys.exit('找不到文件：' + f)
    ffmpeg, ffprobe = cfg('ffmpeg', 'ffmpeg'), cfg('ffprobe', 'ffprobe')
    fails, warns = [], []
    res = {'file': f}

    p = subprocess.run([ffprobe, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', f], capture_output=True, text=True)
    if p.returncode:
        sys.exit('读不了这个文件：' + p.stderr[-300:])
    info = json.loads(p.stdout or '{}')
    streams = info.get('streams') or []
    v = next((s for s in streams if s.get('codec_type') == 'video'), None)
    au = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    dur = num((info.get('format') or {}).get('duration')) or (num(v.get('duration')) if v else None) or (num(au.get('duration')) if au else None)
    res['duration'] = dur
    res['hasAudio'] = au is not None
    if dur is None:
        fails.append('读不到时长（文件可能没写完整）')
    if v:
        w, h, fps = v.get('width'), v.get('height'), fps_of(v)
        res.update(width=w, height=h, fps=round(fps, 3) if fps else None, codec=v.get('codec_name'))
    else:
        w = h = fps = None
        fails.append('没有画面轨')
    if exp and v:
        if (w, h) != exp[:2]:
            fails.append(f'分辨率 {w}x{h}，预期 {exp[0]}x{exp[1]}')
        if exp[2] is not None and (fps is None or abs(fps - exp[2]) > 0.01):
            fails.append(f'帧率 {fps and round(fps, 3)}，预期 {exp[2]:g}')
    if a.expect_duration is not None and dur is not None and abs(dur - a.expect_duration) > DUR_TOL:
        fails.append(f'时长 {dur:.2f} 秒，预期 {a.expect_duration:g} 秒（容差 {DUR_TOL} 秒）')

    # 一遍完整解码，同时查黑帧、定格、静音，并数帧
    cmd = [ffmpeg, '-hide_banner', '-nostats', '-v', 'info', '-xerror', '-progress', 'pipe:1', '-i', f]
    if v:
        vf = f'blackdetect=d={BLACK_MIN}:pix_th=0.10'
        if not a.allow_freeze:
            vf += f',freezedetect=n=-60dB:d={FREEZE_MIN}'
        cmd += ['-map', '0:v:0', '-vf', vf]
    if au:
        cmd += ['-map', '0:a:0', '-af', f'silencedetect=n={SILENCE_DB}dB:d={SILENCE_MIN}']
    cmd += ['-f', 'null', '-']
    d = subprocess.run(cmd, capture_output=True, text=True)
    res['decodeOk'] = d.returncode == 0
    if d.returncode:
        fails.append('完整解码失败：' + (d.stderr.strip().splitlines() or ['未知错误'])[-1][-200:])
    frames = re.findall(r'^frame=\s*(\d+)', d.stdout, re.M)
    res['frames'] = int(frames[-1]) if frames and v else None
    log = d.stderr
    segs = {}
    if v:
        segs['black'] = pair_segments(parse_pairs(log, r'black_start:(-?[\d.]+)', r'black_end:(-?[\d.]+)'), dur)
        if not a.allow_freeze:
            segs['freeze'] = pair_segments(parse_pairs(log, r'freeze_start:\s*(-?[\d.]+)', r'freeze_end:\s*(-?[\d.]+)'), dur)
    if au:
        segs['silence'] = pair_segments(parse_pairs(log, r'silence_start:\s*(-?[\d.]+)', r'silence_end:\s*(-?[\d.]+)'), dur)
    res['segments'] = segs
    names = {'black': '黑帧', 'freeze': '定格', 'silence': '静音'}
    for k, lst in segs.items():
        for sg in lst:
            whole = dur and sg['dur'] >= dur * WHOLE
            msg = f"{names[k]} {sg['start']:.2f}–{sg['end']:.2f} 秒（{sg['dur']:.2f} 秒）"
            (fails if whole else warns).append(('整段' if whole else '') + msg)

    # 响度
    if not au:
        (fails if a.require_audio else warns).append('没有音轨（静音视频）' + ('，但要求有声音（--require-audio）' if a.require_audio else ''))
    else:
        m = subprocess.run([ffmpeg, '-hide_banner', '-nostats', '-i', f, '-map', '0:a:0', '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
        i = re.findall(r'I:\s+(-?[\d.]+) LUFS', m); pk = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', m)
        lufs, tp = (num(i[-1]) if i else None), (num(pk[-1]) if pk else None)
        res.update(audioCodec=au.get('codec_name'), sampleRate=au.get('sample_rate'), channels=au.get('channels'), lufs=lufs, truePeak=tp)
        if lufs is None:
            warns.append('没量出响度')
        elif lufs < LUFS_LOW:
            warns.append(f'响度 {lufs} LUFS 偏小（低于 {LUFS_LOW:g}）')
        elif lufs > LUFS_HIGH:
            warns.append(f'响度 {lufs} LUFS 偏大（高于 {LUFS_HIGH:g}）')
        if tp is not None and tp > TP_MAX:
            warns.append(f'真峰值 {tp} dBTP 超过 {TP_MAX:g}，可能削波')

    res['failures'], res['warnings'], res['ok'] = fails, warns, not fails
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(f"时长 {dur:.2f} 秒" if dur is not None else '时长 未知', end='')
        print((f"，画面 {w}x{h} {res.get('fps')}fps {res.get('codec')}，{res['frames']} 帧" if res.get('frames') is not None else f"，画面 {w}x{h} {res.get('fps')}fps {res.get('codec')}") if v else '，没有画面')
        print('完整解码：' + ('通过' if res['decodeOk'] else '失败'))
        if au:
            print(f"声音：{au.get('codec_name')} {au.get('sample_rate')}Hz {au.get('channels')}声道；整体响度 {res.get('lufs', '?')} LUFS，真峰值 {res.get('truePeak', '?')} dBTP（只是数字，不等于听过）")
        else:
            print('声音：没有音轨')
        for k in segs:
            print(f"{names[k]}：" + ('；'.join(f"{s['start']:.2f}–{s['end']:.2f} 秒" for s in segs[k]) or '没有'))
        for x in warns:
            print('提醒：' + x)
        for x in fails:
            print('失败：' + x)
        print('结果：' + ('不通过，%d 项失败' % len(fails) if fails else '通过' + ('（有 %d 项提醒）' % len(warns) if warns else '')))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
