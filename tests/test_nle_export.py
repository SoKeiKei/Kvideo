"""粗剪工程导出（tools/nle_export.py，kv.py project xml）的测试。需要 ffmpeg/ffprobe（没有就跳过）。
造一个小工程：一段 50p 原片 + 一个“中间件”（登记了来源）+ 一层混合模式特效 + 配乐，检查导出的 FCPXML。"""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import nle_export  # noqa: E402
import project  # noqa: E402

HAVE_FF = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))

INDEX = """<html><head><style>
 .grain { mix-blend-mode: overlay; opacity: 0.3; }
</style></head><body>
<div id="main" data-composition-id="main" data-start="0" data-duration="4" data-width="1920" data-height="1080" data-fps="25">
 <video id="direct" src="assets/video/raw.mp4" muted data-start="0" data-duration="1" data-media-start="0.5" data-track-index="1"></video>
 <div id="seg" data-composition-id="seg" data-composition-src="compositions/seg.html" data-start="1" data-duration="2" data-track-index="2"></div>
 <video id="g" class="grain" src="assets/video/grain.mp4" muted data-start="0" data-duration="4" data-track-index="5"></video>
 <audio id="bgm" src="assets/audio/bgm.wav" data-start="0" data-duration="4" data-media-start="1" data-volume="0.5" data-track-index="8"></audio>
</div></body></html>"""
SEG = """<div id="seg-root" data-composition-id="seg" data-width="1920" data-height="1080">
 <video id="mid" src="assets/video/mid.mp4" muted data-start="0" data-duration="2" data-media-start="0" data-track-index="1"></video>
 <video id="mid2" src="assets/video/mid.mp4" muted data-start="0" data-duration="1" data-media-start="0" data-track-index="2"></video>
</div>"""


def ff(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *args], check=True)


