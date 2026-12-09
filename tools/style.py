#!/usr/bin/env python3
"""新建和检查风格包。只用标准库。规范见 docs/风格包规范.md。

  python3 tools/style.py new <包名> [--engine hyperframes]   在 styles/<包名>/ 建骨架（已有不覆盖）
  python3 tools/style.py fork <来源包> <新包名>              把一个包（如 cn-knowledge）复制成自己的包，之后只改自己的，不碰来源
  python3 tools/style.py check <包名或路径>                    官方清单检查 + 必备文件、章节、引擎目录（只警告，不拦制作）
"""
import argparse, json, re, shutil, subprocess, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / 'styles'
TPL = ROOT / 'templates' / '风格包'
CLI = ROOT / 'tools' / 'motion-package' / 'cli.mjs'

REQUIRED_FILES = ['motion-package.json', 'DESIGN.md', 'MOTION.md', 'SKILL.md', 'README.md', 'LICENSE']
# 文件 -> [(章节名, 标题里要出现的关键词之一)]
CHAPTERS = {
    'DESIGN.md': [('定位', ['定位', '一句话']), ('配色', ['配色', '色彩']), ('字体', ['字体']), ('字幕', ['字幕']),
                  ('版式/安全区', ['版式', '版面', '安全区']), ('不挡脸', ['不挡脸', '脸']), ('真实性', ['真实性'])],
    'MOTION.md': [('节奏', ['节奏']), ('转场', ['转场']), ('音效', ['音效', '声音']), ('自查', ['自查', '审片']),
                  ('已验证范围和限制', ['验证', '限制'])],
}


def headings(path):
    # 只看二级以下标题：文件开头的一级总标题常常罗列各章名（如“…字幕与标注”），不能算章节
    return [m.group(1) for m in re.finditer(r'^#{2,6}\s+(.*)$', path.read_text('utf-8'), re.M)]


def section(path, kws):
    """返回标题含关键词的第一个小节正文（到下一个同级或更高标题为止）。"""
    t = path.read_text('utf-8')
    for m in re.finditer(r'^(#{1,6})\s+(.*)$', t, re.M):
        if any(k in m.group(2) for k in kws):
            rest = t[m.end():]
            n = re.search(r'^#{1,%d}\s' % len(m.group(1)), rest, re.M)
            return rest[:n.start()] if n else rest
    return ''


def resolve(arg):
    p = Path(arg)
    if p.is_dir():
        return p
    return STYLES / arg


