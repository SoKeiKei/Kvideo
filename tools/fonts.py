#!/usr/bin/env python3
"""字体库：查字体、下字体、登记自己的字体、给工程定默认字体。

  python3 tools/fonts.py list [--tone 财经] [--kind cn|en] [--have]   有哪些字体（--have 只看已下载）
  python3 tools/fonts.py show <id>                                     一款字体的详情
  python3 tools/fonts.py get <id> [<id> ...]                           下载到 local/fonts/（只下一次）
  python3 tools/fonts.py add <字体文件> --id <英文id> --name <名字> [--kind cn|en] [--tone 财经,带货] [--note 授权说明]
                                                                       登记自己的字体（复制到 local/fonts/）
  python3 tools/fonts.py use <集目录或工程> 标题=<id> 英文=<id> ...       这条片的默认字体（写进 project/fonts.json）
  python3 tools/fonts.py use <集目录或工程> --show                       看这条片现在用哪些字体

字体清单（随项目分发）：templates/字体/字体清单.json；自己登记的：local/fonts/我的字体.json。
镜头配方怎么用字体，见 templates/配方/README.md 的“字体”。
"""
import argparse, io, json, re, shutil, sys, tarfile, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'templates' / '字体' / '字体清单.json'
STORE = ROOT / 'local' / 'fonts'
MINE = STORE / '我的字体.json'
REGISTRIES = ['https://registry.npmjs.org', 'https://registry.npmmirror.com']

# 配方里的字体“角色”：配方用的字体名 → 用户写法
ROLES = {
    'KVHeavy': ['标题', 'title', 'heavy'],
    'KVBold': ['正文', 'body', 'bold'],
    'KVRegular': ['细体', 'regular'],
    'KVSerif': ['宋体', 'serif', '文艺'],
    'KVCute': ['可爱', 'cute'],
    'KVEn': ['英文', 'en'],
}
ROLE_OF = {alias: fam for fam, al in ROLES.items() for alias in al + [fam, fam.lower()]}
# 没换字体时，各角色默认用的字（算“一条片用了几种字体”用）
DEFAULT_FACE = {'KVHeavy': '思源黑体', 'KVBold': '思源黑体', 'KVRegular': '思源黑体', 'KVSerif': '思源宋体',
                'KVCute': '站酷庆科黄油体', 'KVEn': 'Anton', 'KVSmiley': '得意黑'}


def load_catalog():
    out = {}
    for f in (CATALOG, MINE):
        if f.exists():
            for e in json.loads(f.read_text(encoding='utf-8')).get('fonts', []):
                e = dict(e); e['mine'] = f == MINE; out[e['id']] = e
    return out


def role_family(name):
    fam = ROLE_OF.get(name) or ROLE_OF.get(name.lower())
    if not fam:
        sys.exit(f'不认识的字体角色：{name}（可用：' + '、'.join(a[0] for a in ROLES.values()) + '）')
    return fam


def have(fid):
    d = STORE / fid
    return d.is_dir() and any(d.iterdir())


