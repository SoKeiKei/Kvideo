"""tools/media/download.py 和抖音下载纯逻辑（douyin_core.mjs）的测试。只用标准库，全部离线：
网络和子进程都 mock 掉；抖音部分用 node 跑纯函数（没有 node 时跳过）。

    python3 -m unittest discover tests
"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

MEDIA = Path(__file__).resolve().parents[1] / 'tools' / 'media'
sys.path.insert(0, str(MEDIA))
import download as dl  # noqa: E402

SHARE = '7.43 复制打开抖音，看看【某某的作品】今天吃什么 # 美食 https://v.douyin.com/iAbC12x/ 复制此链接，打开Dou音搜索，直接观看视频！'

# 两边（Python / JS）文件名规则用同一组例子
NAME_CASES = [
    (('今天去 广州#美食 #探店 <测试>:"/x?', 'douyin', '7300000000000000001'), '今天去_广州_美食_探店_测试_x-douyin-7300000000000000001.mp4'),
    (('CON', 'bilibili', 'BV1xx'), '_CON-bilibili-BV1xx.mp4'),
    (('', 'youtube', 'abc_-1'), 'video-youtube-abc_-1.mp4'),
    (('  ...标题末尾有点...  ', 'youtube', 'id/../x'), '标题末尾有点-youtube-idx.mp4'),
    (('a' * 100, 'other', '1'), 'a' * 40 + '-other-1.mp4'),
]
# 图文作品的文件夹名：ext 传空串，不带扩展名（Python / JS 两边一致）
DIR_CASES = [
    (('回顾90年代 #小城机场 #追飞机的人', 'douyin', '7290508449677380920'), '回顾90年代_小城机场_追飞机的人-douyin-7290508449677380920'),
    (('', 'douyin', '123'), 'video-douyin-123'),
]
EMOJI_TITLE = '好吃' + chr(0x1F389) + chr(0x200D) + '到哭' + chr(0xFE0F)

VTT_YT_AUTO = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.000 align:start position:0%
hello<00:00:00.500><c> world</c>

00:00:02.000 --> 00:00:02.010 align:start position:0%
hello world

00:00:02.010 --> 00:00:04.000 align:start position:0%
hello world
this<00:00:02.500><c> is</c><00:00:03.000><c> new</c>

00:00:04.000 --> 00:00:06.000
this is new
last &amp; final
"""

SRT = """1
00:00:01,000 --> 00:00:02,500
第一句

2
00:00:03,000 --> 00:00:04,200
<i>第二句</i>
第二行
"""


def quiet(fn, *a, **kw):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        r = fn(*a, **kw)
    return r, out.getvalue()


class UrlTest(unittest.TestCase):
    def test_share_text(self):
        self.assertEqual(dl.extract_urls(SHARE), ['https://v.douyin.com/iAbC12x/'])

    def test_trailing_chinese_and_punct(self):
        self.assertEqual(dl.extract_urls('看这个https://www.bilibili.com/video/BV1GJ411x7h7?p=1&t=3）很好'),
                         ['https://www.bilibili.com/video/BV1GJ411x7h7?p=1&t=3'])
        self.assertEqual(dl.extract_urls('(https://youtu.be/abc).'), ['https://youtu.be/abc'])

    def test_multiple_and_dedupe(self):
        t = 'https://youtu.be/a https://youtu.be/b https://youtu.be/a'
        self.assertEqual(dl.extract_urls(t), ['https://youtu.be/a', 'https://youtu.be/b'])

    def test_no_url(self):
        self.assertEqual(dl.extract_urls('没有链接'), [])

    def test_platform(self):
        cases = {
            'https://v.douyin.com/iAbC/': 'douyin', 'https://www.douyin.com/video/7300000000000000001': 'douyin',
            'https://www.iesdouyin.com/share/video/1/': 'douyin', 'https://b23.tv/xyz': 'bilibili',
            'https://www.bilibili.com/video/BV1xx': 'bilibili', 'https://m.bilibili.com/video/BV1xx': 'bilibili',
            'https://youtu.be/abc': 'youtube', 'https://m.youtube.com/watch?v=abc': 'youtube',
            'https://www.xiaohongshu.com/explore/abc': 'xiaohongshu', 'http://xhslink.com/a/b': 'xiaohongshu',
            'https://vimeo.com/1': 'other', 'https://notdouyin.com/video/1': 'other',
        }
        for url, want in cases.items():
            self.assertEqual(dl.platform_of(url), want, url)

    def test_refuse_account_and_lists(self):
        for url in ('https://space.bilibili.com/123', 'https://www.youtube.com/@someone', 'https://www.youtube.com/@x/videos',
                    'https://www.youtube.com/playlist?list=PL1', 'https://www.youtube.com/channel/UC1',
                    'https://www.douyin.com/user/MS4w', 'https://www.xiaohongshu.com/user/profile/abc'):
            self.assertTrue(dl.refuse_reason(url), url)
        for url in ('https://www.youtube.com/watch?v=a&list=PL1', 'https://www.youtube.com/@x/shorts/abc',
                    'https://www.bilibili.com/video/BV1xx', 'https://www.douyin.com/user/MS4w?modal_id=7300000000000000001'):
            self.assertEqual(dl.refuse_reason(url), '', url)


