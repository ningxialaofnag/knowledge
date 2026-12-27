#!/usr/bin/env python3
"""A-10: verify the shipped double-click entries on the Windows 11 ARM64 client
desktop runner (Windows 11 Enterprise 25H2, Prism x64 emulation, x64 Python).

Only the public 2.0.72 release ZIP is used; no model, API key or user
credential. Exercises the official user-facing entries instead of calling
setup.py directly:

  1. `py -3.12` (python.org's default launcher) resolves to 3.12.10 x64, so the
     shipped `windows\\安装知识中枢.cmd --root <empty root> --yes --no-start`
     performs a real fresh install through its own interpreter selection.
  2. `windows\\启动知识中枢.cmd` (the `start "" pythonw windows\\kbshell.py`
     wrapper) opens the native WebView2 window titled 知识中枢 and the four
     services become healthy at 2.0.72.
  3. WM_CLOSE on that window closes the shell and stops the four services.

No product code or version changes.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import a10_windows_11_arm_verify as base
import a10_windows_11_arm_gui as gui

VERSION = '2.0.72'
TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-win11arm-cmd-entry-{VERSION}'
OUT = TEMP / 'kb-a10-win11arm-cmd-entry-out'
PORTS = (8765, 8766, 8770, 8771)
APP_NAME = '知识中枢'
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


def decode(data):
    if not data:
        return ''
    return data.decode('utf-8', 'replace')


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        return s.connect_ex(('127.0.0.1', port)) == 0


def pointer_file():
    appdata = os.environ.get('APPDATA') or str(Path.home() / 'AppData' / 'Roaming')
    return Path(appdata) / APP_NAME / '知识存储位置.txt'


def run_capture(name, cmd, *, timeout, cwd=None, env=None):
    """Run a command and always return (rc, text); never raises on launch error."""
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
        text = decode(proc.stdout)
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        text = decode(exc.stdout if not isinstance(exc.stdout, str) else exc.stdout.encode())
        rc = 124
        text += f'\n[TIMEOUT after {timeout}s]\n'
    except Exception as exc:  # noqa: BLE001
        text = f'[launch error] {type(exc).__name__}: {exc}\n'
        rc = 127
    write_text(OUT / f'{name}.log', text)
    elapsed = round(time.monotonic() - started, 1)
    say(f'END {name}: rc={rc} elapsed={elapsed}s log={name}.log')
    tail = text.strip()[-1200:]
    if tail:
        say(tail)
    return rc, text


def run_to_file(name, cmd, *, timeout, cwd=None, env=None):
    """Run a command with stdout/stderr redirected to a file (never a pipe).

    `启动知识中枢.cmd` uses `start "" pythonw ... kbshell.py`; that detached
    child inherits handles. A PIPE write-end held by pythonw would keep
    subprocess.run's communicate() waiting for EOF after the .cmd itself had
    already returned (seen in run 52158192960: start-cmd blocked ~39 min until
    the job was cancelled). A file handle inherited by pythonw is harmless.
    """
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    logpath = OUT / f'{name}.log'
    rc = 127
    try:
        with open(logpath, 'wb') as f:
            proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, env=env,
                                    stdin=subprocess.DEVNULL, stdout=f,
                                    stderr=subprocess.STDOUT)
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
    elapsed = round(time.monotonic() - started, 1)
    say(f'END {name}: rc={rc} elapsed={elapsed}s log={name}.log')
    tail = text.strip()[-1200:]
    if tail:
        say(tail)
    return rc, text


def run_cmd_probe(name, command, *, env=None):
    """Resolve an interpreter through cmd.exe, exactly like the shipped .cmd.

    cmd.exe applies its own current-dir + PATH + PATHEXT search order, which
    differs from CreateProcess's (it finds C:\\Windows\\py.exe before PATH).
    """
    probe = OUT / f'{name}.cmd'
    write_text(probe, '@echo off\n' + command + '\n')
    return run_capture(name, ['cmd.exe', '/d', '/c', str(probe)], timeout=90, env=env)


def kbshell_pids():
    command = (
        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*kbshell.py*' } "
        "| ForEach-Object { $_.ProcessId }"
    )
    _rc, out, _err = gui.ps(command, timeout=60)
    return sorted({int(x) for x in out.split() if x.strip().isdigit()})


def shell_windows():
    return [w for w in gui.enum_windows()
            if w.get('title') == APP_NAME and w.get('visible')]


def close_window(hwnd):
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                    ctypes.c_void_p, ctypes.c_void_p]
    return bool(user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, None, None))


def kill_leftover_kbshell():
    pids = kbshell_pids()
    for pid in pids:
        try:
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.STDOUT, timeout=60)
        except Exception:  # noqa: BLE001
            pass
    return pids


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
        mark('environment_checks', base.RESULT.get('checks', {}))
        base.download()

        say(f'EXTRACT {base.ZIP.name}')
        app = base.APP
        app.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(base.ZIP) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f'corrupt ZIP member: {bad}')
            archive.extractall(app)
        if not (app / 'windows' / 'setup.py').is_file():
            children = [p for p in app.iterdir() if p.is_dir()]
            if len(children) == 1:
                app = children[0]
                base.APP = app
        setup = app / 'windows' / 'setup.py'
        if not setup.is_file():
            raise RuntimeError('windows/setup.py missing from released ZIP')
        mark('release_root', app.name)

        env = base.child_env()
        env['KB_WINDOWS_SETUP_NO_BROWSER'] = '1'

        _rc, pre_text = base.run(
            'precheck', [sys.executable, str(setup), '--check', '--json'],
            timeout=120, ok_codes=(0, 1), cwd=app, env=env)
        pre = base.parse_json_text(pre_text, 'precheck')
        base.write_json(OUT / 'precheck.json', pre)
        mark('precheck_ok', pre.get('ok'))
        mark('precheck_python_platform', pre.get('python_platform'))
        mark('precheck_python_problem', pre.get('python_problem'))

        say('PROBE the interpreter the official install .cmd will select')
        py_rc, py_text = run_cmd_probe(
            'py-launcher-probe',
            'py -3.12 -c "import sys,sysconfig;print(sys.version);print(sysconfig.get_platform())"',
            env=env)
        mark('py_launcher_probe_rc', py_rc)
        mark('py_launcher_probe', py_text.strip()[:500])
        python_rc, python_text = run_cmd_probe(
            'python-probe',
            'python -c "import sys,sysconfig;print(sys.executable);print(sys.version);print(sysconfig.get_platform())"',
            env=env)
        mark('python_probe_rc', python_rc)
        mark('python_probe', python_text.strip()[:500])
        mark('path_head', os.environ.get('PATH', '')[:400])
        branch = 'py -3.12' if py_rc == 0 else 'python'
        mark('interpreter_branch', branch)
        if branch == 'python' and (python_rc != 0 or 'win-amd64' not in python_text):
            raise RuntimeError(
                'PATH python fallback did not resolve to a usable x64 Python: '
                f'rc={python_rc} output={python_text.strip()[:300]!r}')
        expected = os.environ.get('A10_EXPECT_BRANCH', '').strip()
        if expected and branch != expected:
            raise RuntimeError(
                f'expected the .cmd to select {expected!r}, resolved branch={branch!r}')

        install_cmd = app / 'windows' / '安装知识中枢.cmd'
        if not install_cmd.is_file():
            raise RuntimeError('shipped installer .cmd missing')
        mark('install_cmd_exists', True)
        run_env = base.child_env()
        run_env['PYTHONUTF8'] = '1'
        run_env['PYTHONIOENCODING'] = 'utf-8'
        install_started = time.monotonic()
        rc, text = run_capture(
            'install-cmd',
            ['cmd.exe', '/d', '/c', str(install_cmd),
             '--root', str(base.ROOT), '--yes', '--no-start'],
            timeout=2700, cwd=TEMP, env=run_env)
        mark('install_cmd_rc', rc)
        mark('install_cmd_elapsed_s', round(time.monotonic() - install_started, 1))
        mark('install_cmd_reported_done', '安装完成' in text)
        if rc != 0:
            raise RuntimeError('official installer .cmd failed rc=%s: %s' % (rc, text[-500:]))

        _rc, post_text = base.run(
            'postcheck', [sys.executable, str(setup), '--check', '--json'],
            timeout=240, cwd=app, env=env)
        post = base.parse_json_text(post_text, 'postcheck')
        base.write_json(OUT / 'postcheck.json', post)
        mark('postcheck_ok', post.get('ok'))
        mark('postcheck_steps', post.get('steps'))
        mark('postcheck_python_platform', post.get('python_platform'))
        mark('postcheck_python_problem', post.get('python_problem'))
        mark('postcheck_onnxruntime_problem', post.get('onnxruntime_problem'))
        mark('postcheck_ocr_problem', post.get('ocr_problem'))
        if not post.get('ok'):
            raise RuntimeError('installed runtime did not pass setup --check')

        runtime_py = app / 'runtime' / 'venv' / 'Scripts' / 'python.exe'
        if not runtime_py.is_file():
            raise RuntimeError('installed runtime Python is missing')
        mark('runtime_python_exists', True)

        pointer = pointer_file()
        mark('pointer_path', str(pointer))
        mark('pointer_before_exists', pointer.is_file())
        mark('pointer_after_install_exists', pointer.is_file())
        mark('pointer_after_install_points_to_root',
             pointer.is_file()
             and pointer.read_text(encoding='utf-8').strip() == str(base.ROOT))

        start_cmd = app / 'windows' / '启动知识中枢.cmd'
        if not start_cmd.is_file():
            raise RuntimeError('shipped start .cmd missing')
        say('START via windows\\启动知识中枢.cmd (user entry, starts pythonw kbshell.py)')
        rc, text = run_to_file('start-cmd', ['cmd.exe', '/d', '/c', str(start_cmd)],
                               timeout=120, cwd=TEMP, env=run_env)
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
        if not wins:
            raise RuntimeError('no native window titled 知识中枢 appeared from 启动知识中枢.cmd')

        health = base.wait_health(8765, '/api/health', timeout=240)
        mark('api_health', health)
        _status, about = base.http_json('http://127.0.0.1:8765/api/about')
        mark('about_version', about.get('version'))
        mark('about_ok', about.get('ok'))
        if about.get('version') != VERSION:
            raise RuntimeError('unexpected about version: %r' % (about.get('version'),))
        ports_before = {str(p): port_open(p) for p in PORTS}
        mark('ports_open_with_shell', ports_before)
        if not all(ports_before.values()):
            raise RuntimeError('not all four services are listening: %r' % (ports_before,))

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
        if any(ports_after.values()):
            raise RuntimeError('services still listening after the shell window closed')
        if pids_after:
            raise RuntimeError('kbshell still running after the shell window closed')
        success = True
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say('FAILED: ' + RESULT['errors'][-1])
        say(traceback.format_exc())
    finally:
        try:
            leftovers = kill_leftover_kbshell()
            if leftovers:
                say(f'cleanup: taskkill left kbshell pids {leftovers}')
        except Exception as exc:  # noqa: BLE001
            say(f'cleanup kbshell failed: {exc}')
        try:
            if runtime_py is not None and runtime_py.is_file() and app is not None:
                kbctl_py = app / 'windows' / 'kbctl.py'
                if kbctl_py.is_file():
                    subprocess.run([str(runtime_py), str(kbctl_py), 'stop'],
                                   cwd=str(app), env=base.child_env(),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.STDOUT, timeout=240)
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
        lines = ['# A-10 Windows 11 ARM64 client desktop official .cmd entry verification',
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
