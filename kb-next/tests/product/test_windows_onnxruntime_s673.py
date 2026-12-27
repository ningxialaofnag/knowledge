"""S-673：Windows 缺 VC++ 运行库时，安装器给出可操作提示，不把 ONNX 失败误报成模型失败。"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def fake_python(tmp_path):
    p = tmp_path / 'python'
    p.write_bytes(b'')
    return {'venv_python': p, 'base': tmp_path}


def test_dll_load_failure_mentions_vc_runtime_download(tmp_path, monkeypatch):
    layout = fake_python(tmp_path)
    monkeypatch.setattr(
        setup.subprocess, 'run',
        lambda *a, **k: subprocess.CompletedProcess(
            a[0] if a else [], 1, '',
            'ImportError: DLL load failed while importing onnxruntime_pybind11_state\n'))

    problem = setup.onnxruntime_problem(layout, dict(os.environ))

    assert 'Visual C++' in problem
    assert '2015' in problem and '2022' in problem
    assert 'https://aka.ms/vs/17/release/vc_redist.x64.exe' in problem
    assert 'DLL load failed' in problem


def test_successful_onnxruntime_import_has_no_problem(tmp_path, monkeypatch):
    layout = fake_python(tmp_path)
    monkeypatch.setattr(
        setup.subprocess, 'run',
        lambda *a, **k: subprocess.CompletedProcess(
            a[0] if a else [], 0, 'KB_ONNXRUNTIME_OK 1.32.0\n', ''))

    assert setup.onnxruntime_problem(layout, dict(os.environ)) == ''


def test_missing_python_is_left_to_the_existing_dependency_check(tmp_path):
    layout = {'venv_python': tmp_path / 'no-such-python', 'base': tmp_path}
    assert setup.onnxruntime_problem(layout, dict(os.environ)) == ''


def test_inspect_not_ok_and_reports_onnxruntime_problem(tmp_path, monkeypatch):
    base = tmp_path / 'app'
    base.mkdir()
    py = setup.venv_python(base / 'runtime' / 'venv')
    py.parent.mkdir(parents=True)
    py.write_bytes(b'')
    monkeypatch.setattr(setup, '_module_missing', lambda *a, **k: [])
    monkeypatch.setattr(setup, 'agent_deps_missing', lambda *a, **k: [])
    monkeypatch.setattr(setup, 'python_problem', lambda: '')
    monkeypatch.setattr(setup, 'model_status', lambda layout: {'ok': True})
    monkeypatch.setattr(setup, 'onnxruntime_problem', lambda layout, env: '缺 VC++ 运行库')

    st = setup.inspect_install(base, {'APPDATA': str(tmp_path / 'roaming')})

    assert st['onnxruntime_problem'] == '缺 VC++ 运行库'
    assert st['ok'] is False
