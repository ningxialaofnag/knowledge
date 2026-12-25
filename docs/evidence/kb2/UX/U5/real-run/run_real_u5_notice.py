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
TITLE = 'UX/U5 正式公文回归：冬季安全生产培训通知'
NOTICE_TEXT = (
    '写一份关于2026年冬季安全生产培训的通知，依据所给材料，不要编造。'
    '正文第一行写标题「关于开展2026年冬季安全生产培训的通知」，第二行写主送机关「各生产单位：」，'
    '文末写落款「安全环保部」、成文日期「2026年12月19日」；'
    '通知缘由、有关事项、工作要求、联系方式四节齐全。'
    '有关事项按「培训时间地点、参训人员、名单报送、培训后隐患排查、培训内容」五个主题逐条写，'
    '每条只写一个主题，不要合并或拆分；参训人员一条只写「各生产单位安全员、班组长」；'
    '通知缘由写「根据年度培训计划和《2026年冬季安全生产培训安排》（安全环保部会议材料）」，不要编造文号。'
    '工作要求直接写明报送对象（安全环保部）、两个时限（2026年12月20日前、2026年12月29日前）和'
    '报送方式（报名邮箱safe@example.com），不要只写「按上述」或回指条款。'
)
NOTICE_MATERIAL = (
    '为做好2026年冬季安全生产工作，依据《2026年冬季安全生产培训安排》（安全环保部会议材料）'
    '和年度培训计划，举办本次冬季安全生产培训。\n'
    '主送：各生产单位。发文单位：安全环保部。成文日期：2026年12月19日。\n'
    '有关事项：'
    '一、培训时间地点：2026年12月22日（星期二）上午9:00，办公楼三楼会议室；'
    '责任单位：安全环保部；责任人：李主任。'
    '二、参训人员：各生产单位安全员、班组长；责任单位：各生产单位；责任人：各单位安全员。'
    '三、名单报送：各生产单位于2026年12月20日前，将参训人员名单发送至报名邮箱'
    'safe@example.com；责任单位：各生产单位；责任人：各单位安全员；时间：2026年12月20日前。'
    '四、培训后隐患排查：培训结束后一周内（即2026年12月29日前），各单位组织一次现场隐患排查，'
    '并将整改台账发送至报名邮箱safe@example.com；责任单位：各生产单位；责任人：各单位安全员；'
    '时间：2026年12月29日前。'
    '五、培训内容：冬季防火、用电安全、有限空间作业和高处作业风险辨识；'
    '责任单位：安全环保部；责任人：李主任。\n'
    '工作要求：一、参训人员名单和整改台账按上述时间报送至安全环保部，'
    '报送方式为报名邮箱safe@example.com。二、培训期间遵守会场纪律。'
    '联系方式：联系人：张工；联系电话：020-12345678；报名邮箱：safe@example.com。'
)


def post_json(path, payload, timeout=120):
    r = requests.post(BASE + path, json=payload, timeout=(30, timeout))
    r.raise_for_status()
    return r.json()


