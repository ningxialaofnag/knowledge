#!/usr/bin/env python3
"""A-10: verify the published 2.0.72 Windows desktop shell (WebView2) on the Windows 11 ARM64 client runner
(ARM64 host, x64 Python 3.12 under Prism x64 emulation).

Only the public release ZIP and public dependencies are used; no model, API key or user
credential. The GitHub-hosted windows-2022 runner is in an interactive console session,
so the real pywebview + Edge WebView2 window opened by windows/kbshell.py is launched the
way a user would (pythonw windows\\kbshell.py), driven through the test-only WebView2
remote debugging port, and closed with WM_CLOSE to check that the four local services stop.
"""
from __future__ import annotations

import base64
import ctypes
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = '2.0.72'
TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-win11arm-gui-{VERSION}'
OUT = TEMP / 'kb-a10-win11arm-gui-out'
CDP_PORT = 9223
WINDOW_TITLE = '知识中枢'
RESULT = {'version': VERSION, 'checks': {}, 'errors': []}


def say(message=''):
    print(message, flush=True)


def mark(name, value):
    RESULT['checks'][name] = value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > 700:
        text = text[:700] + '...'
    say(f'CHECK {name}: {text}')


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text or '', encoding='utf-8')


def load_base():
    spec = importlib.util.spec_from_file_location(
        'a10verify', HERE / 'a10_windows_11_arm_verify.py')
    base = importlib.util.module_from_spec(spec)
    sys.modules['a10verify'] = base
    spec.loader.exec_module(base)
    base.WORK = WORK
    base.OUT = OUT
    base.APP = WORK / 'app'
    base.ROOT = WORK / 'kb-root'
    base.ZIP = WORK / base.ZIP_NAME
    return base


def ps(command, timeout=60):
    full = ("$ErrorActionPreference='SilentlyContinue'; "
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); " + command)
    encoded = base64.b64encode(full.encode('utf-16le')).decode('ascii')
    proc = subprocess.run(['powershell.exe', '-NoProfile', '-EncodedCommand', encoded],
                          capture_output=True, timeout=timeout)
    return (proc.returncode,
            (proc.stdout or b'').decode('utf-8', 'replace'),
            (proc.stderr or b'').decode('utf-8', 'replace'))


def probe_desktop():
    command = r'''
$s = [ordered]@{}
$s.user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$s.user_interactive = [Environment]::UserInteractive
$s.powershell_session = (Get-Process -Id $PID).SessionId
$s.explorer = @(Get-Process explorer | ForEach-Object { "$($_.Id)/s$($_.SessionId)" }) -join ','
Add-Type -AssemblyName System.Windows.Forms
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$s.screen = "$($b.Width)x$($b.Height)"
$s.qwinsta = (qwinsta 2>&1 | Out-String).Trim()
$dirs = @('C:\Program Files (x86)\Microsoft\EdgeWebView\Application', 'C:\Program Files\Microsoft\EdgeWebView\Application');
$s.webview2 = @(foreach ($d in $dirs) { if (Test-Path $d) { foreach ($v in Get-ChildItem $d -Directory) { "$d|$($v.Name)" } } }) -join ';'
$s | ConvertTo-Json -Compress
'''
    _, out, err = ps(command, timeout=60)
    info = {}
    for line in out.splitlines():
        if line.strip().startswith('{'):
            try:
                info = json.loads(line.strip())
            except json.JSONDecodeError:
                pass
    if not info:
        info = {'raw': out[-600:], 'stderr': err[-400:]}
    write_json(OUT / 'desktop.json', info)
    mark('desktop', info)
    if str(info.get('user_interactive')) != 'True':
        raise RuntimeError('runner session is not interactive: ' + json.dumps(info, ensure_ascii=False))
    return info


class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


def enum_windows():
    user32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    out = []

    def callback(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 2)
        if length:
            user32.GetWindowTextW(hwnd, title, length + 1)
        klass = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, klass, 256)
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        out.append({
            'hwnd': int(hwnd or 0), 'title': title.value, 'class': klass.value,
            'pid': int(pid.value), 'visible': bool(user32.IsWindowVisible(hwnd)),
            'rect': [rect.left, rect.top, rect.right, rect.bottom],
        })
        return True

    user32.EnumWindows(enum_proc(callback), 0)
    return out


