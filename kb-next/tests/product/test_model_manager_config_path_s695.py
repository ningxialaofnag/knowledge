"""S-695：旧站模型配置只有一个权威路径，不能随平台/环境变量分叉。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_model_manager_uses_config_llm_path_and_env_override(tmp_path):
    """RAG_LLM_CONFIG 覆盖时，_seed_deepseek 与 load/save 必须指向同一个文件。"""
    root = tmp_path / '根'
    (root / '系统数据' / 'config').mkdir(parents=True)
    override = tmp_path / 'custom-models.json'
    code = "\n".join([
        "import config, model_manager as mm",
        f"assert config.LLM_CONFIG == {str(override)!r}, config.LLM_CONFIG",
        "assert mm.CFG == config.LLM_CONFIG, (mm.CFG, config.LLM_CONFIG)",
        "print('MODEL_CFG_OK')",
    ])
    env = dict(os.environ)
    env.update({
        'KB_KNOWLEDGE_ROOT': str(root),
        'RAG_LLM_CONFIG': str(override),
        'PYTHONPATH': str(ROOT),
        'PYTHONUTF8': '1',
    })
    r = subprocess.run([sys.executable, '-c', code], cwd=str(ROOT), env=env,
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=60)
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]
    assert 'MODEL_CFG_OK' in r.stdout
