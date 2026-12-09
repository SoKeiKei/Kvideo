#!/usr/bin/env python3
"""Voiceover pipeline: script lines -> VoxCPM2 speech -> one wav + per-line timings + SRT.

  python tools/voice/voiceover.py status                 is VoxCPM installed? (it lives outside the repo)
  python tools/voice/voiceover.py plan PROJECT           show the script that will be spoken, after character replacement; write it out
  python tools/voice/voiceover.py render PROJECT [--force] [--only N,M]   generate (only missing/changed lines), join, write wav + timings + SRT

PROJECT is an episode folder (absolute path) with script/voice.json (schema adu-voice/1); see tools/voice/README.md.
  python tools/voice/voiceover.py line PROJECT --text "..." [--seed-offset N] [--line N] --out FILE.wav   generate ONE line (does not touch vo.wav / timings / scripts)
  python tools/voice/voiceover.py subs PROJECT [--max 14]    split subtitles into short units -> subs_units.json/.js/.srt

Outputs: assets/audio/vo.wav, assets/audio/vo.srt, assets/audio/vo_timings.json; cache in build/voiceover/ (safe to clean).
Engines: voice.json "engine" (default voxcpm2-mlx); "import" reads per-line recordings from assets/audio/lines/001.wav...;
any other name is an external engine in local/voice_engines/<name>/engine.json (see docs/接入指引.md).
  python tools/voice/voiceover.py align PROJECT --audio WHOLE.wav [--asr RESULT.json] [--force] [--keep-gaps] [--keep-timing]   cut ONE whole recording into lines/001.wav... + render (see align.py)
  python tools/voice/voiceover.py clips PROJECT --clip VIDEO=1-2 [--clip ...] [--asr VIDEO=RESULT.json]   multi-clip video voice: per-line times inside each clip -> clip_timings.json (see align.py)
  python tools/voice/voiceover.py transcribe MEDIA --engine NAME [--out X.json] [--lang zh]   speech recognition via local/asr_engines/<NAME>/ (see align.py)
Environment: paths come from local/config.json (voxcpm_python, voxcpm_hf_home, ffmpeg); VOXCPM_PYTHON / VOXCPM_HF_HOME override.
Without VoxCPM, `plan` still writes build/voiceover/tts_lines.txt: paste it into any other TTS (e.g. MiniMax) instead.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import warnings

import numpy as np
from scipy.io import wavfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))   # tools/ -> kvconfig
from kvconfig import cfg as _om_cfg, ROOT as KV_ROOT  # noqa: E402
HELPER = HERE / 'voxcpm_render.py'
SCHEMA = 'adu-voice/1'
SR = 48000
CACHE_VERSION = 1   # bump by hand when the helper's generation parameters change or the model is upgraded
MODES = ('clone', 'design', 'default')
DEFAULT_ENGINE = 'voxcpm2-mlx'
GUIDE = 'docs/接入指引.md'


class VoiceoverError(Exception):
    pass


def find_voxcpm_python() -> str | None:
    candidates = [os.environ.get('VOXCPM_PYTHON'), _om_cfg('voxcpm_python')]
    return next((c for c in candidates if c and Path(c).is_file()), None)


def mlx_engine(python: str | None) -> str:
    """Separate MLX output from existing PyTorch clips in the cache."""
    version = 'unknown'
    if python:
        root = Path(os.path.abspath(os.path.expanduser(python))).parent.parent
        for site in [root / 'Lib' / 'site-packages', *root.glob('lib/python*/site-packages')]:
            packages = sorted(site.glob('mlx_audio-*.dist-info'))
            if packages:
                version = packages[-1].name[len('mlx_audio-'):-len('.dist-info')]
                break
    return f'mlx-voxcpm2-8bit:{version}:d52725898a067570'

def hf_home(python: str | None) -> Path | None:
    """Find the configured cache without resolving the venv Python symlink."""
    configured = os.environ.get('VOXCPM_HF_HOME') or _om_cfg('voxcpm_hf_home') or os.environ.get('HF_HOME')
    if configured:
        return Path(configured).expanduser()
    if not python or len(Path(python).parts) < 3:
        return None
    home = Path(os.path.abspath(os.path.expanduser(python))).parent.parent.parent / 'hf'
    return home if home.is_dir() else None

def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def read_lines(path: Path) -> list[str]:
    if not path.is_file():
        raise VoiceoverError(f'找不到稿子：{path}')
    lines = [l.strip() for l in path.read_text(encoding='utf-8-sig').splitlines() if l.strip()]
    if not lines:
        raise VoiceoverError(f'稿子是空的：{path}')
    return lines


def load_config(project: Path) -> dict:
    path = project / 'script' / 'voice.json'
    if not path.is_file():
        raise VoiceoverError(f'找不到 {path}（配音设置，见 tools/voice/README.md）')
    cfg = json.loads(path.read_text(encoding='utf-8-sig'))
    if cfg.get('schema') != SCHEMA:
        raise VoiceoverError(f'voice.json 的 schema 必须是 {SCHEMA}')
    voice = cfg.get('voice') or {}
    if voice.get('mode', 'default') not in MODES:
        raise VoiceoverError(f'voice.mode 只能是 {"/".join(MODES)}')
    if voice.get('mode') == 'clone' and not voice.get('ref_wav'):
        raise VoiceoverError('clone 模式要写 voice.ref_wav')
    if voice.get('mode') == 'design' and not voice.get('prompt'):
        raise VoiceoverError('design 模式要写 voice.prompt')
    for name, value in [('gap_s', cfg.get('gap_s', 0)), ('trim_pad_s', cfg.get('trim_pad_s', 0)), *((f'gaps.{k}', v) for k, v in (cfg.get('gaps') or {}).items())]:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise VoiceoverError(f'voice.json 的 {name} 必须是 ≥ 0 的数字（秒），现在是 {value!r}')
    return cfg


def apply_replacements(lines: list[str], cfg: dict) -> list[str]:
    """Global table first, then the per-line table (keys are 1-based line numbers of the voiced structure)."""
    out = []
    per_line = cfg.get('line_replace') or {}
    for i, line in enumerate(lines, 1):
        for old, new in (cfg.get('replace') or {}).items():
            line = line.replace(old, new)
        for old, new in (per_line.get(str(i)) or {}).items():
            line = line.replace(old, new)
        out.append(line)
    unknown = [k for k in per_line if not k.isdigit() or not 1 <= int(k) <= len(lines)]
    if unknown:
        raise VoiceoverError(f'line_replace 里的行号超出稿子范围：{", ".join(unknown)}')
    return out


def resolve(project: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else project / p


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def prepare_reference(project: Path, cfg: dict, tts_lines: list[str], work: Path) -> dict:
    """Resolve the voice block: trim the reference clip if asked, work out the reference text."""
    voice = dict(cfg.get('voice') or {'mode': 'default'})
    voice.setdefault('mode', 'default')
    if voice['mode'] != 'clone':
        return voice
    src = resolve(project, voice['ref_wav'])
    if not src.is_file():
        raise VoiceoverError(f'找不到参考音：{src}')
    ref = src
    if voice.get('ref_start') is not None or voice.get('ref_end') is not None:
        ref = work / f'ref_{file_hash(src)}_{voice.get("ref_start", 0)}_{voice.get("ref_end", "end")}.wav'
        if not ref.is_file():
            ffmpeg = _om_cfg('ffmpeg', required=True)
            tmp = ref.with_name(ref.stem + '.tmp.wav')
            cmd = [ffmpeg, '-y', '-loglevel', 'error', '-i', str(src), '-ss', str(voice.get('ref_start', 0))]
            if voice.get('ref_end') is not None:
                cmd += ['-to', str(voice['ref_end'])]
            try:
                subprocess.run([*cmd, '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', str(tmp)], check=True)
                os.replace(tmp, ref)
            except (subprocess.CalledProcessError, OSError) as exc:
                tmp.unlink(missing_ok=True)
                raise VoiceoverError(f'截取参考音失败：{exc}') from exc
    text = voice.get('ref_text')
    bad = [n for n in voice.get('ref_lines') or [] if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(tts_lines)]
    if bad:
        raise VoiceoverError(f'voice.ref_lines 的每个值必须是 1 到 {len(tts_lines)} 的整数（配音稿行号），非法值：{bad}')
    if not text and voice.get('ref_lines'):
        text = ''.join(tts_lines[n - 1] for n in voice['ref_lines'])
    if not text:
        raise VoiceoverError('clone 模式要写 voice.ref_text（参考音里实际说的字），或 voice.ref_lines（取自配音稿的行号）')
    voice.update(ref_wav=str(ref), ref_text=text, ref_id=file_hash(ref))
    return voice


def line_seed(seed0: int, text: str) -> int:
    """Per-line seed from the base seed and the spoken text, so inserting a line does not shift the others."""
    return int(hashlib.sha256(f'{seed0}\n{text}'.encode('utf-8')).hexdigest()[:8], 16) & 0x7FFFFFFF


def cache_key(text: str, voice: dict, cfg: dict, seed: int, engine: str = 'unknown') -> str:
    ident = {'text': text, 'seed': seed, 'cfg': cfg.get('cfg', 2.0), 'steps': cfg.get('steps', 10),
             'cache_version': CACHE_VERSION, 'voxcpm': engine,
             'mode': voice['mode'], 'ref': voice.get('ref_id'), 'ref_text': voice.get('ref_text'), 'prompt': voice.get('prompt')}
    return hashlib.sha256(json.dumps(ident, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:20]


def trim_silence(y: np.ndarray, sr: int, floor_db: float = -50.0, pad_s: float = 0.05) -> np.ndarray:
    loud = np.where(np.abs(y) > 10 ** (floor_db / 20))[0]
    if not len(loud):
        return y
    pad = int(pad_s * sr)
    return y[max(loud[0] - pad, 0): loud[-1] + pad + 1]


def strip_leading_blip(y: np.ndarray, sr: int, speech_db: float = -35.0, max_lead_s: float = 0.15, keep_s: float = 0.03) -> np.ndarray:
    """Cut a click/breath plus near-silence before the first real speech (TTS artefact) when the lead exceeds max_lead_s."""
    hop = int(sr * 0.01)
    n = len(y) // hop
    if n < 6:
        return y
    db = 20 * np.log10(np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(axis=1)) + 1e-9)
    loud = db > speech_db
    onset = next((i for i in range(n - 2) if loud[i] and loud[i + 1] and loud[i + 2]), None)
    if onset is None or onset * 0.01 <= max_lead_s:
        return y
    return y[max(onset * hop - int(keep_s * sr), 0):]


def squeeze_pauses(y: np.ndarray, sr: int, max_pause_s: float, floor_db: float = -40.0, after_s: float = 0.0) -> np.ndarray:
    """Shorten silent stretches inside one line to max_pause_s (cut from the middle, 10 ms fades); only after after_s."""
    hop = int(sr * 0.01)
    n = len(y) // hop
    if n < 3:
        return y
    db = 20 * np.log10(np.sqrt((y[:n * hop].reshape(n, hop) ** 2).mean(axis=1)) + 1e-9)
    quiet, keep, i, last = db < floor_db, [], 0, 0
    max_f, fade = max(int(max_pause_s / 0.01), 1), int(sr * 0.01)
    while i < n:
        if quiet[i] and i * hop >= after_s * sr:
            j = i
            while j < n and quiet[j]:
                j += 1
            if j - i > max_f and j < n and i > 0:
                cut_a, cut_b = (i + max_f // 2) * hop, (j - (max_f - max_f // 2)) * hop
                head, tail = y[last:cut_a].copy(), y[cut_b:j * hop].copy()
                head[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
                tail[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
                keep += [head, tail]
                last = j * hop
            i = j
        else:
            i += 1
    keep.append(y[last:])
    return np.concatenate(keep) if len(keep) > 1 else y


def srt_time(t: float) -> str:
    ms = round(t * 1000)
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


def run_helper(command: list[str], payload: dict, label: str) -> dict:
    """Run a generation helper `<command...> jobs.json results.json`; streams its `line ...` progress; returns results.json."""
    with tempfile.TemporaryDirectory(prefix='om-voxcpm-', dir=_om_cfg('tmp_root') if _om_cfg('tmp_root') and Path(_om_cfg('tmp_root')).is_dir() else None) as tmp:
        job_file, out = Path(tmp) / 'jobs.json', Path(tmp) / 'results.json'
        job_file.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        try:
            proc = subprocess.Popen([*command, str(job_file), str(out)], stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=env)
        except OSError as exc:
            raise VoiceoverError(f'{label} 启动失败：{exc}') from exc
        tail = []
        try:
            for line in proc.stdout:
                if line.startswith('line '):
                    print('  ' + line.strip(), flush=True)
                tail = (tail + [line])[-8:]
            code = proc.wait()
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            raise
        if code != 0 or not out.is_file():
            raise VoiceoverError(f'{label} 生成失败：' + ''.join(tail)[-500:])
        try:
            return json.loads(out.read_text(encoding='utf-8'))
        except ValueError as exc:
            raise VoiceoverError(f'{label} 写出的 results.json 不是合法 JSON：{exc}') from exc


def run_voxcpm(python: str, jobs: list[dict], spec: dict) -> dict:
    """Run voxcpm_render.py inside VoxCPM's Python; returns RESULTS.json."""
    home = hf_home(python)
    payload = {'hf_home': str(home) if home else None, 'offline': False, 'voice': spec['voice'],
               'cfg': spec.get('cfg', 2.0), 'steps': spec.get('steps', 10), 'jobs': jobs}
    result = run_helper([python, '-X', 'utf8', str(HELPER)], payload, 'VoxCPM')
    runtime = result.get('voxcpm') or {}
    if runtime.get('device'):
        print(f"  VoxCPM device: {runtime['device']}", flush=True)
    return result


