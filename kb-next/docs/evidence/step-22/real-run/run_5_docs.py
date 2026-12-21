#!/usr/bin/env python3
"""22C：在隔离开发实例上跑 5 份不同文种的真实成稿。

只调用本机已启动的开发实例（默认 127.0.0.1:18765），不发生产请求。
真实模型由开发实例的 provider 配置决定；本脚本不写入任何密钥。

用法：
  /vol2/@appdata/trim.knowledgehub/kb-next/.venv/bin/python \
      docs/evidence/step-22/real-run/run_5_docs.py \
      --base http://127.0.0.1:18765 \
      --out docs/evidence/step-22/real-run \
      --case-root /tmp/kb-22-dev/kb-root/data/product/writing/cases \
      --only notice
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

COMMON_TAIL = '落款用华东公司，成文日期写2026年12月21日；不编造发文字号；其他按推荐方案。'

DOCS: list[dict[str, Any]] = [
    {
        'slug': 'notice',
        'name': '通知',
        'title': '22C 通知：冬季安全生产培训',
        'task': (
            '以华东公司名义写一份关于举办2026年冬季安全生产培训的通知。'
            '培训时间：2026年12月22日上午9:00；地点：办公楼三楼会议室；'
            '参加人员：各部门负责人及安全员；内容：消防安全、用电安全、应急处置；'
            '请各部门提前十分钟到场签到，培训结束后进行闭卷测试。行文正式，约800字。'
        ),
        'answers': [
            '培训对象是各部门负责人和全体安全员，由安全部牵头组织；地点在办公楼三楼会议室，'
            '12月22日上午9点开始；请各部门提前10分钟签到，培训结束后进行闭卷测试。',
            COMMON_TAIL,
        ],
    },
    {
        'slug': 'request',
        'name': '请示',
        'title': '22C 请示：申请专项维修资金',
        'task': (
            '以华东公司名义向上级华东集团写一份关于申请专项维修资金的请示。'
            '公司二车间生产线电机已使用12年，近期故障频发，存在停机和安全风险；'
            '拟更换3台主电机并进行配套线路改造，预算共50万元；资金从公司年度设备维修费中列支。'
            '请集团审批。约600字，正式规范。'
        ),
        'answers': [
            '主送单位是华东集团；50万元从公司年度设备维修费列支；更换3台主电机并做配套线路改造；'
            '请集团批复。',
            COMMON_TAIL,
        ],
    },
    {
        'slug': 'report',
        'name': '报告',
        'title': '22C 报告：2026年度安全生产工作总结',
        'task': (
            '以华东公司名义写一份2026年度安全生产工作总结报告。'
            '主要内容：全年组织安全检查12次，发现并整改隐患86项；开展安全培训8场、应急演练4次；'
            '全年未发生较大及以上安全生产事故；存在个别员工安全意识不强、外包队伍管理不够到位等问题；'
            '2027年重点抓好班前教育、隐患排查闭环和外包单位安全准入。约1200字，正式规范。'
        ),
        'answers': [
            '主送华东集团；全年检查12次、整改隐患86项、培训8场、演练4次，未发生较大及以上事故；'
            '问题是部分员工安全意识不强、外包队伍管理不到位；2027年重点抓班前教育、隐患闭环和外包安全准入。',
            COMMON_TAIL,
        ],
    },
    {
        'slug': 'plan',
        'name': '工作方案',
        'title': '22C 工作方案：春节前后安全生产大检查',
        'task': (
            '帮我写一份华东公司2027年春节前后安全生产大检查工作方案。'
            '时间：2027年1月10日至2月20日；范围：生产车间、仓库、配电室、食堂和外包施工现场；'
            '分自查、复查、整改三个阶段；成立以总经理为组长、分管副总为副组长、各部门负责人为成员的'
            '工作领导小组；要求建立隐患台账、闭环整改，重大隐患立即停工。约1000字。'
        ),
        'answers': [
            '时间为2027年1月10日至2月20日，范围包括生产车间、仓库、配电室、食堂和外包施工现场；'
            '分自查、复查、整改三个阶段；领导小组组长由总经理担任，副组长由分管副总担任，成员为各部门负责人。',
            COMMON_TAIL,
        ],
    },
    {
        'slug': 'minutes',
        'name': '会议纪要',
        'title': '22C 会议纪要：安全生产专题会议',
        'task': (
            '请撰写一份华东公司2026年12月20日安全生产专题会议纪要。'
            '会议由总经理主持，各部门负责人参加；会议听取了安全部关于下半年安全检查情况的汇报；'
            '议定：1. 12月底前完成全部隐患整改；2. 加强元旦期间值班值守；'
            '3. 节前开展一次全员安全培训；4. 由各部门于12月25日前报送整改台账。约600字。'
        ),
        'answers': [
            '会议由总经理主持，各部门负责人参加；议定12月底前完成全部隐患整改、加强元旦值班值守、'
            '节前开展一次全员安全培训、各部门12月25日前报送整改台账；会议时间2026年12月20日；'
            '会议地点为公司三楼会议室，记录人为安全环保部。',
            '落款用华东公司，成文日期写2026年12月20日；不编造发文字号；其他按推荐方案。',
        ],
    },
]


def _sse_turn(
    base: str,
    session_id: str,
    text: str,
    *,
    prep_action: str = '',
    timeout: int = 3600,
) -> list[dict[str, Any]]:
    payload: dict[str, Any] = {'session_id': session_id, 'text': text}
    if prep_action:
        payload['prep_action'] = prep_action
    response = requests.post(
        f'{base}/api/chat/stream',
        json=payload,
        stream=True,
        timeout=(30, timeout),
    )
    response.raise_for_status()
    events: list[dict[str, Any]] = []
    try:
        for raw in response.iter_lines(chunk_size=1, decode_unicode=True):
            if not raw:
                continue
            line = raw if isinstance(raw, str) else raw.decode('utf-8', 'replace')
            if not line.startswith('data:'):
                continue
            try:
                event = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            events.append(event)
            if event.get('type') == 'run_end':
                break
    finally:
        response.close()
    return events


def _last_prep(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    prep = None
    for event in events:
        if event.get('type') == 'writing_prep' and isinstance(event.get('prep'), dict):
            prep = event['prep']
    return prep


def _route_kind(events: list[dict[str, Any]]) -> str:
    for event in events:
        if event.get('type') == 'route':
            return str(event.get('kind') or '')
    return ''


def _error_text(events: list[dict[str, Any]]) -> str:
    for event in events:
        if event.get('type') == 'error':
            return str(event.get('message') or event.get('error') or '')
    return ''


def _run_end(events: list[dict[str, Any]]) -> dict[str, Any]:
    for event in reversed(events):
        if event.get('type') == 'run_end':
            return event
    return {}


def _save_events(path: Path, turn: int, events: list[dict[str, Any]]) -> None:
    with path.open('a', encoding='utf-8') as handle:
        for event in events:
            handle.write(json.dumps({'turn': turn, 'event': event}, ensure_ascii=False) + '\n')


def _history(base: str, session_id: str) -> dict[str, Any]:
    response = requests.get(
        f'{base}/api/chat/history',
        params={'session_id': session_id},
        timeout=(30, 120),
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get('ok'):
        raise RuntimeError(f'history failed: {payload}')
    return payload


def _create_session(base: str, title: str) -> dict[str, Any]:
    response = requests.post(
        f'{base}/api/chat/session',
        json={'kind': 'writing', 'source': 'web', 'title': title},
        timeout=(30, 120),
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get('ok') or not isinstance(payload.get('session'), dict):
        raise RuntimeError(f'create session failed: {payload}')
    return payload['session']


def _copy_outputs(pipeline: dict[str, Any], target: Path) -> list[dict[str, Any]]:
    target.mkdir(parents=True, exist_ok=True)
    copied: list[dict[str, Any]] = []
    for item in pipeline.get('outputs') or []:
        if not isinstance(item, dict):
            continue
        source = Path(str(item.get('path') or ''))
        row = {
            'key': item.get('key'),
            'label': item.get('label'),
            'name': item.get('name'),
            'kind': item.get('kind'),
            'artifact_id': item.get('artifact_id'),
            'size': item.get('size'),
            'sha256': item.get('sha256'),
        }
        if source.is_file():
            destination = target / source.name
            shutil.copy2(source, destination)
            row['copied'] = str(destination)
        copied.append(row)
    return copied


def _run_doc(
    base: str,
    out: Path,
    doc: dict[str, Any],
    case_root: Path,
    *,
    turn_delay: float = 0.0,
) -> dict[str, Any]:
    slug = doc['slug']
    target = out / slug
    target.mkdir(parents=True, exist_ok=True)
    events_path = target / 'events.jsonl'
    if events_path.exists():
        events_path.unlink()
    started = datetime.now()
    started_monotonic = time.monotonic()
    summary: dict[str, Any] = {
        'slug': slug,
        'name': doc['name'],
        'title_seed': doc['title'],
        'session_id': '',
        'turns': [],
        'confirm': {},
        'prep': None,
        'pipeline': None,
        'case': None,
        'copied_outputs': [],
        'ok': False,
        'error': '',
    }
    try:
        session = _create_session(base, doc['title'])
        session_id = str(session.get('uuid') or session.get('id') or '')
        if not session_id:
            raise RuntimeError(f'session id missing: {session}')
        summary['session_id'] = session_id

        turn = 0
        turn_start = time.monotonic()
        events = _sse_turn(base, session_id, doc['task'])
        _save_events(events_path, turn, events)
        route_kind = _route_kind(events)
        if route_kind != 'writing':
            raise RuntimeError(f'not classified as writing: {route_kind}')
        prep = _last_prep(events)
        if not prep:
            raise RuntimeError(
                f'no writing_prep after initial turn: {_error_text(events) or "no events"}'
            )
        summary['turns'].append(
            {
                'turn': turn,
                'kind': 'task',
                'elapsed_ms': int((time.monotonic() - turn_start) * 1000),
                'prep': prep,
                'run_end': _run_end(events),
                'error': _error_text(events),
            }
        )
        error = _error_text(events)
        if error:
            raise RuntimeError(f'initial turn error: {error}')

        answers = list(doc.get('answers') or [])
        max_turns = 7
        answer_index = 0
        while prep.get('status') != 'awaiting_confirm' and turn < max_turns:
            if turn_delay:
                time.sleep(turn_delay)
            turn += 1
            turn_start = time.monotonic()
            if answer_index < len(answers):
                answer = answers[answer_index]
                answer_index += 1
            else:
                answer = '没有其他要求，按你推荐的方案和保守口径处理；未明确的请在文中标记为待确认。'
            events = _sse_turn(base, session_id, answer)
            _save_events(events_path, turn, events)
            prep = _last_prep(events)
            error = _error_text(events)
            summary['turns'].append(
                {
                    'turn': turn,
                    'kind': 'answer',
                    'elapsed_ms': int((time.monotonic() - turn_start) * 1000),
                    'prep': prep,
                    'run_end': _run_end(events),
                    'error': error,
                }
            )
            if error:
                raise RuntimeError(f'answer turn error: {error}')
            if not prep:
                raise RuntimeError(
                    f'no writing_prep after answer turn {turn}: {_error_text(events) or "no events"}'
                )
        if prep.get('status') != 'awaiting_confirm':
            raise RuntimeError(f'prep did not reach awaiting_confirm: {prep}')
        summary['prep'] = prep

        if turn_delay:
            time.sleep(turn_delay)
        confirm_start = time.monotonic()
        confirm_events = _sse_turn(
            base, session_id, '确认并开始写作', prep_action='confirm'
        )
        _save_events(events_path, turn + 1, confirm_events)
        summary['confirm'] = {
            'elapsed_ms': int((time.monotonic() - confirm_start) * 1000),
            'run_end': _run_end(confirm_events),
            'error': _error_text(confirm_events),
            'prep': _last_prep(confirm_events),
        }
        error = _error_text(confirm_events)
        if error:
            raise RuntimeError(f'confirm turn error: {error}')

        history = _history(base, session_id)
        pipeline = history.get('pipeline') if isinstance(history.get('pipeline'), dict) else {}
        summary['pipeline'] = pipeline
        summary['history_outputs'] = history.get('outputs') or []
        summary['prep'] = history.get('prep') or summary.get('prep')
        case_id = str(pipeline.get('case_id') or '')
        summary['case_id'] = case_id

        if not pipeline:
            raise RuntimeError('history has no writing pipeline')
        if pipeline.get('status') != 'completed':
            raise RuntimeError(f'pipeline not completed: {pipeline.get("status")}')
        if not pipeline.get('outputs'):
            raise RuntimeError('pipeline has no outputs')

        case_file = case_root / f'{case_id}.json'
        if case_id and case_file.is_file():
            shutil.copy2(case_file, target / 'case.json')
            try:
                case_payload = json.loads(case_file.read_text(encoding='utf-8'))
            except json.JSONDecodeError:
                case_payload = None
            if isinstance(case_payload, dict):
                summary['case'] = {
                    'status': case_payload.get('status'),
                    'profile_id': case_payload.get('profile_id'),
                    'profile_name': (case_payload.get('profile') or {}).get('name'),
                    'round': case_payload.get('round'),
                    'title': (case_payload.get('pack_record') or {}).get('title'),
                    'deliverables': case_payload.get('deliverables'),
                    'final_all_pass': (
                        (case_payload.get('finals') or {})
                        .get(str(case_payload.get('round') or 1), {})
                        .get('all_pass')
                    ),
                }
        else:
            summary['case'] = {'missing': str(case_file)}

        summary['copied_outputs'] = _copy_outputs(pipeline, target / 'deliverables')
        summary['ok'] = True
    except Exception as exc:  # noqa: BLE001
        summary['error'] = f'{type(exc).__name__}: {exc}'
        print(f'[ERROR] {slug}: {summary["error"]}', flush=True)
    summary['started_at'] = started.isoformat(timespec='seconds')
    summary['total_elapsed_ms'] = int((time.monotonic() - started_monotonic) * 1000)
    (target / 'summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    print(
        f'[{slug}] ok={summary["ok"]} total={summary["total_elapsed_ms"] / 1000:.1f}s '
        f'case={summary.get("case_id") or "-"} error={summary["error"] or "-"}',
        flush=True,
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:18765')
    parser.add_argument(
        '--out',
        default=str(Path(__file__).resolve().parent),
    )
    parser.add_argument(
        '--case-root',
        default='/tmp/kb-22-dev/kb-root/data/product/writing/cases',
    )
    parser.add_argument('--only', default='')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--attempts', type=int, default=3)
    parser.add_argument('--turn-delay', type=float, default=0.0)
    parser.add_argument('--attempt-delay', type=float, default=3.0)
    parser.add_argument('--doc-delay', type=float, default=0.0)
    args = parser.parse_args()
    base = args.base.rstrip('/')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    case_root = Path(args.case_root)
    only = {item.strip() for item in args.only.split(',') if item.strip()}
    aggregate: list[dict[str, Any]] = []
    for doc in DOCS:
        if only and doc['slug'] not in only:
            continue
        target = out / doc['slug'] / 'summary.json'
        if args.resume and target.is_file():
            try:
                existing = json.loads(target.read_text(encoding='utf-8'))
            except json.JSONDecodeError:
                existing = {}
            if existing.get('ok'):
                print(f'[skip] {doc["slug"]} already ok', flush=True)
                aggregate.append(existing)
                continue
        attempts: list[dict[str, Any]] = []
        summary: dict[str, Any] = {}
        for attempt in range(1, max(1, args.attempts) + 1):
            summary = _run_doc(
                base, out, doc, case_root, turn_delay=args.turn_delay
            )
            attempts.append(
                {'attempt': attempt, 'ok': summary.get('ok'), 'error': summary.get('error') or ''}
            )
            if summary.get('ok'):
                break
            if 'Model request failed' not in str(summary.get('error') or ''):
                break
            if attempt < max(1, args.attempts):
                target_dir = out / doc['slug']
                events_file = target_dir / 'events.jsonl'
                if events_file.is_file():
                    events_file.replace(target_dir / f'events-attempt-{attempt}.jsonl')
                summary_file = target_dir / 'summary.json'
                if summary_file.is_file():
                    summary_file.replace(target_dir / f'summary-attempt-{attempt}.json')
                print(f'[{doc["slug"]}] transient model error, retrying ({attempt + 1})', flush=True)
                time.sleep(max(0.0, args.attempt_delay))
        summary['attempts'] = attempts
        if summary.get('ok'):
            (out / doc['slug'] / 'attempts.json').write_text(
                json.dumps(attempts, ensure_ascii=False, indent=2), encoding='utf-8'
            )
            (out / doc['slug'] / 'summary.json').write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8'
            )
        aggregate.append(summary)
        if args.doc_delay and not args.resume:
            time.sleep(max(0.0, args.doc_delay))
    (out / 'results.json').write_text(
        json.dumps(aggregate, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    if all(item.get('ok') for item in aggregate):
        print('== ALL OK ==', flush=True)
        return 0
    print('== HAS FAILURES ==', flush=True)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
