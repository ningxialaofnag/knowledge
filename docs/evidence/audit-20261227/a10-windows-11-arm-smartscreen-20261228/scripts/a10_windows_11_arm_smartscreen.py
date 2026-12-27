#!/usr/bin/env python3
"""A-10 supplement: Mark-of-the-Web / SmartScreen behaviour and 32-bit refusal.

Runs only on a GitHub-hosted windows-11-arm runner (Windows 11 client desktop,
ARM64 host, x64 Python 3.12.10 under Prism). Uses only public artefacts:
  - the published 2.0.72 Windows ZIP (GitHub Releases)
  - the official python.org embeddable 32-bit Python 3.12.10

It never installs 知识中枢, never starts its services, uses no credential and
sends no private content anywhere. Mark-of-the-Web is simulated the way a
browser download marks files (NTFS Zone.Identifier, ZoneId=3), then the two
user-facing .cmd entry points extracted from the official ZIP are launched via
ShellExecute (os.startfile, the same path as Explorer double-click).
"""
from __future__ import annotations

import base64
import csv
import ctypes
import hashlib
import io
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path

VERSION = '2.0.72'
ZIP_NAME = f'KnowledgeHub-{VERSION}-Windows-x64.zip'
ZIP_URL = ('https://github.com/ningxialaofnag/knowledge/releases/download/'
           f'v{VERSION}/{ZIP_NAME}')
ZIP_SHA256 = 'a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2'
PY32_NAME = 'python-3.12.10-embed-win32.zip'
PY32_URL = f'https://www.python.org/ftp/python/3.12.10/{PY32_NAME}'

TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-smartscreen-{VERSION}'
OUT = TEMP / 'kb-a10-smartscreen-out'
RESULT = {'version': VERSION, 'scope': 'Mark-of-the-Web/SmartScreen and 32-bit refusal',
          'checks': {}, 'errors': []}
SUMMARY = []

SECURITY_TITLE_TERMS = (
    'security warning', '安全警告', 'windows protected your pc',
    'windows 已保护你的电脑', 'smartscreen', '智能屏幕',
)
MOTW = '[ZoneTransfer]\r\nZoneId=3\r\n'


def say(message: str = '') -> None:
    print(message, flush=True)


def mark(name: str, value) -> None:
    RESULT['checks'][name] = value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    say(f'CHECK {name}: {text}')


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def write_json(path: Path, value) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def ps(command: str, timeout: int = 90):
    full = ("$ErrorActionPreference='SilentlyContinue'; "
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); " + command)
    encoded = base64.b64encode(full.encode('utf-16le')).decode('ascii')
    proc = subprocess.run(['powershell.exe', '-NoProfile', '-EncodedCommand', encoded],
                          capture_output=True, timeout=timeout)
    return (proc.returncode,
            (proc.stdout or b'').decode('utf-8', 'replace'),
            (proc.stderr or b'').decode('utf-8', 'replace'))


def run(name: str, cmd, *, timeout: int, ok_codes=(0,), cwd=None):
    say(f'RUN {name}: {Path(str(cmd[0])).name} ...')
    started = time.monotonic()
    try:
        proc = subprocess.run([str(x) for x in cmd], cwd=str(cwd) if cwd else None,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout)
        text = (proc.stdout or b'').decode('utf-8', 'replace')
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or b''
        text = raw if isinstance(raw, str) else raw.decode('utf-8', 'replace')
        text += f'\n[TIMEOUT after {timeout}s]\n'
        rc = 124
    except Exception as exc:  # noqa: BLE001
        text = f'[launch error] {type(exc).__name__}: {exc}\n'
        rc = 125
    elapsed = round(time.monotonic() - started, 1)
    write_text(OUT / f'{name}.log', text)
    say(f'END {name}: rc={rc} elapsed={elapsed}s log={name}.log')
    tail = text[-2000:]
    if tail.strip():
        say(tail)
    if rc not in ok_codes:
        raise RuntimeError(f'{name} failed rc={rc} (see {name}.log)')
    return rc, text


