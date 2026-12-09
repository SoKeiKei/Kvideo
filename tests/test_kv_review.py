"""kv.py review（剪辑台审片意见）的测试。只用标准库：python3 -m unittest discover -s tests

不碰真实的 episodes/、local/：每个测试把 kv.py 里的这几个目录换成临时目录。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kv  # noqa: E402

PID = 'ee84e159-a650-40a8-a3ac-5fce20a56ff0'


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = kv.main(['review', *args])
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-review-test-'))
        self.patches = [mock.patch.object(kv, name, self.tmp / sub) for name, sub in
                        (('EPISODES', 'episodes'), ('CHANNELS', 'channels'), ('CFG_PATH', 'local/config.json'))]
        for p in self.patches:
            p.start()
        self.ep = self.tmp / 'episodes' / '单条影片' / '20260101-测试'
        (self.ep / 'review').mkdir(parents=True)
        (self.ep / 'README.md').write_text('# 测试（集卡）\n\n- 频道：单条影片\n- 当前阶段：6 审改与导出\n', 'utf-8')
        (self.ep / 'project').mkdir()
        (self.ep / 'project' / 'index.html').write_text('<html></html>', 'utf-8')
        (self.tmp / 'local').mkdir()
        kv.write_json(self.tmp / 'local' / 'config.json', {})

    def tearDown(self):
        for p in self.patches:
            p.stop()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def comment(self, cid, t, text='意见', status='open', frame=None):
        return {'id': cid, 't': t, 'text': text, 'status': status, 'round': 1, 'createdAt': '2026-01-01T00:00:00Z',
                'frame': frame, 'reply': '', 'projectId': PID, 'comp': 'index.html'}

    def write(self, base, **data):
        kv.write_review(base, {'schema': kv.REVIEW_SCHEMA, 'projectId': PID, 'round': 1, 'state': 'reviewing', 'submittedAt': None, 'note': '', **data})

    def data(self):
        return json.loads((self.ep / 'review' / '意见.json').read_text('utf-8'))

    def push(self):
        return json.loads((self.ep / 'review' / '推送.json').read_text('utf-8'))

    def test_link_writes_push_file_and_warns_without_project(self):
        code, out, err = run('link', str(self.ep))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.push()['mode'], 'none')
        self.assertTrue(self.push()['setAt'])
        self.assertNotIn('还没有工程', out)
        (self.ep / 'project' / 'index.html').unlink()
        _, out, _ = run('link', str(self.ep))
        self.assertIn('还没有工程', out)

    def test_list_shows_open_comments_with_time_frame_and_how_to_reply(self):
        (self.ep / 'review' / 'frames').mkdir()
        (self.ep / 'review' / 'frames' / 'c2.jpg').write_bytes(b'\xff\xd8x')
        self.write(self.ep, comments=[self.comment('c1', 75.25, '换图', status='fixed'), self.comment('c2', 12.4, '字幕太快', frame='review/frames/c2.jpg')],
                   state='changes', submittedAt='2026-01-01T10:31:00Z', round=2)
        code, out, _ = run(str(self.ep))
        self.assertEqual(code, 0)
        self.assertIn('第 2 轮，用户点了“提交本轮修改”', out)
        self.assertIn('c2  [0:12.4]', out)
        self.assertIn(str(self.ep / 'review' / 'frames' / 'c2.jpg'), out)
        self.assertIn('已改、等用户确认 1 条', out)
        self.assertIn('review reply', out)
        code, out, _ = run(str(self.ep), '--json')
        self.assertEqual(json.loads(out)['comments'][0]['id'], 'c1')
        code, out, _ = run()
        self.assertIn('待改 1 条', out)

    def test_reply_marks_fixed_with_note_and_rejects_bad_input(self):
        self.write(self.ep, comments=[self.comment('c1', 1), self.comment('c2', 2)], state='changes', submittedAt='x')
        code, out, err = run('reply', str(self.ep), 'c1', 'c2', '--status', 'fixed', '--note', '放慢到 1.2 秒')
        self.assertEqual(code, 0, err)
        cs = self.data()['comments']
        self.assertEqual([c['status'] for c in cs], ['fixed', 'fixed'])
        self.assertEqual(cs[0]['reply'], '放慢到 1.2 秒')
        self.assertTrue(cs[0]['repliedAt'])
        self.assertEqual(run('reply', str(self.ep), 'c9')[0], 2)
        self.assertNotEqual(run('reply', str(self.ep), 'c1', '--status', 'confirmed')[0], 0)

    def test_alerts_for_status_and_next(self):
        self.write(self.ep, comments=[self.comment('c1', 1)], state='changes', submittedAt='2026-01-01T00:00:00Z')
        eps = [{'集': self.ep.name, '目录': self.ep}]
        alerts = kv.review_alerts(eps)
        self.assertEqual(len(alerts), 1)
        self.assertIn('1 条审片意见待处理', kv.alert_line(alerts[0]))
        run('reply', str(self.ep), 'c1', '--note', '改了')
        self.assertEqual(kv.review_alerts(eps), [])
        self.write(self.ep, comments=[self.comment('c1', 1, status='confirmed')], state='approved', submittedAt='y')
        self.assertIn('通过', kv.alert_line(kv.review_alerts(eps)[0]))

    def test_wait_returns_when_the_user_submits_and_times_out_otherwise(self):
        self.write(self.ep, comments=[self.comment('c1', 1)], state='changes', submittedAt='old')
        self.assertEqual(run('wait', str(self.ep), '--timeout', '0.6', '--interval', '0.2')[0], 3)

        def submit():
            time.sleep(0.4)
            self.write(self.ep, comments=[self.comment('c1', 1), self.comment('c2', 5, '新的')], state='changes', submittedAt='new')
        threading.Thread(target=submit).start()
        started = time.time()
        code, out, _ = run('wait', str(self.ep), '--timeout', '10', '--interval', '0.1')
        self.assertEqual(code, 0)
        self.assertLess(time.time() - started, 5)
        self.assertIn('c2  [0:05.0]', out)

    def test_notify_settings_from_config(self):
        kv.write_json(self.tmp / 'local' / 'config.json', {'review_notify': {'mode': 'command', 'command': ['notify-send', 'Kvideo']}})
        self.assertEqual(run('link', str(self.ep))[0], 0)
        self.assertEqual({k: v for k, v in self.push().items() if k != 'setAt'}, {'mode': 'command', 'command': ['notify-send', 'Kvideo']})
        with mock.patch.dict(os.environ, {'CMUX_WORKSPACE_ID': 'workspace:4'}):
            run('link', str(self.ep), '--notify', 'cmux')
        self.assertEqual({k: v for k, v in self.push().items() if k != 'setAt'}, {'mode': 'cmux', 'cmux': 'workspace:4'})
        kv.write_json(self.tmp / 'local' / 'config.json', {'review_notify': {'mode': 'command', 'command': 'rm -rf /'}})
        _, out, _ = run('link', str(self.ep))
        self.assertIn('有问题', out)
        self.assertEqual(self.push()['mode'], 'none')
        self.assertTrue(kv.notify_problem({'mode': 'push'}))
        self.assertFalse(kv.notify_problem({'mode': 'wait'}))

    def test_broken_file_is_left_alone(self):
        f = self.ep / 'review' / '意见.json'
        f.write_text('{"comments": [', 'utf-8')
        code, _, err = run('reply', str(self.ep), 'c1')
        self.assertNotEqual(code, 0)
        self.assertIn('写坏了', err)
        self.assertEqual(f.read_text('utf-8'), '{"comments": [')

    def test_time_format_matches_the_studio(self):
        self.assertEqual(kv.fmt_t(0), '0:00.0')
        self.assertEqual(kv.fmt_t(61.54), '1:01.5')
        self.assertEqual(kv.fmt_t(600), '10:00.0')
        self.assertEqual(kv.fmt_t(59.96), '1:00.0')
        self.assertEqual(kv.fmt_t(15.25), '0:15.3')


if __name__ == '__main__':
    unittest.main()
