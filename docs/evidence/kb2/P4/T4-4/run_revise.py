#!/usr/bin/env python3
"""T4-4 质量抽查：直接贴稿修改复验（S-503）。

用法：
  python3 run_case.py revise          # 新会话：贴原稿+修改要求，A1 轻量确认 → A2 修改方案 → A4/A5/A6/A7/A8
  python3 run_case.py review          # T4-1 安全环保通知会话：写后换审校任务包（keep），只出意见
  python3 run_case.py review_revise   # 接上：审校完成后换修改任务包（keep），审校意见进入修订并复签
  python3 run_case.py polish          # T4-1 技术规范会话：写后换润色任务包（keep），只改表达
不新增服务/端口；只读写隔离 dev（18765）数据。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import time
from collections import Counter
from pathlib import Path

import requests

BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
HERE = Path(__file__).resolve().parent
RUNS = HERE / 'runs'
PRODUCT_ROOT = Path(os.environ.get('KB_PRODUCT_ROOT', '/vol2/@appdata/trim.knowledgehub/rag-stack/kb-next-dev/kb-root/data/product'))
MATERIALS = HERE.parent / 'T4-2' / 'materials'

SESSIONS = {
    'review': '20321c53-84bb-4a6a-b72c-4ed5dbfd8b65',
    'review_revise': '20321c53-84bb-4a6a-b72c-4ed5dbfd8b65',
    'polish': '20321c53-84bb-4a6a-b72c-4ed5dbfd8b65',
}
SWITCH_SKILLS = {
    'review': ['lunwen', 'computer-expert', 'review-task'],
    'review_revise': ['lunwen', 'computer-expert', 'revise-task'],
    'polish': ['lunwen', 'computer-expert', 'polish-task'],
}
RETRY_SKILLS = {
    'polish': ['lunwen', 'polish-task'],
    'review': ['lunwen', 'review-task'],
    'review_revise': ['lunwen', 'revise-task'],
}
CONFIRM_TEXT = {
    'review': '保留已写继续，确认并开始审校',
    'review_revise': '保留已写继续，确认并开始修改',
    'polish': '保留已写继续，确认并开始润色',
}
REVISE_TITLE = 'T4-4 修改：冬季安全生产培训通知修订复验'
REVISE_PROMPT = (
    '请修改下面这份通知原稿，先出修改方案，再按方案修订。修改要求：\n'
    '1. 在“培训内容”中补充“急救常识与应急疏散演练”；\n'
    '2. 在“工作要求”中新增一条：培训期间原则上不得请假，确需请假的须提前向安全环保部报备；\n'
    '3. 其余事实、数字、日期、联系方式、章节结构保持不变，不要编造新材料。\n\n'
    '原稿如下：\n'
)
FOLLOW_UP = '都按推荐，继续。事实、数字、日期、联系方式以原稿和材料为准，只按上面的三条修改要求执行。'


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, (dict, list)):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        path.write_text(str(data), encoding='utf-8')


def _parse_sse(response) -> tuple[list[dict], list[str]]:
    events: list[dict] = []
    raw_lines: list[str] = []
    for raw in response.iter_lines(decode_unicode=False):
        line = (raw or b'').decode('utf-8', errors='replace')
        raw_lines.append(line)
        if line.startswith('data: '):
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                pass
    return events, raw_lines


def _stream(payload: dict, path: Path, timeout: tuple[int, int] = (15, 1800)) -> tuple[list[dict], float]:
    started = time.monotonic()
    with requests.post(BASE + '/api/chat/stream', json=payload, stream=True, timeout=timeout) as response:
        response.raise_for_status()
        events, lines = _parse_sse(response)
    elapsed = round(time.monotonic() - started, 2)
    _write(path.with_suffix('.sse'), '\n'.join(lines) + '\n')
    _write(path.with_suffix('.events.json'), events)
    return events, elapsed


def _prep(events: list[dict]) -> dict:
    for event in reversed(events):
        if event.get('type') == 'writing_prep' and isinstance(event.get('prep'), dict):
            return event['prep']
    return {}


def _text(events: list[dict]) -> str:
    for event in reversed(events):
        if event.get('type') == 'text' and event.get('text'):
            return str(event['text'])
    return ''


def _error(events: list[dict]) -> str:
    return next((str(e.get('message') or '') for e in events if e.get('type') == 'error'), '')


def _history(sid: str) -> dict:
    response = requests.get(BASE + '/api/chat/history', params={'session_id': sid}, timeout=60)
    response.raise_for_status()
    return response.json()


def _sha(path: Path) -> str:
    value = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b''):
            value.update(chunk)
    return value.hexdigest()


def _find_case(sid: str, since: float) -> str:
    candidates = []
    for path in (PRODUCT_ROOT / 'writing' / 'cases').glob('*.json'):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        if data.get('conversation_id') == sid and path.stat().st_mtime >= since - 5:
            candidates.append((path.stat().st_mtime, path))
    return str(sorted(candidates)[-1][1]) if candidates else ''


def _copy_case(out: Path, sid: str, since: float) -> tuple[dict, list[dict]]:
    case_file = _find_case(sid, since)
    if not case_file:
        return {}, []
    case_path = Path(case_file)
    shutil.copy2(case_path, out / 'case.json')
    try:
        case = json.loads(case_path.read_text(encoding='utf-8'))
    except Exception:
        case = {}
    outputs = []
    history = _history(sid)
    for row in history.get('outputs') or []:
        source = Path(str(row.get('path') or ''))
        if not source.is_file():
            continue
        dest = out / ('artifact-' + (source.name or 'output'))
        shutil.copy2(source, dest)
        outputs.append({'key': row.get('key'), 'name': row.get('name'), 'path': str(dest), 'sha256': _sha(dest), 'size': dest.stat().st_size})
    return case, outputs


def _route_summary(prep: dict) -> dict:
    plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else {}
    return {
        'skills': [
            {k: row.get(k) for k in ('id', 'role', 'name', 'task', 'roles', 'reason', 'confidence', 'deliverable')}
            for row in (plan.get('skills') or []) if isinstance(row, dict)
        ],
        'path': plan.get('path'),
        'model': plan.get('model'),
        'conflicts': plan.get('conflicts'),
        'missing': plan.get('missing'),
        'frozen': plan.get('frozen'),
        'frozen_at': plan.get('frozen_at'),
        'task_type': prep.get('task_type'),
        'task_package': prep.get('task_package'),
        'task_roles': prep.get('task_roles'),
        'base_draft_chars': len(str(prep.get('base_draft') or '')),
        'plan': prep.get('plan'),
        'plan_text': prep.get('plan_text'),
        'review_context': prep.get('review_context'),
        'status': prep.get('status'),
    }


def _confirm(sid: str, label: str, out: Path) -> tuple[list[dict], float]:
    events, elapsed = _stream(
        {'session_id': sid, 'text': label, 'prep_action': 'confirm'},
        out / 'confirm',
        timeout=(15, 1800),
    )
    _write(out / 'confirm-events.json', events)
    return events, elapsed


def _task_summary(task: str, sid: str, case: dict, prep_before: dict, events: list[dict], elapsed: float, outputs: list[dict], out: Path) -> dict:
    final = ((case.get('finals') or {}).get('1') or {})
    gates = case.get('gates') or {}
    roles = case.get('task_roles') or []
    draft = str((case.get('draft') or {}).get('text') or '')
    original = str(case.get('original_draft') or '')
    deliverables = case.get('deliverables') or {}
    summary = {
        'ok': True,
        'case': task,
        'session_id': sid,
        'task_type': case.get('task_type'),
        'task_package': case.get('task_package'),
        'task_roles': roles,
        'route': _route_summary(prep_before),
        'confirm_elapsed_s': elapsed,
        'case_status': case.get('status'),
        'original_chars': len(original),
        'final_chars': len(draft),
        'final': {
            'all_pass': final.get('all_pass'),
            'verdict': final.get('verdict'),
            'items': final.get('items'),
            'findings': final.get('findings'),
        },
        'gate_final': (gates.get('final1') or gates.get('final') or {}).get('all_pass') if isinstance(gates, dict) else None,
        'deliverables': sorted(deliverables.keys()),
        'outputs': outputs,
        'pipeline_status': (case.get('prep') or {}).get('status'),
    }
    check_task = 'revise' if task == 'review_revise' else task
    if check_task == 'revise':
        if not original.strip():
            summary['ok'] = False
        summary['checks'] = {
            'has_revised_docx': 'revised_docx' in deliverables,
            'has_diff': 'diff_md' in deliverables,
            'has_original': 'original_md' in deliverables,
            'has_history': 'task_history_md' in deliverables,
            'a8_pass': bool(final.get('all_pass')),
            'kept_original': bool(original.strip()),
            'changed': bool(original.strip()) and original.strip() != draft.strip(),
        }
        if task == 'review_revise':
            review_context = (case.get('prep') or {}).get('review_context') or {}
            summary['checks']['review_context_kept'] = bool(review_context.get('findings'))
            summary['checks']['review_findings_count'] = len(review_context.get('findings') or [])
    elif check_task == 'review':
        summary['checks'] = {
            'only_review_md': sorted(deliverables.keys()) == ['review_md'],
            'no_docx': not any('docx' in key for key in deliverables),
            'a8_pass': bool(final.get('all_pass')),
            'draft_unchanged': original.strip() == draft.strip(),
            'mentions_no_rewrite': '不改动原稿' in _read_md(deliverables, 'review_md'),
        }
    elif check_task == 'polish':
        nums_orig = Counter(re.findall(r'\d+(?:\.\d+)?(?:%|％|‰)?', original))
        nums_new = Counter(re.findall(r'\d+(?:\.\d+)?(?:%|％|‰)?', draft))
        headings_orig = _headings(original)
        headings_new = _headings(draft)
        summary['checks'] = {
            'has_polished_docx': 'polished_docx' in deliverables,
            'has_diff': 'diff_md' in deliverables,
            'has_original': 'original_md' in deliverables,
            'has_history': 'task_history_md' in deliverables,
            'a8_pass': bool(final.get('all_pass')),
            'numbers_identical': nums_orig == nums_new,
            'headings_identical': headings_orig == headings_new,
            'numbers_original': dict(nums_orig),
            'numbers_polished': dict(nums_new),
            'headings_original': headings_orig,
            'headings_polished': headings_new,
            'changed': original.strip() != draft.strip(),
        }
    return summary


def _read_md(deliverables: dict, key: str) -> str:
    row = deliverables.get(key) or {}
    path = Path(str(row.get('path') or ''))
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def _headings(text: str) -> list[str]:
    """与产品润色结构门禁同一口径：只取编号加短标题，不把标题下的正文当结构。"""

    rows: list[str] = []
    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.match(r'^#{1,6}\s+\S', line):
            rows.append(line)
            continue
        if line.startswith('【小节】'):
            rows.append(line.split('。', 1)[0].strip())
            continue
        m = re.match(
            r'^([一二三四五六七八九十百]+[、.]|（[一二三四五六七八九十百]+）)\s*(.+)$',
            line,
        )
        if m:
            rest = m.group(2).strip()
            title = rest.split('。', 1)[0].split('；', 1)[0].strip()
            if ' ' in title:
                title = title.split(' ', 1)[0].strip()
            if title:
                rows.append(f'{m.group(1).strip()} {title}')
            continue
        m = re.match(r'^(\d+(?:\.\d+)*)([、.]|\s+)\s*(.+)$', line)
        if m:
            sep, rest = m.group(2), m.group(3).strip()
            if sep == '、' and rest[:1].isdigit():
                continue
            title = rest.split('。', 1)[0].split('；', 1)[0].strip()
            if ' ' in title:
                title = title.split(' ', 1)[0].strip()
            if title:
                rows.append(f'{m.group(1)}{sep.strip()} {title}')
    return rows


def _switch_to(sid: str, skills: list[str], out: Path) -> dict:
    before = _history(sid)
    _write(out / 'before-switch-history.json', before)
    response = requests.post(BASE + '/api/chat/prep/switch', json={'session_id': sid, 'skills': skills}, timeout=120)
    _write(out / 'switch-request.json', {'status': response.status_code, 'body': response.json() if response.headers.get('content-type', '').startswith('application/json') else response.text})
    if not response.ok:
        raise SystemExit(f'请求切换失败：{response.status_code} {response.text[:500]}')
    data = response.json()
    if not data.get('ok'):
        raise SystemExit(f'请求切换失败：{data}')
    pending = (data.get('prep') or {}).get('switch')
    if not (pending and pending.get('status') == 'pending'):
        raise SystemExit(f'未生成待确认切换：{data.get("prep", {}).get("switch")}')
    decide = requests.post(BASE + '/api/chat/prep/switch/decide', json={'session_id': sid, 'action': 'keep'}, timeout=120)
    _write(out / 'switch-decide.json', {'status': decide.status_code, 'body': decide.json() if decide.headers.get('content-type', '').startswith('application/json') else decide.text})
    if not decide.ok:
        raise SystemExit(f'确认切换失败：{decide.status_code} {decide.text[:500]}')
    result = decide.json()
    if not result.get('ok'):
        raise SystemExit(f'确认切换失败：{result}')
    prep = result.get('prep') or {}
    if prep.get('status') != 'awaiting_confirm':
        raise SystemExit(f'切换后没有进入确认卡：{prep.get("status")}')
    _write(out / 'prep-before-confirm.json', prep)
    return prep


def _adjust_route(sid: str, skills: list[str], out: Path) -> dict:
    response = requests.post(BASE + '/api/chat/prep/route', json={'session_id': sid, 'skills': skills}, timeout=120)
    _write(out / 'adjust-route.json', {'status': response.status_code, 'body': response.json() if response.headers.get('content-type', '').startswith('application/json') else response.text})
    if not response.ok:
        raise SystemExit(f'调整回目标技能失败：{response.status_code} {response.text[:500]}')
    data = response.json()
    if not data.get('ok'):
        raise SystemExit(f'调整回目标技能失败：{data}')
    prep = data.get('prep') or {}
    if prep.get('status') != 'awaiting_confirm':
        raise SystemExit(f'调整后没有停在确认卡：{prep.get("status")}')
    _write(out / 'prep-before-confirm.json', prep)
    return prep


def run_switch_task(task: str) -> int:
    sid = SESSIONS[task]
    out = RUNS / task
    out.mkdir(parents=True, exist_ok=True)
    before = _history(sid)
    current = before.get('prep') or {}
    retry = (
        set(str(x) for x in current.get('requested_skills') or []) == set(SWITCH_SKILLS[task])
        and current.get('status') == 'failed'
        and bool(RETRY_SKILLS.get(task))
    )
    if retry:
        # 上一次同任务失败（A7/A8/打包），请求切换同任务的较窄技能集并保留，
        # 再把技能调整回目标集：走的是页面已有的切换/调整接口，不直接改库。
        prep_before = _switch_to(sid, RETRY_SKILLS[task], out)
        prep_before = _adjust_route(sid, SWITCH_SKILLS[task], out)
        _write(out / 'retry.json', {'mode': 'switch_keep_then_route_adjust', 'narrow_skills': RETRY_SKILLS[task], 'target_skills': SWITCH_SKILLS[task]})
    else:
        prep_before = _switch_to(sid, SWITCH_SKILLS[task], out)
    print(json.dumps({'task': task, 'switched': True, 'task_type': prep_before.get('task_type'), 'base_draft_chars': len(str(prep_before.get('base_draft') or '')), 'plan_text': prep_before.get('plan_text')}, ensure_ascii=False)[:2000], flush=True)
    since = time.time()
    events, elapsed = _confirm(sid, CONFIRM_TEXT[task], out)
    _write(out / 'confirm-events.json', events)
    case, outputs = _copy_case(out, sid, since)
    history = _history(sid)
    _write(out / 'history-after.json', history)
    # 把确认前后的关键字段放在 summary 顶层，便于验收直接核对。
    summary = _task_summary(task, sid, case, prep_before, events, elapsed, outputs, out)
    summary['error'] = _error(events)
    summary['history_status'] = (history.get('prep') or {}).get('status')
    summary['history_task_type'] = (history.get('prep') or {}).get('task_type')
    summary['history_base_draft_chars'] = len(str((history.get('prep') or {}).get('base_draft') or ''))
    _write(out / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if summary.get('ok') and all(v for k, v in (summary.get('checks') or {}).items() if isinstance(v, bool)) else 2


def run_revise() -> int:
    out = RUNS / 'revise'
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / 'state.json'
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
    started = time.time()
    if not state.get('session_id'):
        response = requests.post(BASE + '/api/chat/session', json={'kind': 'writing', 'source': 'web', 'title': REVISE_TITLE}, timeout=30)
        response.raise_for_status()
        session = response.json()['session']
        state = {'session_id': session['id'], 'started_at': started}
        material = MATERIALS / '2026年冬季安全生产培训安排.md'
        with material.open('rb') as handle:
            upload = requests.post(BASE + '/api/agent/materials/upload', data={'sid': state['session_id']}, files={'file': (material.name, handle)}, timeout=120)
        upload.raise_for_status()
        data = upload.json()
        if not data.get('ok'):
            raise SystemExit(f'材料上传失败：{data}')
        state['material'] = {'name': material.name, 'sha256': _sha(material), 'added': data.get('added'), 'failed': data.get('failed')}
        _write(state_path, state)
        print(json.dumps(state, ensure_ascii=False)[:1000], flush=True)
    sid = state['session_id']
    draft = (MATERIALS / '关于开展2026年冬季安全生产培训的通知-原稿.md').read_text(encoding='utf-8').strip()
    turns = list(state.get('turns') or [])
    events: list[dict] = []
    prep: dict = {}
    if not state.get('confirmed'):
        if not turns:
            events, elapsed = _stream({'session_id': sid, 'text': REVISE_PROMPT + draft, 'source': 'web'}, out / 'prep-turn-1')
            prep = _prep(events)
            turns.append({'turn': 1, 'elapsed_s': elapsed, 'status': prep.get('status'), 'assistant': _text(events)[:4000], 'error': _error(events)})
            _write(state_path, {**state, 'turns': turns})
        for index in range(len(turns) + 1, 4):
            if turns and turns[-1].get('error'):
                break
            status = (turns[-1].get('status') if turns else '') or ''
            if status == 'awaiting_confirm':
                break
            if status not in ('interviewing', 'prepping', ''):
                break
            events, elapsed = _stream({'session_id': sid, 'text': FOLLOW_UP, 'source': 'web'}, out / f'prep-turn-{index}')
            prep = _prep(events)
            turns.append({'turn': index, 'elapsed_s': elapsed, 'status': prep.get('status'), 'assistant': _text(events)[:4000], 'error': _error(events)})
            _write(state_path, {**state, 'turns': turns})
    history_before = _history(sid)
    _write(out / 'prep-before-confirm.json', history_before)
    prep_before = history_before.get('prep') or prep
    _write(out / 'route.json', _route_summary(prep_before))
    if not state.get('confirmed'):
        since = time.time()
        events, elapsed = _confirm(sid, '确认并开始修改', out)
        _write(out / 'confirm-events.json', events)
        state['confirmed'] = True
        state['confirm_elapsed_s'] = elapsed
        _write(state_path, state)
    else:
        since = float(state.get('started_at') or started)
        elapsed = float(state.get('confirm_elapsed_s') or 0)
    case, outputs = _copy_case(out, sid, since)
    history = _history(sid)
    _write(out / 'history-after.json', history)
    summary = _task_summary('revise', sid, case, prep_before, events, elapsed, outputs, out)
    summary['error'] = _error(events)
    summary['prep_turns'] = turns
    summary['history_status'] = (history.get('prep') or {}).get('status')
    summary['history_task_type'] = (history.get('prep') or {}).get('task_type')
    # 修改要求落地核对
    final_text = str((case.get('draft') or {}).get('text') or '')
    summary['checks']['requested_change_1'] = '急救常识与应急疏散演练' in final_text
    summary['checks']['requested_change_2'] = ('不得请假' in final_text) or ('报备' in final_text)
    summary['checks']['no_rewrite_prompt'] = '请修改下面这份通知原稿' not in final_text
    original = str(case.get('original_draft') or '')
    summary['checks']['original_clean'] = (
        '请修改下面这份通知原稿' not in original
        and '原稿如下' not in original
        and original.startswith('关于开展2026年冬季安全生产培训的通知')
    )
    summary['checks']['original_chars_clean'] = len(original) == 693
    changes = []
    for record in (case.get('revisions') or {}).values():
        if isinstance(record, dict):
            changes.extend(record.get('changes') or [])
    summary['checks']['unchanged_changes_filtered'] = all(
        re.sub(r'\s+', '', str(item.get('before') or ''))
        != re.sub(r'\s+', '', str(item.get('after') or ''))
        for item in changes
        if isinstance(item, dict)
    )
    diff_text = _read_md(case.get('deliverables') or {}, 'diff_md')
    task_line = next(
        (line for line in diff_text.splitlines() if line.startswith('- 任务：')),
        '',
    )
    summary['checks']['diff_task_line_clean'] = (
        bool(task_line)
        and '请修改下面这份通知原稿' in task_line
        and '原稿如下' not in task_line
        and '关于开展2026年冬季安全生产培训的通知' not in task_line
    )
    summary['original_draft_chars'] = len(original)
    summary['changes_count'] = len(changes)
    _write(out / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if summary.get('ok') and all(v for k, v in summary['checks'].items() if isinstance(v, bool)) else 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('case', choices=['revise', 'review', 'review_revise', 'polish'])
    args = parser.parse_args()
    if args.case == 'revise':
        return run_revise()
    return run_switch_task(args.case)


if __name__ == '__main__':
    raise SystemExit(main())
