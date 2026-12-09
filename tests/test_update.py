"""更新包从打包到安装的测试（tools/pack.py + tools/update.py）。只用标准库：python3 -m unittest discover -s tests

全程在临时目录里：先建一个“作者仓库”（git），记 0.1.0 快照、改出 0.2.0、打更新包；
再建一份“使用者的安装”（没有 git，带随包清单），装这个包。不碰真实项目文件。
"""
import argparse
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kv  # noqa: E402
import kvsign  # noqa: E402
import pack  # noqa: E402
import service  # noqa: E402
import update  # noqa: E402

# 测试用的钥匙（固定种子，和真实发布钥匙无关）
RELEASE_SEED = bytes(range(32))
SERVICE_SEED = bytes(range(1, 33))
OTHER_SEED = bytes(range(2, 34))
MACHINE = 'ab' * 10
RELEASE_DATE = '2026-12-01'
TEST_KEYS = {'path': None}  # setUpClass 里写好的测试公钥文件


def credential(until='2027-03-01', machine=MACHINE, seed=SERVICE_SEED):
    return service.make_token({'v': 1, 'customer_id': 'C0001', 'customer': '测试工作室', 'tier': '基础',
                               'service_until': until, 'machine': machine, 'issued': '2026-12-01', 'contact': '微信 test'}, seed)

OLD_FILES = {
    'VERSION': '0.1.0\n',
    'docs/阶段/7-制作.md': '# 阶段 7：制作\n旧内容\n',
    'docs/说明.md': '# 说明\n第一版\n',
    'tools/x.py': 'print("v1")\n',
    '.claude/skills/kvideo-music/SKILL.md': '做完跑 kv.py next\n',
}
NEW_FILES = {  # 7-制作 改名成 5-制作，说明.md 改了，加了一个新工具和更新记录
    'VERSION': '0.2.0\n',
    'docs/阶段/5-制作.md': '# 阶段 5：制作\n新内容\n',
    'docs/说明.md': '# 说明\n第二版\n',
    'tools/x.py': 'print("v1")\n',
    'tools/新工具.py': 'print("new")\n',
    'docs/更新记录/0.2.0.md': '# 0.2.0\n阶段改名。\n',
    '.claude/skills/kvideo-music/SKILL.md': '做完回到阶段 5 接着做\n',
}


def write(root, files):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')


def quiet(fn, *a):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*a)
    return code, out.getvalue() + err.getvalue()


@contextlib.contextmanager
def patch_root(root):
    """把 kv / pack / update 的项目根目录临时换成 root。"""
    with mock.patch.object(kv, 'ROOT', root), mock.patch.object(kv, 'MANIFEST', root / '.kvideo' / 'manifest.json'), \
            mock.patch.object(kv, 'PACK_APPLIED', root / 'local' / '更新包改过的文件.json'), \
            mock.patch.object(pack, 'ROOT', root), mock.patch.object(pack, 'RELEASES', root / 'releases'), \
            mock.patch.object(update, 'ROOT', root), mock.patch.object(service, 'ROOT', root), \
            mock.patch.object(kvsign, 'KEYS_FILE', TEST_KEYS['path']), mock.patch.object(service, 'machine_hash', return_value=MACHINE), \
            mock.patch.object(kv, 'SKILL_SRC', root / '.claude' / 'skills'), mock.patch.object(kv, 'SKILL_DST', root / '.agents' / 'skills'):
        yield


