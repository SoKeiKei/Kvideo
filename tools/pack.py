#!/usr/bin/env python3
"""作者用：给分发做版本快照和补丁式更新包。只用标准库。使用者不需要这个文件。流程见 docs/更新指引.md。

  python3 tools/pack.py snapshot
      给“当前这一版”（VERSION 里的版本号）记一份系统文件清单，存到 releases/manifest-<版本>.json。
      每次对外发布一个版本时做一次，它是以后“从这一版升级”的基准。
  python3 tools/pack.py update --from <旧版本号> [--out 目录]
      比较 releases/manifest-<旧版本>.json 和当前文件，生成 kvideo-update-<旧>-to-<新>.zip：
      只含新增/修改的文件、要删除的文件清单、update.json 和更新说明（取自 docs/更新记录/<新版本>.md，没有就不让生成）。
  python3 tools/pack.py manifest-file
      输出当前清单（完整安装包里放成 .kvideo/manifest.json，用于使用者那边检测系统文件被改）。
  python3 tools/pack.py full [--out 目录] [--keep]
      打完整安装包（通用包，Mac、Windows 都用这一个）：releases/Kvideo-<版本>.zip，解压出一个 Kvideo/ 文件夹。
      视频引擎（engine/node_modules，分系统和芯片）不放进包里，客户 init --engine 时按 engine/package-lock.json 现场装。
      收：git 里的系统文件、模板和模板库 library/templates/（不含 tests/、releases/），.kvideo/manifest.json 清单。
      不收：local/、episodes/、dev/、个人频道和风格包（都不在 git 里）、tools/.venv、engine/node_modules。
      要求：系统文件都已提交。中间目录放 tmp_root，打完删掉（--keep 保留，用来检查）。

  python3 tools/pack.py custom <源目录> [--out 目录] [--date YYYY-MM-DD]
      打定制包（给客户的风格包、模板等）：源目录里放 pack.json（pack_id、version、name、roots，可选 for、requires_vip、
      min_kvideo）、更新说明.md、files/<装到哪的路径>。生成 <pack_id>-<version>.zip，再用 sign 签名。格式见 tools/custom_pack.py。
      源目录放作者的私有仓库，不放 Kvideo 仓库。
  python3 tools/pack.py sign <更新包或定制包.zip> --key <发布私钥文件>
      用发布私钥签名（更新包加 update.sig，定制包加 pack.sig）。没签名的包 update.py 不装。
      私钥文件只在作者电脑上（作者工具生成，默认 ~/.kvideo-admin/keys/release.key），不进仓库、不进安装包。
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kv  # noqa: E402
import update as upd  # noqa: E402
import kvsign  # noqa: E402
import custom_pack  # noqa: E402

ROOT = kv.ROOT
RELEASES = ROOT / 'releases'


EXTRA_DIRS = ()  # 不进 git 但随版本发的系统目录（模板库 0.3.0 起已进 git，现在没有）


def extra_files():
    out = []
    for d in EXTRA_DIRS:
        for f in sorted((ROOT / d).rglob('*')):
            if f.is_file() and not f.is_symlink() and f.name != '.DS_Store':
                out.append(f.relative_to(ROOT).as_posix())
    return out


def tracked_system_files():
    """被 git 跟踪、且属于更新包允许范围的文件（符号链接和 .kvideo/ 不算），加上 EXTRA_DIRS 里的文件。"""
    out = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True, check=True).stdout.decode('utf-8').split('\0')
    files = {}
    for rel in [*filter(None, out), *extra_files()]:
        p = ROOT / rel
        if rel.startswith('.kvideo/') or not upd.safe_path(rel) or p.is_symlink() or not p.is_file():
            continue
        files[rel] = kv.sha256_file(p)
    return dict(sorted(files.items()))


def manifest_path(ver):
    return RELEASES / f'manifest-{ver}.json'


def cmd_snapshot(ns):
    ver = kv.kvideo_version()
    dirty = subprocess.run(['git', 'status', '--porcelain', '--', *kv.SYSTEM_PATHS, 'VERSION'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty and not ns.force:
        print('系统文件还有没提交的改动，先提交再做快照（否则清单和发布的内容对不上）：\n' + dirty, file=sys.stderr)
        return 1
    RELEASES.mkdir(exist_ok=True)
    kv.write_json(manifest_path(ver), {'version': ver, 'files': tracked_system_files()})
    print(f'已记录 {ver} 的系统文件清单：{manifest_path(ver).relative_to(ROOT)}')
    return 0


def cmd_manifest_file(ns):
    print(json.dumps({'version': kv.kvideo_version(), 'files': tracked_system_files()}, ensure_ascii=False, indent=2))
    return 0


def cmd_update(ns):
    new_ver = kv.kvideo_version()
    base = kv.read_json(manifest_path(ns.from_ver), None)
    if not base:
        print(f'没有 {ns.from_ver} 的快照（{manifest_path(ns.from_ver).relative_to(ROOT)}）。发布那一版时要先运行 pack.py snapshot。', file=sys.stderr)
        return 1
    if ns.from_ver == new_ver:
        print('旧版本和当前版本相同，没有可更新的。先改 VERSION。', file=sys.stderr)
        return 1
    notes_path = ROOT / 'docs' / '更新记录' / f'{new_ver}.md'
    if not notes_path.is_file():
        print(f'缺更新记录：{notes_path.relative_to(ROOT)}。每个更新包必须带本版本的更新说明。', file=sys.stderr)
        return 1
    cur = tracked_system_files()
    old = base['files']
    files = []
    for rel in sorted(set(cur) | set(old)):
        if rel in cur and rel not in old:
            files.append({'path': rel, 'action': 'add', 'old_sha256': None, 'new_sha256': cur[rel]})
        elif rel in cur and cur[rel] != old[rel]:
            files.append({'path': rel, 'action': 'modify', 'old_sha256': old[rel], 'new_sha256': cur[rel]})
        elif rel not in cur:
            files.append({'path': rel, 'action': 'delete', 'old_sha256': old[rel], 'new_sha256': None})
    if not files:
        print('没有任何文件变化，不用出更新包。', file=sys.stderr)
        return 1
    meta = {'format': 1, 'name': 'kvideo', 'from_version': ns.from_ver, 'to_version': new_ver, 'notes': '更新说明.md',
            'notes_sha256': hashlib.sha256(notes_path.read_bytes()).hexdigest(),
            'release_date': ns.date or date.today().isoformat(),  # VIP 升级包按它判断：VIP 到期日不早于发布日期的客户才能装
            'files': files}
    if getattr(ns, 'service', False):
        meta['requires_service'] = True
    out_dir = Path(ns.out or ROOT / 'releases')
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f'kvideo-update-{ns.from_ver}-to-{new_ver}.zip'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('update.json', json.dumps(meta, ensure_ascii=False, indent=2))
        z.write(notes_path, '更新说明.md')
        for f in files:
            if f['action'] != 'delete':
                z.write(ROOT / f['path'], 'files/' + f['path'])
    n = {a: sum(1 for f in files if f['action'] == a) for a in ('add', 'modify', 'delete')}
    print(f"已生成 {out}（新增 {n['add']}、修改 {n['modify']}、删除 {n['delete']}；{'换了引擎版本' if upd.engine_changed(meta) else '引擎没变'}；"
          f"发布日期 {meta['release_date']}；{'VIP 升级包，要 VIP 在期' if meta.get('requires_service') else '通用更新，人人能装'}）\n还没签名：python3 tools/pack.py sign {out} --key <发布私钥文件>")
    return 0


def read_seed(path):
    """私钥文件：64 位十六进制（32 字节种子），可带空白。"""
    try:
        seed = bytes.fromhex(Path(path).expanduser().read_text(encoding='utf-8').strip())
    except (OSError, ValueError) as e:
        raise SystemExit(f'读不了私钥文件 {path}：{e}')
    if len(seed) != 32:
        raise SystemExit(f'私钥文件 {path} 格式不对（应为 64 位十六进制）')
    return seed


def sign_zip(zpath, seed):
    """给更新包或定制包签名：签 update.json（或 pack.json）的原始字节，签名写进 update.sig（或 pack.sig）。已有签名就换掉。"""
    zpath = Path(zpath)
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        mname = 'update.json' if 'update.json' in names else 'pack.json'
        sname = 'update.sig' if mname == 'update.json' else 'pack.sig'
        entries = [(i, z.read(i.filename)) for i in z.infolist() if i.filename != sname]
    meta = next((b for i, b in entries if i.filename == mname), None)
    if meta is None:
        raise SystemExit(f'{zpath} 里没有 update.json 或 pack.json，不是更新包或定制包')
    sig = {'sig': kvsign.b64e(kvsign.sign(seed, meta)), 'public': kvsign.public_key(seed).hex()}
    tmp = zpath.with_suffix('.signing')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        for info, data in entries:
            z.writestr(info, data)
        z.writestr(sname, json.dumps(sig, indent=2))
    tmp.replace(zpath)
    return sig['public']


def cmd_custom(ns):
    out, probs = custom_pack.build(ns.src, ns.out or ROOT / 'releases' / 'custom', ns.date)
    if probs:
        print('不能打定制包：\n- ' + '\n- '.join(probs), file=sys.stderr)
        return 1
    meta = json.loads(zipfile.ZipFile(out).read('pack.json').decode('utf-8'))
    who = '指定客户 ' + '、'.join(meta['for']) if meta.get('for') else '不限客户'
    print(f"已生成 {out}（{meta['pack_id']} {meta['version']}，{len(meta['files'])} 个文件，装到 {'、'.join(meta['roots'])}；"
          f"{who}{'，要 VIP 在期' if meta.get('requires_vip') else ''}；发布日期 {meta['release_date']}）\n"
          f"还没签名：python3 tools/pack.py sign {out} --key <发布私钥文件>")
    return 0


def cmd_sign(ns):
    pub = sign_zip(ns.zip, read_seed(ns.key))
    known = [k.hex() for k in kvsign.public_keys('release')]
    print(f'已签名：{ns.zip}')
    if pub not in known:
        print(f'注意：这把私钥对应的公钥 {pub[:16]}… 不在 tools/kvideo_keys.json 的 release 列表里，客户那边会验不过。', file=sys.stderr)
        return 1
    return 0


FULL_SKIP = ('tests/', 'releases/', '.gitignore', '.agents/')  # git 里有、但不给客户的：开发用的；.agents/skills 是符号链接，kv.py init 会按客户系统建


def full_files():
    out = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True, check=True).stdout.decode('utf-8').split('\0')
    return [r for r in filter(None, out) if not r.startswith(FULL_SKIP) and r not in FULL_SKIP] + extra_files()


def full_problems(allow_dirty=False):
    """打完整包前的检查，返回问题列表。"""
    probs = []
    dirty = subprocess.run(['git', 'status', '--porcelain'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty and not allow_dirty:
        probs.append('仓库还有没提交的改动（安装包要和某个提交对得上）：\n' + dirty)
    for d in EXTRA_DIRS:
        if not any((ROOT / d).iterdir() if (ROOT / d).is_dir() else []):
            probs.append(f'缺 {d}/（不进 git，要从作者机器上放进来）')
    if not (ROOT / 'engine' / 'package-lock.json').is_file():
        probs.append('缺 engine/package-lock.json（客户装引擎要靠它锁版本）')
    for tool in ('git', 'zip'):
        if not shutil.which(tool):
            probs.append(f'找不到 {tool}')
    return probs


def cmd_full(ns):
    probs = full_problems(ns.allow_dirty)
    if probs:
        print('不能打完整安装包：\n- ' + '\n- '.join(probs), file=sys.stderr)
        return 1
    ver = kv.kvideo_version()
    name = f'Kvideo-{ver}'
    work = kv.tmp_root() / f'pack-{name}'
    if work.exists():
        shutil.rmtree(work)
    top = work / 'Kvideo'
    top.mkdir(parents=True)
    try:
        files = full_files()
        for rel in files:
            src, dst = ROOT / rel, top / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_symlink():
                os.symlink(os.readlink(src), dst)
            else:
                shutil.copy2(src, dst)
        (top / '.kvideo').mkdir(exist_ok=True)
        kv.write_json(top / '.kvideo' / 'manifest.json', {'version': ver, 'files': tracked_system_files()})
        print(f'系统文件、模板和模板库：{len(files)} 个', flush=True)
        out_dir = Path(ns.out or ROOT / 'releases')
        out_dir.mkdir(parents=True, exist_ok=True)
        out = (out_dir / f'{name}.zip').resolve()
        out.unlink(missing_ok=True)
        print('正在压缩…', flush=True)
        subprocess.run(['zip', '-qry', '-X', str(out), 'Kvideo'], cwd=work, check=True)  # -y：万一有符号链接按链接存，不展开
        h = hashlib.sha256()
        with open(out, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        (out.parent / (out.name + '.sha256')).write_text(f'{h.hexdigest()}  {out.name}\n')
        print(f'已生成 {out}（{out.stat().st_size / 2**20:.0f} MB）\nsha256：{h.hexdigest()}')
        print('提醒：客户第一次要联网装视频引擎（init --engine，约 110MB）；发出去之前在干净的用户账户里解压实测一遍。')
    finally:
        if ns.keep:
            print(f'中间目录保留在 {work}（检查完记得删）')
        else:
            shutil.rmtree(work, ignore_errors=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description='Kvideo 版本快照和更新包（作者用）', epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('snapshot'); p.add_argument('--force', action='store_true'); p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser('update'); p.add_argument('--from', dest='from_ver', required=True); p.add_argument('--out'); p.add_argument('--date', help='发布日期 YYYY-MM-DD，默认今天'); p.add_argument('--service', action='store_true', help='VIP 升级包：只有 VIP 在期的客户能装（通用更新不要加）'); p.set_defaults(fn=cmd_update)
    p = sub.add_parser('full'); p.add_argument('--out'); p.add_argument('--keep', action='store_true'); p.add_argument('--allow-dirty', action='store_true', help='只用于自测：允许有没提交的改动（这样打出的包不要发给客户）'); p.set_defaults(fn=cmd_full)
    p = sub.add_parser('custom'); p.add_argument('src'); p.add_argument('--out'); p.add_argument('--date', help='发布日期 YYYY-MM-DD，默认今天'); p.set_defaults(fn=cmd_custom)
    p = sub.add_parser('sign'); p.add_argument('zip'); p.add_argument('--key', required=True, help='发布私钥文件'); p.set_defaults(fn=cmd_sign)
    p = sub.add_parser('manifest-file'); p.set_defaults(fn=cmd_manifest_file)
    ns = ap.parse_args()
    return ns.fn(ns)


if __name__ == '__main__':
    sys.exit(main())
