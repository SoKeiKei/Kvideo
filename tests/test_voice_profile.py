"""tools/voice_profile.py：模板建档案 → 生成本集 voice.json。"""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

KV = Path(__file__).resolve().parents[1]


class VoiceProfileTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / 'tools').mkdir()
        shutil.copy(KV / 'tools' / 'voice_profile.py', self.root / 'tools')
        self.prof = self.root / 'channels' / 'shop' / 'voice' / 'my-voice'
        shutil.copytree(KV / 'templates' / '声线档案', self.prof)
        (self.root / 'local' / 'voices').mkdir(parents=True)
        (self.root / 'local' / 'voices' / 'my-voice.wav').write_bytes(b'RIFF')
        self.ep = self.root / 'ep'
        self.ep.mkdir()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_tool(self, voices, ref_text=None, cwd=None):
        (self.root / 'local' / 'voices.json').write_text(json.dumps(voices, ensure_ascii=False), 'utf-8')
        if ref_text is not None:
            p = json.loads((self.prof / 'profile.json').read_text('utf-8'))
            p['voice']['ref_text'] = ref_text
            (self.prof / 'profile.json').write_text(json.dumps(p, ensure_ascii=False), 'utf-8')
        return subprocess.run([sys.executable, str(self.root / 'tools' / 'voice_profile.py'), str(self.prof), str(self.ep), '--force'],
                              capture_output=True, text=True, cwd=cwd or tempfile.gettempdir())

    def ref_wav(self):
        return json.loads((self.ep / 'script' / 'voice.json').read_text('utf-8'))['voice']['ref_wav']

    def test_template_placeholder_ref_text_refused(self):
        r = self.run_tool({'my-voice': 'local/voices/my-voice.wav'})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('ref_text 还没填', r.stderr)
        self.assertFalse((self.ep / 'script' / 'voice.json').exists())

    def test_string_and_dict_registration_resolve_to_absolute(self):
        want = str((self.root / 'local' / 'voices' / 'my-voice.wav').resolve())
        for voices in ({'my-voice': 'local/voices/my-voice.wav'}, {'my-voice': {'ref_wav': 'local/voices/my-voice.wav'}}):
            r = self.run_tool(voices, ref_text='大家好，今日同你讲三样嘢。')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.ref_wav(), want)

    def test_import_engine_needs_no_reference(self):
        p = json.loads((self.prof / 'profile.json').read_text('utf-8'))
        p['engine'] = 'import'
        (self.prof / 'profile.json').write_text(json.dumps(p, ensure_ascii=False), 'utf-8')
        r = self.run_tool({})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('ref_wav', json.loads((self.ep / 'script' / 'voice.json').read_text('utf-8'))['voice'])


if __name__ == '__main__':
    unittest.main()
