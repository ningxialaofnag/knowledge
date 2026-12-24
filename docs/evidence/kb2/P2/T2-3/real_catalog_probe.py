#!/usr/bin/env python3
"""T2-3 真实目录组合探针：只读生产 API + kbx，不写库、不调模型。"""

from __future__ import annotations

import asyncio
import copy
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
            'source': str(item.get('source') or row.get('source') or 'builtin'),
            'excludes': item.get('excludes') or [],
            'compatible_with': item.get('compatible_with') or [],
        }
    return catalog, snapshot


def _need(genre_id: str = 'gongwen', *, with_domain: bool = False) -> dict:
    return {
        'genre': {'id': genre_id, 'name': '通知'},
        'domains': [{'id': 'ehs-expert', 'name': '安全环保'}] if with_domain else [],
        'task': {'id': 'write', 'name': '写作'},
    }


async def _run() -> dict:
    catalog, snapshot = _catalog()

    async def no_model(**kwargs):  # pragma: no cover - 这些样例应走规则快路径
        raise AssertionError('T2-3 real fast path should not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    cases = [
        ('three-roles', _need(with_domain=True), [], '写一份冬季安全生产培训通知'),
        ('explicit-override', _need(), ['xiaoshuo'], '写一份通知'),
        ('role-limit-conflict', _need(), ['gongwen', 'xiaoshuo'], '写一份通知'),
        ('id-and-display-dedupe', _need(), ['gongwen', '公文写作'], '写一份通知'),
        ('unknown-user-package', _need(), [{'id': 'ghost-writing', 'role': 'writing'}], '写一份通知'),
    ]
    rows = []
    for name, need_brief, explicit, text in cases:
        result = await service.route(need_brief, text=text, catalog=catalog, explicit=explicit)
        rows.append(
            {
                'case': name,
                'need_brief': need_brief,
                'explicit': explicit,
                'result': result,
            }
        )

    for name, explicit in (('disabled-user', ['gongwen']), ('disabled-auto', [])):
        disabled = copy.deepcopy(catalog)
        disabled['gongwen']['enabled'] = False
        result = await service.route(
            _need(), text='写一份通知', catalog=disabled, explicit=explicit
        )
        rows.append(
            {
                'case': name,
                'need_brief': _need(),
                'explicit': explicit,
                'note': '只读生产目录的内存副本：gongwen.enabled=false，未写生产库',
                'result': result,
            }
        )
    return {
        'catalog_source': '/api/product/settings/extensions + kbx_skill_meta',
        'catalog_count': len(catalog),
        'api_skill_count': len(snapshot.get('skills') or []),
        'cases': rows,
    }


if __name__ == '__main__':
    print(json.dumps(asyncio.run(_run()), ensure_ascii=False, indent=2))
