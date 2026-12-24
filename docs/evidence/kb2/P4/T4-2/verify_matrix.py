#!/usr/bin/env python3
"""汇总并核对 T4-2 修改/审校/润色实测证据（只读）。"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / 'runs'


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def _a8_counts(items: list) -> tuple[int, int, int]:
    rows = [row for row in (items or []) if isinstance(row, dict)]
    fails = sum(1 for row in rows if str(row.get('verdict')) == 'fail')
    warns = sum(1 for row in rows if str(row.get('verdict')) == 'warn')
    return len(rows), fails, warns


def _item_verdict(items: list, needle: str) -> str:
    for row in items or []:
        if isinstance(row, dict) and needle in str(row.get('name') or ''):
            return str(row.get('verdict') or '')
    return ''


def _run(name: str) -> dict:
    summary = _load(RUNS / name / 'summary.json')
    case = _load(RUNS / name / 'case.json')
    items = ((summary.get('final') or {}).get('items') or [])
    total, fails, warns = _a8_counts(items)
    prep = case.get('prep') if isinstance(case.get('prep'), dict) else {}
    plan = prep.get('plan') if isinstance(prep.get('plan'), dict) else {}
    return {
        'session_id': summary.get('session_id'),
        'task_type': summary.get('task_type'),
        'task_package': summary.get('task_package'),
        'task_roles': summary.get('task_roles'),
        'case_status': summary.get('case_status'),
        'confirm_elapsed_s': summary.get('confirm_elapsed_s'),
        'original_chars': summary.get('original_chars'),
        'final_chars': summary.get('final_chars'),
        'deliverables': summary.get('deliverables') or [],
        'a8': {
            'all_pass': (summary.get('final') or {}).get('all_pass'),
            'items': total,
            'fails': fails,
            'warns': warns,
            'normative_language_item': _item_verdict(items, '规范性用语'),
        },
        'checks': {key: value for key, value in (summary.get('checks') or {}).items() if isinstance(value, bool)},
        'review_findings_count': (summary.get('checks') or {}).get('review_findings_count'),
        'plan': {
            'title': plan.get('title'),
            'sections': [row.get('title') for row in plan.get('sections') or [] if isinstance(row, dict)],
            'central_message': plan.get('central_message'),
        },
        'review_context_kept': (summary.get('checks') or {}).get('review_context_kept'),
        'notes': [],
    }


def _attempt(name: str) -> dict:
    summary = _load(RUNS / name / 'summary.json')
    case = _load(RUNS / name / 'case.json')
    items = ((summary.get('final') or {}).get('items') or [])
    total, fails, warns = _a8_counts(items)
    return {
        'name': name,
        'case_status': summary.get('case_status') or case.get('status'),
        'task_type': summary.get('task_type') or case.get('task_type'),
        'error': summary.get('error') or '',
        'a8_all_pass': (summary.get('final') or {}).get('all_pass'),
        'a8_fails': fails,
        'a8_warns': warns,
        'original_chars': summary.get('original_chars'),
        'deliverables': summary.get('deliverables') or [],
    }


def _test_tail(name: str) -> dict:
    text = (HERE / name).read_text(encoding='utf-8') if (HERE / name).is_file() else ''
    passed = [int(value) for value in re.findall(r'(\d+) passed', text)]
    return {
        'file': name,
        'passed_runs': passed,
        'exit_ok': 'EXIT=0' in text,
        'tail': '\n'.join(text.strip().splitlines()[-2:]),
    }


def main() -> int:
    runs = {name: _run(name) for name in ('revise', 'review', 'review_revise', 'polish')}
    attempts = [
        _attempt(name)
        for name in (
            'attempt-review-pack-error',
            'attempt-a8-prompt-error',
            'attempt-polish-a7-structure',
            'attempt-polish-summary-source',
            'attempt-polish-structure-gate',
        )
    ]
    checks = {
        'revise': runs['revise']['case_status'] == 'delivered'
        and runs['revise']['task_type'] == 'revise'
        and runs['revise']['deliverables'] == ['diff_md', 'original_md', 'revised_docx', 'task_history_md']
        and bool(runs['revise']['plan']['sections'])
        and bool(runs['revise']['a8']['all_pass'])
        and bool(runs['revise']['checks'].get('requested_change_1'))
        and bool(runs['revise']['checks'].get('requested_change_2')),
        'review_only_opinion': runs['review']['case_status'] == 'delivered'
        and runs['review']['task_type'] == 'review'
        and runs['review']['deliverables'] == ['review_md']
        and bool(runs['review']['a8']['all_pass'])
        and bool(runs['review']['checks'].get('only_review_md'))
        and bool(runs['review']['checks'].get('no_docx'))
        and bool(runs['review']['checks'].get('draft_unchanged')),
        'review_to_revise': runs['review_revise']['case_status'] == 'delivered'
        and runs['review_revise']['task_type'] == 'revise'
        and runs['review_revise']['deliverables'] == ['diff_md', 'original_md', 'revised_docx', 'task_history_md']
        and bool(runs['review_revise']['a8']['all_pass'])
        and bool(runs['review_revise']['review_context_kept'])
        and int(runs['review_revise']['review_findings_count'] or 0) > 0,
        'polish': runs['polish']['case_status'] == 'delivered'
        and runs['polish']['task_type'] == 'polish'
        and runs['polish']['deliverables'] == ['diff_md', 'original_md', 'polished_docx', 'task_history_md']
        and bool(runs['polish']['a8']['all_pass'])
        and bool(runs['polish']['checks'].get('numbers_identical'))
        and bool(runs['polish']['checks'].get('headings_identical'))
        and runs['polish']['a8'].get('normative_language_item') == 'pass',
        'review_revise_polish_chain': runs['review']['original_chars'] == runs['review_revise']['original_chars']
        and runs['review_revise']['final_chars'] == runs['polish']['original_chars'],
    }
    tests = {
        'focused': _test_tail('tests-focused.txt'),
        'writing': _test_tail('writing-tests.txt'),
        'full': _test_tail('check-full.txt'),
    }
    tests['all_ok'] = bool(
        tests['focused']['exit_ok']
        and tests['writing']['exit_ok']
        and tests['full']['exit_ok']
        and 36 in tests['focused']['passed_runs']
        and 171 in tests['writing']['passed_runs']
        and 1154 in tests['full']['passed_runs']
        and 102 in tests['full']['passed_runs']
    )
    checks['tests'] = tests['all_ok']
    payload = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'checks': checks,
        'runs': runs,
        'chain': {
            'review_original_chars': runs['review']['original_chars'],
            'review_revise_original_chars': runs['review_revise']['original_chars'],
            'review_revise_final_chars': runs['review_revise']['final_chars'],
            'polish_original_chars': runs['polish']['original_chars'],
            'polish_final_chars': runs['polish']['final_chars'],
        },
        'attempts': attempts,
        'tests': tests,
        'production': {
            'deployed': False,
            'restarted': False,
            'main_pid': 863785,
            'active_enter': '2026-12-24 21:35:07 CST',
            'version': '1.6.6',
            'note': '本轮只在隔离 dev（18765）运行；生产进程未重启，/api/version 读取工作树 HEAD 显示 24bce31 不代表已加载本轮代码。',
        },
    }
    (HERE / 'matrix.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'ok': all(checks.values()), 'checks': checks, 'runs': list(runs), 'attempts': [row['name'] for row in attempts], 'tests': tests}, ensure_ascii=False, indent=2))
    return 0 if all(checks.values()) else 2


if __name__ == '__main__':
    raise SystemExit(main())
