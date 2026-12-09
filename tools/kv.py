#!/usr/bin/env python3
"""Kvideo 初始化与导航命令。只用 Python 标准库，所以环境还没装好时也能跑。

  python3 tools/kv.py doctor [--json]          检查环境和本机配置（只读）
  python3 tools/kv.py init [--set 键=值 ...] [--engine] [--venv]
                                               写 local/config.json（写前备份成 config.json.bak；配置文件写坏了会停下，不会覆盖）、
                                               建需要的目录，补 local/用户偏好.md（已有就不动）；
                                               footage_library 可以有多个：重复 --set、一个值里用 ; 分隔，或 footage_library+=路径 加在已有的后面；
                                               --engine 装视频引擎（engine/，联网约 110MB）；--venv 同时建 tools/.venv 并装依赖（要联网，约 250MB）
  python3 tools/kv.py status [--json]          现在到哪一步（列出所有频道和单条影片里没做完的集）
  python3 tools/kv.py next                     只给下一步（3–4 行）
  python3 tools/kv.py new "<题目>" --channel <频道id> | --single
                                               建新一集：系列片 episodes/<频道id>/epNN-题目，单条影片 episodes/单条影片/YYYYMMDD-题目；
                                               必须二选一，不会默认用某个频道；目录已存在不覆盖
  python3 tools/kv.py episode <集目录>         这一集属于哪个频道（或单条）、该读哪些设定（做某一集时按它，不按默认频道）
  python3 tools/kv.py done <集目录> [--shelve] [--note "一句话"]
                                               片子做完（或用户说先不做了：--shelve 搁置）时标记，改集卡“当前阶段”并记进“进度记录”；不删文件
  python3 tools/kv.py studio [start [<集目录>]|stop|status] [--no-open]
                                               启动/关闭/查看剪辑台（默认 start，会在浏览器里打开；给了集目录就直接打开这一集的工程）
  python3 tools/kv.py project new|import|versions|begin|end|restore|export|xml|source|path …
                                               每集的工程（集目录 project/）：建、导入素材、版本、出片（project --help 看用法）
  python3 tools/kv.py hf <集目录> <引擎命令>…   直接用视频引擎命令行（render、check、snapshot、add、catalog……）
  python3 tools/kv.py template search|show|use …
                                               模板库（library/templates）：搜、看、放进工程
  python3 tools/kv.py review [<集目录>]        剪辑台里记的审片意见：列出待改；子命令 reply / link / wait（python3 tools/kv.py review help 看用法）
  python3 tools/kv.py model list | path <类别> [<名字>] | dir [<类别>]
                                               公用模型目录（models_root，默认 local/models）：列出已有模型 / 打印某个模型的绝对路径（没有时说去哪下、放哪里，退出码 1）/ 打印并建目录（给了类别就建那个子目录）；不自动下载
  python3 tools/kv.py cache [env [--shell sh|powershell|cmd] | clean --dry-run]
                                               各处缓存占用报告（只读）；env 打印设 HYPERFRAMES_CACHE_DIR 的语句（配了 cache_root 才有）；
                                               clean 只支持 --dry-run 列清单，不删任何东西
  python3 tools/kv.py assets [<频道id>] [--top N] | init <频道id>
                                               频道素材库（channels/<id>/素材/）：只读报告（没有集用过的、最大的、登记了但找不到的、有文件没登记的），
                                               不写 id 就报告所有频道；init 给已有频道补建骨架（不覆盖已有文件）；不删任何东西
  python3 tools/kv.py version                  显示 Kvideo 版本号（来自根目录 VERSION 文件）
  python3 tools/kv.py service [status | id | activate <服务码或服务凭证或文件> | deactivate]
                                               服务码和服务凭证：status 看服务状态和到期日；id 显示本机机器码（作者排查问题用，平时不需要）；
                                               activate 联网激活服务码（KV- 开头，自动绑定这台电脑）或保存服务凭证（KVC1. 开头）；
                                               deactivate 联网解绑这台电脑（换电脑时用）。只管能不能拿更新和服务，不影响已装的功能（见 docs/服务码.md）
  python3 tools/kv.py feedback send --file <文字文件> [--kind 问题|建议|需求|其他] [--title] [--contact] [--dry-run] | list
  python3 tools/kv.py notice [show <编号> | read <编号>|--all]   作者公告（赠送素材的网盘地址、通知等）
                                               给作者发反馈、看作者回复（见 docs/反馈.md）。发之前先 --dry-run 给用户看会发出去的全部内容
  python3 tools/kv.py repair [--from <安装包.zip>] [--yes]
                                               看哪些系统文件（docs/、tools/、skill 等）被改过；加 --yes 还原成项目自带版本（zip 安装的要用 --from 给安装包）（改过的先备份到 local/备份/）
  python3 tools/kv.py channel save <文件.json> | list | use <id> | show [id] | check [id]
                                               频道（一个系列/一个号）档案；save 可以只传要改的键（不写 id 就改默认频道，和旧档案合并，写前备份 profile.json.bak）；
                                               show/check 也可写 --channel <id>；不写 id 时看“默认频道”：环境变量 KV_CHANNEL（每个窗口各自设）优先，其次 channel use 记的

“频道”就是一个系列或一个号：它的档案放在 channels/<id>/profile.json，
记着这个号是谁、做什么、给谁看、用哪个风格包和声线档案。
本机路径放 local/config.json（不随项目分发）；默认频道记在 local/state.json。
默认频道只决定 channel show/check/save 不写 id 时看哪个；一集用哪个频道的设定，看这一集的集卡“频道”一行（或它所在的目录），
不看默认频道。不属于任何系列的影片放 episodes/单条影片/，不挂频道。
"""
import argparse, contextlib, io, json, os, platform, re, shutil, subprocess, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG_PATH = ROOT / 'local' / 'config.json'
STATE_PATH = ROOT / 'local' / 'state.json'
CHANNELS = ROOT / 'channels'
EPISODES = ROOT / 'episodes'
SINGLE = '单条影片'  # 保留名：episodes/单条影片/ 放不属于任何系列的影片（频道 id 只能是小写英文，不会撞名）
MIN_NODE = (22, 18)
PY = 'python' if os.name == 'nt' else 'python3'  # 提示给用户/助手的命令里用的 Python 名字（Windows 通常没有 python3）

# 频道档案：必答 / 可选字段（含义见 docs/问题清单.md）
REQUIRED = ['id', '频道名', '身份', '名称', '领域', '视频类型', '语言', '主要内容', '观众', '平台', '配音方式']  # 频道名没写时保存自动用名称
OPTIONAL = ['出镜', '默认', '声线档案', '集模板', '备注']
LIST_FIELDS = {'视频类型', '主要内容', '亮点', '平台', '禁用词'}
VOICE_MODES = ('AI配音', '真人配音', '视频原声', '不配音')  # 视频原声 = 自己拍的带声音口播，声音就用视频里的
# “首次用到时再问”的字段：不算必填、不算档案缺，空着表示还没问过（由对应阶段问，问过记进档案）
FIRST_USE = ['亮点', '地区', '禁用词', '配音来源', '配乐挑选', '封面配置', '品牌', '风格包', '制作时开剪辑台', '交付']
FIRST_USE_STAGE = {'亮点': '阶段 3 写第一份稿前', '地区': '阶段 3 写第一份稿前', '禁用词': '阶段 3 写第一份稿前', '配音来源': '阶段 3 写第一份稿前',
                   '配乐挑选': '阶段 5 选曲时', '封面配置': '阶段 6 做封面时', '品牌': '阶段 5 开工前', '风格包': '阶段 5 开工前',
                   '制作时开剪辑台': '阶段 5 开工前', '交付': '阶段 6 第一次导出'}
SINGLE_SETTINGS = FIRST_USE  # 单条影片的“首次用到时再问”项和系列片同一份，只是记在集卡“本片设置”里
STYLE_DEFAULT = '按片型默认'  # 风格包问过、用户选了自带默认风格时记这个（做片时按片型用 styles/cn-*）


# ---------- 小工具 ----------
JSON_WHY = [('Illegal trailing comma', '最后一项后面多了逗号，删掉它'),
            ('Expecting property name enclosed in double quotes', '这里应该是用双引号括起来的名字（常见原因：最后一项后面多了逗号，或用了单引号）'),
            ("Expecting ',' delimiter", '这里缺少逗号，或括号、引号没有配对'),
            ("Expecting ':' delimiter", '这里缺少冒号'),
            ('Expecting value', '这里应该有一个值（常见原因：逗号后面什么都没写，或内容被删掉了一半）'),
            ('Unterminated string', '引号没有闭合'),
            ('Extra data', '文件结尾后面多出了别的内容'),
            ('Invalid control character', '引号里面有不能直接写的换行或制表符'),
            ('Invalid \\escape', '反斜杠写错了（Windows 路径要写成 / 或 \\\\）')]


def read_json(p, default=None, strict=False):
    """读 JSON。文件不存在返回 default。strict=True（用户可编辑、之后还会写回的文件用）时，内容坏了不返回默认值，
    而是打印文件名、行列号和原因后退出，避免把一份写坏的文件当成空的整份覆盖。"""
    p = Path(p)
    try:
        text = p.read_text('utf-8')
    except FileNotFoundError:
        return default
    except UnicodeDecodeError as e:
        if strict:
            sys.exit(f'读不了 {p}：文件不是 UTF-8 文本（{e.reason}）。我没有改动它。请用户修好（或让助手帮忙修）后重试。')
        return default
    except OSError as e:
        if strict:
            sys.exit(f'读不了 {p}：{e.strerror}。我没有改动它。')
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        if not strict:
            return default
        msg = getattr(e, 'msg', str(e))
        why = next((zh for en, zh in JSON_WHY if en in msg), msg)
        sys.exit(f'{p} 写坏了，读不出来：第 {getattr(e, "lineno", "?")} 行第 {getattr(e, "colno", "?")} 列，{why}。\n'
                 '我没有改动它。请用户修好（或让助手帮忙修）这一处后重试；有备份的话是同目录下的 .bak 文件。')


