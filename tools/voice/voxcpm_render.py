#!/usr/bin/env python3
"""Render a batch with VoxCPM2 MLX 8-bit in a short-lived helper process."""
import json
import os
from pathlib import Path
import sys
import time


def main():
    spec = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    if spec.get('hf_home'):
        os.environ['HF_HOME'] = spec['hf_home']
    if spec.get('offline'):
        os.environ['HF_HUB_OFFLINE'] = '1'
    import importlib.metadata as md
    import mlx.core as mx
    import numpy as np
    from scipy.io import wavfile
    from mlx_audio.tts.utils import load

    model = load('mlx-community/VoxCPM2-8bit',
                 revision='d52725898a0675703f7f9ddc5a4d1a3cdbb99032')
    mx.eval(model.parameters())
    mx.synchronize()
    sr = model.sample_rate
    voice = spec.get('voice') or {}
    mode = voice.get('mode', 'default')
    kwargs = {}
    if mode == 'clone':
        kwargs = {'ref_audio': voice['ref_wav'], 'prompt_audio': voice['ref_wav'],
                  'prompt_text': voice['ref_text']}
    elif mode == 'design':
        kwargs = {'instruct': voice['prompt']}
    results = {}
    for job in spec['jobs']:
        tmp = Path(job['out']).with_suffix('.tmp.wav')
        try:
            mx.random.seed(int(job['seed']))
            start = time.monotonic()
            result = next(model.generate(text=job['text'], cfg_value=spec.get('cfg', 2.0),
                                         inference_timesteps=spec.get('steps', 10), **kwargs))
            mx.eval(result.audio)
            mx.synchronize()
            wav = np.asarray(result.audio, dtype=np.float32)
            if result.sample_rate != sr or not len(wav) or not np.isfinite(wav).all():
                raise ValueError('生成的音频为空、包含无效数据或采样率不一致')
            wavfile.write(tmp, sr, wav)
            os.replace(tmp, job['out'])
            elapsed = time.monotonic() - start
            results[str(job['id'])] = {'ok': True, 'dur_s': len(wav) / sr, 'gen_s': elapsed}
            print(f"line {job['id']}: {len(wav) / sr:.1f}s audio in {elapsed:.1f}s", flush=True)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            results[str(job['id'])] = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'[:300]}
    Path(sys.argv[2]).write_text(json.dumps({
        'voxcpm': {'version': md.version('mlx-audio'), 'sample_rate': sr,
                   'device': 'MLX / Apple Silicon', 'model': 'mlx-community/VoxCPM2-8bit'},
        'results': results, 'peak_gb': mx.get_peak_memory() / 1e9,
    }, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