# ---------------------------------------------------------------- 引擎：内置 / import / 外部
def engine_name(cfg: dict) -> str:
    return str(cfg.get('engine') or DEFAULT_ENGINE)


def engines_dir() -> Path:
    return KV_ROOT / 'local' / 'voice_engines'


def installed_engines() -> list[tuple[str, str]]:
    out = []
    for f in sorted(engines_dir().glob('*/engine.json')):
        try:
            note = json.loads(f.read_text(encoding='utf-8-sig')).get('note', '')
        except ValueError:
            note = '（engine.json 读不出来）'
        out.append((f.parent.name, note))
    return out


def load_external(name: str) -> dict:
    """local/voice_engines/<name>/engine.json -> {'command': [...], 'note', 'sig'}; {dir} in command = the engine folder."""
    if not name or any(c in name for c in '/\\') or name in ('.', '..'):
        raise VoiceoverError(f'引擎名不合法：{name!r}')
    d = engines_dir() / name
    f = d / 'engine.json'
    if not f.is_file():
        raise VoiceoverError(f'没有接入配音引擎 {name!r}（找不到 local/voice_engines/{name}/engine.json）。接入方法见 {GUIDE}')
    try:
        spec = json.loads(f.read_text(encoding='utf-8-sig'))
    except ValueError as exc:
        raise VoiceoverError(f'{f} 不是合法 JSON：{exc}') from exc
    cmd = spec.get('command')
    if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
        raise VoiceoverError(f'{f} 的 command 必须是非空的字符串列表，如 ["python3", "{{dir}}/run.py"]（见 {GUIDE}）')
    return {'command': [c.replace('{dir}', str(d)) for c in cmd], 'note': spec.get('note', ''),
            'sig': hashlib.sha256(f.read_bytes()).hexdigest()[:8]}


