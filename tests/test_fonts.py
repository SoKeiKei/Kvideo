"""字体库（tools/fonts.py）和配方换字体（recipe.py apply_fonts）的测试。只用标准库、不联网：换字用项目自带的字体。"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import fonts as F  # noqa: E402
import recipe  # noqa: E402


class CatalogTest(unittest.TestCase):
    def test_catalog_entries_are_complete(self):
        data = json.loads(F.CATALOG.read_text(encoding='utf-8'))['fonts']
        ids = [e['id'] for e in data]
        self.assertEqual(len(ids), len(set(ids)), '字体 id 重复')
        for e in data:
            for k in ('id', 'name', 'kind', 'tones', 'look', 'license', 'source'):
                self.assertTrue(e.get(k), f'{e.get("id")} 缺 {k}')
            self.assertIn(e['kind'], ('cn', 'en'), e['id'])
            self.assertRegex(e['id'], r'^[a-z0-9][a-z0-9-]*$')
            src = e['source']
            self.assertTrue('bundled' in src or 'npm' in src, e['id'])
            if 'bundled' in src:
                self.assertTrue((F.ROOT / src['bundled']).exists(), f'{e["id"]} 自带字体文件不存在')
            if 'npm' in src:
                self.assertTrue(src.get('dir') or src.get('file'), e['id'])
            if e.get('script'):
                self.assertEqual(e['kind'], 'en', f'{e["id"]} 连笔手写体只该是英文')

    def test_roles(self):
        self.assertEqual(F.role_family('标题'), 'KVHeavy')
        self.assertEqual(F.role_family('英文'), 'KVEn')
        self.assertEqual(F.role_family('KVSerif'), 'KVSerif')
        for fam in F.ROLES:
            self.assertIn(fam, F.DEFAULT_FACE)

    def test_doc_mentions_only_real_fonts(self):
        ids = set(F.load_catalog())
        doc = (F.ROOT / 'docs' / '字体.md').read_text(encoding='utf-8')
        for m in set(re.findall(r'`([a-z][a-z0-9-]+)`', doc)):
            self.assertIn(m, ids, f'docs/字体.md 提到的 {m} 不在字体清单里')


class ApplyFontsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.store = t / 'store'
        self.prj = t / 'project'
        (self.prj / 'assets' / 'fonts').mkdir(parents=True)
        self.patches = [mock.patch.object(F, 'STORE', self.store), mock.patch.object(F, 'MINE', self.store / '我的字体.json')]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_swap_title_font_in_recipe(self):
        text, _, _ = recipe.bake('huazi', 'a01', {}, size=(1080, 1920))
        self.assertIn("'KVHeavy'", text)
        done = []
        out = recipe.apply_fonts(text, self.prj, {'KVHeavy': 'source-han-serif'}, done)
        new = 'KVHeavy__source_han_serif'
        body = re.sub(r"@font-face\s*\{[^}]*\}", '', out)
        self.assertNotRegex(body, r"'KVHeavy'")                                  # 用到的地方都换成新名字
        self.assertIn(f"'{new}'", body)
        faces = re.findall(r"@font-face\s*\{[^}]*\}", out)
        new_faces = [f for f in faces if new in f]
        self.assertEqual(len(new_faces), 2, '应有一条兜底（原来的字体文件）+ 一条新字体')
        self.assertIn('assets/fonts/source-han-serif/', new_faces[1])            # 新字体在后，优先用
        self.assertTrue(any("'KVHeavy'" in f for f in faces), '原来的字体声明要保留')
        self.assertTrue((self.prj / 'assets' / 'fonts' / 'source-han-serif').is_dir())
        self.assertTrue(done and '标题' in done[0])

    def test_script_font_gets_casing_fix(self):
        fake = {'id': 'fake-script', 'name': 'Fake Script', 'kind': 'en', 'script': True}
        (self.store / 'fake-script').mkdir(parents=True)
        (self.store / 'fake-script' / 'x.woff2').write_bytes(b'0')
        cat = dict(F.load_catalog()); cat['fake-script'] = fake
        with mock.patch.object(F, 'load_catalog', return_value=cat):
            text, _, _ = recipe.bake('huazi', 'a02', {'sub': 'ROOMY FIT'}, size=(1080, 1920))
            out = recipe.apply_fonts(text, self.prj, {'KVEn': 'fake-script'}, [])
        self.assertIn("includes('KVEn__fake_script')", out)
        self.assertLess(out.index("includes('KVEn__fake_script')"), out.rindex('M.done('))

    def test_project_default_and_override(self):
        (self.prj / 'fonts.json').write_text(json.dumps({'KVHeavy': 'dyh', 'KVEn': 'anton'}), encoding='utf-8')
        ch = recipe.font_choice(self.prj, ['标题=source-han-serif', '英文=默认'])
        self.assertEqual(ch, {'KVHeavy': 'source-han-serif'})
        with self.assertRaises(SystemExit):
            recipe.font_choice(self.prj, ['标题=no-such-font'])


if __name__ == '__main__':
    unittest.main()
