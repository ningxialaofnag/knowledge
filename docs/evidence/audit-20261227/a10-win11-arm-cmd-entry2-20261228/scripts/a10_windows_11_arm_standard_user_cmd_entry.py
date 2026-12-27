#!/usr/bin/env python3
"""A-10: official `安装知识中枢.cmd` + `启动知识中枢.cmd` entry verification as
a temporary standard non-admin Windows user on the Windows 11 ARM64 client
desktop runner (x64 Python under Prism emulation).

The runner admin creates one temporary local, non-admin user, copies the
public-release test scripts and the runner's Python into a user-writable
test area, then runs the existing .cmd-entry verification core under that
account. A failing `py` shim placed first on the child's PATH makes the
shipped .cmd take its `python` fallback branch deterministically.
Only a random temporary account password exists in this process; it is
never written to the artifact or printed.
"""
from __future__ import annotations

import ctypes
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

VERSION = '2.0.72'
USER = 'kbci'
ROOT = Path(r'C:\kbci-a10')
OUT = Path(os.environ['RUNNER_TEMP']) / 'kb-a10-win11arm-stduser-cmd-entry-out'
HERE = Path(__file__).resolve().parent
CHILDREN = (
    'a10_windows_11_arm_cmd_entry.py',
    'a10_windows_11_arm_verify.py',
    'a10_windows_11_arm_gui.py',
    'cdp_lib.py',
)


def say(line: str = '') -> None:
    print(line, flush=True)


def ps_run(script: Path, *, env=None, timeout=120):
    # The job shell is PowerShell 7; without removing its PSModulePath,
    # Windows PowerShell 5.1 can try to load incompatible 7.x modules.
    child_env = dict(os.environ if env is None else env)
    for key in list(child_env):
        if key.lower() == 'psmodulepath':
            child_env.pop(key)
    proc = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
         '-File', str(script)],
        cwd=str(ROOT), env=child_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout,
    )
    text = proc.stdout.decode('utf-8', 'replace')
    return proc.returncode, text


