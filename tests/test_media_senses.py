"""tools/media/senses.py：出题、对答案。用固定种子复现题目答案（KV_SENSES_SEED 只给测试用）。
没有 ffmpeg 时跳过；系统没有朗读时，朗读题那一项跳过。

    python3 -m unittest discover tests
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools' / 'media' / 'senses.py'
sys.path.insert(0, str(ROOT / 'tools' / 'media'))
sys.path.insert(0, str(ROOT / 'tools'))
import senses  # noqa: E402


@unittest.skipUnless(shutil.which('ffmpeg'), '需要 ffmpeg')
class SensesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-test-senses-'))
        self.dir = self.tmp / 'q'

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_s(self, *args, seed=None):
        env = {**os.environ, **({'KV_SENSES_SEED': str(seed)} if seed is not None else {})}
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def roundtrip(self, extra, seed):
        r = self.run_s('make', '--out', str(self.dir), *extra, seed=seed)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.dir / '听.wav').exists() and (self.dir / '看.mp4').exists())
        p = senses.plan(random.Random(seed))
        ans = (self.dir / 'answer.json').read_text('utf-8')
        self.assertFalse(any(c in ans for c in senses.COLORS) or p['audio_code'] in ans)
        speech = '"speech"' in ans
        a, v = (p['audio_code'], p['video_code']) if speech else (str(p['beeps_a']), str(p['beeps_v']))
        ok = self.run_s('check', '--dir', str(self.dir), '--audio', a, '--colors', '，'.join(p['colors']), '--video-audio', v)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        bad = self.run_s('check', '--dir', str(self.dir), '--audio', a + '1', '--colors', ','.join(reversed(p['colors'])))
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(bad.stdout.count('：答错'), 2)
        return speech

    def test_beeps(self):
        self.assertFalse(self.roundtrip(['--no-tts'], 7))

    def test_speech(self):
        with tempfile.TemporaryDirectory() as td:
            if not senses.tts('one two', Path(td) / 't.wav'):
                self.skipTest('这台电脑没有系统朗读')
        self.assertTrue(self.roundtrip([], 11))


if __name__ == '__main__':
    unittest.main()
