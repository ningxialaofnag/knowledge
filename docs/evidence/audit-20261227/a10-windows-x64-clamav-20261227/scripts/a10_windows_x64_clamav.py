#!/usr/bin/env python3
"""A-10: scan the official 2.0.72 Windows x64 release with ClamAV (third-party engine).

Runs on GitHub-hosted windows-2022 only. It downloads the public release ZIP, verifies its
SHA-256, updates ClamAV signatures from the official mirror, then scans the ZIP and its
extracted contents. No model, API key or user credential is used.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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

TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-av-{VERSION}'
OUT = TEMP / 'kb-a10-av-out'
RESULT = {'version': VERSION, 'checks': {}, 'errors': []}


def say(message=''):
    print(message, flush=True)


def mark(name, value):
    RESULT['checks'][name] = value
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > 800:
        text = text[:800] + '...'
    say(f'CHECK {name}: {text}')


def write_text(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text or '', encoding='utf-8')


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def run(name, cmd, *, timeout, ok_codes=(0,), env=None, cwd=None):
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    try:
        proc = subprocess.run([str(x) for x in cmd], timeout=timeout, env=env, cwd=cwd,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        raw = proc.stdout or b''
        rc = proc.returncode
        text = raw.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or b''
        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw)
        rc = 124
        text += f'\n[TIMEOUT after {timeout}s]\n'
    except Exception as exc:  # noqa: BLE001
        rc = 125
        text = f'[launch error] {type(exc).__name__}: {exc}\n'
    write_text(OUT / f'{name}.log', text)
    say(f'END {name}: rc={rc} elapsed={round(time.monotonic() - started, 1)}s')
    if rc not in ok_codes:
        raise RuntimeError(f'{name} failed rc={rc} (see {name}.log)')
    return rc, text


def environment():
    import platform
    import sysconfig
    info = {
        'os': platform.platform(),
        'win32_ver': list(platform.win32_ver()),
        'machine': platform.machine(),
        'python': sys.version.replace('\n', ' '),
        'python_platform': sysconfig.get_platform(),
        'runner_os': os.environ.get('RUNNER_OS', ''),
        'runner_arch': os.environ.get('RUNNER_ARCH', ''),
        'runner_name': os.environ.get('RUNNER_NAME', ''),
        'user': os.environ.get('USERNAME', ''),
    }
    write_json(OUT / 'environment.json', info)
    say('ENVIRONMENT ' + json.dumps(info, ensure_ascii=False))
    if not info['os'].lower().startswith('windows'):
        raise RuntimeError('not a Windows runner')
    mark('environment', info)


def find_exe(name, extra):
    found = shutil.which(name)
    if found:
        return found
    for candidate in extra:
        if Path(candidate).is_file():
            return candidate
    return None


def download():
    part = WORK / (ZIP_NAME + '.part')
    part.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(ZIP_URL, headers={'User-Agent': 'kb-a10-av'})
    with urllib.request.urlopen(request, timeout=120) as response, open(part, 'wb') as out:
        total = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            total += len(chunk)
    digest = hashlib.sha256(part.read_bytes()).hexdigest()
    if digest != ZIP_SHA256:
        part.unlink(missing_ok=True)
        raise RuntimeError(f'sha256 mismatch: {digest}')
    os.replace(part, WORK / ZIP_NAME)
    mark('zip_sha256', digest)
    mark('zip_bytes', total)
    return WORK / ZIP_NAME


def find_clam_dirs():
    roots = [Path(r'C:\ProgramData\Chocolatey\lib\clamav\tools'),
             Path(r'C:\Program Files\ClamAV'),
             Path(r'C:\Program Files (x86)\ClamAV')]
    dirs = []
    for root in roots:
        if not root.is_dir():
            continue
        for exe in root.rglob('freshclam.exe'):
            if exe.parent not in dirs:
                dirs.append(exe.parent)
    return dirs


def find_databases():
    rows = []
    roots = [Path(r'C:\kb-av-db'), Path(r'C:\ProgramData\ClamAV'),
             Path(r'C:\Program Files\ClamAV')]
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for path in root.rglob('*'):
                if path.is_file() and re.search(r'(main|daily|bytecode)\.(c[lv]d|ndb)$',
                                                 path.name, re.I):
                    rows.append({'path': str(path), 'bytes': path.stat().st_size,
                                 'mtime': time.strftime('%Y-%m-%d %H:%M:%S',
                                                        time.localtime(path.stat().st_mtime))})
        except OSError:
            pass
    return rows


def scan_summary(text):
    infected = re.search(r'Infected files:\s*(\d+)', text)
    scanned = re.search(r'Scanned files:\s*(\d+)', text)
    data_read = re.search(r'Data scanned:\s*([^\n]+)', text)
    found = [line.strip() for line in text.splitlines() if 'FOUND' in line][:20]
    return {
        'infected_files': int(infected.group(1)) if infected else None,
        'scanned_files': int(scanned.group(1)) if scanned else None,
        'data_scanned': data_read.group(1).strip() if data_read else None,
        'found_lines': found,
    }


def main():
    started = time.monotonic()
    success = False
    try:
        for path in (WORK, OUT):
            if path.exists():
                shutil.rmtree(path)
        OUT.mkdir(parents=True, exist_ok=True)
        environment()

        clamscan = find_exe('clamscan', [
            r'C:\Program Files\ClamAV\clamscan.exe',
            r'C:\Program Files (x86)\ClamAV\clamscan.exe'])
        freshclam = find_exe('freshclam', [
            r'C:\Program Files\ClamAV\freshclam.exe',
            r'C:\Program Files (x86)\ClamAV\freshclam.exe'])
        mark('clamscan_path', clamscan)
        mark('freshclam_path', freshclam)
        if not clamscan or not freshclam:
            raise RuntimeError('ClamAV executables not found after choco install')
        _, ver = run('clamav-version', [clamscan, '--version'], timeout=60)
        mark('clamav_version', ver.strip().splitlines()[-1] if ver.strip() else '')
        if not ver.strip():
            raise RuntimeError('clamscan --version returned no output')

        # The zip ships conf_examples/freshclam.conf.sample but no freshclam.conf; freshclam
        # exits 2 without it. Copy the sample beside the real exe and point --datadir at a
        # writable directory so signatures go to a path we can inspect afterwards.
        dirs = find_clam_dirs()
        mark('clamav_dirs', [str(d) for d in dirs])
        if not dirs:
            raise RuntimeError('freshclam.exe not found under Chocolatey tools')
        clam_dir = dirs[0]
        sample = clam_dir / 'conf_examples' / 'freshclam.conf.sample'
        conf = clam_dir / 'freshclam.conf'
        if sample.is_file():
            # The sample contains the literal directive "Example"; ClamAV's config parser
            # refuses any config that still has it ("Please edit the example config file").
            raw = sample.read_text(encoding='utf-8', errors='replace')
            kept = [line for line in raw.splitlines() if line.strip() != 'Example']
            conf.write_text('\n'.join(kept) + '\n', encoding='utf-8')
        mark('freshclam_conf_exists', conf.is_file())
        dbdir = Path(r'C:\kb-av-db')
        dbdir.mkdir(parents=True, exist_ok=True)
        fresh_exe = clam_dir / 'freshclam.exe'
        fresh_rc, _fresh = run('freshclam', [fresh_exe, f'--datadir={dbdir}', '--stdout'],
                               timeout=900, ok_codes=(0, 1))
        mark('freshclam_rc', fresh_rc)
        dbs = find_databases()
        write_json(OUT / 'clamav-databases.json', dbs)
        mark('clamav_databases', [{k: d[k] for k in ('path', 'bytes', 'mtime')} for d in dbs])
        if not dbs:
            raise RuntimeError('no ClamAV signature database found after freshclam')

        zip_path = download()

        _, zip_out = run('scan-zip', [clamscan, f'--database={dbdir}', '--stdout',
                                       str(zip_path)], timeout=1200, ok_codes=(0, 1))
        zip_summary = scan_summary(zip_out)
        write_json(OUT / 'scan-zip.json', zip_summary)
        mark('scan_zip', zip_summary)
        if zip_summary['infected_files'] != 0:
            raise RuntimeError('ClamAV found an infected file in the release ZIP')

        app = WORK / 'app'
        app.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError('corrupt ZIP member: ' + bad)
            archive.extractall(app)
        files = [p for p in app.rglob('*') if p.is_file()]
        mark('extracted_files', len(files))

        _, dir_out = run('scan-extracted', [clamscan, f'--database={dbdir}', '--stdout',
                                             '--recursive', str(app)],
                         timeout=2400, ok_codes=(0, 1))
        dir_summary = scan_summary(dir_out)
        write_json(OUT / 'scan-extracted.json', dir_summary)
        mark('scan_extracted', dir_summary)
        if dir_summary['infected_files'] != 0:
            raise RuntimeError('ClamAV found an infected file in the extracted release')

        success = True
        say('A10_WINDOWS_X64_CLAMAV_RESULT=PASS')
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say(f'A10_WINDOWS_X64_CLAMAV_RESULT=FAIL: {type(exc).__name__}: {exc}')
        say(traceback.format_exc())
    finally:
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        lines = [
            '# A-10 — third-party antivirus (ClamAV) scan of official 2.0.72 Windows ZIP',
            '',
            f'- Result: **{"PASS" if success else "FAIL"}**',
            f'- Version: `{VERSION}`; ZIP SHA-256 `{ZIP_SHA256}`',
            '- Scope: ClamAV (third-party open-source engine, Cisco Talos signatures) updated from',
            '  the official mirror, then scan of the release ZIP and all extracted files.',
            '- Not covered: commercial antivirus suites, SmartScreen reputation, Windows 10/11 client desktop.',
            '',
        ]
        for key, value in RESULT['checks'].items():
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            if len(text) > 1400:
                text = text[:1400] + '…'
            lines.append(f'- `{key}`: {text}')
        if RESULT['errors']:
            lines += ['', '## Errors', ''] + [f'- {x}' for x in RESULT['errors']]
        lines += ['', 'Evidence artifact: `a10-windows-x64-2072-clamav-evidence`.', '']
        write_text(OUT / 'summary.md', '\n'.join(lines))
        write_json(OUT / 'result.json', RESULT)
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
