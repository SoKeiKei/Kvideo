#!/usr/bin/env python3
"""定制包（专属内容包）：装、升级、卸载、列出。只用标准库。由 update.py 调用，用户和助手不直接跑这个文件。

  python3 tools/update.py check <包.zip>             zip 里是 pack.json 时按定制包检查（不改文件）
  python3 tools/update.py apply <包.zip> [--overwrite 路径 ...] [--claim] [--dry-run]
  python3 tools/update.py packs                       列出本机装了哪些定制包
  python3 tools/update.py remove-pack <包名> [--dry-run]

定制包是什么：作者给某个客户（或一批客户、或所有 VIP）做的内容，主要是风格包和模板。
  - 只写进用户自己的目录（见 ROOT_RULES），不改程序、不碰系统文件、不碰作品和素材；
  - 有自己的名字（pack_id）和版本号，和 Kvideo 版本无关；
  - 本机记账 local/专属包/<pack_id>.json：装的是哪个版本、每个文件的校验值。升级时用它判断用户改过哪些文件。

包的结构：pack.json（清单）、pack.sig（作者签名）、更新说明.md、files/<路径>。每个版本都带全量文件（不是差量），
本机按账本算出要新增、覆盖、删除哪些。

pack.json 里管“谁能装”的两项（都是软限制：真正卡住的是服务器只把包发给对的码）：
  for: ["C0001", ...]    只给这些客户（本机服务凭证里的客户编号要对得上）；没有这一项 = 不限客户
  requires_vip: true     要 VIP 在期内（VIP 到期日不早于包的发布日期）
"""
import hashlib, json, re, shutil, sys, zipfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kv  # noqa: E402
import kvsign  # noqa: E402
import service  # noqa: E402

def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


PACK_ID_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,40}$')
# 定制包能“占用”的目录（root 必须正好是其中一种）。系统默认风格包 cn-*、系统 skill kvideo*、档案模板 _* 都不行。
ROOT_RULES = [
    (re.compile(r'^styles/(?!cn-)[^/._][^/]*/$'), '自己的风格包'),
    (re.compile(r'^channels/(?!_|单条影片/)[^/.][^/]*/$'), '频道目录'),
    (re.compile(r'^channels/(?!_|单条影片/)[^/.][^/]*/(?!素材/)[^/.][^/]*/$'), '频道里的子目录'),
    (re.compile(r'^voices/[^/._][^/]*/$'), '声线档案'),
    (re.compile(r'^\.claude/skills/(?!kvideo)[^/._][^/]*/$'), '专属 skill'),
    (re.compile(r'^local/(gen_services|voice_engines)/[^/._][^/]*/$'), '接入的生成或配音服务'),
]
# 就算在占用目录里也不许写：频道档案、频道素材库（用户的东西）
FORBIDDEN_IN_CHANNEL = re.compile(r'^channels/[^/]+/(profile\.json|素材/)')


def ledger_dir():
    return kv.ROOT / 'local' / '专属包'


def ledger_path(pid):
    return ledger_dir() / f'{pid}.json'


def read_ledger(pid):
    return kv.read_json(ledger_path(pid), None)


def all_ledgers():
    d = ledger_dir()
    out = []
    for p in sorted(d.glob('*.json')) if d.is_dir() else []:
        led = kv.read_json(p, None)
        if isinstance(led, dict) and led.get('pack_id'):
            out.append(led)
    return out


def ver_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split('.'))
    except ValueError:
        return None


def root_ok(root):
    return any(rx.match(root) for rx, _ in ROOT_RULES)


def path_problem(rel, roots):
    """定制包里的一个文件路径能不能写。返回 None 或原因。"""
    p = PurePosixPath(rel)
    if not rel or p.is_absolute() or '..' in p.parts or '\\' in rel:
        return f'路径不合法：{rel}'
    if not any(rel.startswith(r) for r in roots):
        return f'{rel} 不在这个包声明的目录里'
    if FORBIDDEN_IN_CHANNEL.match(rel):
        return f'{rel} 是频道档案或素材库，定制包不能改'
    return None


