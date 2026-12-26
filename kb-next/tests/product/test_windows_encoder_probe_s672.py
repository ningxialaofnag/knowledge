"""S-672：编码自检成功返回 numpy 数组时，不能用 `if v` 做真值判断。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def fake_layout(tmp_path):
    base = tmp_path / 'app'
    base.mkdir()
    (base / 'embed_onnx.py').write_text(
        'import numpy as np\n'
        'class E:\n'
        '    def encode(self, sentences):\n'
        '        return np.zeros((len(sentences), 4), dtype=np.float32)\n'
        'def make_encoder(*args, **kwargs):\n'
        '    return E()\n',
        encoding='utf-8')
    return {
        'base': base,
        'onnx': base / 'model.onnx',
        'tokenizer_dir': base / 'tokenizer',
        'venv_python': sys.executable,
    }


def test_encoder_probe_script_compiles_and_uses_len_not_truthy_array(tmp_path):
    layout = fake_layout(tmp_path)
    code = setup._encoder_probe_code(layout)

    compile(code, '<encoder_probe>', 'exec')
    assert 'len(v[0]) if len(v) else 0' in code
    assert 'if v else' not in code


def test_encoder_probe_accepts_a_successful_numpy_result(tmp_path):
    layout = fake_layout(tmp_path)
    setup._encoder_probe(layout, dict(os.environ))