def to_48k_mono(src: Path, dst: Path) -> None:
    """Any ffmpeg-readable audio -> 48 kHz mono 16-bit wav (atomic)."""
    ffmpeg = _om_cfg('ffmpeg')
    if not ffmpeg:
        raise VoiceoverError('没找到 ffmpeg（local/config.json 的 ffmpeg），转采样率要用它')
    tmp = dst.with_name(dst.stem + '.tmp.wav')
    try:
        subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(src), '-ac', '1', '-ar', str(SR),
                        '-c:a', 'pcm_s16le', str(tmp)], check=True, capture_output=True)
        os.replace(tmp, dst)
    except (subprocess.CalledProcessError, OSError) as exc:
        tmp.unlink(missing_ok=True)
        detail = exc.stderr.decode('utf-8', 'replace')[-300:] if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
        raise VoiceoverError(f'转换音频失败（{src.name}）：{detail}') from exc


def external_runner(name: str):
    """(renderer, signature). The renderer has the same shape as run_voxcpm's: (jobs, spec) -> results."""
    ext = load_external(name)
    return (lambda jobs, spec: run_helper(ext['command'], {'voice': spec['voice'], 'cfg': spec.get('cfg', 2.0),
                                                           'steps': spec.get('steps', 10), 'jobs': jobs}, f'引擎 {name}'), ext['sig'])


def version_file(work: Path, name: str) -> Path:
    return work / f'engine_{name}.version'


def external_engine_id(work: Path, name: str, sig: str) -> str:
    vf = version_file(work, name)
    return f'ext:{name}:{sig}:{vf.read_text(encoding="utf-8").strip() if vf.is_file() else "unknown"}'


def import_lines(project: Path, count: int, work: Path) -> list[Path]:
    """assets/audio/lines/001.wav ... -> 48k mono wavs in build/voiceover/import/, one per script line."""
    src_dir = project / 'assets' / 'audio' / 'lines'
    found: dict[int, list[Path]] = {}
    if src_dir.is_dir():
        for f in sorted(src_dir.iterdir()):
            if f.is_file() and f.stem.isdigit() and not f.name.startswith('.'):
                found.setdefault(int(f.stem), []).append(f)
    dup = [n for n, fs in found.items() if len(fs) > 1]
    if dup:
        raise VoiceoverError('这几行有不止一个录音文件：' + '；'.join(f'第 {n} 行（{"、".join(f.name for f in found[n])}）' for n in sorted(dup)))
    missing = [n for n in range(1, count + 1) if n not in found]
    if missing:
        raise VoiceoverError(f'缺第 {"、".join(map(str, missing))} 行录音：请把逐句录音放到 {src_dir}，文件名 001.wav、002.wav…（行号对应配音稿，共 {count} 行）。见 {GUIDE}')
    extra = sorted(n for n in found if n > count or n < 1)
    if extra:
        raise VoiceoverError(f'录音比配音稿多：配音稿 {count} 行，但 {src_dir} 里有第 {"、".join(map(str, extra))} 行的文件')
    out_dir = work / 'import'
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for n in range(1, count + 1):
        dst = out_dir / f'{n:03d}.wav'
        to_48k_mono(found[n][0], dst)
        paths.append(dst)
    return paths


def plan(project: Path) -> tuple[dict, list[str], list[str]]:
    cfg = load_config(project)
    master = read_lines(resolve(project, cfg.get('script', 'script/vo_yue.txt')))
    tts = apply_replacements(master, cfg)
    work = project / 'build' / 'voiceover'
    work.mkdir(parents=True, exist_ok=True)
    write_atomic(work / 'tts_lines.txt', '\n'.join(tts) + '\n')
    return cfg, master, tts


def process_line(y: np.ndarray, sr: int, cfg: dict, line_no: int | None = None) -> np.ndarray:
    """Head/tail handling of one generated clip; `render` and `line` share it so a single redone line is cut the same way."""
    y = trim_silence(y, sr, float(cfg.get('trim_db', -50.0)), float(cfg.get('trim_pad_s', 0.05)))
    y = strip_leading_blip(y, sr)
    inner = (cfg.get('inner_pause') or {}).get(str(line_no), {}) if line_no else {}
    max_pause = inner.get('max_s', cfg.get('max_inner_pause_s'))
    if max_pause is not None:
        y = squeeze_pauses(y, sr, float(max_pause), float(cfg.get('pause_floor_db', -40.0)), float(inner.get('after_s', 0.0)))
    return y


