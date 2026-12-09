"""kv.py model / cache（公用模型目录、缓存报告）的测试。只用标准库：python3 -m unittest discover -s tests

不碰真实的 local/、episodes/、~/.cache：每个测试把配置、集目录、引擎默认缓存位置都换成临时目录。
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kv  # noqa: E402


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = kv.main(list(args))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue(), err.getvalue()


def put(p, size=10):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'x' * size)
    return p


def snapshot(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob('*'))


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='kv-cache-test-')).resolve()
        self.cfg = {'tmp_root': str(self.tmp / 'tmpdir'), 'models_root': str(self.tmp / 'models')}
        self.patches = [mock.patch.object(kv, name, self.tmp / sub) for name, sub in
                        (('EPISODES', 'episodes'), ('CHANNELS', 'channels'), ('CFG_PATH', 'local/config.json'), ('ROOT', 'kvroot'))]
        self.patches.append(mock.patch.object(kv, 'HF_DEFAULT_CACHE', self.tmp / 'home-cache' / 'hyperframes'))
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith('KV_') and k != 'HYPERFRAMES_CACHE_DIR'}
        self.patches.append(mock.patch.dict(os.environ, clean_env, clear=True))
        for p in self.patches:
            p.start()
        self.write_cfg()
        self.ep = self.tmp / 'episodes' / '单条影片' / '20260101-测试'
        put(self.ep / 'README.md')
        put(self.ep / 'review' / '成片_v1.mp4', 100)
        put(self.ep / 'build' / 'notes' / 'snap1.png', 200)
        put(self.ep / 'build' / 'film' / '.hyperframes' / 'artifacts' / 'a.json', 300)
        put(self.ep / 'build' / 'film' / 'assets' / 'talk.mp4', 400)
        put(self.ep / 'build' / 'asr' / 'words.json', 50)
        put(self.ep / 'build' / 'vo.wav', 60)
        self.hf = self.tmp / 'home-cache' / 'hyperframes'
        put(self.hf / 'history' / 'h1' / 'x.json', 70)
        put(self.hf / 'chrome' / 'bin', 80)
        put(self.hf / 'mystery' / 'y', 5)

    def write_cfg(self, **extra):
        kv.write_json(self.tmp / 'local' / 'config.json', {**self.cfg, **extra})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- model ----------
    def test_model_dir_creates_and_prints(self):
        code, out, _ = run('model', 'dir')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.tmp / 'models'))
        self.assertTrue((self.tmp / 'models').is_dir())

    def test_model_dir_with_kind(self):
        code, out, _ = run('model', 'dir', 'whisper')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.tmp / 'models' / 'whisper'))
        self.assertTrue((self.tmp / 'models' / 'whisper').is_dir())

    def test_model_dir_default_is_local_models(self):
        self.cfg.pop('models_root')
        self.write_cfg()
        code, out, _ = run('model', 'dir')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.tmp / 'kvroot' / 'local' / 'models'))

    def test_model_list_empty_and_with_models(self):
        code, out, _ = run('model', 'list')
        self.assertEqual(code, 0)
        self.assertIn('还没有', out)
        put(self.tmp / 'models' / 'whisper' / 'ggml-large-v3-turbo-q5_0.bin', 2048)
        code, out, _ = run('model', 'list')
        self.assertEqual(code, 0)
        self.assertIn('whisper/ggml-large-v3-turbo-q5_0.bin', out)
        self.assertIn('2.0 KB', out)

    def test_model_path_found(self):
        f = put(self.tmp / 'models' / 'whisper' / 'ggml-large-v3-turbo-q5_0.bin')
        code, out, err = run('model', 'path', 'whisper', 'large-v3-turbo-q5_0')
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), str(f))
        code, out, _ = run('model', 'path', 'whisper', 'ggml-large-v3-turbo-q5_0.bin')
        self.assertEqual(out.strip(), str(f))

    def test_model_path_missing_says_where(self):
        code, out, err = run('model', 'path', 'whisper', 'large-v3-turbo-q5_0')
        self.assertNotEqual(code, 0)
        self.assertEqual(out, '')  # 给 $(...) 用时不能拿到一个不存在的路径
        self.assertIn('ggerganov/whisper.cpp', err)
        self.assertIn(str(self.tmp / 'models' / 'whisper' / 'ggml-large-v3-turbo-q5_0.bin'), err)
        self.assertFalse((self.tmp / 'models').exists())  # 不自动建、不下载

    def test_model_path_points_to_engine_copy(self):
        put(self.hf / 'whisper' / 'models' / 'ggml-small.bin')
        code, _, err = run('model', 'path', 'whisper', 'small')
        self.assertEqual(code, 1)
        self.assertIn('引擎缓存里已经有一份', err)

    # ---------- cache env ----------
    def test_cache_env_unset_prints_nothing(self):
        code, out, err = run('cache', 'env')
        self.assertEqual(code, 0)
        self.assertEqual(out, '')
        self.assertIn('没配置 cache_root', err)
        self.assertEqual(kv.hf_env(), {})

    def test_cache_env_shells(self):
        root = self.tmp / 'my cache'
        self.write_cfg(cache_root=str(root))
        self.assertEqual(run('cache', 'env', '--shell', 'sh')[1].strip(), f"export HYPERFRAMES_CACHE_DIR='{root}'")
        self.assertEqual(run('cache', 'env', '--shell', 'powershell')[1].strip(), f"$env:HYPERFRAMES_CACHE_DIR = '{root}'")
        self.assertEqual(run('cache', 'env', '--shell', 'cmd')[1].strip(), f'set "HYPERFRAMES_CACHE_DIR={root}"')
        self.assertEqual(kv.hf_env()['HYPERFRAMES_CACHE_DIR'], str(root))

    # ---------- cache 报告 ----------
    def test_report_lists_parts_and_kinds(self):
        code, out, _ = run('cache')
        self.assertEqual(code, 0)
        self.assertIn(str(self.hf), out)
        self.assertRegex(out, r'history .*\[可删\]')
        self.assertRegex(out, r'chrome .*\[可删，下次要重新下载/重建\]')
        self.assertRegex(out, r'mystery .*\[不认识，先别删\]')
        self.assertIn('build/notes', out)
        self.assertIn('build/film/.hyperframes/artifacts', out)
        self.assertIn(str(self.tmp / 'models'), out)
        self.assertIn(str(self.tmp / 'tmpdir'), out)

    def test_report_uses_cache_root(self):
        root = self.tmp / 'elsewhere'
        put(root / 'history' / 'z', 9)
        self.write_cfg(cache_root=str(root))
        code, out, _ = run('cache')
        self.assertIn(f'{root}（local/config.json 的 cache_root）', out)
        self.assertNotIn(str(self.hf), out)

    def test_dry_run_deletes_nothing_and_skips_keep(self):
        before = snapshot(self.tmp)
        code, out, _ = run('cache', 'clean', '--dry-run')
        self.assertEqual(code, 0)
        self.assertEqual(snapshot(self.tmp), before)
        self.assertIn(str(self.ep / 'build' / 'notes'), out)
        self.assertIn(str(self.hf / 'history'), out)
        for keep in ('review', 'build/film/assets', 'build/asr', 'build/vo.wav', 'README.md'):
            self.assertNotIn(str(self.ep / keep), out)
        self.assertNotIn('mystery', out)
        self.assertNotIn(str(self.tmp / 'tmpdir'), out)

    def test_clean_without_dry_run_refuses(self):
        before = snapshot(self.tmp)
        code, _, err = run('cache', 'clean')
        self.assertEqual(code, 2)
        self.assertIn('--dry-run', err)
        self.assertEqual(snapshot(self.tmp), before)

    def test_models_inside_cache_never_listed(self):
        # 用户把 models_root 放进了引擎缓存的 whisper 目录：whisper 不能进清理清单
        self.write_cfg(models_root=str(self.hf / 'whisper' / 'shared'))
        put(self.hf / 'whisper' / 'shared' / 'whisper' / 'ggml-small.bin', 99)
        code, out, _ = run('cache', 'clean', '--dry-run')
        self.assertEqual(code, 0)
        self.assertNotIn(str(self.hf / 'whisper'), out)


if __name__ == '__main__':
    unittest.main()