def validate_meta(meta):
    """作者打包和客户安装都用的格式检查。返回问题列表。"""
    probs = []
    pid = meta.get('pack_id')
    if not isinstance(pid, str) or not PACK_ID_RE.match(pid):
        probs.append(f'包名 pack_id 不合法：{pid!r}（小写字母、数字、横杠，2–41 个字符）')
    if not ver_tuple(meta.get('version')):
        probs.append(f"版本号不合法：{meta.get('version')!r}（如 1.0.0）")
    if meta.get('min_kvideo') and not ver_tuple(meta['min_kvideo']):
        probs.append(f"min_kvideo 不合法：{meta['min_kvideo']!r}")
    roots = meta.get('roots')
    if not isinstance(roots, list) or not roots:
        probs.append('没有声明占用目录 roots')
        roots = []
    for r in roots:
        if not isinstance(r, str) or not root_ok(r):
            probs.append(f'占用目录 {r!r} 不允许（只能是自己的风格包、频道目录、声线档案、专属 skill、接入配置，且以 / 结尾）')
    for i, a in enumerate(roots):
        for b in roots[i + 1:]:
            if isinstance(a, str) and isinstance(b, str) and (a.startswith(b) or b.startswith(a)):
                probs.append(f'占用目录重叠：{a} 和 {b}')
    fr = meta.get('for')
    if fr is not None and (not isinstance(fr, list) or not all(isinstance(x, str) and x for x in fr)):
        probs.append('for 要是客户编号列表')
    for f in meta.get('files', []):
        why = path_problem(f.get('path', ''), roots)
        if why:
            probs.append(why)
    return probs


# ---------- 读包 ----------
def is_custom_pack(zpath):
    try:
        with zipfile.ZipFile(zpath) as z:
            return 'pack.json' in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def load(zpath):
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        raw = z.read('pack.json')
        meta = json.loads(raw.decode('utf-8'))
        nn = meta.get('notes', '更新说明.md')
        notes_b = z.read(nn) if nn in names else b''
        blobs = {n[len('files/'):]: z.read(n) for n in names if n.startswith('files/') and not n.endswith('/')}
        sig = z.read('pack.sig') if 'pack.sig' in names else None
    meta['_raw'], meta['_sig'] = raw, sig
    meta['_notes_sha'] = sha_bytes(notes_b) if notes_b else None
    return meta, notes_b.decode('utf-8'), blobs


def entitlement_problem(meta, today=None):
    """本机凭证够不够装这个包。None = 可以。"""
    fr, vip = meta.get('for'), meta.get('requires_vip')
    if not fr and not vip:
        return None
    st = service.state(today)
    if st['状态'] in ('未激活', '无效', '不是这台电脑'):
        return st['说明'].replace('服务：', '这个包要本机激活了服务码才能装：', 1)
    p = st['内容']
    if fr and p.get('customer_id') not in fr:
        return f"这个包是给指定客户做的，本机激活的客户（{p.get('customer') or p.get('customer_id')}）不在名单里。"
    if vip:
        return service.release_check(meta.get('release_date'), today)
    return None


def trust_problems(meta, today=None):
    if not kvsign.public_keys('release'):
        return ['这个版本还没有配置发布公钥（tools/kvideo_keys.json），无法验证包。']
    try:
        sig = kvsign.b64d(json.loads(meta['_sig'].decode('utf-8'))['sig']) if meta.get('_sig') else None
    except (ValueError, KeyError, AttributeError):
        sig = None
    if sig is None:
        return ['包没有作者签名（缺 pack.sig），不是正式发布的包，不要装。']
    if not kvsign.verify_any('release', meta['_raw'], sig):
        return ['包签名不对（被改过，或不是作者发布的），不要装。']
    out = []
    if meta.get('notes_sha256') and meta['notes_sha256'] != meta.get('_notes_sha'):
        out.append('更新说明和签名对不上，包可能被改过，不要装。')
    why = entitlement_problem(meta, today)
    if why:
        out.append(why)
    return out


