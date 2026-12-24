#!/usr/bin/env python3
"""T4-4 质量抽查：隔离 dev + 真实材料 + 真实模型（复验 S-494/S-495）。

用法：python3 run_case.py ehs_notice|computer_paper|tech_spec
每个案例：建会话 → 上传真实材料 → A1 需求访谈（必要时按推荐续答）→ 等待确认 →
确认并跑 A1–A8 → 保存 SSE/历史/案例/交付物。不改代码、不建测试服务。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import requests

BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
HERE = Path(__file__).resolve().parent
RUNS = HERE / 'runs'
PRODUCT_ROOT = Path(os.environ.get('KB_PRODUCT_ROOT', str(HERE.parents[4] / 'data' / 'product')))
MATERIALS = HERE.parent / 'T4-1' / 'materials'

CASES = {
    'ehs_notice': {
        'title': 'T4-4 安全环保公文：冬季安全生产培训通知',
        'material': '2026年冬季安全生产培训安排.md',
        'prompt': (
            '写一份关于2026年冬季安全生产培训的通知，依据所给材料，不要编造。'
            '正文第一行写标题「关于开展2026年冬季安全生产培训的通知」，第二行写主送机关「各生产单位：」，'
            '文末写落款「安全环保部」、成文日期「2026年12月19日」；通知缘由、有关事项、工作要求、联系方式四节齐全。'
            '有关事项按「培训时间地点、参训人员、名单报送、培训后隐患排查、培训内容」五个主题逐条写，'
            '每条只写一个主题，不要合并或拆分；参训人员一条只写「各生产单位安全员、班组长」；'
            '通知缘由写「根据年度培训计划和《2026年冬季安全生产培训安排》（安全环保部会议材料）」，不要编造文号。'
            '工作要求直接写明报送对象（安全环保部）、两个时限（2026年12月20日前、2026年12月29日前）和报送方式'
            '（报名邮箱safe@example.com），不要只写「按上述」或回指条款。'
        ),
        'expect': ['gongwen', 'ehs-expert', 'writing-task'],
        'material_label': '真实会话资料：安全环保部会议材料',
        'tool_roles': ['initial', 'detailed', 'revise'],
    },
    'computer_paper': {
        'title': 'T4-4 计算机论文：检索增强生成方法',
        'material': 'RAG-材料.md',
        'prompt': (
            '写一篇计算机方向的学术论文，主题为检索增强生成（RAG）在知识密集型任务中的应用。'
            '依据所给论文材料，不编造材料之外的数据、作者、实验结论或引用；'
            '论文要有标题、摘要、关键词、引言、相关工作、方法、实验与结果、讨论、结论和参考文献，约3000字。交付 Word。'
        ),
        'expect': ['lunwen', 'computer-expert', 'writing-task'],
        'material_label': '真实公开论文摘录：arXiv:2005.11401v4',
        'tool_roles': ['initial', 'detailed', 'revise'],
    },
    'tech_spec': {
        'title': 'T4-4 技术规范：工业实时数据接入平台',
        'material': '实时数据接入传输技术规范书-节选.md',
        'prompt': (
            '写一份计算机软件领域的《工业实时数据接入平台技术规范书》，依据所给《实时数据接入、传输、存储及接口项目技术规范书》节选'
            '的真实项目背景、范围和指标，不编造来源之外的数字或标准；'
            '写明范围、规范性引用文件、术语和定义、总体要求、数据接入要求、传输与存储要求、接口与验收要求，约4000字。交付 Word。'
        ),
        'expect': ['guifan', 'computer-expert', 'writing-task'],
        'material_label': '真实技术规范书节选：实时数据接入传输技术规范书',
        'tool_roles': ['initial', 'detailed', 'revise'],
    },
}
FOLLOW_UP = '都按推荐，继续。日期、数字、单位、联系方式和引用均以材料原文为准；材料没有的不编造。'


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


def _stream(payload: dict, path: Path, timeout: tuple[int, int] = (15, 900)) -> tuple[list[dict], float]:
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


def _history(sid: str) -> dict:
    response = requests.get(BASE + '/api/chat/history', params={'session_id': sid}, timeout=60)
    response.raise_for_status()
    return response.json()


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


def _sha(path: Path) -> str:
    value = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b''):
            value.update(chunk)
    return value.hexdigest()


def _route_summary(prep: dict) -> dict:
    plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else {}
    return {
        'skills': [
            {k: row.get(k) for k in ('id', 'role', 'name', 'reason', 'confidence', 'requires_tools', 'roles', 'kb_scope', 'preferred_sources')}
            for row in (plan.get('skills') or []) if isinstance(row, dict)
        ],
        'path': plan.get('path'),
        'model': plan.get('model'),
        'conflicts': plan.get('conflicts'),
        'missing': plan.get('missing'),
        'unbound': plan.get('unbound'),
        'frozen': plan.get('frozen'),
        'catalog_snapshot': plan.get('catalog_snapshot'),
        'route_ms': plan.get('route_ms'),
        'need_brief': prep.get('need_brief'),
        'status': prep.get('status'),
        'frozen_at': plan.get('frozen_at'),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('case', choices=sorted(CASES))
    parser.add_argument('--fresh', action='store_true')
    args = parser.parse_args()
    spec = CASES[args.case]
    out = RUNS / args.case
    out.mkdir(parents=True, exist_ok=True)
    state_path = out / 'state.json'
    state = {}
    if state_path.exists() and not args.fresh:
        state = json.loads(state_path.read_text(encoding='utf-8'))

    started = time.monotonic()
    if not state.get('session_id'):
        response = requests.post(
            BASE + '/api/chat/session',
            json={'kind': 'writing', 'source': 'web', 'title': spec['title']},
            timeout=30,
        )
        response.raise_for_status()
        session = response.json()['session']
        state = {'case': args.case, 'session_id': session['id'], 'title': session.get('title') or '', 'started_at': time.time()}
        material = MATERIALS / spec['material']
        with material.open('rb') as handle:
            upload = requests.post(
                BASE + '/api/agent/materials/upload',
                data={'sid': state['session_id']},
                files={'file': (material.name, handle)},
                timeout=120,
            )
        upload.raise_for_status()
        data = upload.json()
        if not data.get('ok'):
            raise SystemExit(f'材料上传失败：{data}')
        state['material'] = {
            'name': material.name,
            'path': str(material),
            'sha256': _sha(material),
            'added': data.get('added'),
            'failed': data.get('failed'),
            'items': data.get('items'),
        }
        _write(state_path, state)
        print(json.dumps({'session_id': state['session_id'], 'material': state['material']}, ensure_ascii=False)[:2000], flush=True)

    sid = state['session_id']
    turns = list(state.get('turns') or [])
    prep: dict = {}
    last_events: list[dict] = []

    # A. 需求访谈 / 写前准备。若停在访谈，按已有材料的最保守口径回答一次。
    if not state.get('confirmed'):
        if not turns:
            events, elapsed = _stream({'session_id': sid, 'text': spec['prompt'], 'source': 'web'}, out / 'prep-turn-1')
            prep = _prep(events)
            turns.append({'turn': 1, 'text': spec['prompt'], 'elapsed_s': elapsed, 'status': prep.get('status'), 'assistant': _text(events)[:4000], 'error': next((str(e.get('message') or '') for e in events if e.get('type') == 'error'), '')})
            _write(state_path, {**state, 'turns': turns})
        # 续答直到 awaiting_confirm，最多 3 次（材料为先，不编造）；模型报错时不空转重试。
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
            turns.append({'turn': index, 'text': FOLLOW_UP, 'elapsed_s': elapsed, 'status': prep.get('status'), 'assistant': _text(events)[:4000], 'error': next((str(e.get('message') or '') for e in events if e.get('type') == 'error'), '')})
            _write(state_path, {**state, 'turns': turns})
        if not prep:
            hist = _history(sid)
            prep = hist.get('prep') or {}
        status = prep.get('status') or ''
    else:
        status = 'confirmed'

    if status != 'awaiting_confirm' and not state.get('confirmed'):
        summary = {'ok': False, 'case': args.case, 'stage': 'prep', 'status': status, 'session_id': sid, 'turns': turns}
        _write(out / 'summary.json', summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
        return 2

    prep_before = _history(sid)
    _write(out / 'prep-before-confirm.json', prep_before)
    prep_data = prep_before.get('prep') or prep
    route = _route_summary(prep_data)
    _write(out / 'route.json', route)

    # B. 确认并跑 A1–A8。
    if not state.get('confirmed'):
        before_confirmed = time.monotonic()
        events, elapsed = _stream(
            {'session_id': sid, 'text': '确认并开始写作', 'prep_action': 'confirm'},
            out / 'confirm',
            timeout=(15, 1800),
        )
        last_events = events
        _write(out / 'confirm-events.json', events)
        state['confirmed'] = True
        state['confirm_elapsed_s'] = elapsed
        state['write_started_at'] = before_confirmed
        _write(state_path, state)

    history = _history(sid)
    _write(out / 'history-after.json', history)
    prep_after = history.get('prep') or {}
    pipeline = history.get('pipeline') or {}
    outputs = []

    case_file = _find_case(sid, float(state['started_at']))
    case_data = {}
    if case_file:
        case_path = Path(case_file)
        target = out / 'case.json'
        shutil.copy2(case_path, target)
        try:
            case_data = json.loads(case_path.read_text(encoding='utf-8'))
        except Exception:
            case_data = {}
        for output in history.get('outputs') or []:
            source = Path(str(output.get('path') or ''))
            if source.is_file():
                dest = out / ('artifact-' + (source.name or 'output'))
                shutil.copy2(source, dest)
                outputs.append({'key': output.get('key'), 'name': output.get('name'), 'path': str(dest), 'sha256': _sha(dest), 'size': dest.stat().st_size})

    # C. 汇总与断言。
    route_ids = [row.get('id') for row in route.get('skills') or []]
    final_status = (history.get('prep') or {}).get('status') or ''
    role_states = {r.get('id'): r.get('state') for r in pipeline.get('roles') or [] if isinstance(r, dict)}
    checks = {
        'route_plan_present': bool(route.get('skills')),
        'route_expected_ids': route_ids == spec['expect'],
        'route_has_reason': all(bool(r.get('reason')) for r in route.get('skills') or []),
        'route_has_confidence': all(r.get('confidence') is not None for r in route.get('skills') or []),
        'route_model_call_or_fast_rule': bool(route.get('path')),
        'prep_status_awaiting_before_confirm': (prep_before.get('prep') or {}).get('status') == 'awaiting_confirm',
        'case_present': bool(case_file),
        'case_has_route': bool((case_data.get('route') or {}).get('skills')) if case_data else False,
        'final_status_delivered_or_not_passed': final_status in ('delivered', 'completed', 'not_passed', 'failed'),
        'has_deliverables': bool(outputs) or bool(case_data.get('deliverables')),
        'roles_seen': role_states,
        'tool_roles_configured': {},
    }
    for role in spec['tool_roles']:
        row = next((r for r in (requests.get(BASE + '/api/product/settings/workflow', timeout=30).json().get('roles') or []) if r.get('role') == role), {})
        checks['tool_roles_configured'][role] = list(row.get('tools') or [])
    checks['target_tool_roles_have_kb_search'] = all('kb_search' in checks['tool_roles_configured'].get(role, []) for role in spec['tool_roles'])
    checks['target_tool_roles_have_web_search'] = all('web_search' in checks['tool_roles_configured'].get(role, []) for role in spec['tool_roles'])

    summary = {
        'ok': True,
        'case': args.case,
        'session_id': sid,
        'title': state.get('title'),
        'material': state.get('material'),
        'prep_turns': turns,
        'prep_elapsed_s': round(sum(float(t.get('elapsed_s') or 0) for t in turns), 2),
        'confirm_elapsed_s': state.get('confirm_elapsed_s'),
        'total_elapsed_s': round(time.time() - float(state['started_at']), 2),
        'route': route,
        'final': {
            'status': final_status,
            'body_written': prep_after.get('body_written'),
            'version_no': prep_after.get('version_no'),
            'case_id': prep_after.get('case_id') or case_data.get('case_id'),
            'failure_stage': prep_after.get('failure_stage') or case_data.get('failure_stage'),
            'pipeline_status': pipeline.get('status'),
            'pipeline_round': pipeline.get('round'),
            'role_states': role_states,
        },
        'deliverables': sorted((case_data.get('deliverables') or {}).keys()),
        'outputs': outputs,
        'checks': checks,
    }
    _write(out / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
