"""S-704：Windows 源码 ZIP 不得再带入 docs/evidence（Gitee 100 MiB 附件上限）。

2.0.66 发布会话：Windows ZIP 为 106,174,947 B，超过 Gitee 100 MiB（104,857,600 B）；
Gitee 拒绝 Windows zip，只上传了 DMG/FPK。ZIP 内有 3,997 条 docs/evidence 条目，
未压缩 69.74 MiB、压缩后 48.66 MiB；FPK/DMG 早已排除 docs/evidence，仅
Windows 的 git archive 没排除。修法：`.gitattributes` 增加
`/docs/evidence export-ignore`，并重建 ZIP。
"""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_windows_git_archive_excludes_development_evidence():
    r = subprocess.run(
        ['git', '-C', str(ROOT), 'archive', '--worktree-attributes', '--format=tar', 'HEAD'],
        capture_output=True,
    )
    if r.returncode != 0:
        return  # 无 .git 的源码归档里不跑开发机检查
    with tarfile.open(fileobj=io.BytesIO(r.stdout), mode='r:') as tf:
        names = tf.getnames()
    leaked = [n for n in names if n.startswith('docs/evidence/')]
    assert not leaked, leaked[:5]
    # 证明这不是把整个 docs 都排除了：用户文档仍在包内。
    assert 'docs/HANDOFF.md' in names
    assert 'docs/安装-Windows.md' in names
    attrs = (ROOT / '.gitattributes').read_text(encoding='utf-8')
    assert '/docs/evidence export-ignore' in attrs
