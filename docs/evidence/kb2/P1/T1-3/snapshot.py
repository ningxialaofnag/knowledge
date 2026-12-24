#!/usr/bin/env python3
"""T1-3 证据快照：22 条技能索引/安装表与 7 个核心包当前快照的只读哈希。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[5]
DB = ROOT / 'data/product/langbot.db'
STORE = (
    ROOT
    / 'data/product/skills/tenants/ws-d12e97035f893a7496304b83/.langbot-skill-store/revisions'
)
CORE = [
    'writing-task',
    'revise-task',
    'review-task',
    'polish-task',
    'ehs-expert',
    'computer-expert',
    'legal-finance-expert',
]


def _rows(connection: sqlite3.Connection, table: str) -> list[dict]:
    cursor = connection.execute(f'SELECT * FROM {table}')
    columns = [item[0] for item in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return sorted(rows, key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True))


def _package_hash(package: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(package.rglob('*')):
        if not path.is_file():
            continue
        digest.update(path.relative_to(package).as_posix().encode('utf-8'))
        digest.update(b'\0')
        digest.update(path.read_bytes())
        digest.update(b'\0')
    return digest.hexdigest()


def main() -> None:
    connection = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    tables = {
        'kbx_skill_meta': _rows(connection, 'kbx_skill_meta'),
        'kbx_skill_install': _rows(connection, 'kbx_skill_install'),
    }
    counts = {
        table: connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        for table in [
            'kbx_skill_meta',
            'kbx_skill_install',
            'kbx_skill_version',
            'kbx_skill_alias',
            'kbx_skill_settings',
            'kbx_audit_log',
            'kbx_writing_state',
        ]
    }
    packages = {}
    for name in CORE:
        row = connection.execute(
            'SELECT revision FROM kbx_skill_meta WHERE name = ?',
            (name,),
        ).fetchone()
        revision = str(row[0]).split(':', 1)[-1] if row else ''
        package = STORE / revision / 'package'
        packages[name] = {
            'revision': revision,
            'exists': package.is_dir(),
            'package_sha256': _package_hash(package) if package.is_dir() else '',
            'files': sorted(
                path.relative_to(package).as_posix()
                for path in package.rglob('*')
                if path.is_file()
            )
            if package.is_dir()
            else [],
        }
    print(
        json.dumps(
            {'counts': counts, 'tables': tables, 'core_packages': packages},
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == '__main__':
    main()
