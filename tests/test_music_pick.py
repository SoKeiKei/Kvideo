"""tools/audio/music.py（选曲门槛、剪到片长）、tools/audio/sfx.py（叠层对齐）、tools/sound_check.py（声音体检）。
不联网、不依赖曲库：用合成的鼓点曲子。"""
import shutil, sys, tempfile, unittest, wave
from pathlib import Path

import numpy as np

KV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KV / 'tools' / 'audio'))
sys.path.insert(0, str(KV / 'tools'))
sys.path.insert(0, str(KV / 'tests'))
import music  # noqa: E402
import sfx  # noqa: E402
import sound_check  # noqa: E402
from test_musicedit import make_track  # noqa: E402


def fake_analysis(bpm=120.0, end=180.0, intro=0.0):
    bar = 240.0 / bpm
    downs = list(np.arange(0.0, end, bar))
    n = int(end / 0.5) + 4
    db = [-12.0] * n
    return dict(bpm=bpm, pulse=0.9, activity=4.0, punch=8.0, quiet=0.0, gap=0.0, intro=intro, end=end, dur=end + 1,
                downbeats=downs, sections=[dict(name='A', start=0.0, end=60.0, energy=0.6), dict(name='B', start=64.0, end=end, energy=1.0)],
                db=db)


class GateTest(unittest.TestCase):
    def test_quiet_rejected_except_lyrical(self):
        calm = dict(bpm=80, pulse=0.2, activity=1.2, punch=3.0, quiet=0.3, gap=12, intro=0, end=120)
        self.assertTrue(music.gate(calm, '律动'))
        self.assertEqual(music.gate(calm, '抒情'), [])

    def test_groove_passes(self):
        groove = dict(bpm=105, pulse=0.8, activity=4.0, punch=8.5, quiet=0.02, gap=2, intro=0, end=150)
        self.assertEqual(music.gate(groove, '律动'), [])


class FitTest(unittest.TestCase):
    def check_plan(self, an, dur, **kw):
        segs, how = music.plan_fit(an, dur, **kw)
        self.how = how
        self.assertAlmostEqual(segs[0]['start'], 0)
        self.assertAlmostEqual(segs[-1]['end'], dur, places=2)
        downs = np.array(an['downbeats'])
        for s in segs:   # 每段入点都在小节头
            self.assertLess(np.min(np.abs(downs - s['in'])), 0.01, how)
        for a, b in zip(segs, segs[1:]):
            self.assertAlmostEqual(a['end'], b['start'], places=3)
        return segs, how

    def test_long_song_skips_middle(self):
        segs, how = self.check_plan(fake_analysis(end=180), 100, cuts=[40.0])
        self.assertEqual(len(segs), 2)
        self.assertGreater(segs[1]['in'], segs[0]['in'] + segs[0]['end'])   # 往前跳
        self.assertLess(abs(segs[0]['end'] - 40.0), 2.1)                  # 接缝靠近换镜头处
        self.assertIn('换镜头', how)
        late = segs[1]['in'] + (100 - segs[1]['start']) - 180
        self.assertLess(abs(late), 1.3)                                    # 结尾落在片尾附近

    def test_short_song_repeats(self):
        segs, _ = self.check_plan(fake_analysis(end=90), 150)
        self.assertEqual(len(segs), 2)
        self.assertLess(segs[1]['in'], segs[0]['end'])                     # 往回跳 = 重复一段
        self.assertGreater(segs[1]['in'], 4 * 2.0 - 0.01)                   # 不重复开头前奏

    def test_fits_without_cut(self):
        segs, how = self.check_plan(fake_analysis(end=120), 112)
        self.assertEqual(len(segs), 1, how)


    def test_seam_avoids_speech(self):
        an = fake_analysis(end=180)
        free, _ = music.plan_fit(an, 100)
        T = free[0]['end']
        segs, _ = music.plan_fit(an, 100, talk=[(T - 3, T + 3)])
        self.assertFalse(T - 3 + 0.1 < segs[0]['end'] < T + 3 - 0.1)


class SfxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hit(self, name, delay, hz):
        n = int(sfx.SR * 1.0)
        y = np.zeros((n, 2))
        s = int(delay * sfx.SR)
        t = np.arange(n - s) / sfx.SR
        y[s:, 0] = y[s:, 1] = 0.8 * np.exp(-t / 0.05) * np.sin(2 * np.pi * hz * t)
        p = self.tmp / name
        sfx.save(p, y)
        return p

    def test_layers_peak_aligned(self):
        a, b = self.hit('a.wav', 0.30, 60), self.hit('b.wav', 0.05, 900)
        out = self.tmp / 'o.wav'
        sfx.main(['layer', str(out), '--low', str(a), '--body', str(b), '--room', '0'])
        y = sfx.load(out)
        self.assertLess(sfx.peak_time(y) - sfx.onset_time(y), 0.02)   # 两层峰值对齐，没有两下

    def test_sustained_keeps_run_up(self):
        n = int(sfx.SR * 1.5)
        ramp = np.linspace(0, 1, n) ** 2 * np.sin(2 * np.pi * 700 * np.arange(n) / sfx.SR) * 0.7
        p = self.tmp / 'scrape.wav'
        sfx.save(p, np.stack([ramp, ramp], axis=1))
        out = self.tmp / 's.wav'
        sfx.main(['layer', str(out), '--body', str(p), '--room', '0'])
        self.assertGreater(sfx.peak_time(sfx.load(out)), 0.85)         # 渐强（到 -3 dB 约 1.0 秒）没被裁掉


class SoundCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        make_track(self.tmp / 'song.wav', dur=60.0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, body):
        (self.tmp / 'index.html').write_text(f'<div data-composition-id="main" data-duration="40">{body}</div>', 'utf-8')
        return sound_check.check(self.tmp)

    def test_uncut_and_candidates(self):
        f, w, _ = self.write('<audio id="vo" class="clip" src="vo.wav" data-start="0" data-duration="35"></audio>'
                             '<audio id="bgm-a" class="clip" src="song.wav" data-start="0" data-duration="40" data-media-start="0"></audio>'
                             '<audio id="bgm-b" class="clip" src="song.wav" data-start="0" data-duration="40" data-hidden></audio>')
        self.assertTrue(any('停在曲子中间' in x for x in f))
        self.assertTrue(any('候选' in x for x in w))
        self.assertTrue(any('压低' in x for x in w))

    def test_ambience_not_music(self):
        f, w, st = self.write('<audio id="bgm-1" class="clip" src="song.wav" data-start="0" data-duration="40" data-media-start="17" data-fade-out="1"></audio>'
                              '<audio id="amb-street" class="clip" src="song.wav" data-start="0" data-duration="30"></audio>')
        self.assertEqual(f, [])
        self.assertEqual(st['环境声'], 1)

    def test_variants_count_as_one_sound(self):
        body = ''.join(f'<audio id="sfx{i}" class="clip" src="circle_v{i % 6 + 1}.wav" data-start="{i * 4}" data-duration="0.5"></audio>' for i in range(9))
        f, w, _ = self.write(body)
        self.assertTrue(any('circle ×9' in x for x in w), w)


if __name__ == '__main__':
    unittest.main()
