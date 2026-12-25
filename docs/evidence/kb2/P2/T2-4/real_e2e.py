#!/usr/bin/env python3
"""T2-4 真实生产链路：写前访谈后生成 route_plan 并落库（不确认、不写正文）。"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
OUT = Path(__file__).resolve().parent / 'real'
MAX_TURNS = 3


def _sse_turn(session_id: str, text: str, turn: int) -> tuple[list[dict], float]:
    started = time.monotonic()
    events: list[dict] = []
    raw_lines: list[str] = []
    with requests.post(
        BASE + '/api/chat/stream',
        json={'session_id': session_id, 'text': text, 'source': 'web'},
        stream=True,
        timeout=(10, 240),
    ) as response:
        response.raise_for_status()
        for raw in response.iter_lines(decode_unicode=False):
            if raw is None:
                continue
            line = raw.decode('utf-8', errors='replace')
            raw_lines.append(line)
            if not line.startswith('data: '):
                continue
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                continue
    elapsed = round(time.monotonic() - started, 2)
    (OUT / f'turn-{turn}.sse').write_text('\n'.join(raw_lines) + '\n', encoding='utf-8')
    (OUT / f'turn-{turn}.events.json').write_text(
        json.dumps(events, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    return events, elapsed


def _prep_from(events: list[dict]) -> dict:
    for event in reversed(events):
        if event.get('type') == 'writing_prep' and isinstance(event.get('prep'), dict):
            return event['prep']
    return {}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    session_response = requests.post(
        BASE + '/api/chat/session',
        json={'kind': 'writing', 'source': 'web', 'title': 'T2-4 真实确认卡'},
        timeout=20,
    )
    session_response.raise_for_status()
    session = session_response.json()['session']
    session_id = session['id']
    print('session_id', session_id, flush=True)

    turns: list[dict] = []
    final_prep: dict = {}
    for index in range(1, MAX_TURNS + 1):
        text = '写一份冬季安全生产培训通知，发给各下属单位' if index == 1 else '是，按推荐'
        events, elapsed = _sse_turn(session_id, text, index)
        prep = _prep_from(events)
        assistant = ''
        for event in reversed(events):
            if event.get('type') == 'text' and event.get('text'):
                assistant = str(event.get('text'))
                break
        turns.append(
            {
                'turn': index,
                'text': text,
                'elapsed_s': elapsed,
                'status': prep.get('status'),
                'route_plan_events': sum(1 for event in events if event.get('type') == 'route_plan'),
                'event_types': [event.get('type') for event in events],
                'assistant': assistant[:2000],
                'prep': prep,
            }
        )
        final_prep = prep
        print(
            f'turn {index}: status={prep.get("status")} elapsed={elapsed}s '
            f'route_events={turns[-1]["route_plan_events"]}',
            flush=True,
        )
        if prep.get('status') == 'awaiting_confirm':
            break

    history = requests.get(
        BASE + '/api/chat/history', params={'session_id': session_id}, timeout=20
    )
    history.raise_for_status()
    history_data = history.json()
    plan = final_prep.get('route_plan') if isinstance(final_prep.get('route_plan'), dict) else {}
    final_events = turns[-1]['event_types'] if turns else []
    summary = {
        'ok': True,
        'session_id': session_id,
        'session_title': session.get('title') or '',
        'turns': turns,
        'route_plan': plan,
        'route_plan_event_present': 'route_plan' in final_events,
        'route_plan_events_final_turn': turns[-1]['route_plan_events'] if turns else 0,
        'history_status': ((history_data.get('prep') or {}).get('status') or ''),
        'history_route_plan_equal': ((history_data.get('prep') or {}).get('route_plan') == plan),
        'history_skills': (history_data.get('prep') or {}).get('skills') or [],
        'awaiting_confirm': final_prep.get('status') == 'awaiting_confirm',
        'checks': {
            'awaiting_confirm': final_prep.get('status') == 'awaiting_confirm',
            'has_route_plan': bool(plan and plan.get('skills')),
            'route_plan_persisted': plan == history_data.get('prep', {}).get('route_plan'),
            'route_plan_event_emitted': turns[-1]['route_plan_events'] == 1 if turns else False,
            'route_plan_has_explanations': bool(plan.get('skills')) and all(
                item.get('reason') and item.get('confidence') is not None
                for item in (plan.get('skills') or [])
                if isinstance(item, dict)
            ),
        },
    }
    (OUT / 'real-e2e.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(summary['checks'], ensure_ascii=False), flush=True)
    return 0 if all(summary['checks'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