def render(project: Path, *, force: bool = False, only: set[int] | None = None, renderer=None) -> dict:
    cfg, master, tts = plan(project)
    if only is not None and (bad := sorted(n for n in only if not 1 <= n <= len(tts))):
        raise VoiceoverError(f'--only 的行号必须在 1 到 {len(tts)} 之间，非法值：{bad}')
    subs_path = resolve(project, cfg['subs']) if cfg.get('subs') else None
    subs = read_lines(subs_path) if subs_path else master
    if len(subs) != len(master):
        raise VoiceoverError(f'字幕稿 {len(subs)} 行，母稿 {len(master)} 行，必须逐行对应')
    work = project / 'build' / 'voiceover'
    lines_dir = work / 'lines'
    lines_dir.mkdir(parents=True, exist_ok=True)
    eng = engine_name(cfg)
    ext_sig = None
    if eng == 'import':
        voice = {'mode': 'import'}
        paths = import_lines(project, len(tts), work)
        print(f'导入 {len(paths)} 句录音（assets/audio/lines/）')
        return assemble(project, cfg, master, tts, subs, voice, paths, eng)
    voice = prepare_reference(project, cfg, tts, work)
    seed0 = int(cfg.get('seed', 42))
    seeds = [line_seed(seed0, t) for t in tts]
    if eng == DEFAULT_ENGINE:
        engine = mlx_engine(find_voxcpm_python())
    else:
        ext_run, ext_sig = external_runner(eng)
        engine = external_engine_id(work, eng, ext_sig)
    keys = [cache_key(t, voice, cfg, seed, engine) for t, seed in zip(tts, seeds)]
    mlx_paths = [lines_dir / f'{key}.wav' for key in keys]
    # Existing PyTorch clips remain valid when their text and voice are unchanged.
    legacy_paths = [lines_dir / (cache_key(t, voice, cfg, seed, '2.0.3') + '.wav')
                    for t, seed in zip(tts, seeds)]
    paths = [new if new.is_file() or not old.is_file() or eng != DEFAULT_ENGINE else old
             for new, old in zip(mlx_paths, legacy_paths)]
    todo = [i for i in range(len(tts))
            if (only is not None and i + 1 in only) or (only is None and (force or not paths[i].is_file()))]
    for i in todo:
        paths[i] = mlx_paths[i]
    if todo:
        if renderer is None and eng != DEFAULT_ENGINE:
            renderer = ext_run
        elif renderer is None:
            python = find_voxcpm_python()
            if not python:
                raise VoiceoverError('没找到 VoxCPM（设 VOXCPM_PYTHON）。'
                                     '先用 plan 生成 build/voiceover/tts_lines.txt，交给其他配音工具。')
            renderer = lambda jobs, spec: run_voxcpm(python, jobs, spec)
        print(f'生成 {len(todo)}/{len(tts)} 句（其余用缓存）')
        # external engines write anywhere/any format to a raw file; it is converted to 48k mono at the cache path afterwards
        outs = {i: (paths[i] if eng == DEFAULT_ENGINE else paths[i].with_name(paths[i].stem + '.raw.wav')) for i in todo}
        jobs = [{'id': i, 'text': tts[i], 'seed': seeds[i], 'out': str(outs[i])} for i in todo]
        try:
            result = renderer(jobs, {'voice': voice, 'cfg': cfg.get('cfg', 2.0), 'steps': cfg.get('steps', 10)})
            res = result.get('results') or {}
            failed = [(i + 1, res.get(str(i), {}).get('error', 'no result')) for i in todo if not res.get(str(i), {}).get('ok')]
            if eng == DEFAULT_ENGINE and failed:
                raise VoiceoverError('这几句没生成成功：' + '；'.join(f'第 {n} 行 {e}' for n, e in failed))
            if eng != DEFAULT_ENGINE:
                done = [i for i in todo if res.get(str(i), {}).get('ok')]   # keep the good ones in the cache even if others failed
                no_file = [i + 1 for i in done if not outs[i].is_file()]
                if no_file:
                    raise VoiceoverError(f'引擎说成功了，但这几行没有写出 wav 文件：{no_file}')
                version = str((result.get('engine') or {}).get('version') or 'unknown')
                vf = version_file(work, eng)
                if not vf.is_file() or vf.read_text(encoding='utf-8').strip() != version:
                    write_atomic(vf, version + '\n')
                    new_id = external_engine_id(work, eng, ext_sig)   # version changed: this run's clips belong to the new key
                    for i in todo:
                        paths[i] = lines_dir / f'{cache_key(tts[i], voice, cfg, seeds[i], new_id)}.wav'
                for i in done:
                    to_48k_mono(outs[i], paths[i])
                if failed:
                    raise VoiceoverError('这几句没生成成功：' + '；'.join(f'第 {n} 行 {e}' for n, e in failed))
        finally:
            if eng != DEFAULT_ENGINE:
                for i in todo:
                    outs[i].unlink(missing_ok=True)
    missing = [i + 1 for i, p in enumerate(paths) if not p.is_file()]
    if missing:
        raise VoiceoverError(f'还缺这些行的配音（用了 --only？）：{missing}')

    return assemble(project, cfg, master, tts, subs, voice, paths, eng)


def assemble(project: Path, cfg: dict, master: list[str], tts: list[str], subs: list[str], voice: dict,
             paths: list[Path], eng: str) -> dict:
    """Per-line 48 kHz wavs -> head/tail handling, gaps, join; write vo.wav, vo.srt, vo_timings.json."""
    gaps = cfg.get('gaps') or {}
    chunks, timings, t = [], [], 0.0
    for i, path in enumerate(paths):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", wavfile.WavFileWarning)  # soundfile FLOAT wavs carry a harmless extra chunk
            sr, y = wavfile.read(path)
        y = y.astype(np.float32) / (32768.0 if y.dtype == np.int16 else 1.0)
        if y.ndim > 1:
            y = y.mean(axis=1)
        if sr != SR:
            raise VoiceoverError(f'第 {i + 1} 行采样率是 {sr}，应为 {SR}')
        y = process_line(y, sr, cfg, i + 1)
        gap = float(gaps.get(str(i + 1), cfg.get('gap_s', 0.35))) if i < len(paths) - 1 else 0.0
        timings.append({'line': i + 1, 'start': round(t, 3), 'end': round(t + len(y) / sr, 3), 'master': master[i],
                        'spoken': tts[i], 'subtitle': subs[i]})
        chunks += [y, np.zeros(int(gap * sr), dtype=np.float32)]
        t += len(y) / sr + gap
    wav = np.concatenate(chunks)
    out_dir = project / 'assets' / 'audio'
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_wav = out_dir / 'vo.tmp.wav'
    wavfile.write(tmp_wav, SR, (np.clip(wav, -1, 1) * 32767).astype(np.int16))
    os.replace(tmp_wav, out_dir / 'vo.wav')
    write_atomic(out_dir / 'vo.srt', '\n'.join(
        f'{c["line"]}\n{srt_time(c["start"])} --> {srt_time(c["end"])}\n{_srt_text(c["subtitle"], cfg)}\n' for c in timings))
    summary = {'schema': 'adu-vo-timings/1', 'sampleRate': SR, 'duration': round(len(wav) / SR, 3),
               'voice': {k: v for k, v in voice.items() if k not in ('ref_wav',)}, 'lines': timings}
    if eng != DEFAULT_ENGINE:
        summary['engine'] = eng
    write_atomic(out_dir / 'vo_timings.json', json.dumps(summary, ensure_ascii=False, indent=1))
    print(f'完成：{len(timings)} 句，{len(wav) / SR:.1f} 秒 → {out_dir / "vo.wav"}（+ vo.srt、vo_timings.json）')
    return summary


def _srt_text(text: str, cfg: dict) -> str:
    text = text.replace(MARK_OPEN, '').replace(MARK_CLOSE, '')
    k = _punct_setting(cfg)
    return text if k is True else strip_punct(text, None, k if isinstance(k, str) else '')[0]


PROTECTED = ('assets/audio/vo.wav', 'assets/audio/vo.srt', 'assets/audio/vo_timings.json')


