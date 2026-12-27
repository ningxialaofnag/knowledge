"""Windows 安装/卸载共用的轻量路径解析。

本模块只依赖标准库与 ``windows.kbctl``，**不导入** ``setup`` 或
``paddle_boot``。卸载器只需要算运行环境与知识根路径；若它为了取这些路径
导入安装器，``paddle_boot`` 的导入副作用会在程序目录创建 ``data``，随后
旧的 ``data/`` 安全检查会误判并拒绝 ``--remove-program``（S-706）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from windows import kbctl  # noqa: E402

ONNX_NAME = 'bge-small-zh-v1.5.onnx'
TOKEN_DIR = Path('models') / 'AI-ModelScope--bge-small-zh-v1.5' / 'snapshots' / 'master'


def _read_pointer(path) -> str:
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                raw = line.strip()
                if raw and not raw.startswith('#'):
                    return raw
    except OSError:
        pass
    return ''


def venv_python(venv) -> Path:
    """虚拟环境里的解释器：Windows Scripts/python.exe，POSIX bin/python。"""
    sub = 'Scripts' if os.name == 'nt' else 'bin'
    return Path(venv) / sub / 'python.exe' if os.name == 'nt' else Path(venv) / sub / 'python'


def runtime_paths(base=None, env=None) -> dict:
    """解析安装/检查用的目录；和 windows/kbctl.py 的优先级保持一致。"""
    base = Path(base or BASE).resolve()
    env = os.environ if env is None else env
    runtime = Path(env.get('KB_RUNTIME_DIR') or base / 'runtime')

    venv = None
    if env.get('KB_VENV_DIR'):
        venv = Path(env['KB_VENV_DIR'])
    else:
        for cand in (runtime / 'venv', base / 'venv'):
            if venv_python(cand).is_file():
                venv = cand
                break
        venv = venv or runtime / 'venv'

    agent_root = Path(env.get('KB_AGENT_ROOT') or base / 'kb-next')
    agent_venv = Path(env.get('KB_AGENT_VENV') or runtime / 'agent-venv')
    if not env.get('KB_AGENT_VENV'):
        for cand in (runtime / 'agent-venv', agent_root / '.venv'):
            if venv_python(cand).is_file():
                agent_venv = cand
                break

    if env.get('KB_MODELS_DIR'):
        model_root = Path(env['KB_MODELS_DIR'])
    elif (runtime / 'models' / 'onnx' / ONNX_NAME).is_file():
        model_root = runtime / 'models'
    elif (base / 'models' / 'onnx' / ONNX_NAME).is_file():
        model_root = base / 'models'
    else:
        model_root = runtime / 'models'

    return {
        'base': base,
        'runtime': runtime,
        'venv': venv,
        'venv_python': venv_python(venv),
        'agent_root': agent_root,
        'agent_venv': agent_venv,
        'agent_python': venv_python(agent_venv),
        'model_root': model_root,
        'onnx': model_root / 'onnx' / ONNX_NAME,
        'tokenizer_dir': model_root / TOKEN_DIR,
        'pointer': Path(kbctl.pointer_path(str(base), env)),
    }


def current_root(env, pointer) -> str:
    root = (env.get('KB_KNOWLEDGE_ROOT') or env.get('KB_STORAGE_ROOT') or '').strip()
    return os.path.realpath(os.path.abspath(os.path.expanduser(root))) if root else (
        _read_pointer(pointer) or '')
