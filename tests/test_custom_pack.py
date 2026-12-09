"""定制包从打包到安装、升级、卸载的测试（tools/pack.py custom + tools/update.py）。只用标准库。

全程在临时目录里，用测试钥匙签名，不碰真实项目文件。
"""
import argparse
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import custom_pack  # noqa: E402
import kv  # noqa: E402
import kvsign  # noqa: E402
import pack  # noqa: E402
import service  # noqa: E402
import update  # noqa: E402

RELEASE_SEED = bytes(range(32))
SERVICE_SEED = bytes(range(1, 33))
OTHER_SEED = bytes(range(2, 34))
MACHINE = 'ab' * 10


def quiet(fn, *a, **k):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = fn(*a, **k)
    return code, out.getvalue()


def credential(customer_id='C0001', vip_until=None):
    p = {'v': 1, 'customer_id': customer_id, 'customer': '测试工作室', 'machine': MACHINE, 'issued': '2026-12-01'}
    if vip_until:
        p['service_until'] = vip_until
    return service.make_token(p, SERVICE_SEED)


class CustomPackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-custompack-test-'))
        self.root = self.tmp / 'kvideo'
        self.root.mkdir()
        (self.root / 'VERSION').write_text('0.3.0\n', encoding='utf-8')
        keys = self.tmp / 'keys.json'
        keys.write_text(json.dumps({'release': [kvsign.public_key(RELEASE_SEED).hex()],
                                    'service': [kvsign.public_key(SERVICE_SEED).hex()]}), encoding='utf-8')
        self.patches = [mock.patch.object(kv, 'ROOT', self.root), mock.patch.object(service, 'ROOT', self.root),
                        mock.patch.object(kvsign, 'KEYS_FILE', keys), mock.patch.object(service, 'machine_hash', return_value=MACHINE),
                        mock.patch.object(kv, 'SKILL_SRC', self.root / '.claude' / 'skills'),
                        mock.patch.object(kv, 'SKILL_DST', self.root / '.agents' / 'skills')]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- 帮手 ----------
    def make(self, version, files, sign=RELEASE_SEED, **meta):
        src = self.tmp / f'src-{version}-{len(list(self.tmp.iterdir()))}'
        base = {'pack_id': 'acme-brand', 'name': 'ACME 品牌包', 'version': version, 'roots': ['styles/acme-brand/']}
        base.update(meta)
        (src / 'files').mkdir(parents=True)
        (src / 'pack.json').write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8')
        (src / '更新说明.md').write_text(f'# {version}\n', encoding='utf-8')
        for rel, text in files.items():
            p = src / 'files' / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding='utf-8')
        code, out = quiet(pack.cmd_custom, argparse.Namespace(src=str(src), out=str(self.tmp / 'out'), date='2026-12-08'))
        self.assertEqual(code, 0, out)
        z = self.tmp / 'out' / f"{base['pack_id']}-{version}.zip"
        if sign:
            pack.sign_zip(z, sign)
        return z

    def run_update(self, cmd, z=None, **kw):
        ns = argparse.Namespace(zip=str(z) if z else None, json=False, overwrite=kw.get('overwrite'), handled=None,
                                claim=kw.get('claim', False), dry_run=kw.get('dry_run', False))
        return quiet(update.cmd_check if cmd == 'check' else update.cmd_apply, ns)

    def activate(self, tok):
        ok, msg = service.activate(tok)
        self.assertTrue(ok, msg)

    def f(self, rel):
        return (self.root / rel).read_text(encoding='utf-8')

    V1 = {'styles/acme-brand/STYLE.md': '品牌 v1\n', 'styles/acme-brand/old.css': 'x{}\n'}
    V2 = {'styles/acme-brand/STYLE.md': '品牌 v2\n', 'styles/acme-brand/new.css': 'y{}\n'}

    # ---------- 用例 ----------
    def test_fresh_install_writes_files_and_ledger(self):
        z = self.make('1.0.0', self.V1)
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.f('styles/acme-brand/STYLE.md'), '品牌 v1\n')
        led = json.loads((self.root / 'local' / '专属包' / 'acme-brand.json').read_text(encoding='utf-8'))
        self.assertEqual(led['version'], '1.0.0')
        self.assertTrue((self.root / 'local' / '更新记录' / '专属包-acme-brand-1.0.0.md').is_file())
        code, out = quiet(custom_pack.cmd_list)
        self.assertIn('acme-brand 1.0.0', out)

    def test_unsigned_and_wrong_key_refused(self):
        for seed in (None, OTHER_SEED):
            z = self.make('1.0.0', self.V1, sign=seed)
            code, out = self.run_update('apply', z)
            self.assertEqual(code, 1)
            self.assertIn('签名', out)
            self.assertFalse((self.root / 'styles').exists())

    def test_upgrade_replaces_untouched_keeps_user_edit_and_deletes_dropped(self):
        self.run_update('apply', self.make('1.0.0', self.V1))
        (self.root / 'styles/acme-brand/STYLE.md').write_text('用户改过\n', encoding='utf-8')
        z2 = self.make('1.1.0', self.V2)
        code, out = self.run_update('check', z2)
        self.assertEqual(code, 0, out)
        self.assertIn('用户改过这个文件', out)
        code, out = self.run_update('apply', z2)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.f('styles/acme-brand/STYLE.md'), '用户改过\n')
        self.assertEqual(self.f('styles/acme-brand/new.css'), 'y{}\n')
        self.assertFalse((self.root / 'styles/acme-brand/old.css').exists())
        bak = list((self.root / 'local' / '备份').glob('专属包-acme-brand-1.1.0-*/styles/acme-brand/old.css'))
        self.assertEqual(len(bak), 1)

    def test_overwrite_conflict_backs_up_user_version(self):
        self.run_update('apply', self.make('1.0.0', self.V1))
        (self.root / 'styles/acme-brand/STYLE.md').write_text('用户改过\n', encoding='utf-8')
        code, out = self.run_update('apply', self.make('1.1.0', self.V2), overwrite=['styles/acme-brand/STYLE.md'])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.f('styles/acme-brand/STYLE.md'), '品牌 v2\n')
        bak = list((self.root / 'local' / '备份').glob('专属包-*/styles/acme-brand/STYLE.md'))
        self.assertEqual(bak[0].read_text(encoding='utf-8'), '用户改过\n')

    def test_existing_user_dir_needs_claim(self):
        (self.root / 'styles/acme-brand').mkdir(parents=True)
        (self.root / 'styles/acme-brand/mine.md').write_text('用户自己的\n', encoding='utf-8')
        z = self.make('1.0.0', self.V1)
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('--claim', out)
        code, out = self.run_update('apply', z, claim=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.f('styles/acme-brand/mine.md'), '用户自己的\n')

    def test_build_refuses_system_and_user_content_paths(self):
        for roots, files in ((['styles/cn-news/'], {'styles/cn-news/a.md': 'x'}),
                             (['tools/'], {'tools/x.py': 'x'}),
                             (['channels/acme/'], {'channels/acme/profile.json': '{}'}),
                             (['channels/acme/'], {'channels/acme/素材/a.png': 'x'}),
                             (['.claude/skills/kvideo-x/'], {'.claude/skills/kvideo-x/SKILL.md': 'x'}),
                             (['styles/acme-brand/'], {'styles/other/a.md': 'x'})):
            src = self.tmp / 'bad'
            shutil.rmtree(src, ignore_errors=True)
            (src / 'files').mkdir(parents=True)
            (src / 'pack.json').write_text(json.dumps({'pack_id': 'bad', 'version': '1.0.0', 'roots': roots}), encoding='utf-8')
            (src / '更新说明.md').write_text('x', encoding='utf-8')
            for rel, t in files.items():
                (src / 'files' / rel).parent.mkdir(parents=True, exist_ok=True)
                (src / 'files' / rel).write_text(t, encoding='utf-8')
            code, out = quiet(pack.cmd_custom, argparse.Namespace(src=str(src), out=str(self.tmp / 'out'), date=None))
            self.assertEqual(code, 1, (roots, files, out))

    def test_build_refuses_stale_style_manifest(self):
        import hashlib
        src = self.tmp / 'stale'
        sty = src / 'files' / 'styles' / 'acme-brand'
        sty.mkdir(parents=True)
        (src / 'pack.json').write_text(json.dumps({'pack_id': 'acme', 'version': '1.0.0', 'roots': ['styles/acme-brand/']}), encoding='utf-8')
        (src / '更新说明.md').write_text('x', encoding='utf-8')
        (sty / 'README.md').write_text('旧内容', encoding='utf-8')
        h = hashlib.sha256('旧内容'.encode()).hexdigest()
        (sty / 'motion-package.json').write_text(json.dumps({'files': [{'path': 'README.md', 'sha256': h}]}), encoding='utf-8')
        args = argparse.Namespace(src=str(src), out=str(self.tmp / 'out'), date=None)
        self.assertEqual(quiet(pack.cmd_custom, args)[0], 0)  # 清单对得上：能打
        (sty / 'README.md').write_text('改过了', encoding='utf-8')  # 改了文件没 lock
        code, out = quiet(pack.cmd_custom, args)
        self.assertEqual(code, 1)
        self.assertIn('README.md', out)
        self.assertIn('lock', out)
        (sty / 'motion-package.json').write_text(json.dumps({'files': [{'path': '../x', 'sha256': h}]}), encoding='utf-8')
        self.assertEqual(quiet(pack.cmd_custom, args)[0], 1)

    def test_tampered_signed_pack_with_bad_path_refused(self):
        z = self.make('1.0.0', self.V1, sign=None)
        bad = self.tmp / 'bad.zip'
        with zipfile.ZipFile(z) as s, zipfile.ZipFile(bad, 'w') as d:
            for n in s.namelist():
                data = s.read(n)
                if n == 'pack.json':
                    m = json.loads(data.decode('utf-8'))
                    m['roots'] = ['tools/']
                    m['files'][0]['path'] = 'tools/evil.py'
                    data = json.dumps(m).encode('utf-8')
                    d.writestr('files/tools/evil.py', s.read('files/styles/acme-brand/STYLE.md'))
                d.writestr(n, data)
        pack.sign_zip(bad, RELEASE_SEED)  # 就算是作者签的，路径不对也不装
        code, out = self.run_update('apply', bad)
        self.assertEqual(code, 1)
        self.assertFalse((self.root / 'tools/evil.py').exists())

    def test_for_list_checks_customer(self):
        z = self.make('1.0.0', self.V1, **{'for': ['C0001']})
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('激活', out)
        self.activate(credential('C0009'))
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('不在名单', out)
        self.activate(credential('C0001'))  # 只买定制，没开 VIP 也能装
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 0, out)

    def test_requires_vip(self):
        z = self.make('1.0.0', self.V1, requires_vip=True)
        self.activate(credential('C0001'))
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('没开 VIP', out)
        self.activate(credential('C0001', vip_until='2026-12-01'))  # VIP 在包发布前到期
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('到期', out)
        self.activate(credential('C0001', vip_until='2027-06-01'))
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 0, out)

    def test_older_version_and_min_kvideo_refused(self):
        self.run_update('apply', self.make('1.2.0', self.V1))
        code, out = self.run_update('apply', self.make('1.1.0', self.V2))
        self.assertEqual(code, 1)
        self.assertIn('不装旧版', out)
        code, out = self.run_update('apply', self.make('1.3.0', self.V2, min_kvideo='9.0.0'))
        self.assertEqual(code, 1)
        self.assertIn('9.0.0', out)

    def test_root_taken_by_other_pack_refused(self):
        self.run_update('apply', self.make('1.0.0', self.V1))
        z = self.make('1.0.0', {'styles/acme-brand/x.md': 'x'}, pack_id='other-pack')
        code, out = self.run_update('apply', z)
        self.assertEqual(code, 1)
        self.assertIn('已被定制包 acme-brand 占用', out)

    def test_remove_keeps_user_edits(self):
        self.run_update('apply', self.make('1.0.0', self.V1))
        (self.root / 'styles/acme-brand/STYLE.md').write_text('用户改过\n', encoding='utf-8')
        code, out = quiet(custom_pack.cmd_remove, 'acme-brand')
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / 'styles/acme-brand/old.css').exists())
        self.assertEqual(self.f('styles/acme-brand/STYLE.md'), '用户改过\n')
        self.assertFalse((self.root / 'local' / '专属包' / 'acme-brand.json').exists())

    def test_remove_cleans_empty_dirs(self):
        self.run_update('apply', self.make('1.0.0', {'styles/acme-brand/a/b.md': 'x'}))
        quiet(custom_pack.cmd_remove, 'acme-brand')
        self.assertFalse((self.root / 'styles/acme-brand').exists())

    def test_credential_without_vip_shows_state(self):
        self.activate(credential('C0001'))
        self.assertIn('没开 VIP', service.state()['说明'])


if __name__ == '__main__':
    unittest.main()
