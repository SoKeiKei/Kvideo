"""整条配音切句对齐（voice align）和语音识别接口（voice transcribe）。由 voiceover.py 的子命令调用。

  align <集目录> --audio <整条录音> [--asr <识别结果.json>] [--force] [--keep-gaps]
      把一整条录音按配音稿的行切成 assets/audio/lines/001.wav…，voice.json 用 import 引擎，再跑 render。
      不给 --asr：靠停顿切（不用任何模型）；对不上就报错、不写任何文件。
      给 --asr：用识别结果的文字和时间，与配音稿逐字对齐。
  transcribe <音频或视频> --engine <名字> [--out 路径.json] [--lang zh]
      调 local/asr_engines/<名字>/ 里接入的识别工具，输出统一格式 kv-asr/1 (+ .txt、.srt)。

字幕文字永远以稿子为准；识别结果只提供时间。大模型听音频给的时间不可靠，所以 timestamps 为 none 的结果不能用来对齐。
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from difflib import SequenceMatcher

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voiceover as vo  # noqa: E402
from voiceover import VoiceoverError, SR, KV_ROOT, GUIDE, write_atomic, srt_time  # noqa: E402

HOP = 0.01             # 能量分析的帧长（秒）
MIN_PAUSE = 0.12       # 短于这个的静音不算“停顿”（逗号一般 0.1–0.25 秒，句间一般 ≥ 0.3 秒；0.05 秒的几乎没停顿一定不算）
RATE_W, PAUSE_W = 10.0, 0.5  # choose_cuts 的权重：段时长/字数偏差的代价、切在长停顿上的奖励。用 say 合成的 ~700 组随机停顿（0.15–1.2 秒，含比句间停顿还长的逗号停顿）扫过：字数比例要压过停顿长度，否则会误切在逗号上
MARGIN = 0.08          # 切点两侧各留的余量（秒）。import 引擎还会裁头尾静音并留 trim_pad_s=0.05，所以这里要 ≥ 它，字头字尾才不会被吃
# 合理性检查：每段“秒/字”与中位数的比值。中文口播同一人语速比较稳，但行内有逗号停顿、数字读法不同，
# 所以放宽到 1.6 倍；不足 4 个字的短行本来就不稳，放宽到 3 倍。超过就判“对不上”。
RATE_RATIO, RATE_RATIO_SHORT, SHORT_CHARS = 1.6, 3.0, 4
MATCH_MIN = 0.7        # --asr：配音稿里被识别文字匹配上的字数占比低于此值 → 对得太差，报错
ASR_SCHEMA = 'kv-asr/1'
ASR_KINDS = ('word', 'segment', 'none')
ASR_DIR_NAME = 'asr_engines'


def norm_chars(text: str) -> str:
    """只留文字和数字（中日韩字也算），去掉标点空格，英文转小写。"""
    return ''.join(c.lower() for c in text if c.isalnum())


# ---------------------------------------------------------------- 音频
def load_audio(src: Path, tmp: Path) -> np.ndarray:
    if not src.is_file():
        raise VoiceoverError(f'找不到录音：{src}')
    dst = tmp / 'in48k.wav'
    vo.to_48k_mono(src, dst)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', wavfile.WavFileWarning)
        sr, y = wavfile.read(dst)
    y = y.astype(np.float32) / (32768.0 if y.dtype == np.int16 else 1.0)
    return y.mean(axis=1) if y.ndim > 1 else y


def frame_db(y: np.ndarray) -> np.ndarray:
    hop = int(SR * HOP)
    n = len(y) // hop
    if n < 10:
        raise VoiceoverError('录音太短，没法分析')
    return 20 * np.log10(np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(axis=1)) + 1e-9)


def speech_threshold(db: np.ndarray) -> float:
    """自适应：比底噪高 10 dB，且比大声处低 38 dB 以内；限制在 -60..-28 dB。录音干净时约 -55，有底噪时自动抬高。"""
    return float(np.clip(max(np.percentile(db, 10) + 10, np.percentile(db, 98) - 38), -60.0, -28.0))


def silent_runs(db: np.ndarray, thr: float) -> list[tuple[int, int]]:
    quiet = db < thr
    runs, i, n = [], 0, len(db)
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    return runs


def speech_bounds(db: np.ndarray, thr: float) -> tuple[int, int]:
    loud = np.where(db >= thr)[0]
    if not len(loud):
        raise VoiceoverError('录音里没检测到声音（全是静音？）')
    return int(loud[0]), int(loud[-1]) + 1


# ---------------------------------------------------------------- 方式一：按停顿切
def choose_cuts(cands: list[tuple[float, float]], weights: list[int], s0: float, s1: float) -> list[int] | None:
    r = choose_cuts_cost(cands, weights, s0, s1)
    return None if r is None else r[0]


def choose_cuts_cost(cands: list[tuple[float, float]], weights: list[int], s0: float, s1: float) -> tuple[list[int], float] | None:
    """在候选停顿 [(起, 止)] 里选 N-1 个切点。目标：每段（说话部分）时长 ∝ 字数，且切在长停顿上。
    代价 = Σ 3·ln(段时长/(字数·基准语速))² − Σ 2·ln(min(停顿长度,1)/0.12)；基准语速先用全长估，选完用中位数再选一遍。"""
    n_lines, n_cut = len(weights), len(weights) - 1
    if n_cut == 0:
        return [], 0.0
    if len(cands) < n_cut:
        return None
    ps = np.array([c[0] for c in cands]); pe = np.array([c[1] for c in cands])
    reward = -PAUSE_W * np.log(np.minimum(pe - ps, 1.0) / MIN_PAUSE)
    w = [max(x, 1) for x in weights]
    rate = (s1 - s0) / sum(w) * 0.92
    best = None
    for _ in range(2):
        def seg(k: int, b, e):          # 第 k 段（0 起），b 起点数组、e 终点数组，返回代价矩阵
            sp = e - b
            with np.errstate(divide='ignore', invalid='ignore'):
                c = RATE_W * np.log(sp / (w[k] * rate)) ** 2
            return np.where(sp > 0.02, c, np.inf)
        m = len(cands)
        dp = [seg(0, np.full(m, s0), ps) + reward]
        back = []
        for k in range(1, n_cut):
            mat = seg(k, pe[:, None], ps[None, :]) + dp[-1][:, None] + reward[None, :]
            back.append(np.argmin(mat, axis=0)); dp.append(mat.min(axis=0))
        last = dp[-1] + seg(n_lines - 1, pe, np.full(m, s1))
        j = int(np.argmin(last))
        if not np.isfinite(last[j]):
            return None
        idx = [j]
        for b in reversed(back):
            idx.append(int(b[idx[-1]]))
        idx.reverse()
        best, best_cost = idx, float(last[j])
        bounds = [s0] + [x for i in idx for x in (ps[i], pe[i])] + [s1]
        sp = [bounds[2 * k + 1] - bounds[2 * k] for k in range(n_lines)]
        rate = float(np.median([s / x for s, x in zip(sp, w)]))
    return best, best_cost


def check_rates(speech: list[tuple[float, float]], weights: list[int]) -> str | None:
    """每段 秒/字 与中位数比；返回“对不上”的原因，没问题返回 None。"""
    rates = [(b - a) / max(w, 1) for (a, b), w in zip(speech, weights)]
    med = float(np.median(rates))
    bad = []
    for i, (r, w) in enumerate(zip(rates, weights), 1):
        lim = RATE_RATIO_SHORT if w < SHORT_CHARS else RATE_RATIO
        if r > med * lim or r < med / lim:
            bad.append(f'第 {i} 行（{r:.2f} 秒/字，中位数 {med:.2f}）')
    return ('这些行的语速和别的行差太多：' + '、'.join(bad)) if bad else None


# ---------------------------------------------------------------- 方式二：识别结果对齐
def load_asr(path: Path) -> dict:
    if not path.is_file():
        raise VoiceoverError(f'找不到识别结果：{path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        raise VoiceoverError(f'{path.name} 不是合法 JSON：{exc}') from exc
    where = f'识别结果 {path.name}'
    if not isinstance(data, dict) or data.get('schema') != ASR_SCHEMA or not isinstance(data.get('segments'), list):
        raise VoiceoverError(f'{where} 格式不对：要有 "schema": "{ASR_SCHEMA}" 和 "segments" 列表（见 {GUIDE} 第三节）')
    kind = data.get('timestamps')
    if kind not in ASR_KINDS:
        raise VoiceoverError(f'{where} 的 timestamps 必须是 {"/".join(ASR_KINDS)}，现在是 {kind!r}')
    for i, s in enumerate(data['segments'], 1):
        if not isinstance(s, dict) or not isinstance(s.get('text'), str):
            raise VoiceoverError(f'{where} 第 {i} 段没有 text')
        if kind != 'none':
            for k in ('start', 'end'):
                if isinstance(s.get(k), bool) or not isinstance(s.get(k), (int, float)):
                    raise VoiceoverError(f'{where} 第 {i} 段缺 {k}（timestamps 是 {kind}，每段都要有时间）')
        if kind == 'word':
            ws = s.get('words')
            if not isinstance(ws, list) or not ws or any(
                    not isinstance(x, dict) or not isinstance(x.get('text'), str) or
                    any(isinstance(x.get(k), bool) or not isinstance(x.get(k), (int, float)) for k in ('start', 'end')) for x in ws):
                raise VoiceoverError(f'{where} 第 {i} 段缺 words（timestamps 是 word，每段要有 words，每个词有 start/end/text）')
    return data


def asr_char_times(asr: dict) -> tuple[str, list[tuple[float, float]]]:
    """识别结果 → (归一化文字, 每个字的 (起, 止))。词内、没有词时段内的字按字数均分时间。"""
    chars, times = [], []
    for s in asr['segments']:
        units = s['words'] if asr['timestamps'] == 'word' else [s]
        for u in units:
            t = norm_chars(u['text'])
            if not t:
                continue
            a, b = float(u['start']), float(u['end'])
            for k, ch in enumerate(t):
                chars.append(ch)
                times.append((a + (b - a) * k / len(t), a + (b - a) * (k + 1) / len(t)))
    return ''.join(chars), times


def align_asr(lines: list[str], asr: dict) -> tuple[list[tuple[float, float]], list[float], float]:
    """配音稿每行 → 估计的 (起, 止) 秒；同时返回每行匹配率和总匹配率。"""
    script = [norm_chars(l) for l in lines]
    joined = ''.join(script)
    a_text, a_times = asr_char_times(asr)
    if not a_text or not joined:
        raise VoiceoverError('识别结果里没有文字，或配音稿没有文字')
    match_at: dict[int, int] = {}
    for blk in SequenceMatcher(None, joined, a_text, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            match_at[blk.a + k] = blk.b + k
    total = len(match_at) / len(joined)
    if total < MATCH_MIN:
        raise VoiceoverError(f'识别文字和配音稿只对上 {total:.0%}（要求至少 {MATCH_MIN:.0%}），可能录音和稿子不是同一份，或识别质量太差。没有写任何文件')
    rate = (a_times[-1][1] - a_times[0][0]) / len(a_text)
    est: list = [None] * len(lines)
    ratios, base = [], 0
    for i, s in enumerate(script):
        hit = [(k, match_at[base + k]) for k in range(len(s)) if base + k in match_at]
        ratios.append(len(hit) / len(s) if s else 1.0)
        if hit:
            (k0, j0), (k1, j1) = hit[0], hit[-1]
            est[i] = (max(a_times[j0][0] - k0 * rate, 0.0), a_times[j1][1] + (len(s) - 1 - k1) * rate)
        base += len(s)
    for i in range(len(est)):          # 一个字都没匹配上的行：夹在左右邻居之间按字数分
        if est[i] is None:
            j = i
            while j < len(est) and est[j] is None:
                j += 1
            lo = est[i - 1][1] if i else 0.0
            hi = est[j][0] if j < len(est) else a_times[-1][1]
            w = [max(len(script[x]), 1) for x in range(i, j)]
            acc = lo
            for x, wx in zip(range(i, j), w):
                nxt = acc + (hi - lo) * wx / sum(w)
                est[x] = (acc, nxt)
                acc = nxt
    return est, ratios, total


def snap_boundary(db: np.ndarray, thr: float, lo: float, hi: float) -> tuple[float, float]:
    """在 [lo,hi] 秒附近找最像“停顿”的静音，返回 (停顿起, 停顿止)；找不到就返回同一个点（中点）。"""
    mid = (lo + hi) / 2
    a, b = max(int((min(lo, hi) - 0.25) / HOP), 0), min(int((max(lo, hi) + 0.25) / HOP) + 1, len(db))
    best, score = None, -1e9
    for i, j in silent_runs(db[a:b], thr):
        i, j = i + a, j + a
        if (j - i) * HOP < 0.04:
            continue
        s = (j - i) * HOP - 0.5 * abs((i + j) / 2 * HOP - mid)
        if s > score:
            best, score = (i * HOP, j * HOP), s
    return best if best else (mid, mid)


# ---------------------------------------------------------------- 主流程
def read_script(project: Path) -> tuple[dict | None, list[str], list[str], str]:
    """(已有的 voice.json 或 None, 母稿行, 配音稿行, 稿子路径写法)。"""
    if (project / 'script' / 'voice.json').is_file():
        cfg = vo.load_config(project)
        rel = cfg.get('script', 'script/vo_yue.txt')
        master = vo.read_lines(vo.resolve(project, rel))
        return cfg, master, vo.apply_replacements(master, cfg), rel
    for rel in ('script/vo_tts.txt', 'script/vo_master.txt'):
        if (project / rel).is_file():
            lines = vo.read_lines(project / rel)
            return None, lines, lines, rel
    raise VoiceoverError('找不到稿子：script/vo_tts.txt（或 vo_master.txt）。整条配音要先有逐行的稿子才能切')


def lines_dir_files(d: Path) -> list[Path]:
    return [f for f in d.iterdir() if f.is_file() and not f.name.startswith('.')] if d.is_dir() else []


def align(project: Path, audio: Path, asr_path: Path | None = None, *, force: bool = False, keep_gaps: bool = False,
          render: bool = True, keep_timing: bool = False) -> dict:
    project = project.resolve()
    cfg, master, tts, script_rel = read_script(project)
    n = len(tts)
    weights = [len(norm_chars(t)) for t in tts]
    lines_dir = project / 'assets' / 'audio' / 'lines'
    out_dir = project / 'assets' / 'audio'
    if keep_timing:
        held = [f.name for f in (out_dir / 'vo.wav', out_dir / 'vo_timings.json', out_dir / 'vo.srt') if f.is_file()]
        if held and not force:
            raise VoiceoverError(f'{out_dir} 里已经有 {"、".join(held)}。--keep-timing 会重写它们，怕覆盖掉已确认的版本，没有动。确认要覆盖请加 --force')
    elif lines_dir_files(lines_dir) and not force:
        raise VoiceoverError(f'{lines_dir} 里已经有文件。怕覆盖掉你已经切好或录好的逐句录音，没有动。确认要覆盖请加 --force')
    asr = None
    if asr_path:
        asr = load_asr(asr_path)
        if asr['timestamps'] == 'none':
            raise VoiceoverError('这个识别结果没有时间（timestamps 是 none），只能用来看内容/当初稿，不能用来对齐。请换带时间戳的识别工具（见 ' + GUIDE + ' 第三节）')
    tmp_root = vo._om_cfg('tmp_root')
    with tempfile.TemporaryDirectory(prefix='kv-align-', dir=tmp_root if tmp_root and Path(tmp_root).is_dir() else None) as td:
        tmp = Path(td)
        y = load_audio(audio, tmp)
        db = frame_db(y)
        thr = speech_threshold(db)
        i0, i1 = speech_bounds(db, thr)
        s0, s1, dur = i0 * HOP, i1 * HOP, len(y) / SR
        pauses: list[tuple[float, float]] = []      # n-1 个切点：(停顿起, 停顿止)
        if asr is None:
            cands = [(i * HOP, j * HOP) for i, j in silent_runs(db, thr) if i > i0 and j < i1 and (j - i) * HOP >= MIN_PAUSE]
            idx = choose_cuts(cands, weights, s0, s1)
            if idx is None:
                raise VoiceoverError(f'对不上：稿子 {n} 行，需要 {n - 1} 个停顿，但录音里只找到 {len(cands)} 个明显的停顿'
                                     f'（≥{MIN_PAUSE} 秒的静音）。没有写任何文件。可以先用识别工具拿到带时间的文字，再 align --asr（见 {GUIDE} 第三节）')
            pauses = [cands[i] for i in idx]
        else:
            est, ratios, total = align_asr(tts, asr)
            for i in range(n - 1):
                pauses.append(snap_boundary(db, thr, est[i][1], est[i + 1][0]))
            for i in range(1, len(pauses)):
                if pauses[i][0] < pauses[i - 1][1] + 0.02:
                    raise VoiceoverError(f'对不上：第 {i + 1}、{i + 2} 行的切点前后颠倒，识别时间不可靠。没有写任何文件')
            print(f'识别文字与配音稿匹配 {total:.0%}（低于 100% 的行：' +
                  ('、'.join(f'第 {i} 行 {r:.0%}' for i, r in enumerate(ratios, 1) if r < 1) or '无') + '）')
        # 每行说话部分 [a,b] 与实际切出的范围（带余量）
        speech, cut = [], []
        for i in range(n):
            a = s0 if i == 0 else pauses[i - 1][1]
            b = s1 if i == n - 1 else pauses[i][0]
            speech.append((a, b))
            lo = max(a - MARGIN, 0.0) if i == 0 else max(a - MARGIN, (pauses[i - 1][0] + pauses[i - 1][1]) / 2)
            hi = min(b + MARGIN, dur) if i == n - 1 else min(b + MARGIN, (pauses[i][0] + pauses[i][1]) / 2)
            cut.append((lo, hi))
        if asr is None:
            why = check_rates(speech, weights)
            if why:
                raise VoiceoverError(f'对不上：{why}。可能是两行之间几乎没有停顿，或稿子行数和录音不一致。没有写任何文件。'
                                     f'可以用识别工具拿带时间的文字，再 align --asr（见 {GUIDE} 第三节）')
        print(f'录音 {dur:.2f} 秒，说话从 {s0:.2f} 到 {s1:.2f} 秒（静音门限 {thr:.0f} dB），稿子 {n} 行，方式：' + ('按停顿切' if asr is None else '识别结果对齐'))
        print(f'{"行":>3} {"起":>8} {"止":>8} {"时长":>6} {"秒/字":>6}  稿子')
        for i, ((a, b), w) in enumerate(zip(speech, weights), 1):
            print(f'{i:>3} {a:8.2f} {b:8.2f} {b - a:6.2f} {(b - a) / max(w, 1):6.2f}  {tts[i - 1][:24]}')
        if keep_timing:
            return write_keep_timing(project, audio, cfg, master, tts, script_rel, speech, dur)
        pad = float(cfg.get('trim_pad_s', 0.05)) if cfg else 0.05
        gaps = {str(i + 1): round(max(speech[i + 1][0] - speech[i][1] - 2 * pad, 0.0), 3) for i in range(n - 1)}
        # 都检查通过了，开始写文件：先写临时目录，再换进去
        stage = tmp / 'lines'
        stage.mkdir()
        for i, (lo, hi) in enumerate(cut, 1):
            seg = y[int(round(lo * SR)):int(round(hi * SR))]
            wavfile.write(stage / f'{i:03d}.wav', SR, (np.clip(seg, -1, 1) * 32767).astype(np.int16))
        lines_dir.mkdir(parents=True, exist_ok=True)
        for f in lines_dir_files(lines_dir):
            if f.stem.isdigit():
                f.unlink()
        for f in sorted(stage.iterdir()):
            shutil.move(str(f), lines_dir / f.name)
    print(f'已写 {n} 句 → {lines_dir}')
    cfg_path = project / 'script' / 'voice.json'
    do_render = render
    if cfg is None:
        new = {'schema': vo.SCHEMA, 'engine': 'import', 'script': script_rel,
               'voice': {'mode': 'default'}, 'gap_s': 0.35, 'gaps': gaps}
        if (project / 'script' / 'subs.txt').is_file():
            new['subs'] = 'script/subs.txt'
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(cfg_path, json.dumps(new, ensure_ascii=False, indent=1) + '\n')
        print('已新建 script/voice.json（import 引擎；每句之间的停顿按原录音写进了 gaps）')
    elif vo.engine_name(cfg) != 'import':
        if force:
            cfg['engine'] = 'import'
            write_atomic(cfg_path, json.dumps(cfg, ensure_ascii=False, indent=1) + '\n')
            print(f'voice.json 的 engine 原来是 {vo.engine_name(cfg)!r}，已按 --force 改成 import')
        else:
            do_render = False
            print(f'提示：voice.json 的 engine 是 {vo.engine_name(cfg)!r}，没有改（render 会去合成声音，不是用刚切好的录音）。'
                  '要用这些录音出 vo.wav：加 --force 改成 import，或手动把 engine 改成 import 再 render')
    if cfg is not None and keep_gaps and do_render:
        raw = json.loads(cfg_path.read_text(encoding='utf-8-sig'))
        raw['gaps'] = gaps
        write_atomic(cfg_path, json.dumps(raw, ensure_ascii=False, indent=1) + '\n')
        print('已把原录音的句间停顿写进 voice.json 的 gaps')
    elif cfg is not None and do_render:
        print(f'提示：voice.json 的句间停顿保持原设置（gap_s={cfg.get("gap_s", 0.35)}），vo.wav 的节奏会和原录音略有不同；'
              '要保持原录音的节奏，加 --keep-gaps')
    out = {'speech': speech, 'cut': cut, 'gaps': gaps}
    if do_render:
        print(f'提示：vo.wav 从第一句开头算起，原录音开头的 {s0:.2f} 秒静音已去掉；上面“起/止”是原录音里的时间。')
        out['summary'] = vo.render(project)
    return out


def subtitle_lines(project: Path, cfg: dict | None, master: list[str]) -> list[str]:
    """上屏字幕稿：voice.json 的 subs → script/subs.txt → 母稿。行数对不上就报错。"""
    if cfg and cfg.get('subs'):
        subs = vo.read_lines(vo.resolve(project, cfg['subs']))
    elif (project / 'script' / 'subs.txt').is_file():
        subs = vo.read_lines(project / 'script' / 'subs.txt')
    else:
        subs = list(master)
    if len(subs) != len(master):
        raise VoiceoverError(f'字幕稿 {len(subs)} 行，母稿 {len(master)} 行，必须逐行对应')
    return subs


def write_keep_timing(project: Path, audio: Path, cfg: dict | None, master: list[str], tts: list[str], script_rel: str,
                      speech: list[tuple[float, float]], dur: float) -> dict:
    """--keep-timing：不切 lines、不动 voice.json、不裁头不改停顿。
    vo.wav = 原录音转 48k 单声道的整条副本（时间轴和原录音完全一致），vo_timings.json/vo.srt 用原录音时间。
    这样下游（subs、episode_tracks、阶段 5 铺 vo.wav）都不用改。"""
    out_dir = project / 'assets' / 'audio'
    out_dir.mkdir(parents=True, exist_ok=True)
    subs = subtitle_lines(project, cfg, master)
    tmp_wav = out_dir / 'vo.tmp.wav'
    vo.to_48k_mono(audio, tmp_wav)
    os.replace(tmp_wav, out_dir / 'vo.wav')
    timings = [{'line': i + 1, 'start': round(a, 3), 'end': round(b, 3), 'master': master[i], 'spoken': tts[i], 'subtitle': subs[i]}
               for i, (a, b) in enumerate(speech)]
    summary = {'schema': 'adu-vo-timings/1', 'sampleRate': SR, 'duration': round(dur, 3), 'keepTiming': True,
               'voice': {}, 'lines': timings}
    write_atomic(out_dir / 'vo.srt', '\n'.join(
        f'{c["line"]}\n{srt_time(c["start"])} --> {srt_time(c["end"])}\n{vo._srt_text(c["subtitle"], cfg or {})}\n' for c in timings))
    write_atomic(out_dir / 'vo_timings.json', json.dumps(summary, ensure_ascii=False, indent=1))
    print(f'已按原录音时间写 vo_timings.json、vo.srt，并把整条原录音转成同时间轴的 vo.wav（{dur:.2f} 秒）→ {out_dir}')
    print('提示：没有切 lines/、没改 voice.json；之后不要再跑 voice render（它会按拼接规则重写 vo.wav 和时间）。')
    return {'speech': speech, 'keep_timing': True}


# ---------------------------------------------------------------- 多段原声：每段视频/音频里找各句的片段内时间（不裁剪、不改停顿）
ISLAND_GAP = 0.25      # 静音短于这个，算同一段连续声音（用来区分段首段尾的杂音和台词）
CLIP_SCHEMA = 'kv-clip-timings/1'
DROP_MAX_S = 0.9       # 只有短于这个时长的声音块才可能被当作“嗯？”“喝水声”丢掉；更长的当作台词（口播里慢速、断开的整句不会被误丢）
DROP_PENALTY = 0.15    # 丢掉一个头/尾的杂音块的代价：没必要就别丢


def sound_runs(db: np.ndarray, thr: float, min_gap: float) -> list[tuple[float, float]]:
    """有声部分 [(起, 止)] 秒；中间短于 min_gap 的静音并进去。"""
    loud = db >= thr
    runs, i, n = [], 0, len(db)
    while i < n:
        if loud[i]:
            j = i
            while j < n and loud[j]:
                j += 1
            runs.append([i * HOP, j * HOP])
            i = j
        else:
            i += 1
    merged: list[list[float]] = []
    for a, b in runs:
        if merged and a - merged[-1][1] < min_gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def clip_lines_by_pauses(y: np.ndarray, weights: list[int], ref_rate: float | None) -> tuple[list[tuple[float, float]], float, str | None]:
    """一段原声 → 各句 (起, 止)（段内秒，说话边缘，不加余量）。容忍段首段尾的非台词声音：
    把有声部分分成“块”，试着丢掉头 0–2 块、尾 0–2 块，选“每段时长 ∝ 字数”最合理的。返回 (各句时间, 静音门限, 失败原因)。"""
    db = frame_db(y)
    thr = speech_threshold(db)
    islands = sound_runs(db, thr, ISLAND_GAP)
    if not islands:
        return [], thr, '这段里没检测到声音（全是静音？）'
    n, k = len(weights), len(islands)
    best, best_cost, first_why = None, 1e18, None
    def droppable(seq):
        c = 0
        for a_, b_ in seq[:2]:
            if b_ - a_ > DROP_MAX_S:
                break
            c += 1
        return c
    max_lead, max_trail = droppable(islands), droppable([(a_, b_) for a_, b_ in reversed(islands)])
    for lead in range(0, min(max_lead, k - 1) + 1):
        for trail in range(0, min(max_trail, k - 1 - lead) + 1):
            s0, s1 = islands[lead][0], islands[k - 1 - trail][1]
            drop = DROP_PENALTY * (lead + trail)
            if n == 1:
                rate = ref_rate or 0.25
                cost = RATE_W * float(np.log((s1 - s0) / (max(weights[0], 1) * rate))) ** 2 + drop
                speech = [(s0, s1)]
                why = None
            else:
                cands = [(i * HOP, j * HOP) for i, j in silent_runs(db, thr)
                         if i * HOP > s0 and j * HOP < s1 and (j - i) * HOP >= MIN_PAUSE]
                r = choose_cuts_cost(cands, weights, s0, s1)
                if r is None:
                    if first_why is None:
                        first_why = f'这段有 {n} 行，需要 {n - 1} 个停顿，但只找到 {len(cands)} 个明显的停顿（≥{MIN_PAUSE} 秒的静音）'
                    continue
                idx, _ = r
                bounds = [s0] + [x for i in idx for x in (cands[i][0], cands[i][1])] + [s1]
                speech = [(bounds[2 * q], bounds[2 * q + 1]) for q in range(n)]
                why = check_rates(speech, weights)
                rts = [(e - st) / max(w, 1) for (st, e), w in zip(speech, weights)]    # 只比语速一致性，不含停顿奖励
                med = float(np.median(rts))
                cost = sum(RATE_W * float(np.log(r_ / med)) ** 2 for r_ in rts) + drop
            if why:
                if first_why is None:
                    first_why = why
                continue
            if cost < best_cost:
                best, best_cost = speech, cost
    if best is None:
        return [], thr, first_why or '对不上'
    return best, thr, None


def clip_lines_by_asr(y: np.ndarray, tts: list[str], asr: dict) -> tuple[list[tuple[float, float]], float, str | None]:
    """识别结果给出各句大致时间，再吸附到最近的声音起止。"""
    db = frame_db(y)
    thr = speech_threshold(db)
    try:
        est, ratios, total = align_asr(tts, asr)
    except VoiceoverError as exc:
        return [], thr, str(exc)
    fine = sound_runs(db, thr, 0.08)
    out, prev_end = [], 0.0
    for a, b in est:
        a2, b2 = a, b
        for ra, rb in fine:
            if ra - 0.3 <= a <= rb + 0.05:
                a2 = ra if abs(ra - a) <= 0.4 else a
                break
        for ra, rb in reversed(fine):
            if ra - 0.05 <= b <= rb + 0.3:
                b2 = rb if abs(rb - b) <= 0.4 else b
                break
        a2 = max(a2, prev_end)
        if b2 <= a2:
            return [], thr, '识别时间前后颠倒，不可靠'
        out.append((a2, b2))
        prev_end = b2
    return out, thr, None


def parse_line_range(text: str, n: int) -> tuple[int, int]:
    m = re.fullmatch(r'\s*(\d+)\s*(?:[-~–]\s*(\d+))?\s*', text)
    if not m:
        raise VoiceoverError(f'行范围要写成 1-2 或 3，现在是 {text!r}')
    a = int(m.group(1)); b = int(m.group(2) or a)
    if not 1 <= a <= b <= n:
        raise VoiceoverError(f'行范围 {text} 超出稿子（共 {n} 行）')
    return a, b


def split_spec(text: str, what: str) -> tuple[str, str]:
    if '=' not in text:
        raise VoiceoverError(f'{what} 要写成 <文件>=<内容>，现在是 {text!r}')
    left, right = text.rsplit('=', 1)
    return left, right


def clips(project: Path, clip_specs: list[str], asr_specs: list[str] | None = None) -> dict:
    """voice.sh clips：每段视频/音频里找各句在“该片段原始时间”里的起止，写 assets/audio/clip_timings.json。"""
    project = project.resolve()
    cfg, master, tts, _ = read_script(project)
    subs = subtitle_lines(project, cfg, master)
    n = len(tts)
    if not clip_specs:
        raise VoiceoverError('至少要给一个 --clip <视频或音频>=<行范围>，例如 --clip assets/video/talk1.mp4=1-2')

    def resolve_file(text: str) -> Path:
        p = Path(text)
        if not p.is_absolute():
            p = project / p if (project / p).exists() else Path.cwd() / p
        if not p.is_file():
            raise VoiceoverError(f'找不到片段文件：{text}')
        return p.resolve()

    asr_map = {}
    for sp in asr_specs or []:
        f, j = split_spec(sp, '--asr')
        asr = load_asr(Path(j))
        if asr['timestamps'] == 'none':
            raise VoiceoverError(f'{j} 的 timestamps 是 none，不能用来对齐')
        asr_map[resolve_file(f)] = asr
    items, used = [], set()
    for sp in clip_specs:
        f, rng = split_spec(sp, '--clip')
        path = resolve_file(f)
        a, b = parse_line_range(rng, n)
        if used & set(range(a, b + 1)):
            raise VoiceoverError(f'--clip 的行范围有重叠：{sp}')
        used |= set(range(a, b + 1))
        items.append((path, a, b))
    unknown = [str(k) for k in asr_map if k not in {p for p, _, _ in items}]
    if unknown:
        raise VoiceoverError('--asr 指的片段没出现在 --clip 里：' + '、'.join(unknown))
    tmp_root = vo._om_cfg('tmp_root')
    results: dict[int, list[tuple[float, float]]] = {}
    fails, durs = [], {}
    with tempfile.TemporaryDirectory(prefix='kv-clips-', dir=tmp_root if tmp_root and Path(tmp_root).is_dir() else None) as td:
        ys = {}
        for i, (path, a, b) in enumerate(items):
            try:
                (Path(td) / f'c{i}').mkdir()
                ys[i] = load_audio(path, Path(td) / f'c{i}')
            except (VoiceoverError, OSError, ValueError) as exc:
                fails.append(f'{path.name}：{exc}')
        order = sorted(ys, key=lambda i: (items[i][0] in asr_map, -(items[i][2] - items[i][1])))
        rates = []
        for i in order:
            path, a, b = items[i]
            y = ys[i]; durs[i] = len(y) / SR
            tt = tts[a - 1:b]
            if path in asr_map:
                sp_, thr, why = clip_lines_by_asr(y, tt, asr_map[path])
            else:
                ref = float(np.median(rates)) if rates else None
                sp_, thr, why = clip_lines_by_pauses(y, [len(norm_chars(t)) for t in tt], ref)
            if why:
                fails.append(f'{path.name}（第 {a}–{b} 行）：{why}')
                continue
            results[i] = sp_
            if b > a:
                rates.append(sum(e - s for s, e in sp_) / max(sum(len(norm_chars(t)) for t in tt), 1))
    if fails:
        raise VoiceoverError('对不上：\n  ' + '\n  '.join(fails) + '\n没有写任何文件。可以用识别工具拿带时间的文字，再 clips --asr <片段文件>=<识别结果.json>（见 ' + GUIDE + ' 第三节）')
    clip_out = []
    for i, (path, a, b) in enumerate(items):
        try:
            rel = path.relative_to(project).as_posix()
        except ValueError:
            rel = str(path)
        clip_out.append({'file': rel, 'duration': round(durs[i], 3),
                         'lines': [{'line': a + q, 'start': round(s, 3), 'end': round(e, 3), 'subtitle': subs[a + q - 1]}
                                   for q, (s, e) in enumerate(results[i])]})
        print(f'{path.name}（第 {a}–{b} 行，整段 {durs[i]:.2f} 秒）')
        print(f'{"行":>3} {"起":>8} {"止":>8} {"时长":>6}  稿子')
        for q, (s, e) in enumerate(results[i]):
            print(f'{a + q:>3} {s:8.2f} {e:8.2f} {e - s:6.2f}  {tts[a + q - 1][:24]}')
    missing = sorted(set(range(1, n + 1)) - used)
    if missing:
        print(f'提醒：第 {missing} 行没有分到任何片段，clip_timings.json 里不会有它们。')
    out = project / 'assets' / 'audio' / 'clip_timings.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(out, json.dumps({'schema': CLIP_SCHEMA, 'clips': clip_out}, ensure_ascii=False, indent=1) + '\n')
    print(f'已写 {out}（时间都是片段内的秒数；没裁剪、没改停顿、没生成 vo.wav）')
    return {'clips': clip_out}


# ---------------------------------------------------------------- 识别引擎
def asr_dir() -> Path:
    return KV_ROOT / 'local' / ASR_DIR_NAME


def installed_asr() -> list[tuple[str, str, str]]:
    out = []
    for f in sorted(asr_dir().glob('*/engine.json')):
        try:
            spec = json.loads(f.read_text(encoding='utf-8-sig'))
            out.append((f.parent.name, str(spec.get('timestamps', '?')), str(spec.get('note', ''))))
        except ValueError:
            out.append((f.parent.name, '?', '（engine.json 读不出来）'))
    return out


def load_asr_engine(name: str) -> dict:
    if not name or any(c in name for c in '/\\') or name in ('.', '..'):
        raise VoiceoverError(f'识别引擎名不合法：{name!r}')
    d = asr_dir() / name
    f = d / 'engine.json'
    if not f.is_file():
        have = '、'.join(n for n, _, _ in installed_asr()) or '没有'
        raise VoiceoverError(f'没有接入识别引擎 {name!r}（找不到 local/{ASR_DIR_NAME}/{name}/engine.json；已接入：{have}）。接入方法见 {GUIDE} 第三节')
    try:
        spec = json.loads(f.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        raise VoiceoverError(f'{f.name} 不是合法 JSON：{exc}（见 {GUIDE} 第三节）') from exc
    cmd = spec.get('command')
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
        raise VoiceoverError(f'{name} 的 engine.json 里 command 必须是非空的字符串列表，如 ["python3", "{{dir}}/run.py"]（见 {GUIDE} 第三节）')
    if spec.get('timestamps') not in ASR_KINDS:
        raise VoiceoverError(f'{name} 的 engine.json 里 timestamps 必须是 {"/".join(ASR_KINDS)}（见 {GUIDE} 第三节）')
    return {'command': [c.replace('{dir}', str(d)) for c in cmd], 'timestamps': spec['timestamps'], 'note': spec.get('note', '')}


def segments_to_srt(segments: list[dict]) -> str:
    return '\n'.join(f'{i}\n{srt_time(s["start"])} --> {srt_time(s["end"])}\n{s["text"].strip()}\n'
                     for i, s in enumerate((s for s in segments if s.get('text', '').strip()), 1))


def transcribe(src: Path, engine: str, out: Path | None = None, lang: str | None = None) -> Path:
    spec = load_asr_engine(engine)
    src = src.resolve()
    if not src.is_file():
        raise VoiceoverError(f'找不到要识别的文件：{src}')
    out = (out if out else src.with_name(f'{src.stem}.{engine}.asr.json'))
    out = out if out.is_absolute() else Path.cwd() / out
    if out.suffix.lower() != '.json':
        raise VoiceoverError(f'--out 要写成 .json 文件：{out}')
    tmp_root = vo._om_cfg('tmp_root')
    ffmpeg = vo._om_cfg('ffmpeg')
    if not ffmpeg:
        raise VoiceoverError('没找到 ffmpeg（local/config.json 的 ffmpeg），转 16k 单声道要用它')
    with tempfile.TemporaryDirectory(prefix='kv-asr-', dir=tmp_root if tmp_root and Path(tmp_root).is_dir() else None) as td:
        wav, res = Path(td) / 'in.wav', Path(td) / 'out.json'
        try:
            subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(src), '-vn', '-ac', '1', '-ar', '16000',
                            '-c:a', 'pcm_s16le', str(wav)], check=True, capture_output=True)
        except (subprocess.CalledProcessError, OSError) as exc:
            d = exc.stderr.decode('utf-8', 'replace')[-300:] if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
            raise VoiceoverError(f'转换音频失败（{src.name}）：{d}') from exc
        env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8', KV_ASR_LANG=lang or '')
        try:
            proc = subprocess.run([*spec['command'], str(wav), str(res)], env=env, capture_output=True, text=True,
                                  encoding='utf-8', errors='replace')
        except OSError as exc:
            raise VoiceoverError(f'识别引擎 {engine} 启动失败：{exc}') from exc
        if proc.returncode != 0 or not res.is_file():
            raise VoiceoverError(f'识别引擎 {engine} 没成功（退出码 {proc.returncode}）：' + (proc.stdout + proc.stderr)[-500:])
        try:
            data = json.loads(res.read_text(encoding='utf-8-sig'))
        except ValueError as exc:
            raise VoiceoverError(f'识别引擎 {engine} 写出的不是合法 JSON：{exc}。格式要求见 {GUIDE} 第三节') from exc
    if isinstance(data, dict):     # 引擎没写的顶层字段，用 engine.json 里的补上
        data.setdefault('schema', ASR_SCHEMA); data.setdefault('engine', engine)
        data.setdefault('timestamps', spec['timestamps']); data.setdefault('language', lang or '')
    probe = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    try:
        json.dump(data, probe, ensure_ascii=False); probe.close()
        data = load_asr(Path(probe.name))     # 同一套检查
    except VoiceoverError as exc:
        raise VoiceoverError(f'识别引擎 {engine} 的输出格式不对：{exc}') from exc
    finally:
        probe.close(); Path(probe.name).unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(out, json.dumps(data, ensure_ascii=False, indent=1) + '\n')
    base = out.with_suffix('')
    write_atomic(base.with_suffix('.txt'), '\n'.join(s['text'].strip() for s in data['segments'] if s['text'].strip()) + '\n')
    files = [out, base.with_suffix('.txt')]
    if data['timestamps'] != 'none':
        write_atomic(base.with_suffix('.srt'), segments_to_srt(data['segments']))
        files.append(base.with_suffix('.srt'))
    chars = sum(len(norm_chars(s['text'])) for s in data['segments'])
    print(f'识别完成：{len(data["segments"])} 段，{chars} 字，时间类型 {data["timestamps"]} → ' + '、'.join(str(f) for f in files))
    if data['timestamps'] == 'none':
        print('提示：这个结果没有时间，只能用来看内容/当初稿，不能用来对齐字幕时间。')
    return out
