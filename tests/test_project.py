"""工程命令（kv.py project）和模板库（template.py）的测试。只用标准库：python3 -m unittest discover -s tests
不调引擎（引擎命令要装好 engine/ 才能跑，走查时手动验）；每个测试在临时目录里跑。
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import project  # noqa: E402
import template  # noqa: E402


def run(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fn(list(args))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


class ProjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-project-test-')).resolve()
        self.ep = self.tmp / 'episodes' / '单条影片' / '20260101-测试'
        self.ep.mkdir(parents=True)
        (self.ep / 'README.md').write_text('# 测试片（集卡）\n\n- 频道：单条影片\n- 工程：project/\n', 'utf-8')
        self.ps = [mock.patch.object(project, 'EPISODES', self.tmp / 'episodes'), mock.patch.object(project, 'ROOT', self.tmp)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_new_writes_vertical_project_with_timeline(self):
        code, out, err = run(project.main, 'new', str(self.ep), '--duration', '12')
        self.assertEqual(code, 0, err)
        html = (self.ep / 'project' / 'index.html').read_text('utf-8')
        self.assertIn('data-width="1080" data-height="1920"', html)
        self.assertIn('width: 1080px; height: 1920px', html)  # 样式和 data-* 一致
        self.assertIn('data-duration="12.0"', html)
        self.assertIn('window.__timelines["main"]', html)  # 引擎要求根合成登记时间线
        self.assertIn('<title>测试片</title>', html)
        self.assertTrue((self.ep / 'project' / 'hyperframes.json').is_file())
        self.assertNotEqual(run(project.main, 'new', str(self.ep))[0], 0)  # 已有工程不覆盖

    def test_new_refuses_non_episode(self):
        d = self.tmp / 'plain'
        d.mkdir()
        self.assertNotEqual(run(project.main, 'new', str(d))[0], 0)
        self.assertFalse((d / 'project').exists())

    def test_import_keeps_name_dedupes_and_renames_conflicts(self):
        run(project.main, 'new', str(self.ep))
        src = self.tmp / 'src'
        src.mkdir()
        (src / '片头.png').write_bytes(b'one')
        code, out, _ = run(project.main, 'import', str(self.ep), str(src / '片头.png'))
        self.assertEqual(code, 0)
        self.assertIn('assets/images/片头.png', out)
        run(project.main, 'import', str(self.ep), str(src / '片头.png'))  # 同内容：复用
        self.assertEqual(sorted(p.name for p in (self.ep / 'project' / 'assets' / 'images').iterdir()), ['片头.png'])
        (src / '片头.png').write_bytes(b'two')  # 同名不同内容：加 -2
        _, out, _ = run(project.main, 'import', str(self.ep), str(src / '片头.png'))
        self.assertIn('片头-2.png', out)
        self.assertEqual((self.ep / 'project' / 'assets' / 'images' / '片头-2.png').read_bytes(), b'two')

    def test_resolve_accepts_episode_or_project_dir(self):
        run(project.main, 'new', str(self.ep))
        self.assertEqual(project.resolve(str(self.ep))[1], self.ep / 'project')
        self.assertEqual(project.resolve(str(self.ep / 'project'))[1], self.ep / 'project')

    def test_export_refuses_to_overwrite(self):
        run(project.main, 'new', str(self.ep))
        out = self.tmp / '成片.mp4'
        out.write_bytes(b'confirmed')
        with mock.patch.object(project, 'hf', side_effect=AssertionError('不该渲染')):
            code, _, err = run(project.main, 'export', str(self.ep), '--out', str(out))
        self.assertNotEqual(code, 0)
        self.assertIn('不覆盖', err)
        self.assertEqual(out.read_bytes(), b'confirmed')


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-template-test-'))
        self.lib = self.tmp / 'library' / 'templates'
        local = self.lib / 'studio-demo' / 'source'
        (local / 'compositions').mkdir(parents=True)
        (local / 'index.html').write_text('<html>demo</html>', 'utf-8')
        (local / 'compositions' / 'a.html').write_text('a', 'utf-8')
        (local / 'preview.html').write_text('预览', 'utf-8')
        (self.lib / 'studio-demo' / 'meta.json').write_text(json.dumps({'name': 'Demo', 'summary': '演示用', 'width': 1080, 'height': 1920, 'editable': True}), 'utf-8')
        guide = self.lib / 'motion-guide' / 'source'
        (guide / 'assets').mkdir(parents=True)
        (guide / 'motion.md').write_text('# 数据叙事\n\n一段说明数字怎么滚动。\n', 'utf-8')
        (guide / 'assets' / 'reference-1.webp').write_bytes(b'img')
        (self.lib / 'motion-guide' / 'meta.json').write_text(json.dumps({'name': '数据叙事', 'summary': '一段说明数字怎么滚动。', 'width': 1920, 'height': 1080, 'editable': False}), 'utf-8')
        self.ps = [mock.patch.object(template, 'LIB', self.lib), mock.patch.object(template, 'ROOT', self.tmp)]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_search_finds_chinese_and_filters(self):
        _, out, _ = run(template.main, 'search', '数字', '--json')
        self.assertEqual([t['id'] for t in json.loads(out)], ['motion-guide'])
        _, out, _ = run(template.main, 'search', '--editable', '--json')
        self.assertEqual([t['id'] for t in json.loads(out)], ['studio-demo'])
        _, out, _ = run(template.main, 'search', '--size', '竖', '--json')
        self.assertEqual([t['id'] for t in json.loads(out)], ['studio-demo'])

    def test_use_into_episode_dir_goes_to_project_and_skips_preview(self):
        ep = self.tmp / 'ep'
        ep.mkdir()
        (ep / 'README.md').write_text('# 集卡\n', 'utf-8')
        code, out, err = run(template.main, 'use', 'studio-demo', str(ep))
        self.assertEqual(code, 0, err)
        self.assertTrue((ep / 'project' / 'index.html').is_file())
        self.assertTrue((ep / 'project' / 'compositions' / 'a.html').is_file())
        self.assertFalse((ep / 'project' / 'preview.html').exists())
        self.assertFalse((ep / 'index.html').exists())
        self.assertEqual(run(template.main, 'use', 'studio-demo', str(ep))[0], 2)  # 已有工程不覆盖

    def test_guide_template_writes_nothing(self):
        prj = self.tmp / 'prj'
        code, out, _ = run(template.main, 'use', 'motion-g', str(prj))  # id 只写开头
        self.assertEqual(code, 0)
        self.assertIn('动效参考', out)
        self.assertFalse(prj.exists())


if __name__ == '__main__':
    unittest.main()
