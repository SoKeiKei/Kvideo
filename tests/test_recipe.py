"""镜头配方（tools/recipe.py）的测试：每个配方装进工程时，内部元素名都要加上这一镜的前缀，
同一个配方在一条片里挂两次也不会撞名。只用标准库，不调引擎。"""
import re
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import recipe  # noqa: E402


class RecipeBakeTest(unittest.TestCase):
    def test_every_recipe_has_readme_preview_and_summary(self):
        for rid in recipe.recipes():
            d = recipe.RDIR / rid
            self.assertTrue((d / 'README.md').exists(), rid)
            readme = (d / 'README.md').read_text(encoding='utf-8')
            self.assertTrue((d / 'preview.jpg').exists() or '预览图待补' in readme, f'{rid} 缺 preview.jpg（暂缺要在 README 写“预览图待补”）')
            self.assertTrue(recipe.summary(rid), f'{rid} 的 README 缺“一句话：”')
            self.assertTrue(recipe.variables(rid), f'{rid} 没有变量声明')

    def test_ids_get_prefixed_when_renamed(self):
        for rid in recipe.recipes():
            text, _, _ = recipe.bake(rid, 'shotx', {}, size=(1080, 1920))
            self.assertIn('data-composition-id="shotx"', text, rid)
            self.assertNotIn(f'data-composition-id="{rid}"', text, rid)
            ids = re.findall(r'(?<![\w-])id="([\w-]+)"', text)
            bad = [i for i in ids if i != 'root' and not i.startswith('shotx-')]
            self.assertEqual(bad, [], f'{rid} 有元素名没加前缀（recipe.py bake 的前缀表要加上）：{bad}')
            # 脚本里用到的 '#xx-…' 选择器也都跟着改了
            sel = re.findall(r"'#([a-z]{2}-[\w-]+)'", text)   # 颜色 '#111' 不算
            # （没填素材时 bake 会删掉那个 <video>，指向它的选择器找不到元素，不算）
            self.assertEqual([s for s in sel if not s.startswith('shotx-') and f'id="{s}"' in text], [], rid)
            self.assertIn('data-width="1080" data-height="1920"', text, rid)


if __name__ == '__main__':
    unittest.main()