def download(url: str, dest: Path, expected_sha: str | None = None) -> dict:
    say(f'DOWNLOAD {url}')
    part = dest.with_name(dest.name + '.part')
    part.parent.mkdir(parents=True, exist_ok=True)
    last = None
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(
                url, headers={'User-Agent': f'kb-a10-ci/{VERSION}'})
            with urllib.request.urlopen(request, timeout=120) as response, open(part, 'wb') as out:
                total = int(response.headers.get('Content-Length') or 0)
                got = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
            if total and got != total:
                raise RuntimeError(f'truncated download {got}/{total}')
            digest = hashlib.sha256(part.read_bytes()).hexdigest()
            if expected_sha is not None and digest != expected_sha:
                raise RuntimeError(f'sha256 mismatch: {digest} != {expected_sha}')
            os.replace(part, dest)
            info = {'bytes': dest.stat().st_size, 'sha256': digest}
            say(f'DOWNLOADED {dest.name} bytes={info["bytes"]} sha256={digest}')
            return info
        except Exception as exc:  # noqa: BLE001
            last = exc
            say(f'download attempt {attempt} failed: {exc}')
            try:
                part.unlink()
            except OSError:
                pass
            time.sleep(5 * attempt)
    raise RuntimeError(f'download failed for {url}: {last}')


def parse_json_text(text: str, name: str) -> dict:
    stripped = text.strip()
    start = stripped.find('{')
    if start < 0:
        raise RuntimeError(f'{name}: no JSON object in output')
    try:
        return json.loads(stripped[start:])
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{name}: invalid JSON: {exc}') from exc


def _powershell_os_info() -> dict:
    command = (
        "$o=Get-CimInstance Win32_OperatingSystem;"
        "$p=Get-CimInstance Win32_Processor|Select-Object -First 1;"
        "$r=Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion';"
        "[pscustomobject]@{Caption=$o.Caption;Version=$o.Version;Build=$o.BuildNumber;"
        "OSArchitecture=$o.OSArchitecture;ProductType=$o.ProductType;"
        "Processor=$p.Name;Cores=$p.NumberOfCores;ProductName=$r.ProductName;"
        "DisplayVersion=$r.DisplayVersion;InstallationType=$r.InstallationType;"
        "EditionID=$r.EditionID}|ConvertTo-Json -Compress"
    )
    proc = subprocess.run(
        ['powershell', '-NoProfile', '-Command', command],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180,
    )
    text = (proc.stdout or b'').decode('utf-8', 'replace').strip()
    if proc.returncode != 0:
        raise RuntimeError(f'Windows OS probe failed rc={proc.returncode}: {text[:500]}')
    return json.loads(text)


def probe_desktop() -> dict:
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
    if str(info.get('user_interactive')) != 'True':
        raise RuntimeError('runner session is not interactive: ' + json.dumps(info, ensure_ascii=False))
    return info


def environment() -> None:
    kernel32 = ctypes.windll.kernel32
    os_info = _powershell_os_info()
    write_json(OUT / 'os-info.json', os_info)
    session_id = ctypes.c_ulong(0)
    kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id))
    info = {
        'os': platform.platform(),
        'win32_ver': list(platform.win32_ver()),
        'windows': os_info,
        'session_id': session_id.value,
        'machine': platform.machine(),
        'processor_architecture': os.environ.get('PROCESSOR_ARCHITECTURE', ''),
        'processor_identifier': os.environ.get('PROCESSOR_IDENTIFIER', ''),
        'python': sys.version.replace('\n', ' '),
        'python_platform': sysconfig.get_platform(),
        'python_bits': struct.calcsize('P') * 8,
        'cpu_count': os.cpu_count(),
        'user': os.environ.get('USERNAME', ''),
        'is_admin': bool(ctypes.windll.shell32.IsUserAnAdmin()),
        'runner_os': os.environ.get('RUNNER_OS', ''),
        'runner_arch': os.environ.get('RUNNER_ARCH', ''),
        'runner_name': os.environ.get('RUNNER_NAME', ''),
    }
    write_json(OUT / 'environment.json', info)
    say('ENVIRONMENT ' + json.dumps(info, ensure_ascii=False))
    if info['python_platform'] != 'win-amd64' or info['python_bits'] != 64:
        raise RuntimeError('expected Windows x64 (win-amd64) Python 3.12')
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError(f'expected Python 3.12, got {sys.version_info[:3]}')
    if not info['os'].lower().startswith('windows'):
        raise RuntimeError('not a Windows runner')
    if str(os_info.get('InstallationType', '')).lower() != 'client':
        raise RuntimeError(f"expected a Windows client desktop OS, got {os_info.get('InstallationType')!r}")
    if 'ARM' not in str(os_info.get('OSArchitecture', '')).upper():
        raise RuntimeError(f"expected an ARM64 Windows host, got {os_info.get('OSArchitecture')!r}")
    mark('os_caption', os_info.get('Caption'))
    mark('os_version', f"{os_info.get('Version')} build {os_info.get('Build')} ({os_info.get('DisplayVersion')})")
    mark('os_architecture', os_info.get('OSArchitecture'))
    mark('os_installation_type', os_info.get('InstallationType'))
    mark('python', f"{sys.version.split()[0]} {info['python_platform']} {info['python_bits']}-bit")
    mark('user', info['user'])
    mark('is_admin', info['is_admin'])
    mark('session_id', info['session_id'])
    mark('desktop', probe_desktop())


