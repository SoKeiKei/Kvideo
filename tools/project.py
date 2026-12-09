#!/usr/bin/env python3
"""工程：每集的 HyperFrames 工程就放在集目录的 project/ 里（index.html 所在的目录）。助手直接改里面的文件，
剪辑台（kv.py studio）打开它给用户看、让用户改；版本历史、出片、体检都用引擎自带的命令。只用标准库。

用法（<集> 写集目录，也可以直接写工程目录）：
  python3 tools/kv.py project new <集> [--size 1080x1920] [--fps 30] [--duration 10] [--title 标题]
                                 建空工程（竖屏 1080×1920、30fps 是默认）
  python3 tools/kv.py project import <集> <文件或目录>... [--dir 子目录]
                                 把素材复制进工程 assets/（保留原文件名；同名不同内容自动加 -2；同内容直接复用），打印 src 该写的路径
  python3 tools/kv.py project versions <集> [--limit 20]
                                 版本历史（谁、什么时候、改了哪些文件）
  python3 tools/kv.py project begin <集> "说明"   …改文件…   python3 tools/kv.py project end <集>
                                 把这中间的改动记成一个有说明的版本（不包也会记，只是标成“外部改动”）
  python3 tools/kv.py project undo <集> [<版本编号>]
                                 撤销某一版的改动（不写编号就撤销最近一版；撤销本身也记成新版本）
  python3 tools/kv.py project restore <集> <版本编号|start>
                                 把文件整体变回“那一版刚做完时”的样子（start＝剪辑台第一次打开时；本身也记成新版本，后面的都留着）
  python3 tools/kv.py project export <集> [--out 文件] [--quality delivery|looks|draft]
                                 出成片：默认放频道档案“交付.成片目录”，按“交付.命名”命名（epNN-题目_vN.mp4，自动接着编号）
  python3 tools/kv.py project xml <集> [--out 文件] [--resolve]
                                 导出 FCPXML 粗剪工程（Final Cut Pro / 达芬奇）：镜头链回原片，不调色；见 docs/导出时间线.md
  python3 tools/kv.py project source <集> <工程里的素材> --src <原片> [--in 秒] [--speed 倍数] [--zoom 倍数] [--cx 0-1] [--cy 0-1] [--note 说明] [--role shot|fx] [--skip]
                                 登记这个素材（常是切好的中间件）来自哪个原片、入点、速度、放大，导出粗剪工程时用；写在 project/sources.json
  python3 tools/kv.py project path <集>
                                 打印工程目录
  python3 tools/kv.py hf <集> <引擎命令和参数>...
                                 直接用引擎命令行（render、check、snapshot、lint、history、add、catalog……），已带好环境
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kvconfig import cfg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'engine'
HF_BIN = ENGINE / 'node_modules' / 'hyperframes' / 'bin' / 'hyperframes.mjs'
EPISODES = ROOT / 'episodes'
PROJECT = 'project'
PY = 'python' if os.name == 'nt' else 'python3'
KIND_DIR = {'audio': ('.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus'), 'video': ('.mp4', '.mov', '.webm', '.mkv', '.m4v'),
            'images': ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.avif', '.bmp'), 'fonts': ('.ttf', '.otf', '.woff', '.woff2')}


def node():
    return cfg('node') or shutil.which('node') or 'node'


def history_root():
    """版本历史放哪：config 的 history_root，不设就放 local/history（跟着 Kvideo 目录，不占系统盘；引擎默认是用户主目录下的 .cache）。
    每个打开过的工程在这里有一份基线快照，大小约等于工程本身。"""
    v = cfg('history_root')
    return Path(os.path.expanduser(str(v))).resolve() if v else ROOT / 'local' / 'history'


def engine_env():
    env = dict(os.environ)
    env.update({'HYPERFRAMES_NO_TELEMETRY': '1', 'DO_NOT_TRACK': '1', 'HYPERFRAMES_NO_UPDATE_CHECK': '1', 'HYPERFRAMES_NO_AUTO_INSTALL': '1'})
    if cfg('cache_root'):
        env['HYPERFRAMES_CACHE_DIR'] = str(Path(os.path.expanduser(str(cfg('cache_root')))).resolve())
    env['HYPERFRAMES_HISTORY_ROOT'] = str(history_root())
    for k, key in (('ffmpeg', 'HYPERFRAMES_FFMPEG_PATH'), ('ffprobe', 'HYPERFRAMES_FFPROBE_PATH')):
        if cfg(k):
            env[key] = str(cfg(k))
    return env


def engine_ok():
    return HF_BIN.exists()


def need_engine():
    if not engine_ok():
        sys.exit(f'视频引擎还没装（{HF_BIN} 不存在）。运行：{PY} tools/kv.py doctor，按提示装好')


def hf(args, cwd=None, capture=False, timeout=None):
    """跑引擎命令行。capture=False 时直接把输出给用户看，返回退出码。"""
    need_engine()
    cmd = [node(), str(HF_BIN), *args]
    if capture:
        return subprocess.run(cmd, cwd=cwd, env=engine_env(), capture_output=True, text=True, timeout=timeout)
    if args and args[0] in PROMO_FILTERED:  # 这几个命令收尾会打一行桌面版推广，滤掉；交互命令不过滤（管道会影响提示）
        pr = subprocess.Popen(cmd, cwd=cwd, env=engine_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        for line in pr.stdout:
            if not any(w in line for w in PROMO_WORDS):
                sys.stdout.write(line)
                sys.stdout.flush()
        return pr.wait(timeout=timeout)
    return subprocess.run(cmd, cwd=cwd, env=engine_env(), timeout=timeout).returncode


PROMO_FILTERED = ('render', 'check', 'snapshot', 'lint')
PROMO_WORDS = ('hyperframes.studio', 'desktop app', 'Framey')


def resolve(arg, must_exist=True):
    """集目录或工程目录 → (集目录或 None, 工程目录)。"""
    d = Path(os.path.expanduser(arg))
    if not d.is_absolute() and not d.exists():
        d = EPISODES / d
    d = d.resolve()
    if (d / 'index.html').exists() and not (d / 'README.md').exists():
        ep = d.parent if (d.parent / 'README.md').exists() else None
        return ep, d
    if not d.is_dir():
        sys.exit(f'没有这个目录：{arg}')
    prj = d / PROJECT
    if must_exist and not (prj / 'index.html').exists():
        sys.exit(f'这一集还没有工程（{prj} 里没有 index.html）。先建：{PY} tools/kv.py project new "{d}"')
    return (d if (d / 'README.md').exists() else None), prj


# ---------- 新建 ----------
INDEX = '''<!DOCTYPE html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width={w}, height={h}">
    <title>{title}</title>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ margin: 0; width: {w}px; height: {h}px; overflow: hidden; background: #000; }}
      #main {{ position: relative; width: {w}px; height: {h}px; overflow: hidden; background: #000; }}
    </style>
    <script src="assets/gsap.min.js"></script>
  </head>
  <body>
    <div id="main" data-composition-id="main" data-start="0" data-duration="{dur}" data-width="{w}" data-height="{h}" data-fps="{fps}">
    </div>
    <script>
      // 根合成的时间线（引擎要求每个合成都登记一条）；根上的动画写在这里，各镜头的写在 compositions/ 各自的文件里
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      window.__timelines["main"] = tl;
    </script>
  </body>
</html>
'''
HF_JSON = {'$schema': 'https://hyperframes.heygen.com/schema/hyperframes.json',
           'paths': {'blocks': 'compositions', 'components': 'compositions/components', 'assets': 'assets'}}


def card_title(ep):
    try:
        m = re.search(r'^#\s*(.+)$', (ep / 'README.md').read_text('utf-8'), re.M)
        return re.sub(r'（集卡）$', '', m.group(1).strip()) if m else ep.name
    except OSError:
        return ep.name


def cmd_new(ns):
    d = Path(os.path.expanduser(ns.dir)).resolve()
    if not d.is_absolute() or not d.is_dir():
        d = (EPISODES / ns.dir).resolve()
    if not (d / 'README.md').exists():
        sys.exit(f'不是集目录（没有集卡 README.md）：{ns.dir}。先 {PY} tools/kv.py new 建集')
    prj = d / PROJECT
    if (prj / 'index.html').exists():
        sys.exit(f'这一集已经有工程了：{prj}')
    m = re.fullmatch(r'(\d+)[x×*](\d+)', ns.size.strip())
    if not m:
        sys.exit('--size 写成 宽x高，如 1080x1920')
    w, h = int(m.group(1)), int(m.group(2))
    title = ns.title or card_title(d)
    (prj / 'assets').mkdir(parents=True, exist_ok=True)
    (prj / 'compositions').mkdir(exist_ok=True)
    (prj / 'index.html').write_text(INDEX.format(w=w, h=h, fps=ns.fps, dur=ns.duration, title=title.replace('<', '')), 'utf-8')
    (prj / 'hyperframes.json').write_text(json.dumps(HF_JSON, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    gsap = ENGINE / 'node_modules' / 'gsap' / 'dist' / 'gsap.min.js'
    if gsap.exists():
        shutil.copy2(gsap, prj / 'assets' / 'gsap.min.js')
    else:
        print(f'提醒：引擎还没装，assets/gsap.min.js 没放进去。装好引擎（{PY} tools/kv.py init --engine）后复制 {gsap} 过来。', file=sys.stderr)
    print(f'已建工程：{prj}（{w}×{h}，{ns.fps}fps，先设 {ns.duration} 秒，片长定了改 #main 的 data-duration）')
    print(f'给用户看：{PY} tools/kv.py studio start "{d}"')
    return 0


# ---------- 导入素材 ----------
def sha(p, cap=None):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def kind_dir(p):
    ext = p.suffix.lower()
    return next((k for k, exts in KIND_DIR.items() if ext in exts), 'files')


def cmd_import(ns):
    ep, prj = resolve(ns.dir)
    files = []
    for a in ns.files:
        p = Path(os.path.expanduser(a)).resolve()
        if p.is_dir():
            files += [x for x in sorted(p.rglob('*')) if x.is_file() and not x.name.startswith('.')]
        elif p.is_file():
            files.append(p)
        else:
            print(f'跳过（不存在）：{a}', file=sys.stderr)
    if not files:
        sys.exit('没有可导入的文件')
    rows = []
    for f in files:
        sub = ns.sub or kind_dir(f)
        dest_dir = prj / 'assets' / sub
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f.name
        n = 2
        while dest.exists():
            if dest.stat().st_size == f.stat().st_size and sha(dest) == sha(f):
                break
            dest = dest_dir / f'{f.stem}-{n}{f.suffix}'
            n += 1
        reused = dest.exists()
        if not reused:
            shutil.copy2(f, dest)
        rel = dest.relative_to(prj).as_posix()
        if sub in ('video', 'audio') or kind_dir(f) in ('video', 'audio'):
            import nle_export
            if not nle_export.load_sources(prj).get(rel, {}).get('src'):
                nle_export.register(prj, rel, src=str(f))   # 导出粗剪工程时链回这个原文件
        rows.append({'from': str(f), 'src': rel, 'reused': reused})
        print(f'{"已有" if reused else "导入"}  {rel}  ← {f}')
    if ns.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    print('在 index.html 里用上面的相对路径（src="assets/…"）。')
    return 0


# ---------- 版本 ----------
def cmd_versions(ns):
    _, prj = resolve(ns.dir)
    return hf(['history', '--dir', str(prj), '--limit', str(ns.limit)], cwd=prj)


def cmd_begin(ns):
    _, prj = resolve(ns.dir)
    r = hf(['history', 'begin', '--dir', str(prj), '--who', ns.who, '--label', ns.label], cwd=prj, capture=True)
    print((r.stdout + r.stderr).strip() or '开始记录')
    print(f'改完运行：{PY} tools/kv.py project end "{ns.dir}"')
    return r.returncode


def cmd_end(ns):
    _, prj = resolve(ns.dir)
    r = hf(['history', 'end', '--dir', str(prj), '--who', ns.who], cwd=prj, capture=True)
    print((r.stdout + r.stderr).strip() or '已记成一个版本')
    return r.returncode


def cmd_undo(ns):
    _, prj = resolve(ns.dir)
    return hf(['history', 'undo', *([ns.entry] if ns.entry else []), '--dir', str(prj)], cwd=prj)


def cmd_restore(ns):
    _, prj = resolve(ns.dir)
    return hf(['history', 'restore', ns.entry, '--dir', str(prj)], cwd=prj)


# ---------- 出片 ----------
def deliver_target(ep):
    """频道档案的“交付”设置 → 成片路径（自动接着编号）。单条影片和没设置的返回 None（由助手问用户后用 --out）。"""
    owner = ep.parent.name
    try:
        prof = json.loads((ROOT / 'channels' / owner / 'profile.json').read_text('utf-8'))
    except (OSError, ValueError):
        return None
    deliver = prof.get('交付') or {}
    folder = deliver.get('成片目录') if isinstance(deliver, dict) else None
    if not folder:
        return None
    pattern = deliver.get('命名') or 'epNN-题目_vN.mp4'
    m = re.match(r'(ep\d+)-?(.*)', ep.name)
    epn, title = (m.group(1), m.group(2)) if m else ('', ep.name)
    base = pattern.replace('epNN', epn).replace('题目', title)
    folder = Path(os.path.expanduser(folder))
    for n in range(1, 100):
        p = folder / base.replace('vN', f'v{n}')
        if not p.exists():
            return p
    return folder / base.replace('vN', 'v99')


def cmd_export(ns):
    ep, prj = resolve(ns.dir)
    out = Path(os.path.expanduser(ns.out)).resolve() if ns.out else (deliver_target(ep) if ep else None)
    if not out:
        sys.exit('不知道成片放哪：频道档案（单条影片是集卡“本片设置”）的“交付.成片目录”还空着。先问用户，或用 --out 指定文件。')
    if out.exists() and not ns.force:
        sys.exit(f'{out} 已经有了，不覆盖（成片可能是用户确认过的）。换个文件名，或确认要覆盖再加 --force。')
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f'出片：{out}（质量 {ns.quality}；整片要几分钟，跑完会打印结果）', flush=True)
    code = hf(['render', str(prj), '-o', str(out), '-q', ns.quality, '--no-best-effort'], cwd=prj)
    if code == 0 and out.exists():
        print(f'成片：{out}')
        print(f'下一步：{PY} tools/check.py "{out}"')
    return code


def cmd_xml(ns):
    import nle_export
    ep, prj = resolve(ns.dir)
    ns.dir = str(ep or prj)
    return nle_export.main(ns)


def cmd_source(ns):
    import nle_export
    ep, prj = resolve(ns.dir)
    key, exists = nle_export.asset_key(prj, ns.asset)
    if not key or not exists:
        sys.exit(f'工程里没有这个素材：{ns.asset}（写工程里的路径，如 assets/video/a.mp4，或它的完整路径；原片写在 --src）')
    if ns.src and not Path(os.path.expanduser(ns.src)).exists():
        sys.exit(f'找不到原片：{ns.src}')
    speed = json.loads(ns.speed) if ns.speed and ns.speed.lstrip().startswith('[') else (float(ns.speed) if ns.speed else None)
    key, row = nle_export.register(prj, key, src=str(Path(os.path.expanduser(ns.src)).resolve()) if ns.src else None,
                                   **{'in': ns.in_, 'speed': speed, 'zoom': ns.zoom, 'cx': ns.cx, 'cy': ns.cy,
                                      'note': ns.note, 'role': ns.role, 'skip': True if ns.skip else None})
    print(f'已登记 {key}：{json.dumps(row, ensure_ascii=False)}')
    return 0


def cmd_path(ns):
    _, prj = resolve(ns.dir, must_exist=False)
    print(prj)
    return 0


def cmd_hf(ns):
    _, prj = resolve(ns.dir)
    return hf(ns.args, cwd=prj)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='kv.py project', description='工程（集目录里的 project/）', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new'); p.add_argument('dir'); p.add_argument('--size', default='1080x1920'); p.add_argument('--fps', type=int, default=30); p.add_argument('--duration', type=float, default=10); p.add_argument('--title'); p.set_defaults(fn=cmd_new)
    p = sub.add_parser('import'); p.add_argument('dir'); p.add_argument('files', nargs='+'); p.add_argument('--dir', dest='sub', metavar='子目录'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_import)
    p = sub.add_parser('versions'); p.add_argument('dir'); p.add_argument('--limit', type=int, default=20); p.set_defaults(fn=cmd_versions)
    p = sub.add_parser('begin'); p.add_argument('dir'); p.add_argument('label'); p.add_argument('--who', default='助手'); p.set_defaults(fn=cmd_begin)
    p = sub.add_parser('end'); p.add_argument('dir'); p.add_argument('--who', default='助手'); p.set_defaults(fn=cmd_end)
    p = sub.add_parser('undo'); p.add_argument('dir'); p.add_argument('entry', nargs='?'); p.set_defaults(fn=cmd_undo)
    p = sub.add_parser('restore'); p.add_argument('dir'); p.add_argument('entry'); p.set_defaults(fn=cmd_restore)
    p = sub.add_parser('export'); p.add_argument('dir'); p.add_argument('--out'); p.add_argument('--quality', default='delivery', choices=['delivery', 'looks', 'draft', 'standard', 'high']); p.add_argument('--force', action='store_true'); p.set_defaults(fn=cmd_export)
    p = sub.add_parser('xml'); p.add_argument('dir'); p.add_argument('--out'); p.add_argument('--resolve', action='store_true', help='素材起点用文件里的时间码（达芬奇）'); p.set_defaults(fn=cmd_xml)
    p = sub.add_parser('source'); p.add_argument('dir'); p.add_argument('asset'); p.add_argument('--src'); p.add_argument('--in', dest='in_', type=float)
    p.add_argument('--speed', help='倍数，或 [[0,0.8],[1,1.6]] 这样的变速曲线'); p.add_argument('--zoom', type=float); p.add_argument('--cx', type=float); p.add_argument('--cy', type=float)
    p.add_argument('--note'); p.add_argument('--role', choices=['shot', 'fx']); p.add_argument('--skip', action='store_true'); p.set_defaults(fn=cmd_source)
    p = sub.add_parser('path'); p.add_argument('dir'); p.set_defaults(fn=cmd_path)
    ns = ap.parse_args(argv)
    return ns.fn(ns)


def hf_main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print('用法：python3 tools/kv.py hf <集目录或工程目录> <引擎命令和参数>...\n例：kv.py hf <集> check；kv.py hf <集> snapshot --at 12；kv.py hf <集> add <零件名>\n引擎命令清单：kv.py hf <集> --help')
        return 0
    ns = argparse.Namespace(dir=argv[0], args=argv[1:])
    return cmd_hf(ns)


if __name__ == '__main__':
    sys.exit(main())