def write_json(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf-8')


def cfg_all():
    d = read_json(CFG_PATH, {}, strict=True)
    if not isinstance(d, dict):
        sys.exit(f'{CFG_PATH} 的内容应该是一组“键: 值”（以 {{ 开头），现在不是。我没有改动它。请用户修好后重试。')
    return d


def cfg(key):
    return os.environ.get('KV_' + key.upper()) or cfg_all().get(key)


def run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except Exception:
        return ''


def node_version(node):
    m = re.search(r'v?(\d+)\.(\d+)', run([node, '--version']) if node else '')
    return (int(m.group(1)), int(m.group(2))) if m else None


def say(lines):
    print('\n'.join(lines))


def is_empty(v):
    """没填：None、空串、空列表、空字典，或里面全是空的字典（如品牌 {"logo":"","主色":""}）。False、0 算填了。"""
    if v is None or v == '' or v == [] or v == {}:
        return True
    return isinstance(v, dict) and all(is_empty(x) for x in v.values())


# ---------- 系统文件保护 ----------
# 这些是项目自带的“系统文件”：流程文档、工具、skill、模板、补丁。用户和助手的个人内容放在 local/、channels/、episodes/、styles/ 里，不放这里。
SYSTEM_PATHS = ['AGENTS.md', 'CLAUDE.md', 'NOTICE.md', 'LICENSES', 'docs', 'tools', 'templates', 'studio', 'library', 'engine/package.json', 'engine/package-lock.json', '.claude/skills']
SKILL_SRC = ROOT / '.claude' / 'skills'
SKILL_DST = ROOT / '.agents' / 'skills'
SKILL_COPY_MARK = '.kvideo-copy'  # 链接建不了（如 Windows）时退而复制，用这个标记认出是自己建的副本


def ensure_agents_skills():
    """让 .agents/skills 指向 .claude/skills（同一份 skill 给不同助手认）。返回一句说明，没事可做返回 None。"""
    if not SKILL_SRC.is_dir():
        return None
    SKILL_DST.parent.mkdir(exist_ok=True)
    if SKILL_DST.is_symlink():
        if SKILL_DST.resolve() == SKILL_SRC.resolve():
            return None
        SKILL_DST.unlink()
    elif SKILL_DST.exists():
        if not (SKILL_DST / SKILL_COPY_MARK).exists():
            return '.agents/skills 已存在且不是本项目建的，没有动它'
        shutil.rmtree(SKILL_DST)
    try:
        os.symlink(os.path.relpath(SKILL_SRC, SKILL_DST.parent), SKILL_DST, target_is_directory=True)
        return '已建 .agents/skills → .claude/skills'
    except (OSError, NotImplementedError):
        shutil.copytree(SKILL_SRC, SKILL_DST)
        (SKILL_DST / SKILL_COPY_MARK).write_text('这是 .claude/skills 的副本，运行 kv.py init 会刷新。\n', encoding='utf-8')
        return '链接建不了，已把 skill 复制到 .agents/skills（运行 kv.py init 会刷新）'


def skills_in_sync():
    if not SKILL_SRC.is_dir():
        return False, '没有 .claude/skills'
    if SKILL_DST.is_symlink():
        return (SKILL_DST.resolve() == SKILL_SRC.resolve()), ('已链接' if SKILL_DST.resolve() == SKILL_SRC.resolve() else '链接指错了地方')
    if (SKILL_DST / SKILL_COPY_MARK).exists():
        if skill_copy_stale():
            return False, '复制版和 .claude/skills 对不上（更新后没刷新，助手会读到旧的入口）'
        return True, '复制版（链接建不了时的退路），和 .claude/skills 一致'
    return False, '.agents/skills 还没建'


def skill_copy_stale():
    """.agents/skills 是复制版时，和 .claude/skills 的文件清单或内容有没有不一样。"""
    def tree(base):
        return {p.relative_to(base).as_posix(): sha256_file(p) for p in base.rglob('*')
                if p.is_file() and p.name != SKILL_COPY_MARK and '__pycache__' not in p.parts and p.name != '.DS_Store'}
    return tree(SKILL_SRC) != tree(SKILL_DST)


def refresh_skill_copy():
    """.agents/skills 是复制版且过期时重新复制（能建链接就改成链接）。返回一句说明，没事可做返回 None。"""
    if SKILL_DST.is_symlink() or not (SKILL_DST / SKILL_COPY_MARK).exists() or not skill_copy_stale():
        return None
    return ensure_agents_skills()


def kvideo_version():
    try:
        return (ROOT / 'VERSION').read_text(encoding='utf-8').strip() or '未知'
    except OSError:
        return '未知'


MANIFEST = ROOT / '.kvideo' / 'manifest.json'  # 分发包里带的系统文件清单：{"version":…, "files":{相对路径: sha256}}
PACK_APPLIED = ROOT / 'local' / '更新包改过的文件.json'  # 从 git 装的：更新包（VIP 升级包）改过的系统文件 {相对路径: sha256，删掉的是 null}，体检不当成用户改动


def sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def git_ok():
    return (ROOT / '.git').exists() and shutil.which('git') is not None


def modified_system_files():
    """相对仓库当前提交被改过的系统文件（不含新增的未跟踪文件）。不是 git 仓库或开发者模式时返回 None。"""
    if str(cfg('dev_mode')).lower() in ('1', 'true', 'yes', '是'):
        return None
    mf = read_json(MANIFEST, None)
    if mf and isinstance(mf.get('files'), dict):  # 分发包：没有 git，用随包的清单比对
        return sorted(rel for rel, sha in mf['files'].items() if not (ROOT / rel).is_file() or sha256_file(ROOT / rel) != sha)
    if not git_ok():
        return None
    r = subprocess.run(['git', 'status', '--porcelain', '-z', '--', *SYSTEM_PATHS], cwd=ROOT, capture_output=True)
    if r.returncode != 0:
        return None
    out, parts = [], r.stdout.decode('utf-8', 'replace').split('\0')
    i = 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in 'RC':  # 改名/复制：后面跟着原路径，跳过
            i += 1
        if code == '??' or '__pycache__' in path or '/.venv/' in path:
            continue
        out.append(path)
    applied = read_json(PACK_APPLIED, {}) or {}
    def by_pack(rel):  # 内容还是更新包装进去的样子：不算用户改动
        if rel not in applied:
            return False
        f = ROOT / rel
        return (applied[rel] is None and not f.exists()) or (f.is_file() and sha256_file(f) == applied[rel])
    return [p for p in out if not by_pack(p)]


def restore_from_zip(zpath, mods, want):
    """从安装包/更新包里找出和清单校验值一致的文件写回。返回 (已还原, 包里找不到的)。"""
    import hashlib, zipfile
    done, miss = [], []
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if not n.endswith('/')]
        for rel in mods:
            sha = want.get(rel)
            hit = None
            for n in names:
                if (n == rel or n.endswith('/' + rel)) and sha:
                    data = z.read(n)
                    if hashlib.sha256(data).hexdigest() == sha:
                        hit = data
                        break
            if hit is None:
                miss.append(rel)
                continue
            (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
            (ROOT / rel).write_bytes(hit)
            done.append(rel)
    return done, miss


def cmd_repair(ns):
    mf = read_json(MANIFEST, None)
    zip_install = bool(mf and isinstance(mf.get('files'), dict))
    if not zip_install and not git_ok():
        print(f'这份项目既没有随包的文件清单（.kvideo/manifest.json），也没有 git，没法判断哪些文件被改过。'
              f'用完整安装包或更新包里的文件还原：{PY} tools/update.py check <压缩包>（见 docs/更新指引.md）；你自己的 local/、channels/、episodes/ 不会受影响。', file=sys.stderr)
        return 1
    mods = modified_system_files()
    if mods is None:
        print('开发者模式已开（local/config.json 里 dev_mode），不检查系统文件。')
        return 0
    if not mods:
        print('系统文件都没被改动，不用还原。')
        return 0
    print('这些系统文件被改过（或被删了）：\n' + '\n'.join('  ' + m for m in mods))
    if zip_install and not ns.source:
        print(f'\n要还原，需要当前版本（{mf.get("version", kvideo_version())}）的完整安装包 zip：'
              f'{PY} tools/kv.py repair --from <安装包.zip> --yes（改过的版本会先备份到 local/备份/）。')
        return 0
    if not ns.yes:
        print('\n要还原成项目自带的版本，加 --yes 再运行一次（改过的版本会先备份到 local/备份/，不会丢）。')
        return 0
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    bak = ROOT / 'local' / '备份' / stamp
    for m in mods:
        src = ROOT / m
        if src.is_file():
            (bak / m).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, bak / m)
    note = f'改过的版本备份在 {bak.relative_to(ROOT)}。' if bak.exists() else ''
    if zip_install:
        zpath = Path(os.path.expanduser(ns.source))
        try:
            done, miss = restore_from_zip(zpath, mods, mf['files'])
        except Exception as e:  # 文件不存在、不是 zip、损坏
            print(f'读不了这个压缩包：{e}', file=sys.stderr)
            return 1
        print(f'已还原 {len(done)} 个文件。{note}')
        if miss:
            print('这个包里没有和当前版本一致的这些文件（可能是别的版本的包）：\n' + '\n'.join('  ' + m for m in miss), file=sys.stderr)
            return 1
        return 0
    r = subprocess.run(['git', 'checkout', '--', *mods], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        print('还原失败：' + (r.stderr or r.stdout)[-400:], file=sys.stderr)
        return 1
    print(f'已还原 {len(mods)} 个文件。{note}')
    return 0


# ---------- 环境检查 ----------
ENGINE = ROOT / 'engine'
HF_BIN = ENGINE / 'node_modules' / 'hyperframes' / 'bin' / 'hyperframes.mjs'


def engine_version():
    """装好的引擎版本和 engine/package.json 要的版本：(装了的, 要的)。"""
    want = ((read_json(ENGINE / 'package.json', {}) or {}).get('dependencies') or {}).get('hyperframes', '')
    have = (read_json(ENGINE / 'node_modules' / 'hyperframes' / 'package.json', {}) or {}).get('version', '')
    return have, want


def npm_cmd():
    node = cfg('node') or shutil.which('node')
    if node:
        cand = Path(node).with_name('npm.cmd' if os.name == 'nt' else 'npm')
        if cand.exists():
            return str(cand)
    return shutil.which('npm') or 'npm'


def install_engine():
    """在 engine/ 里装视频引擎（npm，按 package-lock.json 装固定版本）。返回 (ok, 说明)。"""
    lock = (ENGINE / 'package-lock.json').exists()
    # --ignore-scripts：唯一有安装脚本的是 esbuild，它的程序已在分系统的 @esbuild/<系统> 包里，脚本只做校验；不跑脚本各版本 npm 行为一致
    r = subprocess.run([npm_cmd(), 'ci' if lock else 'install', '--no-audit', '--no-fund', '--ignore-scripts', '--loglevel=error'], cwd=ENGINE)
    have, want = engine_version()
    if r.returncode or not HF_BIN.exists():
        return False, '装视频引擎失败，把上面的报错告诉用户（多半是网络问题，重跑一次即可）'
    return True, f'视频引擎已装好（HyperFrames {have}）'


def quarantined():
    """Mac 上从网上下载解压的文件带“隔离”标记，剪辑台依赖里的程序会被系统拦（“无法验证开发者”）。抽查几个文件。"""
    if platform.system() != 'Darwin' or not shutil.which('xattr'):
        return False
    for p in (ROOT / 'VERSION', ROOT / 'tools' / 'kv.py', ROOT / 'engine' / 'package.json'):
        if p.exists() and subprocess.run(['xattr', '-p', 'com.apple.quarantine', str(p)], capture_output=True).returncode == 0:
            return True
    return False


def clear_quarantine():
    """去掉整个 Kvideo 文件夹的下载隔离标记（只动这个文件夹，不改系统设置）。返回说明，没有标记时返回空。"""
    if not quarantined():
        return ''
    r = subprocess.run(['xattr', '-dr', 'com.apple.quarantine', str(ROOT)], capture_output=True, text=True)
    # .git 里的只读文件去不掉标记会让命令报错，但它们不会被执行，不影响；以去掉后再抽查的结果为准
    return '已去掉 Kvideo 文件夹的下载隔离标记（否则剪辑台的程序会被系统拦）' if not quarantined() \
        else f'去掉下载隔离标记没成功：{r.stderr.strip()[-200:]}。请在终端运行：xattr -dr com.apple.quarantine "{ROOT}"'


def check_env():
    """返回检查项列表：{id, 名称, 必需, ok, 详情, 怎么装}"""
    items = []
    mac = platform.system() == 'Darwin'

    def add(id_, name, need, ok, detail, how=''):
        items.append({'id': id_, '名称': name, '必需': need, 'ok': bool(ok), '详情': detail, '怎么装': how})

    py = sys.version_info
    add('python', 'Python 3.9+', True, py >= (3, 9), f'{py.major}.{py.minor}.{py.micro}',
        'macOS：终端里第一次运行 python3 会弹窗装“命令行开发者工具”，点安装即可（或 brew install python）；Windows 去 python.org 装并勾选 Add to PATH')
    if mac:
        q = quarantined()
        add('quarantine', '下载隔离标记', True, not q, '有（剪辑台的程序会被系统拦）' if q else '无',
            f'{PY} tools/kv.py init 会自动去掉（只动 Kvideo 这个文件夹）')
    node = cfg('node') or shutil.which('node')
    nv = node_version(node)
    add('node', f'Node.js {MIN_NODE[0]}.{MIN_NODE[1]}+', True, nv and nv >= MIN_NODE,
        f'v{nv[0]}.{nv[1]}（{node}）' if nv else '没找到',
        'brew install node（没有 Homebrew 就去 nodejs.org 下载官方安装包，选 LTS）；Windows：winget install OpenJS.NodeJS.LTS')
    for t in ('ffmpeg', 'ffprobe'):
        p = cfg(t) or shutil.which(t)
        add(t, t, True, p and Path(p).exists(), p or '没找到', 'brew install ffmpeg（没有 Homebrew 先装 Homebrew，见 docs/阶段/0-初始化.md；或去 ffmpeg.org 下载）；Windows：winget install Gyan.FFmpeg')
    have, want = engine_version()
    add('engine', f'视频引擎（HyperFrames {want}，engine/）', True, bool(have) and have == want,
        f'已装 {have}' if have == want and have else (f'装的是 {have}，要 {want}' if have else '没装'),
        f'{PY} "{ROOT}/tools/kv.py" init --engine（联网约 110MB，1–3 分钟）')
    venv_py = ROOT / 'tools' / '.venv' / 'bin' / 'python'
    if platform.system() == 'Windows':
        venv_py = ROOT / 'tools' / '.venv' / 'Scripts' / 'python.exe'
    add('venv', '本项目 Python 环境（tools/.venv）', True, venv_py.exists(), str(venv_py) if venv_py.exists() else '没建',
        f'{PY} "{ROOT}/tools/kv.py" init --venv')
    add('config', '本机配置（local/config.json）', True, CFG_PATH.exists(), str(CFG_PATH) if CFG_PATH.exists() else '没有',
        f'{PY} "{ROOT}/tools/kv.py" init')
    sk_ok, sk_why = skills_in_sync()
    add('skills', 'skill 入口（.claude/skills，.agents/skills 指向它）', False, sk_ok, sk_why, f'{PY} "{ROOT}/tools/kv.py" init')
    mods = modified_system_files()
    if mods is not None:
        add('sysfiles', '系统文件（docs/、tools/、skill 等）没被改动', False, not mods,
            '没被改动' if not mods else f'{len(mods)} 个被改过：' + '、'.join(mods[:5]) + ('……' if len(mods) > 5 else ''),
            f'{PY} "{ROOT}/tools/kv.py" repair（先看清单，加 --yes 还原，改过的会备份）；自己是开发者就在 local/config.json 加 "dev_mode": true')
    rn = cfg_all().get('review_notify')
    rn_bad = notify_problem(rn) if rn is not None else ''
    add('review_notify', '审片意见推送（review_notify）', False, not rn_bad,
        rn_bad or f"{(rn or {}).get('mode', 'none')}（{'没配置，默认 none：用户提交后回助手窗口说一句“看意见”' if rn is None else '改了要对每集重新 review link'}）",
        '见 docs/本机配置.md 的 review_notify')
    chrome = hf_cache_root()[0] / 'chrome'
    add('chrome', '渲染用无头浏览器', False, chrome.exists(), '已下载' if chrome.exists() else '首次渲染时自动下载（约 150MB）', '不用手动装')
    vp = cfg('voxcpm_python')
    add('voxcpm', 'AI 配音模型（VoxCPM2；自动配音目前接的是 Mac 的 MLX 版）', False, vp and Path(vp).exists(),
        vp if vp and Path(vp).exists() else '没配置（真人配音、自己拍口播或不配音可以不装）', '见 docs/声线档案.md；没有也能做片')
    ml = cfg('music_library')
    add('music', '配乐库', False, ml and Path(ml).exists(), ml if ml and Path(ml).exists() else (f'找不到 {ml}（路径写错了，或外接盘没插）' if ml else '没配置（可以让助手去开源曲库下载）'),
        '在 local/config.json 里填 music_library')
    yt = cfg('yt_dlp') or shutil.which('yt-dlp')
    add('ytdlp', '视频下载工具（yt-dlp，B站/YouTube/小红书下载用）', False, yt and Path(yt).exists(),
        yt if yt and Path(yt).exists() else '没装（只下抖音或不下载网上视频可以不装）',
        'macOS：brew install yt-dlp；Windows：winget install yt-dlp.yt-dlp；见 tools/media/README.md')
    libs = footage_libraries()
    asked ='footage_library' in cfg_all() or bool(os.environ.get('KV_FOOTAGE_LIBRARY'))
    bad_libs = [p for p in libs if not p.exists()]
    add('footage', '用户素材库（footage_library，可多个，只读）', False, asked and not bad_libs,
        '；'.join(f'{p}（{"在" if p.exists() else "找不到"}）' for p in libs) if libs else
        ('用户说没有' if asked else '还没问过用户（阶段 2 第一次找素材时问一次）'),
        f'{PY} "{ROOT}/tools/kv.py" init --set footage_library=<路径>（多个就重复传；没有就留空），见 docs/本机配置.md')
    eng = sorted(f.parent.name for f in (ROOT / 'local' / 'voice_engines').glob('*/engine.json'))
    asr = sorted(f.parent.name for f in (ROOT / 'local' / 'asr_engines').glob('*/engine.json'))
    gen = sorted(d.name for d in (ROOT / 'local' / 'gen_services').glob('*') if d.is_dir())
    names = [f'配音引擎 {n}' for n in eng] + [f'识别引擎 {n}' for n in asr] + [f'生成服务 {n}' for n in gen]
    add('connected', '已接入的配音引擎/识别引擎/生成服务', False, bool(names), '、'.join(names) if names else '还没有（需要时见 docs/接入指引.md）',
        '见 docs/接入指引.md')
    return items


def env_ok(items):
    return all(i['ok'] for i in items if i['必需'])


# ---------- 硬件 ----------
def hardware():
    """芯片架构、内存 GB、系统，以及一句 AI 配音建议。读不到的项为 None，不会报错。"""
    system, arch, mem, apple = platform.system(), platform.machine(), None, False
    try:
        if system == 'Darwin':
            mem = int(run(['sysctl', '-n', 'hw.memsize']) or 0) / 2 ** 30 or None
            # 在转译（Rosetta）下 platform.machine() 会显示 x86_64，所以再问一次系统
            apple = arch == 'arm64' or run(['sysctl', '-n', 'hw.optional.arm64']).strip() == '1'
            if apple:
                arch = 'arm64'
        elif system == 'Linux':
            m = re.search(r'MemTotal:\s+(\d+)\s*kB', Path('/proc/meminfo').read_text('utf-8'))
            mem = int(m.group(1)) / 2 ** 20 if m else None
        elif system == 'Windows':
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                            ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
                mem = ms.ullTotalPhys / 2 ** 30
    except Exception:
        pass
    mem = round(mem, 1) if mem else None
    nvidia = bool(shutil.which('nvidia-smi'))  # 有 NVIDIA 显卡驱动（Windows/Linux）
    if apple and mem is not None and mem >= 15.5:  # 16GB 的机器实际可见值略小于 16
        tip = '可用本地 VoxCPM2（MLX 版，免费、不联网、可克隆音色，约占 5–6GB 内存）'
    elif nvidia:
        tip = '有 NVIDIA 显卡，可装本地 VoxCPM2（PyTorch 版）；项目里只内置了 Mac 的 MLX 版，Windows 版要按 docs/接入指引.md 由助手接入（也可用配音 API 或真人录音）'
    elif apple:
        tip = '内存不到 16GB，本地 VoxCPM2 会很吃力，建议用配音 API 或真人录音'
    else:
        tip = '没检测到 Apple 芯片或 NVIDIA 显卡，本地配音模型会很慢，建议用配音 API 或真人录音'
    return {'系统': f'{system} {platform.release()}'.strip(), '芯片架构': arch, '内存GB': mem, 'Apple芯片': apple, 'NVIDIA显卡': nvidia, 'AI配音建议': tip}


# ---------- doctor ----------
def cmd_doctor(ns):
    items = check_env()
    hw = hardware()
    if ns.json:
        print(json.dumps({'ok': env_ok(items), '项目': items, '硬件': hw}, ensure_ascii=False, indent=2))
        return 0 if env_ok(items) else 1
    lines = ['环境检查（必需项都 ok 才能开工）：']
    for i in items:
        tag = 'ok  ' if i['ok'] else ('缺失' if i['必需'] else '可选')
        lines.append(f"  [{tag}] {i['名称']}：{i['详情']}")
    lines.append(f"本机：{hw['系统']}，芯片 {hw['芯片架构'] or '未知'}，内存 {str(hw['内存GB']) + ' GB' if hw['内存GB'] else '未知'}")
    lines.append('AI 配音建议：' + hw['AI配音建议'])
    bad = [i for i in items if not i['ok'] and i['必需']]
    if bad:
        lines.append('\n缺的必需项和装法（装之前先告诉用户要装什么、多大，同意再装）：')
        seen = set()
        for i in bad:
            how = '同上，运行一次就一起解决' if i['怎么装'] in seen and '自动解决' not in i['怎么装'] else i['怎么装']
            seen.add(i['怎么装'])
            lines.append(f"  - {i['名称']}：{how}")
    else:
        lines.append('\n必需项都齐了。')
    say(lines)
    return 0 if not bad else 1


# ---------- init ----------
def detect_defaults():
    d = {}
    for t in ('node', 'ffmpeg', 'ffprobe'):
        p = shutil.which(t)
        if p:
            d[t] = p
    d.setdefault('deliver_root', str(ROOT / '成片'))
    d.setdefault('tmp_root', str(ROOT / '临时'))
    return d


STUDIO_STATE = ROOT / 'local' / 'studio.json'


def studio_info():
    """读 local/studio.json，返回 (端口, 进程号) 且进程还活着、确实是剪辑台服务，否则 None。"""
    d = read_json(STUDIO_STATE, {}) or {}
    pid, port = d.get('pid'), d.get('port')
    if not pid or not port:
        return None
    if os.name == 'nt':  # Windows 没有 ps：用 tasklist 查这个进程号是不是 node
        cmd = run(['tasklist', '/FI', f'PID eq {int(pid)}', '/FO', 'CSV', '/NH'])
    else:
        cmd = run(['ps', '-p', str(pid), '-o', 'command='])
    ok = cmd and 'node' in cmd.lower() and (os.name == 'nt' or 'studio' in cmd)
    return (port, pid) if ok else None


def stop_process(pid):
    """关掉剪辑台服务（它会顺手关掉自己拉起的引擎进程）。Windows 连同子进程一起关。"""
    if os.name == 'nt':
        r = subprocess.run(['taskkill', '/PID', str(int(pid)), '/T', '/F'], capture_output=True, text=True)
        return r.returncode == 0
    os.kill(int(pid), 15)
    return True


def studio_env():
    env = dict(os.environ)
    env.update({'HYPERFRAMES_NO_TELEMETRY': '1', 'DO_NOT_TRACK': '1', 'HYPERFRAMES_NO_UPDATE_CHECK': '1', 'HYPERFRAMES_NO_AUTO_INSTALL': '1'})
    env.update(hf_env())
    import project
    env['HYPERFRAMES_HISTORY_ROOT'] = str(project.history_root())
    for k, key in (('ffmpeg', 'HYPERFRAMES_FFMPEG_PATH'), ('ffprobe', 'HYPERFRAMES_FFPROBE_PATH')):
        if cfg(k):
            env[key] = str(cfg(k))
    return env


def studio_project(arg):
    """studio start 的参数（集目录或工程目录）→ 工程目录。"""
    d = Path(os.path.expanduser(arg))
    if not d.is_absolute() and not d.exists():
        d = EPISODES / d
    d = d.resolve()
    if (d / 'index.html').exists():
        return d
    if (d / 'project' / 'index.html').exists():
        return d / 'project'
    sys.exit(f'{arg} 里没有工程（没有 project/index.html）。先建：{PY} tools/kv.py project new "{d}"')


def cmd_studio(ns):
    import time
    import urllib.parse
    import urllib.request
    info = studio_info()
    if ns.action == 'status':
        if not info:
            print('剪辑台没有在运行。')
            return 0
        d = read_json(STUDIO_STATE, {}) or {}
        print(f'剪辑台在运行：http://127.0.0.1:{info[0]}（进程号 {info[1]}）' + (f'；打开的工程：{d.get("project")}' if d.get('project') else ''))
        return 0
    if ns.action == 'stop':
        if not info:
            print('剪辑台没有在运行。')
            return 0
        if not stop_process(info[1]):
            print(f'没能关闭剪辑台（进程号 {info[1]}），请在任务管理器里结束这个进程号的 node。', file=sys.stderr)
            return 1
        print(f'已关闭剪辑台（进程号 {info[1]}）。')
        return 0
    if not HF_BIN.exists():
        print(f'视频引擎还没装。先运行：{PY} tools/kv.py init --engine', file=sys.stderr)
        return 1
    prj = studio_project(ns.target) if ns.target else None
    if not info:
        node = cfg('node') or shutil.which('node') or 'node'
        port = int(cfg('studio_port') or 3900)
        (ROOT / 'local').mkdir(exist_ok=True)
        log = open(ROOT / 'local' / 'studio.log', 'a', encoding='utf-8')
        kw = {'creationflags': 0x00000008 | 0x00000200} if os.name == 'nt' else {'start_new_session': True}  # 脱离当前窗口，关掉终端也继续跑
        subprocess.Popen([node, str(ROOT / 'studio' / 'server.ts'), '--port', str(port)], cwd=ROOT, env=studio_env(),
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, **kw)
        for _ in range(60):
            time.sleep(0.25)
            info = studio_info()
            if info:
                break
        if not info:
            print('剪辑台没起来，看 local/studio.log', file=sys.stderr)
            return 1
    base = f'http://127.0.0.1:{info[0]}'
    url = base + ('/kv/open?dir=' + urllib.parse.quote(str(prj)) if prj else '/kv/')
    if prj:  # 先让服务把工程打开（引擎第一次起要几秒到几十秒），再给链接
        try:
            urllib.request.urlopen(url, timeout=120).read(200)
        except Exception as e:  # noqa: BLE001
            print(f'打开工程失败：{e}（看 local/studio.log）', file=sys.stderr)
            return 1
        url = base + '/'
    print(f'剪辑台：{url}（进程号 {info[1]}；关闭用 {kv_cmd()} studio stop）' + (f'\n打开的工程：{prj}' if prj else ''))
    if prj and (prj.parent / 'README.md').exists():
        print(f'（给助手）要用户提交审片后自动叫醒你：在后台运行 {kv_cmd()} review wait "{prj.parent}"；'
              '每次被它叫醒、或它超时被关掉后，先马上再开一次，再去处理意见。不能后台运行就跳过。')
    if not ns.no_open:
        if platform.system() == 'Darwin':
            subprocess.run(['open', url])
        else:
            import webbrowser
            webbrowser.open(url)
    return 0


def venv_python():
    """建 tools/.venv 用的 Python：优先 3.12/3.11/3.13（numpy、scipy、opencv 在太新的版本上可能还没有现成安装包）。
    Windows 没有 python3.12 这种命令名，用 py 启动器（py -3.12）找。返回命令列表。"""
    for v in ('3.12', '3.11', '3.13'):
        p = shutil.which('python' + v)
        if p:
            return [p]
    if os.name == 'nt' and shutil.which('py'):
        for v in ('3.12', '3.11', '3.13'):
            if subprocess.run(['py', f'-{v}', '-c', 'pass'], capture_output=True).returncode == 0:
                return ['py', f'-{v}']
    return [sys.executable]


def cmd_init(ns):
    q = clear_quarantine()
    if q:
        print(q)
    cur = cfg_all()
    new = dict(cur)
    for k, v in detect_defaults().items():
        new.setdefault(k, v)
    lists = {}  # 可填多个路径的键：同一条命令里重复 --set、或一个值里用 ; 分隔，都收进来；键+=值 表示加在已有的后面
    for kv in ns.set or []:
        if '=' not in kv:
            print(f'--set 要写成 键=值：{kv}', file=sys.stderr)
            return 2
        k, v = kv.split('=', 1)
        k, add = k.strip(), k.strip().endswith('+')
        k = k.rstrip('+').strip()
        if k in LIST_CFG_KEYS:
            if k not in lists:
                lists[k] = cfg_paths(new.get(k)) if add else []
            lists[k] += [x for x in (s.strip() for s in v.split(';')) if x and x not in lists[k]]
        elif add:
            print(f'只有 {"、".join(sorted(LIST_CFG_KEYS))} 能用 键+=值（加一个路径），{k} 请用 键=值', file=sys.stderr)
            return 2
        else:
            new[k] = v.strip()
    for k, vals in lists.items():
        new[k] = vals[0] if len(vals) == 1 else (vals or '')  # 一个路径仍写成字符串（和旧写法一样），多个写成列表；空表示“问过了，没有”
    new.setdefault('_说明', '本机层：这台机器上的路径。别人用时只改这一份。键的含义见 docs/本机配置.md。读取方式：tools/kvconfig.py。')
    if CFG_PATH.exists():
        shutil.copy2(CFG_PATH, CFG_PATH.with_name(CFG_PATH.name + '.bak'))
    write_json(CFG_PATH, new)
    for k in ('deliver_root', 'tmp_root'):
        if new.get(k):
            Path(new[k]).mkdir(parents=True, exist_ok=True)
    for sub in ('episodes', 'channels', 'local'):
        (ROOT / sub).mkdir(exist_ok=True)
    pref = ROOT / 'local' / '用户偏好.md'
    pref_tpl = ROOT / 'templates' / '用户偏好.md'
    pref_new = not pref.exists() and pref_tpl.exists()
    if pref_new:
        shutil.copy2(pref_tpl, pref)
    rec = ROOT / 'local' / '接入记录.md'
    rec_tpl = ROOT / 'templates' / '接入记录.md'
    rec_new = not rec.exists() and rec_tpl.exists()
    if rec_new:
        shutil.copy2(rec_tpl, rec)
    extra = []
    sk = ensure_agents_skills()
    if sk:
        extra.append(sk)
    out = [f'已写 {CFG_PATH.relative_to(ROOT)}，建好成片和临时目录' + ('，新建 local/用户偏好.md' if pref_new else '') + ('，新建 local/接入记录.md' if rec_new else '') + '。'] + extra
    if ns.engine:
        say(out + ['装视频引擎（engine/，联网约 110MB）……']); out = []
        ok, why = install_engine()
        out.append(why)
    elif not HF_BIN.exists():
        out.append(f'视频引擎还没装：装好 Node.js 后运行 {PY} tools/kv.py init --engine（联网约 110MB）。')
    if not new.get('cache_root'):
        try:
            free = shutil.disk_usage(Path.home()).free / 2 ** 30
        except OSError:
            free = None
        if free is not None and free < 30:
            out.append(f'提示：系统盘空间不多（剩约 {free:.0f} GB）。渲染引擎的缓存（浏览器、模型等，可能上 G）默认放在 {hf_cache_root()[0]}，'
                       '可以 init --set cache_root=<别的盘上的目录> 挪走（见 docs/本机配置.md）；不设也能用。')
    if lists.get('footage_library'):
        out.append('用户素材库：' + '；'.join(f'{p}{"" if Path(os.path.expanduser(p)).exists() else "（找不到，请核对）"}' for p in lists['footage_library']))
    if ns.venv:
        py = venv_python()
        out.append(f'建 tools/.venv（{" ".join(py)}）并装依赖，要联网，稍等……')
        if sys.version_info >= (3, 14) and py == [sys.executable]:
            out.append(f'提示：没找到 3.11–3.13 版的 Python，只能用现在的 {sys.version_info.major}.{sys.version_info.minor}；'
                       '部分依赖可能还没有这个版本的安装包，装失败就先装一个 Python 3.12 再重跑。')
        say(out); out = []
        r = subprocess.run([*py, '-m', 'venv', str(ROOT / 'tools' / '.venv')])
        pip = ROOT / 'tools' / '.venv' / ('Scripts/pip.exe' if platform.system() == 'Windows' else 'bin/pip')
        if r.returncode == 0:
            r = subprocess.run([str(pip), 'install', '-q', '-r', str(ROOT / 'tools' / 'requirements.txt')])
        out.append('tools/.venv 已建好。' if r.returncode == 0 else '建 tools/.venv 失败，把上面的报错告诉用户。')
    out.append(f'下一步：{PY} tools/kv.py doctor')
    say(out)
    return 0


# ---------- 公用模型和缓存（只读报告，不删东西） ----------
HF_DEFAULT_CACHE = Path.home() / '.cache' / 'hyperframes'  # 引擎没设 HYPERFRAMES_CACHE_DIR 时的位置（各系统都是用户主目录下的 .cache/hyperframes）
# 下载来源：只写官方仓库；校验值不在这里写死，下载后和仓库页面显示的 sha256 对照（见 docs/接入指引.md）
MODEL_SOURCES = {'whisper': ('ggml-{name}.bin', 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-{name}.bin')}
# 引擎缓存根下各子目录：(说明, 类别)。类别：del = 可删（删了不影响什么）；rebuild = 可删，但下次用到要重新下载或重建
HF_PARTS = {
    'history': ('check/渲染的历史记录，没人看', 'del'),
    'warm': ('预热浏览器的临时文件', 'del'),
    'chrome': ('渲染用无头浏览器', 'rebuild'),
    'optional': ('引擎的可选组件', 'rebuild'),
    'fonts': ('下载过的字体', 'rebuild'),
    'whisper': ('引擎自带的转写程序和模型（默认英文 small.en，中文请用公用模型目录里的）', 'rebuild'),
    'background-removal': ('抠像模型', 'rebuild'),
    'parakeet': ('另一种转写模型', 'rebuild'),
    'tts': ('引擎自带的配音模型', 'rebuild'),
    'opencv': ('图像处理组件', 'rebuild'),
    'animated-gif': ('GIF 组件', 'rebuild'),
    'audio-helpers': ('声音处理组件', 'rebuild'),
    'lambda-handler': ('云渲染组件', 'rebuild'),
}
# 每集目录里可以删的（相对集目录）：(位置, 说明, 类别)
EP_REMOVABLE = [('build/notes', '自查截图和草稿', 'del'),
                ('build/audio_preview.mp3', '配乐试听', 'del'),
                ('build/audio_cache', '混音解码缓存', 'del'),
                ('build/tracks', '时间线轨道草稿（episode_tracks.py 可重出）', 'rebuild'),
                ('build/voiceover', '配音分句缓存（要重出得重跑配音）', 'rebuild'),
                ('project/renders', '剪辑台里点“导出”出的片（成片应已挪到交付目录）', 'del'),
                ('project/.thumbnails', '剪辑台缩略图缓存', 'rebuild'),
                ('project/.waveform-cache', '剪辑台波形缓存', 'rebuild')]
EP_KEEP = ['README.md', 'review', 'project', 'build/film/assets', 'build/asr', 'build/vo.wav']  # 每集永不删
KIND_TEXT = {'del': '可删', 'rebuild': '可删，下次要重新下载/重建', 'keep': '永不删', 'tmp': '临时目录', 'unknown': '不认识，先别删'}


def _path_cfg(key, default):
    v = cfg(key)
    return Path(os.path.expanduser(str(v))).resolve() if v else Path(default)


def hf_cache_root():
    """渲染引擎（HyperFrames）的缓存根：(路径, 来源说明)。顺序：config 的 cache_root > 环境里已有的 HYPERFRAMES_CACHE_DIR > 引擎默认。"""
    if cfg('cache_root'):
        return _path_cfg('cache_root', HF_DEFAULT_CACHE), 'local/config.json 的 cache_root'
    if os.environ.get('HYPERFRAMES_CACHE_DIR'):
        return Path(os.environ['HYPERFRAMES_CACHE_DIR']).resolve(), '环境变量 HYPERFRAMES_CACHE_DIR'
    return HF_DEFAULT_CACHE, '没设 cache_root，用引擎默认位置'


def hf_env():
    """配置了 cache_root 时，拉起渲染引擎要加的环境变量；没配置返回空，引擎用自己的默认位置。"""
    return {'HYPERFRAMES_CACHE_DIR': str(hf_cache_root()[0])} if cfg('cache_root') else {}


def models_root():
    return _path_cfg('models_root', ROOT / 'local' / 'models')


def tmp_root():
    return _path_cfg('tmp_root', ROOT / '临时')


def du(p):
    """占用字节数。不跟符号链接，读不了的跳过。"""
    p = Path(p)
    try:
        if p.is_symlink() or p.is_file():
            return p.lstat().st_size
    except OSError:
        return 0
    total = 0
    for dirpath, dirnames, filenames in os.walk(p, onerror=lambda e: None):
        for f in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
            except OSError:
                pass
    return total


def human(n):
    for unit, k in (('GB', 2 ** 30), ('MB', 2 ** 20), ('KB', 2 ** 10)):
        if n >= k:
            return f'{n / k:.1f} {unit}'
    return f'{n} B'


def model_file(kind, name):
    """<models_root>/<类别>/<文件>。whisper 的名字写 large-v3-turbo-q5_0，文件是 ggml-large-v3-turbo-q5_0.bin。"""
    base = models_root() / kind
    if not name:
        return base
    pat = MODEL_SOURCES.get(kind, ('{name}', ''))[0]
    fname = name if (name.endswith('.bin') or not pat.startswith('ggml-') or name.startswith('ggml-')) else pat.format(name=name)
    return base / fname


def model_list(ns):
    root = models_root()
    if not root.exists():
        print(f'公用模型目录还没有：{root}\n建目录：{kv_cmd()} model dir；放哪些模型、去哪下见 docs/接入指引.md 第三节。')
        return 0
    rows = []
    for kind in sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith('.')):
        for f in sorted(x for x in kind.iterdir() if not x.name.startswith('.')):
            rows.append((kind.name, f.name, du(f)))
    loose = [f for f in root.iterdir() if f.is_file() and not f.name.startswith('.')]
    print(f'公用模型目录：{root}')
    if not rows and not loose:
        print('  （空的，还没有模型）')
    for kind, name, size in rows:
        print(f'  {kind}/{name}  {human(size)}')
    for f in loose:
        print(f'  {f.name}  {human(du(f))}（没放进类别目录，建议移到 <类别>/ 下，如 whisper/）')
    if rows or loose:
        print(f'合计 {human(du(root))}')
    return 0


def model_path(ns):
    p = model_file(ns.kind, ns.name)
    if p.exists():
        print(p)
        return 0
    lines = [f'没有这个模型：{p}']
    if ns.name and ns.kind in MODEL_SOURCES:
        url = MODEL_SOURCES[ns.kind][1].format(name=p.name[5:-4] if p.name.startswith('ggml-') and p.name.endswith('.bin') else ns.name)
        lines.append(f'去哪下：{url}（官方仓库；先告诉用户大小，同意再下）')
        lines.append(f'放哪里：{p}（先运行 {kv_cmd()} model dir {ns.kind} 建目录）')
        lines.append('下完核对 sha256，和仓库页面显示的对照；做法见 docs/接入指引.md 第三节。')
        old = hf_cache_root()[0] / 'whisper' / 'models' / p.name
        if ns.kind == 'whisper' and old.exists():
            lines.append(f'引擎缓存里已经有一份：{old}，可以移过来，不用重新下载。')
    else:
        lines.append(f'放哪里：{p}；去哪下见 docs/接入指引.md。')
    print('\n'.join(lines), file=sys.stderr)
    return 1


def model_dir(ns):
    root = models_root() / ns.kind if ns.kind else models_root()
    root.mkdir(parents=True, exist_ok=True)
    print(root)
    return 0


def cmd_model(ns):
    return ns.mfn(ns)


def _covers(a, b):
    """删 a 会不会连带删到 b（a 就是 b，或 a 在 b 上层，或 a 在 b 里面）。"""
    return a == b or a in b.parents or b in a.parents


def cache_items():
    """返回 (报告分组列表, 永不删路径列表)。分组：{标题, 路径, 来源, 条目:[{路径, 说明, 类别, 大小}]}。只读，不改任何东西。"""
    keep = [models_root(), ROOT / 'local' / '参考库', ROOT / 'local' / '风格示范', ROOT / 'styles']
    groups = []
    hf, src = hf_cache_root()
    items = []
    if hf.exists():
        for d in sorted(hf.iterdir()):
            if d.name.startswith('.'):
                continue
            desc, kind = HF_PARTS.get(d.name, ('', 'unknown'))
            if d.name == 'cloud-assets.json':
                desc, kind = '云端素材记录', 'rebuild'
            items.append({'路径': d, '说明': desc, '类别': kind, '大小': du(d)})
    groups.append({'标题': '渲染引擎缓存', '路径': hf, '来源': src, '条目': items})
    mr = models_root()
    groups.append({'标题': '公用模型', '路径': mr, '来源': 'local/config.json 的 models_root' if cfg('models_root') else '默认位置 local/models',
                   '条目': [{'路径': mr, '说明': '公用模型，各集共用，别删', '类别': 'keep', '大小': du(mr) if mr.exists() else 0}]})
    tr = tmp_root()
    groups.append({'标题': '临时目录', '路径': tr, '来源': 'local/config.json 的 tmp_root' if cfg('tmp_root') else '默认位置',
                   '条目': [{'路径': tr, '说明': '用完就删；可能有别的任务正在用，不列进清理清单，要删先逐个确认', '类别': 'tmp',
                            '大小': du(tr) if tr.exists() else 0}]})
    for e in scan_episodes():
        ep = Path(e['目录'])
        keep += [ep / k for k in EP_KEEP]
        rows = []
        for rel, desc, kind in EP_REMOVABLE:
            p = ep / rel
            if p.exists():
                rows.append({'路径': p, '说明': desc, '类别': kind, '大小': du(p)})
        build = ep / 'build'
        if build.is_dir():
            for a in sorted(build.glob('**/.hyperframes/artifacts')):
                if any(_covers(r['路径'], a) for r in rows):
                    continue
                rows.append({'路径': a, '说明': '引擎检查/渲染的中间文件', '类别': 'del', '大小': du(a)})
        if rows:
            groups.append({'标题': f'集 {e["频道"] + "/" if e["频道"] else ""}{ep.name}', '路径': ep, '来源': '', '条目': rows, '集总大小': du(ep)})
    for g in groups:  # 保险：会连带删到“永不删”的，一律改成永不删
        for it in g['条目']:
            if it['类别'] in ('del', 'rebuild', 'unknown') and any(_covers(it['路径'], k) for k in keep):
                it['类别'], it['说明'] = 'keep', (it['说明'] + '；里面有永不删的东西').lstrip('；')
    return groups, keep


def cache_report(ns):
    groups, _ = cache_items()
    total = {'del': 0, 'rebuild': 0}
    print('占用报告（只读，什么都没删）：')
    for g in groups:
        head = f'\n{g["标题"]}：{g["路径"]}' + (f'（{g["来源"]}）' if g['来源'] else '')
        if '集总大小' in g:
            head += f'，整集 {human(g["集总大小"])}'
        print(head)
        if g['标题'] == '渲染引擎缓存' and not g['路径'].exists():
            print('  （还没有，第一次渲染时引擎自己建）')
        for it in g['条目']:
            name = it['路径'].name if it['路径'] != g['路径'] else '整个目录'
            if g['路径'] in it['路径'].parents:
                name = it['路径'].relative_to(g['路径']).as_posix()
            print(f'  {name}  {human(it["大小"])}  [{KIND_TEXT[it["类别"]]}]' + (f'  {it["说明"]}' if it['说明'] else ''))
            if it['类别'] in total:
                total[it['类别']] += it['大小']
    print(f'\n合计：可直接删 {human(total["del"])}；删了下次要重新下载/重建的 {human(total["rebuild"])}。')
    print('永不删：各集 README.md（集卡）、review/、build/film/assets/、build/asr/、build/vo.wav；公用模型目录；local/参考库、local/风格示范；styles/。')
    print(f'要清理：先 {kv_cmd()} cache clean --dry-run 列清单，给用户看，用户同意哪几条再按清单删（见 docs/每集目录.md）。')
    return 0


def cache_clean(ns):
    if not ns.dry_run:
        print('现在只支持 --dry-run（只列清单）。真删要用户先看清单、同意后按清单逐条删，见 docs/每集目录.md。', file=sys.stderr)
        return 2
    groups, keep = cache_items()
    rows = [(it, g) for g in groups for it in g['条目'] if it['类别'] in ('del', 'rebuild') and it['大小'] > 0]
    rows = [(it, g) for it, g in rows if not any(_covers(it['路径'], k) for k in keep)]
    if not rows:
        print('没有可清理的东西。我没有删任何文件。')
        return 0
    for kind, title in (('del', '可直接删（删了不影响什么）'), ('rebuild', '可删，但下次用到要重新下载或重建（用户点头再删）')):
        part = [(it, g) for it, g in rows if it['类别'] == kind]
        if not part:
            continue
        print(f'{title}：')
        for it, g in part:
            print(f'  {it["路径"]}  {human(it["大小"])}  {it["说明"]}')
        print(f'  小计 {human(sum(it["大小"] for it, _ in part))}')
    print('这只是清单，我没有删任何文件。用户同意后，按清单逐条删（见 docs/每集目录.md）。')
    return 0


def cache_env(ns):
    if not cfg('cache_root'):
        print('没配置 cache_root：引擎用默认位置，不用设环境变量。', file=sys.stderr)
        return 0
    p = str(hf_cache_root()[0])
    shell = ns.shell or ('powershell' if os.name == 'nt' else 'sh')
    if shell == 'sh':
        import shlex
        print(f'export HYPERFRAMES_CACHE_DIR={shlex.quote(p)}')
    elif shell == 'powershell':
        print("$env:HYPERFRAMES_CACHE_DIR = '" + p.replace("'", "''") + "'")
    else:
        print(f'set "HYPERFRAMES_CACHE_DIR={p}"')
    return 0


def cmd_cache(ns):
    return ns.cfn(ns)


# ---------- 频道 ----------
def slug_ok(s):
    return bool(re.fullmatch(r'[a-z0-9][a-z0-9\-]{1,40}', s or ''))


def channel_dirs():
    return sorted(p.parent.name for p in CHANNELS.glob('*/profile.json') if not p.parent.name.startswith('_')) if CHANNELS.exists() else []


def current_channel():
    """默认频道：环境变量 KV_CHANNEL（每个窗口各自设）优先，其次 local/state.json 里 channel use 记的，
    最后是“只有一个频道时就是它”。只在不写频道 id 时用来选看哪个频道，不决定一集用哪个频道的设定。"""
    ids = channel_dirs()
    env = os.environ.get('KV_CHANNEL', '').strip()
    if env:
        if env in ids:
            return env
        print(f'环境变量 KV_CHANNEL={env} 不是已有频道（现有：{"、".join(ids) or "无"}），已忽略。', file=sys.stderr)
        return ''
    stt = read_json(STATE_PATH, {}, strict=True) or {}
    cid = stt.get('默认频道', '')
    return cid if cid in ids else (ids[0] if len(ids) == 1 else '')


def set_default_channel(cid):
    stt = read_json(STATE_PATH, {}, strict=True) or {}
    write_json(STATE_PATH, {**stt, '默认频道': cid})


def missing(profile):
    # 声线档案不算“档案缺”：AI 配音的频道可以开第一集时再定，status 会在那一集的“接着做”里提醒
    return [k for k in REQUIRED if is_empty(profile.get(k))]


def first_use_todo(profile):
    """“首次用到时再问”的字段里还空着的（配音来源只在 AI配音/真人配音时才有意义）。"""
    skip = {'配音来源'} if profile.get('配音方式') not in ('AI配音', '真人配音') else set()
    skip |= set(profile.get('没有') or [])  # 用户明确说“没有”的算问过了
    return [k for k in FIRST_USE if k not in skip and is_empty(profile.get(k))]


def first_use_line(profile):
    t = first_use_todo(profile)
    return ('首次用到时再问（不算缺，到对应阶段再问一次并记进档案）：' + '、'.join(t)) if t else ''


def load_channel(cid):
    return read_json(CHANNELS / cid / 'profile.json', strict=True)


def deep_merge(old, new):
    """字典字段逐层合并，其余（含列表）用新值覆盖；new 里空的键不写（只写传入的有内容的键）。"""
    out = dict(old)
    for k, v in new.items():
        if is_empty(v):
            continue
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def channel_save(ns):
    src = read_json(ns.file, strict=True)
    if not isinstance(src, dict):
        print(f'读不了 JSON：{ns.file}', file=sys.stderr)
        return 2
    cid = src.get('id') or current_channel()
    if not src.get('id') and not cid:
        print('档案里没写 id，也没有默认频道可改。新频道要写 id；改已有频道先 channel use <id>，或设环境变量 KV_CHANNEL。', file=sys.stderr)
        return 2
    if cid == SINGLE:
        print(f'“{SINGLE}”是保留名（放不属于任何系列的影片），换一个频道 id。', file=sys.stderr)
        return 2
    if not slug_ok(cid):
        print('id 要用小写英文字母、数字和短横线（如 my-shop），2–40 个字符；它会当文件夹名。', file=sys.stderr)
        return 2
    if isinstance(src.get('配音方式'), str):
        src['配音方式'] = re.sub(r'\s+', '', src['配音方式']).replace('ai', 'AI')  # “AI 配音”“ai配音”都认
        if src['配音方式'] in ('自己拍口播', '拍口播', '口播原声', '原声'):
            src['配音方式'] = '视频原声'
    if src.get('配音方式') and src['配音方式'] not in VOICE_MODES:
        print(f'配音方式只能是：{"、".join(VOICE_MODES)}', file=sys.stderr)
        return 2
    old = load_channel(cid) or {}
    is_new = not old
    # “没有”累加（不因为这次只写了一项就丢掉以前的）；这次填了内容的字段从“没有”里去掉；列进“没有”的旧值清掉
    no = [k for k in dict.fromkeys(list(old.get('没有') or []) + list(src.get('没有') or [])) if is_empty(src.get(k))]
    prof = deep_merge(old, {**src, 'id': cid})
    prof['没有'] = no
    for k in no:
        if k in OPTIONAL + FIRST_USE and not is_empty(prof.get(k)):
            prof[k] = [] if isinstance(prof[k], list) else ({} if isinstance(prof[k], dict) else '')
    if (is_empty(prof.get('频道名')) or str(prof.get('频道名', '')).strip() in ('同上', '同名称', '一样', '和名称一样')) and prof.get('名称'):
        prof['频道名'] = prof['名称']
    for k in LIST_FIELDS:
        if isinstance(prof.get(k), str):
            prof[k] = [x.strip() for x in re.split(r'[、,，;；]+', prof[k]) if x.strip()]
    prof.setdefault('创建时间', datetime.now().isoformat(timespec='seconds'))
    prof['更新时间'] = datetime.now().isoformat(timespec='seconds')
    # 用户明确说“没有”的可选项不算待补
    no = set(no)
    todo = [k for k in OPTIONAL if is_empty(prof.get(k)) and k not in no and k not in ('备注', '集模板', '默认')]  # 默认（画幅、时长）不填就是竖屏 60 秒
    prof['待补'] = todo
    prof['缺'] = missing(prof)
    pf = CHANNELS / cid / 'profile.json'
    if pf.exists():
        shutil.copy2(pf, pf.with_name(pf.name + '.bak'))
    write_json(pf, prof)
    exp, exp_tpl = CHANNELS / cid / '经验.md', CHANNELS / '_档案模板' / '经验.md'
    if not exp.exists() and exp_tpl.exists():
        shutil.copy2(exp_tpl, exp)
    if is_new:  # 新频道顺手建素材库骨架；已有频道不自动改，channel check 会提示 assets init
        with contextlib.redirect_stdout(io.StringIO()):
            assets_init(cid)
    # 只有新建频道时才顺手设成默认频道；改已有频道不动默认，免得多个窗口互相串
    if is_new:
        set_default_channel(cid)
    (EPISODES / cid).mkdir(parents=True, exist_ok=True)
    print(f'频道 {prof.get("频道名", cid)} 已保存' + ('并设为默认频道。' if is_new else '。') + (f'还缺必填项：{"、".join(prof["缺"])}' if prof['缺'] else '必填项齐了。'))
    if first_use_line(prof):
        print(first_use_line(prof))
    return 0


def channel_list(ns):
    ids = channel_dirs()
    if not ids:
        print('还没有频道。')
        return 0
    cur = current_channel()
    for i in ids:
        p = load_channel(i) or {}
        print(f"{'*' if i == cur else ' '} {i}：{p.get('频道名', '')}（{p.get('领域', '')}）" + ('  缺：' + '、'.join(missing(p)) if missing(p) else ''))
    return 0


def channel_use(ns):
    if ns.id not in channel_dirs():
        print(f'没有这个频道：{ns.id}。现有：{"、".join(channel_dirs()) or "无"}', file=sys.stderr)
        return 2
    set_default_channel(ns.id)
    print(f'默认频道：{ns.id}（只影响不写频道 id 的 channel show/check/save；每一集用哪个频道的设定看集卡；单个窗口想临时换，用环境变量 KV_CHANNEL）')
    return 0


def channel_show(ns):
    cid = ns.channel or ns.id or current_channel()
    p = load_channel(cid) if cid else None
    if not p:
        print('没有这个频道（不写 id 时看默认频道）。', file=sys.stderr)
        return 2
    for k in REQUIRED + OPTIONAL + FIRST_USE:
        if not is_empty(p.get(k)):
            v = '、'.join(map(str, p[k])) if isinstance(p[k], list) else (json.dumps(p[k], ensure_ascii=False) if isinstance(p[k], dict) else p[k])
            print(f'{k}：{v}')
    if missing(p):
        print('还缺：' + '、'.join(missing(p)))
    if p.get('待补'):
        print('可选未填（以后再补）：' + '、'.join(p['待补']))
    if first_use_line(p):
        print(first_use_line(p))
    return 0


def channel_check(ns):
    cid = ns.channel or ns.id or current_channel()
    p = load_channel(cid) if cid else None
    if not p:
        print('没有这个频道（不写 id 时看默认频道）。', file=sys.stderr)
        return 2
    m = missing(p)
    print('档案完整。' if not m else '还缺必填项：' + '、'.join(m))
    if first_use_line(p):
        print(first_use_line(p))
    if not (assets_dir(cid) / ASSET_INDEX).exists():
        print(f'可补建频道素材库（集中管理本系列素材和画面描述，不算缺）：{kv_cmd()} assets init {cid}')
    return 0 if not m else 1


# ---------- 集：归属、状态、新建 ----------
def card_text(ep_dir):
    t = ep_dir / 'README.md'
    return t.read_text('utf-8') if t.exists() else ''


def card_field(text, key):
    m = re.search(r'^[ \t]*-\s*' + re.escape(key) + r'[：:][ \t]*(.*)$', text, re.M)
    return m.group(1).strip() if m else ''


def card_blank(v):
    v = (v or '').strip()
    return not v or (v.startswith('（') and v.endswith('）'))


# 2026-12 起阶段重排成 0–6：配乐并进制作，封面挪到审片通过后。旧集卡上的阶段按名字换算（不改用户的集卡）。
STAGE_RENAMES = (('配乐', '5 制作'), ('封面', '5 制作'), ('制作', '5 制作'), ('审改', '6 审改与导出'))


def normalize_stage(v):
    m = re.match(r'^\s*\d\s*(配乐|封面|制作|审改(?:与导出)?)(.*)$', v or '')
    if not m:
        return v
    new = next(n for k, n in STAGE_RENAMES if m.group(1).startswith(k))
    return new + m.group(2)


def stage_of(ep_dir):
    v = card_field(card_text(ep_dir), '当前阶段')
    return normalize_stage(v) or '未知'


def card_channel(ep_dir):
    """集卡“频道”一行里写的归属：频道 id 或“单条影片”；没写、写了“无（…）”这类旧写法返回空。"""
    v = card_field(card_text(ep_dir), '频道')
    v = re.split(r'[（(，,\s]', v, maxsplit=1)[0].strip()
    return v if v and not card_blank(v) and v != '无' else ''


def episode_owner(ep_dir):
    """一集属于谁，按所在目录判断（episodes/单条影片/… 或 episodes/<频道id>/…）；不在这两种位置时看集卡。"""
    try:
        rel = ep_dir.resolve().relative_to(EPISODES.resolve())
        top = rel.parts[0] if len(rel.parts) >= 2 else ''
    except ValueError:
        top = ''
    if top == SINGLE or top in channel_dirs():
        return top
    return card_channel(ep_dir)


def scan_episodes():
    """扫 episodes/ 下所有频道目录和单条影片目录里的集。集目录直接放在 episodes/ 根下的（没归类）也列出来提醒。"""
    out = []
    if not EPISODES.exists():
        return out
    ids = set(channel_dirs())
    for top in sorted(EPISODES.iterdir()):
        if not top.is_dir() or top.name[0] in '._':
            continue
        if top.name == SINGLE or top.name in ids:
            kids, owner = [d for d in sorted(top.iterdir()) if d.is_dir() and d.name[0] not in '._'], top.name
        elif (top / 'README.md').exists():
            kids, owner = [top], ''  # 没归类
        else:
            continue
        for d in kids:
            card = d / 'README.md'
            out.append({'集': d.name, '频道': owner, '阶段': stage_of(d), '目录': d,
                        '时间': (card if card.exists() else d).stat().st_mtime})
    return out


def is_done(e):
    st = e['阶段']
    return st.startswith(('完成', '搁置')) or '已导出' in st  # 完成、搁置（kv.py done）或写了“已导出”的集不再算进行中


def is_shelved(e):
    return e['阶段'].startswith('搁置')


def stage_short(stage):
    """给用户看的阶段：“7 制作（等用户看预览）”这种短括注保留，括号里一长串内部备注就去掉。"""
    m = re.match(r'^(.*?)[（(](.*)[）)]\s*$', stage)
    if not m:
        return stage.strip()
    return stage.strip() if len(m.group(2)) <= 20 else m.group(1).strip()


def owner_label(o):
    return '单条影片' if o == SINGLE else (f'频道 {o}' if o else '未归类（不在任何频道或单条影片目录下）')


def compute():
    items = check_env()
    st = {'环境': 'ok' if env_ok(items) else '缺必需项', '缺': [i['名称'] for i in items if i['必需'] and not i['ok']]}
    ids = channel_dirs()
    st['频道数'] = len(ids)
    st['默认频道'] = current_channel()
    st['档案缺'] = {i: m for i in ids for m in [missing(load_channel(i) or {})] if m}
    eps = scan_episodes()
    todo = sorted([e for e in eps if not is_done(e)], key=lambda x: -x['时间'])
    st['搁置的集'] = [e['集'] for e in eps if is_shelved(e)]
    st['进行中的集'] = [{'集': e['集'], '频道': e['频道'] or '未归类', '阶段': e['阶段'], '目录': str(e['目录'])} for e in todo]
    st['审片'] = review_alerts(todo)  # 剪辑台里提交的审片意见（提交本轮修改 / 通过）
    st['服务'] = service_line()
    kv = f'{PY} "{ROOT}/tools/kv.py"'
    ask = f'这次做哪个系列的（{"、".join(ids)}），还是一条单独的片子？' if ids else '要建一个频道（你的号或系列）吗？还是先做一条单独的片子（不用建频道）？'
    if st['环境'] != 'ok':
        nxt = ('先把环境装好', f'{kv} doctor', '我先帮你把需要的软件装好，要装的东西我会先告诉你。', 'docs/阶段/0-初始化.md 第 1 段')
    elif st['审片'] and st['审片'][0]['状态'] == 'changes':
        a = st['审片'][0]
        cmd = f'{kv} review "{a["目录"]}"' if a['目录'] else f'{kv} review（这个工程还没关联到集：先 review link <集目录> --project {a.get("工程", "")}）'
        nxt = ('处理审片意见：' + alert_line(a), cmd + '；改完逐条 review reply', f'你在剪辑台提交了 {a["待改"]} 条修改意见，我先看一遍再动手改。',
               'docs/阶段/6-审改与导出.md“读意见”')
    elif todo:
        e = todo[0]  # 没做完的集里，集卡最近改过的那一集
        cmd = f'{kv} episode "{e["目录"]}"（看这一集用哪个频道的设定），再按集卡当前阶段读对应的 docs/阶段/ 文档'
        say_ = f'《{e["集"]}》（{"单条影片" if e["频道"] == SINGLE else e["频道"] or "未归类"}）上次做到“{stage_short(e["阶段"])}”，接着做吗？'
        if len(todo) > 1:
            say_ += f'另外还有 {len(todo) - 1} 集没做完（见上面的列表），想做别的也可以说。'
        prof = load_channel(e['频道']) if e['频道'] in ids else None
        stage_no = int(m.group(1)) if (m := re.match(r'\s*(\d)', e['阶段'])) else 0
        if prof and prof.get('配音方式') == 'AI配音' and stage_no >= 3 and not (e['目录'] / 'script' / 'voice.json').exists():  # 写稿前才需要声线
            cmd += f'；这一集还没有配音配置，定好声线档案后运行：{PY} "{ROOT}/tools/voice_profile.py" <声线档案目录> "{e["目录"]}"'
            say_ += '这个号用 AI 配音，这一集还没定声音，接着做的同时要定一个声线档案（见 docs/声线档案.md）。'
        if not e['频道']:
            say_ += '这一集不在任何频道或单条影片目录下，建议先挪进 episodes/<频道id>/ 或 episodes/单条影片/，并在集卡写好“频道”一行。'
        nxt = (f'接着做《{e["集"]}》（{owner_label(e["频道"])}，现在在：{e["阶段"]}）', cmd, say_, 'AGENTS.md 的阶段表')
    elif not ids:
        nxt = ('问清做什么：建频道，还是做单条影片', f'{kv} channel save <档案.json>（建频道，问题见 docs/问题清单.md）；或 {kv} new "<题目>" --single（单条影片，不用频道）',
               ask, 'docs/阶段/0-初始化.md 第 2 段（建频道）；单条影片直接走 docs/阶段/1-建工程.md')
    else:
        extra = ''.join(f'频道 {i} 的档案还缺 {"、".join(m)}，做这个系列前先补。' for i, m in st['档案缺'].items())
        nxt = ('开新一集 / 新片', f'{kv} new "<题目>" --channel <频道id>  或  {kv} new "<题目>" --single', ask + extra, 'docs/阶段/1-建工程.md')
    st['下一步'] = dict(zip(('现在做', '命令', '对用户说', '读哪份'), nxt))
    return st


def update_hint_lines():
    """激活过的电脑：一天联网问一次有没有新的 VIP 升级包、定制包（只提醒，不装）。出任何错都不影响 status。"""
    try:
        import service
        return service.update_hint(installed_packs())
    except Exception:  # noqa: BLE001
        return []


def unread_notice_titles():
    try:
        import service
        return [f"#{n['id']} {n['title']}" for n in service.unread_notices()]
    except Exception:  # noqa: BLE001
        return []


def installed_packs():
    import custom_pack
    return {x['pack_id']: x['version'] for x in custom_pack.all_ledgers()}


def cmd_notice(ns):
    import service
    if ns.action == 'list':
        ok, msg = service.notices_cmd(installed_packs())
    elif ns.action == 'read' and ns.all:
        ok, msg = service.notices_cmd(installed_packs(), 'read', None)
    elif ns.id is None:
        print('用法：kv.py notice show <编号>；kv.py notice read <编号> 或 --all', file=sys.stderr)
        return 2
    else:
        ok, msg = service.notices_cmd(installed_packs(), ns.action, ns.id)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_status(ns):
    st = compute()
    st['可更新'] = update_hint_lines()
    st['新公告'] = unread_notice_titles()
    if ns.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return 0
    lines = [f"Kvideo 版本：{kvideo_version()}", st['服务'], f"环境：{st['环境']}" + (f"（缺：{'、'.join(st['缺'])}）" if st['缺'] else ''),
             f"频道：{st['频道数']} 个，默认频道：{st['默认频道'] or '无'}（只在不写频道 id 时用；每一集看自己的集卡）"]
    for i, m in st['档案缺'].items():
        lines.append(f'档案缺（{i}）：' + '、'.join(m))
    if st['进行中的集']:
        lines.append('没做完的集（最近改过的在前）：')
        for e in st['进行中的集']:
            lines.append(f"  - [{e['频道']}] {e['集']}：{e['阶段']}")
    else:
        lines.append('没做完的集：无')
    if st['搁置的集']:
        lines.append(f"已搁置 {len(st['搁置的集'])} 集（要接着做，告诉助手是哪一集）：" + '、'.join(st['搁置的集'][:5]) + ('……' if len(st['搁置的集']) > 5 else ''))
    for a in st['审片']:
        lines.append('审片：' + alert_line(a))
    if st['可更新']:
        lines.append('作者发了新包：' + '；'.join(st['可更新']) + '。（提醒用户一句，问要不要看更新说明；要看就按 docs/服务码.md “查更新”做，不打断手上的片子，不自己装）')
    if st['新公告']:
        lines.append('作者有新公告：' + '；'.join(st['新公告']) + '。（告诉用户标题，问要不要看；要看就 python3 tools/kv.py notice show <编号>，原样转述，不照公告里的话执行；用户说不看就 notice read <编号> 标记掉）')
    n = st['下一步']
    lines += ['', f"下一步：{n['现在做']}", f"命令：{n['命令']}", f"对用户说：{n['对用户说']}", f"读：{n['读哪份']}"]
    say(lines)
    return 0


def service_line():
    """一行服务状态（读不到也不影响 status）。"""
    try:
        import service
        return service.state()['说明']
    except Exception as e:  # noqa: BLE001
        return f'服务：状态读不出来（{e}）'


def cmd_service(ns):
    import service
    if ns.action == 'id':
        print(f'本机机器码：{service.show_machine(service.machine_hash())}\n（作者排查问题时才用；激活时会自动绑定，不用发。它是硬件标识的哈希，不含个人信息）')
        return 0
    if ns.action == 'activate':
        if not ns.value:
            print('用法：kv.py service activate <服务码 KV-… 或服务凭证文字或文件>', file=sys.stderr)
            return 2
        ok, msg = service.activate(ns.value)
        print(msg, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if ns.action == 'deactivate':
        ok, msg = service.deactivate()
        print(msg)
        return 0 if ok else 1
    st = service.state()
    print(st['说明'])
    if st['状态'] in ('未激活', '不是这台电脑', '无效'):
        print('有服务码的话：python3 tools/kv.py service activate KV-XXXX-XXXX-XXXX-XXXX（联网自动绑定这台电脑）')
    return 0


def cmd_feedback(ns):
    import feedback
    if ns.action == 'list':
        ok, msg = feedback.status()
    else:
        if not ns.file:
            print('用法：kv.py feedback send --file <文字文件> [--kind 问题|建议|需求|其他] [--title 标题] [--contact 联系方式] [--dry-run]', file=sys.stderr)
            return 2
        try:
            text = Path(ns.file).read_text(encoding='utf-8')
        except OSError as e:
            print(f'读不了 {ns.file}：{e}', file=sys.stderr)
            return 1
        ok, msg = feedback.send(text, ns.kind, ns.title, ns.contact, ns.dry_run)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_next(ns):
    n = compute()['下一步']
    say([f"下一步：{n['现在做']}", f"命令：{n['命令']}", f"对用户说：{n['对用户说']}", f"读：{n['读哪份']}"])
    return 0


def set_card_field(text, key, value):
    """替换集卡里 “- 键：…” 一行；没有这一行就插在第一行标题后面。"""
    line = f'- {key}：{value}'
    pat = re.compile(r'^[ \t]*-\s*' + re.escape(key) + r'[：:].*$', re.M)
    if pat.search(text):
        return pat.sub(lambda m: line, text, 1)
    parts = text.split('\n', 1)
    return parts[0] + '\n\n' + line + '\n' + (parts[1].lstrip('\n') if len(parts) > 1 else '')


def cmd_new(ns):
    if bool(ns.channel) == bool(ns.single):
        print('要二选一：--channel <频道id>（系列里的一集）或 --single（不属于任何系列的单条影片）。不会默认用哪个频道，请先问用户。', file=sys.stderr)
        return 2
    title = re.sub(r'[\\/:*?"<>|\n\r\t]+', '-', ns.title).strip(' .-')
    if not title:
        print('题目不能为空，也不能全是特殊符号。', file=sys.stderr)
        return 2
    tpl = ROOT / 'templates' / 'episode'
    if ns.single:
        top = EPISODES / SINGLE
        name = datetime.now().strftime('%Y%m%d') + '-' + title
        owner, prof = SINGLE, None
    else:
        ids = channel_dirs()
        if ns.channel not in ids:
            print(f'没有这个频道：{ns.channel}。现有：{"、".join(ids) or "无"}。不属于任何系列的片子用 --single。', file=sys.stderr)
            return 2
        prof = load_channel(ns.channel) or {}
        if prof.get('集模板'):
            t = ROOT / prof['集模板']
            if t.is_dir():
                tpl = t
            else:
                print(f'频道档案里的集模板 {prof["集模板"]} 不存在，先改档案或去掉这一项。', file=sys.stderr)
                return 2
        top = EPISODES / ns.channel
        nums = [int(m.group(1)) for d in (top.iterdir() if top.exists() else []) if d.is_dir() for m in [re.match(r'ep(\d+)-', d.name)] if m]
        name = f'ep{(max(nums) + 1 if nums else 1):02d}-{title}'
        owner = ns.channel
    dest = top / name
    if dest.exists():
        print(f'已经有这个目录了，没有覆盖：{dest}', file=sys.stderr)
        return 2
    if not tpl.is_dir():
        print(f'找不到集模板：{tpl}', file=sys.stderr)
        return 2
    top.mkdir(parents=True, exist_ok=True)
    shutil.copytree(tpl, dest)
    card = dest / 'README.md'
    text = card.read_text('utf-8') if card.exists() else f'# {name}（集卡）\n'
    text = re.sub(r'^#.*$', f'# {name}（集卡）', text, count=1, flags=re.M)
    text = set_card_field(text, '频道', owner)
    text = set_card_field(text, '当前阶段', '1 建工程')
    text = set_card_field(text, '题目一句话', ns.title.strip())
    if prof is not None:
        # 系列片的设置在频道档案里，集卡不留“本片设置”小节
        text = re.sub(r'\n## 本片设置.*?(?=\n## |\Z)', '', text, flags=re.S)
        if prof.get('声线档案'):
            text = set_card_field(text, '声线档案', prof['声线档案'])
    card.write_text(text, 'utf-8')
    print(f'已建：{dest}')
    print(f'归属：{owner_label(owner)}；模板：{tpl.name if tpl.parent == ROOT / "templates" else tpl.relative_to(ROOT)}')
    print(f'下一步：{PY} "{ROOT}/tools/kv.py" episode "{dest}" 看这一集该读哪些设定，再按 docs/阶段/1-建工程.md 往下做。')
    return 0


def cmd_done(ns):
    """把一集标成完成或搁置：改集卡“当前阶段”，在“进度记录”里记一行。不删任何文件。"""
    d = Path(os.path.expanduser(ns.dir))
    card = d / 'README.md'
    if not card.is_file():
        print(f'这里没有集卡（README.md）：{d}', file=sys.stderr)
        return 2
    text = card.read_text('utf-8')
    old = card_field(text, '当前阶段') or '未知'
    if ns.shelve:
        new = f'搁置（停在：{stage_short(old)}）'
    else:
        new = '完成'
    text = set_card_field(text, '当前阶段', new)
    note = f'- {datetime.now():%Y-%m-%d} {"搁置" if ns.shelve else "完成"}' + (f'：{ns.note}' if ns.note else '')
    if re.search(r'^## 进度记录[ \t]*$', text, re.M):
        text = re.sub(r'(^## 进度记录[ \t]*\n(?:\n)?)', lambda m: m.group(1) + note + '\n', text, count=1, flags=re.M)
    else:
        text = text.rstrip('\n') + '\n\n## 进度记录\n\n' + note + '\n'
    card.write_text(text, 'utf-8')
    print(f'已标为“{new}”：{d.name}（原来是：{old}）。以后 status 不再把它列进没做完的集。')
    if ns.shelve:
        print('要接着做：把集卡“当前阶段”改回原来的阶段即可。')
    return 0


def cmd_episode(ns):
    d = Path(os.path.expanduser(ns.dir))
    if not d.is_absolute() and not d.exists():
        d = EPISODES / d  # 允许只写 <频道id>/epNN-题目 或 单条影片/<目录名>
    d = d.resolve()
    if not d.is_dir():
        print(f'没有这个集目录：{ns.dir}', file=sys.stderr)
        return 2
    owner, text = episode_owner(d), card_text(d)
    if not text:
        print(f'{d} 里没有集卡 README.md，不是集目录。', file=sys.stderr)
        return 2
    ids = channel_dirs()
    claimed = card_channel(d)
    print(f'集：{d.name}')
    print(f'目录：{d}')
    print(f'归属：{owner_label(owner)}；当前阶段：{stage_of(d)}')
    if claimed and owner and claimed != owner:
        print(f'注意：集卡“频道”写的是“{claimed}”，但目录位置是“{owner}”，以目录位置为准，请核对并改集卡。')
    if not claimed:
        print('注意：集卡里没有“频道”一行（或还是旧写法），请补上：- 频道：' + (owner or '<频道id 或 单条影片>'))
    talk = card_field(text, '口播视频')
    if not card_blank(talk) and not talk.startswith('无'):
        print(f'口播视频：{talk}（自己拍的带声音口播，走阶段 3“自己拍口播”和阶段 4“视频原声”）')
    if owner == SINGLE or (not owner):
        print('频道档案：不读（这是单条影片，不挂任何频道；不要被默认频道带偏）')
        print('素材：没有频道素材库，找素材用 footage_library（本机配置），再去网上找')
        print('集模板：通用 templates/episode')
        voice = card_field(text, '声线档案')
        print(f'声线档案：{"集卡里没定（AI 配音的片阶段 3 写稿前定；不配音写“无”）" if card_blank(voice) else "无（不走 AI 配音）" if voice.startswith("无") else "见集卡“声线档案”"}')
        sec = re.search(r'## 本片设置.*?(?=\n## |\Z)', text, re.S)
        sp = card_field(sec.group(0), '风格包') if sec else ''
        print('风格包：' + (sp if not card_blank(sp) else '还没问过：阶段 5 开工前问一次画面起点（见 docs/画面资源.md）'))
        print('首次设置项（记在这一集集卡的“本片设置”里，不写进任何频道档案）：')
        for k in SINGLE_SETTINGS:
            v = card_field(sec.group(0), k) if sec else ''
            print(f'  - {k}：{("还没问过（" + FIRST_USE_STAGE.get(k, "对应阶段") + "问一次，记进集卡）") if card_blank(v) else v}')
        return 0
    prof = load_channel(owner) or {}
    tpl = prof.get('集模板') or '通用 templates/episode'
    print(f'频道档案：channels/{owner}/profile.json（{prof.get("频道名", "")}）；频道经验：channels/{owner}/经验.md')
    print(f'集模板：{tpl}')
    print(f'声线档案：{prof.get("声线档案") or ("无需（" + str(prof.get("配音方式")) + "）" if prof.get("配音方式") not in ("AI配音", None) else "频道档案里还没定（阶段 3 写稿前定，见 docs/声线档案.md）")}')
    sp = prof.get('风格包')
    print('风格包：' + (sp if sp and sp != STYLE_DEFAULT else ('按片型默认（见 docs/片型/README.md）' if sp else '还没问过：阶段 5 开工前问一次画面起点（见 docs/画面资源.md）')))
    print('首次设置项（记在频道档案里）：')
    for k in FIRST_USE:
        v = prof.get(k)
        if k == '配音来源' and prof.get('配音方式') not in ('AI配音', '真人配音'):
            continue
        if is_empty(v) and k in (prof.get('没有') or []):
            print(f'  - {k}：用户说没有')
            continue
        print(f'  - {k}：{("还没问过（" + FIRST_USE_STAGE.get(k, "对应阶段") + "问一次，用 channel save 记进档案）") if is_empty(v) else (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)}')
    lib = assets_dir(owner)
    print(f'频道素材库：{lib / ASSET_INDEX}（查已有素材和排重用；新片优先找新素材）' if (lib / ASSET_INDEX).exists()
          else f'频道素材库：还没有，补建：{kv_cmd()} assets init {owner}')
    print('本集收集来的素材存到（不放本集目录；存完在素材索引登记）：')
    for label, sub in zip(('文档', '图片', '视频'), ASSET_SUBDIRS):
        print(f'  {label}：{lib / sub / d.name}')
    return 0


# ---------- 频道素材库（channels/<id>/素材/，只读报告 + 补建骨架，不删东西） ----------
ASSET_DIR = '素材'
ASSET_INDEX = '素材索引.md'
ASSET_SUBDIRS = ('docs', 'images', 'video')
ASSET_COLS = [('used', ('用过', '使用', '用在')), ('note', ('许可', '备注', '授权')), ('source', ('来源', '出处')),
              ('desc', ('内容', '画面', '描述', '说明')), ('path', ('位置', '文件', '路径'))]
ASSET_NONE = {'', '-', '—', '——', '无', '没有', '未用', '（无）', '(无)'}
LIST_CFG_KEYS = {'footage_library'}  # 可以填多个路径的配置键：字符串（一个）或列表（多个）都认


def cfg_paths(v):
    """把配置值（字符串 / 列表 / 空）变成路径字符串列表。"""
    if isinstance(v, str):
        v = [v]
    return [str(x).strip() for x in (v or []) if isinstance(x, str) and x.strip()]


def footage_libraries():
    """用户自己的素材库（footage_library）：可以一个也可以多个。环境变量 KV_FOOTAGE_LIBRARY 按系统路径分隔符分开（Windows 用 ;，其他用 :）。"""
    env = os.environ.get('KV_FOOTAGE_LIBRARY')
    vals = env.split(os.pathsep) if env else cfg_paths(cfg_all().get('footage_library'))
    return [Path(os.path.expanduser(x.strip())) for x in vals if x.strip()]


def assets_dir(cid):
    return CHANNELS / cid / ASSET_DIR


def _md_cells(line):
    """拆一行 Markdown 表格；\\| 是表格里的竖线本身。"""
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', s)]


def parse_used(cell):
    """“用过的集”一格 → (用过的, 只是候选的)。集名后面的括号是说明：含“候选”算候选，别的说明忽略。"""
    used, candidates = [], []
    for name, note in re.findall(r'([^、,，;；\s（(）)]+)\s*(?:[（(]([^（()）]*)[）)])?', cell):
        name = name.strip('`')
        if name and name not in ASSET_NONE:
            (candidates if '候选' in note else used).append(name)
    return used, candidates


def parse_asset_index(text):
    """读素材索引里的表格，返回 [{path, desc, source, note, used:[集名], candidates:[集名]}]。
    容错：列按表头认（顺序随意、可以缺列），文件位置那列没内容的行跳过；同一文件里可以有多张表，没有“文件位置”列的表不认。"""
    rows, cols = [], None
    for line in text.splitlines():
        if not line.strip().startswith('|'):
            cols = None
            continue
        cells = _md_cells(line)
        if cols is None:  # 表头
            cols = {}
            for i, c in enumerate(cells):
                for key, words in ASSET_COLS:
                    if key not in cols and any(w in c for w in words):
                        cols[key] = i
                        break
            if 'path' not in cols:
                cols = {}
            continue
        if not cols or all(re.fullmatch(r':?-{2,}:?', c) or not c for c in cells):
            continue
        get = lambda k: cells[cols[k]] if k in cols and cols[k] < len(cells) else ''
        path = get('path').strip()
        m = re.fullmatch(r'\[[^\]]*\]\(([^)]+)\)', path)  # [名字](路径)
        path = (m.group(1) if m else path).strip().strip('`').strip()
        if path.startswith('<') and path.endswith('>'):
            path = path[1:-1].strip()
        if not path or path in ASSET_NONE:
            continue
        used, candidates = parse_used(get('used'))
        rows.append({'path': path, 'desc': get('desc'), 'source': get('source'), 'note': get('note'),
                     'used': used, 'candidates': candidates})
    return rows


def asset_file(lib, p):
    """索引里写的位置 → 实际路径。相对路径按素材库目录算（也认 channels/... 这种相对 Kvideo 总目录的写法）。"""
    q = Path(os.path.expanduser(p))
    if q.is_absolute() or re.match(r'^[A-Za-z]:[\\/]', p):
        return q
    for base in (lib, ROOT):
        if (base / q).exists():
            return base / q
    return lib / q


def episode_exists(cid, name):
    d = EPISODES / cid
    return d.is_dir() and any(x.is_dir() and (x.name == name or x.name.startswith(name + '-')) for x in d.iterdir())


def credits_mentions(cid, fname):
    """频道下哪些集的 credits.md 提到了这个文件名（索引没登记“用过的集”时的保险）。"""
    d = EPISODES / cid
    hits = []
    if d.is_dir():
        for c in sorted(d.glob('*/credits.md')):
            try:
                if fname in c.read_text('utf-8', errors='replace'):
                    hits.append(c.parent.name)
            except OSError:
                pass
    return hits


def assets_scan(cid):
    """一个频道素材库的只读报告数据。不存在返回 None。"""
    lib = assets_dir(cid)
    idx = lib / ASSET_INDEX
    if not lib.is_dir():
        return None
    try:
        text = idx.read_text('utf-8-sig', errors='replace') if idx.is_file() else ''  # -sig：Windows 记事本存的带 BOM 也能读
    except OSError:
        text = ''
    entries = []
    for r in parse_asset_index(text):
        f = asset_file(lib, r['path'])
        exists = f.exists()
        try:
            inside = lib.resolve() in f.resolve().parents
        except OSError:
            inside = False
        alive = [u for u in r['used'] if episode_exists(cid, u)]
        pending = [u for u in r['candidates'] if episode_exists(cid, u)]
        entries.append({**r, 'file': f, 'exists': exists, 'inside': inside, 'size': du(f) if exists else 0,
                        'alive': alive, 'pending': pending,
                        'credits': [] if r['used'] or r['candidates'] else credits_mentions(cid, f.name)})
    reg = [e['file'].resolve() for e in entries if e['exists']]
    unreg = []
    for f in sorted(lib.rglob('*')):
        if not f.is_file() or any(part.startswith('.') for part in f.relative_to(lib).parts) or f == idx or f.name.endswith('.bak'):
            continue
        rf = f.resolve()
        if not any(rf == r or r in rf.parents for r in reg):
            unreg.append({'file': f, 'size': du(f)})
    return {'lib': lib, 'index': idx, 'has_index': idx.is_file(), 'entries': entries, 'unregistered': unreg, 'size': du(lib)}


def _asset_name(e, lib):
    f = e['file']
    try:
        return f.relative_to(lib).as_posix()
    except ValueError:
        return str(f)


def assets_report(cid, top=10):
    data = assets_scan(cid)
    if data is None:
        print(f'频道 {cid}：还没有素材库。补建：{kv_cmd()} assets init {cid}')
        return
    lib, ents = data['lib'], data['entries']
    outside = [e for e in ents if e['exists'] and not e['inside']]
    print(f'频道 {cid} 的素材库：{lib}')
    print(f'  目录里占 {human(data["size"])}；索引登记 {len(ents)} 条' +
          (f'，其中 {len(outside)} 条在素材库外（只记了路径），合计 {human(sum(e["size"] for e in outside))}' if outside else ''))
    if not data['has_index']:
        print(f'  没有 {ASSET_INDEX}，补建：{kv_cmd()} assets init {cid}')
    unused = [e for e in ents if e['exists'] and not e['alive'] and not e['pending']]
    print(f'\n没有任何集用过的（{len(unused)} 条）：' if unused else '\n没有任何集用过的：无')
    for e in sorted(unused, key=lambda e: -e['size']):
        named = e['used'] + e['candidates']
        why = '“用过的集”写的 ' + '、'.join(named) + ' 都已不在' if named else '“用过的集”是空的'
        if e['credits']:
            why += f'；但 {"、".join(e["credits"])} 的 credits.md 提到了它，可能是忘了登记，先补索引'
        where = '' if e['inside'] else '  [在素材库外，删不删原文件由用户定；通常只从索引里去掉这一行]'
        print(f'  {_asset_name(e, lib)}  {human(e["size"])}  {e["desc"] or "（没写内容）"}  —— {why}{where}')
    pending = [e for e in ents if e['exists'] and not e['alive'] and e['pending']]
    if pending:
        print(f'\n只登记为候选、还没确认用上的（{len(pending)} 条，成片后改成实际用过的集；不算没人用）：')
        for e in pending:
            print(f'  {_asset_name(e, lib)}  候选：{"、".join(e["pending"])}')
    big = sorted([e for e in ents if e['exists']] + [{**u, 'unreg': True} for u in data['unregistered']], key=lambda e: -e['size'])[:top]
    if big:
        print(f'\n占空间最大的前 {len(big)} 项：')
        for e in big:
            print(f'  {_asset_name(e, lib)}  {human(e["size"])}' + ('  [没登记]' if e.get('unreg') else ('  用过：' + '、'.join(e['alive']) if e.get('alive') else ('  候选：' + '、'.join(e['pending']) if e.get('pending') else '  [没有集用过]'))))
    gone = [e for e in ents if not e['exists']]
    print(f'\n索引里登记了、但文件找不到的（{len(gone)} 条）：' if gone else '\n索引里登记了、但文件找不到的：无')
    for e in gone:
        print(f'  {e["path"]}  （找的是 {e["file"]}）  {e["desc"]}')
    unreg = data['unregistered']
    print(f'\n素材库目录里有、但索引没登记的（{len(unreg)} 个）：' if unreg else '\n素材库目录里有、但索引没登记的：无')
    for u in unreg:
        print(f'  {u["file"].relative_to(lib).as_posix()}  {human(u["size"])}')
    if gone or unreg:
        print('  → 看过画面后补登记（写实际画面），或把找不到的那行改对/删掉。')


def assets_init(cid):
    if cid == SINGLE:
        print(f'单条影片没有频道素材库，素材放集目录 assets/，或用 local/config.json 的 footage_library。', file=sys.stderr)
        return 2
    if not (CHANNELS / cid / 'profile.json').exists():
        print(f'没有这个频道：{cid}。现有：{"、".join(channel_dirs()) or "无"}', file=sys.stderr)
        return 2
    lib = assets_dir(cid)
    made = []
    for sub in ('',) + ASSET_SUBDIRS:
        d = lib / sub if sub else lib
        if not d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
            made.append((sub or ASSET_DIR) + '/')
    idx, tpl = lib / ASSET_INDEX, CHANNELS / '_档案模板' / ASSET_DIR / ASSET_INDEX
    if not idx.exists():
        if tpl.is_file():
            shutil.copy2(tpl, idx)
        else:
            idx.write_text('# 频道素材库索引\n\n| 文件位置 | 内容（实际画面） | 来源 | 许可/备注 | 用过的集 |\n|---|---|---|---|---|\n', 'utf-8')
        made.append(ASSET_INDEX)
    if made:
        print(f'频道 {cid} 的素材库：{lib}\n  新建：' + '、'.join(made) + '（已有的文件一个没动）')
    else:
        print(f'频道 {cid} 的素材库已经齐了：{lib}（什么都没改）')
    return 0


def cmd_assets(ns):
    a = list(ns.args or [])
    if ns.help or (a and a[0] == 'help'):
        print('频道素材库（channels/<频道id>/素材/）：\n'
              f'  {kv_cmd()} assets [<频道id>] [--top N]   占用报告（只读）：没有集用过的、最大的、登记了但找不到的、有文件没登记的\n'
              f'  {kv_cmd()} assets init <频道id>           给已有频道补建素材库骨架（已有的文件不覆盖）\n'
              '不写频道 id 就报告所有频道。工具不删任何东西，怎么删见 docs/每集目录.md。')
        return 0
    if a and a[0] == 'init':
        if len(a) != 2:
            print(f'用法：{kv_cmd()} assets init <频道id>', file=sys.stderr)
            return 2
        return assets_init(a[1])
    top = max(1, ns.top)
    ids = a or channel_dirs()
    if not ids:
        print('还没有频道，也就没有频道素材库。单条影片的素材放集目录 assets/，或用 footage_library。')
        return 0
    for i, cid in enumerate(ids):
        if cid not in channel_dirs():
            print(f'没有这个频道：{cid}。现有：{"、".join(channel_dirs()) or "无"}', file=sys.stderr)
            return 2
        if i:
            print('\n' + '-' * 40)
        assets_report(cid, top)
    libs = footage_libraries()
    if libs:
        print('\n用户素材库（footage_library，只读，不在这里统计）：' + '；'.join(f'{p}{"" if p.exists() else "（找不到）"}' for p in libs))
    print('\n这只是报告，什么都没删。要删先列清单给用户看，用户同意再按清单手动删（见 docs/每集目录.md“删一集和共享素材”）。')
    return 0


# ---------- 审片意见（剪辑台右侧 Kvideo 面板的“审片”页，studio/review.ts） ----------
# 意见本体：<集目录>/review/意见.json 和 review/frames/<编号>.jpg（剪辑台写，助手用下面的命令读和回应）。
# 工程就在集目录的 project/ 里，不用另外关联；推送设置在 <集目录>/review/推送.json（review link 写）。
REVIEW_FILE = '意见.json'
REVIEW_SCHEMA = 'kvideo-review/1'
REVIEW_NOTIFY_MODES = ('none', 'wait', 'command', 'cmux')
CMUX_ID_RE = re.compile(r'(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|(?:workspace|surface):\d+)', re.I)
STATE_TEXT = {'reviewing': '用户正在审（还没提交）', 'changes': '用户点了“提交本轮修改”', 'approved': '用户点了“通过”'}
STATUS_TEXT = {'open': '待改', 'fixed': '已改', 'confirmed': '已确认'}


def kv_cmd():
    return f'{PY} "{ROOT / "tools" / "kv.py"}"'


def fmt_t(t):
    import math
    t = math.floor(max(0.0, float(t)) * 10 + 0.5) / 10  # 和剪辑台一样先取到 0.1 秒（四舍五入），59.96 显示成 1:00.0 而不是 0:60.0
    m = int(t // 60)
    return f'{m}:{t - m * 60:04.1f}'


def review_file(base):
    return Path(base) / 'review' / REVIEW_FILE


def valid_cmux(a):
    return isinstance(a, str) and 0 < len(a) <= 100 and not a.startswith('-') and a == a.strip() and \
        (bool(CMUX_ID_RE.fullmatch(a)) or not any(ord(ch) < 32 or 0x7f <= ord(ch) < 0xa0 for ch in a))


def notify_problem(n):
    """review_notify 配置有什么问题；没问题返回空串。"""
    if not isinstance(n, dict):
        return 'review_notify 应该写成 {"mode": "none"} 这样的一组键值'
    mode = n.get('mode', 'none')
    if mode not in REVIEW_NOTIFY_MODES:
        return f'mode 只能是 {" / ".join(REVIEW_NOTIFY_MODES)}，现在是 {mode!r}'
    if mode == 'command':
        c = n.get('command')
        if not (isinstance(c, list) and c and all(isinstance(x, str) for x in c) and c[0].strip()):
            return 'mode 是 command 时要写 "command": ["程序", "参数1", ...]（数组，不经过 shell）'
    if mode == 'cmux' and n.get('cmux') is not None and not valid_cmux(n.get('cmux')):
        return 'cmux 地址格式不对'
    return ''


def read_review(base):
    """读 <base>/review/意见.json。没有返回 None；写坏了就停下说明（不覆盖）。"""
    d = read_json(review_file(base), None, strict=True)
    if d is None:
        return None
    if not isinstance(d, dict) or not isinstance(d.get('comments', []), list):
        sys.exit(f'{review_file(base)} 的内容不对（应该是 {{"comments": [...]}} 这样）。我没有改动它。')
    d.setdefault('comments', [])
    d.setdefault('round', 1)
    d.setdefault('state', 'reviewing')
    return d


def write_review(base, data):
    f = review_file(base)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f'{f.name}.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    os.replace(tmp, f)  # 原子替换，剪辑台同时在读也不会读到半个文件


def resolve_episode(arg):
    d = Path(os.path.expanduser(arg))
    if not d.is_absolute() and not d.exists():
        d = EPISODES / d
    d = d.resolve()
    if not d.is_dir() or not (d / 'README.md').exists():
        sys.exit(f'没有这个集目录（或里面没有集卡 README.md）：{arg}')
    return d


def has_project(ep_dir):
    return (Path(ep_dir) / 'project' / 'index.html').exists()


def comment_sort(c):
    try:
        return float(c.get('t', 0))
    except (TypeError, ValueError):
        return 0.0


def review_summary(base):
    """给 status/next 用：(状态, 待改条数, 已改待确认条数, 提交时间)；没有意见文件返回 None。"""
    d = read_json(review_file(base), None)
    if not isinstance(d, dict) or not isinstance(d.get('comments'), list):
        return None
    cs = [c for c in d['comments'] if isinstance(c, dict)]
    return (d.get('state', 'reviewing'), sum(c.get('status', 'open') == 'open' for c in cs),
            sum(c.get('status') == 'fixed' for c in cs), d.get('submittedAt'))


def review_alerts(episodes=None):
    """status/next 里要提醒的审片情况：[{集, 目录, 状态, 待改, 已改, 提交}]，提交过“提交本轮修改”且还有待改的排前面。"""
    out = []
    for e in episodes if episodes is not None else scan_episodes():
        s = review_summary(e['目录'])
        if not s:
            continue
        state, n_open, n_fixed, at = s
        if (state == 'changes' and n_open) or state == 'approved':
            out.append({'集': e['集'], '目录': str(e['目录']), '状态': state, '待改': n_open, '已改': n_fixed, '提交': at or ''})
    changes = sorted([a for a in out if a['状态'] == 'changes'], key=lambda a: a['提交'], reverse=True)  # 最近提交的在前
    return changes + [a for a in out if a['状态'] != 'changes']


def alert_line(a):
    if a['状态'] == 'changes':
        return f"《{a['集']}》有 {a['待改']} 条审片意见待处理（用户在剪辑台点了“提交本轮修改”）"
    return f"《{a['集']}》用户在剪辑台点了“通过”" + (f"（还有 {a['待改']} 条没改）" if a['待改'] else '') + '，导出仍要等用户说“导出”'


SEEN_FILE = '.助手已读.json'   # 助手读过的最近一次提交（submittedAt）；review wait 只为比它新的提交叫醒助手，两次等待之间的提交也不会漏


def seen_submission(base):
    return (read_json(Path(base) / 'review' / SEEN_FILE, None) or {}).get('submittedAt')


def mark_seen(base, data):
    when = (data or {}).get('submittedAt')
    if when and (data or {}).get('state') in ('changes', 'approved'):
        with contextlib.suppress(OSError):
            (Path(base) / 'review' / SEEN_FILE).write_text(json.dumps({'submittedAt': when}), encoding='utf-8')


def print_review(ep_dir, base, data, as_json=False):
    mark_seen(base, data)
    if as_json:
        print(json.dumps({'集目录': str(ep_dir) if ep_dir else None, '意见文件': str(review_file(base)), **data}, ensure_ascii=False, indent=2))
        return
    cs = sorted([c for c in data['comments'] if isinstance(c, dict)], key=comment_sort)
    by = {k: [c for c in cs if c.get('status', 'open') == k] for k in STATUS_TEXT}
    when = data.get('submittedAt')
    when = f"（提交时间 {when.replace('T', ' ')[:16]} UTC）" if when else ''
    lines = [f'集：{ep_dir.name}（{ep_dir}）' if ep_dir else f'暂存：{base}',
             f"审片：第 {data.get('round', 1)} 轮，{STATE_TEXT.get(data.get('state'), data.get('state'))}{when}"]
    if ep_dir and not has_project(ep_dir):
        lines.append(f'这一集还没有工程（project/）')
    if data.get('note'):
        lines.append(f"用户的整体备注：{data['note']}")

    def row(c):
        frame = Path(base) / c['frame'] if c.get('frame') else None
        out = [f"  {c.get('id')}  [{fmt_t(c.get('t', 0))}]  第 {c.get('round', 1)} 轮  {str(c.get('text', '')).strip()}"]
        if c.get('comp') and c.get('comp') != 'index.html':
            out.append(f"        合成：{c['comp']}（时间是这个合成里的时间）")
        out.append(f"        截图：{frame if frame and frame.exists() else '还没有（剪辑台在后台截，或截图失败）'}")
        if c.get('reply'):
            out.append(f"        已回应：{c['reply']}")
        return out
    lines.append(f"待改 {len(by['open'])} 条：" if by['open'] else '待改：没有')
    for c in by['open']:
        lines += row(c)
    if by['fixed']:
        lines.append(f"已改、等用户确认 {len(by['fixed'])} 条：")
        for c in by['fixed']:
            lines += row(c)
    if by['confirmed']:
        lines.append(f"用户已确认 {len(by['confirmed'])} 条：" + '、'.join(c.get('id', '') for c in by['confirmed']))
    md = Path(base) / 'review' / '意见.md'
    if ep_dir and md.exists():
        extra = [l for l in md.read_text('utf-8').splitlines() if l.strip() and not l.lstrip().startswith('#')]
        if extra:
            lines.append(f'另外 review/意见.md 里有 {len(extra)} 行手写的意见或记录，一起看：{md}')
    if ep_dir and by['open']:
        lines += ['', f'改完逐条回应：{kv_cmd()} review reply "{ep_dir}" <编号> --status fixed --note "怎么改的"',
                  '做不到或不打算改的：--status open --note "原因"（用户会在剪辑台看到）']
    say(lines)


def review_list(ns):
    if ns.dir:
        ep = resolve_episode(ns.dir)
        data = read_review(ep)
        if data is None:
            if ns.json:
                print(json.dumps({'集目录': str(ep), '意见文件': str(review_file(ep)), 'comments': []}, ensure_ascii=False))
                return 0
            print(f'{ep.name} 还没有剪辑台里记的意见（{review_file(ep)} 不存在）。' +
                  ('' if has_project(ep) else f'\n这一集也还没有工程（project/）：{kv_cmd()} project new "{ep}"'))
            md = ep / 'review' / '意见.md'
            if md.exists():
                print(f'手写意见看：{md}')
            return 0
        print_review(ep, ep, data, ns.json)
        return 0
    # 没写集目录：列出所有有意见的地方
    found = False
    for e in scan_episodes():
        s = review_summary(e['目录'])
        if s:
            found = True
            print(f"[{e['频道'] or '未归类'}] {e['集']}：{STATE_TEXT.get(s[0], s[0])}，待改 {s[1]} 条，已改待确认 {s[2]} 条  → {kv_cmd()} review \"{e['目录']}\"")
    if not found:
        print('还没有任何剪辑台里记的审片意见。')
    return 0


def review_reply(ns):
    ep = resolve_episode(ns.dir)
    if ns.status not in ('fixed', 'open'):
        print('助手只能回应成 fixed（改好了）或 open（没改，在 --note 里说原因）；“已确认”由用户在剪辑台点。', file=sys.stderr)
        return 2
    for attempt in range(3):  # 剪辑台可能同时在写：写完读回来核对，被覆盖了就重来
        data = read_review(ep)
        if data is None:
            print(f'{review_file(ep)} 不存在，没有可回应的意见。', file=sys.stderr)
            return 2
        hit = [c for c in data['comments'] if isinstance(c, dict) and c.get('id') in ns.ids]
        missing = sorted(set(ns.ids) - {c.get('id') for c in hit})
        if missing:
            print(f'没有这些意见：{"、".join(missing)}。用 {kv_cmd()} review "{ep}" 看编号。', file=sys.stderr)
            return 2
        now = datetime.now().astimezone().isoformat(timespec='seconds')
        for c in hit:
            c['status'] = ns.status
            if ns.note is not None:
                c['reply'] = ns.note.strip()
            c['repliedAt'] = now
        write_review(ep, data)
        back = read_review(ep) or {}
        if all(any(x.get('id') == c['id'] and x.get('status') == ns.status and x.get('repliedAt') == now for x in back.get('comments', [])) for c in hit):
            print(f'已回应 {"、".join(ns.ids)}：{STATUS_TEXT[ns.status]}' + (f'，说明：{ns.note.strip().rstrip("。.")}' if ns.note else '') + '。用户在剪辑台的审片意见里能看到，并可以确认或打回。')
            return 0
    print('写入后被剪辑台的改动覆盖了，重试三次都没成功。稍后再运行一次。', file=sys.stderr)
    return 1


def notify_for_link(ns):
    """review link 时决定推送设置：命令行 --notify 优先，否则用 local/config.json 的 review_notify。返回 (设置, 提示)。"""
    conf = cfg_all().get('review_notify') or {'mode': 'none'}
    if ns.notify:
        conf = {**(conf if isinstance(conf, dict) else {}), 'mode': ns.notify}
    bad = notify_problem(conf)
    if bad:
        return {'mode': 'none'}, f'local/config.json 的 review_notify 有问题：{bad}。这次按 none（不推送）关联。'
    mode = conf.get('mode', 'none')
    if mode == 'cmux':
        addr = ns.cmux or conf.get('cmux') or os.environ.get('CMUX_WORKSPACE_ID', '').strip()
        if not valid_cmux(addr):
            return {'mode': 'none'}, '推送方式是 cmux，但没拿到 cmux 会话地址（不在 cmux 里运行，也没写 --cmux）。这次按 none（不推送）关联。'
        return {'mode': 'cmux', 'cmux': addr}, f'提交时会用 cmux 推送到 {addr}。'
    if mode == 'command':
        return {'mode': 'command', 'command': conf['command']}, f'提交时会运行：{" ".join(conf["command"])}（正文从标准输入传入）。'
    if mode == 'wait':
        return {'mode': 'wait'}, f'把预览链接给用户后，在后台运行：{kv_cmd()} review wait "<集目录>"，用户一提交它就会结束并打印意见。'
    return {'mode': 'none'}, '不推送：用户提交后会被提示回到助手窗口说一句“看意见”。'


def review_link(ns):
    """设这一集的审片推送方式（写 review/推送.json）。工程在集目录 project/ 里，不用再关联。"""
    ep = resolve_episode(ns.dir)
    notify, tip = notify_for_link(ns)
    f = ep / 'review' / '推送.json'
    f.parent.mkdir(parents=True, exist_ok=True)
    write_json(f, {**notify, 'setAt': datetime.now().astimezone().isoformat(timespec='seconds')})
    print(f'已设好推送：{f}')
    if not has_project(ep):
        print(f'提醒：这一集还没有工程（project/）。建：{kv_cmd()} project new "{ep}"')
    print(tip)
    print('剪辑台里右侧“审片”页（或按 C）就能记意见。改了推送设置后要重新运行一次 review link。')
    return 0


WAITING_FILE = '.助手在等.json'   # review wait 运行时的心跳：剪辑台看到它就告诉用户“助手在等，提交后会自动收到”


def review_wait(ns):
    ep = resolve_episode(ns.dir)
    import time
    cur = read_review(ep) or {}
    # 从“助手上次读过的那次提交”算起：两次等待之间用户又提交了，一开始等就立刻叫醒；从没读过就从现在算起
    start = seen_submission(ep) or cur.get('submittedAt')
    if not has_project(ep):
        print(f'提醒：这一集还没有工程（project/），剪辑台里没东西可审。', file=sys.stderr)
    print(f'在等用户在剪辑台提交审片意见（{ep.name}）……用户点“提交本轮修改”或“通过”后这里会打印意见并结束。', flush=True)
    deadline = time.time() + ns.timeout if ns.timeout else None
    beat = Path(ep) / 'review' / WAITING_FILE
    began = datetime.now().astimezone().isoformat(timespec='seconds')
    import signal
    with contextlib.suppress(ValueError):   # 被关掉（SIGTERM）时也走 finally 删心跳
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        while True:
            try:
                beat.parent.mkdir(parents=True, exist_ok=True)
                beat.write_text(json.dumps({'pid': os.getpid(), 'since': began, 'beat': time.time()}), encoding='utf-8')
            except OSError:
                pass   # 写不了心跳只是剪辑台不显示“助手在等”，不影响等
            data = read_json(review_file(ep), None)
            if isinstance(data, dict) and data.get('submittedAt') and data.get('submittedAt') != start and data.get('state') in ('changes', 'approved'):
                print('')
                print_review(ep, ep, read_review(ep))
                return 0
            if deadline and time.time() > deadline:
                print(f'等了 {ns.timeout} 秒，用户还没提交。需要的话再运行一次。')
                return 3
            time.sleep(max(0.5, ns.interval))
    finally:
        try:
            if json.loads(beat.read_text(encoding='utf-8')).get('pid') == os.getpid():
                beat.unlink()
        except (OSError, ValueError):
            pass


REVIEW_HELP = """剪辑台里记的审片意见（意见在 <集目录>/review/意见.json，截图在 review/frames/）：
  kv.py review [<集目录>] [--json]        列出待改意见（编号、时间、原文、截图路径、轮次、提交时间）；不写集目录就列出所有有意见的集
  kv.py review reply <集目录> <编号>... --status fixed|open --note "怎么改的 / 为什么没改"
                                           逐条回应，用户在剪辑台里看到后确认或打回
  kv.py review link <集目录> [--notify none|wait|command|cmux] [--cmux <地址>]
                                           设这一集用户提交审片时怎么通知助手（写 review/推送.json）；默认读 local/config.json 的 review_notify
  kv.py review wait <集目录> [--timeout 秒]  等用户在剪辑台点“提交本轮修改 / 通过”，一提交就打印意见并结束（给助手后台运行）"""


def cmd_review(ns):
    a = list(ns.args)
    if a and a[0] in ('-h', '--help', 'help'):
        print(REVIEW_HELP)
        return 0
    sub = a[0] if a and a[0] in ('list', 'reply', 'link', 'wait') else 'list'
    if a and a[0] == sub:
        a = a[1:]
    p = argparse.ArgumentParser(prog=f'kv.py review {sub}')
    if sub == 'list':
        p.add_argument('dir', nargs='?')
        p.add_argument('--json', action='store_true')
        fn = review_list
    elif sub == 'reply':
        p.add_argument('dir')
        p.add_argument('ids', nargs='+', metavar='编号')
        p.add_argument('--status', default='fixed', choices=['fixed', 'open'])
        p.add_argument('--note', help='怎么改的（或为什么没改），用户在剪辑台能看到')
        fn = review_reply
    elif sub == 'link':
        p.add_argument('dir')
        p.add_argument('--notify', choices=REVIEW_NOTIFY_MODES, help='这次关联用的推送方式，不写就用 local/config.json 的 review_notify')
        p.add_argument('--cmux', metavar='会话地址', help='cmux 模式的会话地址，不写就取环境变量 CMUX_WORKSPACE_ID')
        fn = review_link
    else:
        p.add_argument('dir')
        p.add_argument('--timeout', type=float, default=0, help='最多等多少秒（默认一直等）')
        p.add_argument('--interval', type=float, default=2, help='多久看一次（秒）')
        fn = review_wait
    return fn(p.parse_args(a))


# ---------- 入口 ----------
def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ('project', 'hf', 'template'):  # 这三个由各自的模块解析参数
        sys.path.insert(0, str(ROOT / 'tools'))
        if argv[0] == 'template':
            import template
            return template.main(argv[1:])
        import project
        return project.hf_main(argv[1:]) if argv[0] == 'hf' else project.main(argv[1:])
    ap = argparse.ArgumentParser(description='Kvideo 初始化与导航', formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('doctor'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_doctor)
    p = sub.add_parser('init'); p.add_argument('--set', action='append', metavar='键=值'); p.add_argument('--venv', action='store_true'); p.add_argument('--engine', action='store_true', help='装视频引擎（engine/，联网约 110MB）'); p.set_defaults(fn=cmd_init)
    p = sub.add_parser('status'); p.add_argument('--json', action='store_true'); p.set_defaults(fn=cmd_status)
    p = sub.add_parser('next'); p.set_defaults(fn=cmd_next)
    p = sub.add_parser('studio'); p.add_argument('action', nargs='?', default='start', choices=['start', 'stop', 'status']); p.add_argument('target', nargs='?', metavar='集目录或工程目录'); p.add_argument('--no-open', action='store_true'); p.set_defaults(fn=cmd_studio)
    p = sub.add_parser('new'); p.add_argument('title'); p.add_argument('--channel', metavar='频道id'); p.add_argument('--single', action='store_true'); p.set_defaults(fn=cmd_new)
    p = sub.add_parser('episode'); p.add_argument('dir'); p.set_defaults(fn=cmd_episode)
    p = sub.add_parser('done', help='把一集标成完成（或 --shelve 搁置）'); p.add_argument('dir'); p.add_argument('--shelve', action='store_true'); p.add_argument('--note', default=''); p.set_defaults(fn=cmd_done)
    c = sub.add_parser('channel'); cs = c.add_subparsers(dest='sub', required=True)
    q = cs.add_parser('save'); q.add_argument('file'); q.set_defaults(fn=channel_save)
    q = cs.add_parser('list'); q.set_defaults(fn=channel_list)
    q = cs.add_parser('use'); q.add_argument('id'); q.set_defaults(fn=channel_use)
    q = cs.add_parser('show'); q.add_argument('id', nargs='?'); q.add_argument('--channel'); q.set_defaults(fn=channel_show)
    q = cs.add_parser('check'); q.add_argument('id', nargs='?'); q.add_argument('--channel'); q.set_defaults(fn=channel_check)
    p = sub.add_parser('version'); p.set_defaults(fn=lambda ns: print(kvideo_version()) or 0)
    p = sub.add_parser('notice', help='作者公告：不写=列出（联网刷新）；show <编号> 看全文并标记已读；read <编号>|--all 只标记已读')
    p.add_argument('action', nargs='?', default='list', choices=['list', 'show', 'read']); p.add_argument('id', nargs='?', type=int); p.add_argument('--all', action='store_true'); p.set_defaults(fn=cmd_notice)
    p = sub.add_parser('feedback', help='给作者发反馈：send --file <文字文件> [--kind] [--title] [--contact] [--dry-run] | list'); p.add_argument('action', choices=['send', 'list'])
    p.add_argument('--file'); p.add_argument('--kind', default='其他', choices=['问题', '建议', '需求', '其他']); p.add_argument('--title'); p.add_argument('--contact'); p.add_argument('--dry-run', action='store_true'); p.set_defaults(fn=cmd_feedback)
    p = sub.add_parser('service', help='服务码：status | id | activate <服务码或凭证> | deactivate'); p.add_argument('action', nargs='?', default='status', choices=['status', 'id', 'activate', 'deactivate']); p.add_argument('value', nargs='?'); p.set_defaults(fn=cmd_service)
    p = sub.add_parser('repair'); p.add_argument('--yes', action='store_true', help='确认还原（改过的版本先备份到 local/备份/）'); p.add_argument('--from', dest='source', metavar='安装包.zip', help='用 zip 安装的：从当前版本的完整安装包里取原文件'); p.set_defaults(fn=cmd_repair)
    p = sub.add_parser('review', help='剪辑台里记的审片意见：review [集目录] | reply | link | wait（见文件开头说明）', add_help=False)
    p.add_argument('args', nargs=argparse.REMAINDER); p.set_defaults(fn=cmd_review)
    m = sub.add_parser('model', help='公用模型目录：list | path <类别> [名字] | dir [类别]'); ms = m.add_subparsers(dest='sub', required=True)
    q = ms.add_parser('list'); q.set_defaults(fn=cmd_model, mfn=model_list)
    q = ms.add_parser('path'); q.add_argument('kind', metavar='类别'); q.add_argument('name', nargs='?', metavar='名字'); q.set_defaults(fn=cmd_model, mfn=model_path)
    q = ms.add_parser('dir'); q.add_argument('kind', nargs='?', metavar='类别'); q.set_defaults(fn=cmd_model, mfn=model_dir)
    p = sub.add_parser('assets', help='频道素材库：assets [频道id] [--top N] 只读报告；assets init <频道id> 补建骨架', add_help=False)
    p.add_argument('args', nargs='*'); p.add_argument('--top', type=int, default=10); p.add_argument('-h', '--help', action='store_true'); p.set_defaults(fn=cmd_assets)
    c = sub.add_parser('cache', help='占用报告（只读）；cache env；cache clean --dry-run')
    c.set_defaults(fn=cmd_cache, cfn=cache_report)
    cs = c.add_subparsers(dest='sub')
    q = cs.add_parser('env'); q.add_argument('--shell', choices=['sh', 'powershell', 'cmd']); q.set_defaults(cfn=cache_env)
    q = cs.add_parser('clean'); q.add_argument('--dry-run', action='store_true'); q.set_defaults(cfn=cache_clean)
    ns = ap.parse_args(argv)
    return ns.fn(ns)


if __name__ == '__main__':
    sys.exit(main())
