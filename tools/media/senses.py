#!/usr/bin/env python3
"""助手自测：当前模型能不能真的“听音频”“看视频”。出一道随机小题，答对才算这次会话有这个能力。

为什么要测：有的模型能原生读音频、视频文件，就应该直接听、直接看，不用退回抽帧和数字；
但也有模型或命令行“假装听了”。答一道只有真听到、真看到才答得出的题，比自称可靠。

题目：
  听.wav  一句话念出一串 4 位数字（口令）
  看.mp4  几段纯色画面（问颜色顺序），声音里念另一串 3 位数字
用系统自带的朗读（Mac 的 say、Windows 的 System.Speech、Linux 的 espeak）生成；都没有时退回“数几声嘀”，
数短促声音的个数大模型常差一两声，所以那种题答错不一定是听不到（会提示）。

用法：
  python3 tools/media/senses.py make [--out <目录>]
      出题，打印文件路径。答案存在 <目录>/answer.json 里（只存哈希）。出题后不要打开它，
      也不要用 ffprobe、ffmpeg、识别工具或脚本分析这些文件。
  python3 tools/media/senses.py check --dir <目录> [--audio 口令] [--colors 颜色顺序] [--video-audio 口令] [--who 模型名]
      对答案。颜色用 红 绿 蓝 黄 白 紫 里的字，按出现顺序写，如 “蓝,红,黄”。
      通过的能力写进 local/助手能力.json（按模型名记日期；换了模型要重测）。

默认目录在 <tmp_root>/senses-<随机>/，测完自己删。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kvconfig import ROOT, cfg  # noqa: E402

COLORS = {'红': 'red', '绿': 'green', '蓝': 'blue', '黄': 'yellow', '白': 'white', '紫': 'purple'}
RECORD = ROOT / 'local' / '助手能力.json'


def h(salt: str, v: str) -> str:
    return hashlib.sha256((salt + '|' + v).encode()).hexdigest()


def plan(rng: random.Random) -> dict:
    """随机出题内容（测试可以用固定种子复现）。"""
    names = rng.sample(list(COLORS), rng.randint(3, 4))
    return {'salt': '%016x' % rng.getrandbits(64),
            'audio_code': ''.join(rng.choice('123456789') for _ in range(4)),
            'video_code': ''.join(rng.choice('123456789') for _ in range(3)),
            'colors': names, 'segs': [round(rng.uniform(1.2, 2.2), 2) for _ in names],
            'beeps_a': rng.randint(2, 6), 'beeps_v': rng.randint(1, 4), 'rng': rng}


def tts(text: str, out: Path) -> bool:
    """用系统自带朗读把 text 念成 wav。成功返回 True。"""
    ffmpeg = cfg('ffmpeg', 'ffmpeg')
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / 'raw'
        sysname = platform.system()
        try:
            if sysname == 'Darwin' and shutil.which('say'):
                raw = raw.with_suffix('.aiff')
                subprocess.run(['say', '-o', str(raw), text], check=True, capture_output=True, timeout=60)
            elif sysname == 'Windows':
                raw = raw.with_suffix('.wav')
                ps = ('Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; '
                      f'$s.SetOutputToWaveFile("{raw}"); $s.Speak("{text}"); $s.Dispose()')
                subprocess.run(['powershell', '-NoProfile', '-Command', ps], check=True, capture_output=True, timeout=60)
            elif shutil.which('espeak-ng') or shutil.which('espeak'):
                raw = raw.with_suffix('.wav')
                subprocess.run([shutil.which('espeak-ng') or shutil.which('espeak'), '-w', str(raw), text],
                               check=True, capture_output=True, timeout=60)
            else:
                return False
        except (subprocess.SubprocessError, OSError):
            return False
        if not raw.exists():
            return False
        r = subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(raw), '-ar', '44100', '-ac', '1', '-map_metadata', '-1', str(out)],
                           capture_output=True)
        return r.returncode == 0 and out.exists()


def spoken(code: str, lead: str) -> str:
    return f'{lead} {" ".join(code)}. Again, {" ".join(code)}.'


def beeps(times: list[float], total: float, freq: int, out: Path) -> None:
    parts = '+'.join(f'between(t,{t:.2f},{t + 0.18:.2f})' for t in times)
    subprocess.run([cfg('ffmpeg', 'ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    f"aevalsrc='0.5*sin(2*PI*{freq}*t)*({parts})':s=44100:d={total:.2f}", '-map_metadata', '-1', str(out)], check=True)


def spaced(rng: random.Random, n: int, start: float, end: float) -> list[float]:
    while True:
        ts = sorted(round(rng.uniform(start, end), 2) for _ in range(n))
        if all(b - a >= 0.45 for a, b in zip(ts, ts[1:])):
            return ts


def duration(path: Path) -> float:
    r = subprocess.run([cfg('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def make(out: Path, p: dict, use_tts: bool = True) -> int:
    ffmpeg = cfg('ffmpeg', 'ffmpeg')
    rng = p['rng']
    out.mkdir(parents=True, exist_ok=True)
    speech = use_tts and tts(spoken(p['audio_code'], 'The code is'), out / '听.wav')
    if not speech:
        n = p['beeps_a']
        beeps(spaced(rng, n, 0.3, 0.6 + n * 0.8), 1.0 + n * 0.8, 880, out / '听.wav')
    with tempfile.TemporaryDirectory() as td:
        va = Path(td) / 'va.wav'
        if speech and tts(spoken(p['video_code'], 'The second code is'), va):
            total = max(sum(p['segs']), duration(va) + 0.5)
        else:
            speech = False
            total = sum(p['segs'])
            beeps(spaced(rng, p['beeps_v'], 0.3, total - 0.4), total, 660, va)
        segs = [d * total / sum(p['segs']) for d in p['segs']]   # 画面拉到和声音一样长
        files = []
        for i, (c, d) in enumerate(zip(p['colors'], segs)):
            f = Path(td) / f'{i}.mp4'
            subprocess.run([ffmpeg, '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c={COLORS[c]}:s=320x240:r=25:d={d:.2f}',
                            '-pix_fmt', 'yuv420p', str(f)], check=True)
            files.append(f)
        lst = Path(td) / 'l.txt'
        lst.write_text(''.join(f"file '{f}'\n" for f in files))
        subprocess.run([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lst), '-i', str(va),
                        '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-c:a', 'aac', '-map_metadata', '-1', str(out / '看.mp4')], check=True)
    s = p['salt']
    ans = {'salt': s, 'kind': 'speech' if speech else 'beeps', 'colors': h(s, ','.join(p['colors']))}
    if speech:
        ans.update(audio=h(s, p['audio_code']), video_audio=h(s, p['video_code']))
    else:
        ans.update(audio=h(s, str(p['beeps_a'])), video_audio=h(s, str(p['beeps_v'])))
    (out / 'answer.json').write_text(json.dumps(ans), 'utf-8')
    q_a, q_v = ('念的口令是哪几个数字？', '声音里念的第二个口令是哪几个数字？') if speech else ('一共响了几声“嘀”？', '声音里响了几声“嘀”？')
    print(f'题目已出：\n  {out / "听.wav"}  —— {q_a}\n  {out / "看.mp4"}  —— 画面依次是哪几种颜色？{q_v}')
    if not speech:
        print('（这台电脑没有系统朗读，退回了数“嘀”声的题：数短声音的个数模型常差一两声，答错不一定是听不到。）')
    print('用你自己的音频、视频输入去读这两个文件，先写下答案；不要用 ffprobe、ffmpeg、识别工具或脚本分析它们，也不要打开 answer.json。')
    print(f'然后：python3 {Path(__file__)} check --dir "{out}" --audio <答案> --colors <颜色,颜色,…> --video-audio <答案> --who <你的模型名>')
    return 0


def check(a) -> int:
    d = Path(a.dir)
    ans = json.loads((d / 'answer.json').read_text('utf-8'))
    salt = ans['salt']
    digits = lambda v: ''.join(ch for ch in str(v) if ch.isdigit())   # noqa: E731
    res = {}
    if a.audio is not None:
        res['听音频'] = h(salt, digits(a.audio)) == ans['audio']
    if a.colors:
        names = [x.strip() for x in a.colors.replace('，', ',').replace('、', ',').split(',') if x.strip()]
        res['看视频画面'] = h(salt, ','.join(names)) == ans['colors']
    if a.video_audio is not None:
        res['视频里的声音'] = h(salt, digits(a.video_audio)) == ans['video_audio']
    if not res:
        print('没给答案：至少写 --audio、--colors 或 --video-audio 之一。', file=sys.stderr)
        return 2
    for k, v in res.items():
        print(f'{k}：{"答对，这次会话可以直接用" if v else "答错，按“不能”处理（抽帧、测数字，汇报写没听过 / 没看过）"}')
    if ans.get('kind') == 'beeps' and not all(res.values()):
        print('注意：这道是数“嘀”声的题，数个数容易差一两声；声音那几项答错时，可以再拿一段已知内容的人声试一次再下结论。')
    if a.who:
        RECORD.parent.mkdir(exist_ok=True)
        rec = json.loads(RECORD.read_text('utf-8')) if RECORD.exists() else {}
        rec[a.who] = {'日期': date.today().isoformat(), **res}
        RECORD.write_text(json.dumps(rec, ensure_ascii=False, indent=1), 'utf-8')
        print(f'已记进 {RECORD}')
    return 0 if all(res.values()) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('make')
    m.add_argument('--out')
    m.add_argument('--no-tts', action='store_true', help='不用系统朗读，出数“嘀”声的题')
    c = sub.add_parser('check')
    c.add_argument('--dir', required=True)
    c.add_argument('--audio')
    c.add_argument('--colors')
    c.add_argument('--video-audio')
    c.add_argument('--who')
    a = ap.parse_args()
    if a.cmd == 'make':
        seed = os.environ.get('KV_SENSES_SEED')   # 只给测试用
        rng = random.Random(int(seed)) if seed else random.SystemRandom()
        base = Path(a.out) if a.out else Path(cfg('tmp_root') or tempfile.gettempdir()) / f'senses-{rng.getrandbits(24):06x}'
        return make(base, plan(rng), use_tts=not a.no_tts)
    return check(a)


if __name__ == '__main__':
    sys.exit(main())
