"""tools/media/breakdown.py 的冒烟测试：用 ffmpeg 合成一条小视频，检查镜头、黑场、定格、静音停顿、长镜头多抽帧。
没有 ffmpeg 或没有 tools/.venv（Pillow、numpy）时跳过。

    python3 -m unittest discover tests
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'media' / 'breakdown.py'
HAVE_VENV = any((ROOT / 'tools' / '.venv' / rel).exists() for rel in ('bin/python', 'Scripts/python.exe'))


@unittest.skipUnless(shutil.which('ffmpeg') and HAVE_VENV, '需要 ffmpeg 和 tools/.venv')
class BreakdownSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='kv-test-bd-'))
        v, a, out = cls.tmp / 'v.mp4', cls.tmp / 'a.m4a', cls.tmp / 't.mp4'
        # 画面：红 3 秒（定格）+ 黑 0.6 秒 + 动态测试图 10.4 秒；声音：有声 3 秒 + 静音 1 秒 + 有声 4 秒 + 静音 1 秒 + 有声 5 秒
        subprocess.run(['ffmpeg', '-v', 'error', '-y',
                        '-f', 'lavfi', '-i', 'color=c=red:s=320x180:r=30:d=3,format=yuv420p',
                        '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=30:d=0.6,format=yuv420p',
                        '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30:d=10.4,format=yuv420p',
                        '-filter_complex', '[0][1][2]concat=n=3:v=1:a=0[v]', '-map', '[v]', '-c:v', 'libx264', str(v)], check=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y',
                        '-f', 'lavfi', '-i', 'sine=f=300:d=3', '-f', 'lavfi', '-i', 'anullsrc=d=1:r=44100',
                        '-f', 'lavfi', '-i', 'sine=f=400:d=4', '-f', 'lavfi', '-i', 'anullsrc=d=1:r=44100',
                        '-f', 'lavfi', '-i', 'sine=f=500:d=5',
                        '-filter_complex', '[0:a]aresample=44100[a0];[2:a]aresample=44100[a2];[4:a]aresample=44100[a4];'
                                           '[a0][1:a][a2][3:a][a4]concat=n=5:v=0:a=1[a]', '-map', '[a]', str(a)], check=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(v), '-i', str(a), '-map', '0:v', '-map', '1:a',
                        '-c', 'copy', '-shortest', str(out)], check=True)
        cls.out = cls.tmp / 'out'
        r = subprocess.run([sys.executable, str(SCRIPT), str(out), '--out', str(cls.out), '--no-asr'],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.data = json.loads((cls.out / 'shots.json').read_text('utf-8'))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_cuts(self):
        self.assertEqual(len(self.data['cuts']), 2)
        self.assertAlmostEqual(self.data['cuts'][0], 3.0, delta=0.1)

    def test_black_and_freeze(self):
        ev = self.data['video_events']
        self.assertEqual(len(ev['black']), 1)
        self.assertAlmostEqual(ev['black'][0][0], 3.0, delta=0.1)
        self.assertTrue(any(f[0] < 0.1 and f[1] > 2.5 for f in ev['freeze']))    # 开头的纯色段是定格
        self.assertIn('定格/静帧（工具检出）', self.data['shots'][0]['hints'])
        self.assertNotIn('定格/静帧（工具检出）', self.data['shots'][2]['hints'])

    def test_silence(self):
        sl = self.data['audio']['silence']
        self.assertEqual(sl['pause_count'], 2)
        self.assertAlmostEqual(sl['avg_pause_s'], 1.0, delta=0.1)

    def test_long_shot_gets_extra_frames(self):
        frames = self.data['shots'][2]['frames']       # 10.4 秒的长镜头
        self.assertTrue(any('_p25' in f for f in frames) and any('_p75' in f for f in frames))
        self.assertEqual(len(self.data['shots'][0]['frames']), 3)

    def test_template_has_hints(self):
        t = (self.out / 'report_template.md').read_text('utf-8')
        self.assertIn('停顿：2 次', t)
        self.assertIn('黑场/定格：黑场 1 处', t)


if __name__ == '__main__':
    unittest.main()