def render_line(project: Path, text: str, out: Path, *, seed_offset: int = 0, line_no: int | None = None, renderer=None) -> dict:
    """Generate ONE line with the project's voice.json (voice, seed, cfg, steps), same head/tail handling as `render`,
    and write it to `out` as a 48 kHz mono wav. Never touches vo.wav, vo_timings.json, vo.srt or the scripts.
    Seed = line_seed(seed + seed_offset, text): offset 0 is the same seed `render` uses for this text."""
    import time
    text = text.strip()
    if not text:
        raise VoiceoverError('配音文字是空的')
    project = project.resolve()
    out = Path(out)
    out = out if out.is_absolute() else Path.cwd() / out
    if any(out.resolve() == (project / p).resolve() for p in PROTECTED) or out.suffix.lower() != '.wav':
        raise VoiceoverError(f'不能写到 {out}：只能输出新的 .wav 文件，不覆盖 vo.wav 等已确认的配音')
    cfg = load_config(project)
    script = resolve(project, cfg.get('script', 'script/vo_yue.txt'))
    try:
        tts_lines = apply_replacements(read_lines(script), cfg)
    except VoiceoverError:
        tts_lines = []
    work = project / 'build' / 'voiceover'
    work.mkdir(parents=True, exist_ok=True)
    eng = engine_name(cfg)
    if eng == 'import':
        raise VoiceoverError('import 引擎不能试读：它不生成声音，只读 assets/audio/lines/ 里的逐句录音')
    voice = prepare_reference(project, cfg, tts_lines, work)
    seed = line_seed(int(cfg.get('seed', 42)) + int(seed_offset), text)
    if renderer is None and eng != DEFAULT_ENGINE:
        renderer = external_runner(eng)[0]
    elif renderer is None:
        python = find_voxcpm_python()
        if not python:
            raise VoiceoverError('没找到 VoxCPM（设 VOXCPM_PYTHON），不能单句重配')
        renderer = lambda jobs, spec: run_voxcpm(python, jobs, spec)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_name(out.stem + '.raw.wav')
    started = time.monotonic()
    try:
        result = renderer([{'id': 0, 'text': text, 'seed': seed, 'out': str(raw)}],
                          {'voice': voice, 'cfg': cfg.get('cfg', 2.0), 'steps': cfg.get('steps', 10)})
        one = (result.get('results') or {}).get('0') or {}
        if not one.get('ok') or not raw.is_file():
            raise VoiceoverError('这一句没生成成功：' + str(one.get('error', 'no result')))
        if eng != DEFAULT_ENGINE:
            conv = out.with_name(out.stem + '.conv.wav')
            try:
                to_48k_mono(raw, conv)
                raw.unlink(missing_ok=True)
                os.replace(conv, raw)
            finally:
                conv.unlink(missing_ok=True)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', wavfile.WavFileWarning)
            sr, y = wavfile.read(raw)
    finally:
        raw.unlink(missing_ok=True)
    y = y.astype(np.float32) / (32768.0 if y.dtype == np.int16 else 1.0)
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        raise VoiceoverError(f'采样率是 {sr}，应为 {SR}')
    y = process_line(y, sr, cfg, line_no)
    tmp = out.with_name(out.stem + '.tmp.wav')
    wavfile.write(tmp, SR, (np.clip(y, -1, 1) * 32767).astype(np.int16))
    os.replace(tmp, out)
    return {'file': str(out), 'dur': round(len(y) / SR, 3), 'seed': seed, 'seed_offset': int(seed_offset), 'tts': text,
            'gen_s': round(time.monotonic() - started, 1), 'peak_gb': result.get('peak_gb')}


# ---------------------------------------------------------------- 字幕切分 (voice subs)
SUB_PUNCT = '，。！？、；：…—,.!?;:~· 　'   # 空格也当切分点：想手工指定断点，在字幕稿里敲空格即可
SUB_PAUSE = {' ': 1.0, '　': 1.0, '，': 1.0, ',': 1.0, '、': 0.6, '；': 1.5, ';': 1.5, '：': 1.0, ':': 1.0, '。': 1.8, '.': 1.8,
             '！': 1.8, '!': 1.8, '？': 1.8, '?': 1.8, '…': 1.8, '—': 1.0}
_NUM = set('零〇一二三四五六七八九十百千万亿两几半0123456789')
_MEASURE = set('元个条座家批班节段次名位件年月日天岁倍成点号块只张本台套场种项层')
_SUFFIX = set('的了着过吗呢吧啊呀嘛')                       # 在这些字后面切最自然
_PREFIX = set('但却就而并又还再才仍只也都把被让从对向给在为跟和与或')   # 在这些字前面切最自然
_PREFIX2 = ('如今', '后来', '谁知', '以为', '为了', '即使', '当时', '已经', '根本', '于是', '所以', '因为', '然后', '接着',
            '其中', '同时', '而且', '并且', '可是', '不过', '虽然', '如果', '到了', '连同', '终于', '只是', '说到底', '一边', '全国')
_WORDS = ('已经', '根本', '终于', '仍然', '但是', '因为', '所以', '如果', '虽然', '可是', '一起', '什么', '怎么', '没有', '不是',
          '就是', '还是', '只是', '而是', '可以', '可能', '应该', '一直', '一样', '这个', '那个', '这座', '这条', '这次', '这样',
          '火车站', '一列', '一次', '大山', '高铁', '铁路', '公司', '债务', '财政', '收入', '收购', '股权', '股市', '资本', '交易',
          '证券', '报道', '资料', '数字', '投资', '承诺', '通车', '通道', '客运', '货运', '客车', '设计', '能力', '地方', '街坊', '笑话',
          '飞机', '机场', '大家', '街上', '时候', '后来', '如今', '当时', '自己', '决定', '发现', '知道', '以为', '谁知', '本来', '原来',
          '原本', '计划', '三十', '多年', '几十', '一百', '多万', '多亿', '拆解', '任务', '绿皮', '建设', '加紧', '停靠', '三面环山',
          '用尽', '拿不出', '足够', '连年', '亏损', '转让', '挂牌', '接盘', '包袱', '私营', '上市', '违规', '使用', '问题', '揭露',
          '非法', '集资', '准备', '出发', '熄火', '摘掉', '筹钱', '起飞', '起到', '好似', '就像', '一座', '一家', '一批', '一条', '一班', '坐上', '付出', '退市', '收归', '国有', '实现', '广西', '广东', '深圳', '两广')


def _clean_unit(text: str) -> str:
    """去掉段首段尾的标点；句末标点后面紧跟的收尾引号保留。"""
    text = text.strip()
    text = text.lstrip(SUB_PUNCT)
    while True:
        m = len(text)
        text = text.rstrip(SUB_PUNCT)
        if text and text[-1] in '”’」』）》' and len(text) > 1 and text[-2] in SUB_PUNCT:
            text = text[:-2].rstrip(SUB_PUNCT) + text[-1]
        if len(text) == m:
            return text


def _is_digit(ch: str) -> bool:
    return ch.isascii() and ch.isdigit()


def _num_joiner(text: str, i: int) -> bool:
    """text[i] 是夹在两个数字之间的 . , :（3.5、1,327、12:30），它不是标点。"""
    return 0 < i < len(text) - 1 and text[i] in '.,:' and _is_digit(text[i - 1]) and _is_digit(text[i + 1])


def _cut_cost(text: str, i: int) -> float:
    """在 text[i-1] 与 text[i] 之间切开的代价，越小越自然。"""
    a, b = text[i - 1], text[i]
    cost = 0.0
    if a.isascii() and a.isalnum() and b.isascii() and b.isalnum():   # GDP、2024、iPhone15 不从中间切开
        return 50.0
    if _num_joiner(text, i) or _num_joiner(text, i - 1) or b in '%％‰':   # 3.5、1,327、12:30、5% 不切开
        return 50.0
    if a in _NUM and (b in _NUM or b in _MEASURE):
        return 50.0
    if a in '第' or b in '》”’」』）':
        return 50.0
    for w in _WORDS:                          # 不把常用词从中间切开
        for k in range(max(0, i - len(w) + 1), i):
            if text.startswith(w, k):
                return 40.0
    if a in _PREFIX and a not in '和与或':      # 不要停在“但/就/在”后面
        cost += 4.0
    if a in _SUFFIX:
        cost -= 4.0
    if b in _PREFIX:
        cost -= 3.0
    if any(text.startswith(w, i) for w in _PREFIX2):
        cost -= 5.0
    return cost


