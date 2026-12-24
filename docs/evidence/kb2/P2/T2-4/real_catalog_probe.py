#!/usr/bin/env python3
"""T2-4 真实目录：用生产 22 条技能与真实 need_brief 验证三包组合（只读、不调模型）。"""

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
SESSION = 'f1bb43e9-42c8-445b-b495-5b17f5048c24'

from langbot.pkg.product.writing_route import ProductWritingRouteService  # noqa: E402


def _split(value):
    if isinstance(value, list):
        return value
    return [item.strip() for item in str(value or '').replace(';', ',').split(',') if item.strip()]


def _bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ('', '0', 'false', 'no', 'off')
    return bool(value)


def _catalog() -> dict[str, dict]:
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
        except Exception:
            payload = {}
        try:
            triggers = json.loads(str(row.get('triggers_json') or '[]'))
        except Exception:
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
            'primary': _bool(payload.get('primary'), True) if isinstance(payload, dict) else True,
            'revision': str(item.get('revision') or row.get('revision') or ''),
            'digest': str(row.get('digest') or ''),
            'source': str(item.get('source') or row.get('source') or 'builtin'),
            'excludes': _split(payload.get('excludes') if isinstance(payload, dict) else []),
            'compatible_with': _split(
                payload.get('compatible_with') if isinstance(payload, dict) else []
            ),
        }
    return catalog


def _need(session_id: str, *, with_domain: bool) -> tuple[dict, str]:
    with urllib.request.urlopen(
        f'http://127.0.0.1:8765/api/chat/history?session_id={session_id}', timeout=20
    ) as response:
        history = json.loads(response.read().decode('utf-8'))
    prep = history.get('prep') or {}
    need = json.loads(json.dumps(prep.get('need_brief') or {}, ensure_ascii=False))
    if not with_domain:
        need['domains'] = []
    return need, str((prep.get('need_brief') or {}).get('genre') or '')


async def _run() -> dict:
    catalog = _catalog()
    with urllib.request.urlopen(
        f'http://127.0.0.1:8765/api/chat/history?session_id={SESSION}', timeout=20
    ) as response:
        history = json.loads(response.read().decode('utf-8'))
    need, _genre = _need(SESSION, with_domain=True)
    original = str(((history.get('session') or {}).get('title') or ''))

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('真实规则快路径不应调用模型')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    with_domain = await service.route(need, text='写一份冬季安全生产培训通知', catalog=catalog)
    without_domain = await service.route(
        {**need, 'domains': []}, text='写一份冬季安全生产培训通知', catalog=catalog
    )
    return {
        'catalog_size': len(catalog),
        'source_session': SESSION,
        'need_brief': need,
        'with_domain': with_domain,
        'without_domain': without_domain,
        'checks': {
            'three_roles': [item['role'] for item in with_domain['skills']]
            == ['writing', 'domain', 'task'],
            'domain_id': [item['id'] for item in with_domain['skills']]
            == ['gongwen', 'ehs-expert', 'writing-task'],
            'no_missing': with_domain['missing'] == [],
            'no_conflicts': with_domain['conflicts'] == [],
            'rule_fast_path': with_domain['path'] == 'fast_rule',
            'model_not_called': with_domain['model']['status'] == 'not_called',
            'without_domain_two_roles': [item['role'] for item in without_domain['skills']]
            == ['writing', 'task'],
        },
    }


if __name__ == '__main__':
    result = asyncio.run(_run())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(result['checks'].values()) else 1)
