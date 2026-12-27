#!/usr/bin/env python3
"""A-10 verification of the published 2.0.72 Windows x64 release on a
Windows 11 ARM64 **client desktop** runner (Prism x64 emulation, AVX/AVX2).

Runs only on a GitHub-hosted windows-11-arm runner. It never uses a model,
knowledge-hub account, API key, or other credential. The only content sent
anywhere is the public 2.0.72 release ZIP downloaded from GitHub.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

VERSION = '2.0.72'
ZIP_NAME = f'KnowledgeHub-{VERSION}-Windows-x64.zip'
ZIP_URL = (
    'https://github.com/ningxialaofnag/knowledge/releases/download/'
    f'v{VERSION}/{ZIP_NAME}'
)
ZIP_SHA256 = 'a26118305c15ce072cb841c2bd0542af8db4fe97b087c1c0f3fbbaab8f63e9f2'

TEMP = Path(os.environ.get('RUNNER_TEMP') or tempfile.gettempdir())
WORK = TEMP / f'kb-a10-win11arm-{VERSION}'
OUT = TEMP / 'kb-a10-win11arm-out'
APP = WORK / 'app'
ROOT = WORK / 'kb-root'
ZIP = WORK / ZIP_NAME
SUMMARY = []
RESULT = {'version': VERSION, 'checks': {}, 'errors': []}


def say(message: str = '') -> None:
    print(message, flush=True)


def mark(name: str, value) -> None:
    RESULT['checks'][name] = value
    say(f'CHECK {name}: {value}')


def summary(line: str) -> None:
    SUMMARY.append(line)
    say(line)


def child_env() -> dict:
    env = dict(os.environ)
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env.pop('PYTHONPATH', None)
    env['KB_WINDOWS_SETUP_NO_BROWSER'] = '1'
    env['KB_SETUP_NO_BROWSER'] = '1'
    return env


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def write_json(path: Path, value) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2))


def run(name: str, cmd, *, timeout: int, ok_codes=(0,), cwd=None, env=None):
    say(f'RUN {name}: {cmd[0]} ...')
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [str(x) for x in cmd], cwd=str(cwd or APP), env=env or child_env(),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
        )
        raw = proc.stdout or b''
        text = raw.decode('utf-8', 'replace')
        rc = proc.returncode
    except subprocess.TimeoutExpired as exc:
        raw = exc.stdout or b''
        if isinstance(raw, str):
            text = raw
        else:
            text = raw.decode('utf-8', 'replace')
        rc = 124
        text += f'\n[TIMEOUT after {timeout}s]\n'
    except Exception as exc:  # noqa: BLE001
        text = f'[launch error] {type(exc).__name__}: {exc}\n'
        rc = 125
    elapsed = round(time.monotonic() - started, 1)
    write_text(OUT / f'{name}.log', text)
    tail = text[-2500:]
    say(f'END {name}: rc={rc} elapsed={elapsed}s log={name}.log')
    if tail.strip():
        say(tail)
    if rc not in ok_codes:
        raise RuntimeError(f'{name} failed rc={rc} (see {name}.log)')
    return rc, text


def download() -> None:
    say(f'DOWNLOAD {ZIP_URL}')
    part = ZIP.with_name(ZIP.name + '.part')
    part.parent.mkdir(parents=True, exist_ok=True)
    last_error = None
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(
                ZIP_URL, headers={'User-Agent': f'kb-a10-ci/{VERSION}'})
            with urllib.request.urlopen(request, timeout=90) as response, open(part, 'wb') as out:
                total = int(response.headers.get('Content-Length') or 0)
                got = 0
                nxt = 8 * 1024 * 1024
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
                    if got >= nxt:
                        say(f'  downloaded {got / 1048576:.1f} MB'
                            + (f' / {total / 1048576:.1f} MB' if total else ''))
                        nxt += 8 * 1024 * 1024
            if total and got != total:
                raise RuntimeError(f'truncated download {got}/{total}')
            digest = hashlib.sha256(part.read_bytes()).hexdigest()
            if digest != ZIP_SHA256:
                raise RuntimeError(f'sha256 mismatch: {digest}')
            os.replace(part, ZIP)
            mark('zip_sha256', digest)
            mark('zip_bytes', ZIP.stat().st_size)
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            say(f'download attempt {attempt} failed: {exc}')
            try:
                part.unlink()
            except OSError:
                pass
            time.sleep(5 * attempt)
    raise RuntimeError(f'download failed: {last_error}')


def _powershell_os_info() -> dict:
    ps = (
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
        ['powershell', '-NoProfile', '-Command', ps],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180,
    )
    text = (proc.stdout or b'').decode('utf-8', 'replace').strip()
    if proc.returncode != 0:
        raise RuntimeError(f'Windows OS probe failed rc={proc.returncode}: {text[:500]}')
    return json.loads(text)


def environment() -> None:
    kernel32 = ctypes.windll.kernel32
    os_info = _powershell_os_info()
    write_json(OUT / 'os-info.json', os_info)
    machine_names = {0: 'unknown', 0x14c: 'x86', 0x8664: 'amd64', 0xaa64: 'arm64'}
    session_id = ctypes.c_ulong(0)
    kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id))
    wow = {}
    try:
        process_machine = ctypes.c_ushort(0)
        native_machine = ctypes.c_ushort(0)
        ok = kernel32.IsWow64Process2(
            kernel32.GetCurrentProcess(),
            ctypes.byref(process_machine), ctypes.byref(native_machine),
        )
        if ok:
            wow = {
                'process_machine': machine_names.get(process_machine.value, hex(process_machine.value)),
                'native_machine': machine_names.get(native_machine.value, hex(native_machine.value)),
            }
    except Exception as exc:  # noqa: BLE001
        wow = {'error': f'{type(exc).__name__}: {exc}'}
    info = {
        'os': platform.platform(),
        'win32_ver': list(platform.win32_ver()),
        'windows': os_info,
        'wow64': wow,
        'session_id': session_id.value,
        'machine': platform.machine(),
        'processor_architecture': os.environ.get('PROCESSOR_ARCHITECTURE', ''),
        'processor_architecture_wow64': os.environ.get('PROCESSOR_ARCHITEW6432', ''),
        'processor_identifier': os.environ.get('PROCESSOR_IDENTIFIER', ''),
        'python': sys.version.replace('\n', ' '),
        'python_platform': sysconfig.get_platform(),
        'python_bits': struct.calcsize('P') * 8,
        'cpu_count': os.cpu_count(),
        'user': os.environ.get('USERNAME', ''),
        'is_admin': bool(ctypes.windll.shell32.IsUserAnAdmin()),
        'avx': bool(kernel32.IsProcessorFeaturePresent(39)),
        'avx2': bool(kernel32.IsProcessorFeaturePresent(40)),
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
    mark('os_processor', f"{os_info.get('Processor')} / {os_info.get('Cores')} cores")
    mark('wow64', wow)
    mark('session_id', info['session_id'])
    mark('avx', info['avx'])
    mark('avx2', info['avx2'])
    mark('user', info['user'])
    mark('is_admin', info['is_admin'])
    if not info['avx']:
        raise RuntimeError('Prism x64 emulation on this Windows 11 ARM64 client did not expose AVX')
    if os.environ.get('A10_EXPECT_STANDARD_USER') == '1':
        if info['is_admin']:
            raise RuntimeError('standard-user verification is unexpectedly elevated')
        mark('expected_standard_user', True)


def parse_json_text(text: str, name: str) -> dict:
    stripped = text.strip()
    start = stripped.find('{')
    if start < 0:
        raise RuntimeError(f'{name}: no JSON object in output')
    try:
        return json.loads(stripped[start:])
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{name}: invalid JSON: {exc}') from exc


def install_and_check() -> Path:
    global APP
    say(f'EXTRACT {ZIP.name}')
    APP.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ZIP) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f'corrupt ZIP member: {bad}')
        archive.extractall(APP)
    # The public Windows ZIP contains one version-named top-level directory.
    if not (APP / 'windows' / 'setup.py').is_file():
        children = [p for p in APP.iterdir() if p.is_dir()]
        if len(children) == 1:
            APP = children[0]
    setup = APP / 'windows' / 'setup.py'
    if not setup.is_file():
        raise RuntimeError('windows/setup.py missing from released ZIP')
    mark('release_root', APP.name)

    _, pre_text = run('precheck', [sys.executable, str(setup), '--check', '--json'],
                      timeout=120, ok_codes=(0, 1))
    pre = parse_json_text(pre_text, 'precheck')
    write_json(OUT / 'precheck.json', pre)
    mark('precheck_python', pre.get('python'))
    mark('precheck_python_platform', pre.get('python_platform'))
    mark('precheck_python_problem', pre.get('python_problem'))
    if pre.get('python_platform') != 'win-amd64' or pre.get('python_problem'):
        raise RuntimeError('installer precheck did not accept the real x64 Python')

    env = child_env()
    env['KB_WINDOWS_SETUP_NO_BROWSER'] = '1'
    run('install', [sys.executable, str(setup), '--root', str(ROOT), '--yes', '--no-start'],
        timeout=2700, cwd=APP, env=env)

    _, post_text = run('postcheck', [sys.executable, str(setup), '--check', '--json'],
                       timeout=240, cwd=APP, env=env)
    post = parse_json_text(post_text, 'postcheck')
    write_json(OUT / 'postcheck.json', post)
    mark('postcheck_ok', post.get('ok'))
    mark('postcheck_python_platform', post.get('python_platform'))
    mark('postcheck_python_problem', post.get('python_problem'))
    mark('postcheck_onnxruntime_problem', post.get('onnxruntime_problem'))
    mark('postcheck_ocr_problem', post.get('ocr_problem'))
    mark('postcheck_steps', post.get('steps'))
    mark('postcheck_model', post.get('model'))
    if not post.get('ok'):
        raise RuntimeError('installed runtime did not pass setup --check')

    runtime_py = APP / 'runtime' / 'venv' / 'Scripts' / 'python.exe'
    if not runtime_py.is_file():
        raise RuntimeError('installed runtime Python is missing')
    mark('runtime_python_exists', True)
    return runtime_py


OCR_MAKER = r'''from pathlib import Path
import json, sys
import fitz
from PIL import Image, ImageDraw, ImageFont

out = Path(sys.argv[1])
font_path = r'C:\Windows\Fonts\arialbd.ttf'
if not Path(font_path).is_file():
    font_path = r'C:\Windows\Fonts\arial.ttf'
font = ImageFont.truetype(font_path, 64)
img = Image.new('RGB', (1240, 1754), 'white')
draw = ImageDraw.Draw(img)
lines = ['KnowledgeHub OCR', 'Windows x64 verification', 'Serial 20261227']
for index, line in enumerate(lines):
    draw.text((100, 260 + index * 130), line, fill='black', font=font)
png = out / 'ocr-scan-ci.png'
pdf = out / 'ocr-scan-ci.pdf'
img.save(png)
img.save(pdf, 'PDF', resolution=150.0)
doc = fitz.open(pdf)
text = '\n'.join(page.get_text() for page in doc)
images = sum(len(page.get_images(full=True)) for page in doc)
info = {'text_len': len(text.strip()), 'images': images, 'bytes': pdf.stat().st_size}
print(json.dumps(info))
'''


def make_ocr_pdf(runtime_py: Path) -> Path:
    maker = OUT / 'make_ocr_pdf.py'
    write_text(maker, OCR_MAKER)
    _, text = run('make-ocr-pdf', [runtime_py, str(maker), str(OUT)], timeout=120)
    payload = parse_json_text(text, 'make-ocr-pdf')
    mark('ocr_source_text_len', payload['text_len'])
    mark('ocr_source_images', payload['images'])
    if payload['text_len'] != 0 or payload['images'] < 1:
        raise RuntimeError('OCR fixture unexpectedly contains extractable text')
    pdf = OUT / 'ocr-scan-ci.pdf'
    if not pdf.is_file():
        raise RuntimeError('OCR fixture PDF not created')
    return pdf


def http_json(url: str, *, timeout: int = 30):
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return response.status, json.loads(body.decode('utf-8'))


def wait_health(port: int, path: str, *, timeout: int = 180):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            status, body = http_json(f'http://127.0.0.1:{port}{path}', timeout=10)
            if status == 200:
                return body
            last = f'HTTP {status}'
        except Exception as exc:  # noqa: BLE001
            last = f'{type(exc).__name__}: {exc}'
        time.sleep(2)
    raise RuntimeError(f'service {port}{path} not ready: {last}')


def upload_file(url: str, path: Path, timeout: int):
    boundary = '----kbA10CI' + os.urandom(12).hex()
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
                 'Accept': 'application/json'},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        return response.status, json.loads(raw.decode('utf-8'))


def services_and_ocr(runtime_py: Path, scan_pdf: Path) -> None:
    env = child_env()
    started = False
    try:
        run('start-services', [runtime_py, str(APP / 'windows' / 'kbctl.py'), 'start'],
            timeout=300, cwd=APP, env=env)
        started = True
        _, status_text = run('service-status',
                             [runtime_py, str(APP / 'windows' / 'kbctl.py'), 'status'],
                             timeout=90, cwd=APP, env=env)
        port_file = Path(env['APPDATA']) / '知识中枢' / '服务端口.json'
        if not port_file.is_file():
            raise RuntimeError(f'port state missing: {port_file}')
        ports = json.loads(port_file.read_text(encoding='utf-8'))['ports']
        write_json(OUT / 'ports.json', ports)
        mark('ports', ports)

        health = {}
        for role, port_key, path in (('api', 'api', '/health'),
                                     ('app', 'legacy', '/health'),
                                     ('agent', 'agent', '/health'),
                                     ('gateway', 'http', '/api/about')):
            health[role] = wait_health(int(ports[port_key]), path)
        write_json(OUT / 'health.json', health)
        mark('health_all_200', all(health.get(role) for role in health))

        # kbctl's persisted role key for the gateway is "http", not "gateway".
        gateway = f"http://127.0.0.1:{int(ports['http'])}"
        _, about = http_json(gateway + '/api/about')
        write_json(OUT / 'about.json', about)
        mark('about', {k: about.get(k) for k in ('version', 'commit', 'ok')})
        if about.get('version') != VERSION:
            raise RuntimeError(f"about version mismatch: {about.get('version')}")

        upload_url = gateway + '/api/upload?sync=1'
        say(f'UPLOAD {upload_url} ({scan_pdf.name}, {scan_pdf.stat().st_size} bytes)')
        started_upload = time.monotonic()
        upload_status, uploaded = upload_file(upload_url, scan_pdf, timeout=2400)
        write_json(OUT / 'upload.json', uploaded)
        elapsed = round(time.monotonic() - started_upload, 1)
        mark('upload_http', upload_status)
        mark('upload_elapsed_s', elapsed)
        proc = uploaded.get('processed') or {}
        mark('upload_ingested', proc.get('ingested'))
        mark('upload_details', proc.get('details'))
        if upload_status != 200 or not uploaded.get('ok') or proc.get('ingested') != 1:
            raise RuntimeError('OCR PDF did not ingest successfully')

        _, after = http_json(gateway + '/api/about')
        mark('about_after_upload', {k: after.get(k) for k in ('version', 'ok')})
        search_url = gateway + '/api/search?' + urllib.parse.urlencode(
            {'q': '20261227', 'k': '5', 'slim': '1', 'nocache': '1'})
        found = None
        for attempt in range(8):
            search_status, searched = http_json(search_url, timeout=120)
            write_json(OUT / f'search-{attempt + 1}.json', searched)
            if search_status == 200 and int(searched.get('count') or 0) > 0:
                found = searched
                break
            time.sleep(3)
        if not found:
            raise RuntimeError('OCR serial number was not searchable')
        rows = found.get('results') or []
        first = rows[0]
        evidence = {
            'count': found.get('count'),
            'mode': found.get('mode'),
            'source': first.get('source'),
            'matched': first.get('matched'),
            'exact': first.get('exact'),
            'text_contains_serial': '20261227' in (first.get('text') or ''),
            'text_excerpt': (first.get('text') or '')[:500],
        }
        write_json(OUT / 'search-evidence.json', evidence)
        mark('search_evidence', evidence)
        if not evidence['text_contains_serial']:
            raise RuntimeError('search hit does not contain the OCR-only serial')
        mark('search_hit', True)

        _, stats = http_json(gateway + '/api/stats')
        write_json(OUT / 'stats.json', stats)
        mark('stats', {k: stats.get(k) for k in ('docs', 'chunks', 'index_sources')})
    finally:
        if started:
            try:
                run('stop-services', [runtime_py, str(APP / 'windows' / 'kbctl.py'), 'stop'],
                    timeout=120, cwd=APP, env=env, ok_codes=(0, 1))
            except Exception as exc:  # noqa: BLE001
                say(f'stop-services cleanup failed: {exc}')


def write_summary(success: bool) -> None:
    lines = [
        '# A-10 — Windows 11 ARM64 client desktop verification of official 2.0.72',
        '',
        f'- Result: **{"PASS" if success else "FAIL"}**',
        f'- Runner: `{os.environ.get("RUNNER_OS", "")}` / `{os.environ.get("RUNNER_ARCH", "")}`'
        f' — `{os.environ.get("RUNNER_NAME", "")}`',
        f'- Version: `{VERSION}`; ZIP SHA-256: `{RESULT["checks"].get("zip_sha256", "n/a")}`',
        '- Scope: release install, real PaddleOCR on an image-only PDF, four services, search.',
        '- Platform: Windows 11 Enterprise ARM64 client desktop, x64 emulation (Prism) with AVX/AVX2.',
        '- Not covered: Windows 10, native ARM64, third-party antivirus/SmartScreen, Windows GUI shell.',
        '',
    ]
    for key, value in RESULT['checks'].items():
        text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
        if len(text) > 1000:
            text = text[:1000] + '…'
        lines.append(f'- `{key}`: {text}')
    if RESULT['errors']:
        lines += ['', '## Errors', ''] + [f'- {line}' for line in RESULT['errors']]
    lines += ['', 'Evidence artifact: `a10-windows-11-arm-2072-evidence`.', '']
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
        download()
        runtime_py = install_and_check()
        scan_pdf = make_ocr_pdf(runtime_py)
        services_and_ocr(runtime_py, scan_pdf)
        success = True
        say('A10_WINDOWS_11_ARM_RESULT=PASS')
    except Exception as exc:  # noqa: BLE001
        RESULT['errors'].append(f'{type(exc).__name__}: {exc}')
        say(f'A10_WINDOWS_11_ARM_RESULT=FAIL: {type(exc).__name__}: {exc}')
        say(traceback.format_exc())
    finally:
        RESULT['elapsed_s'] = round(time.monotonic() - started, 1)
        RESULT['success'] = success
        write_summary(success)
        say(f'evidence={OUT}')
    return 0 if success else 1


if __name__ == '__main__':
    raise SystemExit(main())
