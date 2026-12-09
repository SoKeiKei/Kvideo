"""完整安装包收文件的规则（tools/pack.py full）。只读真实仓库的 git 文件列表，不打包。"""
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import pack  # noqa: E402


@unittest.skipUnless(shutil.which('git') and (pack.ROOT / '.git').exists(), '需要在 git 仓库里')
class FullPackageFilesTest(unittest.TestCase):
    def setUp(self):
        self.files = pack.full_files()

    def test_ships_system_files_and_templates(self):
        for rel in ('VERSION', 'AGENTS.md', 'tools/kv.py', 'tools/kvideo_keys.json', 'docs/服务码.md', '.claude/skills/kvideo/SKILL.md'):
            self.assertIn(rel, self.files)
        self.assertTrue(any(f.startswith('styles/cn-') for f in self.files))
        self.assertTrue(any(f.startswith('channels/_档案模板/') for f in self.files))
        for rel in ('studio/server.ts', 'studio/web/zh.json', 'engine/package.json', 'engine/package-lock.json', 'library/parts/hyperframes.json'):
            self.assertIn(rel, self.files)
        if (pack.ROOT / 'library' / 'templates').is_dir():
            self.assertTrue(any(f.startswith('library/templates/') for f in self.files))

    def test_skips_dev_material(self):
        bad = [f for f in self.files if f.startswith(('tests/', 'releases/', 'dev/', 'local/', 'engine/node_modules/', '.agents/')) or f == '.gitignore']
        self.assertEqual(bad, [])

    def test_every_system_file_in_manifest_is_shipped(self):
        """清单里的每个系统文件都要在包里，否则客户那边 doctor 会报“系统文件被改/缺失”。"""
        missing = sorted(set(pack.tracked_system_files()) - set(self.files))
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
