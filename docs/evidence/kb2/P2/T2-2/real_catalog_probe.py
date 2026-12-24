#!/usr/bin/env python3
"""T2-2 真实目录路由探针：只读生产 API + kbx，不写库、不调模型。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'kb-next' / 'src'))
DB = ROOT / 'data' / 'product' / 'langbot.db'

from langbot.pkg.product.writing_route import ProductWritingRouteService  # noqa: E402


def _catalog() -> tuple[dict[str, dict], dict]:
    with urllib.request.urlopen('http://127.0.0.1:8765/api/product/settings/extensions', timeout=15) as response:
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
            meta_triggers = json.loads(str(row.get('triggers_json') or '[]'))
        except Exception:
            meta_triggers = []
        try:
            meta_payload = json.loads(str(row.get('meta_json') or '{}'))
        except Exception:
            meta_payload = {}
        catalog[name] = {
            'id': name,
            'kind': str(item.get('kind') or row.get('kind') or ''),
            'name': str(item.get('name') or row.get('display_name') or name),
            'description': str(item.get('summary') or '')[:500],
            'triggers': item.get('triggers') or meta_triggers,
            'task': str(item.get('task') or row.get('task') or ''),
            'domain': str(item.get('domain') or row.get('domain') or ''),
            'doctype': str(item.get('doctype') or row.get('doctype') or ''),
            'aliases': item.get('aliases') or [],
            'legacy_id': str(item.get('legacy_id') or row.get('legacy_id') or ''),
            'enabled': bool(item.get('enabled', True)),
            'primary': item.get('primary', meta_payload.get('primary', True)),
            'revision': str(item.get('revision') or row.get('revision') or ''),
            'digest': str(row.get('digest') or ''),
        }
    return catalog, snapshot


async def _run() -> dict:
    catalog, snapshot = _catalog()

    async def no_model(**kwargs):  # pragma: no cover - 这些样例应走规则快路径
        raise AssertionError('real fast path should not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    cases = [
        (
            'notice',
            '写一份关于2026年冬季安全生产培训的通知',
            {'genre': {'id': 'gongwen', 'name': '通知'}, 'domains': [], 'task': {'id': 'write', 'name': '写作'}},
        ),
        (
            'notice-safety',
            '写一份面向各生产单位的冬季安全生产培训通知',
            {
                'genre': {'id': 'gongwen', 'name': '通知'},
                'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
                'task': {'id': 'write', 'name': '写作'},
            },
        ),
        (
            'paper',
            '写一篇关于算法实验的论文',
            {'genre': {'id': 'lunwen', 'name': '论文'}, 'domains': [], 'task': {'id': 'write', 'name': '写作'}},
        ),
        (
            'revise',
            '修改这份通知',
            {'genre': {'id': 'gongwen', 'name': '通知'}, 'domains': [], 'task': {'id': 'revise', 'name': '修改'}},
        ),
    ]
    rows = []
    for name, text, need_brief in cases:
        result = await service.route(need_brief, text=text, catalog=catalog)
        rows.append({'case': name, 'text': text, 'need_brief': need_brief, 'result': result})
    return {
        'catalog_source': '/api/product/settings/extensions + kbx_skill_meta',
        'catalog_count': len(catalog),
        'api_skill_count': len(snapshot.get('skills') or []),
        'cases': rows,
    }


if __name__ == '__main__':
    print(json.dumps(asyncio.run(_run()), ensure_ascii=False, indent=2))
