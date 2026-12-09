"""从 git 更新（tools/git_update.py）的测试：本地建一个“上游”仓库模拟 GitHub，不联网。"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import git_update  # noqa: E402

ENV = ['-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false']


def git(cwd, *a):
    return subprocess.run(['git', *ENV, *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


@unittest.skipUnless(shutil.which('git'), '没装 git')
class GitUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-gitupd-test-'))
        self.src = self.tmp / 'src'
        self.src.mkdir()
        git(self.src, 'init', '-q', '-b', 'main')
        self.write(self.src, 'VERSION', '0.3.0\n')
        self.write(self.src, 'docs/a.md', '旧\n')
        self.write(self.src, 'tools/b.py', 'x = 1\n')
        self.write(self.src, '.gitignore', 'local/\n')
        self.commit(self.src, '0.3.0')
        git(self.tmp, 'clone', '-q', str(self.src), 'user')
        self.user = self.tmp / 'user'
        self.write(self.user, 'local/config.json', '{}')  # 用户自己的东西

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, root, rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def commit(self, root, msg):
        git(root, 'add', '-A')
        git(root, 'commit', '-q', '-m', msg)

    def release(self):
        self.write(self.src, 'VERSION', '0.3.1\n')
        self.write(self.src, 'docs/a.md', '新\n')
        self.write(self.src, 'docs/更新记录/0.3.1.md', '修了导出\n')
        self.write(self.src, 'templates/new.md', '新模板\n')
        self.commit(self.src, '0.3.1 修导出')

    def test_up_to_date(self):
        r = git_update.check(self.user)
        self.assertEqual((r['behind'], r['current']), (0, '0.3.0'))

    def test_check_then_pull_clean(self):
        self.release()
        self.write(self.user, 'tools/b.py', 'x = 2\n')  # 用户改了上游没动的文件：不算冲突，保留
        r = git_update.check(self.user)
        self.assertEqual((r['behind'], r['latest'], r['notes']), (1, '0.3.1', '修了导出'))
        self.assertEqual(r['conflicts'], [])
        self.assertIn('0.3.1 修导出', r['log'][0])
        ok, r = git_update.pull(self.user)
        self.assertTrue(ok)
        self.assertEqual((self.user / 'VERSION').read_text(encoding='utf-8'), '0.3.1\n')
        self.assertEqual((self.user / 'tools/b.py').read_text(encoding='utf-8'), 'x = 2\n')
        self.assertTrue((self.user / 'local/config.json').exists())

    def test_conflict_blocks_pull(self):
        self.release()
        self.write(self.user, 'docs/a.md', '用户改的\n')
        ok, r = git_update.pull(self.user)
        self.assertFalse(ok)
        self.assertEqual(r['conflicts'], ['docs/a.md'])
        self.assertEqual((self.user / 'VERSION').read_text(encoding='utf-8'), '0.3.0\n')
        self.assertEqual((self.user / 'docs/a.md').read_text(encoding='utf-8'), '用户改的\n')

    def test_same_as_upstream_is_not_conflict(self):
        """装过同一版的 VIP 升级包：本机文件已经和上游一样，直接更新过去。"""
        self.release()
        for rel, text in (('VERSION', '0.3.1\n'), ('docs/a.md', '新\n'), ('templates/new.md', '新模板\n')):
            self.write(self.user, rel, text)
        ok, r = git_update.pull(self.user)
        self.assertTrue(ok, r)
        self.assertEqual(sorted(r['same']), ['VERSION', 'docs/a.md', 'templates/new.md'])
        self.assertEqual(git(self.user, 'status', '--porcelain'), '')

    def test_vip_pack_files_follow_upstream_when_it_catches_up(self):
        """装过 VIP 升级包（内容和 GitHub 最终版有差别）：GitHub 版本追上后以上游为准。"""
        import hashlib, json
        self.release()
        self.write(self.user, 'VERSION', '0.3.1\n')
        self.write(self.user, 'docs/a.md', 'VIP 版\n')
        rec = {r: hashlib.sha256((self.user / r).read_bytes()).hexdigest() for r in ('VERSION', 'docs/a.md')}
        self.write(self.user, 'local/更新包改过的文件.json', json.dumps(rec))
        ok, r = git_update.pull(self.user)
        self.assertTrue(ok, r)
        self.assertEqual(r['by_pack'], ['docs/a.md'])
        self.assertEqual((self.user / 'docs/a.md').read_text(encoding='utf-8'), '新\n')

    def test_local_newer_than_github_waits(self):
        import hashlib, json
        self.release()
        self.write(self.user, 'VERSION', '0.4.0\n')
        self.write(self.user, 'local/更新包改过的文件.json', json.dumps({'VERSION': hashlib.sha256(b'0.4.0\n').hexdigest()}))
        ok, r = git_update.pull(self.user)
        self.assertFalse(ok)
        self.assertTrue(r['local_newer'])
        self.assertEqual((self.user / 'VERSION').read_text(encoding='utf-8'), '0.4.0\n')

    def test_local_commit_blocks_pull(self):
        self.release()
        self.write(self.user, 'tools/b.py', 'x = 3\n')
        self.commit(self.user, '自己改的')
        ok, r = git_update.pull(self.user)
        self.assertFalse(ok)
        self.assertEqual(r['ahead'], 1)

    def test_not_git_install(self):
        shutil.rmtree(self.user / '.git')
        with self.assertRaises(git_update.GitError):
            git_update.check(self.user)


if __name__ == '__main__':
    unittest.main()
