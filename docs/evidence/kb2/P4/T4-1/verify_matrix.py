#!/usr/bin/env python3
"""T4-1 汇总核对：三份真实材料、路由、工具、A1–A8、交付物与耗时。"""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document

HERE = Path(__file__).resolve().parent
CASES = {
    'ehs_notice': ['gongwen', 'ehs-expert', 'writing-task'],
    'computer_paper': ['lunwen', 'computer-expert', 'writing-task'],
    'tech_spec': ['guifan', 'computer-expert', 'writing-task'],
}
ROLES = ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8']


def _docx_info(path: Path) -> dict:
    document = Document(str(path))
    paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    return {
        'paragraphs': len(paragraphs),
        'tables': len(document.tables),
        'opening': paragraphs[:6],
    }


def main() -> int:
    out = {}
    all_ok = True
    for name, expected in CASES.items():
        run = HERE / 'runs' / name
        summary = json.loads((run / 'summary.json').read_text(encoding='utf-8'))
        case = json.loads((run / 'case.json').read_text(encoding='utf-8'))
        route_ids = [row.get('id') for row in (summary.get('route') or {}).get('skills') or []]
        role_states = (summary.get('final') or {}).get('role_states') or {}
        tool_snapshot = case.get('tool_snapshot') or {}
        tool_roles = tool_snapshot.get('roles') or {}
        relevant_tools = {
            role: {
                'allowed': (tool_roles.get(role) or {}).get('allowed'),
                'satisfied': (tool_roles.get(role) or {}).get('satisfied'),
                'denied': (tool_roles.get(role) or {}).get('denied'),
            }
            for role in ('initial', 'detailed', 'revise')
        }
        docx_file = next((run / f for f in [p.name for p in run.glob('artifact-*.docx')]), None)
        docx_info = _docx_info(docx_file) if docx_file else {}
        case_status = str(case.get('status') or '')
        final_status = str((summary.get('final') or {}).get('status') or '')
        checks = {
            'route_ids': route_ids == expected,
            'route_reasons': all(bool(r.get('reason')) and r.get('confidence') is not None for r in (summary.get('route') or {}).get('skills') or []),
            'awaiting_confirm_seen': bool((summary.get('checks') or {}).get('prep_status_awaiting_before_confirm')),
            'all_eight_roles_completed': all(role_states.get(role) == 'completed' for role in ROLES),
            'delivered': final_status == 'completed' and case_status == 'delivered',
            'five_deliverables': len((case.get('deliverables') or {})) == 5,
            'docx_valid': bool(docx_info.get('paragraphs')),
            'domain_tools_ready': all(not (relevant_tools.get(role) or {}).get('denied') for role in ('initial', 'detailed', 'revise')),
            'tool_roles_have_search_tools': all(
                {'kb_search', 'web_search'}.issubset(set((relevant_tools.get(role) or {}).get('allowed') or []))
                for role in ('initial', 'detailed', 'revise')
            ),
        }
        passed = all(checks.values())
        all_ok = all_ok and passed
        out[name] = {
            'passed': passed,
            'checks': checks,
            'session_id': summary.get('session_id'),
            'case_id': (summary.get('final') or {}).get('case_id'),
            'material': (summary.get('material') or {}).get('name'),
            'route': {
                'ids': route_ids,
                'path': (summary.get('route') or {}).get('path'),
                'model': (summary.get('route') or {}).get('model'),
                'skills': (summary.get('route') or {}).get('skills'),
            },
            'skill_injection': (case.get('skill_injection') or {}).get('ids'),
            'review_checklist_sources': {
                key: (case.get('review_checklist') or {}).get(key)
                for key in ('writing', 'domain')
            },
            'tool_roles': relevant_tools,
            'final': summary.get('final'),
            'case_status': case_status,
            'elapsed_s': {
                'prep': summary.get('prep_elapsed_s'),
                'confirm': summary.get('confirm_elapsed_s'),
                'total': summary.get('total_elapsed_s'),
            },
            'outputs': summary.get('outputs'),
            'docx': docx_info,
            'prep_evidence_summary': ((case.get('prep') or {}).get('evidence') or {}).get('summary'),
            'route_materials': len((case.get('route') or {}).get('materials') or []),
            'libs_used': (case.get('route') or {}).get('libs_used'),
            'audit_row_count': len((case.get('audit') or {}).get('rows') or []),
        }
    result = {
        'ok': all_ok,
        'environment': 'dev 18765 · 数据副本 kb-next-dev/kb-root/data · 未部署生产',
        'cases': out,
        'totals': {
            'cases': len(out),
            'passed': sum(1 for item in out.values() if item['passed']),
            'actual_model_seconds': round(sum(item['elapsed_s']['total'] for item in out.values()), 2),
        },
    }
    (HERE / 'matrix.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'ok': all_ok, 'cases': {k: v['passed'] for k, v in out.items()}, 'totals': result['totals']}, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
