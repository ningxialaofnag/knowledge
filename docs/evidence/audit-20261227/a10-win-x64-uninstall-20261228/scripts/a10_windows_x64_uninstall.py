#!/usr/bin/env python3
"""A-10: verify the shipped 2.0.72 Windows uninstaller on a real x86-64
Windows runner (GitHub windows-2022, native AMD64, x64 Python 3.12).

Only the public release ZIP is used. The runner's current user performs a fresh
install, starts the four services, enables login autostart, writes a marker into
the knowledge root, then runs the shipped windows\\卸载知识中枢.cmd with
--yes --remove-program. Asserts: services stop, HKCU Run value removed, program
directory removed after the process exits, knowledge root + marker + root
pointer preserved. No product code or version changes.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a10_windows_x64_verify as base

VERSION = '2.0.72'
TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-x64-uninstall-{VERSION}'
OUT = TEMP / 'kb-a10-x64-uninstall-out'
PORTS = (8765, 8766, 8770, 8771)
APP_NAME = '知识中枢'
MARKER = 'KB-A10-UNINSTALL-KEEP-20261228'
RESULT = {'version': VERSION, 'checks': {}, 'errors': []}


def say(message=''):
    print(message, flush=True)


def mark(name, value):
    RESULT['checks'][name] = value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > 700:
        text = text[:700] + '...'
    say(f'CHECK {name}: {text}')


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def os_probe():
    ps = (
        "$o=Get-CimInstance Win32_OperatingSystem;"
        "$p=Get-CimInstance Win32_Processor|Select-Object -First 1;"
        "$r=Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion';"
        "[pscustomobject]@{Caption=$o.Caption;Version=$o.Version;Build=$o.BuildNumber;"
        "OSArchitecture=$o.OSArchitecture;ProductType=$o.ProductType;"
        "Processor=$p.Name;Cores=$p.NumberOfCores;DisplayVersion=$r.DisplayVersion;"
        "InstallationType=$r.InstallationType;EditionID=$r.EditionID}|ConvertTo-Json -Compress"
    )
    proc = subprocess.run(['powershell', '-NoProfile', '-Command', ps],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    text = decode(proc.stdout).strip()
    if proc.returncode != 0:
        raise RuntimeError(f'Windows OS probe failed rc={proc.returncode}: {text[:300]}')
    return json.loads(text)


def decode(data):
    if not data:
        return ''
    return data.decode('utf-8', 'replace')


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


def run_capture(name, cmd, *, timeout, cwd=None, env=None):
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=timeout)
    text = decode(proc.stdout)
    write_text(OUT / f'{name}.log', text)
    return proc.returncode, text


def run_key_value():
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r'Software\Microsoft\Windows\CurrentVersion\Run', 0,
                         winreg.KEY_READ)
    try:
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        return str(value)
    except FileNotFoundError:
        return ''
    finally:
        winreg.CloseKey(key)


def pointer_file():
    appdata = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
    return Path(appdata) / APP_NAME / '知识存储位置.txt'


def stop_services(runtime_py, app):
    try:
        if runtime_py.is_file() and (app / 'windows' / 'kbctl.py').is_file():
            subprocess.run([str(runtime_py), str(app / 'windows' / 'kbctl.py'), 'stop'],
                           cwd=str(app), env=base.child_env(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
    except Exception as exc:
        say(f'stop services cleanup failed: {exc}')


def main():
    started = time.monotonic()
    success = False
    runtime_py = None
    app = None
    try:
        for path in (WORK, OUT):
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)
        OUT.mkdir(parents=True, exist_ok=True)

        base.WORK = WORK
        base.OUT = OUT
        base.APP = WORK / 'app'
        base.ROOT = WORK / 'kb-root'
        base.ZIP = WORK / base.ZIP_NAME

        base.environment()
        osi = os_probe()
        write_json(OUT / 'os-info.json', osi)
        mark('os_caption', osi.get('Caption'))
        mark('os_version', f"{osi.get('Version')} build {osi.get('Build')} ({osi.get('DisplayVersion')})")
        mark('os_architecture', osi.get('OSArchitecture'))
        mark('os_installation_type', osi.get('InstallationType'))
        mark('os_processor', f"{osi.get('Processor')} / {osi.get('Cores')} cores")
        if platform.machine().lower() not in ('amd64', 'x86_64'):
            raise RuntimeError('expected native x86-64 Windows (AMD64), got %r' % platform.machine())
        mark('machine', platform.machine())
        mark('environment_checks', base.RESULT.get('checks', {}))
        pointer = pointer_file()
        mark('pointer_path', str(pointer))
        mark('pointer_before_exists', pointer.is_file())
        base.download()

        runtime_py = base.install_and_check()
        app = base.APP
        mark('app_dir', str(app))
        mark('root_dir', str(base.ROOT))
        mark('pointer_after_install_exists', pointer.is_file())
        if pointer.is_file():
            mark('pointer_after_install_points_to_root',
                 pointer.read_text(encoding='utf-8').strip() == str(base.ROOT))

        marker = base.ROOT / '卸载保留标记.txt'
        marker.write_text(MARKER, encoding='utf-8')
        keep = base.ROOT / '证据保留目录' / 'sample.txt'
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text('keep me\n', encoding='utf-8')
        mark('root_entries_before', sorted(p.name for p in base.ROOT.iterdir()))

        say('START four services with the installed runtime')
        rc, text = run_capture('start-services', [str(runtime_py),
                                                   str(app / 'windows' / 'kbctl.py'), 'start'],
                               timeout=420, cwd=app, env=base.child_env())
        mark('start_services_rc', rc)
        if rc != 0:
            raise RuntimeError('kbctl start failed: ' + text[-500:])
        health = base.wait_health(8765, '/api/health', timeout=240)
        mark('api_health', health)
        _status, about = base.http_json('http://127.0.0.1:8765/api/about')
        mark('about_version', about.get('version'))
        mark('about_ok', about.get('ok'))
        if about.get('version') != VERSION:
            raise RuntimeError('unexpected about version: %r' % (about.get('version'),))
        ports_before = {str(p): port_open(p) for p in PORTS}
        mark('ports_open_before', ports_before)

        say('ENABLE login autostart (HKCU Run)')
        rc, text = run_capture('autostart-on', [str(runtime_py),
                                                str(app / 'windows' / 'autostart.py'), '--on'],
                               timeout=90, cwd=app, env=base.child_env())
        mark('autostart_on_rc', rc)
        run_value_before = run_key_value()
        mark('autostart_run_value_before', run_value_before)
        if rc != 0 or not run_value_before:
            raise RuntimeError('could not enable autostart: ' + text[-300:])
        _rc, text = run_capture('autostart-status-before',
                                [str(runtime_py), str(app / 'windows' / 'autostart.py'),
                                 '--status'], timeout=90, cwd=app, env=base.child_env())
        mark('autostart_status_before', text.strip())

        say('RUN official uninstaller: windows\\卸载知识中枢.cmd --yes --remove-program')
        cmd_file = app / 'windows' / '卸载知识中枢.cmd'
        if not cmd_file.is_file():
            raise RuntimeError('shipped uninstaller .cmd missing')
        mark('uninstall_cmd_exists', True)
        run_env = base.child_env()
        run_env['PYTHONUTF8'] = '1'
        run_env['PYTHONIOENCODING'] = 'utf-8'
        uninstall_started = time.monotonic()
        rc, text = run_capture(
            'uninstall', ['cmd.exe', '/d', '/c', str(cmd_file), '--yes', '--remove-program'],
            timeout=300, cwd=TEMP, env=run_env)
        uninstall_elapsed = round(time.monotonic() - uninstall_started, 1)
        mark('uninstall_rc', rc)
        mark('uninstall_elapsed_s', uninstall_elapsed)
        mark('uninstall_scheduled_program_removal',
             '已安排退出后删除程序目录' in text)
        mark('uninstall_reported_root_kept', '知识根保持不动' in text)
        if rc != 0:
            raise RuntimeError('uninstaller rc=%s: %s' % (rc, text[-500:]))

        say('WAIT for the post-exit cleanup to remove the program directory')
        deadline = time.monotonic() + 120
        removed_at = None
        while time.monotonic() < deadline:
            if not app.exists():
                removed_at = round(time.monotonic() - uninstall_started, 1)
                break
            time.sleep(1.0)
        mark('app_dir_removed', removed_at is not None)
        mark('app_dir_removed_s', removed_at)
        if app.exists():
            mark('app_dir_leftovers',
                 [str(p.relative_to(app)) for p in list(app.rglob('*'))[:20]])

        mark('root_dir_exists_after', base.ROOT.is_dir())
        mark('root_marker_preserved',
             marker.is_file() and marker.read_text(encoding='utf-8') == MARKER)
        mark('root_nested_file_preserved',
             keep.is_file() and keep.read_text(encoding='utf-8') == 'keep me\n')
        mark('root_entries_after',
             sorted(p.name for p in base.ROOT.iterdir()) if base.ROOT.is_dir() else [])
        mark('pointer_exists_after', pointer.is_file())
        mark('pointer_still_points_to_root',
             pointer.is_file() and pointer.read_text(encoding='utf-8').strip() == str(base.ROOT))

        run_value_after = run_key_value()
        mark('autostart_run_value_after', run_value_after)
        ports_after_s = {}
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            ports_after_s = {str(p): port_open(p) for p in PORTS}
            if not any(ports_after_s.values()):
                break
            time.sleep(1.0)
        mark('ports_open_after', ports_after_s)

        checks = RESULT['checks']
        missing = []
        for key in ('app_dir_removed', 'root_dir_exists_after', 'root_marker_preserved',
                    'root_nested_file_preserved', 'pointer_still_points_to_root'):
            if not checks.get(key):
                missing.append(key)
        if run_value_after:
            missing.append('autostart_value_removed')
        if any(ports_after_s.values()):
            missing.append('ports_closed')
        if missing:
            raise RuntimeError('uninstall assertions failed: ' + ', '.join(missing))
        success = True
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say('FAILED: ' + RESULT['errors'][-1])
        say(traceback.format_exc())
    finally:
        try:
            if runtime_py is not None and base.APP.exists():
                stop_services(runtime_py, app or base.APP)
        except Exception:  # noqa: BLE001
            pass
        try:
            if WORK.exists():
                shutil.rmtree(WORK, ignore_errors=True)
            mark('work_dir_removed', not WORK.exists())
            pointer = pointer_file()
            if pointer.is_file():
                content = pointer.read_text(encoding='utf-8').strip()
                if content == str(WORK / 'kb-root'):
                    pointer.unlink()
            mark('pointer_cleanup_done', not pointer.is_file())
        except Exception as exc:  # noqa: BLE001
            say(f'cleanup failed: {exc}')
        RESULT['release_install'] = base.RESULT
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        write_json(OUT / 'result.json', RESULT)
        lines = ['# A-10 real x86-64 Windows official uninstall verification',
                 '',
                 f'- version: {VERSION}',
                 f'- success: {success}',
                 f'- elapsed_s: {RESULT["elapsed_s"]}',
                 f'- errors: {RESULT["errors"]}',
                 '',
                 '## Checks', '']
        for key, value in RESULT['checks'].items():
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            lines.append(f'- {key}: {text}')
        write_text(OUT / 'summary.md', '\n'.join(lines) + '\n')
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