def split_plain(text: str, max_chars: int) -> list[str]:
    """没有标点又超长时的切法：分成最少的段，各段尽量等长，并优先在虚词、连词旁边切。"""
    n = len(text)
    if n <= max_chars:
        return [text]
    kmin = -(-n // max_chars)
    ktarget = max(kmin, round(n / 9))          # 字幕偏短更好读，每段约 9 字
    best = None
    for k in sorted({kmin, ktarget, ktarget + 1}):
        ideal = n / k
        inf = float('inf')
        dp = [[inf] * (n + 1) for _ in range(k + 1)]
        back = [[0] * (n + 1) for _ in range(k + 1)]
        dp[0][0] = 0.0
        for j in range(1, k + 1):
            for e in range(j, n + 1):
                for st in range(max(0, e - max_chars), e):
                    if dp[j - 1][st] == inf:
                        continue
                    ln = e - st
                    c = dp[j - 1][st] + 0.5 * (ln - ideal) ** 2 + (6.0 if ln < 3 else 0.0) + (_cut_cost(text, st) if st else 0.0)
                    if c < dp[j][e]:
                        dp[j][e], back[j][e] = c, st
        total = dp[k][n]
        if total < inf and (best is None or total < best[0]):
            cuts, e = [], n
            for j in range(k, 0, -1):
                st = back[j][e]
                cuts.append((st, e)); e = st
            best = (total, [text[a:b] for a, b in reversed(cuts)])
    return best[1]


MARK_OPEN, MARK_CLOSE = '【', '】'


def parse_marks(text: str, line_no: int | None = None) -> tuple[str, list[list[int]]]:
    """字幕稿一行里的【重点】 → (去掉括号的文字, marks)。marks 是 [[起, 止], ...]，左闭右开，按去括号后的文字下标算。
    括号不配对、嵌套、空括号都报错（写明第几行）。"""
    where = f'字幕稿第 {line_no} 行：' if line_no else ''
    out, marks, start = [], [], None
    for ch in text:
        if ch == MARK_OPEN:
            if start is not None:
                raise VoiceoverError(f'{where}【 没有配对的 】（嵌套或漏写）：{text}')
            start = len(out)
        elif ch == MARK_CLOSE:
            if start is None:
                raise VoiceoverError(f'{where}多出一个 】，前面没有 【：{text}')
            if len(out) > start:
                marks.append([start, len(out)])
            start = None
        else:
            out.append(ch)
    if start is not None:
        raise VoiceoverError(f'{where}【 没有配对的 】：{text}')
    return ''.join(out), marks


def split_sentence_marked(text: str, max_chars: int = 14, line_no: int | None = None) -> list[tuple[str, float, list[list[int]]]]:
    """带【重点】的一句 → [(段文字, 停顿权重, marks)]。【】里的字不会被切开：重点词所在的段允许略超上限（只打印提示）。
    做法：重点词的每个字先换成同一个占位字（算字数不变）再切；切口落在重点词中间的，把相邻两段并回去；切完再换回原字。"""
    plain, marks = parse_marks(text, line_no)
    if not marks:
        return [(t, p, []) for t, p in split_sentence(plain, max_chars)]
    words, folded, pos = {}, [], 0   # 占位字用私用区字符，不在标点表里
    for k, (a, b) in enumerate(marks):
        ph = chr(0xE000 + k); words[ph] = plain[a:b]
        folded.append(plain[pos:a]); folded.append(ph * (b - a)); pos = b
    folded.append(plain[pos:])
    parts = [[t, p] for t, p in split_sentence(''.join(folded), max_chars)]
    i = 0
    while i < len(parts) - 1:   # 切口落在同一个重点词里：并回去
        x, y = parts[i][0], parts[i + 1][0]
        if x and y and x[-1] == y[0] and x[-1] in words:
            parts[i] = [x + y, parts[i + 1][1]]; del parts[i + 1]
        else:
            i += 1
    out = []
    for t, p in parts:
        mk, txt, seen = [], [], set()
        for ch in t:
            if ch in words:
                if ch not in seen:
                    seen.add(ch); w = words[ch]; mk.append([len(txt), len(txt) + len(w)]); txt.extend(w)
            else:
                txt.append(ch)
        text_out = ''.join(txt)
        if len(text_out) > max_chars:
            print(f'  提示：{("第 %d 行 " % line_no) if line_no else ""}“{text_out}”因为【】不能切开，{len(text_out)} 字，超过上限 {max_chars}')
        out.append((text_out, p, mk))
    return out


def split_sentence(text: str, max_chars: int = 14) -> list[tuple[str, float]]:
    """一句话 → [(段文字, 段后停顿权重)]。先按标点切，再把超长的段细切。停顿权重按“字数”折算。
    两边都是数字的 . , :（3.5、1,327、12:30）不当标点；连续的拉丁字母/数字不从中间切开。
    空格是有意的切分点（字幕稿里敲空格指定断点），英文单词之间的空格也会被当成断点：
    英文为主的稿子（档案 language 非中文）暂不处理，不在本函数范围。"""
    pieces: list[list] = []   # [文字, 停顿权重]
    buf, in_quote = '', 0
    text = text.strip()
    for idx, ch in enumerate(text):
        if _num_joiner(text, idx):
            buf += ch
            continue
        if ch in SUB_PUNCT and not in_quote:
            if buf.strip():
                pieces.append([buf.strip(), SUB_PAUSE.get(ch, 1.0)])
            elif pieces:
                pieces[-1][1] = max(pieces[-1][1], SUB_PAUSE.get(ch, 1.0))
            buf = ''
            continue
        if ch in SUB_PUNCT:                      # 引号内的标点当停顿，但不切开引号
            buf += ch
            continue
        if ch in '“‘「『':
            in_quote += 1
        elif ch in '”’」』':
            in_quote = max(0, in_quote - 1)
        buf += ch
    if buf.strip():
        pieces.append([buf.strip(), 0.0])
    # 太短的相邻小段合并（≤2 字且合起来不超长）
    merged: list[list] = []
    for t, p in pieces:
        t = _clean_unit(t)
        if not t:
            continue
        if merged and min(len(t), len(merged[-1][0])) <= 2 and len(t) + len(merged[-1][0]) <= max_chars:
            merged[-1] = [merged[-1][0] + t, p]
        else:
            merged.append([t, p])
    out: list[tuple[str, float]] = []
    for t, p in merged:
        parts = split_plain(t, max_chars)
        for i, part in enumerate(parts):
            out.append((_clean_unit(part), p if i == len(parts) - 1 else 0.0))
    return [(t, p) for t, p in out if t]


def allocate_times(parts: list[tuple[str, float]], t0: float, t1: float) -> list[dict]:
    """按字数比例（加停顿权重）在 [t0,t1] 内分配时间，段与段首尾相接；整句最后一段不留尾部停顿权重。"""
    weights = [len(t) + (p if i < len(parts) - 1 else 0.0) for i, (t, p) in enumerate(parts)]
    total = sum(weights) or 1.0
    bounds, acc = [round(t0, 3)], 0.0
    for w in weights[:-1]:
        acc += w
        bounds.append(round(t0 + (t1 - t0) * acc / total, 3))
    bounds.append(round(t1, 3))
    return [{'t0': bounds[i], 't1': bounds[i + 1], 'text': parts[i][0]} for i in range(len(parts))]


def strip_punct(text: str, marks: list[list[int]] | None = None, keep: str = '') -> tuple[str, list[list[int]]]:
    """上屏字幕默认不带标点：段内标点换成一个空格，段首段尾的去掉，连续空格并成一个。
    保留：夹在数字中间的 . , :（3.5、1,327、12:30）、% ‰ ％、单词里的 ' 和 -（don't、e-mail）。
    keep 里的字符也保留（如档案指定保留书名号、引号：'《》“”'）。marks（【重点】的下标）跟着改到新文字上。"""
    import unicodedata
    out, idx = [], []          # idx[i] = 原文第 i 个字在新文字里的位置
    for i, ch in enumerate(text):
        keep_sym = ch in '%‰％' or ch in keep or _num_joiner(text, i) or (
            ch in "'’-" and 0 < i < len(text) - 1 and text[i - 1].isalnum() and text[i + 1].isalnum())
        is_p = not keep_sym and (unicodedata.category(ch).startswith('P') or ch in '～~·')
        if is_p or ch.isspace():
            if out and out[-1] != ' ':
                out.append(' ')
            idx.append(len(out))
        else:
            idx.append(len(out))
            out.append(ch)
    lead = len(out) - len(''.join(out).lstrip(' '))
    new = ''.join(out).strip(' ')
    new_marks = []
    for a, b in marks or []:
        na = max(0, idx[a] - lead) if a < len(idx) else len(new)
        nb = (idx[b - 1] + 1 - lead) if b - 1 < len(idx) else len(new)
        nb = min(nb, len(new))
        if nb > na:
            new_marks.append([na, nb])
    return new, new_marks


SUB_KEEP_DEFAULT = '《》〈〉“”‘’「」『』'   # 默认只去掉逗号句号这类常规标点，书名号、引号保留


def _punct_setting(cfg: dict):
    """档案 subtitle.keepPunct：没写＝默认（去掉常规标点，保留书名号、引号）；true＝全保留；
    字符串＝只保留这些标点；false＝全部去掉。"""
    v = (cfg.get('_profile') or {}).get('subtitleKeepPunct')
    return SUB_KEEP_DEFAULT if v is None else ('' if v is False else v)


def _make_units(pairs, max_chars: int, keep_punct, clip_of=None) -> tuple[list[dict], int]:
    """[(记录{line,start,end}, 字幕文字)] → 短字幕 units。clip_of(rec) 给出片段文件名时 unit 带 clip（时间是片段内的）。"""
    units, longest = [], 0
    for rec, text in pairs:
        parts3 = split_sentence_marked(text, max_chars, int(rec['line']))
        if keep_punct is not True:
            keep = keep_punct if isinstance(keep_punct, str) else ''
            parts3 = [(t2, p, m2) for (t, p, m) in parts3 for t2, m2 in [strip_punct(t, m, keep)] if t2]
        marks_of = [m for _, _, m in parts3]
        for u, mk in zip(allocate_times([(t, p) for t, p, _ in parts3], float(rec['start']), float(rec['end'])), marks_of):
            u['line'] = int(rec['line'])
            if clip_of:
                u['clip'] = clip_of(rec)
            if mk:
                u['marks'] = mk
                u['keywords'] = [u['text'][a:b] for a, b in mk]
            units.append(u)
            longest = max(longest, len(u['text']))
    return units, longest


def subs_from_clips(project: Path, max_chars: int = 14, keep_punct=None) -> dict:
    """多段原声：从 clip_timings.json 切短字幕，写 subs_units.json/.js（每个 unit 带 clip 和片段内 t0/t1；没有 .srt，片段内时间做不成整片字幕）。"""
    out_dir = project / 'assets' / 'audio'
    cpath = out_dir / 'clip_timings.json'
    if not cpath.is_file():
        raise VoiceoverError(f'找不到 {cpath}，请先 voice clips')
    data = json.loads(cpath.read_text(encoding='utf-8-sig'))
    if data.get('schema') != 'kv-clip-timings/1' or not isinstance(data.get('clips'), list):
        raise VoiceoverError('clip_timings.json 格式不对（要有 "schema": "kv-clip-timings/1" 和 "clips"）')
    cfg_path = project / 'script' / 'voice.json'
    vcfg = json.loads(cfg_path.read_text(encoding='utf-8-sig')) if cfg_path.is_file() else {}
    if keep_punct is None:
        keep_punct = _punct_setting(vcfg)
    units, longest = [], 0
    for c in data['clips']:
        pairs = [(ln, ln.get('subtitle') or '') for ln in c['lines']]
        u, l = _make_units(pairs, max_chars, keep_punct, clip_of=lambda rec, f=c['file']: f)
        units += u; longest = max(longest, l)
    write_atomic(out_dir / 'subs_units.json', json.dumps(units, ensure_ascii=False, indent=1))
    write_atomic(out_dir / 'subs_units.js', 'window.SUBS = ' + json.dumps(units, ensure_ascii=False) + ';\n')
    print(f'字幕切分完成（多段原声）：{sum(len(c["lines"]) for c in data["clips"])} 句切成 {len(units)} 段，最长 {longest} 字（上限 {max_chars}）→ {out_dir / "subs_units.json"}（+ .js；每段带 clip 和片段内 t0/t1，没有 .srt）')
    return {'units': units, 'longest': longest}


def subs(project: Path, max_chars: int = 14, keep_punct=None, from_clips: bool = False) -> dict:
    out_dir = project / 'assets' / 'audio'
    tpath = out_dir / 'vo_timings.json'
    if from_clips or (not tpath.is_file() and (out_dir / 'clip_timings.json').is_file()):
        return subs_from_clips(project, max_chars, keep_punct)
    if not tpath.is_file():
        raise VoiceoverError(f'找不到 {tpath}，请先 voice render（多段视频原声请用 voice clips）')
    timings = json.loads(tpath.read_text(encoding='utf-8-sig'))
    lines = timings.get('lines') or []
    if not lines:
        raise VoiceoverError('vo_timings.json 里没有 lines')
    sub_lines = None
    cfg_path = project / 'script' / 'voice.json'
    vcfg = json.loads(cfg_path.read_text(encoding='utf-8-sig')) if cfg_path.is_file() else {}
    if keep_punct is None:   # 档案 subtitle.keepPunct 为 true 才保留标点；没指定样式默认去掉
        keep_punct = _punct_setting(vcfg)
    if cfg_path.is_file():
        cfg_subs = vcfg.get('subs')
        if cfg_subs:
            sub_lines = read_lines(resolve(project, cfg_subs))
    if sub_lines is None and (project / 'script' / 'subs_zh.txt').is_file():
        sub_lines = read_lines(project / 'script' / 'subs_zh.txt')
    if sub_lines is None:
        sub_lines = [l.get('subtitle') or l.get('spoken') or l.get('master') or '' for l in lines]
    if len(sub_lines) != len(lines):
        raise VoiceoverError(f'字幕稿 {len(sub_lines)} 行，配音时间 {len(lines)} 句，必须逐句对应（改过稿子请先重新 voice render）')
    units, longest = _make_units(list(zip(lines, sub_lines)), max_chars, keep_punct)
    write_atomic(out_dir / 'subs_units.json', json.dumps(units, ensure_ascii=False, indent=1))
    write_atomic(out_dir / 'subs_units.js', 'window.SUBS = ' + json.dumps(units, ensure_ascii=False) + ';\n')
    write_atomic(out_dir / 'subs_units.srt', '\n'.join(
        f'{i}\n{srt_time(u["t0"])} --> {srt_time(u["t1"])}\n{u["text"]}\n' for i, u in enumerate(units, 1)))
    print(f'字幕切分完成：{len(lines)} 句切成 {len(units)} 段，最长 {longest} 字（上限 {max_chars}，{"保留" if keep_punct is True else ("只留 " + keep_punct if keep_punct else "去掉")}标点）→ {out_dir / "subs_units.json"}（+ .js、.srt）')
    return {'units': units, 'longest': longest}


def load_align():
    """align.py（整条对齐、识别接口）。以脚本方式运行时让它拿到同一份本模块，异常类才是同一个。"""
    sys.modules.setdefault('voiceover', sys.modules[__name__])
    import align
    return align


def status() -> None:
    print('内置引擎：\n  voxcpm2-mlx  本机 VoxCPM2（Apple 芯片 Mac）\n  import       不生成，读本集 assets/audio/lines/ 的逐句录音（真人录音、网页上生成的配音）')
    ext = installed_engines()
    print('已接入的引擎（local/voice_engines/）：' + ('' if ext else '没有。要接入见 ' + GUIDE))
    for name, note in ext:
        print(f'  {name}  {note}')
    asr = load_align().installed_asr()
    print('已接入的识别引擎（local/asr_engines/）：' + ('' if asr else '没有。要接入见 ' + GUIDE + ' 第三节'))
    for name, kind, note in asr:
        print(f'  {name}  [时间：{kind}]  {note}')
    python = find_voxcpm_python()
    if not python:
        print('VoxCPM：没找到。在 local/config.json 配 voxcpm_python，或设 VOXCPM_PYTHON。plan 命令仍可用。')
        return
    home = hf_home(python)
    print(f'MLX VoxCPM2 8-bit python：{python}\n模型版本：{mlx_engine(python)}\n权重缓存：{home if home else "（Hugging Face 默认缓存）"}')


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('status')
    p_plan = sub.add_parser('plan'); p_plan.add_argument('project', type=Path)
    p_render = sub.add_parser('render'); p_render.add_argument('project', type=Path)
    p_render.add_argument('--force', action='store_true', help='忽略缓存，全部重新生成')
    p_render.add_argument('--only', help='只生成这些行号（逗号分隔），其余必须已有缓存')
    p_line = sub.add_parser('line', help='只生成这一句，输出 48 kHz 单声道 wav（不改 vo.wav、vo_timings.json、稿子）')
    p_line.add_argument('project', type=Path)
    p_line.add_argument('--text', required=True, help='实际读的字（配音稿里的写法，含借字）')
    p_line.add_argument('--seed-offset', type=int, default=0, help='换一种读法：种子加这个数；0 和整条 render 用的种子相同')
    p_line.add_argument('--line', type=int, help='这句在配音稿里的行号（用来套 inner_pause 设置），可省')
    p_line.add_argument('--out', type=Path, required=True)
    p_subs = sub.add_parser('subs', help='把每句配音字幕切成 ≤max 字的短段，写 subs_units.json/.js/.srt')
    p_subs.add_argument('project', type=Path)
    p_subs.add_argument('--max', type=int, default=14, help='每段最多几个字（默认 14）')
    p_subs.add_argument('--keep-punct', action='store_true', help='上屏字幕保留标点（默认去掉；档案 subtitle.keepPunct 为 true 时也保留）')
    p_subs.add_argument('--from-clips', action='store_true', help='从 clip_timings.json 切（多段视频原声）；没有 vo_timings.json 但有 clip_timings.json 时自动这样')
    p_clips = sub.add_parser('clips', help='多段视频/音频原声：找每句在该片段原始时间里的起止，写 clip_timings.json（不裁剪、不生成 vo.wav）')
    p_clips.add_argument('project', type=Path)
    p_clips.add_argument('--clip', action='append', default=[], help='<视频或音频>=<行范围>，如 assets/video/talk1.mp4=1-2；可多次')
    p_clips.add_argument('--asr', action='append', default=[], help='<片段文件>=<识别结果.json>，给哪段就用哪段的识别结果对齐；可多次')
    p_align = sub.add_parser('align', help='整条录音按稿子切成逐句，写 assets/audio/lines/，再 render')
    p_align.add_argument('project', type=Path)
    p_align.add_argument('--audio', type=Path, required=True, help='整条配音录音（ffmpeg 能读的格式）')
    p_align.add_argument('--asr', type=Path, help='识别结果 .json（transcribe 的输出，要带时间）；不给就按停顿切')
    p_align.add_argument('--force', action='store_true', help='覆盖已有的 lines/，或把 voice.json 的 engine 改成 import')
    p_align.add_argument('--keep-timing', action='store_true', help='时间保持原录音：不裁头、不改停顿，vo.wav 是原录音的同时间轴整条副本')
    p_align.add_argument('--keep-gaps', action='store_true', help='把原录音的句间停顿写进已有 voice.json 的 gaps，保持原节奏')
    p_tr = sub.add_parser('transcribe', help='语音识别：调 local/asr_engines/ 里接入的工具，输出 .json/.txt/.srt')
    p_tr.add_argument('media', type=Path, help='音频或视频文件')
    p_tr.add_argument('--engine', required=True)
    p_tr.add_argument('--out', type=Path, help='输出 .json 路径；默认写在输入文件旁')
    p_tr.add_argument('--lang', help='语言，如 zh、yue、en；以环境变量 KV_ASR_LANG 传给引擎')
    args = parser.parse_args(argv)
    try:
        if args.command in ('align', 'transcribe', 'clips'):
            align = load_align()
            if args.command == 'align':
                align.align(args.project, args.audio, args.asr, force=args.force, keep_gaps=args.keep_gaps, keep_timing=args.keep_timing)
            elif args.command == 'clips':
                align.clips(args.project, args.clip, args.asr)
            else:
                align.transcribe(args.media, args.engine, args.out, args.lang)
        elif args.command == 'status':
            status()
        elif args.command == 'plan':
            cfg, master, tts = plan(args.project.resolve())
            for i, (a, b) in enumerate(zip(master, tts), 1):
                print(f'{i:>2}. {b}' + ('' if a == b else f'   ← 原：{a}'))
            print(f'\n已写 {args.project.resolve() / "build/voiceover/tts_lines.txt"}')
        elif args.command == 'line':
            r = render_line(args.project, args.text, args.out, seed_offset=args.seed_offset, line_no=args.line)
            print('LINE ' + json.dumps(r, ensure_ascii=False))
        elif args.command == 'subs':
            if args.max < 4:
                raise VoiceoverError('--max 至少要 4')
            subs(args.project.resolve(), args.max, True if args.keep_punct else None, args.from_clips)
        else:
            try:
                only = {int(n) for n in args.only.split(',')} if args.only else None
            except ValueError:
                raise VoiceoverError(f'--only 要写成逗号分隔的行号，如 3,5；现在是 {args.only!r}') from None
            render(args.project.resolve(), force=args.force, only=only)
    except VoiceoverError as exc:
        print(f'错误：{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
