"""入口命令的测试：init 写配置和装引擎、repair 用安装包还原、done 标记完成/搁置、status 给用户的阶段短句。
只用标准库：python3 -m unittest discover -s tests。每个测试都在临时目录里跑，不碰真实的 local/、episodes/、用户目录。
"""
import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import kv  # noqa: E402


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = kv.main(list(args))
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-entry-test-'))
        self.root = self.tmp / 'kvideo'
        (self.root / 'templates').mkdir(parents=True)
        shutil.copytree(TOOLS.parent / 'templates' / 'episode', self.root / 'templates' / 'episode')
        self.home = self.tmp / 'home'
        self.home.mkdir()
        patches = {'ROOT': self.root, 'CFG_PATH': self.root / 'local' / 'config.json', 'STATE_PATH': self.root / 'local' / 'state.json',
                   'CHANNELS': self.root / 'channels', 'EPISODES': self.root / 'episodes', 'MANIFEST': self.root / '.kvideo' / 'manifest.json',
                   'SKILL_SRC': self.root / '.claude' / 'skills', 'SKILL_DST': self.root / '.agents' / 'skills'}
        self.ps = [mock.patch.object(kv, k, v) for k, v in patches.items()]
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in self.ps:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class InitTest(Base):
    def test_init_writes_config(self):
        with mock.patch.object(kv, 'HF_BIN', self.root / 'engine' / 'missing.mjs'), mock.patch.object(kv, 'ensure_agents_skills', return_value=''):
            code, out, _ = run('init')
        self.assertEqual(code, 0)
        self.assertTrue((self.root / 'local' / 'config.json').is_file())
        self.assertIn('init --engine', out)  # 引擎没装时告诉用户怎么装

    def test_init_engine_calls_installer(self):
        with mock.patch.object(kv, 'install_engine', return_value=(True, '引擎装好了')) as inst, \
                mock.patch.object(kv, 'ensure_agents_skills', return_value=''):
            code, out, _ = run('init', '--engine')
        self.assertEqual(code, 0)
        inst.assert_called_once()
        self.assertIn('引擎装好了', out)


class RepairZipTest(Base):
    def test_restore_from_install_zip(self):
        docs = self.root / 'docs'
        docs.mkdir()
        files = {'docs/分工.md': '原文\n', 'docs/汇报写法.md': '写法\n'}
        zpath = self.tmp / 'Kvideo-0.1.0.zip'
        with zipfile.ZipFile(zpath, 'w') as z:
            for rel, txt in files.items():
                (self.root / rel).write_text(txt, 'utf-8')
                z.writestr('Kvideo/' + rel, txt.encode('utf-8'))
        (self.root / '.kvideo').mkdir()
        kv.write_json(kv.MANIFEST, {'version': '0.1.0', 'files': {r: hashlib.sha256(t.encode()).hexdigest() for r, t in files.items()}})
        (docs / '分工.md').write_text('被改了\n', 'utf-8')
        (docs / '汇报写法.md').unlink()
        code, out, _ = run('repair')
        self.assertEqual(code, 0)
        self.assertIn('--from', out)
        self.assertEqual((docs / '分工.md').read_text('utf-8'), '被改了\n')  # 没给包不动
        code, out, _ = run('repair', '--from', str(zpath), '--yes')
        self.assertEqual(code, 0, out)
        self.assertEqual((docs / '分工.md').read_text('utf-8'), '原文\n')
        self.assertEqual((docs / '汇报写法.md').read_text('utf-8'), '写法\n')
        bak = list((self.root / 'local' / '备份').rglob('分工.md'))
        self.assertEqual(bak[0].read_text('utf-8'), '被改了\n')

    def test_wrong_version_zip_is_refused(self):
        (self.root / 'docs').mkdir()
        (self.root / 'docs' / 'a.md').write_text('改过', 'utf-8')
        (self.root / '.kvideo').mkdir()
        kv.write_json(kv.MANIFEST, {'version': '0.1.0', 'files': {'docs/a.md': hashlib.sha256(b'v1').hexdigest()}})
        zpath = self.tmp / 'old.zip'
        with zipfile.ZipFile(zpath, 'w') as z:
            z.writestr('docs/a.md', b'v0')
        code, _, err = run('repair', '--from', str(zpath), '--yes')
        self.assertEqual(code, 1)
        self.assertIn('docs/a.md', err)
        self.assertEqual((self.root / 'docs' / 'a.md').read_text('utf-8'), '改过')