def extract_release() -> Path:
    zip_path = WORK / ZIP_NAME
    say(f'EXTRACT {ZIP_NAME}')
    app = WORK / 'app'
    app.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f'corrupt ZIP member: {bad}')
        archive.extractall(app)
    if not (app / 'windows' / 'setup.py').is_file():
        children = [p for p in app.iterdir() if p.is_dir()]
        if len(children) == 1:
            app = children[0]
    if not (app / 'windows' / 'setup.py').is_file():
        raise RuntimeError('windows/setup.py missing from released ZIP')
    return app


def python32_refusal(app: Path) -> dict:
    zip32 = WORK / PY32_NAME
    download(PY32_URL, zip32)
    target = WORK / 'py32'
    say(f'EXTRACT {PY32_NAME}')
    with zipfile.ZipFile(zip32) as archive:
        archive.extractall(target)
    py32 = target / 'python.exe'
    if not py32.is_file():
        raise RuntimeError('32-bit embeddable Python did not contain python.exe')
    probe_code = (
        "import json,platform,struct,sys,sysconfig;"
        "print(json.dumps({'version':sys.version.split()[0],"
        "'bits':struct.calcsize('P')*8,'platform':sysconfig.get_platform(),"
        "'machine':platform.machine()}))"
    )
    _, text = run('python32-probe', [py32, '-c', probe_code], timeout=120)
    info = parse_json_text(text, 'python32-probe')
    write_json(OUT / 'python32-probe.json', info)
    mark('python32_interpreter', info)
    if int(info.get('bits') or 0) != 32:
        raise RuntimeError(f"expected a 32-bit interpreter, got {info.get('bits')!r}")

    rc, text = run('python32-precheck', [py32, str(app / 'windows' / 'setup.py'), '--check', '--json'],
                   timeout=240, ok_codes=(0, 1), cwd=app)
    pre = parse_json_text(text, 'python32-precheck')
    write_json(OUT / 'python32-precheck.json', pre)
    summary = {
        'rc': rc,
        'ok': pre.get('ok'),
        'python': pre.get('python'),
        'python_bits': pre.get('python_bits'),
        'python_platform': pre.get('python_platform'),
        'python_problem': pre.get('python_problem'),
    }
    mark('python32_precheck', summary)
    accepted = pre.get('ok') is True and not pre.get('python_problem')
    if accepted:
        raise RuntimeError('installer precheck accepted the 32-bit interpreter')
    if not pre.get('python_problem'):
        raise RuntimeError('installer gave no python_problem for the 32-bit interpreter')
    return summary


class RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


def enum_windows() -> list[dict]:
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


def child_texts(hwnd: int) -> list[str]:
    user32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    out = []

    def callback(h, _lparam):
        length = user32.GetWindowTextLengthW(h)
        if length:
            title = ctypes.create_unicode_buffer(length + 2)
            user32.GetWindowTextW(h, title, length + 1)
            if title.value.strip():
                out.append(title.value.strip())
        return True

    user32.EnumChildWindows(ctypes.c_void_p(int(hwnd)), enum_proc(callback), 0)
    return out[:50]


