"""反馈（tools/feedback.py）的测试。不联网：服务器用假的。"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import feedback  # noqa: E402
import service  # noqa: E402


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='kv-feedback-test-'))
        (self.root / 'VERSION').write_text('0.3.0\n', encoding='utf-8')
        self.calls, self.server, self.token = [], {}, None
        self.patches = [mock.patch.object(service, 'ROOT', self.root),
                        mock.patch.object(service, 'call', side_effect=self.fake_call),
                        mock.patch.object(service, 'saved_token', side_effect=lambda: self.token)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def fake_call(self, path, data):
        self.calls.append((path, data))
        ans = self.server.get(path, service.ServerError('连不上服务器'))
        if isinstance(ans, Exception):
            raise ans
        return ans

    def test_dry_run_shows_everything_and_sends_nothing(self):
        ok, msg = feedback.send('剪辑台想要更多中文字体', '建议', contact='微信 abc', dry_run=True)
        self.assertTrue(ok)
        for part in ('建议', '微信 abc', 'Kvideo 0.3.0', '剪辑台想要更多中文字体', '匿名', '还没发'):
            self.assertIn(part, msg)
        self.assertEqual(self.calls, [])

    def test_send_records_and_list_shows_reply(self):
        self.server['/v1/feedback'] = {'ok': True, 'id': 7, 'token': 'tok7', 'customer': False}
        ok, msg = feedback.send('导出时报错：找不到引擎', '问题', title='导出报错')
        self.assertTrue(ok, msg)
        self.assertIn('#7', msg)
        sent = self.calls[-1][1]
        self.assertEqual((sent['kind'], sent['title'], sent['kvideo']), ('问题', '导出报错', '0.3.0'))
        self.assertNotIn('credential', sent)  # 没激活：匿名
        recs = json.loads((self.root / 'local' / '反馈' / '记录.json').read_text(encoding='utf-8'))
        self.assertEqual(recs[0]['token'], 'tok7')
        self.server['/v1/feedback/status'] = {'ok': True, 'items': [
            {'id': 7, 'status': '已处理', 'reply': '下个版本修好', 'replied_at': '2026-12-09T10:00:00'}]}
        ok, msg = feedback.status()
        self.assertTrue(ok)
        self.assertIn('已处理', msg)
        self.assertIn('下个版本修好', msg)
        self.assertEqual(self.calls[-1][1]['items'], [{'id': 7, 'token': 'tok7'}])

    def test_activated_sends_credential(self):
        self.token = 'KVC1.x.y'
        self.server['/v1/feedback'] = {'ok': True, 'id': 1, 'token': 't', 'customer': True}
        ok, msg = feedback.send('建议加一个转场', '需求')
        self.assertTrue(ok)
        self.assertEqual(self.calls[-1][1]['credential'], 'KVC1.x.y')
        self.assertIn('哪位客户', msg)

    def test_rejects_bad_input_and_reports_offline(self):
        self.assertFalse(feedback.send('短', '建议')[0])
        self.assertFalse(feedback.send('x' * 5001, '建议')[0])
        self.assertFalse(feedback.send('正常的一条反馈', '乱写')[0])
        ok, msg = feedback.send('正常的一条反馈', '建议')
        self.assertFalse(ok)
        self.assertIn('没发出去', msg)
        self.assertFalse((self.root / 'local' / '反馈' / '记录.json').exists())

    def test_list_without_records(self):
        self.assertIn('还没发过', feedback.status()[1])


if __name__ == '__main__':
    unittest.main()