def _fetch(url, timeout=120):
    req = urllib.request.Request(url, headers={'User-Agent': 'kvideo-fonts'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _npm_tarball(pkg, version=None):
    last = None
    for reg in REGISTRIES:
        try:
            meta = json.loads(_fetch(f'{reg}/{pkg}/{version or "latest"}', 30))
            url = meta['dist']['tarball']
            if 'npmmirror' in reg:
                url = url.replace('https://registry.npmjs.org', reg)
            return _fetch(url, 300)
        except Exception as e:   # 换下一个源
            last = e
    raise RuntimeError(f'下载 {pkg} 失败：{last}')


def get(fid, cat=None, quiet=False):
    """确保字体在 local/fonts/<id>/ 里，返回目录。"""
    cat = cat or load_catalog()
    e = cat.get(fid)
    if not e:
        sys.exit(f'字体清单里没有 {fid}（python3 tools/fonts.py list 查看；自己的字体用 add 登记）')
    d = STORE / fid
    if have(fid):
        return d
    src = e.get('source', {})
    tmp = STORE / f'.{fid}.part'
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    try:
        if 'bundled' in src:      # 项目自带（风格包里的字体）
            p = ROOT / src['bundled']
            if not p.exists():
                raise RuntimeError(f'找不到项目自带的字体文件 {src["bundled"]}')
            shutil.copy2(p, tmp / p.name)
        elif 'npm' in src:
            if not quiet:
                print(f'下载 {e["name"]}（{src["npm"]}）…', flush=True)
            tb = tarfile.open(fileobj=io.BytesIO(_npm_tarball(src['npm'], src.get('version'))), mode='r:gz')
            want = 'package/' + src.get('dir', '').strip('/') if src.get('dir') else None
            got = 0
            for m in tb.getmembers():
                if not m.isfile():
                    continue
                name = m.name
                if src.get('file'):
                    if name != 'package/' + src['file']:
                        continue
                    out = tmp / Path(name).name
                else:
                    if not want or not name.startswith(want + '/'):
                        continue
                    rel = name[len(want) + 1:]
                    if '/' in rel or not re.search(r'\.(woff2?|ttf|otf|css)$', rel):
                        continue
                    out = tmp / rel
                out.write_bytes(tb.extractfile(m).read()); got += 1
            if not got:
                raise RuntimeError(f'{src["npm"]} 里没找到字体文件（{src.get("file") or src.get("dir")}）')
        else:
            raise RuntimeError(f'{fid} 没写下载来源')
        if d.exists():
            shutil.rmtree(d)
        tmp.rename(d)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not quiet:
        print(f'好了：{e["name"]} → {d.relative_to(ROOT) if d.is_relative_to(ROOT) else d}（{sum(f.stat().st_size for f in d.iterdir()) / 1e6:.1f} MB）')
    return d


def faces(fid, family, rel_dir):
    """这款字体在 CSS 里的 @font-face 规则（字体名换成 family，路径指向工程里的 rel_dir）。"""
    d = STORE / fid
    css = d / 'result.css'
    out = []
    if css.exists():          # 中文网字计划：按字符分了很多小包，result.css 写着每包管哪些字
        for block in re.findall(r'@font-face\s*\{[^}]*\}', css.read_text(encoding='utf-8')):
            b = re.sub(r'font-family:\s*[^;]+;', f"font-family:'{family}';", block)
            b = re.sub(r'url\(\s*["\']?\.?/?([^"\')]+)["\']?\s*\)', lambda m: f"url('{rel_dir}/{Path(m.group(1)).name}')", b)
            b = re.sub(r'font-display:\s*\w+;?', '', b).replace('{', '{font-display:block;', 1)
            b = re.sub(r'font-weight:\s*[^;]+;', '', b)   # 不分粗细：配方只用常规粗细
            out.append(re.sub(r'\s+', ' ', b))
    else:
        for f in sorted(d.iterdir()):
            if f.suffix.lower() in ('.woff2', '.woff', '.ttf', '.otf'):
                out.append(f"@font-face {{ font-family:'{family}'; src:url('{rel_dir}/{f.name}'); font-display:block; }}")
                break
    if not out:
        sys.exit(f'local/fonts/{fid}/ 里没有字体文件，删掉这个目录再 get 一次')
    return out


def copy_to_project(fid, prj):
    """字体放进工程 assets/fonts/<id>/，返回相对路径。"""
    src = get(fid)
    dst = prj / 'assets' / 'fonts' / fid
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst)
    return f'assets/fonts/{fid}'


def project_dir(arg):
    p = Path(arg).expanduser().resolve()
    if (p / 'project' / 'index.html').exists() or ((p / 'project').is_dir() and (p / 'README.md').exists()):
        p = p / 'project'
    return p


def project_fonts(prj):
    f = prj / 'fonts.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}


# ── 命令
def cmd_list(a):
    cat = load_catalog()
    rows = [e for e in cat.values() if (not a.kind or e.get('kind') == a.kind) and (not a.tone or any(a.tone in t for t in e.get('tones', []))) and (not a.have or have(e['id']))]
    if not rows:
        print('没有符合的字体'); return
    for kind, title in (('cn', '中文'), ('en', '英文')):
        rs = [e for e in rows if e.get('kind', 'cn') == kind]
        if not rs:
            continue
        print(f'\n## {title}（{len(rs)}）')
        for e in rs:
            mark = '✓' if have(e['id']) else ' '
            print(f'{mark} {e["id"]:<18} {e["name"]:<12} {"／".join(e.get("tones", [])):<20} {e.get("look", "")}' + ('  [自己的]' if e.get('mine') else ''))
    print('\n✓ = 已下载。挑字体：python3 tools/fonts.py show <id>；下载：get <id>')


def cmd_show(a):
    e = load_catalog().get(a.id)
    if not e:
        sys.exit(f'没有 {a.id}')
    for k, lab in (('name', '名字'), ('kind', '类型'), ('tones', '适合'), ('roles', '用作'), ('look', '样子'), ('license', '授权'), ('home', '出处')):
        if e.get(k):
            v = e[k]; print(f'{lab}：{"、".join(v) if isinstance(v, list) else v}')
    print('已下载：' + ('是，local/fonts/' + a.id if have(a.id) else '否'))


def cmd_get(a):
    cat = load_catalog()
    for fid in a.ids:
        try:
            get(fid, cat)
        except Exception as ex:   # 一个失败不影响别的
            print(f'✗ {fid}：{ex}')


def cmd_add(a):
    src = Path(a.file).expanduser().resolve()
    if not src.exists() or src.suffix.lower() not in ('.ttf', '.otf', '.woff', '.woff2'):
        sys.exit('要一个 .ttf / .otf / .woff / .woff2 字体文件')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', a.id):
        sys.exit('--id 用小写英文、数字和减号，例如 fz-lanting-heavy')
    data = json.loads(MINE.read_text(encoding='utf-8')) if MINE.exists() else {'fonts': []}
    data['fonts'] = [e for e in data['fonts'] if e['id'] != a.id]
    data['fonts'].append({'id': a.id, 'name': a.name, 'kind': a.kind, 'tones': [t for t in (a.tone or '').split(',') if t],
                          'roles': [], 'look': a.look or '', 'license': a.note or '自己的字体，授权自己确认', 'source': {'mine': src.name}})
    d = STORE / a.id
    shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
    shutil.copy2(src, d / src.name)
    MINE.parent.mkdir(parents=True, exist_ok=True)
    MINE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'登记好了：{a.name}（{a.id}），文件复制到 local/fonts/{a.id}/')


