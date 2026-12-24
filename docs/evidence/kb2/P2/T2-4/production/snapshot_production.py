#!/usr/bin/env python3
"""T2-4 生产只读快照：只打开 mode=ro，不写库。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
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


def _prompt_meta(config: object) -> dict:
    try:
        config = json.loads(config or '{}')
    except Exception:
        return {}
    if not isinstance(config, dict):
        return {}
    runner_id = str(((config.get('runner') or {}).get('id')) or '')
    values = (config.get('runner_config') or {}).get(runner_id) if runner_id else {}
    prompt = ''
    if isinstance(values, dict):
        items = values.get('prompt') or []
        if isinstance(items, list) and items:
            prompt = str((items[0] or {}).get('content') or '')
    return {
        'prep_version': str(config.get('prep_version') or ''),
        'prompt_sha256': hashlib.sha256(prompt.encode('utf-8')).hexdigest(),
        'prompt_chars': len(prompt),
    }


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

    prep_agents: dict[str, dict] = {}
    for name, config in connection.execute(
        "SELECT name, config FROM agents WHERE name LIKE '知识中枢写作·%' ORDER BY name"
    ):
        prep_agents[str(name)] = _prompt_meta(config)

    prep_rows = []
    for conversation_uuid, meta in connection.execute("SELECT uuid, meta_json FROM product_conversations"):
        try:
            state = (json.loads(meta or '{}') or {}).get('writing_prep')
        except Exception:
            state = None
        if not isinstance(state, dict):
            continue
        plan = state.get('route_plan') if isinstance(state.get('route_plan'), dict) else {}
        prep_rows.append(
            {
                'uuid': str(conversation_uuid),
                'status': str(state.get('status') or ''),
                'has_route_plan': bool(plan),
                'route_skills': [str(item.get('id') or '') for item in (plan.get('skills') or []) if isinstance(item, dict)],
                'route_frozen': bool(plan.get('frozen')) if plan else False,
                'route_snapshot': str(plan.get('catalog_snapshot') or ''),
            }
        )
    prep_rows.sort(key=lambda item: item['uuid'])
    prep_summary = {
        'conversations': len(prep_rows),
        'with_route_plan': sum(1 for item in prep_rows if item['has_route_plan']),
        'frozen_route_plans': sum(1 for item in prep_rows if item['route_frozen']),
        'statuses': {
            status: sum(1 for item in prep_rows if item['status'] == status)
            for status in sorted({item['status'] for item in prep_rows})
        },
        'rows': prep_rows,
        'rows_sha256': hashlib.sha256(
            json.dumps(prep_rows, ensure_ascii=False, sort_keys=True).encode('utf-8')
        ).hexdigest(),
    }
    result = {
        'db': str(DB),
        'tables': tables,
        'install_license_nonempty': license_nonempty,
        'max_audit_id': max_audit,
        'writing_prep': prep_summary,
        'prep_agents': prep_agents,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    connection.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
