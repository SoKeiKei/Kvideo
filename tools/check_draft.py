#!/usr/bin/env python3
"""草稿体检：一条命令查“底座”要求——动作（读每一个动画）、画面（看渲出来的片子）、引擎自带检查。只读，不改工程。

用法：python3 tools/check_draft.py <集目录或工程目录> [--episode <集目录>] [--video <草稿.mp4>] [--bpm 120 --offset 0] [--tail 4] [--report 报告.md]
  <工程目录>   集目录里的 project/（有 index.html 的那个目录），也可以直接写集目录
  --episode   集目录：节拍表从 <集目录>/audio/beats.json 读（filmBeats），报告写到 <集目录>/review/体检.md
  --video     已经渲好的草稿；不给就自动渲一条草稿（放 <tmp_root>/体检/，留着不删）
  --bpm/--offset  没有节拍表时用来查“动作对不对拍”（offset = 第一拍在片中的秒数）
  --tail      片尾落版秒数（默认 4）
  --report    报告写到哪（.md）；给了 --episode 就默认写 <集目录>/review/体检.md。这里不是视频输出，草稿视频用 --video 指定已有的

三道检查：
  1. 引擎检查（hyperframes check）：脚本报错、素材缺失、字号低于下限等
  2. 动作体检（tools/motion_check.mjs）：匀速移动、入场前就显示、太快太慢、同时出发、全片一种动法、字一直飘、不对拍、满屏小字
  3. 画面体检（tools/floor_check.py）：长时间静止、结尾定格太长、空画面、翻页 PPT、一帧闪
  另外查声音（tools/sound_check.py）：配乐定没定、剪没剪、说话时压没压、候选轨删没删、音效重复；
  给了 --episode 时，提醒集目录里堆着的临时目录和多版草稿
有失败项（✗）退出码 1：不交给用户，先改。提醒项（△）逐条看是不是有意的。
强模型、弱模型、用不用配方都一样要过；过了只说明没有这些明显毛病，好不好看还要看帧。
"""
import argparse, json, os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kvconfig import cfg
import floor_check
import sound_check

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {'.hyperframes', '.thumbnails', '.waveform-cache', 'renders', 'node_modules', '.git'}
LINK_DIRS = {'assets', 'audio', 'video', 'images', 'media'}


def hf_dir():
    for p in (ROOT / 'engine' / 'node_modules' / 'hyperframes',):
        if (p / 'bin' / 'hyperframes.mjs').exists():
            return p
    sys.exit('找不到视频引擎（engine/node_modules/hyperframes）。先运行 python3 tools/kv.py init --engine')


def node():
    return cfg('node') or shutil.which('node') or 'node'


def _engine_env():
    import project  # 和 kv.py hf 同一套环境（缓存目录、ffmpeg、不上报）
    return project.engine_env()


HF_ENV = _engine_env()


def hf(*args, **kw):
    # 状态目录放进本次体检的临时目录：在沙箱里（不能写用户目录）也能起预览服务
    return subprocess.run([node(), str(hf_dir() / 'bin' / 'hyperframes.mjs'), *args], capture_output=True, text=True, env=HF_ENV, **kw)


def free_port():
    # 不用系统随机分配的端口：那种常在 6 万以上，引擎遇到占用会往上找，超过 65535 就报错
    import random
    for _ in range(50):
        p = random.randint(20000, 40000)
        s = socket.socket()
        try:
            s.bind(('127.0.0.1', p)); return p
        except OSError:
            continue
        finally:
            s.close()
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


def copy_project(src, dst):
    """复制工程到临时目录：页面、脚本照抄；素材目录用链接（不占空间）。预览服务会往页面里写标记，所以绝不能直接开原工程。"""
    dst.mkdir(parents=True)
    for e in src.iterdir():
        if e.name in SKIP_DIRS:
            continue
        if e.is_dir() and e.name in LINK_DIRS:
            os.symlink(e.resolve(), dst / e.name)
        elif e.is_dir():
            shutil.copytree(e, dst / e.name, ignore=shutil.ignore_patterns(*SKIP_DIRS), symlinks=True)
        else:
            shutil.copy2(e, dst / e.name)


def warm_pids():
    r = subprocess.run(['pgrep', '-f', 'warmCheck.js'], capture_output=True, text=True)
    return set(r.stdout.split())


