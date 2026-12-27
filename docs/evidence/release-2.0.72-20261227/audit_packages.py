"""2.0.72 发布三包回读：条目数、私有前缀零命中、关键文件 SHA-256 与仓库一致。"""
import hashlib
import os
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path('/Users/kevin/知识中枢')
VER = '2.0.72'
KEY = [
    'app.py', 'upload_handler.py', 'fast_compile.py', 'night_worker.py',
    'knot.py', 'doc_pipeline.py', 'config.py', 'CHANGELOG.md', 'README.md',
    'README.en.md', 'docs/安装-Windows.md', 'kb-next/builtin/extensions.json',
    'kb-next/pyproject.toml', 'kb-next/src/kb_core/__init__.py',
    'kb-next/src/langbot/__init__.py', 'kb-next/src/langbot/pkg/product/version.py',
    'mac/KBShell', 'paddle_boot.py', 'windows/install_paths.py',
    'windows/setup.py', 'windows/uninstall.py', 'windows/autostart.py',
    'windows/build_zip.py',
    'kb-next/src/langbot/pkg/product/settings/legacy_projection.py',
    'hybrid_search.py', 'kb-next/src/kb_core/retrieval.py', 'templates/main.html',
    'kb-next/src/langbot/pkg/plugin/connector.py',
]
TEST_KEYS = [
    'kb-next/tests/product/test_step12b_projection_data_root.py',
    'kb-next/tests/product/test_windows_uninstall_no_setup_s706.py',
    'kb-next/tests/product/test_windows_setup_python_arch_s711.py',
    'kb-next/tests/kb_core/test_retrieval_qa.py',
    'kb-next/tests/product/test_search_excerpt_s708.py',
    'kb-next/tests/product/test_plugin_runtime_debug_port_s710.py',
]
PRIVATE_ROOTS = ('.git', '.agent-teams', '.d' + 'sh')


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def priv(n):
    return any(part in PRIVATE_ROOTS[:2] or part.startswith(PRIVATE_ROOTS[2])
               for part in Path(n).parts if part not in ('.', ''))


def check_entries(prefix, entries, filesha, keys):
    bad = [n for n in entries if priv(n)]
    print(f'{prefix} entries={len(entries)} files={len(filesha)} private={len(bad)}', flush=True)
    if bad:
        print('  PRIVATE', bad[:5], flush=True)
    mism = []
    for f in keys:
        want = sha(ROOT / f)
        got = filesha.get(f)
        print(f'{prefix} {f} present={got is not None} sha_match={got == want}', flush=True)
        if got != want:
            mism.append(f)
    return bad, mism


fail = []
pbad = []
print('version', VER)
print('source_hashes:')
for f in KEY + TEST_KEYS:
    print(' ', sha(ROOT / f), f)

with tarfile.open(ROOT / f'dist/kb-agent_{VER}_all.fpk', 'r:gz') as t:
    outer = t.getnames()
    inner = t.extractfile('./app.tgz')
    with tarfile.open(fileobj=inner, mode='r:gz') as a:
        members = [m for m in a.getmembers() if m.isfile()]
        sha_fp = {}
        for m in members:
            n = m.name.removeprefix('./kb/')
            sha_fp[n] = hashlib.sha256(a.extractfile(m).read()).hexdigest()
        print('fpk outer entries=', len(outer))
        print('fpk-app entries=', len(a.getnames()), 'files=', len(members))
        bad, mism = check_entries('fpk', [m.name for m in members], sha_fp, KEY)
        pbad += bad
        fail += mism

with zipfile.ZipFile(ROOT / f'dist/知识中枢-{VER}-Windows-x64.zip') as z:
    names = z.namelist()
    files = [n for n in names if not n.endswith('/')]
    evid = [n for n in names if n.startswith(f'知识中枢-{VER}/docs/evidence')]
    print('winzip_evidence_entries=', len(evid), flush=True)
    if evid:
        fail += evid
    prefix = f'知识中枢-{VER}/'
    sha_win = {n[len(prefix):] if n.startswith(prefix) else n: hashlib.sha256(z.read(n)).hexdigest()
               for n in files}
    print('winzip entries=', len(names), 'files=', len(files))
    bad, mism = check_entries('winzip', names, sha_win, KEY + TEST_KEYS)
    pbad += bad
    fail += mism

mnt = Path(open('/tmp/kb2072_mnt_path').read().strip())
payload = mnt / '知识中枢 安装器.app/Contents/Resources/payload'
sha_dmg = {}
for dp, dns, fns in os.walk(payload):
    for fn in fns:
        p = Path(dp) / fn
        rel = str(p.relative_to(payload))
        if p.is_symlink():
            continue
        sha_dmg[rel] = sha(p)
print('dmg files=', len(sha_dmg))
bad, mism = check_entries('dmg', list(sha_dmg), sha_dmg, KEY)
pbad += bad
fail += mism
print('private_entries=', sorted(set(pbad))[:5])
print('ALL_KEY_MATCH=', not fail, 'failures=', fail)
sys.exit(0 if not fail and not pbad else 1)
