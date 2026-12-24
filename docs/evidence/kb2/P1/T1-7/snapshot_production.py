#!/usr/bin/env python3
"""T1-7 生产只读快照：只打开 mode=ro，不写库。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
DB = ROOT / 'data' / 'product' / 'langbot.db'
TABLES = [
    'kbx_skill_meta',
    'kbx_skill_install',
    'kbx_skill_version',
    'kbx_skill_alias',
    'kbx_skill_settings',
    'kbx_audit_log',
    'kbx_writing_state',
]


def main() -> int:
    connection = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    tables: dict[str, dict] = {}
    for table in TABLES:
        cursor = connection.execute(f'SELECT * FROM {table}')
        columns = [item[0] for item in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        rows = sorted(rows, key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True))
        tables[table] = {
            'count': len(rows),
            'sha256': hashlib.sha256(
                json.dumps(rows, ensure_ascii=False, sort_keys=True).encode('utf-8')
            ).hexdigest(),
        }
    license_nonempty = connection.execute(
        "SELECT COUNT(*) FROM kbx_skill_install WHERE TRIM(COALESCE(license, '')) != ''"
    ).fetchone()[0]
    max_audit = connection.execute('SELECT COALESCE(MAX(id), 0) FROM kbx_audit_log').fetchone()[0]
    result = {
        'db': str(DB),
        'tables': tables,
        'install_license_nonempty': license_nonempty,
        'max_audit_id': max_audit,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    connection.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