def run_cli(cmd, pkg):
    if not CLI.is_file():
        return None, '没有找到 tools/motion-package/cli.mjs，跳过清单检查。'
    try:
        r = subprocess.run(['node', str(CLI), cmd, str(pkg)], capture_output=True, text=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return None, f'node 运行不了（{e}），跳过清单检查。'
    try:
        return json.loads(r.stdout), ''
    except ValueError:
        return None, (r.stdout or r.stderr).strip()[:200]


def cmd_new(ns):
    name = ns.name.strip()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name):
        print('包名只用小写字母、数字、短横线，例如 my-vlog。', file=sys.stderr); return 2
    if name.startswith('cn-'):
        print('cn- 开头是项目自带的默认风格包，会随更新被覆盖。换个名字。', file=sys.stderr); return 2
    dest = STYLES / name
    if dest.exists():
        print(f'已经有这个风格包了，没有覆盖：{dest}', file=sys.stderr); return 2
    if not TPL.is_dir():
        print(f'找不到模板：{TPL}', file=sys.stderr); return 2
    engine = ns.engine
    dest.mkdir(parents=True)
    for f in ['DESIGN.md', 'MOTION.md', 'SKILL.md', 'README.md', 'LICENSE']:
        (dest / f).write_text((TPL / f).read_text('utf-8').replace('{name}', name), 'utf-8')
    (dest / 'integration' / engine).mkdir(parents=True)
    (dest / 'integration' / engine / 'INTEGRATION.md').write_text(
        (TPL / 'INTEGRATION.md').read_text('utf-8').replace('{name}', name).replace('{engine}', engine), 'utf-8')
    files = [{'path': p.relative_to(dest).as_posix(), 'role': r, 'sha256': '0' * 64} for p, r in [
        (dest / 'DESIGN.md', 'design'), (dest / 'LICENSE', 'license'), (dest / 'MOTION.md', 'motion'),
        (dest / 'README.md', 'documentation'), (dest / 'SKILL.md', 'skill'),
        (dest / 'integration' / engine / 'INTEGRATION.md', 'documentation')]]
    manifest = {'specVersion': '0.2', 'name': name, 'version': '0.1.0', 'description': f'{name} 风格包（待填写）',
                'license': 'LicenseRef-All-Rights-Reserved', 'licenseFile': 'LICENSE', 'motion': 'MOTION.md',
                'design': {'path': 'DESIGN.md', 'format': 'markdown'}, 'skill': 'SKILL.md', 'tags': ['custom'], 'files': files}
    (dest / 'motion-package.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    res, why = run_cli('lock', dest)
    print(f'已建：{dest}')
    print('下一步：按 docs/风格包规范.md 填 DESIGN.md、MOTION.md、SKILL.md、README.md、LICENSE，'
          f'加了文件要在 motion-package.json 的 files 里登记；改完运行 node tools/motion-package/cli.mjs lock styles/{name}，再 python3 tools/style.py check {name}。')
    if res is None:
        print('（清单哈希还没刷新：' + why + '）')
    return 0


def cmd_fork(ns):
    src, name = STYLES / ns.source, ns.name.strip()
    if not (src / 'motion-package.json').is_file():
        print(f'找不到来源风格包：{src}', file=sys.stderr); return 2
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name) or name.startswith('cn-'):
        print('新包名只用小写字母、数字、短横线，不能用 cn- 开头（那是随项目更新的默认包）。', file=sys.stderr); return 2
    dest = STYLES / name
    if dest.exists():
        print(f'已经有这个风格包了，没有覆盖：{dest}', file=sys.stderr); return 2
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns('.DS_Store'))
    m = json.loads((dest / 'motion-package.json').read_text('utf-8'))
    old_name, old_ver = m['name'], m.get('version', '?')
    m['name'] = name
    m['version'] = '0.1.0'
    m['description'] = f"{name}：基于 {old_name} {old_ver} 派生的自己的风格包。" + m.get('description', '')
    m['files'].append({'path': '派生记录.md', 'role': 'documentation', 'sha256': '0' * 64})
    (dest / '派生记录.md').write_text(
        f"# 派生记录\n\n- 来源：{old_name} {old_ver}（{datetime.now().strftime('%Y-%m-%d')} 派生）\n"
        f"- 来源包随 Kvideo 更新，这个包不会跟着变；要借来源的新内容，让助手对比两边再决定改哪里。\n"
        f"- 来源的版权声明见 LICENSE；这个包只用于自己做视频，别人要用先看 LICENSE。\n\n## 我改了什么\n\n（每次改动写一行：日期、改了什么、为什么。）\n", 'utf-8')
    (dest / 'motion-package.json').write_text(json.dumps(m, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    for f in ('SKILL.md',):  # SKILL.md 的 name 要和包名一致
        fp = dest / f
        if fp.is_file():
            fp.write_text(re.sub(r'^name:\s*.*$', f'name: {name}', fp.read_text('utf-8'), count=1, flags=re.M), 'utf-8')
    res, why = run_cli('lock', dest)
    print(f'已派生：{dest}（来源 {old_name} {old_ver}）')
    print('下一步：1) 频道档案的“风格包”改成 styles/' + name + '；2) 之后的调整只改这个包，改完 node tools/motion-package/cli.mjs lock styles/' + name + '；3) 改动记进派生记录.md。')
    if res is None:
        print('（清单哈希还没刷新：' + why + '）')
    return 0


def cmd_check(ns):
    pkg = resolve(ns.name)
    if not pkg.is_dir():
        print(f'找不到风格包：{pkg}', file=sys.stderr); return 2
    warn = []
    res, why = run_cli('check', pkg)
    if res is None:
        warn.append(why)
    elif not res.get('ok'):
        warn.append('官方清单检查没过：' + str(res.get('error') or res.get('errors'))[:300] + '（改过文件后先 lock）')
    for f in REQUIRED_FILES:
        if not (pkg / f).is_file():
            warn.append(f'缺文件：{f}')
    eng = pkg / 'integration'
    if not eng.is_dir() or not any(d.is_dir() for d in eng.iterdir()):
        warn.append('integration/ 下至少要有一个引擎目录（如 integration/hyperframes/）')
    for f, items in CHAPTERS.items():
        if not (pkg / f).is_file():
            continue
        hs = headings(pkg / f)
        for label, kws in items:
            if not any(k in h for h in hs for k in kws):
                warn.append(f'{f} 缺章节：{label}')
    d = pkg / 'DESIGN.md'
    if d.is_file():
        body = section(d, ['字幕'])
        if body and not re.search(r'1150|1380|60%|72%|画面高度|位置', body):
            warn.append('DESIGN.md 的“字幕”没写位置：默认按 1080×1920 的 y 1150–1380（画面高度约 60%–72%），偏离要写理由')
    for f in ('DESIGN.md', 'MOTION.md', 'SKILL.md', 'README.md'):
        if (pkg / f).is_file() and ('（' in (pkg / f).read_text('utf-8') and re.search(r'^\s*[|-].*\|\s*\|\s*\|', (pkg / f).read_text('utf-8'), re.M)):
            warn.append(f'{f} 里还有没填的空表格行')
    if warn:
        print(f'{pkg.name}：{len(warn)} 项要注意（只是提醒，不拦制作）')
        for w in warn:
            print('  - ' + w)
    else:
        print(f'{pkg.name}：必备文件、章节、引擎目录都齐，清单检查通过。（内容好不好还要看实际做出来的片子）')
    return 0


def main():
    ap = argparse.ArgumentParser(description='新建和检查风格包', epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new'); p.add_argument('name'); p.add_argument('--engine', default='hyperframes'); p.set_defaults(fn=cmd_new)
    p = sub.add_parser('fork'); p.add_argument('source'); p.add_argument('name'); p.set_defaults(fn=cmd_fork)
    p = sub.add_parser('check'); p.add_argument('name'); p.set_defaults(fn=cmd_check)
    ns = ap.parse_args()
    return ns.fn(ns)


if __name__ == '__main__':
    sys.exit(main())