class NameTest(unittest.TestCase):
    def test_cases(self):
        for args, want in NAME_CASES:
            self.assertEqual(dl.safe_filename(*args), want, args)

    def test_emoji_and_zero_width(self):
        self.assertEqual(dl.safe_filename(EMOJI_TITLE, 'douyin', '1'), '好吃到哭-douyin-1.mp4')

    def test_windows_safe(self):
        name = dl.safe_filename('a<b>c:d"e/f\\g|h?i*j\tk\x01', 'x', '1')
        self.assertFalse(set('<>:"/\\|?*\t\x01') & set(name))

    def test_quality(self):
        self.assertEqual(dl.parse_quality('1080p'), 1080)
        self.assertEqual(dl.parse_quality('720'), 720)
        self.assertIsNone(dl.parse_quality('best'))
        with self.assertRaises(SystemExit):
            dl.parse_quality('超清')


class NoteNameTest(unittest.TestCase):
    def test_dir_names(self):
        for args, want in DIR_CASES:
            self.assertEqual(dl.safe_filename(*args, ext=''), want)

    def test_video_names_unchanged(self):
        self.assertEqual(dl.safe_filename('a', 'douyin', '1'), 'a-douyin-1.mp4')


class NoteFinishTest(unittest.TestCase):
    """图文作品下完后的收尾：低分辨率提示、webp 转 jpg、张数核对。ffmpeg / ffprobe 全部 mock，不需要真实工具。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-note-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_low_res_hint(self):
        self.assertIn('偏糊', dl.low_res_hint(799))
        self.assertEqual(dl.low_res_hint(800), '')
        self.assertEqual(dl.low_res_hint(1920), '')
        self.assertEqual(dl.low_res_hint(0), '')   # 宽度未知不乱报

    def test_to_jpg_keeps_jpg_without_ffmpeg(self):
        f = self.tmp / '01.jpg'
        f.write_bytes(b'x')
        with mock.patch.object(dl, 'cfg', return_value=None):
            self.assertEqual(dl.to_jpg(f), f)

    def test_to_jpg_converts_webp_and_removes_original(self):
        src = self.tmp / '01.webp'
        src.write_bytes(b'webp')

        def fake_run(cmd, **kw):
            Path(cmd[-1]).write_bytes(b'jpg')
            return subprocess.CompletedProcess(cmd, 0, '', '')

        with mock.patch.object(dl, 'cfg', return_value='ffmpeg'), mock.patch.object(dl, 'run', side_effect=fake_run) as run:
            got = dl.to_jpg(src)
        self.assertEqual(got, self.tmp / '01.jpg')
        self.assertFalse(src.exists())
        self.assertIn('-q:v', run.call_args[0][0])

    def test_to_jpg_failure_keeps_original(self):
        src = self.tmp / '02.webp'
        src.write_bytes(b'webp')
        with mock.patch.object(dl, 'cfg', return_value='ffmpeg'), \
                mock.patch.object(dl, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'ERROR: bad')):
            got, out = quiet(dl.to_jpg, src)
        self.assertEqual(got, src)
        self.assertTrue(src.exists())
        self.assertIn('转 jpg 失败', out)

    def test_to_jpg_no_ffmpeg_keeps_webp_and_says_so(self):
        src = self.tmp / '03.webp'
        src.write_bytes(b'webp')
        with mock.patch.object(dl, 'cfg', return_value=None):
            got, out = quiet(dl.to_jpg, src)
        self.assertEqual(got, src)
        self.assertIn('ffmpeg', out)

    def test_finish_note_flags_incomplete_and_uses_real_size(self):
        a, b = self.tmp / '01.jpg', self.tmp / '02.jpg'
        a.write_bytes(b'x'); b.write_bytes(b'x')
        r = {'ok': True, 'type': 'note', 'dir': str(self.tmp), 'expected': 3,
             'images': [{'index': 2, 'file': str(b), 'width': 10, 'height': 10}, {'index': 1, 'file': str(a), 'width': 540, 'height': 360}]}
        import probe
        with mock.patch.object(probe, 'probe_image', return_value={'width': 1080, 'height': 720}):
            dl.finish_note(r)
        self.assertEqual([i['index'] for i in r['images']], [1, 2])   # 按序号排好
        self.assertEqual(r['images'][0]['width'], 1080)               # 以实际读到的尺寸为准
        self.assertEqual(r['count'], 2)
        self.assertTrue(r['incomplete'])
        self.assertTrue(any('可能不全' in w and '3' in w for w in r['warnings']))

    def test_finish_note_probe_failure_falls_back_to_page_size(self):
        a = self.tmp / '01.jpg'
        a.write_bytes(b'x')
        r = {'ok': True, 'type': 'note', 'dir': str(self.tmp), 'expected': 1, 'images': [{'index': 1, 'file': str(a), 'width': 540, 'height': 360}]}
        import probe
        with mock.patch.object(probe, 'probe_image', side_effect=ValueError('no')):
            dl.finish_note(r)
        self.assertEqual(r['images'][0]['width'], 540)
        self.assertFalse(r.get('incomplete'))

    def test_print_note_lists_every_image_and_low_res(self):
        r = {'dir': '/x/y', 'count': 2, 'expected': 2, 'caption': '/x/y/文案.txt', 'warnings': ['警告一'],
             'images': [{'file': '/x/y/01.jpg', 'width': 540, 'height': 360}, {'file': '/x/y/02.jpg', 'width': 1920, 'height': 1280}]}
        out = []
        dl.print_note(r, log=out.append)
        text = '\n'.join(out)
        self.assertIn('2/2 张', text)
        self.assertIn('01.jpg  540x360  ⚠ 偏糊，铺满竖屏会糊', text)
        self.assertIn('02.jpg  1920x1280', text)
        self.assertNotIn('02.jpg  1920x1280  ⚠', text)
        self.assertIn('1 张宽度不到 800', text)
        self.assertIn('文案.txt', text)
        self.assertIn('警告一', text)


class ErrorTest(unittest.TestCase):
    def test_classify(self):
        cases = {
            "ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies-from-browser": 'need_verify',
            'ERROR: [Douyin] 1: Fresh cookies (not necessarily logged in) are needed': 'need_verify',
            'ERROR: [youtube] x: Sign in to confirm your age. This video may be inappropriate': 'need_login',
            'ERROR: [youtube] x: Join this channel to get access to members-only content': 'paid',
            'ERROR: [BiliBili] x: 该视频为大会员专享': 'paid',
            'ERROR: [youtube] x: Private video. Sign in if you\'ve been granted access': 'deleted',
            'ERROR: [youtube] x: Video unavailable. This video has been removed by the uploader': 'deleted',
            'ERROR: [BiliBili] x: HTTP Error 412: Precondition Failed': 'blocked',
            'ERROR: Unsupported URL: https://example.com/': 'unsupported',
            'ERROR: [generic] Unable to download webpage: <urlopen error [Errno 8] nodename nor servname provided>': 'network',
            'ERROR: Requested format is not available. Use --list-formats': 'format',
            'ERROR: [youtube] x: n challenge solving failed: no JavaScript runtime': 'js_runtime',
            'ERROR: something new happened': 'unknown',
        }
        for text, want in cases.items():
            self.assertEqual(dl.classify_error('WARNING: whatever login\n' + text), want, text)

    def test_every_kind_has_message(self):
        for kind, _ in dl._RULES:
            self.assertIn(kind, dl.MESSAGES)


class SubtitleTest(unittest.TestCase):
    def test_vtt_rolling_dedupe(self):
        cues = dl.parse_subtitle(VTT_YT_AUTO)
        self.assertEqual([c[2] for c in cues], ['hello world', 'this is new', 'last & final'])
        self.assertAlmostEqual(cues[1][0], 2.01)

    def test_srt_roundtrip(self):
        cues = dl.parse_subtitle(SRT)
        self.assertEqual(cues, [(1.0, 2.5, '第一句'), (3.0, 4.2, '第二句 第二行')])
        srt = dl.to_srt(cues)
        self.assertIn('00:00:03,000 --> 00:00:04,200\n第二句 第二行', srt)
        self.assertEqual(dl.parse_subtitle(srt), cues)
        self.assertEqual(dl.to_txt(cues), '第一句\n第二句 第二行\n')

    def test_long_timestamp_and_crlf(self):
        cues = dl.parse_subtitle('WEBVTT\r\n\r\n01:02:03.5 --> 01:02:04.250\r\nx\r\n')
        self.assertEqual(cues, [(3723.5, 3724.25, 'x')])
        self.assertEqual(dl.to_srt(cues).splitlines()[1], '01:02:03,500 --> 01:02:04,250')

    def test_convert_file(self):
        tmp = Path(tempfile.mkdtemp(prefix='kv-subs-test-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        raw = tmp / 's.en.vtt'
        raw.write_text(VTT_YT_AUTO, 'utf-8')
        srt, txt, n = dl.convert_subtitle_file(raw, tmp / 'video-youtube-1')
        self.assertEqual(n, 3)
        self.assertFalse(raw.exists())
        self.assertTrue(srt.read_text('utf-8').startswith('1\n00:00:00,000 --> 00:00:02,000\nhello world'))
        self.assertEqual(txt.read_text('utf-8').splitlines()[0], 'hello world')

    def test_pick_manual_first(self):
        info = {'subtitles': {'danmaku': [{}], 'en': [{}], 'zh-Hans': [{}]}, 'automatic_captions': {'zh-Hans': [{}], 'en-orig': [{}]}}
        self.assertEqual(dl.pick_subtitle(info), ('zh-Hans', 'manual'))
        info['subtitles'].pop('zh-Hans')
        self.assertEqual(dl.pick_subtitle(info), ('en', 'manual'))

    def test_pick_auto(self):
        self.assertEqual(dl.pick_subtitle({'automatic_captions': {'zh-Hans': [{}], 'en-orig': [{}], 'en': [{}]}}), ('en-orig', 'auto'))
        self.assertEqual(dl.pick_subtitle({'subtitles': {'ai-zh': [{}]}}), ('ai-zh', 'auto'))
        self.assertIsNone(dl.pick_subtitle({'subtitles': {'danmaku': [{}]}, 'automatic_captions': {}}))
        self.assertIsNone(dl.pick_subtitle({}))


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-dl-test-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_no_ytdlp_hint(self):
        with mock.patch.object(dl, 'find_ytdlp', return_value=None), mock.patch.object(subprocess, 'run') as sp:
            code, out = quiet(dl.main, ['https://www.bilibili.com/video/BV1xx', '--out', str(self.tmp)])
        sp.assert_not_called()
        self.assertEqual(code, 4)
        self.assertIn('没找到 yt-dlp', out)
        self.assertIn('不会自动安装', out)

    def test_find_ytdlp_none(self):
        with mock.patch.object(dl, 'cfg', return_value=None), mock.patch.object(dl.shutil, 'which', return_value=None), \
                mock.patch('importlib.util.find_spec', return_value=None):
            self.assertIsNone(dl.find_ytdlp())

    def test_bad_input(self):
        code, out = quiet(dl.main, ['随便一段话', '--out', str(self.tmp)])
        self.assertEqual(code, 1)
        self.assertIn('没认出链接', out)

    def test_refused_never_calls_tools(self):
        with mock.patch.object(subprocess, 'run') as sp:
            code, out = quiet(dl.main, ['https://space.bilibili.com/1', '--out', str(self.tmp)])
        sp.assert_not_called()
        self.assertEqual(code, 3)

    def test_ytdlp_flow_mocked(self):
        info = {'id': 'BV1xx', 'title': '测试 视频', 'extractor_key': 'BiliBili', 'subtitles': {'zh-CN': [{}]}}
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            if '-J' in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps(info), '')
            if '--skip-download' in cmd:
                out = Path(cmd[cmd.index('-o') + 1]).parent
                (out / 's.zh-CN.srt').write_text(SRT, 'utf-8')
                return subprocess.CompletedProcess(cmd, 0, '', '')
            target = Path(cmd[cmd.index('-o') + 1].replace('.%(ext)s', '.mp4'))
            target.write_bytes(b'x' * 100)
            return subprocess.CompletedProcess(cmd, 0, str(target) + '\n', '')

        with mock.patch.object(dl, 'find_ytdlp', return_value=['yt-dlp']), mock.patch.object(dl.subprocess, 'run', side_effect=fake_run):
            code, out = quiet(dl.main, ['https://www.bilibili.com/video/BV1xx', '--out', str(self.tmp), '--subs', '--no-probe'])
        self.assertEqual(code, 0, out)
        stem = self.tmp / '测试_视频-bilibili-BV1xx'
        self.assertTrue(stem.with_suffix('.mp4').exists())
        self.assertEqual(stem.with_suffix('.txt').read_text('utf-8'), '第一句\n第二句 第二行\n')
        self.assertIn('人工字幕', out)
        self.assertIn('frames.py', out)
        self.assertTrue(all('--no-playlist' in c for c in calls))
        self.assertFalse(any('--cookies-from-browser' in c for c in calls))
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.is_dir()], [])   # 字幕临时目录已删

    def test_ytdlp_error_classified(self):
        err = 'ERROR: [youtube] x: Sign in to confirm you’re not a bot.'
        with mock.patch.object(dl, 'find_ytdlp', return_value=['yt-dlp']), \
                mock.patch.object(dl.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', err)):
            code, out = quiet(dl.main, ['https://youtu.be/abc', '--out', str(self.tmp)])
        self.assertEqual(code, 2)
        self.assertIn('人机验证', out)

    def test_douyin_dispatch_and_fallback(self):
        """抖音走 node 脚本；页面方式失败（page_changed）时用独立目录导出的 Cookie 让 yt-dlp 兜底，Cookie 文件用完即删。"""
        seen = {}

        def fake_run(cmd, **kw):
            if str(cmd[1]).endswith('douyin_download.mjs'):
                seen['node'] = cmd
                cf = Path(cmd[cmd.index('--cookies-out') + 1])
                cf.write_text('# Netscape HTTP Cookie File\n', 'utf-8')
                seen['cookie'] = cf
                res = [{'ok': False, 'input': SHARE, 'url': 'https://www.douyin.com/video/7300000000000000001', 'kind': 'page_changed', 'message': 'x'}]
                return subprocess.CompletedProcess(cmd, 1, 'KV_RESULT ' + json.dumps(res) + '\n', '')
            seen.setdefault('ytdlp', []).append(cmd)
            if '-J' in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({'id': '7300000000000000001', 'title': '吃饭'}), '')
            target = Path(cmd[cmd.index('-o') + 1].replace('.%(ext)s', '.mp4'))
            target.write_bytes(b'x')
            return subprocess.CompletedProcess(cmd, 0, str(target) + '\n', '')

        with mock.patch.object(dl, 'find_ytdlp', return_value=['yt-dlp']), mock.patch.object(dl, '_node', return_value='node'), mock.patch.object(dl, '_playwright_ok', return_value=True), \
                mock.patch.object(dl.subprocess, 'run', side_effect=fake_run):
            code, out = quiet(dl.main, [SHARE, '--out', str(self.tmp), '--no-probe', '--no-window'])
        self.assertEqual(code, 0, out)
        self.assertIn('https://v.douyin.com/iAbC12x/', seen['node'])
        self.assertIn('--no-window', seen['node'])
        y = seen['ytdlp'][0]
        self.assertEqual(y[y.index('--cookies') + 1], str(seen['cookie']))
        self.assertIn('https://www.douyin.com/video/7300000000000000001', y)
        self.assertFalse(seen['cookie'].exists())
        self.assertTrue((self.tmp / '吃饭-douyin-7300000000000000001.mp4').exists())

    def _note_result(self, count, expected, wide=1920):
        d = self.tmp / '标题-douyin-7300000000000000009'
        d.mkdir()
        images = []
        for i in range(1, count + 1):
            f = d / f'{i:02d}.jpg'
            f.write_bytes(b'x')
            images.append({'index': i, 'file': str(f), 'width': wide, 'height': 1280})
        (d / '文案.txt').write_text('文案', 'utf-8')
        return [{'ok': True, 'type': 'note', 'input': SHARE, 'url': 'https://www.douyin.com/note/7300000000000000009', 'id': '7300000000000000009',
                 'dir': str(d), 'expected': expected, 'images': images, 'caption': str(d / '文案.txt'), 'incomplete': count < expected,
                 'warnings': ['可能不全：作品共 %d 张，只下到 %d 张' % (expected, count)] if count < expected else []}]

    def _run_note(self, res):
        import probe
        with mock.patch.object(dl, 'find_ytdlp', return_value=None), mock.patch.object(dl, '_node', return_value='node'), mock.patch.object(dl, '_playwright_ok', return_value=True), \
                mock.patch.object(probe, 'probe_image', side_effect=ValueError('不读')), \
                mock.patch.object(dl.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'KV_RESULT ' + json.dumps(res), '')):
            return quiet(dl.main, [SHARE, '--out', str(self.tmp)])

    def test_douyin_note_flow(self):
        """图文：不当失败；列张数和每张分辨率；提醒看图而不是抽帧；全齐退出码 0。"""
        code, out = self._run_note(self._note_result(3, 3, wide=540))
        self.assertEqual(code, 0, out)
        self.assertIn('图文', out)
        self.assertIn('3/3 张', out)
        self.assertIn('01.jpg  540x1280', out)
        self.assertIn('偏糊', out)
        self.assertIn('图文的标题和文案不一定和图对得上', out)
        self.assertNotIn('<视频>', out)   # 只有图文时不给视频抽帧的提醒

    def test_douyin_note_incomplete_exit_code(self):
        code, out = self._run_note(self._note_result(2, 5))
        self.assertEqual(code, 1)
        self.assertIn('可能不全', out)
        self.assertIn('2/5 张', out)

    def test_douyin_note_no_images_is_error(self):
        res = [{'ok': False, 'input': SHARE, 'kind': 'note_no_images', 'message': dl.MESSAGES['note_no_images']}]
        with mock.patch.object(dl, 'find_ytdlp', return_value=None), mock.patch.object(dl, '_node', return_value='node'), mock.patch.object(dl, '_playwright_ok', return_value=True), \
                mock.patch.object(dl.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, 'KV_RESULT ' + json.dumps(res), '')):
            code, out = quiet(dl.main, [SHARE, '--out', str(self.tmp)])
        self.assertEqual(code, 1)
        self.assertIn('没取到图片地址', out)

    def test_douyin_user_action_exit_code(self):
        res = [{'ok': False, 'input': SHARE, 'kind': 'need_verify', 'message': '要验证'}]
        with mock.patch.object(dl, 'find_ytdlp', return_value=None), mock.patch.object(dl, '_node', return_value='node'), mock.patch.object(dl, '_playwright_ok', return_value=True), \
                mock.patch.object(dl.subprocess, 'run', return_value=subprocess.CompletedProcess([], 2, 'KV_RESULT ' + json.dumps(res), '')):
            code, out = quiet(dl.main, [SHARE, '--out', str(self.tmp)])
        self.assertEqual(code, 2)

    def test_parse_douyin_result_garbage(self):
        r = dl.parse_douyin_result('乱七八糟\n', ['u'])
        self.assertEqual(r[0]['kind'], 'unknown')


@unittest.skipUnless(shutil.which('node'), '没有 node')
class DouyinCoreTest(unittest.TestCase):
    """用 node 跑 douyin_core.mjs 的纯函数（不启动浏览器、不联网）。"""

    def js(self, expr):
        code = f"import * as c from {json.dumps((MEDIA / 'douyin_core.mjs').as_uri())}; console.log(JSON.stringify({expr}));"
        r = subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_names_match_python(self):
        args = [list(a) for a, _ in NAME_CASES] + [[EMOJI_TITLE, 'douyin', '1']]
        got = self.js(f'{json.dumps(args)}.map(a => c.safeName(...a))')
        self.assertEqual(got, [dl.safe_filename(*a) for a in args])

    def test_urls_match_python(self):
        texts = [SHARE, '看这个https://www.bilibili.com/video/BV1GJ411x7h7?p=1&t=3）很好', '(https://youtu.be/abc).', '无']
        self.assertEqual(self.js(f'{json.dumps(texts)}.map(t => c.extractUrls(t))'), [dl.extract_urls(t) for t in texts])

    def test_ids(self):
        got = self.js("['https://www.douyin.com/video/7300000000000000001?x=1', 'https://www.douyin.com/user/a?modal_id=7300000000000000002',"
                      " 'https://www.iesdouyin.com/share/video/7300000000000000003/', 'https://v.douyin.com/abc/'].map(c.idFromUrl)")
        self.assertEqual(got, ['7300000000000000001', '7300000000000000002', '7300000000000000003', ''])

    def test_classify_page(self):
        play = {'video': {'play_addr': {'url_list': ['https://v/1'], 'height': 1920, 'width': 1080}}}
        cases = [
            ({'detail': play}, 'ok'),
            ({'detail': {'images': [{}], **play}}, 'note'),                       # 图集里的 video 只是放音乐用，时长 0
            ({'detail': {'images': [{}], 'video': {**play['video'], 'duration': 19782}}}, 'ok'),   # 真有时长的视频还是按视频下
            ({'detail': {'aweme_type': 68}}, 'note'),
            ({'detail': {'image_post_info': {'images': [{}]}}}, 'note'),
            ({'detail': {'status': {'is_delete': True}}}, 'deleted'),
            ({'filterMsg': '因作品权限或已被删除，无法观看'}, 'deleted'),
            ({'title': '验证码中间页'}, 'need_verify'),
            ({'captcha': True}, 'need_verify'),
            ({'text': '请完成下列验证后继续 拖动滑块'}, 'need_verify'),
            ({'text': '手机号登录 获取验证码 扫码登录'}, 'need_login'),   # 登录框里的“获取验证码”不算滑块验证
            ({'text': '你要观看的视频不存在'}, 'deleted'),
            ({'url': 'https://www.douyin.com/note/7300000000000000001'}, 'note'),
            ({'url': 'https://www.douyin.com/note/7300000000000000001', 'captcha': True}, 'need_verify'),   # 先看验证，别在验证页上去取图
            ({'url': 'https://www.douyin.com/note/7300000000000000001', 'text': '你要观看的视频不存在'}, 'deleted'),
            ({'url': 'https://www.douyin.com/note/7300000000000000001', 'filterMsg': '作品已被删除'}, 'deleted'),
            ({'streamUrl': 'https://x.douyinvod.com/a.mp4'}, 'ok'),
            ({'text': '推荐 关注 登录'}, 'pending'),
        ]
        got = self.js(f'{json.dumps([c for c, _ in cases])}.map(o => c.classifyPage(o).kind)')
        self.assertEqual(got, [w for _, w in cases])

    def test_state_machine(self):
        cases = [
            ({'kind': 'ok'}, 'download'),
            ({'kind': 'deleted'}, 'fail'),
            ({'kind': 'need_verify'}, 'open_window'),
            ({'kind': 'need_verify', 'allowWindow': False}, 'fail'),
            ({'kind': 'need_verify', 'headed': True, 'elapsedMs': 1000}, 'wait'),
            ({'kind': 'need_verify', 'headed': True, 'elapsedMs': 999999}, 'fail'),
            ({'kind': 'need_login', 'elapsedMs': 1000}, 'wait'),          # 登录框常见但不挡视频，先等
            ({'kind': 'need_login', 'elapsedMs': 30000}, 'open_window'),
            ({'kind': 'pending', 'elapsedMs': 1000}, 'wait'),
            ({'kind': 'pending', 'elapsedMs': 30000}, 'fail'),
            ({'kind': 'pending', 'headed': True, 'elapsedMs': 30000}, 'wait'),
        ]
        got = self.js(f'{json.dumps([c for c, _ in cases])}.map(o => c.decide(o).action)')
        self.assertEqual(got, [w for _, w in cases])
        self.assertEqual(self.js("c.decide({kind: 'pending', elapsedMs: 30000}).kind"), 'page_changed')

    def test_pick_play_url(self):
        detail = {'video': {'bit_rate': [
            {'play_addr': {'url_list': ['u4k'], 'height': 3840, 'width': 2160}, 'bit_rate': 9},
            {'play_addr': {'url_list': ['u1080_265'], 'height': 1920, 'width': 1080}, 'is_h265': 1, 'bit_rate': 5},
            {'play_addr': {'url_list': ['u1080_264'], 'height': 1920, 'width': 1080}, 'is_h265': 0, 'bit_rate': 4},
            {'play_addr': {'url_list': ['u720'], 'height': 1280, 'width': 720}, 'bit_rate': 2}],
            'play_addr': {'url_list': ['fallback']}}}
        self.assertEqual(self.js(f'c.pickPlayUrl({json.dumps(detail)}, 1080).url'), 'u1080_264')
        self.assertEqual(self.js(f'c.pickPlayUrl({json.dumps(detail)}, 720).url'), 'u720')
        self.assertEqual(self.js("c.pickPlayUrl({video: {play_addr: {url_list: ['only']}}}).url"), 'only')
        self.assertEqual(self.js('c.pickPlayUrl({}).url'), '')

    def test_dir_names_match_python(self):
        args = [list(a) for a, _ in DIR_CASES]
        self.assertEqual(self.js(f'{json.dumps(args)}.map(a => c.safeName(...a, \'\'))'), [w for _, w in DIR_CASES])
        self.assertEqual(self.js(f'{json.dumps(args)}.map(a => c.safeName(...a, \'\'))'), [dl.safe_filename(*a, ext='') for a in args])

    def test_note_state_machine_waits_then_fails(self):
        # 详情一直拿不到：note 当“还没好”处理，等够时间才报错（不能立刻放弃，也不能一直等）
        self.assertEqual(self.js("c.decide({kind: 'pending', elapsedMs: 1000}).action"), 'wait')
        self.assertEqual(self.js("c.decide({kind: 'pending', elapsedMs: 30000}).kind"), 'page_changed')

    def test_note_images(self):
        detail = {'images': [
            {'width': 540, 'height': 360, 'url_list': ['https://a/1~tplv-x:q75.webp?s=1', 'https://b/1~tplv-x:q75.webp?s=2', 'https://a/1~tplv-x:q75.jpeg?s=3'],
             'download_url_list': ['https://a/1~tplv-water:x.webp?s=9']},   # 带水印条，不能选
            {'width': 1080, 'height': 1498, 'url_list': ['https://a/2~t:q75.webp?s=1']},
            {'display_image': {'url_list': ['ftp://bad', 'https://a/3.png']}},
            {}]}
        got = self.js(f'c.noteImages({json.dumps(detail)})')
        self.assertEqual([g['index'] for g in got], [1, 2, 3, 4])
        self.assertEqual(got[0]['urls'], ['https://a/1~tplv-x:q75.jpeg?s=3', 'https://a/1~tplv-x:q75.webp?s=1', 'https://b/1~tplv-x:q75.webp?s=2'])   # jpeg 优先，同类保持原顺序（备用线路）
        self.assertEqual((got[0]['width'], got[0]['height']), (540, 360))
        self.assertEqual(got[1]['urls'], ['https://a/2~t:q75.webp?s=1'])
        self.assertEqual(got[2]['urls'], ['https://a/3.png'])
        self.assertEqual(got[3]['urls'], [])
        self.assertEqual(self.js('c.noteImages({})'), [])
        self.assertEqual(self.js("c.noteImages({image_post_info: {images: [{url_list: ['https://a/9.jpeg']}]}}).length"), 1)

    def test_is_real_video(self):
        play = {'play_addr': {'url_list': ['https://v/1']}}
        self.assertEqual(self.js(f"c.isRealVideo({{video: {{...{json.dumps(play)}, duration: 0}}}})"), False)
        self.assertEqual(self.js(f"c.isRealVideo({{video: {{...{json.dumps(play)}, duration: 19782}}}})"), True)
        self.assertEqual(self.js('c.isRealVideo({})'), False)

    def test_sniff_image_ext(self):
        cases = [([0xFF, 0xD8, 0xFF, 0xE0, 0, 0], 'jpg'),
                 ([*b'RIFF', 1, 2, 3, 4, *b'WEBPVP8 '], 'webp'),
                 ([0x89, *b'PNG', 0x0D, 0x0A, 0x1A, 0x0A], 'png'),
                 ([*b'GIF89a'], 'gif'),
                 ([*b'<html><body>'], ''),     # 被风控拦住时服务器常回网页，不能当图片存
                 ([], '')]
        self.assertEqual(self.js(f'{json.dumps([c for c, _ in cases])}.map(b => c.sniffImageExt(new Uint8Array(b)))'), [w for _, w in cases])

    def test_beijing_time_is_timezone_independent(self):
        self.assertEqual(self.js('c.beijingTime(1731818573)'), '2024-11-17 12:42:53')
        self.assertEqual(self.js('c.beijingTime(0)'), '')

    def test_note_caption(self):
        detail = {'aweme_id': '7438104098752204089', 'desc': '落日下的机场\n第二段 #追飞机的人 #小城机场', 'create_time': 1731818573,
                  'author': {'nickname': '某某'}, 'text_extra': [{'hashtag_name': '追飞机的人'}, {'hashtag_name': '小城机场'}, {'hashtag_name': '追飞机的人'}, {}]}
        txt = self.js(f'c.noteCaption({json.dumps(detail)}, {{count: 12}})')
        self.assertIn('落日下的机场\n第二段', txt)
        self.assertIn('标签：#追飞机的人 #小城机场\n', txt)           # 标签去重、空项忽略
        self.assertIn('作者：某某', txt)
        self.assertIn('发布时间：2024-11-17 12:42:53（北京时间）', txt)
        self.assertIn('作品 id：7438104098752204089', txt)
        self.assertIn('链接：https://www.douyin.com/note/7438104098752204089', txt)
        self.assertIn('图片：12 张', txt)
        bare = self.js("c.noteCaption({aweme_id: '1'}, {})")
        self.assertIn('（无）', bare)                                  # 没有正文也不报错

    def test_cookies_only_douyin(self):
        txt = self.js("c.cookiesToNetscape([{domain: '.douyin.com', path: '/', secure: true, expires: 2000000000.5, name: 's_v_web_id', value: 'v'},"
                      " {domain: 'www.douyin.com', name: 'a', value: 'b', expires: -1}, {domain: '.google.com', name: 'g', value: 'x'}])")
        lines = txt.strip().splitlines()
        self.assertTrue(lines[0].startswith('# Netscape'))
        self.assertIn('.douyin.com\tTRUE\t/\tTRUE\t2000000000\ts_v_web_id\tv', lines)
        self.assertIn('.www.douyin.com\tTRUE\t/\tFALSE\t0\ta\tb', lines)
        self.assertNotIn('google', txt)


@unittest.skipUnless(shutil.which('node'), '没有 node')
class DouyinNoteDownloadTest(unittest.TestCase):
    """图文下载里不依赖浏览器的部分：用本机临时 HTTP 服务代替图片服务器，page 用假对象。
    覆盖：jpeg 优先、第一条线路失败换备用线路、服务器回网页（风控）当失败、少一张时标 incomplete 并警告、文案.txt。"""

    SCRIPT = r"""