def make_user(password: str) -> tuple[str, str]:
    script = ROOT / 'make-user.ps1'
    script.write_text(r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$pw = ConvertTo-SecureString $env:A10_STD_PASSWORD -AsPlainText -Force
$user = New-LocalUser -Name 'kbci' -Password $pw -PasswordNeverExpires -AccountNeverExpires
$sid = $user.SID.Value
$users = Get-LocalGroup -SID 'S-1-5-32-545'
$members = @(Get-LocalGroupMember -Group $users -ErrorAction SilentlyContinue | ForEach-Object { $_.SID.Value })
if ($members -notcontains $sid) { Add-LocalGroupMember -Group $users -Member $sid }
$admins = @(Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction SilentlyContinue | ForEach-Object { $_.SID.Value })
if ($admins -contains $sid) { throw 'kbci unexpectedly belongs to Administrators' }
Write-Output "STD_USER_SID=$sid"
Write-Output 'STD_USER_CREATED=True'
'''.strip() + '\n', encoding='utf-8')
    env = dict(os.environ)
    env['A10_STD_PASSWORD'] = password
    rc, text = ps_run(script, env=env, timeout=120)
    (ROOT / 'make-user.log').write_text(text, encoding='utf-8')
    say('CREATE_USER_RC=%s' % rc)
    say(text[-2000:])
    if rc != 0:
        raise RuntimeError(f'could not create the temporary standard user: rc={rc}')
    sid = ''
    for line in text.splitlines():
        if line.strip().startswith('STD_USER_SID='):
            sid = line.strip().split('=', 1)[1]
    if not sid:
        raise RuntimeError('temporary user SID was not returned')
    return sid, text


def acl_standard_user(sid: str) -> None:
    # Add-LocalGroupMember wrote the user; now let it write the temp tree,
    # including the copied Python and all files the installer creates there.
    r = subprocess.run(
        ['icacls.exe', str(ROOT), '/grant', f'*{sid}:(OI)(CI)F', '/T', '/Q'],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180,
    )
    text = r.stdout.decode('utf-8', 'replace')
    say(f'ICACLS_RC={r.returncode} {text[-300:]}')
    if r.returncode != 0:
        raise RuntimeError('could not grant the standard user its test area')


def run_child(password: str) -> tuple[int, str]:
    runner_values = {key: os.environ.get(key, '') for key in
                     ('RUNNER_OS', 'RUNNER_ARCH', 'RUNNER_NAME')}
    runner_env = '\n'.join(
        f"$env:{key} = '{value.replace(chr(39), chr(39) * 2)}'"
        for key, value in runner_values.items())
    run_script = ROOT / 'ci' / 'run-as-user.ps1'
    run_script.write_text(r'''
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:KB_WINDOWS_SETUP_NO_BROWSER = '1'
$env:KB_SETUP_NO_BROWSER = '1'
$env:A10_EXPECT_STANDARD_USER = '1'
$env:A10_EXPECT_BRANCH = 'python'
$env:RUNNER_TEMP = 'C:\kbci-a10'
$env:PATH = 'C:\kbci-a10\shim;C:\kbci-a10\python;' + $env:PATH
__RUNNER_ENV__
Set-Location 'C:\kbci-a10\ci'
& 'C:\kbci-a10\python\python.exe' 'C:\kbci-a10\ci\a10_windows_11_arm_cmd_entry.py' *> 'C:\kbci-a10\console.log'
$code = $LASTEXITCODE
Write-Output ("CHILD_EXIT=" + $code)
exit $code
'''.strip().replace('__RUNNER_ENV__', runner_env) + '\n', encoding='utf-8')

    driver = ROOT / 'driver.ps1'
    driver.write_text(r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$pw = ConvertTo-SecureString $env:A10_STD_PASSWORD -AsPlainText -Force
$cred = New-Object System.Management.Automation.PSCredential('kbci', $pw)
$p = Start-Process -FilePath 'powershell.exe' -Credential $cred -LoadUserProfile -WorkingDirectory 'C:\kbci-a10' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','C:\kbci-a10\ci\run-as-user.ps1') -PassThru -Wait
Write-Output ("STANDARD_CHILD_EXIT=" + $p.ExitCode)
exit $p.ExitCode
'''.strip() + '\n', encoding='utf-8')
    env = dict(os.environ)
    env['A10_STD_PASSWORD'] = password
    try:
        rc, text = ps_run(driver, env=env, timeout=3300)
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or b''
        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw
        rc = 124
        text += '\n[TIMEOUT after 3300s]\n'
    say(f'DRIVER_RC={rc}')
    say(text[-3000:])
    return rc, text