def engine_check(copy):
    before = warm_pids()
    r = hf('check', '--json', str(copy), timeout=600)
    for pid in warm_pids() - before:          # check 会留一个预热浏览器，按进程号关掉自己开的
        subprocess.run(['kill', pid], capture_output=True)
    fails, warns = [], []
    try:
        d = json.loads(r.stdout[r.stdout.index('{'):])
    except (ValueError, json.JSONDecodeError):
        return ['引擎检查没跑起来：' + (r.stderr or r.stdout)[-300:]], []
    def walk(o):
        if isinstance(o, dict):
            if 'code' in o and 'severity' in o:
                yield o
            for v in o.values():
                yield from walk(v)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v)
    seen = set()
    for f in walk(d):
        key = (f.get('code'), (f.get('message') or '')[:80])
        if key in seen:
            continue
        seen.add(key)
        msg = f"{f.get('code')}：{(f.get('message') or '')[:160]}"
        if f.get('severity') == 'error' or f.get('code') in ('text_below_floor', 'console_error'):
            fails.append(msg)
        elif f.get('severity') == 'warning':
            warns.append(msg)
    return fails, warns


def motion_check(copy, beats, bpm, offset):
    port = free_port()
    s = hf('preview', '--background', '--no-open', '--port', str(port), str(copy))
    if s.returncode != 0:
        return ['动作体检没跑起来：预览服务启动失败 ' + (s.stderr or s.stdout)[-200:]], [], {}
    try:
        url = f'http://localhost:{port}/api/projects/{copy.name}/preview'
        for _ in range(40):                      # 等服务起来
            try:
                socket.create_connection(('127.0.0.1', port), timeout=0.5).close(); break
            except OSError:
                time.sleep(0.5)
        chrome = hf('browser', 'path').stdout.strip().splitlines()[-1]
        env = dict(HF_ENV, KV_HF_DIR=str(hf_dir()), KV_CHROME=chrome)
        cmd = [node(), str(ROOT / 'tools' / 'motion_check.mjs'), url]
        if beats:
            cmd += ['--beats', str(beats)]
        elif bpm:
            cmd += ['--bpm', str(bpm), '--offset', str(offset or 0)]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=900)
        try:
            d = json.loads(r.stdout[r.stdout.index('{'):])
        except (ValueError, json.JSONDecodeError):
            return ['动作体检没跑起来：' + (r.stderr or r.stdout)[-300:]], [], {}
        return d['failures'], d['warnings'], d['stats']
    finally:
        hf('preview', '--stop', str(copy))


def episode_junk(ep):
    """集目录里不该有的临时东西：沙箱 home、缓存、工程副本、好几版草稿。只提醒，不删。"""
    warns = []
    def size(p):
        try:
            return sum(f.stat().st_size for f in p.rglob('*') if f.is_file() and not f.is_symlink()) if p.is_dir() else p.stat().st_size
        except OSError:
            return 0
    junk = [d for d in ep.rglob('*') if d.is_dir() and (d.name.startswith('home') and d.parent in (ep, ep / 'build')
            or d.name in ('extract-cache', 'tmp', '.cache', 'dev') and d.parent in (ep, ep / 'build')
            or d.name.startswith('kvcheck'))]
    junk = [d for d in junk if not any(o != d and o in d.parents for o in junk)]
    if junk:
        mb = sum(size(d) for d in junk) / 1e6
        warns.append('集目录里有临时目录（共约 %.0fMB）：%s。临时东西放 <tmp_root>/，沙箱写不进才放 build/tmp/，做完删掉' % (mb, '、'.join(str(d.relative_to(ep)) for d in junk[:6])))
    drafts = sorted((f for f in ep.rglob('*.mp4') if '草稿' in f.name and 'review' not in f.parts), key=lambda f: f.stat().st_mtime)
    if len(drafts) > 1:
        warns.append('集目录里有 %d 版草稿：同一时间只留最新一版（%s），旧的删掉' % (len(drafts), drafts[-1].relative_to(ep)))
    return warns


