#!/usr/bin/env python3
"""知识中枢产品数据备份快照（A-14）。

先把活动目录做成一份固定 stage：普通文件只读一次，SQLite 用在线 backup API
复制并跳过它自己的 -wal/-shm/-journal 旁路文件；归档和 sha256 清单都从这份
固定 stage 生成，不再二次遍历活动目录。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
from pathlib import Path

SKIP_DIRS = {'__pycache__', '.venv'}
SQLITE_EXTS = {'.db', '.sqlite', '.sqlite3'}


def _sqlite_rels(source: Path) -> set[str]:
    out = set()
    for base, dirs, names in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in names:
            path = Path(base) / name
            if path.suffix.lower() in SQLITE_EXTS:
                out.add(path.relative_to(source).as_posix())
    return out


def _is_sqlite_sidecar(path: Path, source: Path, sqlite_rels: set[str]) -> bool:
    for suffix in ('-wal', '-shm', '-journal'):
        if path.name.endswith(suffix):
            base = path.with_name(path.name[:-len(suffix)])
            return base.relative_to(source).as_posix() in sqlite_rels
    return False


def stage_copy(source: Path, stage: Path) -> None:
    sqlite_rels = _sqlite_rels(source)
    for base, dirs, names in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            src = Path(base) / name
            rel = src.relative_to(source)
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.suffix.lower() in SQLITE_EXTS:
                # 在线备份包含已提交的 WAL 内容，得到单文件、自洽的 SQLite。
                src_con = sqlite3.connect(f'file:{src}?mode=ro', uri=True, timeout=60)
                try:
                    dst_con = sqlite3.connect(str(dst))
                    try:
                        src_con.backup(dst_con)
                    finally:
                        dst_con.close()
                finally:
                    src_con.close()
                continue
            if _is_sqlite_sidecar(src, source, sqlite_rels):
                continue
            shutil.copy2(src, dst)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def build_snapshot(source: Path, snap_dir: Path) -> dict:
    snap_dir.mkdir(parents=True, exist_ok=True)
    archive = snap_dir / 'payload.tar.gz'
    manifest_path = snap_dir / 'manifest.json'
    with tempfile.TemporaryDirectory(prefix='kb-backup-stage-') as tmp:
        stage = Path(tmp)
        stage_copy(source, stage)
        with tarfile.open(archive, 'w:gz') as tf:
            for base, dirs, names in os.walk(stage):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for name in sorted(names):
                    path = Path(base) / name
                    tf.add(path, arcname=path.relative_to(stage).as_posix(), recursive=False)
        files = []
        for base, dirs, names in os.walk(stage):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(names):
                path = Path(base) / name
                rel = path.relative_to(stage).as_posix()
                digest = hashlib.sha256()
                size = 0
                with path.open('rb') as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                        digest.update(chunk)
                        size += len(chunk)
                files.append({'path': rel, 'size': size, 'sha256': digest.hexdigest()})
    archive_sha = _sha256(archive)
    (snap_dir / 'payload.tar.gz.sha256').write_text(
        f'{archive_sha}  payload.tar.gz\n', encoding='utf-8'
    )
    manifest = {
        'format': 'kb-next-product-backup-v1',
        'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'source': str(source),
        'archive': 'payload.tar.gz',
        'archive_sha256': archive_sha,
        'file_count': len(files),
        'total_bytes': sum(item['size'] for item in files),
        'files': files,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(
        {k: manifest[k] for k in ('format', 'created_at', 'file_count', 'total_bytes', 'archive_sha256')},
        ensure_ascii=False,
    ))
    return manifest


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description='知识中枢产品数据备份快照')
    parser.add_argument('--source', required=True)
    parser.add_argument('--snapshot', required=True)
    args = parser.parse_args(argv)
    build_snapshot(Path(args.source), Path(args.snapshot))
    return 0


if __name__ == '__main__':
    sys.exit(main())
