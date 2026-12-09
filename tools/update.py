#!/usr/bin/env python3
"""安装 Kvideo 更新包（补丁式更新）。只用标准库。流程和约束见 docs/更新指引.md。

  python3 tools/update.py check <更新包.zip> [--json]
      只检查，不改任何文件：这个包要改哪些文件，哪些可以安全覆盖，哪些和你本机改过的内容冲突。
  python3 tools/update.py apply <更新包.zip> [--overwrite 路径 ...] [--handled 路径 ...] [--dry-run]
      安装。只覆盖“没被改过”的文件；冲突文件默认不动。用户同意用新版覆盖某个冲突文件时，再用 --overwrite 路径 指定。
      用户选择“保留自己的版本”或“已手工合并”的冲突文件，用 --handled 路径 标记为已处理：不动它，记入随包清单，不再算冲突。
      覆盖或删除前，旧文件先备份到 local/备份/更新-<版本>-<时间>/，更新说明存到 local/更新记录/。
  python3 tools/update.py online [--download] [--json]
      联网查更新（要先激活服务码）：问服务器有哪些 VIP 升级包、定制包的新版能拿，列出名字、版本和更新说明。
      加 --download 下载到 local/下载/ 并核对校验值，之后每个包照常 check → 出方案 → apply。不会自己装。
      GitHub 上的通用更新不在这里：从 git 装的用下面的 git，用安装包装的照常拿更新包。
  python3 tools/update.py git [--pull]
      从 git 装的（有 .git）：查 GitHub 上游有没有新版本，列出版本号、更新说明、改了什么、和本机改动有没有冲突。
      加 --pull 才真的更新（只快进；有冲突或本机有自己的提交就不动，先出方案）。没激活服务码也能用。
  python3 tools/update.py packs                      列出本机装了哪些定制包
  python3 tools/update.py remove-pack <包名> [--dry-run]   卸载定制包（只删包装的、用户没改过的文件）

check / apply 会自动认包的种类：zip 里是 update.json 的是 Kvideo 更新包（下面说的），是 pack.json 的是定制包
（风格包、模板等，只写用户自己的目录；细节见 tools/custom_pack.py）。定制包第一次装、目标目录已有别的东西时，
check 会说明，用户同意让包接管后 apply 加 --claim。

更新包结构：update.json（文件清单和校验值、发布日期）、update.sig（作者签名）、更新说明.md、files/<路径>（新文件内容）。
装之前两道检查（都在 check 里，不过就不装）：
  1. 签名：update.json 要用 tools/kvideo_keys.json 里的发布公钥验得过（防冒充的包、防被改过的包）；
  2. VIP（只查 VIP 升级包，update.json 里 requires_service=true）：本机要有有效的服务凭证（kv.py service）且开了 VIP，VIP 到期日不早于包的发布日期（到期前发布的版本过期后也能装）。通用更新不查。
"""
import argparse, json, shutil, sys, zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kv  # noqa: E402
import kvsign  # noqa: E402
import service  # noqa: E402
import custom_pack  # noqa: E402
import git_update  # noqa: E402

ROOT = kv.ROOT
# 更新包只能动这些系统位置；local/、episodes/、channels/（除模板）、用户新建的风格包等永远不碰
ALLOWED_PREFIX = ('AGENTS.md', 'CLAUDE.md', 'NOTICE.md', 'LICENSES/', 'GEMINI.md', 'QWEN.md', 'README.md', 'VERSION', 'docs/', 'tools/', 'templates/',
                  '.claude/', 'channels/_档案模板/', 'styles/cn-', '启动剪辑台.command', '关闭剪辑台.command', '启动剪辑台.bat', '关闭剪辑台.bat', '.gitattributes', '.kvideo/',
                  'studio/', 'library/', 'engine/package.json', 'engine/package-lock.json', 'engine/.npmrc')
USER_DIRS = ('local/', 'episodes/', 'engine/node_modules/')
ENGINE_FILES = ('engine/package.json', 'engine/package-lock.json')


def safe_path(rel):
    p = PurePosixPath(rel)
    if p.is_absolute() or '..' in p.parts or not rel or rel.startswith(USER_DIRS):
        return False
    return rel.startswith(ALLOWED_PREFIX) or rel in ALLOWED_PREFIX


