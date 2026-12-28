#!/usr/bin/env python3
"""A-10: full user flow on a real Windows 11 x64 **client desktop** guest.

Runs INSIDE the QEMU/KVM Windows 11 Enterprise (x64, client) VM as the
auto-logged-in user. Uses only the public 2.0.77 Windows ZIP and the shipped
user-facing entries:

  1. environment (edition/build/arch/session/AVX/Python/WebView2).
  2. official `windows\\安装知识中枢.cmd --root <empty root> --yes --no-start`.
  3. `windows\\启动知识中枢.cmd` -> native window titled 知识中枢 + four services.
  4. real PaddleOCR of an image-only PDF through the gateway, exact search.
  5. WM_CLOSE on the window stops the shell and all four services.

Writes every log/result under --out (the KBOUT FAT disk mounted read-write);
the Linux host extracts and archives them after the guest shuts down.
No model, API key or user credential is used.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import platform
import socket
import subprocess
import sys
import sysconfig
import time
import traceback
import urllib.parse
import urllib.request
import winreg
from pathlib import Path

VERSION = '2.0.77'
APP_NAME = '知识中枢'
PORTS = (8765, 8766, 8770, 8771)
RESULT = {'version': VERSION, 'checks': {}, 'errors': []}

OUT = Path('D:\\')
APP = Path('C:\\kb-a10\\release')
ROOT = Path('C:\\kb-a10\\kb-root')
FIXTURE = Path('D:\\ocr-scan-ci.pdf')


def say(message=''):
    print(message, flush=True)


def mark(name, value):
    RESULT['checks'][name] = value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > 900:
        text = text[:900] + '...'
    say(f'CHECK {name}: {text}')


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text or '', encoding='utf-8')


def write_json(path: Path, value) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def decode(data) -> str:
    if not data:
        return ''
    if isinstance(data, str):
        return data
    return data.decode('utf-8', 'replace')


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


def child_env() -> dict:
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env.pop('PYTHONPATH', None)
    env['KB_WINDOWS_SETUP_NO_BROWSER'] = '1'
    env['KB_SETUP_NO_BROWSER'] = '1'
    return env


def run_capture(name, cmd, *, timeout, cwd=None, env=None):
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    try:
        proc = subprocess.run([str(x) for x in cmd], cwd=str(cwd) if cwd else None,
                              env=env or child_env(), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout)
        text = decode(proc.stdout)
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        text = decode(exc.stdout)
        rc = 124
        text += f'\n[TIMEOUT after {timeout}s]\n'
    except Exception as exc:  # noqa: BLE001
        text = f'[launch error] {type(exc).__name__}: {exc}\n'
        rc = 127
    write_text(OUT / f'{name}.log', text)
    say(f'END {name}: rc={rc} elapsed={round(time.monotonic() - started, 1)}s')
    tail = text.strip()[-1000:]
    if tail:
        say(tail)
    return rc, text


def run_to_file(name, cmd, *, timeout, cwd=None, env=None):
    """Never use a pipe for 启动知识中枢.cmd: pythonw inherits the handles."""
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    logpath = OUT / f'{name}.log'
    rc = 127
    try:
        with open(logpath, 'wb') as f:
            proc = subprocess.Popen([str(x) for x in cmd], cwd=str(cwd) if cwd else None,
                                    env=env or child_env(), stdin=subprocess.DEVNULL,
                                    stdout=f, stderr=subprocess.STDOUT)
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.STDOUT, timeout=60)
                rc = 124
    except Exception as exc:  # noqa: BLE001
        say(f'[launch error] {type(exc).__name__}: {exc}')
        if not logpath.exists():
            logpath.write_text(f'[launch error] {type(exc).__name__}: {exc}\n', encoding='utf-8')
    text = logpath.read_text(encoding='utf-8', errors='replace')
    say(f'END {name}: rc={rc} elapsed={round(time.monotonic() - started, 1)}s')
    tail = text.strip()[-1000:]
    if tail:
        say(tail)
    return rc, text


def ps(command, timeout=60):
    full = ("$ErrorActionPreference='SilentlyContinue'; "
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); " + command)
    encoded = base64.b64encode(full.encode('utf-16le')).decode('ascii')
    proc = subprocess.run(['powershell.exe', '-NoProfile', '-EncodedCommand', encoded],
                          capture_output=True, timeout=timeout)
    return (proc.returncode,
            (proc.stdout or b'').decode('utf-8', 'replace'),
            (proc.stderr or b'').decode('utf-8', 'replace'))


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
        out.append({'hwnd': int(hwnd or 0), 'title': title.value, 'class': klass.value,
                    'pid': int(pid.value), 'visible': bool(user32.IsWindowVisible(hwnd)),
                    'rect': [rect.left, rect.top, rect.right, rect.bottom]})
        return True

    user32.EnumWindows(enum_proc(callback), 0)
    return out


def shell_windows():
    return [w for w in enum_windows() if w.get('title') == APP_NAME and w.get('visible')]


def kbshell_pids():
    command = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*kbshell.py*' } "
               "| ForEach-Object { $_.ProcessId }")
    _rc, out, _err = ps(command, timeout=60)
    return sorted({int(x) for x in out.split() if x.strip().isdigit()})


def close_window(hwnd):
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    return bool(user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, None, None))


def kill_kbshell():
    pids = kbshell_pids()
    for pid in pids:
        try:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.STDOUT, timeout=60)
        except Exception:  # noqa: BLE001
            pass
    return pids


def registry_values():
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r'SOFTWARE\Microsoft\Windows NT\CurrentVersion') as key:
            for name in ('ProductName', 'DisplayVersion', 'EditionID', 'InstallationType',
                         'CurrentBuild', 'CurrentBuildNumber', 'UBR', 'CurrentVersion',
                         'BuildLabEx', 'ReleaseId'):
                try:
                    out[name] = str(winreg.QueryValueEx(key, name)[0])
                except OSError:
                    pass
    except OSError as exc:
        out['error'] = str(exc)
    return out


def environment():
    kernel32 = ctypes.windll.kernel32
    session_id = ctypes.c_ulong(0)
    kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id))
    machine_names = {0: 'unknown', 0x14c: 'x86', 0x8664: 'amd64', 0xaa64: 'arm64'}
    wow = {}
    try:
        pm = ctypes.c_ushort(0)
        nm = ctypes.c_ushort(0)
        if kernel32.IsWow64Process2(kernel32.GetCurrentProcess(), ctypes.byref(pm), ctypes.byref(nm)):
            wow = {'process_machine': machine_names.get(pm.value, hex(pm.value)),
                   'native_machine': machine_names.get(nm.value, hex(nm.value))}
    except Exception as exc:  # noqa: BLE001
        wow = {'error': f'{type(exc).__name__}: {exc}'}
    features = {}
    for label, code in (('avx', 39), ('avx2', 40)):
        try:
            features[label] = bool(kernel32.IsProcessorFeaturePresent(code))
        except Exception:  # noqa: BLE001
            features[label] = None
    is_admin = False
    try:
        is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        pass
    _rc, groups, _err = ps('whoami /groups', timeout=60)
    admin_group = 'S-1-5-32-544' in groups
    _rc, user_text, _ = ps('whoami', timeout=60)
    _rc, desktop_text, _err = ps(
        '$s=[ordered]@{};'
        '$s.explorer=@(Get-Process explorer -ErrorAction SilentlyContinue|ForEach-Object{"$($_.Id)/s$($_.SessionId)"})-join",";'
        '$s.webview2=@(foreach($d in @("C:\\Program Files (x86)\\Microsoft\\EdgeWebView\\Application","C:\\Program Files\\Microsoft\\EdgeWebView\\Application"))'
        '{if(Test-Path $d){foreach($v in Get-ChildItem $d -Directory){"$d|$($v.Name)"}}})-join";";'
        '$s.screen=try{Add-Type -AssemblyName System.Windows.Forms;[System.Windows.Forms.Screen]::PrimaryScreen.Bounds|ForEach-Object{"$($_.Width)x$($_.Height)"}}catch{"unknown"};'
        '$s|ConvertTo-Json -Compress', timeout=60)
    desktop = {}
    for line in desktop_text.splitlines():
        if line.strip().startswith('{'):
            try:
                desktop = json.loads(line.strip())
            except json.JSONDecodeError:
                pass
    info = {
        'os': platform.platform(), 'win32_ver': list(platform.win32_ver()),
        'registry': registry_values(), 'machine': platform.machine(),
        'processor_architecture': os.environ.get('PROCESSOR_ARCHITECTURE', ''),
        'processor_identifier': os.environ.get('PROCESSOR_IDENTIFIER', ''),
        'user': (user_text or '').strip(), 'is_admin': is_admin,
        'admin_group_member': admin_group, 'session_id': session_id.value,
        'wow64': wow, 'cpu_features': features,
        'python': sys.version, 'python_executable': sys.executable,
        'python_bits': 64 if sys.maxsize > 2 ** 32 else 32,
        'python_platform': sysconfig.get_platform(),
        'desktop': desktop,
    }
    write_json(OUT / 'environment.json', info)
    mark('environment', {k: info[k] for k in ('os', 'user', 'is_admin', 'admin_group_member',
                                              'session_id', 'machine', 'wow64', 'cpu_features',
                                              'python', 'python_platform', 'registry', 'desktop')})
    return info


def probe_interpreter(name, command):
    probe = OUT / f'{name}.cmd'
    write_text(probe, '@echo off\n' + command + '\n')
    return run_capture(name, ['cmd.exe', '/d', '/c', str(probe)], timeout=90)


def parse_json_text(text, name):
    stripped = text.strip()
    start = stripped.find('{')
    if start < 0:
        raise RuntimeError(f'{name}: no JSON object in output')
    try:
        return json.loads(stripped[start:])
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{name}: invalid JSON: {exc}') from exc


def pointer_file():
    appdata = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
    return Path(appdata) / APP_NAME / '知识存储位置.txt'


def upload_file(url, path: Path, timeout: int):
    boundary = '----kbA10VM' + os.urandom(12).hex()
    prefix = (
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="files"; filename="{path.name}"\r\n'
        'Content-Type: application/pdf\r\n\r\n'
    ).encode('ascii')
    suffix = f'\r\n--{boundary}--\r\n'.encode('ascii')
    body = prefix + path.read_bytes() + suffix
    request = urllib.request.Request(
        url, data=body, method='POST',
        headers={'Content-Type': f'multipart/form-data; boundary={boundary}',
                 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        return response.status, json.loads(raw.decode('utf-8'))


def http_json(url, timeout=30):
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return response.status, json.loads(body.decode('utf-8'))


def wait_health(port, path, timeout=180):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            status, body = http_json(f'http://127.0.0.1:{port}{path}', timeout=10)
            if status == 200:
                return body
            last = (status, body)
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
        time.sleep(3)
    raise RuntimeError(f'port {port}{path} not healthy in {timeout}s: {last}')


def main():
    global OUT, APP, ROOT, FIXTURE
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='D:\\')
    parser.add_argument('--app', default='C:\\kb-a10\\release')
    parser.add_argument('--root', default='C:\\kb-a10\\kb-root')
    parser.add_argument('--fixture', default='D:\\ocr-scan-ci.pdf')
    args = parser.parse_args()
    OUT = Path(args.out)
    APP = Path(args.app)
    ROOT = Path(args.root)
    FIXTURE = Path(args.fixture)
    started = time.monotonic()
    success = False
    runtime_py = None
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        mark('out_dir', str(OUT))
        mark('app_dir', str(APP))
        mark('root_dir', str(ROOT))
        environment()

        setup = APP / 'windows' / 'setup.py'
        if not setup.is_file():
            raise RuntimeError(f'windows/setup.py missing under {APP}')
        mark('release_root', APP.name)

        env = child_env()
        _rc, pre_text = run_capture(
            'precheck', [sys.executable, str(setup), '--check', '--json'],
            timeout=180, cwd=APP, env=env)
        try:
            pre = parse_json_text(pre_text, 'precheck')
        except Exception as exc:  # noqa: BLE001
            pre = {'parse_error': str(exc), 'raw_tail': pre_text[-500:]}
        write_json(OUT / 'precheck.json', pre)
        mark('precheck_ok', pre.get('ok'))
        mark('precheck_python_platform', pre.get('python_platform'))
        mark('precheck_python_problem', pre.get('python_problem'))

        py_rc, py_text = probe_interpreter(
            'py-launcher-probe',
            'py -3.12 -c "import sys,sysconfig;print(sys.executable);print(sys.version);print(sysconfig.get_platform())"')
        mark('py_launcher_probe_rc', py_rc)
        mark('py_launcher_probe', py_text.strip()[:500])
        python_rc, python_text = probe_interpreter(
            'python-probe',
            'python -c "import sys,sysconfig;print(sys.executable);print(sys.version);print(sysconfig.get_platform())"')
        mark('python_probe_rc', python_rc)
        mark('python_probe', python_text.strip()[:500])
        mark('path_head', os.environ.get('PATH', '')[:500])
        branch = 'py -3.12' if py_rc == 0 else 'python'
        mark('interpreter_branch', branch)
        if branch == 'python' and (python_rc != 0 or 'win-amd64' not in python_text):
            raise RuntimeError(f'no usable x64 Python 3.12 on PATH: rc={python_rc} {python_text[:300]!r}')

        install_cmd = APP / 'windows' / '安装知识中枢.cmd'
        if not install_cmd.is_file():
            raise RuntimeError('shipped installer .cmd missing')
        install_started = time.monotonic()
        rc, text = run_capture(
            'install-cmd',
            ['cmd.exe', '/d', '/c', str(install_cmd), '--root', str(ROOT), '--yes', '--no-start'],
            timeout=5400, cwd=OUT, env=env)
        mark('install_cmd_rc', rc)
        mark('install_cmd_elapsed_s', round(time.monotonic() - install_started, 1))
        mark('install_cmd_reported_done', '安装完成' in text)
        if rc != 0:
            raise RuntimeError('official installer .cmd failed rc=%s: %s' % (rc, text[-600:]))

        _rc, post_text = run_capture(
            'postcheck', [sys.executable, str(setup), '--check', '--json'],
            timeout=360, cwd=APP, env=env)
        post = parse_json_text(post_text, 'postcheck')
        write_json(OUT / 'postcheck.json', post)
        mark('postcheck_ok', post.get('ok'))
        mark('postcheck_steps', post.get('steps'))
        mark('postcheck_python_platform', post.get('python_platform'))
        mark('postcheck_python_problem', post.get('python_problem'))
        mark('postcheck_onnxruntime_problem', post.get('onnxruntime_problem'))
        mark('postcheck_ocr_problem', post.get('ocr_problem'))
        if not post.get('ok'):
            raise RuntimeError('installed runtime did not pass setup --check')

        runtime_py = APP / 'runtime' / 'venv' / 'Scripts' / 'python.exe'
        if not runtime_py.is_file():
            raise RuntimeError('installed runtime Python is missing')
        mark('runtime_python_exists', True)

        pointer = pointer_file()
        mark('pointer_path', str(pointer))
        mark('pointer_after_install_exists', pointer.is_file())
        mark('pointer_after_install_points_to_root',
             pointer.is_file() and pointer.read_text(encoding='utf-8').strip() == str(ROOT))

        start_cmd = APP / 'windows' / '启动知识中枢.cmd'
        rc, text = run_to_file('start-cmd', ['cmd.exe', '/d', '/c', str(start_cmd)],
                               timeout=120, cwd=OUT, env=env)
        mark('start_cmd_rc', rc)
        mark('start_cmd_output', text.strip()[-400:])
        if rc != 0:
            raise RuntimeError('official start .cmd failed rc=%s: %s' % (rc, text[-500:]))

        say('WAIT for kbshell window titled 知识中枢')
        deadline = time.monotonic() + 300
        pids = []
        wins = []
        while time.monotonic() < deadline:
            pids = kbshell_pids()
            wins = shell_windows()
            if pids and wins:
                break
            time.sleep(3)
        mark('kbshell_pids', pids)
        mark('shell_window_count', len(wins))
        mark('shell_window', wins[0] if wins else None)
        window_ok = bool(wins)
        if not wins:
            mark('window_missing', True)
            _rc, extra, _err = ps(
                'Get-Process | Where-Object { $_.ProcessName -like "python*" -or $_.ProcessName -like "msedgewebview2*" } '
                '| Select-Object Id,ProcessName,MainWindowTitle,SessionId | ConvertTo-Json -Compress', timeout=60)
            mark('window_debug_processes', extra.strip()[:800])
            RESULT['errors'].append(
                'no native window titled 知识中枢 appeared from 启动知识中枢.cmd')

        report = Path(os.environ['APPDATA']) / APP_NAME / '服务端口.json'
        ports = json.loads(report.read_text(encoding='utf-8'))['ports']
        write_json(OUT / 'ports.json', ports)
        mark('ports', ports)
        health = {}
        for role, key, path in (('api', 'api', '/health'), ('app', 'legacy', '/health'),
                                ('agent', 'agent', '/health'), ('gateway', 'http', '/api/about')):
            health[role] = wait_health(int(ports[key]), path)
        write_json(OUT / 'health.json', health)
        mark('health_all_200', all(health.values()))
        gateway = f"http://127.0.0.1:{int(ports['http'])}"
        _status, about = http_json(gateway + '/api/about')
        write_json(OUT / 'about.json', about)
        mark('about', {k: about.get(k) for k in ('version', 'commit', 'ok')})
        if about.get('version') != VERSION:
            raise RuntimeError(f'about version mismatch: {about.get("version")}')
        ports_before = {str(p): port_open(p) for p in PORTS}
        mark('ports_open_with_shell', ports_before)
        if not all(ports_before.values()):
            raise RuntimeError('not all four services are listening: %r' % (ports_before,))

        if not FIXTURE.is_file():
            raise RuntimeError(f'OCR fixture missing: {FIXTURE}')
        mark('ocr_fixture_bytes', FIXTURE.stat().st_size)
        upload_started = time.monotonic()
        upload_status, uploaded = upload_file(gateway + '/api/upload?sync=1', FIXTURE, timeout=2400)
        write_json(OUT / 'upload.json', uploaded)
        mark('upload_http', upload_status)
        mark('upload_elapsed_s', round(time.monotonic() - upload_started, 1))
        proc = uploaded.get('processed') or {}
        mark('upload_ingested', proc.get('ingested'))
        mark('upload_details', proc.get('details'))
        if upload_status != 200 or not uploaded.get('ok') or proc.get('ingested') != 1:
            raise RuntimeError('OCR PDF did not ingest successfully')

        search_url = gateway + '/api/search?' + urllib.parse.urlencode(
            {'q': '20261227', 'k': '5', 'slim': '1', 'nocache': '1'})
        found = None
        for attempt in range(10):
            search_status, searched = http_json(search_url, timeout=180)
            write_json(OUT / f'search-{attempt + 1}.json', searched)
            if search_status == 200 and int(searched.get('count') or 0) > 0:
                found = searched
                break
            time.sleep(4)
        if not found:
            raise RuntimeError('OCR serial number was not searchable')
        rows = found.get('results') or []
        first = rows[0]
        evidence = {'count': found.get('count'), 'mode': found.get('mode'),
                    'source': first.get('source'), 'matched': first.get('matched'),
                    'exact': first.get('exact'),
                    'text_contains_serial': '20261227' in (first.get('text') or ''),
                    'text_excerpt': (first.get('text') or '')[:500]}
        write_json(OUT / 'search-evidence.json', evidence)
        mark('search_evidence', evidence)
        if not evidence['text_contains_serial']:
            raise RuntimeError('search hit does not contain the OCR-only serial')
        mark('search_hit', True)

        if wins:
            hwnd = wins[0]['hwnd']
            say(f'WM_CLOSE -> hwnd {hwnd}')
            close_started = time.monotonic()
            if not close_window(hwnd):
                raise RuntimeError('PostMessageW(WM_CLOSE) failed')
            deadline = time.monotonic() + 240
            ports_after = {}
            pids_after = []
            while time.monotonic() < deadline:
                ports_after = {str(p): port_open(p) for p in PORTS}
                pids_after = kbshell_pids()
                if not any(ports_after.values()) and not pids_after:
                    break
                time.sleep(2)
            mark('ports_open_after_close', ports_after)
            mark('kbshell_pids_after_close', pids_after)
            mark('shell_close_to_all_gone_s', round(time.monotonic() - close_started, 1))
            if any(ports_after.values()) or pids_after:
                raise RuntimeError('services or kbshell still alive after WM_CLOSE')
        success = window_ok
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say('FAILED: ' + RESULT['errors'][-1])
        say(traceback.format_exc())
    finally:
        try:
            leftovers = kill_kbshell()
            if leftovers:
                say(f'cleanup: taskkill left kbshell pids {leftovers}')
        except Exception as exc:  # noqa: BLE001
            say(f'cleanup kbshell failed: {exc}')
        try:
            if runtime_py is not None and runtime_py.is_file():
                kbctl_py = APP / 'windows' / 'kbctl.py'
                if kbctl_py.is_file():
                    subprocess.run([str(runtime_py), str(kbctl_py), 'stop'],
                                   cwd=str(APP), env=child_env(), stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, timeout=240)
        except Exception:  # noqa: BLE001
            pass
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        write_json(OUT / 'result.json', RESULT)
        lines = ['# A-10 Windows 11 x64 client desktop guest verification', '',
                 f'- version: {VERSION}', f'- success: {success}',
                 f'- elapsed_s: {RESULT["elapsed_s"]}', f'- errors: {RESULT["errors"]}', '',
                 '## Checks', '']
        for key, value in RESULT['checks'].items():
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            lines.append(f'- {key}: {text}')
        write_text(OUT / 'summary.md', '\n'.join(lines) + '\n')
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
