#!/usr/bin/env python3
"""把一份声线档案（profile.json）展开成本集的 script/voice.json（配音命令 tools/voice/ 只认完整的 voice.json）。

用法：python3 tools/voice_profile.py <档案目录或 profile.json> <集目录> [--force]
- 只读这一份档案，不读别的档案。
- engine 写进 voice.json；内置 voxcpm2-mlx、import，其他引擎要先按 docs/接入指引.md 接入。
- 只有 voice.mode 是 clone（且引擎不是 import）才需要 ref_wav。
- ref_wav 的写法：local:<名字> → 查 Kvideo/local/voices.json（本机层，自备参考音；值写路径或 {"ref_wav": 路径}，相对路径按 Kvideo 根目录算）；
  相对路径 → 相对档案目录；绝对路径 → 原样。
- 本集已有 voice.json 时不覆盖（用户可能已确认过配音），除非加 --force。
详细规则见 docs/声线档案.md。
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILTIN_ENGINES = {'voxcpm2-mlx', 'import'}   # 其他引擎要先按 docs/接入指引.md 接入 local/voice_engines/<名字>/


def main():
    args = [a for a in sys.argv[1:] if a != '--force']
    force = '--force' in sys.argv[1:]
    if len(args) != 2:
        raise SystemExit(__doc__)
    prof_path, ep = Path(args[0]).resolve(), Path(args[1]).resolve()
    if prof_path.is_dir():
        prof_path = prof_path / 'profile.json'
    prof = json.loads(prof_path.read_text('utf-8'))
    if prof.get('schema') != 'kvideo-voice-profile/1':
        raise SystemExit(f'不是声线档案：{prof_path}')
    engine = prof.get('engine', '')
    if engine not in BUILTIN_ENGINES and not (engine and '/' not in engine and '\\' not in engine
                                              and (ROOT / 'local' / 'voice_engines' / engine / 'engine.json').is_file()):
        raise SystemExit(f'档案引擎是 {engine!r}：内置只有 voxcpm2-mlx 和 import，其他引擎要先接入'
                         f'（放在 local/voice_engines/{engine or "<名字>"}/engine.json），方法见 docs/接入指引.md。')
    voice = dict(prof['voice'])
    ref = voice.get('ref_wav', '')
    need_ref = voice.get('mode') == 'clone' and engine != 'import'   # 不是克隆音色，或 import 引擎，不需要参考音
    if not need_ref:
        voice.pop('ref_wav', None)
    elif ref.startswith('local:'):
        name = ref[len('local:'):]
        local = json.loads((ROOT / 'local' / 'voices.json').read_text('utf-8'))
        if name not in local:
            raise SystemExit(f'local/voices.json 里没有 {name!r}：请先登记自备参考音的路径（见 docs/声线档案.md“新建档案”）')
        entry = local[name]
        ref_path = Path(entry.get('ref_wav', '') if isinstance(entry, dict) else str(entry))  # 两种写法都认：{"名字": "路径"} 或 {"名字": {"ref_wav": "路径"}}
        if not ref_path.is_absolute():
            ref_path = ROOT / ref_path  # 相对路径按 Kvideo 根目录算
    else:
        ref_path = Path(ref) if Path(ref).is_absolute() else prof_path.parent / ref
    if need_ref:
        if not ref_path.is_file():
            raise SystemExit(f'参考音不存在：{ref_path}')
        voice['ref_wav'] = str(ref_path.resolve())
        text = (voice.get('ref_text') or '').strip()
        if not text or (text.startswith('（') and text.endswith('）')):
            raise SystemExit('档案 voice.ref_text 还没填（还是模板里的说明）：要填参考音里说的每一个字，一个字都不能差，否则克隆出来的声音会很差。')
    out = ep / 'script' / 'voice.json'
    if out.exists() and not force:
        raise SystemExit(f'{out} 已存在，不覆盖（要换档案先和用户确认，再加 --force）')
    cfg = {'schema': 'adu-voice/1', 'engine': engine, 'script': 'script/vo_tts.txt', 'subs': 'script/subs.txt', 'voice': voice}
    for k in ('gap_s', 'seed', 'cfg', 'steps'):
        if k in prof: cfg[k] = prof[k]
    cfg['_profile'] = {'path': str(prof_path), 'name': prof.get('name'), 'language': prof.get('language'),
                       'subtitleMaxChars': (prof.get('subtitle') or {}).get('maxChars', 14),
                       'subtitleKeepPunct': (prof.get('subtitle') or {}).get('keepPunct')}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    print(f'已按档案 {prof.get("name")}（{prof.get("language")}）写 {out}；字幕每段上限 {cfg["_profile"]["subtitleMaxChars"]} 字')


if __name__ == '__main__':
    main()