def load(zpath):
    with zipfile.ZipFile(zpath) as z:
        raw = z.read('update.json')
        meta = json.loads(raw.decode('utf-8'))
        names = z.namelist()
        notes_b = z.read(meta.get('notes', '更新说明.md')) if meta.get('notes', '更新说明.md') in names else b''
        blobs = {n[len('files/'):]: z.read(n) for n in names if n.startswith('files/') and not n.endswith('/')}
        sig = z.read('update.sig') if 'update.sig' in names else None
    meta['_raw'], meta['_sig'], meta['_notes_sha'] = raw, sig, sha_bytes(notes_b) if notes_b else None
    return meta, notes_b.decode('utf-8'), blobs


def trust_problems(meta):
    """签名和服务期。签名不过就不再往下看（包不可信）。"""
    if not kvsign.public_keys('release'):
        return ['这个版本还没有配置发布公钥（tools/kvideo_keys.json），无法验证更新包。请找作者要完整安装包。']
    try:
        sig = kvsign.b64d(json.loads(meta['_sig'].decode('utf-8'))['sig']) if meta.get('_sig') else None
    except (ValueError, KeyError, AttributeError):
        sig = None
    if sig is None:
        return ['更新包没有作者签名（缺 update.sig），不是正式发布的包，不要装。']
    if not kvsign.verify_any('release', meta['_raw'], sig):
        return ['更新包签名不对（被改过，或不是作者发布的），不要装。']
    out = []
    if meta.get('notes_sha256') and meta['notes_sha256'] != meta.get('_notes_sha'):
        out.append('更新说明和签名对不上，包可能被改过，不要装。')
    if meta.get('requires_service'):  # 只有 VIP 升级包要查；通用更新人人能装
        why = service.release_check(meta.get('release_date'))
        if why:
            out.append(why)
    return out


