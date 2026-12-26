"""S-680：Windows WebView2 桌面壳的启动、单实例与关闭清理契约。

这里在非 Windows 上用注入的窗口/服务函数验证控制流；真实 WebView2 窗口、
Edge 运行时和 SYSTEM/普通用户桌面验收仍要在 Windows 真机完成。
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import rag_utils as ru  # noqa: E402
from windows import kbshell  # noqa: E402


def _context(tmp_path):
    root = tmp_path / '知识根'
    logs = root / '日志'
    logs.mkdir(parents=True)
    appdata = tmp_path / 'roaming'
    env = {'APPDATA': str(appdata), 'PATH': ''}
    layout = {
        'root': str(root),
        'log_dir': str(logs),
        'runtime_dir': str(tmp_path / 'app' / 'runtime'),
        'ports': {'http': 8765, 'legacy': 8770, 'api': 8766, 'agent': 8771},
    }
    return env, layout, ['api', 'app', 'agent', 'gateway']


def _patch_context(monkeypatch, env, layout, specs):
    monkeypatch.setattr(kbshell, 'build_context', lambda *a, **k: (env, layout, specs))


def test_shell_starts_services_shows_window_and_stops_on_close(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    calls = []

    def start(lay, s, env):
        calls.append(('start', s))
        return 0

    def stop(lay, s):
        calls.append(('stop', s))
        return 0

    def window(url, lay, env):
        calls.append(('window', url))

    rc = kbshell.run_shell(
        [],
        start_services=start,
        stop_services=stop,
        window_runner=window,
        status_check=lambda: '',
        notify=lambda text: calls.append(('notify', text)),
    )

    assert rc == 0
    assert [c[0] for c in calls] == ['start', 'window', 'stop']
    assert calls[1][1] == 'http://127.0.0.1:8765/'
    assert calls[0][1] == specs and calls[2][1] == specs


def test_shell_keep_running_does_not_stop_services(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    calls = []

    rc = kbshell.run_shell(
        ['--keep-running'],
        start_services=lambda *a: calls.append('start') or 0,
        stop_services=lambda *a: calls.append('stop') or 0,
        window_runner=lambda *a: calls.append('window'),
        status_check=lambda: '',
    )

    assert rc == 0
    assert calls == ['start', 'window']


def test_shell_missing_webview2_falls_back_to_browser(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    calls = []

    rc = kbshell.run_shell(
        [],
        start_services=lambda *a: calls.append('start') or 0,
        stop_services=lambda *a: calls.append('stop') or 0,
        window_runner=lambda *a: calls.append('window'),
        status_check=lambda: '缺少 WebView2 运行时',
        browser_opener=lambda url: calls.append(('browser', url)),
        notify=lambda text: calls.append(('notify', text)),
    )

    assert rc == 0
    assert calls and calls[0][0] == 'notify'
    assert '缺少 WebView2 运行时' in calls[0][1]
    assert 'start' in calls
    assert ('browser', 'http://127.0.0.1:8765/') in calls
    assert 'window' not in calls and 'stop' not in calls


def test_shell_start_failure_does_not_open_or_stop(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    calls = []

    rc = kbshell.run_shell(
        [],
        start_services=lambda *a: calls.append('start') or 1,
        stop_services=lambda *a: calls.append('stop') or 0,
        window_runner=lambda *a: calls.append('window'),
        status_check=lambda: '',
        notify=lambda text: calls.append(('notify', text)),
    )

    assert rc == 1
    assert calls[0] == 'start'
    assert 'stop' not in calls and 'window' not in calls
    assert any(isinstance(x, tuple) and x[0] == 'notify' for x in calls)


def test_shell_window_failure_stops_services(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    calls = []

    def window(*a):
        calls.append('window')
        raise RuntimeError('WebView2 创建失败')

    rc = kbshell.run_shell(
        [],
        start_services=lambda *a: calls.append('start') or 0,
        stop_services=lambda *a: calls.append('stop') or 0,
        window_runner=window,
        status_check=lambda: '',
        notify=lambda text: calls.append(('notify', text)),
    )

    assert rc == 2
    assert [c for c in calls if isinstance(c, str)] == ['start', 'window', 'stop']
    assert any(isinstance(x, tuple) and 'WebView2 创建失败' in x[1] for x in calls)


def test_shell_second_instance_focuses_existing_and_leaves_services(tmp_path, monkeypatch):
    env, layout, specs = _context(tmp_path)
    _patch_context(monkeypatch, env, layout, specs)
    lock_path = Path(layout['log_dir']) / kbshell.SHELL_LOCK
    calls = []
    held = ru.FileLock(str(lock_path), timeout=1)
    held.acquire()
    try:
        rc = kbshell.run_shell(
            [],
            start_services=lambda *a: calls.append('start') or 0,
            stop_services=lambda *a: calls.append('stop') or 0,
            window_runner=lambda *a: calls.append('window'),
            status_check=lambda: '',
            focus_existing=lambda: calls.append('focus') or True,
            notify=lambda text: calls.append(('notify', text)),
        )
    finally:
        held.release()

    assert rc == 0
    assert calls == ['focus']


def test_shell_open_window_uses_edgechromium_and_appdata_storage(tmp_path, monkeypatch):
    env, layout, _ = _context(tmp_path)
    calls = {}
    fake = types.ModuleType('webview')

    def create_window(title, url, **kwargs):
        calls['create'] = (title, url, kwargs)

    def start(**kwargs):
        calls['start'] = kwargs

    fake.create_window = create_window
    fake.start = start
    monkeypatch.setitem(sys.modules, 'webview', fake)

    kbshell._open_window('http://127.0.0.1:8765/', layout, env)

    title, url, kw = calls['create']
    assert title == kbshell.WINDOW_TITLE and url == 'http://127.0.0.1:8765/'
    assert kw['min_size'] == kbshell.WINDOW_MIN_SIZE
    assert kw['text_select'] is True
    assert calls['start']['gui'] == 'edgechromium'
    assert calls['start']['private_mode'] is False
    assert Path(calls['start']['storage_path']) == Path(env['APPDATA']) / '知识中枢' / 'WebView2'
    assert Path(calls['start']['storage_path']).is_dir()


def test_check_mode_reports_ready(monkeypatch, capsys):
    rc = kbshell.run_shell(['--check'], status_check=lambda: '')

    assert rc == 0
    assert 'KB_SHELL_CHECK_OK' in capsys.readouterr().out


def test_windows_launcher_and_package_include_shell():
    win = ROOT / 'windows'
    start = (win / '启动知识中枢.cmd').read_text(encoding='utf-8')
    build = (win / 'build_zip.py').read_text(encoding='utf-8')
    req = (ROOT / 'deploy' / 'requirements-windows.txt').read_text(encoding='utf-8')
    notices = (ROOT / 'THIRD-PARTY-NOTICES.md').read_text(encoding='utf-8')
    setup = (win / 'setup.py').read_text(encoding='utf-8')

    assert 'runtime\\venv\\Scripts\\pythonw.exe' in start
    assert 'windows\\kbshell.py' in start
    assert 'http://127.0.0.1' not in start
    assert 'bash' not in start.lower()
    assert 'windows/kbshell.py' in build
    assert 'pywebview==6.2.1' in req
    assert 'pywebview 6.2.1' in notices and 'pythonnet 3.2.1' in notices
    assert 'launch_shell' in setup and 'kbshell.py' in setup
    assert "'webview'" in setup