def sse_turn(session_id, text, *, prep_action='', timeout=900):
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
    prep_seq = []
    files = []
    for e in events:
        if e.get('type') == 'writing_prep' and isinstance(e.get('prep'), dict):
            prep = e['prep']
        if e.get('type') == 'prep_state' and isinstance(e.get('prep'), dict):
            prep_seq.append({'status': e['prep'].get('status'),
                             'round': e['prep'].get('round'),
                             'plan_ready': e['prep'].get('plan_ready')})
        if e.get('type') == 'file':
            files.append({k: e.get(k) for k in ('path', 'name', 'kind', 'artifact_id')})
    end = next((e for e in reversed(events) if e.get('type') == 'run_end'), {})
    return {
        'text': text,
        'chars': len(text),
        'prep': prep,
        'prep_events': prep_seq,
        'files': files,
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

mat = post_json('/api/agent/materials/text', {'sid': sid, 'text': NOTICE_MATERIAL,
                                              'name': '2026年冬季安全生产培训安排.md'})
print('MATERIAL', mat.get('ok'), (mat.get('total') or {}) if isinstance(mat.get('total'), dict) else len(mat.get('items') or []))

events, ms = sse_turn(sid, NOTICE_TEXT)
s = summarize(events)
result['turns'].append({'kind': '初始通知请求', 'elapsed_ms': ms, **s})
print('TURN 初始通知请求', 'ms=', ms, 'prep=', (s['prep'] or {}).get('status'), 'chars=', s['chars'])

for i in range(1, 4):
    status = ((result['turns'][-1].get('prep') or {}).get('status') or '')
    if status == 'awaiting_confirm':
        break
    if status != 'interviewing':
        break
    events, ms = sse_turn(sid, '是，就按推荐')
    s = summarize(events)
    result['turns'].append({'kind': f'按推荐 {i}', 'elapsed_ms': ms, **s})
    print('TURN 按推荐', i, 'ms=', ms, 'prep=', (s['prep'] or {}).get('status'), 'chars=', s['chars'])

card_turn = next((t for t in result['turns']
                  if (t.get('prep') or {}).get('status') == 'awaiting_confirm'), None)
if not card_turn:
    raise SystemExit('未进入 awaiting_confirm')
result['card'] = card_turn['text']
result['card_chars'] = len(result['card'])
meta_before = read_meta(sid)
prep_before = meta_before.get('writing_prep') or {}
result['state_before'] = {
    'profile_id': prep_before.get('profile_id'),
    'profile_name': prep_before.get('profile_name'),
    'profile_sections': (prep_before.get('profile') or {}).get('sections'),
    'plan_sections': [s.get('title') for s in ((prep_before.get('plan') or {}).get('sections') or [])
                       if isinstance(s, dict)],
    'answer_rounds': prep_before.get('answer_rounds'),
    'brief': prep_before.get('brief'),
}

events, ms = sse_turn(sid, '确认并开始写作', prep_action='confirm', timeout=1200)
s = summarize(events)
result['confirm'] = {'elapsed_ms': ms, **s}
print('CONFIRM', 'ms=', ms, 'run_end=', s['run_end'].get('elapsed_ms'),
      'status=', s['run_end'].get('status'))
print('CONFIRM TEXT', s['text'][:500])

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
result['final_reply'] = next((str(r['content'] or '') for r in reversed(rows_all)
                              if r['role'] == 'assistant'), '')

case_id = pipeline.get('case_id') or ''
if case_id:
    case_path = Path(f'/vol2/@appdata/trim.knowledgehub/rag-stack/data/product/writing/cases/{case_id}.json')
    if case_path.exists():
        shutil.copy2(case_path, OUT / f'notice-case-{case_id[:8]}.json')
        case = json.loads(case_path.read_text(encoding='utf-8'))
        record = case.get('pack_record') or {}
        result['case'] = {
            'case_id': case_id,
            'status': case.get('status'),
            'profile_id': case.get('profile_id'),
            'round': case.get('round'),
            'spec': case.get('spec'),
            'pack_record': {
                'doc_style': record.get('doc_style'),
                'title': record.get('title'),
                'doc_recipient': record.get('doc_recipient'),
                'doc_author': record.get('doc_author'),
                'doc_date': record.get('doc_date'),
                'format_audit': record.get('format_audit'),
            },
            'outputs': record.get('outputs'),
            'finals': case.get('finals'),
            'gates': case.get('gates'),
        }
        docx_path = (record.get('outputs') or {}).get('docx')
        if docx_path and Path(docx_path).exists():
            shutil.copy2(docx_path, OUT / '冬季安全生产培训通知_定稿.docx')

(OUT / 'formal-run.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('DONE', json.dumps({
    'session_id': sid,
    'profile': prep_after.get('profile_id'),
    'pipeline_status': pipeline.get('status'),
    'fast': pipeline.get('fast'),
    'confirm_ms': ms,
    'roles': {r['id']: r['state'] for r in result['pipeline']['roles']},
    'doc_style': (result.get('case') or {}).get('pack_record', {}).get('doc_style'),
}, ensure_ascii=False))