def sha_bytes(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def classify(meta, blobs):
    """返回 (问题列表, 逐文件结果)。每项：{path, action, status, why}。status：安全 / 已是新版 / 冲突 / 跳过。"""
    problems, rows = trust_problems(meta), []
    if any('签名' in p or '公钥' in p for p in problems):
        return problems, rows
    ver = kv.kvideo_version()
    if ver != meta.get('from_version'):
        if ver == meta.get('to_version'):
            problems.append(f"当前已经是 {ver}，这个包不用再装。")
        else:
            problems.append(f"这个包是从 {meta.get('from_version')} 升到 {meta.get('to_version')} 的，你现在是 {ver}。"
                            f"要先装中间的更新包，或换用完整安装包。")
    for f in meta.get('files', []):
        rel, act = f['path'], f['action']
        if not safe_path(rel):
            problems.append(f"包里有不允许改的路径：{rel}，这个包不可信，不要装。")
            continue
        path = ROOT / rel
        cur = kv.sha256_file(path) if path.is_file() else None
        old, new = f.get('old_sha256'), f.get('new_sha256')
        if act != 'delete':
            blob = blobs.get(rel)
            if blob is None or sha_bytes(blob) != new:
                problems.append(f"包里 {rel} 缺失或校验不对，包可能损坏。")
                continue
        if act == 'add':
            status, why = ('已是新版', '本机已有同样内容') if cur == new else (('安全', '新增文件') if cur is None else ('冲突', '本机已有同名文件，内容不同'))
        elif act == 'modify':
            if cur == new:
                status, why = '已是新版', '本机已是新内容'
            elif cur == old:
                status, why = '安全', '本机没改过，可直接覆盖'
            elif cur is None:
                status, why = '冲突', '本机删除过这个文件'
            else:
                status, why = '冲突', '本机改过这个文件'
        else:  # delete
            if cur is None:
                status, why = '已是新版', '本机已没有这个文件'
            elif cur == old:
                status, why = '安全', '本机没改过，可直接删除'
            else:
                status, why = '冲突', '版本要删除它，但本机改过'
        rows.append({'path': rel, 'action': act, 'status': status, 'why': why})
    return problems, rows


def engine_changed(meta):
    return any(f.get('path') in ENGINE_FILES for f in meta.get('files', []))


def report(meta, problems, rows, as_json):
    out = {'当前版本': kv.kvideo_version(), '包': f"{meta.get('from_version')} → {meta.get('to_version')}", '问题': problems,
           '安全': [r['path'] for r in rows if r['status'] == '安全'],
           '已是新版': [r['path'] for r in rows if r['status'] == '已是新版'],
           '冲突': [{'path': r['path'], '操作': r['action'], '原因': r['why']} for r in rows if r['status'] == '冲突'],
           '要重装引擎': engine_changed(meta)}
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    L = [f"当前版本 {out['当前版本']}；更新包 {out['包']}"]
    L += [f"问题：{p}" for p in problems]
    L.append(f"可安全更新 {len(out['安全'])} 个，已是新版 {len(out['已是新版'])} 个，冲突 {len(out['冲突'])} 个。")
    for c in out['冲突']:
        L.append(f"  冲突：{c['path']}（{c['操作']}）— {c['原因']}")
    if out['冲突']:
        L.append("冲突文件默认不动。请按 docs/更新指引.md 的“有冲突怎么办”给用户出方案，用户同意后再用 --overwrite 路径。")
    if out['要重装引擎']:
        L.append("这个更新换了视频引擎版本，装完要运行：python3 tools/kv.py init --engine（联网下载，约 110MB）")
    print('\n'.join(L))


def cmd_check(ns):
    if custom_pack.is_custom_pack(ns.zip):
        return custom_pack.cmd_check(ns.zip, ns.json, getattr(ns, "claim", False))
    meta, notes, blobs = load(ns.zip)
    problems, rows = classify(meta, blobs)
    report(meta, problems, rows, ns.json)
    if notes and not ns.json:
        print('\n--- 更新说明 ---\n' + notes)
    return 1 if problems else 0


def cmd_apply(ns):
    if custom_pack.is_custom_pack(ns.zip):
        if getattr(ns, "handled", None):
            print('定制包没有 --handled：没加 --overwrite 的冲突文件本来就保留用户的版本。', file=sys.stderr)
            return 2
        return custom_pack.cmd_apply(ns.zip, ns.overwrite, getattr(ns, "claim", False), ns.dry_run)
    if getattr(ns, "claim", False):
        print('--claim 只用于定制包。', file=sys.stderr)
        return 2
    meta, notes, blobs = load(ns.zip)
    problems, rows = classify(meta, blobs)
    if problems:
        report(meta, problems, rows, False)
        print('有问题，没有安装。', file=sys.stderr)
        return 1
    over = {o.strip('/') for o in ns.overwrite or []}
    handled = {o.strip('/') for o in ns.handled or []}
    unknown = (over | handled) - {r['path'] for r in rows}
    if over & handled:
        print('同一个文件不能同时 --overwrite 和 --handled：' + '、'.join(sorted(over & handled)), file=sys.stderr)
        return 2
    if unknown:
        print('--overwrite 里有不在包里的路径：' + '、'.join(sorted(unknown)), file=sys.stderr)
        return 2
    todo = [r for r in rows if r['status'] == '安全' or (r['status'] == '冲突' and r['path'] in over)]
    skipped = [r for r in rows if r['status'] == '冲突' and r['path'] not in over and r['path'] not in handled]
    if skipped:  # 还有没处理的冲突：版本号先不升，等冲突处理完再装一次
        todo = [r for r in todo if r['path'] != 'VERSION']
    if ns.dry_run:
        report(meta, problems, rows, False)
        print(f"（只演练）会更新 {len(todo)} 个文件，留下 {len(skipped)} 个冲突文件不动。")
        return 0
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    bak = ROOT / 'local' / '备份' / f"更新-{meta.get('from_version')}-{meta.get('to_version')}-{stamp}"
    for r in todo:
        rel, path = r['path'], ROOT / r['path']
        if path.is_file():
            (bak / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, bak / rel)
        if r['action'] == 'delete':
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blobs[rel])
            if rel.startswith('tools/') and rel.endswith(('.py', '.sh', '.command')):
                path.chmod(path.stat().st_mode | 0o111)
    # 刷新随包清单
    mf = kv.read_json(kv.MANIFEST, None)
    if mf and isinstance(mf.get('files'), dict):
        for r in todo:
            if r['action'] == 'delete':
                mf['files'].pop(r['path'], None)
            else:
                mf['files'][r['path']] = next(f['new_sha256'] for f in meta['files'] if f['path'] == r['path'])
        for rel in handled:  # 用户保留/手工合并的版本：以现在的内容为准
            if (ROOT / rel).is_file():
                mf['files'][rel] = kv.sha256_file(ROOT / rel)
        if not skipped:
            mf['version'] = meta.get('to_version')
        kv.write_json(kv.MANIFEST, mf)
    elif git_update.is_git_install(ROOT):  # 从 git 装的：记下更新包改过的文件，体检和 repair 不把它们当成用户改动
        rec = kv.read_json(kv.PACK_APPLIED, {}) or {}
        for r in todo:
            rec[r['path']] = None if r['action'] == 'delete' else next(f['new_sha256'] for f in meta['files'] if f['path'] == r['path'])
        kv.write_json(kv.PACK_APPLIED, rec)
    log = ROOT / 'local' / '更新记录'
    log.mkdir(parents=True, exist_ok=True)
    (log / f"{meta.get('to_version')}.md").write_text(notes or '（这个包没有附更新说明）\n', encoding='utf-8')
    L = [f"已更新 {len(todo)} 个文件。旧文件备份在 {bak.relative_to(ROOT)}。更新说明存到 local/更新记录/{meta.get('to_version')}.md。"]
    if any(r['path'].startswith('.claude/skills/') for r in todo):  # .agents/skills 是复制版（Windows 建不了链接时）要跟着刷新
        sk = kv.refresh_skill_copy()
        if sk:
            L.append(f'skill 入口：{sk}')
    if handled:
        L.append('已按用户的选择保留/手工处理：' + '、'.join(sorted(handled)) + '（请确认已记进 local/自定义记录.md）')
    if skipped:
        L.append(f"还有 {len(skipped)} 个冲突文件没动（版本号也没改）：" + '、'.join(r['path'] for r in skipped))
    if engine_changed(meta):
        L.append('接着运行：python3 tools/kv.py init --engine（这个更新换了视频引擎版本，要联网装，约 110MB）')
    L.append('最后运行：python3 tools/kv.py doctor，确认环境和系统文件都正常。')
    print('\n'.join(L))
    return 0


