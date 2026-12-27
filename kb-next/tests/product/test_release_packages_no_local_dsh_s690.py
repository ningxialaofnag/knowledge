"""S-690：发行包不能带出本机 DSH 目录（规则、Wiki 缓存、入站语音附件）。"""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PRIVATE_PREFIX = '.' + 'dsh'


def test_git_archive_excludes_local_dsh_data():
    r = subprocess.run(
        ['git', '-C', str(ROOT), 'archive', '--worktree-attributes', '--format=tar', 'HEAD'],
        capture_output=True,
    )
    if r.returncode != 0:
        return  # 源码归档（无 .git）里不跑这条开发机检查
    with tarfile.open(fileobj=io.BytesIO(r.stdout), mode='r:') as tf:
        names = tf.getnames()
    leaked = [n for n in names
              if any(part.startswith(PRIVATE_PREFIX) for part in n.split('/'))]
    assert not leaked, leaked[:5]


def test_all_packagers_exclude_local_dsh_data():
    assert ".[d]sh*" in (ROOT / 'deploy' / 'build_fpk.sh').read_text(encoding='utf-8')
    assert ".[d]sh*" in (ROOT / 'mac' / 'installer' / 'build.sh').read_text(encoding='utf-8')
    assert "private_prefix = '.' + 'dsh'" in (
        ROOT / 'windows' / 'build_zip.py').read_text(encoding='utf-8')
    attrs = (ROOT / '.gitattributes').read_text(encoding='utf-8')
    assert '/[.]dsh export-ignore' in attrs
    assert '/[.]dsh-* export-ignore' in attrs
