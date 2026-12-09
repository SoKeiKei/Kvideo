"""tools/audio/musicedit.py：配乐剪辑计算（用合成的节拍音，不依赖曲库）。"""
import json, shutil, subprocess, sys, tempfile, unittest, wave
from pathlib import Path

import numpy as np

KV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KV / 'tools' / 'audio'))
import musicedit as me  # noqa: E402

SR = 22050


def make_track(path, bpm=120, dur=40.0, tonic_hz=261.63, intro=4.0, outro_silence=3.0):
    """每拍一个鼓点、小节头更重，底下铺主三和弦；开头 intro 秒很弱，结尾留 outro_silence 秒静音。"""
    n = int(SR * dur)
    t = np.arange(n) / SR
    y = np.zeros(n)
    beat = 60.0 / bpm
    k = 0
    while k * beat < dur - outro_silence:
        s = int(k * beat * SR)
        e = min(n, s + int(0.08 * SR))
        amp = 1.0 if k % 4 == 0 else 0.45
        y[s:e] += amp * np.exp(-np.arange(e - s) / (0.015 * SR)) * np.sin(2 * np.pi * 80 * np.arange(e - s) / SR)
        k += 1
    for f in (tonic_hz, tonic_hz * 1.26, tonic_hz * 1.5):
        y += 0.12 * np.sin(2 * np.pi * f * t)
    y[: int(intro * SR)] *= 0.05
    y[int((dur - outro_silence) * SR):] = 0
    y = (y / np.abs(y).max() * 0.8 * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(y.tobytes())


@unittest.skipUnless(shutil.which(me.bt.FFMPEG) or shutil.which('ffmpeg'), '需要 ffmpeg')
class MusicEditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.a = cls.tmp / 'a.wav'; make_track(cls.a, bpm=120)
        cls.b = cls.tmp / 'b.wav'; make_track(cls.b, bpm=120, dur=30.0)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_auto_in_skips_weak_intro_and_lands_on_downbeat(self):
        rows, _, _ = me.plan({'segments': [{'file': str(self.a), 'start': 0, 'end': 16}]})
        self.assertGreaterEqual(rows[0]['in'], 3.5)          # 跳过 4 秒弱引子
        self.assertTrue(rows[0]['inOnDownbeat'])

    def test_backtime_song_end_to_film_end(self):
        rows, warns, _ = me.plan({'end': 20, 'segments': [{'file': str(self.b), 'start': 0, 'end': 20, 'hit': {'film': 20, 'song': 'end'}}]})
        self.assertAlmostEqual(rows[0]['out'], rows[0]['musicalEnd'], delta=0.05)
        self.assertAlmostEqual(rows[0]['musicalEnd'], 27.0, delta=0.3)   # 30 秒里最后 3 秒是静音
        self.assertFalse(any('停在曲子中间' in w for w in warns))

    def test_refuses_impossible_backtime_and_overrun(self):
        with self.assertRaisesRegex(SystemExit, '前面不够长'):
            me.plan({'segments': [{'file': str(self.b), 'start': 0, 'end': 40, 'hit': {'film': 40, 'song': 'end'}}]})
        with self.assertRaisesRegex(SystemExit, '不循环'):
            me.plan({'segments': [{'file': str(self.b), 'start': 0, 'end': 50, 'in': 0}]})

    def test_outputs_two_tracks_crossfade_and_sliced_duck(self):
        spec = {'end': 30, 'segments': [
            {'name': '一', 'file': str(self.a), 'start': 0, 'end': 14},
            {'name': '二', 'file': str(self.b), 'start': 14, 'end': 30, 'join': 'xfade', 'xfade': 1.0}]}
        rows, warns, _ = me.plan(spec)
        duck = {'version': 1, 'lanes': [{'target': 'volume', 'points': [{'t': 0, 'v': 1}, {'t': 10, 'v': 1}, {'t': 10.2, 'v': 0.35}, {'t': 20, 'v': 0.35}, {'t': 20.4, 'v': 1}]}]}
        out = self.tmp / 'out'
        me.outputs(rows, out, duck, 3)
        cues = json.loads((out / 'music_cues.json').read_text('utf-8'))['music']
        self.assertEqual(cues[0]['end'], 15.0)                # 上一段延长 xfade 秒
        self.assertEqual(cues[1]['xfade'], 1.0)
        html = (out / 'music_tracks.html').read_text('utf-8')
        self.assertIn('data-track-index="3"', html); self.assertIn('data-track-index="4"', html)
        self.assertIn('data-media-start=', html)
        second = html.split('id="bgm-2"')[1]
        lane = json.loads(second.split("data-automation='")[1].split("'")[0])
        pts = lane['lanes'][0]['points']
        self.assertEqual(pts[0], {'t': 0, 'v': 0.35})          # 第二段从 14 秒开始，正处在压低里
        self.assertEqual(pts[-1]['t'], 16.0)

    def test_overlap_without_xfade_refused_and_gap_warned(self):
        with self.assertRaisesRegex(SystemExit, '重叠'):
            me.plan({'segments': [{'file': str(self.a), 'start': 0, 'end': 12}, {'file': str(self.b), 'start': 10, 'end': 20}]})
        _, warns, _ = me.plan({'segments': [{'file': str(self.a), 'start': 0, 'end': 10}, {'file': str(self.b), 'start': 12, 'end': 20}]})
        self.assertTrue(any('空了' in w for w in warns))

    def test_key_estimate_major_triad(self):
        y = np.zeros(SR * 6)
        t = np.arange(len(y)) / SR
        for f in (261.63, 329.63, 392.0):                    # C E G
            y += np.sin(2 * np.pi * f * t)
        k = me.estimate_key(y)
        self.assertEqual(me.key_name(k), 'C大调')
        self.assertEqual(me.fifths_distance((0, 'major'), (9, 'minor')), 0)   # 关系大小调算同一位置
        self.assertEqual(me.fifths_distance((0, 'major'), (7, 'major')), 1)


if __name__ == '__main__':
    unittest.main()
