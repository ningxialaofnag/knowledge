#!/usr/bin/env python3
"""S-486 修复后，在 T2-4 真实会话上继续修改并重算 route_plan。"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
OUT = Path(__file__).resolve().parent / 'real'
SOURCE = json.loads((OUT / 'real-e2e.json').read_text(encoding='utf-8'))
SESSION = SOURCE['session_id']


def _turn(text: str, index: int):
    started = time.monotonic()
    events = []
    raw_lines = []
    with requests.post(
        BASE + '/api/chat/stream',
        json={'session_id': SESSION, 'text': text, 'source': 'web'},
        stream=True,
        timeout=(10, 240),
    ) as response:
        response.raise_for_status()
        for raw in response.iter_lines(decode_unicode=False):
            line = (raw or b'').decode('utf-8', errors='replace')
            raw_lines.append(line)
            if line.startswith('data: '):
                try:
                    events.append(json.loads(line[6:]))
                except json.JSONDecodeError:
                    pass
    (OUT / f'continue-{index}.sse').write_text('\n'.join(raw_lines) + '\n', encoding='utf-8')
    (OUT / f'continue-{index}.events.json').write_text(
        json.dumps(events, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    prep = {}
    for event in reversed(events):
        if event.get('type') == 'writing_prep' and isinstance(event.get('prep'), dict):
            prep = event['prep']
            break
    return events, prep, round(time.monotonic() - started, 2)


def main() -> int:
    turns = []
    prep = {}
    for index in range(1, 3):
        text = '继续修改：把安全环保领域包加回来，其余按推荐' if index == 1 else '是，按推荐'
        events, prep, elapsed = _turn(text, index)
        turns.append(
            {
                'turn': index,
                'text': text,
                'elapsed_s': elapsed,
                'status': prep.get('status'),
                'route_plan_events': sum(1 for e in events if e.get('type') == 'route_plan'),
                'prep': prep,
            }
        )
        print(f"turn {index}: status={prep.get('status')} elapsed={elapsed}s", flush=True)
        if prep.get('status') == 'awaiting_confirm':
            break
    history = requests.get(
        BASE + '/api/chat/history', params={'session_id': SESSION}, timeout=20
    ).json()
    plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else {}
    ids = [str(item.get('id') or '') for item in (plan.get('skills') or []) if isinstance(item, dict)]
    roles = [str(item.get('role') or '') for item in (plan.get('skills') or []) if isinstance(item, dict)]
    result = {
        'ok': True,
        'session_id': SESSION,
        'turns': turns,
        'route_plan': plan,
        'history_route_plan_equal': (history.get('prep') or {}).get('route_plan') == plan,
        'checks': {
            'awaiting_confirm': prep.get('status') == 'awaiting_confirm',
            'three_roles': roles == ['writing', 'domain', 'task'],
            'ids': ids == ['gongwen', 'ehs-expert', 'writing-task'],
            'missing_empty': plan.get('missing') == [],
            'conflicts_empty': plan.get('conflicts') == [],
            'rule_fast_path': plan.get('path') == 'fast_rule',
            'model_not_called': (plan.get('model') or {}).get('status') == 'not_called',
            'history_persisted': (history.get('prep') or {}).get('route_plan') == plan,
        },
    }
    (OUT / 'real-continue.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(result['checks'], ensure_ascii=False), flush=True)
    return 0 if all(result['checks'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
