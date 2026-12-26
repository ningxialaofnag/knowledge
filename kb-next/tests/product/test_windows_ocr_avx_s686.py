"""S-686：Windows ARM64 的 x64 模拟层没有 AVX，PaddleOCR 不能静默假通过。

真实 import 的依据：Windows 11 ARM64 VM（Apple Silicon）、x64 Python 3.12：
`import paddle` → `DLL load failed while importing libpaddle: DLL 初始化例程失败`
→ `NameError: libpaddle`；上传扫描 PDF 后 app 服务 0xC0000005 消失。
这些回归跑在开发机上，验证 guard / 错误分类，不替代真实 x64 Windows OCR。
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import paddle_boot  # noqa: E402
from windows import setup  # noqa: E402


def test_runtime_problem_reports_missing_avx_on_windows(monkeypatch):
    monkeypatch.setattr(paddle_boot.sys, 'platform', 'win32')
    monkeypatch.setattr(paddle_boot, 'windows_avx_available', lambda: False)

    problem = paddle_boot.runtime_problem()

    assert 'AVX' in problem
    assert 'Windows' in problem
    assert '扫描件 OCR 不可用' in problem


def test_runtime_problem_accepts_avx(monkeypatch):
    monkeypatch.setattr(paddle_boot.sys, 'platform', 'win32')
    monkeypatch.setattr(paddle_boot, 'windows_avx_available', lambda: True)

    assert paddle_boot.runtime_problem() == ''


def test_get_ocr_blocks_before_importing_paddle(monkeypatch):
    import ocr_engine

    monkeypatch.setattr(ocr_engine, '_ocr', None)
    monkeypatch.setattr(ocr_engine.paddle_boot, 'runtime_problem',
                        lambda: '当前 Windows 环境不提供 AVX')

    with pytest.raises(RuntimeError, match='AVX'):
        ocr_engine.get_ocr()


def test_paddle_ocr_problem_short_circuits_on_avx(monkeypatch):
    monkeypatch.setattr(setup.paddle_boot, 'runtime_problem', lambda: '没有 AVX')

    def should_not_run(*args, **kwargs):
        raise AssertionError('AVX 缺失时不应再启动 import 子进程')

    monkeypatch.setattr(setup.subprocess, 'run', should_not_run)

    assert 'AVX' in setup.paddle_ocr_problem({'venv_python': 'missing'}, {})


def test_paddle_ocr_problem_reports_real_import_failure(tmp_path, monkeypatch):
    py = tmp_path / 'python.exe'
    py.write_bytes(b'')
    monkeypatch.setattr(setup.paddle_boot, 'runtime_problem', lambda: '')
    monkeypatch.setattr(
        setup.subprocess, 'run',
        lambda *a, **k: SimpleNamespace(
            returncode=3, stdout='',
            stderr='ImportError: DLL load failed while importing libpaddle\n'
                   "NameError: name 'libpaddle' is not defined\n",
        ),
    )

    problem = setup.paddle_ocr_problem(
        {'venv_python': str(py), 'base': str(tmp_path)}, {})

    assert 'PaddleOCR 无法加载' in problem
    assert 'DLL load failed' in problem


def test_paddle_ocr_problem_accepts_successful_real_import(tmp_path, monkeypatch):
    py = tmp_path / 'python.exe'
    py.write_bytes(b'')
    monkeypatch.setattr(setup.paddle_boot, 'runtime_problem', lambda: '')
    monkeypatch.setattr(
        setup.subprocess, 'run',
        lambda *a, **k: SimpleNamespace(
            returncode=0, stdout='KB_PADDLEOCR_OK 3.3.1 3.8.0\n', stderr=''),
    )

    assert setup.paddle_ocr_problem(
        {'venv_python': str(py), 'base': str(tmp_path)}, {}) == ''


def test_install_refuses_missing_avx_before_creating_root(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, 'ensure_python', lambda: None)
    monkeypatch.setattr(setup.paddle_boot, 'runtime_problem', lambda: '没有 AVX')
    monkeypatch.setattr(setup, 'configure_root', lambda *a, **k: pytest.fail('不应配置根'))

    with pytest.raises(setup.SetupError, match='AVX'):
        setup.install(tmp_path, {}, root=str(tmp_path / 'root'), yes=True)