class DoneTest(Base):
    def test_shelve_then_done(self):
        with mock.patch.object(kv, 'check_env', return_value=[]), mock.patch.object(kv, 'review_alerts', return_value=[]):
            run('new', '测试片', '--single')
            ep = next((self.root / 'episodes' / kv.SINGLE).iterdir())
            card = ep / 'README.md'
            card.write_text(card.read_text('utf-8').replace('当前阶段：1 建工程', '当前阶段：5 制作（第 26 轮改完，剪辑台第 72 版，草稿在 /x/y.mp4）'), 'utf-8')
            self.assertIn('上次做到“5 制作”', kv.compute()['下一步']['对用户说'])
            code, _, _ = run('done', str(ep), '--shelve', '--note', '先放着')
            self.assertEqual(code, 0)
            text = card.read_text('utf-8')
            self.assertIn('当前阶段：搁置（停在：5 制作）', text)
            self.assertIn('搁置：先放着', text)
            st = kv.compute()
            self.assertEqual(st['进行中的集'], [])
            self.assertEqual(st['搁置的集'], [ep.name])
            run('done', str(ep))
            self.assertEqual(kv.card_field(card.read_text('utf-8'), '当前阶段'), '完成')

    def test_stage_short(self):
        self.assertEqual(kv.stage_short('5 制作（等用户看预览）'), '5 制作（等用户看预览）')
        self.assertEqual(kv.stage_short('5 制作（第 26 轮改完，剪辑台第 72 版；全片高清草稿在临时目录）'), '5 制作')
        self.assertEqual(kv.stage_short('2 资料收集'), '2 资料收集')


class ChannelSaveTest(Base):
    BASE = {'id': 'test-shop', '频道名': '同上', '身份': '门店老板', '名称': '阿明糖水', '领域': '餐饮', '视频类型': ['探店'],
            '语言': '粤语', '主要内容': ['双皮奶'], '亮点': ['手工'], '观众': '街坊', '平台': ['抖音'], '配音方式': 'AI 配音',
            '地区': '佛山', '没有': ['禁用词']}

    def save(self, data):
        f = self.tmp / 'p.json'
        f.write_text(json.dumps(data, ensure_ascii=False), 'utf-8')
        return run('channel', 'save', str(f))

    def prof(self):
        return json.loads((self.root / 'channels' / 'test-shop' / 'profile.json').read_text('utf-8'))

    def test_same_name_and_voice_mode_spacing(self):
        code, out, err = self.save(self.BASE)
        self.assertEqual(code, 0, err)
        p = self.prof()
        self.assertEqual(p['频道名'], '阿明糖水')
        self.assertEqual(p['配音方式'], 'AI配音')

    def test_none_list_accumulates_and_clears(self):
        self.save(self.BASE)
        self.save({'没有': ['地区']})
        p = self.prof()
        self.assertEqual(p['没有'], ['禁用词', '地区'])
        self.assertEqual(p['地区'], '')
        self.assertNotIn('地区', p['待补'])
        self.save({'地区': '广州'})  # 又填了内容：从“没有”里拿掉
        p = self.prof()
        self.assertEqual(p['地区'], '广州')
        self.assertEqual(p['没有'], ['禁用词'])


class DoctorMusicTest(Base):
    def test_missing_music_path_is_reported(self):
        kv.write_json(kv.CFG_PATH, {'music_library': str(self.tmp / 'nope')})
        item = next(i for i in kv.check_env() if i['id'] == 'music')
        self.assertIn('找不到', item['详情'])


class FirstUseFieldsTest(Base):
    def test_minimal_channel_is_complete_and_first_use_listed(self):
        f = self.tmp / 'p.json'
        f.write_text(json.dumps({'id': 'shop', '身份': '门店老板', '名称': '阿明糖水', '领域': '餐饮', '视频类型': ['探店'],
                                 '语言': '粤语', '主要内容': ['双皮奶'], '观众': '街坊', '平台': ['抖音'], '配音方式': '不配音'},
                                ensure_ascii=False), 'utf-8')
        code, out, err = run('channel', 'save', str(f))
        self.assertEqual(code, 0, err)
        self.assertIn('必填项齐了', out)
        p = json.loads((self.root / 'channels' / 'shop' / 'profile.json').read_text('utf-8'))
        self.assertEqual(p['频道名'], '阿明糖水')  # 没写频道名就用名称
        todo = kv.first_use_todo(p)
        for k in ('亮点', '地区', '禁用词', '品牌', '风格包'):
            self.assertIn(k, todo)
        self.assertNotIn('配音来源', todo)  # 不配音就不用问
        p['没有'] = ['地区']
        self.assertNotIn('地区', kv.first_use_todo(p))