def cmd_use(a):
    prj = project_dir(a.project)
    if not (prj / 'index.html').exists():
        sys.exit(f'不是工程目录：{prj}')
    cur = project_fonts(prj)
    if a.show or not a.pairs:
        names = load_catalog()
        print('这条片的默认字体（没写的角色用配方自带的字）：')
        for fam, al in ROLES.items():
            fid = cur.get(fam)
            print(f'  {al[0]:<4} {(names.get(fid, {}).get("name", fid) + "（" + fid + "）") if fid else "默认：" + DEFAULT_FACE[fam]}')
        return
    cat = load_catalog()
    for p in a.pairs:
        if '=' not in p:
            sys.exit(f'写成 角色=字体id，例如 标题=ysbth：{p}')
        k, v = p.split('=', 1)
        fam = role_family(k.strip())
        v = v.strip()
        if v in ('', '默认', 'default'):
            cur.pop(fam, None); continue
        if v not in cat:
            sys.exit(f'字体清单里没有 {v}')
        get(v, cat)
        cur[fam] = v
    (prj / 'fonts.json').write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'写好了 {prj / "fonts.json"}。之后 recipe.py add 的镜头默认用这些字体；已经生成的镜头要 --force 重新 add 才会换。')


def main():
    ap = argparse.ArgumentParser(description='字体库')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('list'); p.add_argument('--tone'); p.add_argument('--kind', choices=['cn', 'en']); p.add_argument('--have', action='store_true'); p.set_defaults(f=cmd_list)
    p = sub.add_parser('show'); p.add_argument('id'); p.set_defaults(f=cmd_show)
    p = sub.add_parser('get'); p.add_argument('ids', nargs='+'); p.set_defaults(f=cmd_get)
    p = sub.add_parser('add'); p.add_argument('file'); p.add_argument('--id', required=True); p.add_argument('--name', required=True)
    p.add_argument('--kind', choices=['cn', 'en'], default='cn'); p.add_argument('--tone'); p.add_argument('--look'); p.add_argument('--note'); p.set_defaults(f=cmd_add)
    p = sub.add_parser('use'); p.add_argument('project'); p.add_argument('pairs', nargs='*'); p.add_argument('--show', action='store_true'); p.set_defaults(f=cmd_use)
    a = ap.parse_args(); a.f(a)


if __name__ == '__main__':
    main()
