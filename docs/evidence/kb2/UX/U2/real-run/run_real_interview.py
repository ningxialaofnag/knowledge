import json, time, requests
from pathlib import Path

BASE = 'http://127.0.0.1:8765'
OUT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/docs/evidence/kb2/UX/U2/real-run')
OUT.mkdir(parents=True, exist_ok=True)
TITLE = 'UX/U2 真实访谈：知识中枢企业版对外介绍'
TEXT = ('请帮我写一份知识中枢企业版的对外介绍，给潜在企业客户看，1,200～1,600 字，Word 文档。'
        '只讲四件事：我们帮企业解决什么问题、能带来什么能力和价值、怎么做到、怎么开始；'
        '不要写内部存在的问题，也不要写下一年度打算。')

def post_json(path, payload):
    r = requests.post(BASE + path, json=payload, timeout=(30, 120))
    r.raise_for_status()
    return r.json()

def sse_turn(session_id, text):
    t0 = time.monotonic()
    events = []
    payload = {'session_id': session_id, 'text': text}
    r = requests.post(BASE + '/api/chat/stream', json=payload, stream=True, timeout=(30, 300))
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
    for e in events:
        if e.get('type') == 'writing_prep' and isinstance(e.get('prep'), dict):
            prep = e['prep']
        if e.get('type') == 'route':
            route = str(e.get('kind') or '')
    end = next((e for e in reversed(events) if e.get('type') == 'run_end'), {})
    errors = [e.get('message') for e in events if e.get('type') == 'error']
    return {'text': text, 'chars': len(text), 'prep': prep, 'route': route, 'run_end': end, 'errors': errors}

session = post_json('/api/chat/session', {'kind': 'writing', 'source': 'web', 'title': TITLE})
sid = session['session']['id']
result = {'base': BASE, 'session_id': sid, 'title': TITLE, 'turns': []}

ev1, ms1 = sse_turn(sid, TEXT)
s1 = summarize(ev1)
result['turns'].append({'kind': '初始请求', 'elapsed_ms': ms1, **{k: v for k, v in s1.items() if k != 'text'}, 'text': s1['text']})
print('TURN1', json.dumps({k: v for k, v in s1.items() if k != 'text'}, ensure_ascii=False))
print('TEXT1 len', len(s1['text']))
print(s1['text'])
print('---')

if s1['prep'] and s1['prep'].get('status') != 'awaiting_confirm':
    ev2, ms2 = sse_turn(sid, '是，就按推荐')
    s2 = summarize(ev2)
    result['turns'].append({'kind': '按推荐', 'elapsed_ms': ms2, **{k: v for k, v in s2.items() if k != 'text'}, 'text': s2['text']})
    print('TURN2', json.dumps({k: v for k, v in s2.items() if k != 'text'}, ensure_ascii=False))
    print('TEXT2 len', len(s2['text']))
    print(s2['text'])
    print('---')
    if s2['prep'] and s2['prep'].get('status') == 'awaiting_confirm':
        result['card'] = s2['text']
        result['card_chars'] = len(s2['text'])
else:
    result['card'] = s1['text']
    result['card_chars'] = len(s1['text'])

hist = requests.get(BASE + '/api/chat/history', params={'session_id': sid}, timeout=(30, 120)).json()
result['history_prep'] = hist.get('prep')
result['history_messages'] = [
    {'role': m.get('role'), 'chars': len(str(m.get('content') or ''))} for m in (hist.get('messages') or [])
]
(OUT / 'real-interview.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('SESSION', sid)
print('HISTORY_PREP', json.dumps(result['history_prep'], ensure_ascii=False))
print('HISTORY_MSGS', json.dumps(result['history_messages'], ensure_ascii=False))
print('CARD_CHARS', result.get('card_chars'))
