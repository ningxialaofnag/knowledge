from __future__ import annotations

import json
import shutil
import sqlite3
import time
from pathlib import Path

import requests

BASE = 'http://127.0.0.1:8765'
OUT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U5/real-run')
OUT.mkdir(parents=True, exist_ok=True)
DB = '/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/langbot.db'
TITLE = 'UX/U5 真实复跑：知识中枢企业版对外介绍'
TEXT1 = ('请根据我的跟 DSH 的对话，就今天的对话，帮我总结一下咱们这个知识中枢企业版的这个改造的这个总结，'
         '写个这个总结，就是我们这个企业版主要帮企业解决什么问题？达到什么目标？实现哪些功能？'
         '嗯，就是这么一个，你帮我写一下，然后要快，我着急用')
TEXT2 = ('我这个就是要给用户做个介绍，所以你要简单，一两千字。我发给用户看一下。'
         '不要写存在的问题和下一年度打算，只讲产品能干啥、能为企业带来啥、怎么做到的、怎么开始。')


def post_json(path, payload, timeout=120):
    r = requests.post(BASE + path, json=payload, timeout=(30, timeout))
    r.raise_for_status()
    return r.json()


def sse_turn(session_id, text, *, prep_action='', timeout=480):
    t0 = time.monotonic()
    events = []
    payload = {'session_id': session_id, 'text': text, 'prep_action': prep_action}
    r = requests.post(BASE + '/api/chat/stream', json=payload, stream=True, timeout=(30, timeout))
    r.raise_for_status()
    try:
        for raw in r.iter_lines(chunk_size=1, decode_unicode=True):
            if not raw:
                continue
            line = raw if isinstance(raw, str) else raw.decode('utf-8', 'replace')
            if not line.startswith('data:'):
                continue
            try:
                ev = json.loads(line[5:].strip())
            except Exception:
                continue
            if isinstance(ev, dict):
                ev['_client_elapsed_ms'] = int((time.monotonic() - t0) * 1000)
                events.append(ev)
                if ev.get('type') == 'run_end':
                    break
    finally:
        r.close()
    return events, int((time.monotonic() - t0) * 1000)


def summarize(events):
    text = ''.join(str(e.get('text') or '') for e in events if e.get('type') == 'text')
    prep = None
    route = ''
    files = []
    roles = []
    for e in events:
        if e.get('type') == 'writing_prep' and isinstance(e.get('prep'), dict):
            prep = e['prep']
        if e.get('type') == 'route':
            route = str(e.get('kind') or '')
        if e.get('type') == 'file':
            files.append({k: e.get(k) for k in ('path', 'name', 'kind', 'artifact_id')})
        if e.get('type') == 'role_progress':
            roles.append({k: e.get(k) for k in ('role', 'label', 'state', 'round', 'elapsed_ms')})
    end = next((e for e in reversed(events) if e.get('type') == 'run_end'), {})
    return {
        'text': text,
        'chars': len(text),
        'prep': prep,
        'route': route,
        'files': files,
        'role_events': roles,
        'run_end': end,
        'errors': [e.get('message') for e in events if e.get('type') == 'error'],
    }


def read_meta(session_id):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    row = con.execute('select meta_json from product_conversations where uuid=?', (session_id,)).fetchone()
    con.close()
    return json.loads((row['meta_json'] if row else '{}') or '{}')