class StageOneToThreeTest(Base):
    def setUp(self):
        super().setUp()
        f = self.tmp / 'p.json'
        f.write_text(json.dumps({'id': 'shop', '身份': '门店老板', '名称': '阿明糖水', '领域': '餐饮', '视频类型': ['探店'],
                                 '语言': '粤语', '主要内容': ['双皮奶'], '观众': '街坊', '平台': ['抖音'], '配音方式': 'AI配音'},
                                ensure_ascii=False), 'utf-8')
        run('channel', 'save', str(f))

    def compute(self):
        with mock.patch.object(kv, 'check_env', return_value=[]), mock.patch.object(kv, 'review_alerts', return_value=[]):
            return kv.compute()['下一步']

    def test_voice_nag_waits_for_stage_3(self):
        run('new', '姜撞奶', '--channel', 'shop')
        ep = self.root / 'episodes' / 'shop' / 'ep01-姜撞奶'
        self.assertNotIn('声线档案', self.compute()['对用户说'])  # 刚建集不催
        card = ep / 'README.md'
        card.write_text(kv.set_card_field(card.read_text('utf-8'), '当前阶段', '3 文案'), 'utf-8')
        self.assertIn('声线档案', self.compute()['对用户说'])

    def test_single_film_uses_same_first_use_list(self):
        run('new', '试一条', '--single')
        ep = next((self.root / 'episodes' / kv.SINGLE).iterdir())
        code, out, _ = run('episode', str(ep))
        self.assertEqual(code, 0)
        for k in ('亮点', '品牌', '风格包', '交付'):
            self.assertIn(f'  - {k}：还没问过（阶段', out)
        self.assertIn('风格包：还没问过', out)
        card = ep / 'README.md'
        card.write_text(card.read_text('utf-8').replace('- 风格包：（阶段 5 开工前', '- 风格包：按片型默认（阶段 5 开工前', 1), 'utf-8')
        code, out, _ = run('episode', str(ep))
        self.assertIn('风格包：按片型默认', out)


class SelfFilmedTalkTest(Base):
    def test_voice_mode_alias_and_card_line(self):
        f = self.tmp / 'p.json'
        f.write_text(json.dumps({'id': 'talk', '身份': '个人博主', '名称': '阿明', '领域': '美食', '视频类型': ['口播讲解'],
                                 '语言': '普通话', '主要内容': ['家常菜'], '观众': '上班族', '平台': ['抖音'], '配音方式': '自己拍口播'},
                                ensure_ascii=False), 'utf-8')
        code, _, err = run('channel', 'save', str(f))
        self.assertEqual(code, 0, err)
        self.assertEqual(kv.load_channel('talk')['配音方式'], '视频原声')
        self.assertNotIn('配音来源', kv.first_use_todo(kv.load_channel('talk')))
        run('new', '红烧肉', '--channel', 'talk')
        ep = self.root / 'episodes' / 'talk' / 'ep01-红烧肉'
        card = ep / 'README.md'
        card.write_text(kv.set_card_field(card.read_text('utf-8'), '口播视频', '已拍好，素材在 /x/talk.mp4'), 'utf-8')
        code, out, _ = run('episode', str(ep))
        self.assertIn('口播视频：已拍好', out)
        self.assertIn('声线档案：无需（视频原声）', out)


class StageRenumberTest(unittest.TestCase):
    def test_old_stage_labels_map_to_new(self):
        cases = {'5 配乐': '5 制作', '6 封面': '5 制作', '7 制作（等用户看预览）': '5 制作（等用户看预览）',
                 '8 审改与导出': '6 审改与导出', '8 审改': '6 审改与导出', '5 制作': '5 制作', '6 审改与导出': '6 审改与导出',
                 '3 文案': '3 文案', '完成': '完成', '搁置（停在：7 制作）': '搁置（停在：7 制作）'}
        for old, new in cases.items():
            self.assertEqual(kv.normalize_stage(old), new, old)

    def test_stage_docs_exist(self):
        for n, name in ((5, '制作'), (6, '审改与导出')):
            self.assertTrue((kv.ROOT / 'docs' / '阶段' / f'{n}-{name}.md').is_file())
        self.assertEqual(sorted(p.name[0] for p in (kv.ROOT / 'docs' / '阶段').glob('*.md')), list('0123456'))



if __name__ == '__main__':
    unittest.main()