@unittest.skipUnless(shutil.which('git'), '需要 git 才能模拟作者仓库')
class UpdateFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='kv-update-test-'))
        TEST_KEYS['path'] = cls.tmp / 'kvideo_keys.json'
        TEST_KEYS['path'].write_text(json.dumps({'release': [kvsign.public_key(RELEASE_SEED).hex()],
                                                 'service': [kvsign.public_key(SERVICE_SEED).hex()]}), encoding='utf-8')
        author = cls.tmp / 'author'
        author.mkdir()
        git = ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false']
        subprocess.run(['git', 'init', '-q'], cwd=author, check=True)
        write(author, OLD_FILES)
        subprocess.run(['git', 'add', '-A'], cwd=author, check=True)
        subprocess.run(git + ['commit', '-qm', 'v0.1.0'], cwd=author, check=True)
        with patch_root(author):
            code, out = quiet(pack.cmd_snapshot, argparse.Namespace(force=False))
            assert code == 0, out
            cls.manifest_010 = json.loads((author / 'releases' / 'manifest-0.1.0.json').read_text(encoding='utf-8'))
        (author / 'docs' / '阶段' / '7-制作.md').unlink()
        write(author, NEW_FILES)
        subprocess.run(['git', 'add', '-A'], cwd=author, check=True)
        subprocess.run(git + ['commit', '-qm', 'v0.2.0'], cwd=author, check=True)
        with patch_root(author):
            code, out = quiet(pack.cmd_update, argparse.Namespace(from_ver='0.1.0', out=str(cls.tmp / 'out'), date=RELEASE_DATE))
            assert code == 0, out
        cls.zip = cls.tmp / 'out' / 'kvideo-update-0.1.0-to-0.2.0.zip'
        cls.unsigned = cls.tmp / 'unsigned.zip'
        shutil.copy(cls.zip, cls.unsigned)
        pack.sign_zip(cls.zip, RELEASE_SEED)
        # 专属包：同样的内容，update.json 标 requires_service，再签名
        cls.service_zip = cls.tmp / 'service.zip'
        with zipfile.ZipFile(cls.unsigned) as src, zipfile.ZipFile(cls.service_zip, 'w') as z:
            for n in src.namelist():
                data = src.read(n)
                if n == 'update.json':
                    m = json.loads(data.decode('utf-8')); m['requires_service'] = True
                    data = json.dumps(m, ensure_ascii=False, indent=2).encode('utf-8')
                z.writestr(n, data)
        pack.sign_zip(cls.service_zip, RELEASE_SEED)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        """一份干净的 0.1.0 安装：系统文件、随包清单，外加使用者自己的 local/ 文件。"""
        self.user = Path(tempfile.mkdtemp(prefix='kv-user-', dir=self.tmp))
        write(self.user, OLD_FILES)
        write(self.user, {'local/用户偏好.md': '我的口味\n', '.kvideo/manifest.json': json.dumps(self.manifest_010, ensure_ascii=False)})
        self.set_credential(credential())

    def set_credential(self, token):
        write(self.user, {'local/服务/凭证.json': json.dumps({'凭证': token}, ensure_ascii=False)})

    def run_update(self, cmd, **kw):
        ns = argparse.Namespace(zip=str(kw.get('zip', self.zip)), json=False, overwrite=kw.get('overwrite'), handled=kw.get('handled'),
                                dry_run=kw.get('dry_run', False))
        with patch_root(self.user):
            return quiet(update.cmd_check if cmd == 'check' else update.cmd_apply, ns)

    def text(self, rel):
        return (self.user / rel).read_text(encoding='utf-8')

    def manifest(self):
        return json.loads(self.text('.kvideo/manifest.json'))

    def backups(self):
        return [p for p in (self.user / 'local' / '备份').rglob('*') if p.is_file()] if (self.user / 'local' / '备份').exists() else []

    # ---- 包本身 ----
    def test_package_lists_rename_as_delete_plus_add(self):
        meta = json.loads(zipfile.ZipFile(self.zip).read('update.json').decode('utf-8'))
        acts = {f['path']: f['action'] for f in meta['files']}
        self.assertEqual(acts.get('docs/阶段/7-制作.md'), 'delete')
        self.assertEqual(acts.get('docs/阶段/5-制作.md'), 'add')
        self.assertEqual(acts.get('docs/说明.md'), 'modify')
        self.assertNotIn('tools/x.py', acts)  # 没变的不进包
        self.assertFalse(any(p.startswith('releases/') for p in acts))

    # ---- 本机没改过 ----
    def test_clean_install_updates_everything(self):
        code, out = self.run_update('check')
        self.assertEqual(code, 0, out)
        self.assertIn('冲突 0 个', out)
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('VERSION').strip(), '0.2.0')
        self.assertFalse((self.user / 'docs/阶段/7-制作.md').exists())
        self.assertEqual(self.text('docs/阶段/5-制作.md'), NEW_FILES['docs/阶段/5-制作.md'])
        self.assertEqual(self.text('docs/说明.md'), NEW_FILES['docs/说明.md'])
        self.assertEqual(self.text('tools/新工具.py'), NEW_FILES['tools/新工具.py'])
        self.assertEqual(self.text('local/用户偏好.md'), '我的口味\n')  # 用户目录不动
        # 随包清单刷新到新版：和磁盘上的系统文件一一对得上，删掉的不在清单里
        mf = self.manifest()
        self.assertEqual(mf['version'], '0.2.0')
        self.assertNotIn('docs/阶段/7-制作.md', mf['files'])
        for rel, sha in mf['files'].items():
            self.assertEqual(kv.sha256_file(self.user / rel), sha, rel)
        with patch_root(self.user), mock.patch.object(kv, 'cfg', return_value=None):
            self.assertEqual(kv.modified_system_files(), [])
        # 被删和被覆盖的旧文件都有备份
        names = {p.name for p in self.backups()}
        self.assertIn('7-制作.md', names)
        self.assertIn('说明.md', names)
        self.assertTrue((self.user / 'local' / '更新记录' / '0.2.0.md').is_file())

    def test_git_install_pack_files_not_reported_as_user_changes(self):
        """从 git 装的（没有随包清单）装了更新包：体检不把包改的文件当成用户改动，用户再改才算。"""
        (self.user / '.kvideo' / 'manifest.json').unlink()
        for args in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', 'v1']):
            subprocess.run(['git', *args], cwd=self.user, check=True, capture_output=True)
        (self.user / '.gitignore').write_text('local/\n', encoding='utf-8')
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        rec = json.loads(self.text('local/更新包改过的文件.json'))
        self.assertIsNone(rec['docs/阶段/7-制作.md'])
        with patch_root(self.user), mock.patch.object(kv, 'cfg', return_value=None):
            self.assertEqual(kv.modified_system_files(), [])
            (self.user / 'docs/说明.md').write_text('用户又改了\n', encoding='utf-8')
            self.assertEqual(kv.modified_system_files(), ['docs/说明.md'])

    def test_dry_run_changes_nothing(self):
        before = {p: p.read_bytes() for p in self.user.rglob('*') if p.is_file()}
        code, out = self.run_update('apply', dry_run=True)
        self.assertEqual(code, 0, out)
        after = {p: p.read_bytes() for p in self.user.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_second_apply_is_noop(self):
        self.run_update('apply')
        code, out = self.run_update('check')
        self.assertEqual(code, 1)
        self.assertIn('不用再装', out)

    # ---- .agents/skills 是复制版（Windows 建不了链接时）----
    def make_skill_copy(self):
        dst = self.user / '.agents' / 'skills'
        shutil.copytree(self.user / '.claude' / 'skills', dst)
        (dst / kv.SKILL_COPY_MARK).write_text('副本\n', encoding='utf-8')
        return dst

    def test_skill_copy_refreshed_after_update(self):
        dst = self.make_skill_copy()
        with mock.patch('os.symlink', side_effect=OSError('no symlink')):  # 模拟 Windows
            code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        self.assertFalse(dst.is_symlink())
        self.assertEqual((dst / 'kvideo-music' / 'SKILL.md').read_text(encoding='utf-8'), '做完回到阶段 5 接着做\n')
        self.assertTrue((dst / kv.SKILL_COPY_MARK).exists())
        self.assertIn('skill 入口', out)
        with patch_root(self.user):
            self.assertTrue(kv.skills_in_sync()[0])

    def test_skill_copy_becomes_link_when_possible(self):
        self.make_skill_copy()
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        dst = self.user / '.agents' / 'skills'
        if dst.is_symlink():  # 能建链接的系统：直接改成链接
            self.assertEqual(dst.resolve(), (self.user / '.claude' / 'skills').resolve())
        self.assertEqual((dst / 'kvideo-music' / 'SKILL.md').read_text(encoding='utf-8'), '做完回到阶段 5 接着做\n')

    def test_stale_skill_copy_reported_by_doctor_check(self):
        self.make_skill_copy()
        with patch_root(self.user):
            self.assertTrue(kv.skills_in_sync()[0])
            (self.user / '.claude/skills/kvideo-music/SKILL.md').write_text('新内容\n', encoding='utf-8')
            ok, why = kv.skills_in_sync()
        self.assertFalse(ok)
        self.assertIn('对不上', why)

    def test_skill_link_untouched(self):
        dst = self.user / '.agents' / 'skills'
        dst.parent.mkdir()
        try:
            dst.symlink_to(Path('..') / '.claude' / 'skills', target_is_directory=True)
        except OSError:
            self.skipTest('这台机器建不了链接')
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        self.assertTrue(dst.is_symlink())
        self.assertNotIn('skill 入口', out)

    # ---- 本机改过 ----
    def test_modified_file_is_conflict_and_kept(self):
        (self.user / 'docs/说明.md').write_text('我自己改的\n', encoding='utf-8')
        code, out = self.run_update('check')
        self.assertIn('冲突：docs/说明.md', out)
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('docs/说明.md'), '我自己改的\n')  # 冲突文件不动
        self.assertEqual(self.text('docs/阶段/5-制作.md'), NEW_FILES['docs/阶段/5-制作.md'])  # 其余照装
        self.assertEqual(self.text('VERSION').strip(), '0.1.0')  # 有冲突没处理，版本号不升
        self.assertIn('还有 1 个冲突文件没动', out)

    def test_handled_conflict_finishes_update(self):
        (self.user / 'docs/说明.md').write_text('我自己改的\n', encoding='utf-8')
        self.run_update('apply')
        code, out = self.run_update('apply', handled=['docs/说明.md'])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('docs/说明.md'), '我自己改的\n')
        self.assertEqual(self.text('VERSION').strip(), '0.2.0')
        mf = self.manifest()
        self.assertEqual(mf['version'], '0.2.0')
        self.assertEqual(mf['files']['docs/说明.md'], kv.sha256_file(self.user / 'docs/说明.md'))  # 以用户版本为准，不再报改动

    def test_overwrite_conflict_backs_up_user_version(self):
        (self.user / 'docs/说明.md').write_text('我自己改的\n', encoding='utf-8')
        code, out = self.run_update('apply', overwrite=['docs/说明.md'])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('docs/说明.md'), NEW_FILES['docs/说明.md'])
        self.assertEqual(self.text('VERSION').strip(), '0.2.0')
        saved = [p for p in self.backups() if p.name == '说明.md']
        self.assertEqual([p.read_text(encoding='utf-8') for p in saved], ['我自己改的\n'])

    def test_modified_file_to_be_deleted_is_kept(self):
        (self.user / 'docs/阶段/7-制作.md').write_text('我在旧文档里加了东西\n', encoding='utf-8')
        code, out = self.run_update('check')
        self.assertIn('冲突：docs/阶段/7-制作.md', out)
        self.run_update('apply')
        self.assertEqual(self.text('docs/阶段/7-制作.md'), '我在旧文档里加了东西\n')
        self.assertTrue((self.user / 'docs/阶段/5-制作.md').is_file())

    # ---- 包不对 ----
    def test_wrong_version_refuses(self):
        (self.user / 'VERSION').write_text('0.0.9\n', encoding='utf-8')
        code, out = self.run_update('apply')
        self.assertEqual(code, 1)
        self.assertIn('0.0.9', out)
        self.assertTrue((self.user / 'docs/阶段/7-制作.md').exists())
        self.assertFalse((self.user / 'docs/阶段/5-制作.md').exists())

    def test_package_touching_user_dir_refuses(self):
        bad = self.tmp / 'bad.zip'
        meta = {'format': 1, 'from_version': '0.1.0', 'to_version': '0.2.0', 'notes': '更新说明.md',
                'files': [{'path': 'local/用户偏好.md', 'action': 'modify', 'old_sha256': None, 'new_sha256': update.sha_bytes(b'x')}]}
        with zipfile.ZipFile(bad, 'w') as z:
            z.writestr('update.json', json.dumps(meta))
            z.writestr('files/local/用户偏好.md', b'x')
        pack.sign_zip(bad, RELEASE_SEED)  # 签了名也不行：路径不允许
        ns = argparse.Namespace(zip=str(bad), json=False, overwrite=None, handled=None, dry_run=False)
        with patch_root(self.user):
            code, out = quiet(update.cmd_apply, ns)
        self.assertEqual(code, 1)
        self.assertIn('不可信', out)
        self.assertEqual(self.text('local/用户偏好.md'), '我的口味\n')

    def test_corrupted_blob_refuses(self):
        bad = self.tmp / 'corrupt.zip'
        with zipfile.ZipFile(self.zip) as src, zipfile.ZipFile(bad, 'w') as z:
            for n in src.namelist():
                data = src.read(n)
                z.writestr(n, b'tampered' if n == 'files/docs/说明.md' else data)
        ns = argparse.Namespace(zip=str(bad), json=False, overwrite=None, handled=None, dry_run=False)
        with patch_root(self.user):
            code, out = quiet(update.cmd_apply, ns)
        self.assertEqual(code, 1)
        self.assertIn('校验不对', out)
        self.assertEqual(self.text('VERSION').strip(), '0.1.0')

    # ---- 签名和服务期 ----
    def assert_refused(self, out, code, *words):
        self.assertEqual(code, 1, out)
        for w in words:
            self.assertIn(w, out)
        self.assertEqual(self.text('VERSION').strip(), '0.1.0')

    def test_package_carries_release_date(self):
        meta = json.loads(zipfile.ZipFile(self.zip).read('update.json').decode('utf-8'))
        self.assertEqual(meta['release_date'], RELEASE_DATE)
        self.assertIn('update.sig', zipfile.ZipFile(self.zip).namelist())

    def test_unsigned_package_refused(self):
        code, out = self.run_update('apply', zip=self.unsigned)
        self.assert_refused(out, code, '没有作者签名')

    def test_package_signed_by_other_key_refused(self):
        other = self.tmp / 'other-key.zip'
        shutil.copy(self.unsigned, other)
        pack.sign_zip(other, OTHER_SEED)
        code, out = self.run_update('apply', zip=other)
        self.assert_refused(out, code, '签名不对')

    def test_edited_manifest_refused(self):
        bad = self.tmp / 'edited.zip'
        with zipfile.ZipFile(self.zip) as src, zipfile.ZipFile(bad, 'w') as z:
            for n in src.namelist():
                data = src.read(n)
                z.writestr(n, data.replace(RELEASE_DATE.encode(), b'2020-01-01') if n == 'update.json' else data)
        code, out = self.run_update('apply', zip=bad)
        self.assert_refused(out, code, '签名不对')

    def test_edited_notes_refused(self):
        bad = self.tmp / 'notes.zip'
        with zipfile.ZipFile(self.zip) as src, zipfile.ZipFile(bad, 'w') as z:
            for n in src.namelist():
                z.writestr(n, '改过的说明'.encode() if n == '更新说明.md' else src.read(n))
        code, out = self.run_update('apply', zip=bad)
        self.assert_refused(out, code, '更新说明和签名对不上')

    def test_general_update_needs_no_credential(self):
        (self.user / 'local' / '服务' / '凭证.json').unlink()
        code, out = self.run_update('apply')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('VERSION').strip(), '0.2.0')

    def test_no_credential_refused(self):
        (self.user / 'local' / '服务' / '凭证.json').unlink()
        code, out = self.run_update('apply', zip=self.service_zip)
        self.assert_refused(out, code, '需要有效的服务凭证')

    def test_credential_for_other_machine_refused(self):
        self.set_credential(credential(machine='cd' * 10))
        code, out = self.run_update('apply', zip=self.service_zip)
        self.assert_refused(out, code, '不是这台电脑')

    def test_forged_credential_refused(self):
        self.set_credential(credential(seed=OTHER_SEED))
        code, out = self.run_update('apply', zip=self.service_zip)
        self.assert_refused(out, code, '签名不对')

    def test_service_ended_before_release_refused(self):
        self.set_credential(credential(until='2026-11-30'))
        code, out = self.run_update('apply', zip=self.service_zip)
        self.assert_refused(out, code, '已到期', '续期', '微信 test')

    def test_expired_service_still_gets_releases_from_its_period(self):
        self.set_credential(credential(until=RELEASE_DATE))  # 到期日 = 发布日：这一版是服务期内发布的
        code, out = self.run_update('apply', zip=self.service_zip)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.text('VERSION').strip(), '0.2.0')


if __name__ == '__main__':
    unittest.main()
