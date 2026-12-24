import json
import sqlite3
import time

import requests
from pathlib import Path

BASE = 'http://127.0.0.1:8765'
OUT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U4/real-run')
OUT.mkdir(parents=True, exist_ok=True)
DB = '/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/langbot.db'
TITLE = 'UX/U4 真实复跑：知识中枢企业版对外介绍快速通道'
TEXT1 = ('请根据我的跟 DSH 的对话，就今天的对话，帮我总结一下咱们这个知识中枢企业版的这个改造的这个总结，'
         '写个这个总结，就是我们这个企业版主要帮企业解决什么问题？达到什么目标？实现哪些功能？'
         '嗯，就是这么一个，你帮我写一下，然后要快，我着急用')
TEXT2 = ('我这个就是要给用户做个介绍，所以你要简单，一两千字。我发给用户看一下。'
         '不要写存在的问题和下一年度打算，只讲产品能干啥、能为企业带来啥、怎么做到的、怎么开始。')


def post_json(path, payload):
    r = requests.post(BASE + path, json=payload, timeout=(30, 120))
    r.raise_for_status()
    return r.json()


def sse_turn(session_id, text, *, prep_action='', timeout=420):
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
    role_events = []
    for e in events:
        if e.get('type') == 'writing_prep' and isinstance(e.get('prep'), dict):
            prep = e['prep']
        if e.get('type') == 'route':
            route = str(e.get('kind') or '')
        if e.get('type') == 'file':
            files.append({k: e.get(k) for k in ('path', 'name', 'kind', 'artifact_id')})
        if e.get('type') == 'role_progress':
            role_events.append(
                {
                    'role': e.get('role'),
                    'label': e.get('label'),
                    'state': e.get('state'),
                    'round': e.get('round'),
                    'elapsed_ms': e.get('elapsed_ms'),
                    'ts': e.get('ts'),
                }
            )
    end = next((e for e in reversed(events) if e.get('type') == 'run_end'), {})
    errors = [e.get('message') for e in events if e.get('type') == 'error']
    return {
        'text': text,
        'chars': len(text),
        'prep': prep,
        'route': route,
        'files': files,
        'role_events': role_events,
        'run_end': end,
        'errors': errors,
    }


def read_state(session_id):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    row = con.execute('select meta_json from product_conversations where uuid=?', (session_id,)).fetchone()
    con.close()
    if row is None:
        return {}
    return json.loads(row['meta_json'] or '{}')


session = post_json('/api/chat/session', {'kind': 'writing', 'source': 'web', 'title': TITLE})
sid = session['session']['id']
result = {'base': BASE, 'session_id': sid, 'title': TITLE, 'turns': []}
print('SESSION', sid)

for idx, (kind, text) in enumerate(
    [('初始请求（总结）', TEXT1), ('改口（给用户做个介绍）', TEXT2)], 1
):
    ev, ms = sse_turn(sid, text)
    s = summarize(ev)
    result['turns'].append({'kind': kind, 'elapsed_ms': ms, **s})
    print(f'TURN{idx}', kind, json.dumps({k: v for k, v in s.items() if k not in ('text', 'files')}, ensure_ascii=False))
    print('TEXT', len(s['text']), s['text'][:1000])
    if s['prep'] and s['prep'].get('status') == 'awaiting_confirm':
        result['card'] = s['text']
        result['card_chars'] = len(s['text'])
        break

if not result.get('card'):
    ev, ms = sse_turn(sid, '是，就按推荐')
    s = summarize(ev)
    result['turns'].append({'kind': '按推荐', 'elapsed_ms': ms, **s})
    print('TURN3 按推荐', json.dumps({k: v for k, v in s.items() if k not in ('text', 'files')}, ensure_ascii=False))
    print('TEXT', len(s['text']), s['text'][:1000])
    if s['prep'] and s['prep'].get('status') == 'awaiting_confirm':
        result['card'] = s['text']
        result['card_chars'] = len(s['text'])

if not result.get('card'):
    raise SystemExit('未进入 awaiting_confirm')

state_before = read_state(sid).get('writing_prep') or {}
result['state_before'] = {
    'profile_id': state_before.get('profile_id'),
    'profile_name': state_before.get('profile_name'),
    'profile_sections': (state_before.get('profile') or {}).get('sections'),
    'brief': state_before.get('brief'),
    'plan_sections': [s.get('title') for s in ((state_before.get('plan') or {}).get('sections') or []) if isinstance(s, dict)],
    'answer_rounds': state_before.get('answer_rounds'),
    'status': state_before.get('status'),
}

ev, ms = sse_turn(sid, '确认并开始写作', prep_action='confirm', timeout=480)
s = summarize(ev)
result['confirm'] = {'elapsed_ms': ms, **s}
print('CONFIRM', json.dumps({k: v for k, v in s.items() if k not in ('text', 'files')}, ensure_ascii=False))
print('CONFIRM TEXT', s['text'])
print('FILES', json.dumps(s['files'], ensure_ascii=False))

meta_after = read_state(sid)
pipeline = meta_after.get('writing_pipeline') or {}
prep_after = meta_after.get('writing_prep') or {}
result['pipeline'] = {
    'status': pipeline.get('status'),
    'fast': pipeline.get('fast'),
    'round': pipeline.get('round'),
    'roles': [
        {k: r.get(k) for k in ('id', 'role', 'label', 'state', 'round', 'elapsed_ms')}
        for r in (pipeline.get('roles') or [])
        if isinstance(r, dict)
    ],
    'outputs': pipeline.get('outputs') or [],
    'case_id': pipeline.get('case_id') or '',
}
result['state_after'] = {
    'profile_id': prep_after.get('profile_id'),
    'profile_name': prep_after.get('profile_name'),
    'status': prep_after.get('status'),
    'error': prep_after.get('error'),
    'timings': prep_after.get('timings'),
}
(OUT / 'real-run.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('DONE', json.dumps({'session_id': sid, 'profile': prep_after.get('profile_id'), 'status': prep_after.get('status'), 'pipeline_status': pipeline.get('status'), 'fast': pipeline.get('fast'), 'confirm_ms': ms}, ensure_ascii=False))