def is_security_dialog(window: dict) -> bool:
    title = (window.get('title') or '').lower()
    if any(term in title for term in SECURITY_TITLE_TERMS):
        return True
    # Windows' classic "Open File - Security Warning" / standard message box is #32770.
    return (window.get('class') or '') == '#32770' and bool(window.get('title'))


def process_snapshot() -> dict[int, tuple[int, str]]:
    # tasklist is much faster than a CIM query on the ARM64 runner.
    proc = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'],
                          capture_output=True, timeout=60)
    text = (proc.stdout or b'').decode('mbcs', 'replace')
    procs = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 2 and row[1].strip().isdigit():
            procs[int(row[1])] = (0, row[0].strip())
    return procs


def screenshot(name: str) -> int:
    png = OUT / name
    command = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; "
        "$g=[System.Drawing.Graphics]::FromImage($bmp); "
        "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); "
        f"$bmp.Save('{png}',[System.Drawing.Imaging.ImageFormat]::Png); "
        "Write-Output 'SCREENSHOT_OK'"
    )
    try:
        _, out, err = ps(command, timeout=60)
        write_text(OUT / f'{name}.txt', out + '\n' + err)
    except Exception as exc:  # noqa: BLE001
        write_text(OUT / f'{name}.txt', f'screenshot failed: {exc}\n')
    return png.stat().st_size if png.is_file() else 0


def dismiss_dialog(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    user32.PostMessageW(ctypes.c_void_p(int(hwnd)), 0x0010, 0, 0)  # WM_CLOSE
    for _ in range(12):
        time.sleep(0.25)
        if not any(w['hwnd'] == int(hwnd) for w in enum_windows()):
            return True
    try:
        user32.SetForegroundWindow(ctypes.c_void_p(int(hwnd)))
        user32.keybd_event(0x1B, 0, 0, 0)
        user32.keybd_event(0x1B, 0, 2, 0)
    except Exception:  # noqa: BLE001
        pass
    for _ in range(8):
        time.sleep(0.25)
        if not any(w['hwnd'] == int(hwnd) for w in enum_windows()):
            return True
    return False


def set_motw(path: Path) -> None:
    with open(str(path) + ':Zone.Identifier', 'w', encoding='ascii', newline='') as handle:
        handle.write(MOTW)


def read_motw(path: Path) -> str | None:
    try:
        with open(str(path) + ':Zone.Identifier', 'r', encoding='utf-8', errors='replace') as handle:
            return handle.read()
    except OSError:
        return None


def launch_observe(target: Path, label: str, *, dialog_timeout: float = 15.0,
                   marker: Path | None = None) -> dict:
    say(f'LAUNCH {label}: {target}')
    before_windows = {w['hwnd'] for w in enum_windows() if w['visible']}
    before_procs = process_snapshot()
    # ShellExecute (os.startfile) can block while a security prompt is on screen,
    # so it runs on a helper thread and this thread polls for the dialog.
    start_state: dict = {}

    def _startfile() -> None:
        try:
            os.startfile(str(target))
            start_state['done'] = True
        except Exception as exc:  # noqa: BLE001
            start_state['error'] = f'{type(exc).__name__}: {exc}'

    starter = threading.Thread(target=_startfile, daemon=True)
    starter.start()
    start_error = None
    dialog = None
    new_windows = []
    deadline = time.monotonic() + dialog_timeout
    while time.monotonic() < deadline:
        time.sleep(0.5)
        wins = enum_windows()
        new_windows = [w for w in wins if w['hwnd'] not in before_windows
                       and w['visible'] and (w['title'] or w['class'])]
        for window in new_windows:
            if is_security_dialog(window):
                dialog = window
                break
        if dialog:
            break
    for window in new_windows:
        window['child_texts'] = child_texts(window['hwnd'])
    marker_before_dismiss = marker.exists() if marker is not None else None
    shot_bytes = 0
    dismissed = None
    if dialog:
        shot_bytes = screenshot(f'{label}-dialog.png')
        dismissed = dismiss_dialog(dialog['hwnd'])
        say(f'DIALOG {label}: {dialog["title"]!r} class={dialog["class"]!r} '
            f'pid={dialog["pid"]} dismissed={dismissed}')
    starter.join(timeout=4.0)
    if starter.is_alive():
        say(f'NOTE {label}: ShellExecute helper is still blocked after dialog handling')
    start_error = start_state.get('error')
    time.sleep(1.0)
    marker_after_dismiss = marker.exists() if marker is not None else None
    after_procs = process_snapshot()
    spawned = []
    for pid, (_ppid, name) in after_procs.items():
        if pid in before_procs or pid == os.getpid():
            continue
        if name.lower() in ('cmd.exe', 'python.exe', 'pythonw.exe'):
            spawned.append({'pid': pid, 'name': name})
            try:
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                               capture_output=True, timeout=30)
            except Exception:  # noqa: BLE001
                pass
    if spawned:
        time.sleep(1.0)
    observation = {
        'label': label,
        'target': str(target),
        'start_error': start_error,
        'shellexecute_returned': not starter.is_alive(),
        'dialog': dialog,
        'dismissed': dismissed,
        'screenshot_bytes': shot_bytes,
        'new_windows': new_windows,
        'spawned_processes_killed': spawned,
        'marker_before_dismiss': marker_before_dismiss,
        'marker_after_dismiss': marker_after_dismiss,
    }
    write_json(OUT / f'{label}-observe.json', observation)
    return observation