@unittest.skipUnless(HAVE_FF, '没有 ffmpeg')
class ExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-nle-test-')).resolve()
        self.ep = self.tmp / 'ep'
        prj = self.ep / 'project'
        (prj / 'compositions').mkdir(parents=True)
        (prj / 'assets' / 'video').mkdir(parents=True)
        (prj / 'assets' / 'audio').mkdir(parents=True)
        (self.ep / 'README.md').write_text('# 测试\n', 'utf-8')
        (prj / 'index.html').write_text(INDEX, 'utf-8')
        (prj / 'compositions' / 'seg.html').write_text(SEG, 'utf-8')
        self.raw = self.tmp / 'RAW_0001.MP4'          # 原片：50p，5 秒，带声音
        ff('-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=50:duration=5', '-f', 'lavfi', '-i', 'sine=duration=5',
           '-pix_fmt', 'yuv420p', '-shortest', str(self.raw))
        ff('-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=25:duration=2', '-pix_fmt', 'yuv420p', str(prj / 'assets/video/mid.mp4'))
        ff('-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=25:duration=4', '-pix_fmt', 'yuv420p', str(prj / 'assets/video/grain.mp4'))
        ff('-f', 'lavfi', '-i', 'sine=duration=6', str(self.tmp / 'bgm.wav'))
        self.prj = prj

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def export(self):
        out = self.tmp / 'o.fcpxml'
        res = nle_export.build(self.ep, out=out)
        root = ET.parse(out).getroot()
        names = {a.get('id'): a for a in root.iter('asset')}
        return res, root, names

    def clips(self, root, names):
        return [(c, names[c.get('ref')].get('name')) for c in root.iter('asset-clip')]

    def test_import_registers_original_and_links_it(self):
        # project import 会登记原路径；直接用原片的镜头应该链回原文件而不是工程里的副本
        with contextlib.redirect_stdout(io.StringIO()):
            project.main(['import', str(self.ep), str(self.raw)])
        # 工程里的副本改成被 direct 引用
        shutil.copy(self.prj / 'assets/video/RAW_0001.MP4', self.prj / 'assets/video/raw.mp4')
        src = nle_export.load_sources(self.prj)
        self.assertEqual(src['assets/video/RAW_0001.MP4']['src'], str(self.raw))
        nle_export.register(self.prj, 'assets/video/raw.mp4', src=str(self.raw))
        res, root, names = self.export()
        direct = next(c for c, n in self.clips(root, names) if c.get('lane') == '1')
        rep = names[direct.get('ref')].find('media-rep').get('src')
        self.assertTrue(rep.endswith('RAW_0001.MP4'), rep)
        self.assertEqual(direct.get('start'), '1/2s')        # media-start 0.5 秒 = 原片的入点
        self.assertEqual(res['shots'] >= 2, True)

    def test_registered_intermediate_links_to_source_with_retime_and_zoom(self):
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw), **{'in': 2.0, 'speed': 0.5, 'zoom': 1.5, 'cx': 0.5, 'cy': 0.5, 'note': '测试镜头'})
        nle_export.register(self.prj, 'assets/video/raw.mp4', src=str(self.raw))
        res, root, names = self.export()
        mids = [c for c, n in self.clips(root, names) if names[c.get('ref')].find('media-rep').get('src').endswith('RAW_0001.MP4') and c.get('offset') == '1s']
        self.assertEqual(len(mids), 1, '同一时刻叠的两层同镜头只留一层')
        c = mids[0]
        tm = c.find('timeMap')
        self.assertIsNotNone(tm)
        # 慢放 0.5：2 秒时间线 = 原片 1 秒，入点 2.0 → 出点 3.0
        self.assertEqual(tm[0].get('value'), '2s')
        self.assertEqual(tm[1].get('value'), '3s')
        self.assertEqual(c.get('start'), '0s')                # 变速镜头 start 写 0（FCP 在变速后的时间域里算 start）
        self.assertIsNotNone(c.find('adjust-transform'))
        self.assertIn('速度 50%', c.find('marker').get('value'))

    def test_fx_blend_opacity_and_audio_volume(self):
        nle_export.register(self.prj, 'assets/video/raw.mp4', src=str(self.raw))
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw), **{'in': 0})
        shutil.copy(self.tmp / 'bgm.wav', self.prj / 'assets/audio/bgm.wav')
        res, root, names = self.export()
        fx = next(c for c, n in self.clips(root, names) if n == 'grain.mp4')
        blend = fx.find('adjust-blend')
        self.assertEqual(blend.get('mode'), '14 (叠加)')
        self.assertEqual(blend.get('amount'), '0.3')
        shots = [int(c.get('lane')) for c, n in self.clips(root, names) if n != 'grain.mp4' and n != 'bgm.wav']
        self.assertGreater(int(fx.get('lane')), max(shots))      # 特效层在文件里写在镜头后面，就叠在镜头上面
        bgm = next(c for c, n in self.clips(root, names) if n == 'bgm.wav')
        self.assertEqual(int(bgm.get('lane')) < 0, True)
        self.assertEqual(bgm.get('start'), '1s')               # 音频入点不吸附到视频帧
        self.assertAlmostEqual(float(bgm.find('adjust-volume').get('amount').replace('dB', '')), -6.0, delta=0.1)

    def test_muted_video_gets_silenced_and_markers_for_segments(self):
        nle_export.register(self.prj, 'assets/video/raw.mp4', src=str(self.raw))
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw))
        res, root, names = self.export()
        direct = next(c for c, n in self.clips(root, names) if c.get('lane') == '1')
        self.assertEqual(direct.find('adjust-volume').get('amount'), '-96dB')   # 原片自带声音静音，用户精剪时自己决定
        marks = [m.get('value') for m in root.iter('marker')]
        self.assertIn('段：seg', marks)

    def test_missing_source_falls_back_to_project_copy(self):
        nle_export.register(self.prj, 'assets/video/raw.mp4', src='/不存在/原片.MP4')
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw))
        shutil.copy(self.raw, self.prj / 'assets/video/raw.mp4')
        res, root, names = self.export()
        self.assertTrue(any('找不到' in w for w in res['warns']))

    def test_speed_curve_average(self):
        self.assertAlmostEqual(nle_export.avg_speed([[0, 0.8], [0.6, 0.9], [1, 1.6]]), 1.0, delta=0.05)
        self.assertEqual(nle_export.avg_speed([[0, 2]]), 2)

    def write_index(self, body, w=1080, h=1920, dur=4):
        (self.prj / 'index.html').write_text(
            f'<html><body><div id="main" data-composition-id="main" data-width="{w}" data-height="{h}" data-fps="25" data-duration="{dur}">'
            + body + '</div></body></html>', 'utf-8')

    def test_register_accepts_full_path(self):
        key, row = nle_export.register(self.prj, str(self.prj / 'assets/video/mid.mp4'), src=str(self.raw))
        self.assertEqual(key, 'assets/video/mid.mp4')
        key, _ = nle_export.register(self.prj, './assets/video/mid.mp4', note='x')
        self.assertEqual(key, 'assets/video/mid.mp4')
        self.assertEqual(list(nle_export.load_sources(self.prj)), ['assets/video/mid.mp4'])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            project.main(['source', str(self.ep), 'assets/video/没有.mp4', '--src', str(self.raw)])

    def test_untimed_video_plays_full_length_and_is_cut_at_end(self):
        # 没写 data-duration：引擎按素材全长播；超出整片的部分截掉
        self.write_index('<video id="v" src="assets/video/grain.mp4" muted data-start="1"></video>', dur=3)
        res, root, names = self.export()
        c = next(c for c, n in self.clips(root, names) if n == 'grain.mp4')
        self.assertEqual(c.get('duration'), '2s')
        self.assertTrue(any('没写时长' in w for w in res['warns']))

    def test_background_still_stays_below_video(self):
        ff('-f', 'lavfi', '-i', 'color=red:s=1080x1920', '-frames:v', '1', str(self.prj / 'assets/bg.png'))
        self.write_index('<img id="bg" src="assets/bg.png" data-start="0" data-duration="4" style="z-index:0">'
                         '<video id="v" src="assets/video/grain.mp4" muted data-start="0" data-duration="4" style="z-index:2"></video>'
                         '<img id="top" src="assets/bg.png" data-start="1" data-duration="1" style="z-index:5">')
        res, root, names = self.export()
        lanes = {names[v.get('ref')].get('name') + v.get('offset'): int(v.get('lane')) for v in root.iter('video')}
        vid = int(next(c for c, n in self.clips(root, names) if n == 'grain.mp4').get('lane'))
        self.assertLess(lanes['bg.png0s'], vid)                  # 背景图在镜头下面
        self.assertGreater(lanes['bg.png1s'], vid)               # z-index 更大的图在上面

    def test_registered_speed_times_playback_rate(self):
        # 中间件是原片慢放一半做的，工程里又 2 倍速播：合起来是原速
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw), **{'in': 1.0, 'speed': 0.5})
        self.write_index('<video id="v" src="assets/video/mid.mp4" muted data-start="0" data-duration="1" data-media-start="0.4" data-playback-rate="2"></video>')
        res, root, names = self.export()
        c = next(c for c, n in self.clips(root, names) if n == 'RAW_0001.MP4')
        self.assertIsNone(c.find('timeMap'))                     # 原速，不用变速
        self.assertEqual(c.get('start'), '6/5s')                 # 入点 1.0 + 0.4×0.5
        self.assertEqual(c.get('duration'), '1s')

    def test_video_own_sound_volume_and_silence(self):
        self.write_index('<video id="a" src="assets/video/raw.mp4" data-has-audio="true" data-volume="0.5" data-start="0" data-duration="1"></video>'
                         '<video id="b" src="assets/video/raw.mp4" data-start="1" data-duration="1"></video>')
        shutil.copy(self.raw, self.prj / 'assets/video/raw.mp4')
        res, root, names = self.export()
        cl = {c.get('offset'): c for c, n in self.clips(root, names)}
        self.assertAlmostEqual(float(cl['0s'].find('adjust-volume').get('amount').replace('dB', '')), -6.0, delta=0.1)
        self.assertEqual(cl['1s'].find('adjust-volume').get('amount'), '-96dB')   # 没写 data-has-audio：工程里不出声

    def test_cover_landscape_in_portrait_gets_fill(self):
        self.write_index('<video id="a" src="assets/video/grain.mp4" muted data-start="0" data-duration="1" style="object-fit:cover"></video>'
                         '<video id="b" src="assets/video/mid.mp4" muted data-start="1" data-duration="1"></video>')
        res, root, names = self.export()
        cl = {n: c for c, n in self.clips(root, names)}
        self.assertEqual(cl['grain.mp4'].find('adjust-conform').get('type'), 'fill')
        self.assertIsNone(cl['mid.mp4'].find('adjust-conform'))
        v = nle_export.validate(res['out'])
        if v is not None:
            self.assertTrue(v[0], v[1])

    def test_output_passes_fcp_dtd_when_available(self):
        nle_export.register(self.prj, 'assets/video/mid.mp4', src=str(self.raw), **{'in': 1.0, 'speed': 0.5})
        nle_export.register(self.prj, 'assets/video/raw.mp4', src=str(self.raw))
        res, root, names = self.export()
        v = nle_export.validate(res['out'])
        if v is None:
            self.skipTest('没有 xmllint 或 FCP 自带格式文件')
        self.assertTrue(v[0], v[1])


if __name__ == '__main__':
    unittest.main()