# ---------- 比对 ----------
def classify(meta, blobs, claim=False, today=None):
    """返回 (问题, 逐文件结果, 账本)。status：安全 / 已是新版 / 冲突。"""
    problems = trust_problems(meta, today)
    if any('签名' in p or '公钥' in p for p in problems):
        return problems, [], None
    problems += validate_meta(meta)
    pid, ver = meta.get('pack_id'), meta.get('version')
    led = read_ledger(pid) if isinstance(pid, str) and PACK_ID_RE.match(pid) else None
    mk = meta.get('min_kvideo')
    if mk and ver_tuple(mk) and (ver_tuple(kv.kvideo_version()) or ()) < ver_tuple(mk):
        problems.append(f'这个包要 Kvideo {mk} 以上，你现在是 {kv.kvideo_version()}。先更新 Kvideo。')
    if led and ver_tuple(led.get('version')) and ver_tuple(ver) and ver_tuple(ver) < ver_tuple(led['version']):
        problems.append(f"本机已装 {pid} {led['version']}，比这个包（{ver}）新，不装旧版。")
    # 占用目录：别的定制包占了，或第一次装时目录里已有不是这个包的东西
    for other in all_ledgers():
        if other['pack_id'] == pid:
            continue
        for r in meta.get('roots') or []:
            for o in other.get('roots') or []:
                if r.startswith(o) or o.startswith(r):
                    problems.append(f"目录 {r} 已被定制包 {other['pack_id']} 占用。")
    if not led and not claim:
        names = {f['path'] for f in meta.get('files', [])}
        for r in meta.get('roots') or []:
            d = kv.ROOT / r
            if d.is_dir():
                extra = [p for p in d.rglob('*') if p.is_file() and p.name != '.DS_Store'
                         and p.relative_to(kv.ROOT).as_posix() not in names]
                if extra:
                    problems.append(f'{r} 已经存在，里面有 {len(extra)} 个不是这个包的文件（可能是用户自己建的同名内容）。'
                                    f'问用户：改名保留自己的，还是让这个包接管（加 --claim，同名文件仍按冲突处理）。')
    old_files = (led or {}).get('files', {})
    rows = []
    new_names = set()
    for f in meta.get('files', []):
        rel, new = f.get('path', ''), f.get('sha256')
        if path_problem(rel, meta.get('roots') or []):
            continue
        new_names.add(rel)
        blob = blobs.get(rel)
        if blob is None or sha_bytes(blob) != new:
            problems.append(f'包里 {rel} 缺失或校验不对，包可能损坏。')
            continue
        path = kv.ROOT / rel
        cur = kv.sha256_file(path) if path.is_file() else None
        old = old_files.get(rel)
        if cur == new:
            st, why, act = '已是新版', '本机已是这个内容', 'add' if old is None else 'modify'
        elif old is None:
            st, why, act = ('安全', '新增文件', 'add') if cur is None else ('冲突', '本机已有同名文件，内容不同', 'add')
        elif cur == old:
            st, why, act = '安全', '用户没改过，直接换成新版', 'modify'
        elif cur is None:
            st, why, act = '冲突', '用户删过这个文件', 'modify'
        else:
            st, why, act = '冲突', '用户改过这个文件', 'modify'
        rows.append({'path': rel, 'action': act, 'status': st, 'why': why, 'new': new})
    for rel, old in sorted(old_files.items()):
        if rel in new_names:
            continue
        path = kv.ROOT / rel
        cur = kv.sha256_file(path) if path.is_file() else None
        if cur is None:
            st, why = '已是新版', '本机已没有这个文件'
        elif cur == old:
            st, why = '安全', '新版不要这个文件了，用户没改过，删掉'
        else:
            st, why = '冲突', '新版不要这个文件了，但用户改过'
        rows.append({'path': rel, 'action': 'delete', 'status': st, 'why': why, 'new': None})
    return problems, rows, led


def report(meta, problems, rows, led, as_json):
    out = {'包': meta.get('pack_id'), '名称': meta.get('name') or '', '版本': meta.get('version'),
           '本机已装': (led or {}).get('version'), '发布日期': meta.get('release_date'), '问题': problems,
           '安全': [r['path'] for r in rows if r['status'] == '安全'],
           '已是新版': [r['path'] for r in rows if r['status'] == '已是新版'],
           '冲突': [{'path': r['path'], '操作': r['action'], '原因': r['why']} for r in rows if r['status'] == '冲突'],
           '占用目录': meta.get('roots') or []}
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    had = f"本机已装 {out['本机已装']}" if out['本机已装'] else '本机没装过'
    L = [f"定制包 {out['包']}{'（' + out['名称'] + '）' if out['名称'] else ''} {out['版本']}，{had}；装到 {'、'.join(out['占用目录'])}"]
    L += [f'问题：{p}' for p in problems]
    L.append(f"可安全更新 {len(out['安全'])} 个，已是新版 {len(out['已是新版'])} 个，冲突 {len(out['冲突'])} 个。")
    for c in out['冲突']:
        L.append(f"  冲突：{c['path']}（{c['操作']}）— {c['原因']}")
    if out['冲突']:
        L.append('冲突文件默认保留用户的版本。用户同意用新版覆盖的，安装时加 --overwrite 路径。')
    print('\n'.join(L))


def cmd_check(zpath, as_json=False, claim=False):
    meta, notes, blobs = load(zpath)
    problems, rows, led = classify(meta, blobs, claim)
    report(meta, problems, rows, led, as_json)
    if notes and not as_json:
        print('\n--- 更新说明 ---\n' + notes)
    return 1 if problems else 0


