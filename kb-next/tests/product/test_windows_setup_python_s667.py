"""S-667：Windows 安装器必须同时检查 Python 3.12 与 64 位。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def test_python_problem_requires_312_and_64bit():
    assert setup.python_problem((3, 12), 64, 'win-amd64') == ''

    old_version = setup.python_problem((3, 11), 64, 'win-amd64')
    assert '3.12' in old_version and '3.11' in old_version

    wrong_bits = setup.python_problem((3, 12), 32, 'win32')
    assert '64 位' in wrong_bits and '32 位' in wrong_bits


def test_ensure_python_reports_the_same_problem(monkeypatch):
    monkeypatch.setattr(setup, 'python_problem', lambda: '需要 64 位 Python 3.12')

    with pytest.raises(setup.SetupError, match='64 位 Python 3.12'):
        setup.ensure_python()


def test_inspect_install_is_not_ok_when_python_is_unsupported(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    base.mkdir()
    env = {'APPDATA': str(tmp_path / 'roaming')}
    monkeypatch.setattr(setup, 'python_problem', lambda: '需要 64 位 Python 3.12')

    st = setup.inspect_install(base, env)

    assert st['ok'] is False
    assert st['python_problem'] == '需要 64 位 Python 3.12'