def main():
    ap = argparse.ArgumentParser(description='草稿体检', usage='python3 tools/check_draft.py <集目录或工程目录> [--episode 集目录] [--video 草稿.mp4]')
    ap.add_argument('project')
    ap.add_argument('--episode')
    ap.add_argument('--video')
    ap.add_argument('--bpm', type=float)
    ap.add_argument('--offset', type=float, default=0)
    ap.add_argument('--tail', type=float, default=4.0)
    ap.add_argument('--report', '--out', dest='report', help='报告（.md）写到哪')
    a = ap.parse_args()
    if a.report and Path(a.report).suffix.lower() in ('.mp4', '.mov', '.webm', '.m4v'):
        sys.exit('--report 是体检报告（.md）的位置，不是视频。草稿视频用 --video 指定；不给就自动渲一条')
    prj = Path(a.project).expanduser().resolve()
    if not (prj / 'index.html').exists() and (prj / 'project' / 'index.html').exists():
        prj = prj / 'project'  # 写的是集目录
    if not (prj / 'index.html').exists():
        sys.exit(f'这不是工程目录（没有 index.html）：{prj}')
    ep = Path(a.episode).expanduser().resolve() if a.episode else (prj.parent if (prj.parent / 'README.md').exists() else None)
    beats = ep / 'audio' / 'beats.json' if ep and (ep / 'audio' / 'beats.json').exists() else None
    tmp = Path(cfg('tmp_root') or tempfile.gettempdir())
    work = Path(tempfile.mkdtemp(prefix='kvcheck-', dir=tmp))
    copy = work / ('kvcheck' + work.name.split('-')[-1].lower())
    HF_ENV['XDG_STATE_HOME'] = str(work / 'state')
    HF_ENV['HYPERFRAMES_HISTORY_ROOT'] = str(work / 'history')  # 体检用的是临时副本，它的版本历史随临时目录一起删
    HF_ENV['HYPERFRAMES_EXTRACT_CACHE_DIR'] = str(work / 'extract-cache')   # 本机配的抽帧缓存目录在沙箱里可能写不进，渲染会整段失败
    report = {'引擎检查': ([], []), '动作体检': ([], []), '画面体检': ([], [])}
    if ep:
        report['集目录'] = ([], episode_junk(ep))
    stats = {}
    sf, sw, sst = sound_check.check(prj)
    report['声音'] = (sf, sw); stats.update(sst)
    try:
        copy_project(prj, copy)
        print('1/3 引擎检查…', flush=True)
        report['引擎检查'] = engine_check(copy)
        print('2/3 动作体检…', flush=True)
        f, w, st = motion_check(copy, beats, a.bpm, a.offset)
        report['动作体检'] = (f, w); stats.update(st)
        video = Path(a.video).expanduser().resolve() if a.video else None
        if not video:
            outdir = tmp / '体检'; outdir.mkdir(parents=True, exist_ok=True)
            video = outdir / f'{(ep.name if ep else prj.name)}-体检草稿-{time.strftime("%m%d-%H%M")}.mp4'
            print(f'3/3 渲草稿 → {video} …', flush=True)
            r = hf('render', '-q', 'draft', '-o', str(video), str(copy), timeout=3600)
            if r.returncode != 0 or not video.exists():
                # 有的沙箱不让渲染器顺着链接读素材：把链接换成真复制，再试一次
                for e in copy.iterdir():
                    if e.is_symlink():
                        src = e.resolve(); e.unlink(); shutil.copytree(src, e)
                r = hf('render', '-q', 'draft', '-o', str(video), str(copy), timeout=3600)
            if r.returncode != 0 or not video.exists():
                report['画面体检'] = (['草稿没渲出来：' + (r.stderr or r.stdout)[-300:]], [])
                video = None
        else:
            print('3/3 画面体检…', flush=True)
        if video:
            ff, ww, fst = floor_check.analyse(video, a.tail)
            report['画面体检'] = (ff, ww); stats.update(fst)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    nfail = sum(len(v[0]) for v in report.values())
    lines = [f'# 草稿体检（{time.strftime("%Y-%m-%d %H:%M")}）', '', f'- 工程：`{prj}`']
    if video:
        lines.append(f'- 草稿：`{video}`')
    lines.append('- 数据：' + '，'.join(f'{k} {"、".join(v) if isinstance(v, list) else v}' for k, v in stats.items() if v != []))
    lines.append('- 结论：' + ('**有 %d 项失败，先改再交给用户**' % nfail if nfail else '底座检查通过（只说明没有这些明显毛病，好不好看还要看帧）'))
    for name, (ff, ww) in report.items():
        lines += ['', f'## {name}']
        lines += [f'- ✗ {x}' for x in ff] + [f'- △ {x}' for x in ww]
        if not ff and not ww:
            lines.append('- 通过')
    text = '\n'.join(lines) + '\n'
    print(text)
    out = Path(a.report) if a.report else (ep / 'review' / '体检.md' if ep else None)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True); out.write_text(text, encoding='utf-8')
        print(f'报告已写到 {out}')
    sys.exit(1 if nfail else 0)


if __name__ == '__main__':
    main()