def read_system_settings() -> dict:
    command = r'''
$out = [ordered]@{}
$out.hkcu_apphost = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\AppHost' -ErrorAction SilentlyContinue | Select-Object EnableWebContentEvaluation,PreventOverride
$out.hklm_explorer = Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Explorer' -ErrorAction SilentlyContinue | Select-Object SmartScreenEnabled
$out.hklm_policy = Get-ItemProperty 'HKLM:\Software\Policies\Microsoft\Windows\System' -ErrorAction SilentlyContinue | Select-Object EnableSmartScreen,ShellSmartScreenLevel
$out.hkcu_policy = Get-ItemProperty 'HKCU:\Software\Policies\Microsoft\Windows\System' -ErrorAction SilentlyContinue | Select-Object EnableSmartScreen,ShellSmartScreenLevel
$out.hkcu_attachments = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Attachments' -ErrorAction SilentlyContinue | Select-Object SaveZoneInformation,HideZoneInfoOnProperties
$out.hklm_attachments = Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Policies\Attachments' -ErrorAction SilentlyContinue | Select-Object SaveZoneInformation,HideZoneInfoOnProperties
$mp = Get-MpPreference
$ms = Get-MpComputerStatus
$out.mp_enable_smartscreen = $mp.EnableSmartScreen
$out.mp_shell_smartscreen_level = $mp.ShellSmartScreenLevel
$out.antivirus_enabled = $ms.AntivirusEnabled
$out.realtime_enabled = $ms.RealTimeProtectionEnabled
$out | ConvertTo-Json -Depth 4 -Compress
'''
    _, out, err = ps(command, timeout=90)
    parsed = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith('{'):
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                pass
    if parsed is None:
        parsed = {'raw': out[-1000:], 'stderr': err[-500:]}
    write_json(OUT / 'smartscreen-settings.json', parsed)
    return parsed


