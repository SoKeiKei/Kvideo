"""签名算法和服务凭证的测试（tools/kvsign.py、tools/service.py）。只用标准库：python3 -m unittest discover -s tests

全程在临时目录，用测试钥匙；不碰真实的 local/服务/ 和 tools/kvideo_keys.json。
"""
import json
import platform
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kvsign  # noqa: E402
import service  # noqa: E402

SERVICE_SEED = bytes(range(1, 33))
OTHER_SEED = bytes(range(2, 34))
MACHINE = '0123456789abcdef0123'
TODAY = date(2026, 12, 3)


def token(until='2027-03-03', machine=MACHINE, seed=SERVICE_SEED, **extra):
    return service.make_token({'v': 1, 'customer_id': 'C0001', 'customer': '测试工作室', 'tier': '基础',
                               'service_until': until, 'machine': machine, 'issued': '2026-12-03', **extra}, seed)


class Ed25519Test(unittest.TestCase):
    # RFC 8032 第 7.1 节测试向量 1、2
    VECTORS = [
        ('9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60',
         'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a', '',
         'e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b'),
        ('4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb',
         '3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c', '72',
         '92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00'),
    ]

    def test_rfc8032_vectors(self):
        for sk, pk, msg, sig in self.VECTORS:
            seed, msg, sig, pk = bytes.fromhex(sk), bytes.fromhex(msg), bytes.fromhex(sig), bytes.fromhex(pk)
            self.assertEqual(kvsign.public_key(seed), pk)
            self.assertEqual(kvsign.sign(seed, msg), sig)
            self.assertTrue(kvsign.verify(pk, msg, sig))

    def test_rejects_tampering(self):
        seed = bytes(range(32))
        pk, sig = kvsign.public_key(seed), kvsign.sign(seed, '服务凭证'.encode())
        self.assertTrue(kvsign.verify(pk, '服务凭证'.encode(), sig))
        self.assertFalse(kvsign.verify(pk, '服务凭证!'.encode(), sig))
        self.assertFalse(kvsign.verify(pk, '服务凭证'.encode(), sig[:-1] + bytes([sig[-1] ^ 1])))
        self.assertFalse(kvsign.verify(kvsign.public_key(OTHER_SEED), '服务凭证'.encode(), sig))
        self.assertFalse(kvsign.verify(pk, b'x', b'short'))


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='kv-service-test-'))
        keys = self.root / 'keys.json'
        keys.write_text(json.dumps({'service': [kvsign.public_key(SERVICE_SEED).hex()]}), encoding='utf-8')
        self.patches = [mock.patch.object(service, 'ROOT', self.root), mock.patch.object(kvsign, 'KEYS_FILE', keys),
                        mock.patch.object(service, 'machine_hash', return_value=MACHINE),
                        mock.patch.object(service, 'call', side_effect=self.fake_call)]  # 测试不联网
        self.calls = []
        self.server = {}  # 路径 → 回答（dict）或 ServerError
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def activate(self, tok):
        return service.activate(tok, today=TODAY)

    def fake_call(self, path, data, timeout=None):
        self.calls.append((path, data))
        ans = self.server.get(path, service.ServerError('连不上服务器'))
        if isinstance(ans, Exception):
            raise ans
        return ans

    def test_update_hint_daily_and_quiet(self):
        from datetime import datetime, timedelta
        t0 = datetime(2026, 12, 8, 9, 0)
        self.assertEqual(service.update_hint({}, now=t0), [])  # 没激活：不联网
        self.assertEqual(self.calls, [])
        (self.root / 'VERSION').write_text('0.3.0\n', encoding='utf-8')
        self.assertTrue(self.activate(token())[0])
        self.assertEqual(service.update_hint({}, now=t0), [])  # 连不上：不报错，空
        n = len(self.calls)
        self.assertEqual(service.update_hint({}, now=t0 + timedelta(minutes=30)), [])  # 1 小时内不再试
        self.assertEqual(len(self.calls), n)
        self.server['/v1/check'] = {'ok': True, 'items': [
            {'kind': 'custom', 'pack_id': 'acme', 'name': '某风格', 'version': '1.0.1'},
            {'kind': 'vip-update', 'from_version': '0.3.0', 'to_version': '0.3.1'}]}
        hint = service.update_hint({'acme': '1.0.0'}, now=t0 + timedelta(hours=2))
        self.assertEqual(len(hint), 2)
        self.assertIn('1.0.0 → 1.0.1', hint[0])
        self.assertIn('0.3.0 → 0.3.1', hint[1])
        n = len(self.calls)
        # 当天再开工用缓存，不联网；装好了就不再提醒
        self.assertEqual(len(service.update_hint({'acme': '1.0.1'}, now=t0 + timedelta(hours=5))), 1)
        self.assertEqual(len(self.calls), n)
        with mock.patch.dict('os.environ', {'KV_NO_UPDATE_CHECK': '1'}):
            self.assertEqual(service.update_hint({}, now=t0 + timedelta(days=2)), [])
        self.assertEqual(len(self.calls), n)
        service.update_hint({}, now=t0 + timedelta(days=1))  # 过了一天再问
        self.assertEqual(len(self.calls), n + 1)

    def test_notices_unread_show_and_edit(self):
        from datetime import datetime
        t0 = datetime(2026, 12, 8, 9, 0)
        self.assertFalse(service.notices_cmd({})[0])  # 没激活：没有公告
        self.assertTrue(self.activate(token())[0])
        n1 = {'id': 1, 'title': '音效包', 'body': '网盘：https://pan.example/x 提取码 abcd', 'created': '2026-12-08T09:00:00', 'updated': '2026-12-08T09:00:00'}
        n2 = {'id': 2, 'title': '春节放假', 'body': '2 月 1 日到 7 日回复慢', 'created': '2026-12-08T09:00:00', 'updated': '2026-12-08T09:00:00'}
        self.server['/v1/check'] = {'ok': True, 'items': [], 'notices': [n1, n2]}
        service.update_hint({}, now=t0)
        self.assertEqual([n['id'] for n in service.unread_notices()], [1, 2])
        ok, msg = service.notices_cmd({}, 'show', 1)
        self.assertTrue(ok)
        self.assertIn('提取码 abcd', msg)
        self.assertEqual([n['id'] for n in service.unread_notices()], [2])
        self.assertIn('没读过', service.notices_cmd({})[1])  # list 联网刷新，#2 还没读
        self.assertTrue(service.notices_cmd({}, 'read', None)[0])
        self.assertEqual(service.unread_notices(), [])
        self.assertFalse(service.notices_cmd({}, 'show', 9)[0])
        # 作者改了 #1 的正文（换了链接）：重新算没读过
        self.server['/v1/check'] = {'ok': True, 'items': [], 'notices': [{**n1, 'body': '新链接', 'updated': '2026-12-09T10:00:00'}, n2]}
        service.notices_cmd({})
        self.assertEqual([n['id'] for n in service.unread_notices()], [1])
        # 连不上：用存下的，注明
        self.server.pop('/v1/check')
        ok, msg = service.notices_cmd({})
        self.assertTrue(ok)
        self.assertIn('没连上', msg)
        self.assertIn('音效包', msg)

    def test_not_activated(self):
        st = service.state(TODAY)
        self.assertEqual(st['状态'], '未激活')
        self.assertIn('当前功能照常用', st['说明'])

    def test_activate_and_states(self):
        ok, msg = self.activate(token())
        self.assertTrue(ok, msg)
        self.assertIn('已激活', msg)
        self.assertEqual(service.state(date(2027, 2, 20))['状态'], '快到期')
        self.assertIn('还有 11 天', service.state(date(2027, 2, 20))['说明'])
        expired = service.state(date(2027, 3, 4))
        self.assertEqual(expired['状态'], '已到期')
        self.assertIn('照常用', expired['说明'])

    def test_token_survives_line_breaks_from_chat(self):
        tok = token()
        ok, msg = self.activate(tok[:100] + '\n  ' + tok[100:] + '\n')
        self.assertTrue(ok, msg)

    def test_activate_from_file(self):
        f = self.root / '凭证.txt'
        f.write_text(token(), encoding='utf-8')
        self.assertTrue(self.activate(str(f))[0])

    def test_refuses_other_machine_forgery_and_garbage(self):
        ok, msg = self.activate(token(machine='f' * 20))
        self.assertFalse(ok)
        self.assertIn('另一台电脑', msg)
        ok, msg = self.activate(token(seed=OTHER_SEED))
        self.assertFalse(ok)
        self.assertIn('签名不对', msg)
        self.assertFalse(self.activate('KVC1.abc')[0])
        self.assertFalse(service.cred_path().exists())

    def test_service_code_activates_online(self):
        self.server['/v1/activate'] = {'ok': True, 'credential': token()}
        ok, msg = self.activate('kv-ab12-cd34-ef56-gh78 ')
        self.assertTrue(ok, msg)
        path, data = self.calls[0]
        self.assertEqual(data['code'], 'KV-AB12-CD34-EF56-GH78')
        self.assertEqual(data['machine'], MACHINE)
        self.assertNotIn(platform.node(), json.dumps(data, ensure_ascii=False))  # 不发电脑名（常带人名）
        self.assertEqual(service.state(TODAY)['状态'], '已激活')

    def test_service_code_offline_or_refused(self):
        ok, msg = self.activate('KV-AB12-CD34-EF56-GH78')
        self.assertFalse(ok)
        self.assertIn('连不上', msg)
        self.server['/v1/activate'] = service.ServerError('服务码不对')
        ok, msg = self.activate('KV-AB12-CD34-EF56-GH78')
        self.assertIn('服务码不对', msg)
        self.assertFalse(service.cred_path().exists())

    def test_check_online_swaps_new_credential(self):
        self.activate(token())
        self.server['/v1/check'] = {'ok': True, 'items': [], 'credential': token(until='2027-09-01')}
        r = service.check_online({'acme': '1.0.0'})
        self.assertEqual(self.calls[-1][1]['packs'], {'acme': '1.0.0'})
        self.assertTrue(r['credential_updated'])
        self.assertEqual(service.state(TODAY)['内容']['service_until'], '2027-09-01')

    def test_check_online_needs_activation(self):
        with self.assertRaises(service.ServerError):
            service.check_online({})

    def test_renewal_keeps_old_copy(self):
        self.activate(token())
        self.activate(token(until='2027-06-03'))
        self.assertEqual(service.state(TODAY)['内容']['service_until'], '2027-06-03')
        self.assertEqual(len(list(service.cred_path().parent.glob('凭证-旧-*.json'))), 1)

    def test_release_check_uses_release_date(self):
        self.assertIn('需要有效的服务凭证', service.release_check('2026-12-01', TODAY))
        self.activate(token(until='2027-03-03', contact='微信 test'))
        self.assertIsNone(service.release_check('2027-03-03', date(2027, 5, 1)))  # 服务期内发布的，过期后也能装
        why = service.release_check('2027-03-04', date(2027, 5, 1))
        self.assertIn('续期', why)
        self.assertIn('微信 test', why)
        self.assertIn('不可信', service.release_check(None, TODAY))

    def test_deactivate(self):
        self.activate(token())
        ok, msg = service.deactivate()  # 连不上服务器：什么都不动，联网后再解绑
        self.assertFalse(ok)
        self.assertIn('联网', msg)
        self.assertEqual(service.state(TODAY)['状态'], '已激活')

    def test_deactivate_online_releases(self):
        self.activate(token())
        self.server['/v1/deactivate'] = {'ok': True}
        ok, msg = service.deactivate()
        self.assertTrue(ok)
        self.assertIn('名额已释放', msg)
        self.assertFalse(service.deactivate()[0])

    def test_machine_code_round_trip(self):
        shown = service.show_machine(MACHINE)
        self.assertTrue(shown.startswith('M-'))
        for s in (shown, shown.lower(), shown.replace('-', ''), MACHINE):
            self.assertEqual(service.norm_machine(s), MACHINE)
        self.assertIsNone(service.norm_machine('M-XYZ'))


if __name__ == '__main__':
    unittest.main()
