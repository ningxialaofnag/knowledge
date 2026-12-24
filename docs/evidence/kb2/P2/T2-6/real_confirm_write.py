#!/usr/bin/env python3
"""T2-6 真实确认：在测试会话上确认已切好的方案并等待成稿，不新建会话。"""

from __future__ import annotations

import json
import time
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
SID = 'f1bb43e9-42c8-445b-b495-5b17f5048c24'
OUT = Path(__file__).resolve().parent / 'real'


def _sse(response):
    events = []
    for line in response.iter_lines(decode_unicode=True):
        if not line or not line.startswith('data:'):
            continue
        try:
            events.append(json.loads(line[5:].strip()))
        except Exception:
            events.append({'type': 'unparsed', 'raw': line[:200]})
    return events


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    before = requests.get(f'{BASE}/api/chat/history', params={'session_id': SID}, timeout=30).json()
    (OUT / 'confirm-before.json').write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
    prep = before.get('prep') or {}
    print('before', prep.get('status'), prep.get('skills'), prep.get('body_written'))

    started = time.monotonic()
    response = requests.post(
        f'{BASE}/api/chat/stream',
        json={'session_id': SID, 'text': '确认并开始写作', 'prep_action': 'confirm'},
        stream=True,
        timeout=(15, 420),
    )
    events = _sse(response) if response.status_code == 200 else []
    elapsed = int((time.monotonic() - started) * 1000)
    (OUT / 'confirm.sse.json').write_text(
        json.dumps(events, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    after = requests.get(f'{BASE}/api/chat/history', params={'session_id': SID}, timeout=30).json()
    (OUT / 'confirm-after.json').write_text(json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8')
    prep_after = after.get('prep') or {}
    result = {
        'session_id': SID,
        'http_status': response.status_code,
        'elapsed_ms': elapsed,
        'event_types': [event.get('type') for event in events],
        'run_end': events[-1] if events else {},
        'final_prep': {
            'status': prep_after.get('status'),
            'body_written': prep_after.get('body_written'),
            'route_version': prep_after.get('route_version'),
            'skills': prep_after.get('skills'),
            'version_no': prep_after.get('version_no'),
            'versions': len(prep_after.get('versions') or []),
            'switch': prep_after.get('switch'),
        },
        'messages': len(after.get('messages') or []),
        'outputs': len(after.get('outputs') or []),
    }
    (Path(__file__).resolve().parent / 'real-confirm.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if response.status_code == 200 and events and events[-1].get('type') == 'run_end' else 1


if __name__ == '__main__':
    raise SystemExit(main())