def capture_outputs(driver_text: str, create_text: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    src_out = ROOT / 'kb-a10-win11arm-cmd-entry-out'
    if src_out.is_dir():
        shutil.copytree(src_out, OUT, dirs_exist_ok=True)
    for name in ('console.log', 'make-user.log'):
        src = ROOT / name
        if src.is_file():
            shutil.copy2(src, OUT / name)
    (OUT / 'create-user.log').write_text(create_text, encoding='utf-8')
    (OUT / 'driver.log').write_text(driver_text, encoding='utf-8')
    result = {
        'version': VERSION,
        'mode': 'official 安装知识中枢.cmd / 启动知识中枢.cmd entries as temporary standard non-admin user',
        'user': USER,
        'output_captured': True,
    }
    (OUT / 'standard-user-result.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


def cleanup() -> str:
    script = ROOT / 'cleanup.ps1'
    script.write_text(r'''
$ErrorActionPreference = 'Continue'
$lines = @()
try {
  $u = Get-LocalUser -Name 'kbci' -ErrorAction Stop
  $sid = $u.SID.Value
  Remove-LocalUser -Name 'kbci' -ErrorAction Stop
  $lines += 'REMOVED_USER=True'
  $profile = Get-CimInstance Win32_UserProfile -ErrorAction SilentlyContinue | Where-Object { $_.LocalPath -eq 'C:\Users\kbci' }
  if ($profile) { $profile | Remove-CimInstance -ErrorAction SilentlyContinue; $lines += 'REMOVED_PROFILE=True' }
  else { $lines += 'REMOVED_PROFILE=False (not found)' }
  Write-Output ($lines -join "`n")
} catch {
  Write-Output ('CLEANUP_ERROR=' + $_.Exception.Message)
  exit 1
}
'''.strip() + '\n', encoding='utf-8')
    rc, text = ps_run(script, timeout=120)
    remove_rc = 0
    try:
        if ROOT.exists():
            # A file extracted from the public ZIP can be read-only. Let
            # PowerShell's Force path clear those attributes, then retry via
            # Python only if a handle still needs a moment to close.
            env = dict(os.environ)
            for key in list(env):
                if key.lower() == 'psmodulepath':
                    env.pop(key)
            rm = subprocess.run(
                ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                 "Remove-Item -LiteralPath 'C:\\kbci-a10' -Recurse -Force -ErrorAction Stop"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
            if rm.returncode != 0 and ROOT.exists():
                import stat

                def _onerror(func, path, exc_info):
                    try:
                        os.chmod(path, stat.S_IWRITE)
                    except OSError:
                        pass
                    try:
                        func(path)
                    except OSError:
                        pass

                shutil.rmtree(ROOT, onerror=_onerror)
            if ROOT.exists():
                remove_rc = 1
                text += '\nREMOVE_DIR_ERROR=directory still exists after cleanup\n'
    except Exception as exc:  # noqa: BLE001
        remove_rc = 1
        text += f'\nREMOVE_DIR_ERROR={type(exc).__name__}: {exc}\n'
    text += f'\nCLEANUP_RC={rc} REMOVE_DIR_RC={remove_rc}\n'
    return text


def main() -> int:
    start = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True)
    for child in CHILDREN:
        if not (HERE / child).is_file():
            raise RuntimeError(f'missing {child}')
    if sys.platform != 'win32' or not ctypes.windll.shell32.IsUserAnAdmin():
        raise RuntimeError('standard-user driver requires an elevated Windows runner')
    if USER.lower() in os.environ.get('USERNAME', '').lower():
        raise RuntimeError('temporary standard user name collides with the runner account')

    password = 'Kb9!' + secrets.token_urlsafe(18)
    create_text = ''
    driver_text = ''
    cleanup_text = ''
    rc = 1
    try:
        if ROOT.exists():
            shutil.rmtree(ROOT)
        (ROOT / 'ci').mkdir(parents=True)
        # Test-only shim: make `py -3.12` fail the way it does on a machine
        # without a usable launcher, so the shipped .cmd takes its `python`
        # fallback branch deterministically even if the image has py.exe.
        # A copy of where.exe named py.exe returns non-zero for these
        # arguments; unlike a .bat shim it is a child process, so cmd.exe
        # returns to the shipped .cmd instead of transferring control.
        shim = ROOT / 'shim' / 'py.exe'
        shim.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(r'C:\Windows\System32\where.exe', shim)
        say(f'PY_SHIM={shim} bytes={shim.stat().st_size}')
        say(f'COPY_PYTHON_FROM={sys.base_prefix}')
        mark = time.monotonic()
        shutil.copytree(sys.base_prefix, ROOT / 'python')
        say(f'COPY_PYTHON_DONE s={round(time.monotonic() - mark, 1)}')
        for child in CHILDREN:
            shutil.copy2(HERE / child, ROOT / 'ci' / child)
        sid, create_text = make_user(password)
        acl_standard_user(sid)
        rc, driver_text = run_child(password)
        capture_outputs(driver_text, create_text)
        say(f'CHILD_RESULT_RC={rc}')
    except Exception as exc:  # noqa: BLE001
        say(f'STANDARD_USER_DRIVER_FAIL: {type(exc).__name__}: {exc}')
        say(traceback.format_exc())
        try:
            capture_outputs(driver_text, create_text)
        except Exception as capture_exc:  # noqa: BLE001
            say(f'capture failed: {capture_exc}')
        rc = 1
    finally:
        try:
            cleanup_text = cleanup()
        except Exception as exc:  # noqa: BLE001
            cleanup_text = f'CLEANUP_EXCEPTION={type(exc).__name__}: {exc}\n'
        say(cleanup_text)
        (OUT / 'cleanup.txt').write_text(cleanup_text, encoding='utf-8')
        elapsed = round(time.monotonic() - start, 1)
        (OUT / 'driver-result.json').write_text(
            json.dumps({'rc': rc, 'elapsed_s': elapsed, 'cleanup': cleanup_text},
                       ensure_ascii=False, indent=2), encoding='utf-8')
    say(f'STANDARD_USER_CMD_ENTRY_RESULT={"PASS" if rc == 0 else "FAIL"}')
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