def _backup_dir(pid, ver, kind):
    return kv.ROOT / 'local' / '备份' / f"专属包-{pid}-{kind}{ver or ''}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"


def _backup(bak, rel):
    src = kv.ROOT / rel
    if src.is_file():
        (bak / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, bak / rel)


def _prune_empty(roots):
    for r in roots:
        d = kv.ROOT / r
        if not d.is_dir():
            continue
        for sub in sorted((p for p in d.rglob('*') if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            try:
                (sub / '.DS_Store').unlink(missing_ok=True)
                sub.rmdir()
            except OSError:
                pass
        try:
            (d / '.DS_Store').unlink(missing_ok=True)
            d.rmdir()
        except OSError:
            pass


def cmd_apply(zpath, overwrite=None, claim=False, dry_run=False):
    meta, notes, blobs = load(zpath)
    problems, rows, led = classify(meta, blobs, claim)
    if problems:
        report(meta, problems, rows, led, False)
        print('有问题，没有安装。', file=sys.stderr)
        return 1
    over = {o.strip('/') for o in overwrite or []}
    unknown = over - {r['path'] for r in rows}
    if unknown:
        print('--overwrite 里有不在包里的路径：' + '、'.join(sorted(unknown)), file=sys.stderr)
        return 2
    todo = [r for r in rows if r['status'] == '安全' or (r['status'] == '冲突' and r['path'] in over)]
    kept = [r for r in rows if r['status'] == '冲突' and r['path'] not in over]
    pid, ver = meta['pack_id'], meta['version']
    if dry_run:
        report(meta, problems, rows, led, False)
        print(f'（只演练）会更新 {len(todo)} 个文件，保留用户版本 {len(kept)} 个。')
        return 0
    bak = _backup_dir(pid, ver, '')
    for r in todo:
        _backup(bak, r['path'])
        path = kv.ROOT / r['path']
        if r['action'] == 'delete':
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blobs[r['path']])
    if any(r['action'] == 'delete' for r in todo):
        _prune_empty(meta['roots'])
    # 账本记“包里的版本”：用户保留自己版本的文件，以后升级仍会再问一次
    files = {f['path']: f['sha256'] for f in meta['files']}
    ledger_dir().mkdir(parents=True, exist_ok=True)
    kv.write_json(ledger_path(pid), {
        'pack_id': pid, 'name': meta.get('name') or '', 'version': ver, 'release_date': meta.get('release_date'),
        'roots': meta['roots'], 'for': meta.get('for'), 'requires_vip': bool(meta.get('requires_vip')),
        'installed': datetime.now().isoformat(timespec='seconds'), 'files': files})
    notes_dir = kv.ROOT / 'local' / '更新记录'
    notes_dir.mkdir(parents=True, exist_ok=True)
    (notes_dir / f'专属包-{pid}-{ver}.md').write_text(notes or '（这个包没有附更新说明）\n', encoding='utf-8')
    L = [f"已装定制包 {pid} {ver}：更新 {len(todo)} 个文件。"]
    if bak.is_dir():
        L.append(f'被替换的旧文件备份在 {bak.relative_to(kv.ROOT)}。')
    if kept:
        L.append('保留了用户自己的版本：' + '、'.join(r['path'] for r in kept))
    if any(r['path'].startswith('.claude/skills/') for r in todo):
        sk = kv.refresh_skill_copy()
        if sk:
            L.append(f'skill 入口：{sk}')
    styles = sorted({r['path'].split('/')[1] for r in todo if r['path'].startswith('styles/')})
    if styles:
        L.append('新风格包可以检查一下：' + '；'.join(f'python3 tools/style.py check {s}' for s in styles))
    print('\n'.join(L))
    return 0


def cmd_list(as_json=False):
    leds = all_ledgers()
    if as_json:
        print(json.dumps([{k: v for k, v in x.items() if k != 'files'} for x in leds], ensure_ascii=False, indent=2))
        return 0
    if not leds:
        print('本机没有装定制包。')
        return 0
    for x in leds:
        print(f"{x['pack_id']} {x['version']}{'（' + x['name'] + '）' if x.get('name') else ''}：{'、'.join(x.get('roots') or [])}"
              f"，{len(x.get('files') or {})} 个文件，装于 {str(x.get('installed', ''))[:10]}")
    return 0


def cmd_remove(pid, dry_run=False):
    led = read_ledger(pid)
    if not led:
        print(f'本机没有装定制包 {pid}（python3 tools/update.py packs 看已装的）。', file=sys.stderr)
        return 1
    remove, kept = [], []
    for rel, sha in sorted(led.get('files', {}).items()):
        path = kv.ROOT / rel
        if not path.is_file():
            continue
        (remove if kv.sha256_file(path) == sha else kept).append(rel)
    if dry_run:
        print(f"（只演练）会删 {len(remove)} 个文件，用户改过的 {len(kept)} 个留着：" + ('、'.join(kept) or '无'))
        return 0
    bak = _backup_dir(pid, led.get('version'), '卸载-')
    for rel in remove:
        _backup(bak, rel)
        (kv.ROOT / rel).unlink()
    _prune_empty(led.get('roots') or [])
    ledger_path(pid).unlink()
    L = [f"已卸载定制包 {pid}：删了 {len(remove)} 个文件" + (f"（备份在 {bak.relative_to(kv.ROOT)}）" if remove else '') + '。']
    if kept:
        L.append('用户改过的文件没删，留在原处：' + '、'.join(kept))
    if any(r.startswith('.claude/skills/') for r in remove):
        kv.refresh_skill_copy()
    print('\n'.join(L))
    return 0


# ---------- 作者打包 ----------
def manifest_problems(fdir):
    """包里每个风格包（含 motion-package.json 的目录）登记的文件都要在、校验值都要对，否则客户装完检查会报错。"""
    probs = []
    for mf in sorted(Path(fdir).rglob('motion-package.json')):
        pkg = mf.parent
        rel = pkg.relative_to(fdir).as_posix()
        m = kv.read_json(mf, None)
        if not isinstance(m, dict) or not isinstance(m.get('files'), list):
            probs.append(f'{rel}/motion-package.json 读不了或没有 files 清单')
            continue
        bad = []
        for f in m['files']:
            path = (f or {}).get('path') if isinstance(f, dict) else None
            fp = (pkg / path).resolve() if isinstance(path, str) else None
            if fp is None or pkg.resolve() not in fp.parents:
                bad.append(f'清单里有不合规的路径：{path!r}')
            elif not fp.is_file():
                bad.append(f'清单登记了但文件不在：{path}')
            elif f.get('sha256') != kv.sha256_file(fp):
                bad.append(f'校验值和文件内容对不上：{path}')
        if bad:
            probs.append(f'风格包 {rel} 的清单和文件不一致（改过文件后没重新 lock）：' + '；'.join(bad)
                         + f'。先运行 node tools/motion-package/cli.mjs lock {pkg}，再 python3 tools/style.py check {pkg} 看一眼，然后重新打包。')
    return probs


def build(src_dir, out_dir, release_date=None):
    """作者用：把 <src>/pack.json + 更新说明.md + files/ 打成 <pack_id>-<version>.zip（未签名）。返回 (zip 路径, 问题列表)。"""
    src = Path(src_dir)
    base = kv.read_json(src / 'pack.json', None)
    if not isinstance(base, dict):
        return None, [f'{src}/pack.json 读不了']
    notes = src / '更新说明.md'
    if not notes.is_file():
        return None, [f'缺 {notes}：每个版本都要写更新说明（客户装之前助手会念给他听）']
    fdir = src / 'files'
    files = []
    for p in sorted(fdir.rglob('*')) if fdir.is_dir() else []:
        if p.is_file() and not p.is_symlink() and p.name != '.DS_Store':
            files.append({'path': p.relative_to(fdir).as_posix(), 'sha256': kv.sha256_file(p)})
    if not files:
        return None, [f'{fdir} 里没有文件']
    probs = manifest_problems(fdir)
    if probs:
        return None, probs
    meta = {k: v for k, v in base.items() if not k.startswith('_') and k not in ('files', 'notes', 'notes_sha256', 'release_date', 'type', 'format')}
    meta.update({'format': 1, 'type': 'custom', 'release_date': release_date or base.get('release_date') or date.today().isoformat(),
                 'notes': '更新说明.md', 'notes_sha256': kv.sha256_file(notes), 'files': files})
    probs = validate_meta(meta)
    if probs:
        return None, probs
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    zpath = out / f"{meta['pack_id']}-{meta['version']}.zip"
    with zipfile.ZipFile(zpath, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('pack.json', json.dumps(meta, ensure_ascii=False, indent=2))
        z.write(notes, '更新说明.md')
        for f in files:
            z.write(fdir / f['path'], 'files/' + f['path'])
    return zpath, []
