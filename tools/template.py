#!/usr/bin/env python3
"""模板库：搜模板、看模板、把模板放进本集工程。只用标准库。

模板放在 library/templates/<模板id>/：meta.json 是名字、说明、画幅等信息，source/ 是文件。有两种：
  可直接套用：带完整工程（source/ 里的 index.html 等文件）。use 会把工程文件复制进本集工程目录。
  动效参考：只有动效说明（source/motion.md）、参考图和演示，没有现成工程。照着说明在本集工程里做；use 只打印该读哪些文件。

用法：
  python3 tools/template.py search [关键词 ...] [--size 竖|横|方] [--editable] [--top 20] [--json]
  python3 tools/template.py show <模板id>
  python3 tools/template.py use <模板id> <集目录或工程目录> [--force]
剪辑台里也能翻：打开剪辑台后访问 /kv/templates（首页顶上“模板库”）。
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'library' / 'templates'


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text('utf-8'))
    except (OSError, ValueError):
        return default


def cover_of(src):
    for pat in ('poster.*', 'assets/reference-1.*', 'assets/reference-*.*'):
        hit = sorted(src.glob(pat))
        if hit:
            return hit[0]
    return None


def load_one(d):
    src = d / 'source'
    m = read_json(d / 'meta.json', {}) or {}
    en = m.get('en') or {}
    files = m.get('files') or []
    editable = bool(m.get('editable')) or (src / 'index.html').exists()
    words = ' '.join(str(x) for x in [m.get('name'), m.get('summary'), m.get('style'), m.get('uses'), *(m.get('tags') or []),
                                       en.get('name'), en.get('summary')] if x)
    cover = cover_of(src)
    return {
        'id': d.name, 'name': m.get('name') or d.name, 'summary': m.get('summary', ''),
        'style': m.get('style', ''), 'uses': m.get('uses', ''),
        'width': m.get('width'), 'height': m.get('height'), 'editable': editable, '_files': files,
        'cover': str(cover.relative_to(LIB)) if cover else None,
        'motion': str((src / 'motion.md').relative_to(ROOT)) if (src / 'motion.md').exists() else None,
        'preview': str((src / 'preview.html').relative_to(LIB)) if (src / 'preview.html').exists() else None,
        '_words': words.lower(),
    }


def load_all():
    if not LIB.is_dir():
        sys.exit(f'没有模板库：{LIB}。模板库随 Kvideo 发布，可能被删了：让助手用 kv.py repair 还原。')
    return [load_one(d) for d in sorted(LIB.iterdir()) if d.is_dir() and (d / 'source').is_dir()]


def shape(t):
    w, h = t.get('width') or 0, t.get('height') or 0
    if not w or not h:
        return '?'
    r = w / h
    return '竖' if r < 0.9 else '横' if r > 1.1 else '方'


def find(tid):
    d = LIB / tid
    if not (d / 'source').is_dir():
        hits = [x for x in LIB.iterdir() if x.is_dir() and x.name.startswith(tid)] if LIB.is_dir() else []
        if len(hits) != 1:
            sys.exit(f'没有这个模板：{tid}（用 search 找 id；id 可以只写开头几位）')
        d = hits[0]
    return load_one(d), d


def cmd_search(ns):
    rows = load_all()
    words = [w.lower() for w in ns.words]
    out = []
    for t in rows:
        if ns.editable and not t['editable']:
            continue
        if ns.size and shape(t) != ns.size:
            continue
        score = sum(t['_words'].count(w) for w in words) if words else 1
        if words and not all(w in t['_words'] for w in words):
            score = score * 0.3 if score else 0
        if score:
            out.append((score, t))
    out.sort(key=lambda x: (-x[0], x[1]['id']))
    out = [t for _, t in out[:ns.top]]
    if ns.json:
        print(json.dumps([{k: v for k, v in t.items() if not k.startswith('_')} for t in out], ensure_ascii=False, indent=1))
        return 0
    if not out:
        print('没找到。换个说法，或者不带关键词看全部。')
        return 0
    for t in out:
        print(f"{t['id'][:15]:15}  {'可套用' if t['editable'] else '动效参考'}  {shape(t)} {t['width']}×{t['height']}  {t['name']}")
        if t['summary']:
            print(' ' * 17 + t['summary'][:70])
    print(f'\n共 {len(out)} 个。看详情：python3 tools/template.py show <id>')
    return 0


def cmd_show(ns):
    t, d = find(ns.id)
    print(f"{t['name']}（{t['id']}）")
    print(f"  类型：{'可直接套用（有现成工程）' if t['editable'] else '动效参考（没有现成工程，照说明做）'}")
    print(f"  画幅：{t['width']}×{t['height']}（{shape(t)}）")
    for k, label in (('summary', '说明'), ('style', '风格'), ('uses', '适合')):
        if t[k]:
            print(f'  {label}：{t[k]}')
    if t['motion']:
        print(f"  动效说明：{ROOT / t['motion']}")
    refs = sorted((d / 'source' / 'assets').glob('reference-*.*'))
    if refs:
        print(f'  参考图：{refs[0].parent}/reference-1…{len(refs)}')
    if t['preview']:
        print(f"  演示页：{LIB / t['preview']}（剪辑台的模板库里点开看效果）")
    print(f"  放进工程：python3 tools/template.py use {t['id']} <工程目录>")
    return 0


def cmd_use(ns):
    t, d = find(ns.id)
    prj = Path(ns.project).expanduser().resolve()
    if (prj / 'README.md').exists():  # 给的是集目录：放进它的 project/
        prj = prj / 'project'
    if not t['editable']:
        print(f"“{t['name']}”是动效参考，没有现成工程，不往工程里放文件。照这些做：")
        print(f"  1. 读动效说明：{ROOT / t['motion']}" if t['motion'] else '  1. 看演示页')
        print(f"  2. 看参考图：{d / 'source' / 'assets'}")
        print('  3. 在本集工程里按说明的节奏、构图、动作重做，文字和素材换成本集的。')
        return 0
    if (prj / 'index.html').exists() and not ns.force:
        print(f'{prj} 里已经有 index.html。套模板会覆盖它：确认要覆盖就加 --force；只想借一部分，就手动从 {d / "source"} 复制需要的文件。', file=sys.stderr)
        return 2
    prj.mkdir(parents=True, exist_ok=True)
    src = d / 'source'
    skip = {'registry-item.json', 'poster.jpg', 'preview.html', 'manifest.json', 'motion.md'}
    if t['_files']:  # meta.json 列了工程文件：只复制这些
        picks = [src / f for f in t['_files'] if not Path(f).is_absolute() and '..' not in Path(f).parts]
    else:
        picks = [f for f in src.rglob('*') if f.is_file() and f.relative_to(src).parts[0] not in ('demos', 'viewer')
                 and str(f.relative_to(src)) not in skip]
    n = 0
    for f in picks:
        if not f.is_file():
            continue
        rel = f.relative_to(src)
        (prj / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, prj / rel)
        n += 1
    print(f"已把“{t['name']}”的工程放进 {prj}（{n} 个文件）。画幅 {t['width']}×{t['height']}：和本片不一样就改 index.html 根元素的 data-width / data-height 再调排版。")
    if t['motion']:
        print(f"动效说明：{ROOT / t['motion']}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='模板库：search / show / use', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('search'); p.add_argument('words', nargs='*'); p.add_argument('--size', choices=['竖', '横', '方']); p.add_argument('--editable', action='store_true'); p.add_argument('--top', type=int, default=20); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_search)
    p = sub.add_parser('show'); p.add_argument('id'); p.set_defaults(fn=cmd_show)
    p = sub.add_parser('use'); p.add_argument('id'); p.add_argument('project'); p.add_argument('--force', action='store_true'); p.set_defaults(fn=cmd_use)
    ns = ap.parse_args(argv)
    return ns.fn(ns)


if __name__ == '__main__':
    sys.exit(main())
