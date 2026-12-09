"""本机路径配置读取。所有 tools/ 里的脚本都从这里取路径，不写死。

用法：
    from kvconfig import ROOT, cfg
    ffmpeg = cfg('ffmpeg')          # 读 local/config.json，环境变量 KV_FFMPEG 可覆盖
    libs = cfg_list('footage_library')  # 可填多个路径的键，返回列表（一个路径写字符串也行）
    python3 tools/kvconfig.py       # 打印全部配置并检查路径是否存在

ROOT 是 Kvideo 总目录（本文件的上上级），不依赖当前工作目录。
"""
import json, os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_CFG_PATH = ROOT / 'local' / 'config.json'
_cache = None


def _load():
    global _cache
    if _cache is None:
        _cache = json.loads(_CFG_PATH.read_text('utf-8')) if _CFG_PATH.exists() else {}
    return _cache


def cfg(key, default=None, required=False):
    v = os.environ.get('KV_' + key.upper()) or _load().get(key)
    if not v and key in ('ffmpeg', 'ffprobe', 'node'):
        v = shutil.which(key)
    if not v:
        v = default
    if required and not v:
        raise SystemExit(f'没有配置 {key}：请在 {_CFG_PATH} 里补上（见 docs/本机配置.md）')
    return v


def cfg_list(key):
    """可以填多个路径的键（如 footage_library）：config 里写字符串（一个）或列表（多个）都认，返回字符串列表；
    环境变量 KV_<键名> 按系统路径分隔符分开（Windows 用 ;，macOS/Linux 用 :）。没配返回 []。"""
    env = os.environ.get('KV_' + key.upper())
    v = env.split(os.pathsep) if env else _load().get(key)
    if isinstance(v, str):
        v = [v]
    return [str(x).strip() for x in (v or []) if isinstance(x, str) and x.strip()]


def check():
    bad = 0
    for k, v in _load().items():
        if k.startswith('_'):
            continue
        if not isinstance(v, (str, list)) or k in ('dev_mode', 'review_notify'):
            continue  # 开关、字典之类不是路径
        for p in (v if isinstance(v, list) else [v]):
            if not isinstance(p, str) or not p:
                continue
            ok = Path(os.path.expanduser(p)).exists()
            bad += not ok
            print(('OK   ' if ok else '缺失 ') + f'{k} = {p}')
    return bad


if __name__ == '__main__':
    sys.exit(1 if check() else 0)
