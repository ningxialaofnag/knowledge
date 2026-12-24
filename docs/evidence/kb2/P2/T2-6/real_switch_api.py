#!/usr/bin/env python3
"""T2-6 真实生产 API：写后先确认；保留已写继续/按新包重写；旧版本与 route_plan 留痕。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
OUT = Path(__file__).resolve().parent / 'real'
DB = Path(__file__).resolve().parents[5] / 'data' / 'product' / 'langbot.db'
KEEP_SID = 'f1bb43e9-42c8-445b-b495-5b17f5048c24'
REWRITE_SID = 'ed26f76c-5660-42a5-b026-bf32aed29e63'
KEEP_SKILLS = ['lunwen', 'writing-task']
REWRITE_SKILLS = ['gongwen', 'ehs-expert', 'writing-task']


def _history(sid: str) -> dict:
    response = requests.get(f'{BASE}/api/chat/history', params={'session_id': sid}, timeout=30)
    response.raise_for_status()
    return response.json()


def _switch(sid: str, skills: list[str]) -> tuple[int, dict]:
    response = requests.post(
        f'{BASE}/api/chat/prep/switch',
        json={'session_id': sid, 'skills': skills},
        timeout=60,
    )
    return response.status_code, response.json()


def _decide(sid: str, action: str) -> tuple[int, dict]:
    response = requests.post(
        f'{BASE}/api/chat/prep/switch/decide',
        json={'session_id': sid, 'action': action},
        timeout=60,
    )
    return response.status_code, response.json()


def _db_state(sid: str) -> dict:
    connection = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    try:
        row = connection.execute(
            'SELECT meta_json FROM product_conversations WHERE uuid = ?', (sid,)
        ).fetchone()
    finally:
        connection.close()
    if not row:
        return {}
    meta = json.loads(row[0] or '{}')
    prep = (meta or {}).get('writing_prep') or {}
    return {
        'status': prep.get('status'),
        'skills': prep.get('skills'),
        'requested_skills': prep.get('requested_skills'),
        'base_draft_len': len(str(prep.get('base_draft') or '')),
        'base_draft_version': prep.get('base_draft_version'),
        'last_body_len': len(str(prep.get('last_body') or '')),
        'case_id': prep.get('case_id'),
        'version_no': prep.get('version_no'),
        'versions_len': len(prep.get('versions') or []),
        'switch_pending': isinstance(prep.get('switch_pending'), dict),
    }


def _summary(history: dict) -> dict:
    prep = history.get('prep') or {}
    versions = prep.get('versions') or []
    old = versions[-1] if versions else {}
    plan = old.get('route_plan') if isinstance(old.get('route_plan'), dict) else {}
    return {
        'status': prep.get('status'),
        'body_written': prep.get('body_written'),
        'requested_skills': prep.get('requested_skills'),
        'route_skills': [
            item.get('id') for item in ((prep.get('route_plan') or {}).get('skills') or [])
            if isinstance(item, dict)
        ],
        'version_no': prep.get('version_no'),
        'versions': len(versions),
        'switch': prep.get('switch'),
        'old_version': {
            'version': old.get('version'),
            'status': old.get('status'),
            'archived_reason': old.get('archived_reason'),
            'route_skills': [
                item.get('id') for item in (plan.get('skills') or []) if isinstance(item, dict)
            ],
            'skills': old.get('skills'),
            'skill_names': old.get('skill_names'),
            'case_id': old.get('case_id'),
            'body_chars': old.get('body_chars'),
            'body_excerpt': old.get('body_excerpt'),
            'outputs': len(old.get('outputs') or []),
        } if old else {},
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'keep': {}, 'rewrite': {}, 'pass': True}

    # 保留已写继续：真实会话已有正文与 route_plan（gongwen/ehs-expert/writing-task）。
    before = _history(KEEP_SID)
    (OUT / 'keep-before.json').write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding='utf-8')
    code, pending = _switch(KEEP_SID, KEEP_SKILLS)
    (OUT / 'keep-pending.json').write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding='utf-8')
    pending_prep = pending.get('prep') or {}
    pending_ok = bool(
        code == 200 and pending.get('ok')
        and pending_prep.get('status') == 'failed'
        and pending_prep.get('body_written') is True
        and (pending_prep.get('switch') or {}).get('status') == 'pending'
        and pending_prep.get('version_no') == 1
        and pending_prep.get('versions') == []
        and [s.get('id') for s in (pending_prep.get('route_plan') or {}).get('skills') or []]
        == ['gongwen', 'ehs-expert', 'writing-task']
    )
    code2, decided = _decide(KEEP_SID, 'keep')
    (OUT / 'keep-after.json').write_text(json.dumps(decided, ensure_ascii=False, indent=2), encoding='utf-8')
    after = _history(KEEP_SID)
    (OUT / 'keep-after-history.json').write_text(
        json.dumps(after, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    keep_summary = _summary(after)
    db_keep = _db_state(KEEP_SID)
    keep_ok = bool(
        code2 == 200 and decided.get('ok')
        and decided.get('start') is True
        and keep_summary['status'] == 'awaiting_confirm'
        and keep_summary['body_written'] is False
        and keep_summary['version_no'] == 2
        and keep_summary['versions'] == 1
        and keep_summary['switch'] is None
        and keep_summary['old_version']['route_skills']
        == ['gongwen', 'ehs-expert', 'writing-task']
        and keep_summary['old_version']['body_chars'] > 0
        and 0 < db_keep['base_draft_len'] <= 200000
        and db_keep['base_draft_version'] == 1
    )
    result['keep'] = {
        'pending_ok': pending_ok,
        'ok': keep_ok,
        'session_id': KEEP_SID,
        'skills': KEEP_SKILLS,
        'after': keep_summary,
        'db_after': db_keep,
    }

    # 按新包重写：真实成功会话已有正文；旧 route_plan 不存在，按要求保留旧版本。
    before2 = _history(REWRITE_SID)
    (OUT / 'rewrite-before.json').write_text(json.dumps(before2, ensure_ascii=False, indent=2), encoding='utf-8')
    code3, pending2 = _switch(REWRITE_SID, REWRITE_SKILLS)
    (OUT / 'rewrite-pending.json').write_text(json.dumps(pending2, ensure_ascii=False, indent=2), encoding='utf-8')
    pending2_prep = pending2.get('prep') or {}
    pending2_ok = bool(
        code3 == 200 and pending2.get('ok')
        and pending2_prep.get('status') == 'completed'
        and pending2_prep.get('body_written') is True
        and (pending2_prep.get('switch') or {}).get('status') == 'pending'
    )
    code4, decided2 = _decide(REWRITE_SID, 'rewrite')
    (OUT / 'rewrite-after.json').write_text(json.dumps(decided2, ensure_ascii=False, indent=2), encoding='utf-8')
    after2 = _history(REWRITE_SID)
    (OUT / 'rewrite-after-history.json').write_text(
        json.dumps(after2, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    rewrite_summary = _summary(after2)
    rewrite_ok = bool(
        code4 == 200 and decided2.get('ok')
        and decided2.get('start') is True
        and rewrite_summary['status'] == 'awaiting_confirm'
        and rewrite_summary['body_written'] is False
        and rewrite_summary['version_no'] == 2
        and rewrite_summary['versions'] == 1
        and rewrite_summary['old_version']['body_chars'] > 0
        and rewrite_summary['old_version']['archived_reason'] == 'switch_rewrite'
    )
    result['rewrite'] = {
        'pending_ok': pending2_ok,
        'ok': rewrite_ok,
        'session_id': REWRITE_SID,
        'skills': REWRITE_SKILLS,
        'after': rewrite_summary,
    }
    result['pass'] = bool(pending_ok and keep_ok and pending2_ok and rewrite_ok)
    (Path(__file__).resolve().parent / 'real-switch.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
