"""S-684：Windows 安装器必须用旧站 venv 检查 pywebview/WebView2。"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from windows import setup  # noqa: E402


def _layout(tmp_path):
    base = tmp_path / 'app'
    shell = base / 'windows' / 'kbshell.py'
    shell.parent.mkdir(parents=True)
    shell.write_text('#\n', encoding='utf-8')
    venv_py = tmp_path / 'runtime' / 'venv' / 'Scripts' / 'python.exe'
    venv_py.parent.mkdir(parents=True)
    venv_py.write_bytes(b'')
    return base, {'venv_python': venv_py}


def test_shell_probe_runs_with_runtime_venv_not_system_python(tmp_path, monkeypatch):
    base, layout = _layout(tmp_path)
    seen = {}

    def fake_run(argv, **kwargs):
        seen['argv'] = argv
        seen['kwargs'] = kwargs
        return SimpleNamespace(
            returncode=0,
            stdout='KB_SHELL_CHECK_OK 桌面窗口可启动\n',
            stderr='',
        )

    monkeypatch.setattr(setup.subprocess, 'run', fake_run)
    env = {'APPDATA': str(tmp_path / 'roaming')}

    problem = setup.check_shell_problem(str(base), env, layout)

    assert problem == ''
    assert seen['argv'] == [
        str(layout['venv_python']),
        str(base / 'windows' / 'kbshell.py'),
        '--check',
    ]
    assert seen['kwargs']['env'] == env
    assert seen['kwargs']['encoding'] == 'utf-8'


def test_shell_probe_returns_webview2_failure_message(tmp_path, monkeypatch):
    base, layout = _layout(tmp_path)
    monkeypatch.setattr(
        setup.subprocess, 'run',
        lambda *a, **k: SimpleNamespace(
            returncode=1,
            stdout='KB_SHELL_CHECK_FAIL 缺少 WebView2 运行时\n',
            stderr='',
        ),
    )

    assert setup.check_shell_problem(str(base), {}, layout) == '缺少 WebView2 运行时'


def test_setup_does_not_import_shell_with_system_python():
    text = (ROOT / 'windows' / 'setup.py').read_text(encoding='utf-8')
    assert 'from windows import kbshell' not in text
    assert 'check_shell_problem(base, env, layout)' in text