import http from 'node:http';
import fs from 'node:fs';
import {downloadNote} from %(mod)s;
const JPG = Buffer.from([0xFF, 0xD8, 0xFF, 0xE0, 1, 2, 3, 4]);
const WEBP = Buffer.concat([Buffer.from('RIFF'), Buffer.from([1, 2, 3, 4]), Buffer.from('WEBPVP8 ')]);
const srv = http.createServer((req, res) => {
  if (req.url.startsWith('/a.jpg')) { res.end(JPG); }
  else if (req.url.startsWith('/b.webp')) { res.end(WEBP); }
  else if (req.url.startsWith('/blocked')) { res.setHeader('content-type', 'text/html'); res.end('<html>captcha</html>'); }
  else { res.statusCode = 404; res.end('no'); }
}).listen(0, '127.0.0.1', async () => {
  const base = 'http://127.0.0.1:' + srv.address().port;
  const detail = {aweme_id: '7300000000000000009', desc: '老照片 #机场', create_time: 1731818573, text_extra: [{hashtag_name: '机场'}], images: [
    {width: 1080, height: 720, url_list: [base + '/b.webp', base + '/a.jpg']},   // jpeg 优先
    {width: 540, height: 360, url_list: [base + '/blocked', base + '/b.webp']},  // 第一条回网页 → 换备用线路
    {width: 100, height: 100, url_list: [base + '/missing.jpg']}]};               // 全部失败
  const page = {evaluate: async () => 'UA HeadlessChrome'};
  try {
    const r = await downloadNote(page, detail, {raw: 'x', url: ''}, {out: %(out)s}, 'https://www.douyin.com/note/7300000000000000009');
    console.log(JSON.stringify(r));
  } finally { srv.close(); }
});
"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-note-dl-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_partial_download(self):
        code = self.SCRIPT % {'mod': json.dumps((MEDIA / 'douyin_download.mjs').as_uri()), 'out': json.dumps(str(self.tmp))}
        r = subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, encoding='utf-8', cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout.strip().splitlines()[-1])
        d = Path(res['dir'])
        self.assertEqual(d.name, '老照片_机场-douyin-7300000000000000009')
        self.assertEqual(sorted(p.name for p in d.iterdir()), ['01.jpg', '02.webp', '文案.txt'])   # 第 1 张取了 jpeg；第 2 张只有 webp（交给 download.py 转）；第 3 张没有
        self.assertEqual(res['expected'], 3)
        self.assertEqual([i['index'] for i in res['images']], [1, 2])
        self.assertTrue(res['incomplete'])
        self.assertTrue(any('可能不全' in w for w in res['warnings']))
        self.assertTrue(any('第 3 张' in w for w in res['warnings']))
        self.assertIn('图片：3 张', (d / '文案.txt').read_text('utf-8'))

    def test_rerun_skips_existing_files(self):
        code = self.SCRIPT % {'mod': json.dumps((MEDIA / 'douyin_download.mjs').as_uri()), 'out': json.dumps(str(self.tmp))}
        subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, encoding='utf-8', cwd=str(self.tmp))
        r = subprocess.run(['node', '--input-type=module', '-e', code], capture_output=True, text=True, encoding='utf-8', cwd=str(self.tmp))
        res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(all(i.get('skipped') for i in res['images']))


