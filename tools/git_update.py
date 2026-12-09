"""从 git 装的 Kvideo：查上游有没有新版本、安全地更新（update.py git 调用）。只用标准库。

规矩：
- 只做快进（fast-forward），不合并、不变基；本机有自己的提交就停下，让助手和用户商量。
- 用户本机改过、而上游这次也改了的文件算冲突，不更新，先出方案（同 docs/更新指引.md 的冲突方案）。
  本机内容已经和上游新版一模一样的（比如装过同一版的 VIP 升级包）不算冲突，更新时直接换成上游的。
- 装过 VIP 升级包的：包改过的文件记在 local/更新包改过的文件.json。GitHub 上的版本追上（版本号不低于本机）以后，
  这些文件以上游为准直接换掉；本机版本比 GitHub 新时不更新，免得退回旧版。
- local/、episodes/、自己的频道和风格包都在 .gitignore 里，git 不会碰。
"""
import hashlib
import json
import subprocess
from pathlib import Path

ENGINE_FILES = ('engine/package.json', 'engine/package-lock.json')


class GitError(Exception):
    pass


def _git(root, *args, timeout=60, check=True):
    try:
        r = subprocess.run(['git', *args], cwd=root, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise GitError('这台电脑没装 git')
    except subprocess.TimeoutExpired:
        raise GitError('连 GitHub 超时了，过一会儿再试')
    if check and r.returncode != 0:
        raise GitError((r.stderr or r.stdout).decode('utf-8', 'replace').strip()[-400:] or f'git {args[0]} 失败')
    return r.stdout.decode('utf-8', 'replace')


def is_git_install(root):
    return (Path(root) / '.git').exists()


def upstream(root):
    """上游分支，如 origin/main；没设就用 origin/<当前分支>。"""
    up = _git(root, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{u}', check=False).strip()
    if up and not up.startswith('fatal') and '/' in up:
        return up
    branch = _git(root, 'rev-parse', '--abbrev-ref', 'HEAD').strip()
    return f'origin/{branch}'


def _dirty(root):
    """本机和当前提交不一样的路径（改过、删了、新加的未跟踪文件）。被 .gitignore 的不算。"""
    out = _git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
    parts, paths, i = out.split('\0'), [], 0
    while i < len(parts):
        e = parts[i]
        if len(e) > 3:
            paths.append(e[3:])
            if e[0] in 'RC':  # 改名：下一段是原路径
                paths.append(parts[i + 1])
                i += 1
        i += 1
    return sorted(set(paths))


def _ver(v):
    try:
        return tuple(int(x) for x in v.split('.'))
    except ValueError:
        return ()


def _by_pack(root, rel):
    """这个文件现在还是更新包装进去的样子（没被用户再改过）。"""
    try:
        rec = json.loads((Path(root) / 'local' / '更新包改过的文件.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if rel not in rec:
        return False
    f = Path(root) / rel
    if rec[rel] is None:
        return not f.exists()
    return f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == rec[rel]


def _same_as(root, up, rel):
    """本机这个文件是否已经和上游新版一样（都不存在也算一样）。"""
    p = Path(root) / rel
    theirs = _git(root, 'rev-parse', '--verify', '--quiet', f'{up}:{rel}', check=False).strip()
    if not p.exists():
        return not theirs
    if not theirs or not p.is_file():
        return False
    return _git(root, 'hash-object', '--', rel).strip() == theirs


def check(root, fetch=True):
    """返回 dict：up、behind、ahead、current、latest、log、notes、changed、conflicts、same、engine_changed。"""
    root = Path(root)
    if not is_git_install(root):
        raise GitError('这份 Kvideo 不是从 git 装的（没有 .git）：更新用作者发的更新包，见 docs/更新指引.md')
    up = upstream(root)
    remote = up.split('/', 1)[0]
    if remote not in _git(root, 'remote').split():
        raise GitError(f'没设上游仓库（{remote}）：这份不是从 GitHub 克隆的，或者被改过，请用户确认是从哪装的')
    if fetch:
        _git(root, 'fetch', '--quiet', remote, timeout=180)
    if not _git(root, 'rev-parse', '--verify', '--quiet', up, check=False).strip():
        raise GitError(f'找不到上游分支 {up}')
    behind = int(_git(root, 'rev-list', '--count', f'HEAD..{up}').strip() or 0)
    ahead = int(_git(root, 'rev-list', '--count', f'{up}..HEAD').strip() or 0)
    cur = (root / 'VERSION').read_text(encoding='utf-8').strip() if (root / 'VERSION').is_file() else '未知'
    latest = _git(root, 'show', f'{up}:VERSION', check=False).strip() or cur
    res = {'up': up, 'behind': behind, 'ahead': ahead, 'current': cur, 'latest': latest,
           'log': [], 'notes': '', 'changed': [], 'conflicts': [], 'same': [], 'by_pack': [], 'engine_changed': False,
           'local_newer': bool(_ver(cur) and _ver(latest) and _ver(cur) > _ver(latest))}
    if not behind:
        return res
    res['log'] = [l for l in _git(root, 'log', '--format=%ad %s', '--date=short', '-n', '30', f'HEAD..{up}').splitlines() if l.strip()]
    if latest != cur:
        res['notes'] = _git(root, 'show', f'{up}:docs/更新记录/{latest}.md', check=False).strip()
    changed = [l for l in _git(root, 'diff', '--name-only', '-z', 'HEAD', up).split('\0') if l]
    res['changed'] = changed
    res['engine_changed'] = any(f in changed for f in ENGINE_FILES)
    touched = set(changed)
    for rel in _dirty(root):
        if rel not in touched:
            continue
        if _same_as(root, up, rel):
            res['same'].append(rel)
        elif _by_pack(root, rel) and not res['local_newer']:
            res['by_pack'].append(rel)
        else:
            res['conflicts'].append(rel)
    return res


def pull(root):
    """快进到上游。有冲突或本机有自己的提交就不动，返回 (False, check结果)。"""
    root = Path(root)
    res = check(root)
    if not res['behind'] or res['conflicts'] or res['ahead'] or res['local_newer']:
        return False, res
    for rel in res['same'] + res['by_pack']:
        tracked = _git(root, 'ls-files', '--', rel).strip()
        if tracked:
            _git(root, 'checkout', '--', rel)
        else:
            (root / rel).unlink()
    _git(root, 'merge', '--ff-only', '--quiet', res['up'])
    return True, res
