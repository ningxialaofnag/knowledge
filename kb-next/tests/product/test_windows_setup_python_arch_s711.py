"""S-711：Windows ARM64 安装器不能误接受原生 ARM64 Python。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def test_python_problem_accepts_windows_amd64_build():
    assert setup.python_problem((3, 12), 64, 'win-amd64') == ''


def test_python_problem_rejects_native_arm64_build():
    problem = setup.python_problem((3, 12), 64, 'win-arm64')

    assert problem
    assert 'win-arm64' in problem
    assert 'AMD64' in problem
    assert 'ARM64' in problem
    assert 'x64' in problem


def test_python_problem_uses_build_platform_not_host_machine(monkeypatch):
    # Windows ARM64 的 x64 模拟层里 platform.machine() 仍返回 ARM64，
    # 但 AMD64 Python 的 sysconfig 构建平台是 win-amd64，依赖轮子可用。
    monkeypatch.setattr(setup.sysconfig, 'get_platform', lambda: 'win-amd64')
    assert setup.python_problem((3, 12), 64) == ''

    monkeypatch.setattr(setup.sysconfig, 'get_platform', lambda: 'win-arm64')
    assert 'win-arm64' in setup.python_problem((3, 12), 64)