class SearchDouyinTests(unittest.TestCase):
    """download.search_douyin：默认开窗口；被验证拦住（退出码 2）时不重复尝试、给出提示；--no-window 走无头。"""

    def _run(self, rc, window=True, items=None):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            if rc == 0:
                Path(cmd[cmd.index('--out') + 1]).write_text(json.dumps(items or []), encoding='utf-8')
            return mock.Mock(returncode=rc, stderr='')

        with mock.patch.object(dl, '_node', return_value='node'), mock.patch.object(dl.subprocess, 'run', fake_run), \
                contextlib.redirect_stdout(io.StringIO()):
            res = dl.search_douyin('关键词', 5, 60, window)
        return res, calls

    def test_headed_by_default_and_parses_result(self):
        (items, code), calls = self._run(0, True, [{'url': 'https://www.douyin.com/video/1'}])
        self.assertEqual(code, 0)
        self.assertEqual(items[0]['url'], 'https://www.douyin.com/video/1')
        self.assertEqual(len(calls), 1)
        self.assertIn('--headed', calls[0])

    def test_no_window_is_headless(self):
        _, calls = self._run(0, False, [])
        self.assertNotIn('--headed', calls[0])

    def test_blocked_returns_2_once(self):
        (items, code), calls = self._run(2)
        self.assertEqual((items, code), ([], 2))
        self.assertEqual(len(calls), 1)

    def test_no_node(self):
        with mock.patch.object(dl, '_node', return_value=None), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dl.search_douyin('x', 5, 60, True)[1], 4)


if __name__ == '__main__':
    unittest.main()
