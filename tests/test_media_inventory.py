"""tools/media/inventory.py 的冒烟测试：合成几条小视频和图片，检查编号、场次、接触表、损坏文件、重跑只补新行且不覆盖已填内容。
没有 ffmpeg 时跳过。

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
SCRIPT = ROOT / 'tools' / 'media' / 'inventory.py'


def ff(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *args], check=True)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 ffmpeg')
class InventorySmoke(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-test-inv-'))
        self.src, self.out = self.tmp / 'src', self.tmp / 'batch'
        (self.src / 'a').mkdir(parents=True)
        (self.src / 'b').mkdir()
        ff('-f', 'lavfi', '-i', 'testsrc=s=360x640:d=4:r=25', '-f', 'lavfi', '-i', 'sine=f=440:d=4', '-shortest',
           '-metadata', 'creation_time=2026-12-01T02:00:00Z', str(self.src / 'a' / 'talk.mp4'))
        ff('-f', 'lavfi', '-i', 'testsrc2=s=640x360:d=3:r=25', '-metadata', 'creation_time=2026-12-01T02:30:00Z',
           str(self.src / 'a' / 'wide.mov'))
        ff('-f', 'lavfi', '-i', 'smptebars=s=360x640:d=2', '-metadata', 'creation_time=2026-12-01T09:00:00Z',
           str(self.src / 'b' / 'later.mp4'))
        for i in (1, 2):
            ff('-f', 'lavfi', '-i', 'color=c=red:s=200x150', '-frames:v', '1', str(self.src / 'b' / f'p{i}.jpg'))
        (self.src / 'b' / 'broken.mp4').write_text('not a video')
        (self.src / 'b' / 'notes.txt').write_text('ignored')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_inv(self):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.src), '--out', str(self.out), '--n', '4', '--jobs', '1'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((self.out / 'inventory.json').read_text('utf-8'))

    def test_inventory_and_rerun(self):
        inv = self.run_inv()
        items = {Path(i['path']).name: i for i in inv['items']}
        self.assertNotIn('notes.txt', items)
        # 按拍摄时间编号，读不出的排在后面
        self.assertEqual([items[n]['id'] for n in ('talk.mp4', 'wide.mov', 'later.mp4', 'broken.mp4')], ['V001', 'V002', 'V003', 'V004'])
        self.assertIn('error', items['broken.mp4'])
        # 相隔 2 小时以上分场
        self.assertEqual(items['talk.mp4']['session'], items['wide.mov']['session'])
        self.assertNotEqual(items['wide.mov']['session'], items['later.mp4']['session'])
        self.assertTrue(items['talk.mp4']['audio'])
        self.assertIsNotNone(items['talk.mp4']['loudness'])
        self.assertFalse(items['wide.mov']['audio'])
        self.assertEqual(len(items['talk.mp4']['sheet_times']), 4)
        for n in ('talk.mp4', 'wide.mov', 'later.mp4'):
            self.assertTrue((self.out / items[n]['sheet']).exists(), n)
        self.assertEqual(items['p1.jpg']['id'][0], 'P')
        self.assertTrue((self.out / items['p1.jpg']['sheet']).exists())
        # 原素材没被复制进批次目录
        self.assertFalse(any(f.suffix in ('.mp4', '.mov') for f in self.out.rglob('*')))

        log = self.out / '素材日志.md'
        text = log.read_text('utf-8')
        self.assertIn('| V001 | talk.mp4 |', text)
        # 填一行内容，再加一条新素材重跑：已填的不丢，新素材补在后面，旧编号不变
        lines = text.splitlines()
        i = next(k for k, l in enumerate(lines) if l.startswith('| V001 |'))
        cells = lines[i].split('|')
        cells[9] = ' 店门口招牌 '
        lines[i] = '|'.join(cells)
        log.write_text('\n'.join(lines) + '\n', 'utf-8')
        ff('-f', 'lavfi', '-i', 'testsrc=s=360x640:d=2', '-metadata', 'creation_time=2026-12-01T01:00:00Z',
           str(self.src / 'a' / 'early.mp4'))
        inv2 = self.run_inv()
        items2 = {Path(i['path']).name: i for i in inv2['items']}
        self.assertEqual(items2['talk.mp4']['id'], 'V001')
        self.assertEqual(items2['early.mp4']['id'], 'V005')
        text2 = log.read_text('utf-8')
        self.assertIn('店门口招牌', text2)
        self.assertEqual(text2.count('| V001 |'), 1)
        self.assertIn('| V005 | early.mp4 |', text2)
        self.assertLess(text2.index('| V004 |'), text2.index('| V005 |'))


if __name__ == '__main__':
    unittest.main()