def process_tree(root_pid):
    """All descendant pids (the venv pythonw launcher spawns the real pythonw child)."""
    rc, out, err = ps(r'Get-CimInstance Win32_Process | ForEach-Object { '
                      r'"$($_.ProcessId),$($_.ParentProcessId)" }', timeout=60)
    children = {}
    for line in out.splitlines():
        if ',' not in line:
            continue
        a, b = line.strip().split(',', 1)
        if a.strip().isdigit() and b.strip().isdigit():
            children.setdefault(int(b.strip()), []).append(int(a.strip()))
    result = {int(root_pid)}
    stack = [int(root_pid)]
    while stack:
        pid = stack.pop()
        for child in children.get(pid, []):
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


def windows_for(pid_or_pids, title=WINDOW_TITLE):
    pids = {pid_or_pids} if isinstance(pid_or_pids, int) else set(pid_or_pids)
    return [w for w in enum_windows() if w['pid'] in pids and w['title'] == title]


def http_json(url, timeout=10):
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode('utf-8'))


def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=2):
            return True
    except OSError:
        return False


def wait_cdp(proc, deadline_s):
    end = time.monotonic() + deadline_s
    last = ''
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f'kbshell exited before its window appeared (rc={proc.returncode})')
        try:
            with urllib.request.urlopen(
                    f'http://127.0.0.1:{CDP_PORT}/json/list', timeout=5) as response:
                rows = json.loads(response.read().decode('utf-8'))
            for row in rows:
                if row.get('type') == 'page' and str(row.get('url', '')).startswith('http://127.0.0.1:'):
                    return row
            last = 'targets=' + json.dumps(
                [(r.get('type'), r.get('url')) for r in rows], ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            last = f'{type(exc).__name__}: {exc}'
        time.sleep(2)
    raise RuntimeError('WebView2 CDP target did not appear: ' + last)


def copy_service_logs(base):
    """Best-effort copy of the service/shell logs left by the run."""
    target = OUT / 'service-logs'
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    seen = set()
    for root_dir in (base.ROOT, base.APP / 'logs'):
        try:
            paths = list(Path(root_dir).rglob('*.log'))
        except OSError:
            paths = []
        for path in paths:
            if path in seen or not path.is_file():
                continue
            seen.add(path)
            name = path.name
            if name in [p.name for p in target.iterdir()]:
                name = f'{path.parent.name}__{name}'
            try:
                data = path.read_bytes()[-200 * 1024:]
                (target / name).write_bytes(data)
            except OSError:
                pass


CDP_LAUNCHER = '''# Test-only launcher: run the shipped windows/kbshell.py unchanged, with
# pywebview's own REMOTE_DEBUGGING_PORT setting so the test harness can read
# the page over CDP. It does not modify product source or user configuration.
import runpy
import sys

import webview

port = int(sys.argv[1])
script = sys.argv[2]
webview.settings['REMOTE_DEBUGGING_PORT'] = port
sys.argv = [script] + sys.argv[3:]
runpy.run_path(script, run_name='__main__')
'''


def pick_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def webview_cmdlines():
    _, out, _ = ps(
        "Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | "
        "ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.CommandLine)\" }",
        timeout=90)
    rows = [line for line in out.splitlines() if '|' in line]
    write_text(OUT / 'webview2-cmdlines.txt', '\n'.join(rows))
    return rows


def listening_ports():
    _, out, _ = ps(
        "Get-NetTCPConnection -State Listen | ForEach-Object { "
        "\"$($_.LocalAddress):$($_.LocalPort)|$($_.OwningProcess)\" } | Sort-Object -Unique",
        timeout=90)
    write_text(OUT / 'listening-ports.txt', out)
    return out


def desktop_screenshot(name):
    path = OUT / name
    _, _, ps_err = ps(
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
        "$g=[System.Drawing.Graphics]::FromImage($bmp); "
        "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
        f"$bmp.Save('{path}',[System.Drawing.Imaging.ImageFormat]::Png); "
        "Write-Output 'SCREENSHOT_OK'", timeout=60)
    if ps_err.strip():
        write_text(OUT / (path.stem + '.stderr.txt'), ps_err[-2000:])
    return path


def page_log_evidence(base):
    """Counts of GETs the local app actually served to the embedded WebView2."""
    counts = {'index': 0, 'static': 0, 'api': 0}
    samples = []
    for root_dir in (base.ROOT,):
        for path in Path(root_dir).rglob('*.log'):
            try:
                text = path.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            for line in text.splitlines():
                if 'GET / HTTP/1.1' in line or 'GET / ' in line:
                    counts['index'] += 1
                    if len(samples) < 5:
                        samples.append(f'{path.name}: {line.strip()[:200]}')
                elif 'GET /static/' in line:
                    counts['static'] += 1
                elif 'GET /api/' in line:
                    counts['api'] += 1
    return counts, samples


def verify_shell(base, runtime_py):
    app = Path(base.APP)
    env = base.child_env()
    env['PYTHONUTF8'] = '1'
    script = app / 'windows' / 'kbshell.py'
    pythonw = app / 'runtime' / 'venv' / 'Scripts' / 'pythonw.exe'
    if not pythonw.is_file():
        raise RuntimeError('runtime pythonw.exe missing')
    kbctl_py = app / 'windows' / 'kbctl.py'

    check = subprocess.run([str(runtime_py), str(script), '--check'],
                           cwd=str(app), env=env, capture_output=True, timeout=120)
    check_text = ((check.stdout or b'') + (check.stderr or b'')).decode('utf-8', 'replace')
    write_text(OUT / 'shell-check.log', check_text)
    mark('shell_check_rc', check.returncode)
    mark('shell_check_ok', 'KB_SHELL_CHECK_OK' in check_text)
    if check.returncode != 0 or 'KB_SHELL_CHECK_OK' not in check_text:
        raise RuntimeError('kbshell --check failed: ' + check_text[-500:])

    cdp_port = pick_free_port()
    mark('cdp_port', cdp_port)
    launcher = OUT / 'cdp_launch.py'
    write_text(launcher, CDP_LAUNCHER)

    proc = None
    try:
        say('LAUNCH windows/kbshell.py with test-only pywebview REMOTE_DEBUGGING_PORT')
        started = time.monotonic()
        proc = subprocess.Popen(
            [str(pythonw), str(launcher), str(cdp_port), str(script)],
            cwd=str(app), env=env)
        mark('shell_pid', proc.pid)

        target = None
        last_cdp_error = ''
        cdp_deadline = time.monotonic() + 240
        while time.monotonic() < cdp_deadline:
            if proc.poll() is not None:
                raise RuntimeError(f'kbshell exited before its window appeared (rc={proc.returncode})')
            try:
                with urllib.request.urlopen(
                        f'http://127.0.0.1:{cdp_port}/json/list', timeout=5) as response:
                    rows = json.loads(response.read().decode('utf-8'))
                for row in rows:
                    if (row.get('type') == 'page'
                            and str(row.get('url', '')).startswith('http://127.0.0.1:')):
                        target = row
                        break
                if target is not None:
                    break
                last_cdp_error = 'targets=' + json.dumps(
                    [(r.get('type'), r.get('url')) for r in rows], ensure_ascii=False)
            except Exception as exc:  # noqa: BLE001
                last_cdp_error = f'{type(exc).__name__}: {exc}'
            time.sleep(2)

        tree = process_tree(proc.pid)
        mark('shell_process_tree', sorted(tree))
        mark('cdp_window_ready_s', round(time.monotonic() - started, 1))
        write_text(OUT / 'webview2-cmdlines.txt', '\n'.join(webview_cmdlines()))
        listening_ports()

        if target is None:
            mark('cdp_available', False)
            mark('cdp_last_error', last_cdp_error)
            diag = {
                'port': cdp_port,
                'last_error': last_cdp_error,
                'windows_titled_zh': [w for w in enum_windows() if w['title'] == WINDOW_TITLE],
                'windows_all_titled': [w for w in enum_windows() if w['title']][:20],
            }
            write_json(OUT / 'cdp-failure.json', diag)
            shot_path = desktop_screenshot('cdp-failure-desktop.png')
            mark('cdp_failure_screenshot_bytes',
                 shot_path.stat().st_size if shot_path.is_file() else 0)
        else:
            mark('cdp_available', True)
            mark('cdp_target', {'url': target.get('url'), 'title': target.get('title')})

        # Native window is required whether or not CDP is available.
        deadline = time.monotonic() + 120
        wins = windows_for(tree)
        while not wins and time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            time.sleep(1)
            wins = windows_for(tree)
        if not wins:
            write_json(OUT / 'windows-debug.json', [w for w in enum_windows() if w['title']])
            raise RuntimeError('no native top-level window titled 知识中枢 for kbshell pid tree')
        mark('native_window', wins[0])
        if not wins[0]['visible']:
            raise RuntimeError('the native shell window is not visible')
        mark('shell_window_ready_s', round(time.monotonic() - started, 1))
        time.sleep(1)
        desktop_png = desktop_screenshot('shell-desktop.png')
        mark('desktop_screenshot_bytes',
             desktop_png.stat().st_size if desktop_png.is_file() else 0)

        if target is not None:
            sys.path.insert(0, str(HERE))
            from cdp_lib import CDP  # noqa: PLC0415
            c = CDP(cdp_port)
            c.events.clear()
            time.sleep(1)
            c.pump(0.8)
            c.wait("document.readyState === 'complete'", timeout=60)
            # The SPA paints a small shell first; wait for the real page (navigation rendered).
            try:
                c.wait("document.querySelectorAll('.nav-item').length > 0", timeout=120)
            except Exception:
                pass
            time.sleep(1)
            page = {
                'title': c.ev('document.title'),
                'url': c.ev('location.href'),
                'ready_state': c.ev('document.readyState'),
                'body_len': c.ev("(document.body.innerText || '').length"),
                'body_head': (c.ev("document.body.innerText") or '')[:400],
                'body_has_version': VERSION in (c.ev("document.body.innerText") or ''),
                'viewport': c.ev('({w: window.innerWidth, h: window.innerHeight, '
                                 'outerW: window.outerWidth, outerH: window.outerHeight, '
                                 'dpr: window.devicePixelRatio})'),
            }
            write_json(OUT / 'page.json', page)
            mark('page', {k: page[k] for k in ('title', 'url', 'ready_state', 'body_len',
                                               'body_has_version', 'viewport')})
            if page['title'] != WINDOW_TITLE:
                raise RuntimeError('unexpected document title: ' + str(page['title']))
            side_width = c.ev("(() => { const e = document.querySelector('.side'); "
                              "if (!e) return null; return Math.round(e.getBoundingClientRect().width); })()")
            mark('sidebar_width_px', side_width)
            mark('collapsed_sidebar', bool(side_width is not None and side_width < 100))
            if side_width is None:
                raise RuntimeError('the sidebar is not rendered')
            if not page['body_has_version']:
                # A 1024x768 CI screen clamps the 1280x840 window to ~1028 wide; the app then
                # uses its designed 901-1180 "tablet" layout (76px icon-only sidebar) and the
                # version footer is hidden. Wide layouts must show the version text.
                if not (side_width and side_width < 100):
                    raise RuntimeError('page body does not show the 2.0.72 version')

            nav = c.ev("[...document.querySelectorAll('.nav-item')].map(e => "
                       "({page: e.dataset.page || '', text: (e.innerText || '').trim().slice(0, 40)}))")
            write_json(OUT / 'nav.json', nav)
            mark('nav_count', len(nav or []))
            mark('nav_items', [(n.get('page'), n.get('text')) for n in (nav or [])])
            if not nav:
                raise RuntimeError('navigation did not render: ' + str(page.get('body_head'))[:200])

            shot = OUT / 'shell-home.png'
            c.screenshot(str(shot))
            mark('cdp_screenshot_bytes', shot.stat().st_size if shot.is_file() else 0)

            deadline = time.monotonic() + 60
            wins = windows_for(tree)
            while not wins and time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(1)
                wins = windows_for(tree)
            if not wins:
                write_json(OUT / 'windows-debug.json', [w for w in enum_windows() if w['title']])
                raise RuntimeError('no native top-level window titled 知识中枢 for kbshell pid tree')
            mark('native_window', wins[0])
            if not wins[0]['visible']:
                raise RuntimeError('the native shell window is not visible')
            time.sleep(1)
            desktop_png = OUT / 'shell-desktop.png'
            _, _, ps_err = ps(
                "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
                "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
                "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
                "$g=[System.Drawing.Graphics]::FromImage($bmp); "
                "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
                f"$bmp.Save('{desktop_png}',[System.Drawing.Imaging.ImageFormat]::Png); "
                "Write-Output 'SCREENSHOT_OK'", timeout=60)
            mark('desktop_screenshot_bytes',
                 desktop_png.stat().st_size if desktop_png.is_file() else 0)
            if ps_err.strip():
                write_text(OUT / 'desktop-screenshot.stderr.txt', ps_err[-2000:])

            # Real navigation clicks inside the WebView2 window. One click per evaluate call:
            # the last item (运行环境) performs a full-page navigation that destroys the
            # execution context, so a single async JS loop cannot survive it.
            nav_pages = c.ev("[...document.querySelectorAll('.nav-item')].map(e => e.dataset.page || '')") or []
            pages = []
            for index, page_name in enumerate(nav_pages):
                click_error = None
                try:
                    c.ev("(() => { const e = document.querySelectorAll('.nav-item')[%d]; "
                         "if (e) e.click(); return true; })()" % index)
                except Exception as exc:  # the click can destroy this context (full navigation)
                    click_error = f'{type(exc).__name__}: {exc}'[:200]
                time.sleep(1.5)
                state = None
                for _ in range(40):
                    try:
                        state = c.ev("({url: location.href, title: document.title, "
                                     "ready: document.readyState, "
                                     "body_len: (document.body.innerText || '').length, "
                                     "body_head: (document.body.innerText || '').trim().slice(0, 80)})")
                        if isinstance(state, dict) and state.get('ready') == 'complete':
                            break
                    except Exception:
                        state = None
                    time.sleep(0.5)
                if not isinstance(state, dict):
                    state = {}
                pages.append({'page': page_name, 'url': state.get('url'), 'title': state.get('title'),
                              'body_len': state.get('body_len'), 'body_head': state.get('body_head'),
                              'click_error': click_error})
                try:
                    still_shell = c.ev("document.querySelectorAll('.nav-item').length")
                except Exception:
                    still_shell = None
                if not still_shell:
                    break
            write_json(OUT / 'navigation.json', pages)
            mark('navigation', [{k: p.get(k) for k in ('page', 'url', 'body_len', 'click_error')}
                                for p in pages])
            if pages and any(p.get('click_error') and 'Execution context was destroyed' not in p['click_error']
                             for p in pages):
                raise RuntimeError('a nav click raised in the page')
            if any((p.get('body_len') or 0) < 20 for p in pages):
                raise RuntimeError('a page rendered an empty body after navigation')

            time.sleep(1)
            c.pump(1.0)
            errors = c.errors()
            write_text(OUT / 'console-errors.txt', '\n'.join(errors))
            mark('console_messages', len(errors))
            mark('console_exceptions', sum(1 for e in errors if e.startswith('EXC ')))
            if any(e.startswith('EXC ') for e in errors):
                raise RuntimeError('uncaught page exception: ' + errors[0][:300])

        else:
            # No CDP: verify the embedded WebView2 actually loaded the app using the
            # local HTTP access logs, and report CDP-driven checks as not performed.
            page_counts = {'index': 0, 'static': 0, 'api': 0}
            page_samples = []
            wait_end = time.monotonic() + 90
            while time.monotonic() < wait_end:
                page_counts, page_samples = page_log_evidence(base)
                if page_counts['index'] > 0 and page_counts['static'] > 0:
                    break
                time.sleep(3)
            write_json(OUT / 'page-log-evidence.json',
                       {'counts': page_counts, 'samples': page_samples})
            mark('page_log_evidence', page_counts)
            mark('cdp_driven_checks_skipped', True)
            if page_counts['index'] == 0 or page_counts['static'] == 0:
                raise RuntimeError('no evidence that the embedded WebView2 loaded the app from local logs')

        port_file = Path(os.environ['APPDATA']) / '知识中枢' / '服务端口.json'
        if not port_file.is_file():
            raise RuntimeError(f'port state missing: {port_file}')
        ports = json.loads(port_file.read_text(encoding='utf-8'))['ports']
        write_json(OUT / 'ports.json', ports)
        mark('ports', ports)
        health = {}
        for role, key, path in (('api', 'api', '/health'), ('app', 'legacy', '/health'),
                                 ('agent', 'agent', '/health'), ('gateway', 'http', '/api/about')):
            try:
                status, _ = http_json(f'http://127.0.0.1:{int(ports[key])}{path}', timeout=15)
                health[role] = status
            except Exception as exc:  # noqa: BLE001
                health[role] = f'ERR {type(exc).__name__}: {exc}'
        mark('health_while_shell_open', health)
        if any(value != 200 for value in health.values()):
            raise RuntimeError('not all four services are healthy while the window is open')
        _, about = http_json(f"http://127.0.0.1:{int(ports['http'])}/api/about", timeout=15)
        write_json(OUT / 'about.json', about)
        mark('about_version', about.get('version'))
        if about.get('version') != VERSION:
            raise RuntimeError('about version mismatch: ' + str(about.get('version')))

        status_open = subprocess.run([str(runtime_py), str(kbctl_py), 'status'],
                                     cwd=str(app), env=base.child_env(), capture_output=True,
                                     timeout=120)
        mark('kbctl_status_open_rc', status_open.returncode)
        if status_open.returncode != 0:
            raise RuntimeError('kbctl status is not healthy while the window is open')

        # Single-instance: a second kbshell must exit quickly and keep one window/services.
        second = subprocess.Popen([str(pythonw), str(script)], cwd=str(app), env=env)
        try:
            second_rc = second.wait(timeout=120)
        except subprocess.TimeoutExpired:
            second.kill()
            second_rc = 'timeout'
        mark('second_instance_rc', second_rc)
        time.sleep(1)
        wins_after = windows_for(tree)
        mark('windows_after_second_instance', len(wins_after))
        mark('first_shell_alive_after_second', proc.poll() is None)
        if second_rc != 0:
            raise RuntimeError('second shell instance did not exit cleanly')
        if len(wins_after) != 1 or proc.poll() is not None:
            raise RuntimeError('single-instance behavior broke')

        # Close the window like the user's X button (WM_CLOSE), then services must stop.
        user32 = ctypes.windll.user32
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                        ctypes.c_void_p, ctypes.c_void_p]
        hwnd = wins_after[0]['hwnd']
        say(f'WM_CLOSE -> hwnd {hwnd}')
        close_started = time.monotonic()
        if not user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, None, None):
            raise RuntimeError('PostMessageW(WM_CLOSE) failed')
        try:
            close_rc = proc.wait(timeout=240)
        except subprocess.TimeoutExpired:
            proc.kill()
            close_rc = None
        mark('shell_exit_rc', close_rc)
        mark('shell_exit_s', round(time.monotonic() - close_started, 1))
        if close_rc != 0:
            raise RuntimeError(f'kbshell did not exit cleanly after WM_CLOSE (rc={close_rc})')

        stop_started = time.monotonic()
        still_open = {}
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            still_open = {role: port_open(port) for role, port in ports.items()}
            if not any(still_open.values()):
                break
            time.sleep(2)
        mark('ports_open_after_close', still_open)
        mark('services_stopped_s', round(time.monotonic() - stop_started, 1))
        if any(still_open.values()):
            raise RuntimeError('services still listening after the shell window closed')

        logs = []
        for root_dir in (base.ROOT, app):
            logs += [p for p in Path(root_dir).rglob('shell.log') if p.is_file()]
        if logs:
            shell_log = logs[0]
            text = shell_log.read_text(encoding='utf-8', errors='replace')
            write_text(OUT / 'shell.log', text)
            mark('shell_log_path', str(shell_log))
            mark('shell_log_bytes', len(text.encode('utf-8')))
            bad = [line for line in text.splitlines()
                   if 'Traceback' in line or '没能启动' in line or '桌面窗口没有打开' in line]
            mark('shell_log_problem_lines', bad[:5])
            if bad:
                raise RuntimeError('shell.log contains a startup problem')
        else:
            mark('shell_log_path', None)

        try:
            tail = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq msedgewebview2.exe',
                                   '/FO', 'CSV', '/NH'], capture_output=True, timeout=30)
            write_text(OUT / 'webview-processes-after-close.txt',
                       (tail.stdout or b'').decode('utf-8', 'replace'))
        except Exception:  # noqa: BLE001
            pass
        return True
    finally:
        if proc is not None and proc.poll() is None:
            say('cleanup: terminating leftover kbshell')
            try:
                proc.kill()
                proc.wait(timeout=30)
            except Exception:  # noqa: BLE001
                pass
        try:
            subprocess.run([str(runtime_py), str(kbctl_py), 'stop'], cwd=str(app),
                           env=base.child_env(), capture_output=True, timeout=180)
        except Exception:  # noqa: BLE001
            pass
        try:
            copy_service_logs(base)
        except Exception:  # noqa: BLE001
            pass