def smart_screen_probe(app: Path) -> dict:
    mark('system_settings', read_system_settings())

    temp = Path(os.environ.get('TEMP') or tempfile.gettempdir())
    marker = temp / 'kb-a10-motw-marker.txt'
    control_dir = WORK / 'control'
    control_dir.mkdir(parents=True, exist_ok=True)
    body = '@echo off\r\necho kb-a10-control-ok> "%TEMP%\\kb-a10-motw-marker.txt"\r\n'

    if marker.exists():
        marker.unlink()
    plain = control_dir / 'control-no-motw.cmd'
    plain.write_bytes(body.encode('ascii'))
    plain_obs = launch_observe(plain, 'control-no-motw', dialog_timeout=5.0, marker=marker)
    time.sleep(1.0)
    plain_ran = marker.exists()

    if marker.exists():
        marker.unlink()
    motw_control = control_dir / 'control-motw.cmd'
    motw_control.write_bytes(body.encode('ascii'))
    set_motw(motw_control)
    motw_obs = launch_observe(motw_control, 'control-motw', dialog_timeout=15.0, marker=marker)
    control = {
        'plain_dialog': bool(plain_obs.get('dialog')),
        'plain_ran': plain_ran,
        'motw_dialog': bool(motw_obs.get('dialog')),
        'motw_marker_before_dismiss': motw_obs.get('marker_before_dismiss'),
        'motw_marker_after_dismiss': motw_obs.get('marker_after_dismiss'),
        'motw_ran_after_dismiss': marker.exists(),
    }
    write_json(OUT / 'control.json', control)
    mark('motw_control', control)

    entries = {}
    for label, name in (('install-entry', '安装知识中枢.cmd'),
                        ('start-entry', '启动知识中枢.cmd')):
        path = app / 'windows' / name
        if not path.is_file():
            raise RuntimeError(f'{name} missing from released ZIP')
        set_motw(path)
        zone = read_motw(path)
        obs = launch_observe(path, label, dialog_timeout=15.0)
        entries[name] = {
            'zone_identifier': zone,
            'dialog': (obs.get('dialog') or {}).get('title'),
            'dialog_class': (obs.get('dialog') or {}).get('class'),
            'dismissed': obs.get('dismissed'),
            'start_error': obs.get('start_error'),
            'spawned_processes_killed': obs.get('spawned_processes_killed'),
        }
    write_json(OUT / 'entries.json', entries)
    mark('entry_points', entries)

    install_started = (app / 'runtime').exists()
    mark('install_started_after_probe', install_started)

    mechanism = control['motw_dialog'] and not control['plain_dialog'] and plain_ran
    mark('motw_prompt_mechanism_observed', mechanism)
    if not mechanism:
        raise RuntimeError('Mark-of-the-Web prompt control was not observed; '
                           'SmartScreen/attachment warning result is inconclusive')
    return {'control': control, 'entries': entries, 'install_started': install_started}


def write_summary(success: bool) -> None:
    checks = RESULT['checks']
    lines = [
        '# A-10 — MOTW/SmartScreen and 32-bit refusal probe (official 2.0.72 Windows ZIP)',
        '',
        f'- Result: **{"PASS" if success else "FAIL"}**',
        f'- Runner: `{os.environ.get("RUNNER_OS", "")}` / `{os.environ.get("RUNNER_ARCH", "")}`'
        f' — `{os.environ.get("RUNNER_NAME", "")}`',
        f'- Version: `{VERSION}`; ZIP SHA-256: `{checks.get("zip", {}).get("sha256", "n/a") if isinstance(checks.get("zip"), dict) else "n/a"}`',
        '- Scope: (1) Mark-of-the-Web (Zone.Identifier, ZoneId=3) on the two user-facing',
        '  `.cmd` entry points of the official ZIP, launched via ShellExecute;',
        '  (2) the installer precheck with the official 32-bit embeddable Python 3.12.10.',
        '- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism).',
        '- Not covered: Windows 10, Windows 11 x64 native client, commercial antivirus/SmartScreen reputation.',
        '',
    ]
    for key, value in checks.items():
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        if len(text) > 1400:
            text = text[:1400] + '…'
        lines.append(f'- `{key}`: {text}')
    if RESULT['errors']:
        lines += ['', '## Errors', ''] + [f'- {line}' for line in RESULT['errors']]
    lines += ['', 'Evidence artifact: `a10-win11-arm-smartscreen-2072-evidence`.', '']
    write_text(OUT / 'summary.md', '\n'.join(lines))
    write_json(OUT / 'result.json', RESULT)


def main() -> int:
    started = time.monotonic()
    success = False
    try:
        for path in (WORK, OUT):
            if path.exists():
                shutil.rmtree(path)
        OUT.mkdir(parents=True, exist_ok=True)
        environment()
        mark('zip', download(ZIP_URL, WORK / ZIP_NAME, ZIP_SHA256))
        app = extract_release()
        mark('release_root', app.name)
        mark('python32_refusal', python32_refusal(app))
        smart_screen_probe(app)
        success = True
        say('A10_SMARTSCREEN_32BIT_RESULT=PASS')
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say(f'A10_SMARTSCREEN_32BIT_RESULT=FAIL: {type(exc).__name__}: {exc}')
        say(traceback.format_exc())
    finally:
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        write_summary(success)
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
