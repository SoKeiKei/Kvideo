"""频道素材库（kv.py assets）和多个用户素材库（footage_library）的测试。只用标准库：python3 -m unittest discover -s tests

不碰真实的 local/、channels/、episodes/：每个测试把这些位置都换成临时目录。
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import kv  # noqa: E402
import kvconfig  # noqa: E402

REAL_TPL = TOOLS.parent / 'channels' / '_档案模板'


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = kv.main(list(args))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


def put(p, size=10, text=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    if text is not None:
        p.write_text(text, 'utf-8')
    else:
        p.write_bytes(b'x' * size)
    return p


def snapshot(root):
    return sorted((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob('*') if p.is_file())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-assets-test-')).resolve()
        self.patches = [mock.patch.object(kv, name, self.tmp / sub) for name, sub in
                        (('EPISODES', 'episodes'), ('CHANNELS', 'channels'), ('CFG_PATH', 'local/config.json'),
                         ('STATE_PATH', 'local/state.json'), ('ROOT', '.'))]
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith('KV_') and k != 'KV_CHANNEL'}
        self.patches.append(mock.patch.dict(os.environ, clean_env, clear=True))
        for p in self.patches:
            p.start()
        shutil.copytree(REAL_TPL, self.tmp / 'channels' / '_档案模板')
        kv.write_json(self.tmp / 'local' / 'config.json', {})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def channel(self, cid='demo'):
        kv.write_json(self.tmp / 'channels' / cid / 'profile.json', {'id': cid, '频道名': '测试频道'})
        return self.tmp / 'channels' / cid


class ParseIndexTest(unittest.TestCase):
    def test_columns_by_header_any_order_and_missing(self):
        text = '\n'.join([
            '# 索引', '说明文字',
            '| 用过的集 | 文件位置 | 内容（实际画面） |',
            '|:---|---|---:|',
            '| ep01、ep02 | `images/a.jpg` | 码头早上，有渔船 |',
            '| | [b](video/b.mp4) | 竖线\\|也能写 |',
            '|  |  | 没有位置的行跳过 |',
            '| — | <D:/素材/c.mp4> |',
            '',
            '| 其他表 | 不认 |', '|---|---|', '| x | y |',
            '',
            '| 路径 | 来源 | 备注 | 使用 |', '|---|---|---|---|', '| /abs/d.png | 网上 | CC0 | ep03; ep04 |',
        ])
        rows = kv.parse_asset_index(text)
        self.assertEqual([r['path'] for r in rows], ['images/a.jpg', 'video/b.mp4', 'D:/素材/c.mp4', '/abs/d.png'])
        self.assertEqual(rows[0]['used'], ['ep01', 'ep02'])
        self.assertEqual(rows[0]['desc'], '码头早上，有渔船')
        self.assertEqual(rows[1]['desc'], '竖线|也能写')
        self.assertEqual(rows[1]['used'], [])
        self.assertEqual(rows[2]['used'], [])  # “—”算没用过
        self.assertEqual(rows[2]['desc'], '')  # 行比表头短也不报错
        self.assertEqual((rows[3]['source'], rows[3]['note'], rows[3]['used']), ('网上', 'CC0', ['ep03', 'ep04']))

    def test_template_parses_to_empty(self):
        self.assertEqual(kv.parse_asset_index((REAL_TPL / '素材' / '素材索引.md').read_text('utf-8')), [])

    def test_garbage_does_not_raise(self):
        for t in ('', '|', '||||', '| 文件位置 |\n', 'just text\n| a |'):
            self.assertIsInstance(kv.parse_asset_index(t), list)


class AssetsReportTest(Base):
    def setUp(self):
        super().setUp()
        self.ch = self.channel()
        lib = self.ch / '素材'
        put(lib / 'images' / 'used.jpg', 100)
        put(lib / 'images' / 'unused.jpg', 300)
        put(lib / 'video' / 'old.mp4', 5000)
        put(lib / 'images' / 'stray.png', 700)       # 有文件没登记
        put(lib / '.DS_Store', 5)                     # 隐藏文件不算
        self.ext = put(self.tmp / 'footage' / '航拍' / 'big.mov', 9000)  # 素材库外的大文件，只记路径
        put(self.tmp / 'episodes' / 'demo' / 'ep01-码头' / 'README.md', text='- 频道：demo\n')
        put(self.tmp / 'episodes' / 'demo' / 'ep02-市场' / 'credits.md', text='| unused.jpg | 网上 | |\n')
        put(lib / '素材索引.md', text='\n'.join([
            '| 文件位置 | 内容（实际画面） | 来源 | 许可/备注 | 用过的集 |', '|---|---|---|---|---|',
            '| images/used.jpg | 码头全景 | 自拍 | | ep01 |',
            '| images/unused.jpg | 市场门口 | 网上 | 有水印 | |',
            '| video/old.mp4 | 老街航拍 | 自拍 | | ep09 |',          # 用过的集已经删了
            '| images/gone.jpg | 不存在的图 | | | ep01 |',
            f'| {self.ext} | 江面航拍 | 用户素材库 | | ep01 |',
        ]) + '\n')

    def test_report(self):
        before = snapshot(self.tmp)
        code, out, err = run('assets', 'demo')
        self.assertEqual(code, 0, err)
        self.assertEqual(snapshot(self.tmp), before)  # 只读
        unused = out.split('没有任何集用过的')[1].split('占空间最大')[0]
        self.assertIn('images/unused.jpg', unused)
        self.assertIn('ep02-市场 的 credits.md 提到了它', unused)
        self.assertIn('video/old.mp4', unused)
        self.assertIn('ep09 都已不在', unused)
        self.assertNotIn('used.jpg  ', unused.replace('unused.jpg', ''))
        self.assertNotIn('big.mov', unused)
        gone = out.split('文件找不到的')[1].split('索引没登记的')[0]
        self.assertIn('images/gone.jpg', gone)
        stray = out.split('索引没登记的')[1]
        self.assertIn('images/stray.png', stray)
        self.assertNotIn('.DS_Store', out)
        self.assertNotIn('素材索引.md  ', stray)
        big = out.split('占空间最大的前')[1].split('文件找不到')[0]
        self.assertLess(big.index('big.mov'), big.index('video/old.mp4'))
        self.assertIn('1 条在素材库外', out)
        self.assertIn('什么都没删', out)

    def test_top_limit_and_all_channels(self):
        code, out, _ = run('assets', '--top', '1')
        self.assertEqual(code, 0)
        self.assertIn('占空间最大的前 1 项', out)
        self.channel('other')
        code, out, _ = run('assets')
        self.assertIn('频道 other：还没有素材库', out)
        self.assertIn('assets init other', out)

    def test_index_with_bom_and_crlf(self):  # Windows 记事本存的
        idx = self.ch / '素材' / '素材索引.md'
        idx.write_bytes('\ufeff| 文件位置 | 用过的集 |\r\n|---|---|\r\n| images/used.jpg | ep01 |\r\n'.encode('utf-8'))
        data = kv.assets_scan('demo')
        self.assertEqual([(e['path'], e['alive']) for e in data['entries']], [('images/used.jpg', ['ep01'])])

    def test_unknown_channel(self):
        code, _, err = run('assets', 'nope')
        self.assertEqual(code, 2)
        self.assertIn('没有这个频道', err)


class CandidateTest(Base):
    def test_parse_used_strips_notes(self):
        self.assertEqual(kv.parse_used('ep01-码头、ep02-市场（候选）'), (['ep01-码头'], ['ep02-市场']))
        self.assertEqual(kv.parse_used('ep03（备注 误名、旧称）, ep04 (候选)'), (['ep03'], ['ep04']))
        self.assertEqual(kv.parse_used('—'), ([], []))

    def test_candidates_are_not_reported_unused(self):
        ch = self.channel()
        lib = ch / '素材'
        put(lib / 'video' / 'cand.mp4', 10)
        put(lib / 'video' / 'gone.mp4', 10)
        put(self.tmp / 'episodes' / 'demo' / 'ep01-码头' / 'README.md', text='- 频道：demo\n')
        put(lib / '素材索引.md', text='\n'.join([
            '| 文件位置 | 用过的集 |', '|---|---|',
            '| video/cand.mp4 | ep01-码头（候选） |',
            '| video/gone.mp4 | ep09（候选） |',
        ]) + '\n')
        code, out, err = run('assets', 'demo')
        self.assertEqual(code, 0, err)
        unused = out.split('没有任何集用过的')[1].split('只登记为候选')[0]
        self.assertNotIn('cand.mp4', unused)
        self.assertIn('gone.mp4', unused)
        self.assertIn('cand.mp4  候选：ep01-码头', out.split('只登记为候选')[1])

    def test_episode_prints_save_dirs(self):
        self.channel()
        ep = self.tmp / 'episodes' / 'demo' / 'ep01-码头'
        put(ep / 'README.md', text='- 频道：demo\n')
        code, out, err = run('episode', str(ep))
        self.assertEqual(code, 0, err)
        for sub in ('docs', 'images', 'video'):
            self.assertIn(str(self.tmp / 'channels' / 'demo' / '素材' / sub / 'ep01-码头'), out)


class AssetsInitTest(Base):
    def test_init_creates_and_never_overwrites(self):
        ch = self.channel()
        code, out, err = run('assets', 'init', 'demo')
        self.assertEqual(code, 0, err)
        idx = ch / '素材' / '素材索引.md'
        self.assertEqual(idx.read_text('utf-8'), (REAL_TPL / '素材' / '素材索引.md').read_text('utf-8'))
        self.assertTrue(all((ch / '素材' / s).is_dir() for s in ('docs', 'images', 'video')))
        idx.write_text('我自己写的索引\n', 'utf-8')
        put(ch / '素材' / 'images' / 'a.jpg', 3)
        before = snapshot(ch)
        code, out, _ = run('assets', 'init', 'demo')
        self.assertEqual(code, 0)
        self.assertIn('什么都没改', out)
        self.assertEqual(snapshot(ch), before)
        self.assertEqual(idx.read_text('utf-8'), '我自己写的索引\n')

    def test_init_rejects_unknown_and_single(self):
        self.assertEqual(run('assets', 'init', 'nope')[0], 2)
        self.assertEqual(run('assets', 'init', kv.SINGLE)[0], 2)
        self.assertFalse((self.tmp / 'channels' / 'nope').exists())

    def test_new_channel_gets_library_existing_gets_hint(self):
        f = put(self.tmp / 'new.json', text=json.dumps({'id': 'fresh', '频道名': '新号'}, ensure_ascii=False))
        code, _, err = run('channel', 'save', str(f))
        self.assertEqual(code, 0, err)
        self.assertTrue((self.tmp / 'channels' / 'fresh' / '素材' / '素材索引.md').is_file())
        self.assertTrue((self.tmp / 'channels' / 'fresh' / '经验.md').is_file())
        _, out, _ = run('channel', 'check', 'fresh')
        self.assertNotIn('assets init', out)
        self.channel('old')
        _, out, _ = run('channel', 'check', 'old')
        self.assertIn('assets init old', out)
        self.assertFalse((self.tmp / 'channels' / 'old' / '素材').exists())  # 已有频道不自动改


class FootageConfigTest(Base):
    def init(self, *sets):
        args = ['init']
        for s in sets:
            args += ['--set', s]
        with mock.patch.object(kv, 'ensure_agents_skills', return_value=''):
            return run(*args)

    def cfgfile(self):
        return json.loads((self.tmp / 'local' / 'config.json').read_text('utf-8'))

    def test_hint_until_asked(self):
        # init 不再催问素材库（推迟到阶段 2 第一次找素材时问），doctor 里如实显示问没问过
        code, out, err = self.init()
        self.assertEqual(code, 0, err)
        self.assertNotIn('footage_library', out)
        item = next(i for i in kv.check_env() if i['id'] == 'footage')
        self.assertIn('还没问过', item['详情'])
        self.assertIn('阶段 2', item['详情'])
        code, out, _ = self.init('footage_library=')
        self.assertEqual(self.cfgfile()['footage_library'], '')
        item = next(i for i in kv.check_env() if i['id'] == 'footage')
        self.assertEqual(item['详情'], '用户说没有')  # 说过“没有”就算问过了

    def test_single_multi_semicolon_append(self):
        a, b, c = (str(self.tmp / n) for n in ('a', 'b', 'c'))
        (self.tmp / 'a').mkdir()
        self.init(f'footage_library={a}')
        self.assertEqual(self.cfgfile()['footage_library'], a)  # 一个仍是字符串（旧写法）
        _, out, _ = self.init(f'footage_library={a}', f'footage_library={b}')
        self.assertEqual(self.cfgfile()['footage_library'], [a, b])
        self.assertIn('找不到', out)
        self.init(f'footage_library={a};{c}')
        self.assertEqual(self.cfgfile()['footage_library'], [a, c])
        self.init(f'footage_library+={b}', f'footage_library+={a}')
        self.assertEqual(self.cfgfile()['footage_library'], [a, c, b])
        self.assertEqual(self.init('music_library+=/x')[0], 2)

    def test_windows_style_paths_kept_whole(self):
        self.init('footage_library=D:\\素材\\航拍;E:\\图库')
        self.assertEqual(self.cfgfile()['footage_library'], ['D:\\素材\\航拍', 'E:\\图库'])

    def test_reading_old_and_new_forms(self):
        a = self.tmp / 'a'
        a.mkdir()
        kv.write_json(self.tmp / 'local' / 'config.json', {'footage_library': str(a)})
        self.assertEqual(kv.footage_libraries(), [a])
        kv.write_json(self.tmp / 'local' / 'config.json', {'footage_library': [str(a), str(self.tmp / 'b'), '']})
        self.assertEqual(kv.footage_libraries(), [a, self.tmp / 'b'])
        item = next(i for i in kv.check_env() if i['id'] == 'footage')
        self.assertFalse(item['ok'])
        self.assertIn('找不到', item['详情'])
        self.assertIn('（在）', item['详情'])
        with mock.patch.dict(os.environ, {'KV_FOOTAGE_LIBRARY': os.pathsep.join([str(a), str(a)])}):
            self.assertEqual(kv.footage_libraries(), [a, a])

    def test_kvconfig_cfg_list(self):
        cfgp = self.tmp / 'om.json'
        for value, want in (('/x', ['/x']), (['/x', '/y', ''], ['/x', '/y']), (None, [])):
            kv.write_json(cfgp, {} if value is None else {'footage_library': value, 'dev_mode': True, 'review_notify': {'mode': 'none'}})
            with mock.patch.object(kvconfig, '_CFG_PATH', cfgp), mock.patch.object(kvconfig, '_cache', None):
                self.assertEqual(kvconfig.cfg_list('footage_library'), want)
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    bad = kvconfig.check()  # 列表、开关、字典都不能让它崩
                self.assertEqual(bad, len(want))
                self.assertNotIn('dev_mode', out.getvalue())


if __name__ == '__main__':
    unittest.main()
