#!/usr/bin/env python3
"""T2-5 真实生产 API：手动 skills 优先、旧会话继续、非法包明确 400；不确认成稿。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
SID = 'f1bb43e9-42c8-445b-b495-5b17f5048c24'
OUT = Path(__file__).resolve().parent / 'real'
SKILLS = ['lunwen', 'writing-task']
TEXTS = [
    '按手动选择继续：用论文与研究报告体例，任务选写作；其余都按推荐，直接整理方案。',
    '是，都按推荐，直接整理方案。',
]


def _sse(body):
    events = []
    for line in body.iter_lines(decode_unicode=True):
        if not line or not line.startswith('data:'):
            continue
        try:
            events.append(json.loads(line[5:].strip()))
        except Exception:
            events.append({'type': 'unparsed', 'raw': line[:200]})
    return events


def _history():
    r = requests.get(f'{BASE}/api/chat/history', params={'session_id': SID}, timeout=30)
    r.raise_for_status()
    return r.json()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {
        'session_id': SID,
        'manual_skills': SKILLS,
        'invalid_checks': {},
        'options': {},
        'turns': [],
    }

    options = requests.get(f'{BASE}/api/chat/prep/route/options', timeout=30)
    odata = options.json()
    rows = odata.get('options') or []
    result['options'] = {
        'status': options.status_code,
        'ok': bool(odata.get('ok')),
        'count': len(rows),
        'roles': sorted({str(row.get('role') or '') for row in rows}),
        'has_gongwen': any(row.get('id') == 'gongwen' for row in rows),
        'has_interview_excluded': not any(row.get('id') in ('grilling', 'jiancha') for row in rows),
        'sample': rows[:2],
    }

    for payload, label in (
        ({'text': '写一份通知', 'skills': ['ghost-skill']}, 'missing'),
        ({'text': '写一份通知', 'skills': 'gongwen'}, 'wrong_type'),
    ):
        r = requests.post(f'{BASE}/api/chat/stream', json=payload, timeout=30)
        try:
            body = r.json()
        except Exception:
            body = {'raw': r.text[:300]}
        result['invalid_checks'][label] = {
            'status': r.status_code,
            'ok': bool(body.get('ok')),
            'error': str(body.get('error') or ''),
        }

    before = _history()
    result['before'] = {
        'status': (before.get('prep') or {}).get('status'),
        'requested_skills': (before.get('prep') or {}).get('requested_skills'),
        'route_skills': [item.get('id') for item in ((before.get('prep') or {}).get('route_plan') or {}).get('skills') or []],
    }

    final = None
    for index, text in enumerate(TEXTS, start=1):
        payload = {
            'session_id': SID,
            'text': text,
            'skills': list(SKILLS),
            'skill': '',
        }
        response = requests.post(
            f'{BASE}/api/chat/stream', json=payload, stream=True, timeout=(15, 300)
        )
        events = _sse(response) if response.status_code == 200 else []
        (OUT / f'turn-{index}.sse.json').write_text(
            json.dumps(events, ensure_ascii=False, indent=2), encoding='utf-8'
        )
        history = _history()
        prep = history.get('prep') or {}
        final = history
        result['turns'].append(
            {
                'turn': index,
                'http_status': response.status_code,
                'event_types': [event.get('type') for event in events],
                'route_plan_events': sum(1 for event in events if event.get('type') == 'route_plan'),
                'error_events': [
                    {'message': event.get('message'), 'code': event.get('code')}
                    for event in events if event.get('type') == 'error'
                ],
                'status': prep.get('status'),
                'requested_skills': prep.get('requested_skills'),
                'route_skills': [
                    item.get('id') for item in ((prep.get('route_plan') or {}).get('skills') or [])
                ],
            }
        )
        if prep.get('status') == 'awaiting_confirm':
            break

    after = final or _history()
    prep = after.get('prep') or {}
    plan = prep.get('route_plan') or {}
    skills = plan.get('skills') or []
    by_role = {str(item.get('role') or ''): item for item in skills}
    result['after'] = {
        'status': prep.get('status'),
        'requested_skills': prep.get('requested_skills'),
        'effective_skills': [item.get('id') for item in skills],
        'roles': {role: item.get('id') for role, item in by_role.items()},
        'sources': {role: item.get('source') for role, item in by_role.items()},
        'path': plan.get('path'),
        'source': plan.get('source'),
        'route_version': plan.get('route_version'),
        'model_status': (plan.get('model') or {}).get('status'),
        'model_reason': (plan.get('model') or {}).get('reason'),
        'route_ms': plan.get('route_ms'),
        'frozen': bool(plan.get('frozen')),
        'messages': len(after.get('messages') or []),
    }
    result['pass'] = bool(
        result['options']['status'] == 200
        and result['options']['ok']
        and result['options']['count'] >= 20
        and result['options']['has_gongwen']
        and result['options']['has_interview_excluded']
        and result['invalid_checks'].get('missing', {}).get('status') == 400
        and result['invalid_checks'].get('missing', {}).get('ok') is False
        and 'ghost-skill' in result['invalid_checks'].get('missing', {}).get('error', '')
        and result['invalid_checks'].get('wrong_type', {}).get('status') == 400
        and result['after']['status'] == 'awaiting_confirm'
        and result['after']['requested_skills'] == SKILLS
        and result['after']['roles'].get('writing') == 'lunwen'
        and result['after']['roles'].get('task') == 'writing-task'
        and result['after']['frozen'] is False
    )
    (Path(__file__).resolve().parent / 'real-manual.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
