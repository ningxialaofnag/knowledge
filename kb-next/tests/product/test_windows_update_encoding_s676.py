"""S-676：Windows 自动升级的重启子进程输出必须是 UTF-8，不能按 GBK 解码崩溃。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from deploy import self_update as su  # noqa: E402


def test_worker_run_decodes_utf8_with_replacement(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(su.subprocess, 'run', fake_run)
    su._run(['kbctl.py', 'restart'], str(ROOT), timeout=10)

    assert seen['encoding'] == 'utf-8'
    assert seen['errors'] == 'replace'
    assert seen['text'] is True


def test_worker_child_env_forces_utf8_for_python_pipes():
    env = su._base_env()

    assert env['PYTHONUTF8'] == '1'
    assert env['PYTHONIOENCODING'] == 'utf-8'
    assert env['GIT_TERMINAL_PROMPT'] == '0'


def test_all_worker_text_subprocess_calls_specify_utf8():
    text = (ROOT / 'deploy' / 'self_update.py').read_text(encoding='utf-8')
    for line in text.splitlines():
        if 'text=True' in line:
            assert "encoding='utf-8'" in line, line
            assert "errors='replace'" in line, line