def cmd_online(ns):
    installed = {x['pack_id']: x['version'] for x in custom_pack.all_ledgers()}
    try:
        r = service.check_online(installed)
    except service.ServerError as e:
        print(f'查更新没成功：{e}', file=sys.stderr)
        return 1
    items = r.get('items') or []
    cur = kv.kvideo_version()
    # VIP 升级包按版本链排：从当前版本接着往上；定制包排后面
    ups = sorted((i for i in items if i['kind'] == 'vip-update'), key=lambda i: [int(x) for x in i['to_version'].split('.')])
    customs = [i for i in items if i['kind'] != 'vip-update']
    chain, v = [], cur
    for u in ups:
        if u['from_version'] == v:
            chain.append(u)
            v = u['to_version']
    if ns.json and not ns.download:
        print(json.dumps({**r, 'items': chain + customs}, ensure_ascii=False, indent=2))
        return 0
    L = [f"服务器：{r.get('customer', '')}，{r.get('vip', '')}"]
    if r.get('credential_updated'):
        L.append(f"服务凭证已自动更新：{r['credential_updated'].replace('服务：', '')}")
    if r.get('notice'):
        L.append('提醒：' + r['notice'])
    if ups and not chain:
        L.append(f'有 VIP 升级包，但都不是从你现在的版本 {cur} 起步的：先从 GitHub 装通用更新到对得上的版本，或请作者发完整安装包。')
    if not chain and not customs:
        L.append('没有新的 VIP 升级包或定制包。（GitHub 上的通用更新另外看。）')
    if r.get('notices'):
        marks = service._read_marks()
        unread = [n for n in r['notices'] if service.is_unread(n, marks)]
        L.append(f"另有作者公告 {len(r['notices'])} 条" + (f"（{len(unread)} 条没读过：" + '；'.join(f"#{n['id']} {n['title']}" for n in unread) + '）' if unread else '') + '，看全文：python3 tools/kv.py notice show <编号>')
    for i in chain + customs:
        if i['kind'] == 'vip-update':
            head = f"VIP 升级：Kvideo {i['from_version']} → {i['to_version']}"
        else:
            head = f"定制包 {i['pack_id']}（{i.get('name') or ''}）{i.get('installed') or '没装过'} → {i['version']}"
        L.append(f"\n■ {head}，发布于 {i.get('release_date') or '?'}，{(i.get('size') or 0) / 2**20:.1f} MB")
        if i.get('notes'):
            L.append(i['notes'].strip())
    print('\n'.join(L))
    if not ns.download or not (chain or customs):
        if chain or customs:
            print('\n要下载：python3 tools/update.py online --download（下载后逐个 check，不会自己装）')
        return 0
    dl = ROOT / 'local' / '下载'
    dl.mkdir(parents=True, exist_ok=True)
    got = []
    for i in chain + customs:
        dest = dl / i['file']
        try:
            service.download(i['url'], dest, i['sha256'])
        except service.ServerError as e:
            print(f"{i['file']}：{e}", file=sys.stderr)
            return 1
        got.append(dest)
    print('\n已下载到 local/下载/：' + '、'.join(p.name for p in got))
    print('按顺序逐个检查再装（VIP 升级包先装，一个装完再查下一个）：')
    for p in got:
        print(f'  python3 tools/update.py check {p.relative_to(ROOT)}')
    return 0


