#!/usr/bin/env python3
"""视频下载统一入口：抖音、B站、YouTube、小红书，其他网站尽量交给 yt-dlp。只用标准库。

    python3 tools/media/download.py "<链接或分享文本>" [更多…] [--out 目录] [--subs] [--quality 1080p]
    python3 tools/media/download.py "<抖音图文链接>" --out 目录     # 图文作品：全部图片下到 <标题>-douyin-<id>/01.jpg…，加 文案.txt
    python3 tools/media/download.py --douyin-setup      # 抖音首次准备：开独立窗口，自己过一次验证
    python3 tools/media/download.py --douyin-reset      # 删掉抖音的独立浏览器配置目录

- 抖音图文作品（一组图片）也走 douyin_download.mjs：图片统一存成 jpg（只有 webp 时用 ffmpeg 转），下完核对张数、体检分辨率。
- 抖音走 douyin_download.mjs（独立浏览器配置目录 local/browser-profile/douyin，不碰日常 Chrome）；
  页面改版拿不到地址时，若装了 yt-dlp，用这个独立目录里的 Cookie 让 yt-dlp 兜底一次。
- 其他平台调用本机 yt-dlp；没装时提示装法，不自动安装。合并音视频要 ffmpeg。
- --subs：先取平台字幕（人工优先于自动），转成 .srt 和 .txt；没有就明说，转写按 docs/接入指引.md 第三节。
- 下载后自动体检（probe.py）。只下公开、你有权访问的单条视频；账号主页、合集、登录、付费一律不做。
说明见 tools/media/README.md。
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from kvconfig import ROOT, cfg  # noqa: E402

DOUYIN_JS = HERE / 'douyin_download.mjs'
DOUYIN_SEARCH_JS = HERE / 'douyin_search.mjs'
DOUYIN_PROFILE = ROOT / 'local' / 'browser-profile' / 'douyin'

# ---------- 链接 ----------
URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")


def extract_urls(text):
    """从链接或分享文本里取出所有链接（去重、保序）。分享文本里链接后面常紧跟中文，只认 URL 允许的字符。"""
    out = []
    for m in URL_RE.finditer(text or ''):
        u = re.sub(r"[),.;!'\"\]]+$", '', m.group(0))
        if u not in out:
            out.append(u)
    return out


def _host(url):
    try:
        return (urlparse(url).hostname or '').lower()
    except ValueError:
        return ''


def _is(host, *domains):
    return any(host == d or host.endswith('.' + d) for d in domains)


def platform_of(url):
    h = _host(url)
    if _is(h, 'douyin.com', 'iesdouyin.com'):
        return 'douyin'
    if _is(h, 'bilibili.com', 'b23.tv', 'bili2233.cn'):
        return 'bilibili'
    if _is(h, 'youtube.com', 'youtu.be', 'youtube-nocookie.com'):
        return 'youtube'
    if _is(h, 'xiaohongshu.com', 'xhslink.com'):
        return 'xiaohongshu'
    return 'other'


def refuse_reason(url):
    """账号主页、合集、播放列表：本工具只下单条视频，不批量爬。返回原因，可以下就返回空串。"""
    u = urlparse(url)
    h, p = (u.hostname or '').lower(), u.path
    if _is(h, 'space.bilibili.com') or (_is(h, 'bilibili.com') and re.search(r'/(medialist|favlist|list)/', p)):
        return '这是 B站 的个人空间或列表页'
    if _is(h, 'youtube.com'):
        if p.startswith(('/@', '/channel/', '/c/', '/user/')) and not re.match(r'^/@[^/]+/shorts/', p):
            return '这是 YouTube 频道页'
        if p.startswith('/playlist') or (p == '/watch' and 'list' in parse_qs(u.query) and 'v' not in parse_qs(u.query)):
            return '这是 YouTube 播放列表'
    if _is(h, 'douyin.com') and p.startswith('/user/') and 'modal_id' not in parse_qs(u.query):
        return '这是抖音的用户主页'
    if _is(h, 'xiaohongshu.com') and p.startswith('/user/profile'):
        return '这是小红书的用户主页'
    return ''


# ---------- 文件名 ----------
_RESERVED = re.compile(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])$', re.I)
_BAD = set('<>:"/\\|?*')
_DROP_CATS = {'So', 'Cf', 'Co', 'Cn', 'Cs'}
_VS = {chr(0xFE0E), chr(0xFE0F)}


def clean_title(title, max_len=40):
    """Windows 不允许的字符和控制字符变空格，去掉表情符号和零宽字符，# 去掉，空白变下划线，按字数截断。
    和 douyin_download.mjs（douyin_core.mjs 的 cleanTitle）同一套规则。"""
    s = unicodedata.normalize('NFC', str(title or ''))
    s = ''.join(' ' if (c in _BAD or unicodedata.category(c) == 'Cc') else c for c in s)
    s = ''.join(c for c in s if unicodedata.category(c) not in _DROP_CATS and c not in _VS)
    s = s.replace('#', ' ')
    s = re.sub(r'\s+', '_', s)
    s = re.sub(r'_+', '_', s)
    s = s[:max_len]
    s = re.sub(r'^[._\s-]+|[._\s-]+$', '', s)
    if _RESERVED.match(s):
        s = '_' + s
    return s


def safe_filename(title, plat, vid, ext='mp4', max_len=40):
    """<标题清洗>-<平台>-<id>.<扩展名>；ext 传空串就不带扩展名（图文作品的文件夹名）"""
    t = clean_title(title, max_len) or 'video'
    tail = '-'.join(x for x in (plat, re.sub(r'[^A-Za-z0-9_-]', '', str(vid or ''))) if x)
    return f'{t}-{tail}.{ext}' if ext else f'{t}-{tail}'


def parse_quality(q):
    """'1080p' / '720' / 'best' → 高度上限（int）或 None（不限）"""
    if not q or str(q).lower() in ('best', 'max', '最高'):
        return None
    m = re.match(r'^(\d{3,4})p?$', str(q).strip().lower())
    if not m:
        raise SystemExit(f'--quality 看不懂：{q}（写 1080p、720p 或 best）')
    return int(m.group(1))


# ---------- 错误分类 ----------
MESSAGES = {
    'need_verify': '平台要求人机验证（滑块 / “确认你不是机器人”）。脚本不破解验证。抖音：按提示在独立窗口里自己过一次；YouTube 多半是当前网络（代理、机房 IP）被风控，换网络或稍后再试。',
    'need_login': '这条要登录才能看（或账号可见、会员可见）。本工具不替你登录；换一条公开视频，或你自己决定是否提供 Cookie 文件（见 tools/media/README.md）。',
    'paid': '这是付费 / 会员内容，不下载。',
    'deleted': '视频已删除、设为私密或不可见。',
    'not_video': '这是图文作品，不是视频。',
    'note_no_images': '这是图文作品，但没取到图片地址：可能抖音改版，或页面没加载完。重试一次；还不行把完整输出告诉维护者。',
    'geo': '这条视频在当前地区看不了。',
    'blocked': '平台拒绝了请求（风控 / 频率限制，HTTP 403/412/429）。过一会儿再试，别连续重试。',
    'network': '网络问题：连不上或下载中断。检查网络（需要的话开代理）后重试。',
    'unsupported': 'yt-dlp 不认识这个网站或链接格式，只能请用户自己下载后给文件。',
    'format': '没有符合要求的清晰度，换个 --quality（比如 720p 或 best）再试。',
    'js_runtime': 'YouTube 现在要 JavaScript 运行环境解签名：装 deno（brew install deno / winget install DenoLand.Deno），或把 yt-dlp 升到最新版。不会自动从网上拉组件。',
    'ffmpeg': '缺 ffmpeg，没法合并音视频。装 ffmpeg 或在 local/config.json 里配 ffmpeg 路径。',
    'page_changed': '页面上没找到视频地址：可能是平台改版或页面没加载完。重试一次；还不行把完整输出告诉维护者。',
    'profile_busy': '抖音独立浏览器配置目录正被另一个下载占用。等它结束或关掉那个独立窗口后重试。',
    'no_browser': '没找到可用的 Chrome / Edge（抖音下载要用）。装一个，或设环境变量 CHROME 指到浏览器程序。',
    'no_playwright': '抖音下载缺依赖：在 tools/media 目录运行一次 npm install（约 10MB，不下载浏览器）。',
    'no_node': '抖音下载要 Node.js，没找到。见 docs/阶段/0-初始化.md 装 Node。',
    'no_ytdlp': '没装 yt-dlp。',
    'refused': '本工具只下单条视频，不下账号主页、合集、播放列表。请给具体某一条视频的链接。',
    'bad_input': '没认出链接。请给视频链接或 App 里“分享 → 复制链接”的整段文字。',
    'unknown': '下载失败，原因没认出来，看上面 yt-dlp 的原始报错。',
}
USER_ACTION = {'need_verify', 'need_login'}
NOT_AVAILABLE = {'deleted', 'not_video', 'paid', 'geo', 'refused'}

_RULES = [  # 顺序有意义：先认更具体的
    ('need_verify', r"not a bot|confirm you.?re not|captcha|验证码|人机验证|Fresh cookies"),
    ('paid', r'payment|purchase|premium|members[- ]only|join this channel|付费|大会员|充电专属|仅限会员'),
    ('deleted', r'private video|video unavailable|has been removed|been deleted|does not exist|not exist|HTTP Error 404|视频不见了|已删除|不存在|稿件不可见'),
    ('need_login', r'sign in|log ?in|login|cookies|需要登录|请先登录|registered users|age[- ]restricted|confirm your age'),
    ('geo', r'geo.?restrict|not available in your (country|region)|该地区|所在地区'),
    ('blocked', r'HTTP Error (403|412|429)|Too Many Requests|Precondition Failed|rate.?limit'),
    ('js_runtime', r'JavaScript runtime|js[- ]runtime|n challenge|nsig|\bejs\b|remote-components'),
    ('ffmpeg', r'ffmpeg (is )?not (installed|found)|ffprobe and ffmpeg not found'),
    ('format', r'Requested format is not available'),
    ('unsupported', r'Unsupported URL|No video formats found|no suitable InfoExtractor'),
    ('network', r'Unable to download webpage|timed out|timeout|Connection (reset|refused|aborted)|getaddrinfo|Name or service not known|nodename nor servname|SSL|Temporary failure|Network is unreachable|IncompleteRead|ConnectionError'),
]


def classify_error(text):
    """把 yt-dlp 的报错归成一类（见 MESSAGES 的键），认不出返回 'unknown'。"""
    t = text or ''
    errs = '\n'.join(l for l in t.splitlines() if 'ERROR' in l) or t
    for kind, pat in _RULES:
        if re.search(pat, errs, re.I):
            return kind
    return 'unknown'


# ---------- 字幕 ----------
_TS = re.compile(r'(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})')
_TAG = re.compile(r'<[^>]+>')


def _sec(ts):
    m = _TS.fullmatch(ts.strip())
    if not m:
        raise ValueError(ts)
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, '0')) / 1000


def parse_subtitle(text):
    """解析 WebVTT 或 SRT，返回 [(开始秒, 结束秒, 文字)]。
    去掉样式标签；YouTube 自动字幕那种“上一行重复 + 新词”的滚动写法会去重，只留新出现的文字。"""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n').lstrip(chr(0xFEFF))
    cues, last_lines = [], []
    for block in re.split(r'\n\s*\n', text):
        lines = [l for l in block.split('\n') if l.strip()]
        idx = next((i for i, l in enumerate(lines) if '-->' in l), None)
        if idx is None:
            continue
        a, _, b = lines[idx].partition('-->')
        try:
            start, end = _sec(a), _sec(b.strip().split(' ')[0])
        except ValueError:
            continue
        body = [re.sub(r'\s+', ' ', _TAG.sub('', l)).strip() for l in lines[idx + 1:]]
        body = [l.replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&nbsp;', ' ') for l in body if l]
        new = [l for l in body if l not in last_lines]
        if body:
            last_lines = body
        if not new or end - start < 0.05:
            continue
        cues.append((start, end, ' '.join(new)))
    return cues


def _srt_ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def to_srt(cues):
    return ''.join(f'{i}\n{_srt_ts(a)} --> {_srt_ts(b)}\n{t}\n\n' for i, (a, b, t) in enumerate(cues, 1))


def to_txt(cues):
    return '\n'.join(t for _, _, t in cues) + ('\n' if cues else '')


def pick_subtitle(info, lang='zh'):
    """从 yt-dlp 的信息里挑一条字幕：人工字幕优先于自动字幕。
    返回 (语言代码, 'manual'|'auto') 或 None。弹幕、直播聊天不算字幕。"""
    def keys(d):
        return [k for k in (d or {}) if k not in ('danmaku', 'live_chat', 'comments') and (d or {}).get(k)]
    manual = [k for k in keys(info.get('subtitles')) if not k.startswith('ai-')]
    ai = [k for k in keys(info.get('subtitles')) if k.startswith('ai-')]   # B站的 AI 字幕算自动
    auto = keys(info.get('automatic_captions'))
    want = lang.lower()

    def first(cands, *preds):
        for pred in preds:
            for k in cands:
                if pred(k.lower()):
                    return k
        return None
    is_want = lambda k: k == want or k.startswith(want + '-') or k.startswith(want + '_')  # noqa: E731
    k = first(manual, is_want, lambda k: k.startswith('en'), lambda k: True)
    if k:
        return k, 'manual'
    k = first(ai, lambda k: is_want(k[3:]), lambda k: True)
    if k:
        return k, 'auto'
    # 自动字幕：原语言（-orig）最准，其次想要的语言（机器翻译），最后英文
    k = first(auto, lambda k: k.endswith('-orig'), is_want, lambda k: k.startswith('en'))
    if k:
        return k, 'auto'
    return None


def convert_subtitle_file(raw, stem):
    """把下载到的字幕文件转成 <stem>.srt 和 <stem>.txt，删掉原始文件。返回 (srt, txt, 条数)。"""
    cues = parse_subtitle(Path(raw).read_text('utf-8', errors='replace'))
    srt, txt = Path(f'{stem}.srt'), Path(f'{stem}.txt')
    srt.write_text(to_srt(cues), 'utf-8')
    txt.write_text(to_txt(cues), 'utf-8')
    if Path(raw).resolve() not in (srt.resolve(), txt.resolve()):
        Path(raw).unlink(missing_ok=True)
    return srt, txt, len(cues)


# ---------- 外部工具 ----------
def find_ytdlp():
    """yt-dlp 的命令（列表），找不到返回 None。顺序：config 的 yt_dlp → PATH → 当前 Python 装的 yt_dlp 模块。"""
    p = cfg('yt_dlp') or shutil.which('yt-dlp')
    if p:
        return [p]
    try:
        import importlib.util
        if importlib.util.find_spec('yt_dlp'):
            return [sys.executable, '-m', 'yt_dlp']
    except (ImportError, ValueError):
        pass
    return None


def install_hint():
    sysname = platform.system()
    if sysname == 'Darwin':
        how = 'brew install yt-dlp'
    elif sysname == 'Windows':
        how = 'winget install yt-dlp.yt-dlp（或 python -m pip install -U yt-dlp）'
    else:
        how = 'python3 -m pip install -U yt-dlp（或用系统包管理器）'
    return (f'没找到 yt-dlp（B站、YouTube、小红书等要用它下载）。装法：{how}。\n'
            '装之前先告诉用户要装什么、同意再装；装好后不用改配置（装在别处就在 local/config.json 里填 "yt_dlp": "<路径>"）。'
            '本工具不会自动安装。')


def _node():
    return cfg('node') or shutil.which('node')


# ---------- 下载：yt-dlp ----------
def ytdlp_base(ytdlp, plat, cookies=None):
    cmd = list(ytdlp) + ['--no-playlist', '--no-warnings', '--retries', '3', '--fragment-retries', '3']
    ff = cfg('ffmpeg')
    if ff:
        cmd += ['--ffmpeg-location', ff]
    if cookies:
        cmd += ['--cookies', str(cookies)]
    node = _node()
    if plat == 'youtube' and node:
        cmd += ['--js-runtimes', f'node:{node}']   # 默认只认 deno；有 Node 就加上，不从网上拉组件
    return cmd


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)


def format_args(height):
    sort = f'res:{height},vcodec:h264,acodec:m4a' if height else 'vcodec:h264,acodec:m4a'
    return ['-f', 'bv*+ba/b', '-S', sort, '--merge-output-format', 'mp4']


def download_ytdlp(url, plat, out_dir, height, subs, sub_lang, ytdlp, cookies=None, log=print):
    """返回结果字典 {ok, file, title, id, kind, message, subs}"""
    base = ytdlp_base(ytdlp, plat, cookies)
    r = run(base + ['-J', url])
    if r.returncode != 0:
        kind = classify_error(r.stderr)
        return {'ok': False, 'kind': kind, 'message': MESSAGES[kind], 'detail': _last_error(r.stderr)}
    try:
        info = json.loads(r.stdout)
    except ValueError:
        return {'ok': False, 'kind': 'unknown', 'message': MESSAGES['unknown'], 'detail': r.stdout[-300:]}
    if info.get('_type') in ('playlist', 'multi_video') and not info.get('formats'):
        return {'ok': False, 'kind': 'refused', 'message': MESSAGES['refused'] + '（这条链接是合集/多 P）'}
    if plat == 'other':
        plat = re.sub(r'[^a-z0-9]', '', str(info.get('extractor_key') or info.get('extractor') or 'web').lower())[:20] or 'web'
    vid = info.get('id') or ''
    name = safe_filename(info.get('title') or vid, plat, vid)
    target = Path(out_dir) / name
    stem = target.with_suffix('')
    res = {'ok': True, 'file': str(target), 'title': info.get('title') or '', 'id': vid, 'platform': plat, 'url': url}
    if target.exists() and target.stat().st_size > 0:
        log(f'已存在，跳过下载：{target}')
    else:
        log(f'下载：{info.get("title") or vid}（{plat}）→ {target}')
        cmd = base + format_args(height) + ['-o', f'{stem}.%(ext)s', '--print', 'after_move:filepath', '--no-simulate', '--progress', '--newline', url]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')   # 进度直接显示给用户
        got = [l.strip() for l in (p.stdout or '').splitlines() if l.strip()]
        final = Path(got[-1]) if got else target
        if p.returncode != 0 or not final.exists():
            return {'ok': False, 'kind': 'unknown', 'message': '下载没完成，看上面 yt-dlp 的报错（' + MESSAGES['network'] + '）'}
        if final != target and final.suffix.lower() != '.mp4':
            log(f'注意：平台只给了 {final.suffix} 格式，没转成 mp4：{final}')
        res['file'] = str(final)
    if subs:
        res['subs'] = fetch_subs(url, info, stem, sub_lang, base, log)
    return res


def fetch_subs(url, info, stem, lang, base, log=print):
    choice = pick_subtitle(info, lang)
    if not choice:
        return {'ok': False, 'message': '没有平台字幕。要文字就转写：按 docs/接入指引.md 第三节（本地 whisper 等），这里不联网识别。'}
    key, kind = choice
    flag = '--write-subs' if (info.get('subtitles') or {}).get(key) else '--write-auto-subs'
    tmp = Path(tempfile.mkdtemp(prefix='kv-subs-', dir=str(Path(stem).parent)))
    try:
        r = run(base + ['--skip-download', flag, '--sub-langs', key, '--sub-format', 'vtt/srt/best', '-o', str(tmp / 's.%(ext)s'), url])
        files = [f for f in tmp.iterdir() if f.suffix.lower() in ('.vtt', '.srt')]
        if r.returncode != 0 or not files:
            other = [f.name for f in tmp.iterdir()]
            why = _last_error(r.stderr) if r.returncode else (f'字幕格式不认识：{other}' if other else '没下到字幕文件')
            return {'ok': False, 'message': f'有字幕（{key}）但没取到：{why}'}
        srt, txt, n = convert_subtitle_file(files[0], stem)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    label = '人工字幕' if kind == 'manual' else '自动字幕（机器生成，人名数字要核对）'
    log(f'字幕：{label}，语言 {key}，{n} 条 → {srt.name}、{txt.name}')
    return {'ok': True, 'lang': key, 'kind': kind, 'srt': str(srt), 'txt': str(txt), 'count': n}


def _last_error(text):
    lines = [l for l in (text or '').splitlines() if l.strip()]
    errs = [l for l in lines if 'ERROR' in l]
    return (errs or lines or [''])[-1][:300]


# ---------- 下载：抖音 ----------
def download_douyin(urls, out_dir, height, wait, window, ytdlp, log=print):
    node = _node()
    if not node:
        return [{'ok': False, 'url': u, 'kind': 'no_node', 'message': MESSAGES['no_node']} for u in urls]
    if not _playwright_ok():
        return [{'ok': False, 'url': u, 'kind': 'no_playwright', 'message': MESSAGES['no_playwright']} for u in urls]
    cookie_dir = Path(tempfile.mkdtemp(prefix='kv-dy-')) if ytdlp else None
    cookie_file = cookie_dir / 'cookies.txt' if cookie_dir else None
    try:
        cmd = [node, str(DOUYIN_JS), *urls, '--out', str(out_dir), '--json', '--wait', str(wait)]
        cmd += ['--quality', str(height or 4320)]   # best = 不限（按 8K 封顶）
        if not window:
            cmd += ['--no-window']
        if cookie_file:
            cmd += ['--cookies-out', str(cookie_file)]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')  # 提示和进度直接给用户看
        results = parse_douyin_result(p.stdout, urls)
        for r in results:
            r['platform'] = 'douyin'
            if r.get('ok') or r.get('kind') != 'page_changed' or not ytdlp:
                continue
            vid = r.get('id') or _douyin_id(r.get('url', ''))
            if not vid:
                continue
            log('抖音页面方式没拿到视频地址，改用 yt-dlp 兜底（用独立配置目录里的 Cookie，不读你日常浏览器）……')
            alt = download_ytdlp(f'https://www.douyin.com/video/{vid}', 'douyin', out_dir, height, False, 'zh', ytdlp,
                                 cookies=cookie_file if cookie_file and cookie_file.exists() else None, log=log)
            if alt.get('ok'):
                r.clear()
                r.update(alt)
            else:
                r['message'] += f'；yt-dlp 兜底也失败：{alt.get("message")}'
        return results
    finally:
        if cookie_dir:
            shutil.rmtree(cookie_dir, ignore_errors=True)


def _playwright_ok():
    return (HERE / 'node_modules' / 'playwright-core').exists()


def _douyin_id(url):
    m = re.search(r'/(?:video|note)/(\d{8,})', url or '') or re.search(r'[?&](?:modal_id|vid)=(\d{8,})', url or '')
    return m.group(1) if m else ''


def parse_douyin_result(stdout, urls):
    for line in reversed((stdout or '').splitlines()):
        if line.startswith('KV_RESULT '):
            try:
                data = json.loads(line[len('KV_RESULT '):])
                if isinstance(data, list):
                    return data
            except ValueError:
                break
    return [{'ok': False, 'url': u, 'kind': 'unknown', 'message': '抖音下载脚本没有正常返回结果，看上面的输出。'} for u in urls]


# ---------- 下载后 ----------
def search_douyin(keyword, limit, wait, window, log=print):
    """抖音关键词搜索：先无头；遇到验证且允许开窗口时，开独立窗口等用户处理。返回 (作品列表, 退出码)。"""
    node = _node()
    if not node:
        log(MESSAGES['no_node'])
        return [], 4
    tmp = Path(tempfile.mkdtemp(prefix='kv-dysearch-'))
    out = tmp / 'search.json'
    try:
        # 实测：抖音搜索页在无头模式下取不到作品列表，有窗口才行；所以默认开独立窗口（十几秒就自动关），
        # 遇到验证时窗口里自己过一次，之后登录状态会保留。--no-window 才走无头（多半搜不到）。
        for headed in ([True] if window else [False]):
            cmd = [node, str(DOUYIN_SEARCH_JS), keyword, '--limit', str(limit), '--out', str(out)]
            if headed:
                cmd += ['--headed', '--wait-login', str(wait)]
                log('开一个独立浏览器窗口搜索（不是你日常的 Chrome）；如果出现验证，请在窗口里自己过一下……')
            r = subprocess.run(cmd, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
            if r.returncode == 0 and out.is_file():
                return json.loads(out.read_text(encoding='utf-8')), 0
            if r.returncode != 2:
                log((r.stderr or '').strip().splitlines()[-1] if r.stderr else '搜索失败')
                return [], 1
        log('搜索被验证或登录墙拦住了，已停止（不会尝试破解）。可以重试，让它开窗口：去掉 --no-window。')
        return [], 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


LOW_RES_WIDTH = 800   # 宽小于这个的图，铺满竖屏（1080 宽）会明显发糊


def low_res_hint(width):
    return '偏糊，铺满竖屏会糊' if width and width < LOW_RES_WIDTH else ''


def to_jpg(src, log=print):
    """把 webp/png 等转成同名 .jpg，成功后删掉原文件。返回新路径；没有 ffmpeg 或转失败就返回原路径。"""
    src = Path(src)
    if src.suffix.lower() in ('.jpg', '.jpeg'):
        return src
    ffmpeg = cfg('ffmpeg')
    dst = src.with_suffix('.jpg')
    if not ffmpeg:
        log(f'  没找到 ffmpeg，{src.name} 没法转成 jpg（保留原格式）。装 ffmpeg 后重跑一次会补转。')
        return src
    r = run([ffmpeg, '-v', 'error', '-y', '-i', str(src), '-q:v', '2', str(dst)])
    if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        dst.unlink(missing_ok=True)
        log(f'  {src.name} 转 jpg 失败：{_last_error(r.stderr)}（保留原格式）')
        return src
    src.unlink(missing_ok=True)
    return dst


def finish_note(r, log=print):
    """图文作品下完后的收尾：webp 转 jpg、读每张的真实分辨率、核对张数。就地更新结果字典，返回它。"""
    try:
        import probe
    except ImportError:   # 不会发生，防御
        probe = None
    items = []
    for im in sorted(r.get('images') or [], key=lambda x: x.get('index', 0)):
        f = to_jpg(im['file'], log)
        w, h = im.get('width') or 0, im.get('height') or 0
        if probe:
            try:
                got = probe.probe_image(f)
                w, h = got['width'] or w, got['height'] or h
            except Exception:  # noqa: BLE001  读不出就用页面给的宽高
                pass
        items.append({**im, 'file': str(f), 'width': w, 'height': h})
    r['images'] = items
    expected = r.get('expected') or len(items)
    r['count'] = len(items)
    if len(items) < expected and not r.get('incomplete'):
        r['incomplete'] = True
        r.setdefault('warnings', []).append(f'可能不全：作品共 {expected} 张，只有 {len(items)} 张')
    return r


def print_note(r, log=print):
    log(f'OK  图文 {r["dir"]}（{r["count"]}/{r.get("expected") or r["count"]} 张）')
    for im in r['images']:
        hint = low_res_hint(im['width'])
        log(f'  {Path(im["file"]).name}  {im["width"]}x{im["height"]}' + (f'  ⚠ {hint}' if hint else ''))
    low = sum(1 for im in r['images'] if low_res_hint(im['width']))
    if low:
        log(f'  体检：{low} 张宽度不到 {LOW_RES_WIDTH}，偏糊；抖音页面只给到这个清晰度，没有原图。'
            '要铺满竖屏的话，换大图，或只当小配图、做背景虚化衬底。')
    if r.get('caption'):
        log(f'  文案：{r["caption"]}（标题/正文、标签、作者、发布时间、作品 id、链接）')
    for w in r.get('warnings') or []:
        log(f'  ⚠ {w}')


def probe_summary(file, log=print):
    """跑 probe.py 的体检，打印一行摘要和黑边处理办法；读不了就提示手动跑。"""
    try:
        import probe
        info = probe.probe_video(Path(file))
    except Exception as e:  # noqa: BLE001  体检失败不影响下载结果
        log(f'  体检没跑成（{e}），手动跑：python3 tools/media/probe.py "{file}"')
        return None
    if info.get('error'):
        log(f'  体检：{info["error"]}')
        return info
    bars = probe.bars_hint(info) or '无黑边'
    log(f'  体检：{info["width"]}x{info["height"]}，{info["duration"]} 秒，{info["fps"]} fps，'
        f'{"有音轨" if info["audio"] else "没有音轨"}，{bars}')
    for s in probe.suggestion(info):
        log('    ' + s)
    return info


def default_out():
    return Path(cfg('tmp_root') or (ROOT / '临时')) / '下载'


def reset_profile(log=print):
    prof = DOUYIN_PROFILE.resolve()
    if not str(prof).startswith(str((ROOT / 'local').resolve())):
        log('配置目录不在 local/ 下，不删。')
        return 1
    if not prof.exists():
        log(f'没有抖音独立配置目录（{prof}），不用清理。')
        return 0
    if any((prof / n).exists() or (prof / n).is_symlink() for n in ('SingletonLock', 'lockfile')):  # macOS/Linux、Windows 的占用标记
        log('独立浏览器好像还开着（或上次没正常关）。先关掉那个独立窗口再删。')
        return 1
    shutil.rmtree(prof, ignore_errors=True)
    log(f'已删除 {prof}。下次下载抖音会重新过一次验证。')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description='视频下载统一入口（抖音 / B站 / YouTube / 小红书 / 其他 yt-dlp 支持的网站）')
    ap.add_argument('inputs', nargs='*', help='链接或分享文本，可多个')
    ap.add_argument('--out', help='输出目录（默认 <tmp_root>/下载）')
    ap.add_argument('--subs', action='store_true', help='取平台字幕，转成 .srt 和 .txt')
    ap.add_argument('--sub-lang', default='zh', help='想要的字幕语言，默认 zh')
    ap.add_argument('--quality', default='1080p', help='最高清晰度：1080p（默认）、720p、best')
    ap.add_argument('--cookies', help='Cookie 文件（Netscape cookies.txt）。只有用户自己导出并明确同意时才用')
    ap.add_argument('--wait', type=int, default=180, help='抖音遇到验证时开独立窗口等你处理的秒数，默认 180')
    ap.add_argument('--no-window', action='store_true', help='抖音遇到验证不开窗口，直接停下报原因')
    ap.add_argument('--search', metavar='关键词', help='抖音关键词搜索（和下载共用同一个独立登录目录）；只列结果，不下载')
    ap.add_argument('--limit', type=int, default=10, help='搜索结果条数，默认 10')
    ap.add_argument('--top', type=int, default=0, help='搜索后直接下载点赞最高的前 N 条')
    ap.add_argument('--no-probe', action='store_true', help='下载后不体检')
    ap.add_argument('--douyin-setup', action='store_true', help='抖音首次准备：开独立窗口，自己过一次验证后关掉')
    ap.add_argument('--douyin-reset', action='store_true', help='删除抖音独立浏览器配置目录')
    ns = ap.parse_args(argv)

    if ns.douyin_reset:
        return reset_profile()
    if ns.douyin_setup:
        node = _node()
        if not node:
            print(MESSAGES['no_node'])
            return 4
        return subprocess.run([node, str(DOUYIN_JS), '--setup']).returncode

    if ns.search:
        items, code = search_douyin(ns.search, max(ns.limit, ns.top, 1), ns.wait, not ns.no_window)
        if code:
            return code
        print('\n点赞\t时长\t发布\t创作者\t标题\t链接')
        for it in items[:max(ns.limit, ns.top)]:
            print('\t'.join(str(x) for x in [it.get('likesText') or it.get('likes'), it.get('duration'), it.get('published'),
                                          it.get('author'), (it.get('title') or '')[:30], it.get('url')]))
        if not ns.top:
            print('\n只列了结果。要下载：把链接给 download.py，或加 --top N 直接下前 N 条。')
            return 0
        ns.inputs = [it['url'] for it in items[:ns.top] if it.get('url')]

    text = ' '.join(ns.inputs)
    urls = extract_urls(text)
    if not urls:
        ap.print_usage()
        print(MESSAGES['bad_input'])
        return 1
    height = parse_quality(ns.quality)
    out = Path(ns.out).expanduser() if ns.out else default_out()
    out.mkdir(parents=True, exist_ok=True)
    cookies = Path(ns.cookies).expanduser() if ns.cookies else None
    if cookies and not cookies.is_file():
        print(f'Cookie 文件不存在：{cookies}')
        return 1

    results, dy, others = [], [], []
    for u in urls:
        why = refuse_reason(u)
        if why:
            results.append({'ok': False, 'url': u, 'kind': 'refused', 'message': f'{why}。' + MESSAGES['refused']})
        elif platform_of(u) == 'douyin':
            dy.append(u)
        else:
            others.append(u)

    ytdlp = find_ytdlp()
    print(f'输出目录：{out}')
    if dy:
        results += download_douyin(dy, out, height, ns.wait, not ns.no_window, ytdlp)
        if ns.subs:
            print('抖音没有可取的平台字幕；要文字就转写（docs/接入指引.md 第三节）。')
    if others and not ytdlp:
        print(install_hint())
        results += [{'ok': False, 'url': u, 'kind': 'no_ytdlp', 'message': MESSAGES['no_ytdlp']} for u in others]
        others = []
    if others and not cfg('ffmpeg'):
        print('提醒：' + MESSAGES['ffmpeg'] + '（只有单一文件的视频还能下）')
    for u in others:
        r = download_ytdlp(u, platform_of(u), out, height, ns.subs, ns.sub_lang, ytdlp, cookies)
        r.setdefault('url', u)
        results.append(r)

    print('\n== 结果 ==')
    for r in results:
        if r.get('ok') and r.get('type') == 'note':
            finish_note(r)
            print_note(r)
        elif r.get('ok'):
            print(f'OK  {r["file"]}')
            if not ns.no_probe:
                probe_summary(r['file'])
            s = r.get('subs')
            if s and not s.get('ok'):
                print('  字幕：' + s['message'])
        else:
            extra = f'（{r["detail"]}）' if r.get('detail') else ''
            print(f'失败  {r.get("input") or r.get("url")}\n  {r.get("message")}{extra}')
    if any(r.get('ok') and r.get('type') != 'note' for r in results):
        print('\n提醒：文件名和标题不可信，入选前按阶段 2 抽帧看画面：'
              'python3 tools/media/frames.py <视频> <视频>.jpg（看接触表，少看全尺寸图）。')
    notes = [r for r in results if r.get('ok') and r.get('type') == 'note']
    if notes:
        print('\n提醒：图文的标题和文案不一定和图对得上，入选前要看图：'
              f'python3 tools/media/frames.py "{notes[0]["dir"]}" <接触表>.jpg（整组图拼成一张接触表，少看全尺寸图），或直接看图。')
    if all(r.get('ok') for r in results):
        return 1 if any(r.get('incomplete') for r in results) else 0
    kinds = {r.get('kind') for r in results if not r.get('ok')}
    if kinds & USER_ACTION:
        return 2
    if kinds <= NOT_AVAILABLE:
        return 3
    if kinds & {'no_ytdlp', 'no_node', 'no_playwright', 'no_browser', 'ffmpeg', 'js_runtime'}:
        return 4
    return 1


if __name__ == '__main__':
    sys.exit(main())
