"""S-674：直接 `python windows/autostart.py` 时，脚本要能找到 windows.console。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.skipif(sys.platform == 'win32', reason='non-Windows guard branch only')
def test_autostart_script_runs_from_any_cwd_without_package_mode():
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    p = subprocess.run(
        [sys.executable, str(ROOT / 'windows' / 'autostart.py'), '--status'],
        cwd=str(ROOT.parent), env=env, capture_output=True, text=True, timeout=30)
    out = (p.stdout or '') + (p.stderr or '')

    assert '只在 Windows 上运行' in out
    assert 'ModuleNotFoundError' not in out