def cmd_git(ns):
    try:
        ok, r = git_update.pull(ROOT) if ns.pull else (False, git_update.check(ROOT))
    except git_update.GitError as e:
        print(f'查更新没成功：{e}', file=sys.stderr)
        return 1
    if ns.json:
        print(json.dumps({'updated': ok, **r}, ensure_ascii=False, indent=2))
        return 0
    if not r['behind']:
        print(f"已经是最新：Kvideo {r['current']}（和 {r['up']} 一致）。")
        if r['ahead']:
            print(f"另外本机有 {r['ahead']} 个自己的提交，没推到上游。")
        return 0
    L = [f"GitHub 上有新版本：Kvideo {r['current']} → {r['latest']}（{r['behind']} 个提交）" if r['latest'] != r['current']
         else f"GitHub 上有 {r['behind']} 个新提交（版本号还是 {r['current']}，属于小修）"]
    if r['notes']:
        L += ['', '更新说明：', r['notes']]
    if r['log']:
        L += ['', '改动记录（最近的在前）：'] + ['  ' + x for x in r['log']]
    L.append(f"\n这次会改 {len(r['changed'])} 个文件。")
    if r['engine_changed']:
        L.append('视频引擎版本变了：更新后要运行 python3 tools/kv.py init --engine（联网约 110MB；剪辑台开着先关）。')
    if r['local_newer']:
        L.append(f"你本机装的 Kvideo {r['current']}（VIP 升级包）比 GitHub 上的 {r['latest']} 还新：先不用更新，等 GitHub 追上了再更新，免得退回旧版。")
    if r['by_pack']:
        L.append(f"{len(r['by_pack'])} 个文件是之前 VIP 升级包装的，这次以 GitHub 上的新版为准直接换掉。")
    if r['ahead']:
        L.append(f"本机有 {r['ahead']} 个自己的提交（改过系统文件并提交了）：不能直接更新。先弄清这些提交改了什么，按冲突方案和用户商量。")
    if r['conflicts']:
        L.append('这些文件你本机改过、新版也改了（冲突，不会直接更新）：')
        L += ['  ' + x for x in r['conflicts']]
        L.append('先按 docs/更新指引.md“从 git 装的”一节给用户出方案，用户选了再处理，处理完再 update.py git --pull。')
    print('\n'.join(L))
    if ok:
        kv.PACK_APPLIED.unlink(missing_ok=True)  # 已经和上游对齐，更新包的记录用不着了（还和上游不同的文件会照常算改动）
        print(f"\n已更新到 Kvideo {r['latest']}。接着运行 python3 tools/kv.py doctor 确认环境。")
    elif not ns.pull and not r['conflicts'] and not r['ahead'] and not r['local_newer']:
        print('\n没有冲突。用户同意后更新：python3 tools/update.py git --pull')
    return 0


def main():
    ap = argparse.ArgumentParser(description='安装 Kvideo 更新包', epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('check'); p.add_argument('zip'); p.add_argument('--json', action='store_true'); p.add_argument('--claim', action='store_true', help='定制包：按已同意接管目录来检查'); p.set_defaults(fn=cmd_check)
    p = sub.add_parser('apply'); p.add_argument('zip'); p.add_argument('--overwrite', action='append', metavar='路径'); p.add_argument('--handled', action='append', metavar='路径'); p.add_argument('--claim', action='store_true', help='定制包：用户同意让包接管已存在的目录'); p.add_argument('--dry-run', action='store_true'); p.set_defaults(fn=cmd_apply)
    p = sub.add_parser('online'); p.add_argument('--download', action='store_true'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_online)
    p = sub.add_parser('git'); p.add_argument('--pull', action='store_true'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_git)
    p = sub.add_parser('packs'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=lambda ns: custom_pack.cmd_list(ns.json))
    p = sub.add_parser('remove-pack'); p.add_argument('pack_id'); p.add_argument('--dry-run', action='store_true'); p.set_defaults(fn=lambda ns: custom_pack.cmd_remove(ns.pack_id, ns.dry_run))
    ns = ap.parse_args()
    return ns.fn(ns)


if __name__ == '__main__':
    sys.exit(main())
