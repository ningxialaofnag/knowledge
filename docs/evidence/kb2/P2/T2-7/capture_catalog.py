#!/usr/bin/env python3
"""T2-7：只读抓取当前生产 22 条技能元数据，生成本地路由回归目录。

只读 `/api/product/settings/extensions` 与 `kbx_skill_meta`；不写库、不改技能。
测试基线 `kb-next/tests/product/fixtures/route_catalog_p2.json` 由本脚本生成。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
DB = ROOT / 'data' / 'product' / 'langbot.db'


def _split(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value or '').replace(';', ',').split(',') if item.strip()]


def _bool(value, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ('', '0', 'false', 'no', 'off')
    return bool(value)


def capture() -> dict[str, dict]:
    with urllib.request.urlopen(
        'http://127.0.0.1:8765/api/product/settings/extensions', timeout=15
    ) as response:
        snapshot = json.loads(response.read().decode('utf-8'))
    connection = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    meta = {str(row['name']): dict(row) for row in connection.execute('SELECT * FROM kbx_skill_meta')}
    connection.close()

    catalog: dict[str, dict] = {}
    for item in snapshot.get('skills') or []:
        name = str(item.get('id') or '')
        if not name:
            continue
        row = meta.get(name) or {}
        try:
            payload = json.loads(str(row.get('meta_json') or '{}'))
        except Exception:  # noqa: BLE001 - 坏元数据不阻断目录抓取
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        try:
            triggers = json.loads(str(row.get('triggers_json') or '[]'))
        except Exception:  # noqa: BLE001
            triggers = []
        catalog[name] = {
            'id': name,
            'kind': str(item.get('kind') or row.get('kind') or ''),
            'name': str(item.get('name') or row.get('display_name') or name),
            'description': str(item.get('summary') or '')[:500],
            'triggers': item.get('triggers') or triggers,
            'task': str(item.get('task') or row.get('task') or ''),
            'domain': str(item.get('domain') or row.get('domain') or ''),
            'doctype': str(item.get('doctype') or row.get('doctype') or ''),
            'aliases': item.get('aliases') or [],
            'legacy_id': str(item.get('legacy_id') or row.get('legacy_id') or ''),
            'enabled': bool(item.get('enabled', True)),
            'primary': _bool(payload.get('primary'), True),
            'revision': str(item.get('revision') or row.get('revision') or ''),
            'digest': str(row.get('digest') or ''),
            'source': str(item.get('source') or row.get('source') or 'builtin'),
            'requires_tools': _split(payload.get('requires_tools') or row.get('requires_tools')),
            'excludes': _split(payload.get('excludes')),
            'compatible_with': _split(payload.get('compatible_with')),
        }
    return catalog


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='')
    args = parser.parse_args()
    catalog = capture()
    text = json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    if args.output:
        Path(args.output).write_text(text, encoding='utf-8')
    else:
        print(text, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