def transcript_rows(session_id):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        'select id,role,content,created_at,seq from transcript where conversation_id=? order by id',
        (session_id,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


session = post_json('/api/chat/session', {'kind': 'writing', 'source': 'web', 'title': TITLE})
sid = session['session']['id']
result = {'base': BASE, 'session_id': sid, 'title': TITLE, 'turns': []}
print('SESSION', sid)

for kind, text in [('初始请求（总结）', TEXT1), ('改口（给用户做个介绍）', TEXT2)]:
    events, ms = sse_turn(sid, text)
    s = summarize(events)
    result['turns'].append({'kind': kind, 'elapsed_ms': ms, **s})
    print('TURN', kind, 'ms=', ms, 'prep=', (s['prep'] or {}).get('status'), 'chars=', s['chars'])
    if s['prep'] and s['prep'].get('status') == 'awaiting_confirm':
        break

if not any((t.get('prep') or {}).get('status') == 'awaiting_confirm' for t in result['turns']):
    events, ms = sse_turn(sid, '是，就按推荐')
    s = summarize(events)
    result['turns'].append({'kind': '按推荐', 'elapsed_ms': ms, **s})
    print('TURN 按推荐', 'ms=', ms, 'prep=', (s['prep'] or {}).get('status'), 'chars=', s['chars'])

card_prep = next((t['prep'] for t in result['turns']
                  if (t.get('prep') or {}).get('status') == 'awaiting_confirm'), None)
if not card_prep:
    raise SystemExit('未进入 awaiting_confirm')
result['card'] = next(t['text'] for t in result['turns']
                      if (t.get('prep') or {}).get('status') == 'awaiting_confirm')
result['card_chars'] = len(result['card'])
meta_before = read_meta(sid)
prep_before = meta_before.get('writing_prep') or {}
result['state_before'] = {
    'profile_id': prep_before.get('profile_id'),
    'profile_name': prep_before.get('profile_name'),
    'profile_sections': (prep_before.get('profile') or {}).get('sections'),
    'brief': prep_before.get('brief'),
    'plan_sections': [s.get('title') for s in ((prep_before.get('plan') or {}).get('sections') or [])
                       if isinstance(s, dict)],
    'answer_rounds': prep_before.get('answer_rounds'),
    'status': prep_before.get('status'),
}

rows = transcript_rows(sid)
result['transcript'] = rows
confirm_at = None
confirm_idx = None
for i, row in enumerate(rows):
    if row['role'] == 'user' and str(row['content'] or '').strip() == '确认并开始写作':
        confirm_at = row['created_at']
        confirm_idx = i
        break
before = rows if confirm_idx is None else rows[:confirm_idx]
users = [r for r in before if r['role'] == 'user']
assistants = [r for r in before if r['role'] == 'assistant']
result['conversation_metrics'] = {
    'user_messages_before_confirm': len(users),
    'user_chars_before_confirm': sum(len(str(r['content'] or '')) for r in users),
    'assistant_messages_before_confirm': len(assistants),
    'assistant_chars_before_confirm': sum(len(str(r['content'] or '')) for r in assistants),
    'assistant_max_chars': max([len(str(r['content'] or '')) for r in assistants] or [0]),
    'assistant_chars': [len(str(r['content'] or '')) for r in assistants],
    'confirm_at': confirm_at,
}

events, ms = sse_turn(sid, '确认并开始写作', prep_action='confirm', timeout=600)
s = summarize(events)
result['confirm'] = {'elapsed_ms': ms, **s}
print('CONFIRM', 'ms=', ms, 'run_end=', s['run_end'].get('elapsed_ms'),
      'status=', s['run_end'].get('status'))
print('CONFIRM TEXT', s['text'])

meta_after = read_meta(sid)
pipeline = meta_after.get('writing_pipeline') or {}
prep_after = meta_after.get('writing_prep') or {}
result['pipeline'] = {
    'status': pipeline.get('status'),
    'fast': pipeline.get('fast'),
    'round': pipeline.get('round'),
    'case_id': pipeline.get('case_id'),
    'roles': [{k: r.get(k) for k in ('id', 'role', 'label', 'state', 'round', 'elapsed_ms')}
              for r in (pipeline.get('roles') or []) if isinstance(r, dict)],
    'outputs': pipeline.get('outputs') or [],
}
result['state_after'] = {
    'profile_id': prep_after.get('profile_id'),
    'profile_name': prep_after.get('profile_name'),
    'status': prep_after.get('status'),
    'error': prep_after.get('error'),
}

rows_all = transcript_rows(sid)
result['transcript_all'] = rows_all
final_reply = next((str(r['content'] or '') for r in reversed(rows_all) if r['role'] == 'assistant'), '')
result['final_reply'] = final_reply

case_id = pipeline.get('case_id') or ''
if case_id:
    case_path = Path(f'/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/writing/cases/{case_id}.json')
    if case_path.exists():
        shutil.copy2(case_path, OUT / f'passed-case-{case_id[:8]}.json')
        case = json.loads(case_path.read_text(encoding='utf-8'))
        result['case'] = {
            'case_id': case_id,
            'status': case.get('status'),
            'profile_id': case.get('profile_id'),
            'round': case.get('round'),
            'pack_record': {
                'doc_style': (case.get('pack_record') or {}).get('doc_style'),
                'title': (case.get('pack_record') or {}).get('title'),
                'format_audit': (case.get('pack_record') or {}).get('format_audit'),
            },
            'outputs': (case.get('pack_record') or {}).get('outputs'),
            'finals': case.get('finals'),
            'gates': case.get('gates'),
        }
        docx_path = ((case.get('pack_record') or {}).get('outputs') or {}).get('docx')
        if docx_path and Path(docx_path).exists():
            shutil.copy2(docx_path, OUT / '知识中枢企业版_定稿.docx')

(OUT / 'real-run.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('DONE', json.dumps({
    'session_id': sid,
    'profile': prep_after.get('profile_id'),
    'pipeline_status': pipeline.get('status'),
    'fast': pipeline.get('fast'),
    'confirm_ms': ms,
    'assistant_chars': result['conversation_metrics']['assistant_chars'],
    'user_before_confirm': result['conversation_metrics']['user_messages_before_confirm'],
    'final_reply': final_reply,
}, ensure_ascii=False))