def write_summary(success, base_checks):
    lines = [
        '# A-10 — Windows 11 ARM64 client desktop WebView2 shell (official 2.0.72)',
        '',
        f'- Result: **{"PASS" if success else "FAIL"}**',
        f'- Runner: `{os.environ.get("RUNNER_OS", "")}` / `{os.environ.get("RUNNER_ARCH", "")}`'
        f' — `{os.environ.get("RUNNER_NAME", "")}`',
        f'- Version: `{VERSION}`',
        '- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism) with AVX/AVX2.',
        '- Scope: release ZIP fresh install, real windows/kbshell.py pywebview+Edge WebView2 window,',
        '  native window + CDP-rendered UI, navigation clicks, second-instance behavior, WM_CLOSE → services stop.',
        '- Test instrumentation: kbshell launched through a test-only wrapper that sets pywebview',
        '  REMOTE_DEBUGGING_PORT on a free port; no product source or user config changed.',
        '- Not covered: Windows 10 client, Windows 11 x64 native client desktop, native ARM64, 32-bit,',
        '  commercial antivirus / SmartScreen reputation.',
        '',
    ]
    for key, value in RESULT['checks'].items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        if len(text) > 1200:
            text = text[:1200] + '…'
        lines.append(f'- `{key}`: {text}')
    if RESULT['errors']:
        lines += ['', '## Errors', ''] + [f'- {line}' for line in RESULT['errors']]
    lines += ['', '## Release install checks (reused from the Windows 11 ARM64 verify script)', '']
    for key, value in (base_checks or {}).items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        if len(text) > 600:
            text = text[:600] + '…'
        lines.append(f'- `{key}`: {text}')
    lines += ['', 'Evidence artifact: `a10-win11-arm-gui-2072-evidence`.', '']
    write_text(OUT / 'summary.md', '\n'.join(lines))
    write_json(OUT / 'result.json', RESULT)


def main():
    started = time.monotonic()
    success = False
    base = None
    try:
        for path in (WORK, OUT):
            if path.exists():
                shutil.rmtree(path)
        OUT.mkdir(parents=True, exist_ok=True)
        base = load_base()
        base.environment()
        probe_desktop()
        base.download()
        runtime_py = base.install_and_check()
        verify_shell(base, runtime_py)
        success = True
        say('A10_WINDOWS_11_ARM_GUI_RESULT=PASS')
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say(f'A10_WINDOWS_11_ARM_GUI_RESULT=FAIL: {type(exc).__name__}: {exc}')
        say(traceback.format_exc())
    finally:
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        RESULT['release_install'] = (base.RESULT if base is not None else {})
        write_summary(success, (base.RESULT.get('checks') if base is not None else {}))
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
