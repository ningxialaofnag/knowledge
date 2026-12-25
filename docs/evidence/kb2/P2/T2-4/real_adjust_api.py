#!/usr/bin/env python3
"""T2-4 真实确认前调整接口：删除/替换/添加/恢复，并核对未确认状态与不调模型。"""

from __future__ import annotations

import json
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
OUT = Path(__file__).resolve().parent / 'real'
SESSION = json.loads(
    (OUT / 'real-e2e.json').read_text(encoding='utf-8')
)['session_id']
INITIAL = ['gongwen', 'ehs-expert', 'writing-task']


def _history():
    return requests.get(
        BASE + '/api/chat/history', params={'session_id': SESSION}, timeout=20
    ).json()


def _post(ids):
    response = requests.post(
        BASE + '/api/chat/prep/route',
        json={'session_id': SESSION, 'skills': ids},
        timeout=30,
    )
    try:
        body = response.json()
    except Exception:
        body = {'ok': False, 'raw': response.text[:500]}
    return response.status_code, body


def _ids(body):
    plan = ((body.get('prep') or {}).get('route_plan') or {})
    return [str(item.get('id') or '') for item in (plan.get('skills') or []) if isinstance(item, dict)]


def main() -> int:
    options = requests.get(
        BASE + '/api/chat/prep/route/options', params={'session_id': SESSION}, timeout=20
    )
    options.raise_for_status()
    rows = options.json().get('options') or []
    by_id = {str(row.get('id')): row for row in rows}
    initial = _history().get('prep') or {}
    initial_ids = [str(item.get('id') or '') for item in ((initial.get('route_plan') or {}).get('skills') or [])]
    alt_writing = next(
        (
            row['id']
            for row in rows
            if row.get('role') == 'writing' and row.get('id') != 'gongwen' and row.get('enabled', True)
        ),
        '',
    )
    disabled = next((row['id'] for row in rows if not row.get('enabled', True)), '')
    cases = []

    def record(name, ids, status, body, expect_ids):
        plan = ((body.get('prep') or {}).get('route_plan') or {})
        model = plan.get('model') or {}
        cases.append(
            {
                'name': name,
                'request_ids': ids,
                'http': status,
                'ok': bool(body.get('ok')),
                'result_ids': _ids(body),
                'expect_ids': expect_ids,
                'source': plan.get('source'),
                'path': plan.get('path'),
                'model_status': model.get('status'),
                'error': body.get('error', ''),
            }
        )

    status, body = _post(['gongwen', 'writing-task'])
    record('remove-domain', ['gongwen', 'writing-task'], status, body, ['gongwen', 'writing-task'])

    if alt_writing:
        status, body = _post([alt_writing, 'ehs-expert', 'writing-task'])
        record(
            'replace-writing-and-add-domain',
            [alt_writing, 'ehs-expert', 'writing-task'],
            status,
            body,
            [alt_writing, 'ehs-expert', 'writing-task'],
        )

    status, body = _post(INITIAL)
    record('restore', INITIAL, status, body, INITIAL)

    before_bad = (initial.get('route_plan') or {}).get('catalog_snapshot')
    status_unknown, body_unknown = _post(['gongwen', 'ghost-skill', 'writing-task'])
    after_bad = ((_history().get('prep') or {}).get('route_plan') or {}).get('catalog_snapshot')
    negative = {
        'unknown': {'http': status_unknown, 'ok': bool(body_unknown.get('ok')), 'error': body_unknown.get('error', '')},
        'state_unchanged': before_bad == after_bad,
    }
    if disabled:
        status_disabled, body_disabled = _post([disabled, 'writing-task'])
        negative['disabled'] = {
            'skill': disabled,
            'http': status_disabled,
            'ok': bool(body_disabled.get('ok')),
            'error': body_disabled.get('error', ''),
        }

    final = _history().get('prep') or {}
    plan = final.get('route_plan') or {}
    checks = {
        'all_positive_ok': all(
            case['ok'] and case['source'] == 'user' and case['path'] == 'manual'
            and case['model_status'] == 'not_called' and case['result_ids'] == case['expect_ids']
            for case in cases
        ),
        'remove_ok': cases[0]['result_ids'] == ['gongwen', 'writing-task'],
        'replace_add_ok': not alt_writing or cases[1]['result_ids'] == [alt_writing, 'ehs-expert', 'writing-task'],
        'restore_ok': cases[-1]['result_ids'] == INITIAL,
        'unknown_rejected': status_unknown == 400 and not body_unknown.get('ok'),
        'disabled_rejected': (not disabled) or (negative.get('disabled', {}).get('http') == 400),
        'still_awaiting_confirm': final.get('status') == 'awaiting_confirm',
        'still_three_roles': [str(item.get('role')) for item in plan.get('skills', [])]
        == ['writing', 'domain', 'task'],
    }
    result = {
        'ok': True,
        'session_id': SESSION,
        'options_count': len(rows),
        'alt_writing': alt_writing,
        'disabled_candidate': disabled,
        'cases': cases,
        'negative': negative,
        'final_plan_source': plan.get('source'),
        'final_plan_path': plan.get('path'),
        'checks': checks,
    }
    (OUT / 'real-adjust.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(checks, ensure_ascii=False))
    return 0 if all(checks.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
