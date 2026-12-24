#!/usr/bin/env python3
"""T4-3 旧功能回归：技能资产、8 套模板、检索、Word/公文版式与写前状态。

只读隔离 dev（默认 18765）的数据；模板生成写到本目录 artifacts/templates，
不碰生产数据、不新增服务/端口。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
from docx import Document
from docx.enum.text import WD_LINE_SPACING

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
KB_SRC = ROOT / 'kb-next' / 'src'
BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
RUNTIME = HERE / '_runtime'
TEMPLATES_DIR = HERE / 'artifacts' / 'templates'

# 必须在导入 kb_core 前钉死隔离根，避免模板工具落到生产输出目录。
os.environ['KB_ROOT'] = str(RUNTIME / 'kb-root')
os.environ['KB_DATA_DIR'] = str(RUNTIME / 'kb-root' / 'data')
os.environ['KB_SOURCES_DIR'] = str(RUNTIME / 'kb-root' / 'sources')
os.environ['KB_OUTPUT_DIR'] = str(TEMPLATES_DIR)
os.environ['LANGBOT_DATA_ROOT'] = str(RUNTIME / 'kb-root' / 'data' / 'product')

TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
for key in ('KB_ROOT', 'KB_DATA_DIR', 'KB_SOURCES_DIR', 'KB_OUTPUT_DIR', 'LANGBOT_DATA_ROOT'):
    Path(os.environ[key]).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(KB_SRC))

from kb_core.tools.doc_template import (  # noqa: E402
    doc_from_template,
    load_templates,
    outline_text,
)

LEGACY_13 = [
    'biaoshu', 'capital-21c', 'excel', 'fangan', 'gongwen', 'grilling', 'guifan',
    'jiancha', 'jishu-wendang', 'lunwen', 'ppt', 'zhaobiao', 'zhidu',
]
EXTENSION_9 = [
    'writing-task', 'revise-task', 'review-task', 'polish-task',
    'ehs-expert', 'computer-expert', 'legal-finance-expert', 'xiaoshuo', 'shige',
]
REQUIRED_TEMPLATES = ['baogao', 'biaoshu', 'biaozhun', 'fangan', 'gongwen', 'guifan', 'zhaobiao', 'zhidu']
PREWRITE_SESSIONS = {
    'revise': 'd3b89b75-16fa-4ad5-b0f2-6a66cbc86047',
    'review_polish': '20321c53-84bb-4a6a-b72c-4ed5dbfd8b65',
}


def get(path: str, **params):
    response = requests.get(BASE + path, params=params, timeout=120)
    response.raise_for_status()
    return response.json()


def check_skills() -> tuple[dict, dict]:
    payload = get('/api/skills')
    rows = payload.get('skills') or []
    by_id = {str(row.get('id') or ''): row for row in rows}
    names = sorted(by_id)
    field_missing = [
        row['id'] for row in rows
        if not str(row.get('name') or '').strip()
        or not str(row.get('summary') or row.get('purpose') or '').strip()
    ]
    checks = {
        'ok': bool(payload.get('ok')),
        'total_22': len(rows) == 22,
        'legacy_13_present': all(name in by_id for name in LEGACY_13),
        'extension_9_present': all(name in by_id for name in EXTENSION_9),
        'legacy_ids_kept': all(
            bool(str((by_id.get(name) or {}).get('legacy_id') or '')) for name in LEGACY_13
        ) and str((by_id.get('capital-21c') or {}).get('legacy_id') or '') == '21世纪资本论',
        'all_enabled': all(bool(row.get('enabled')) for row in rows),
        'metadata_complete': not field_missing,
    }
    detail = {
        'count': len(rows),
        'ids': names,
        'legacy_13': [name for name in LEGACY_13 if name in by_id],
        'extension_9': [name for name in EXTENSION_9 if name in by_id],
        'field_missing': field_missing,
        'by_kind': {
            kind: sorted(str(row.get('id')) for row in rows if row.get('kind') == kind)
            for kind in ('writing', 'domain', 'task')
        },
    }
    return checks, detail


def check_search() -> tuple[dict, dict]:
    query = '冬季安全生产培训'
    meta = get('/api/search', q=query, k=5)
    results = meta.get('results') or []
    source_text = '\n'.join(str(row.get('source') or '') for row in results)
    checks = {
        'ok': bool(meta.get('ok')),
        'has_hits': len(results) >= 1,
        'hit_known_material': '2026年冬季安全生产培训安排' in source_text or '冬季安全生产' in source_text,
        'has_source': all(str(row.get('source') or '').strip() for row in results),
        'has_text': all(str(row.get('text') or '').strip() for row in results),
        'mode_hybrid': meta.get('mode') == 'hybrid',
    }
    detail = {
        'query': meta.get('query'),
        'mode': meta.get('mode'),
        'count': meta.get('count'),
        'elapsed_ms': meta.get('elapsed_ms'),
        'index_size': meta.get('index_size'),
        'results': [
            {
                'source': row.get('source'),
                'score': row.get('score'),
                'matched': row.get('matched'),
                'exact': row.get('exact'),
                'text': str(row.get('text') or '')[:160],
            }
            for row in results
        ],
    }
    return checks, detail


def check_knowledge() -> tuple[dict, dict]:
    stats = get('/api/stats')
    docs = get('/api/docs', limit=10)
    rows = docs.get('list') or docs.get('rows') or docs.get('docs') or []
    checks = {
        'stats_ok': int(stats.get('docs') or 0) > 0 and int(stats.get('chunks') or 0) > 0,
        'graph_present': int(stats.get('nodes') or 0) > 0 and int(stats.get('edges') or 0) > 0,
        'docs_ok': int(docs.get('total') or 0) > 0 and len(rows) > 0,
        'docs_rows_have_fields': all(
            str(row.get('path') or '').strip() and str(row.get('name') or '').strip()
            for row in rows
        ),
    }
    detail = {
        'stats': {
            key: stats.get(key)
            for key in ('docs', 'workdocs', 'chunks', 'nodes', 'edges', 'kpages', 'kpage_covered')
        },
        'docs': {
            'total': docs.get('total'),
            'filtered': docs.get('filtered'),
            'counts': docs.get('counts'),
            'sample': [
                {key: row.get(key) for key in ('path', 'name', 'ext', 'status')}
                for row in rows[:5]
            ],
        },
    }
    return checks, detail


def check_prewrite() -> tuple[dict, dict]:
    checks, detail = {}, {}
    sessions = get('/api/chat/sessions', limit=30).get('sessions') or []
    listed = {str(row.get('id')) for row in sessions}
    for name, sid in PREWRITE_SESSIONS.items():
        history = get('/api/chat/history', session_id=sid)
        prep = history.get('prep') or {}
        pipeline = history.get('pipeline') or {}
        route = prep.get('route_plan') or {}
        rows_checks = {
            'ok': bool(history.get('ok')),
            'messages': len(history.get('messages') or []) >= 2,
            'prep_completed': prep.get('status') == 'completed',
            'body_written': bool(prep.get('body_written')),
            'need_brief': bool(prep.get('need_brief')),
            'route_plan_frozen': bool(route.get('frozen')),
            'route_skills': bool(route.get('skills')),
            'task_roles': bool(prep.get('task_roles')),
            'pipeline_outputs': bool(pipeline.get('outputs')),
            'session_in_recent_list': sid in listed,
        }
        checks[name] = all(rows_checks.values())
        detail[name] = {
            'session_id': sid,
            'checks': rows_checks,
            'message_count': len(history.get('messages') or []),
            'outputs': len(history.get('outputs') or []),
            'prep': {
                'status': prep.get('status'),
                'body_written': prep.get('body_written'),
                'task_package': prep.get('task_package'),
                'task_roles': prep.get('task_roles'),
                'need_brief_audience': (prep.get('need_brief') or {}).get('audience'),
                'route_frozen_at': route.get('frozen_at'),
                'route_skills': [
                    row.get('id') for row in (route.get('skills') or []) if isinstance(row, dict)
                ],
            },
            'pipeline': {
                'status': pipeline.get('status'),
                'task': pipeline.get('task'),
                'outputs': [
                    {'key': row.get('key'), 'name': row.get('name')}
                    for row in (pipeline.get('outputs') or [])[:5]
                ],
            },
        }
    checks['all_sessions_listed'] = all(
        sid in listed for sid in PREWRITE_SESSIONS.values()
    )
    return checks, detail


def _section_headings(tpl: dict) -> list[str]:
    return [str(row.get('heading') or '').strip() for row in (tpl.get('outline') or []) if row.get('heading')]


def check_templates() -> tuple[dict, dict]:
    for old in TEMPLATES_DIR.glob('*.docx'):
        old.unlink()
    templates = load_templates(force=True)
    ids = sorted(templates)
    checks = {
        'count_8': len(templates) == 8,
        'ids_exact': ids == sorted(REQUIRED_TEMPLATES),
        'all_have_outline': all(bool(_section_headings(tpl)) for tpl in templates.values()),
    }
    detail = {'ids': ids, 'templates': {}}
    generated = {}
    for tid in ids:
        tpl = templates[tid]
        headings = _section_headings(tpl)
        contents = {
            heading: [
                f'{heading}：这是 T4-3 模板回归的正文段落，用于验证章节完整、版式可生成。',
                '文档不引用外部事实，仅检查 Word 生成链路与章节/样式结构。',
            ]
            for heading in headings
        }
        result = doc_from_template(
            tid,
            f'T4-3 模板回归：{tpl.get("name") or tid}',
            contents,
            author='知识中枢回归',
            date_text='2026年12月25日',
        )
        out_line = result.splitlines()[0]
        out_path = Path(out_line.split('：', 1)[1]) if '：' in out_line else Path('')
        generated[tid] = {
            'tool_result': result,
            'path': str(out_path),
            'exists': out_path.is_file(),
        }
        if not out_path.is_file():
            detail['templates'][tid] = {'error': 'not generated', 'result': result}
            continue
        doc = Document(out_path)
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        text = '\n'.join(paragraphs)
        missing = [heading for heading in headings if heading not in text]
        row = {
            'name': tpl.get('name'),
            'style': tpl.get('style'),
            'sections': len(headings),
            'paragraphs': len(paragraphs),
            'tables': len(doc.tables),
            'missing_sections': missing,
            'headings': headings,
            'outline_preview': outline_text(tpl, with_guide=False).splitlines()[:3],
            'docx': str(out_path),
        }
        if tid == 'gongwen':
            para_list = [p for p in doc.paragraphs if p.text.strip()]
            body = None
            headings = [p.text.strip() for p in para_list]
            idx = next(
                (i for i, text in enumerate(headings) if text.startswith('一、发文缘由')),
                None,
            )
            if idx is not None and idx + 1 < len(para_list):
                body = para_list[idx + 1]
            title = doc.paragraphs[0] if doc.paragraphs else None
            section = doc.sections[0]
            title_run = (title.runs[0] if title and title.runs else None)
            body_run = (body.runs[0] if body and body.runs else None)
            row['gongwen_layout'] = {
                'title_text': title.text.strip() if title else '',
                'title_font': title_run.font.name if title_run else None,
                'title_pt': title_run.font.size.pt if title_run and title_run.font.size else None,
                'title_bold': title_run.bold if title_run else None,
                'title_align': str(title.alignment) if title else None,
                'body_font': body_run.font.name if body_run else None,
                'body_pt': body_run.font.size.pt if body_run and body_run.font.size else None,
                'line_exact': (
                    body.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
                    and body.paragraph_format.line_spacing is not None
                ),
                'line_pt': (
                    body.paragraph_format.line_spacing.pt
                    if body and body.paragraph_format.line_spacing is not None
                    and body.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
                    else None
                ),
                'indent_pt': (
                    body.paragraph_format.first_line_indent.pt
                    if body and body.paragraph_format.first_line_indent is not None
                    else None
                ),
                'margins_cm': [
                    round(section.top_margin.cm, 1),
                    round(section.bottom_margin.cm, 1),
                    round(section.left_margin.cm, 1),
                    round(section.right_margin.cm, 1),
                ],
            }
        detail['templates'][tid] = row
        checks[f'generated_{tid}'] = (
            row['exists'] if 'exists' in row else out_path.is_file()
        ) and not missing and row['paragraphs'] >= 2

    rows = [row for row in detail['templates'].values() if isinstance(row, dict)]
    checks['all_generated'] = len(rows) == 8 and all(
        row.get('docx') and Path(row['docx']).is_file() for row in rows
    )
    checks['all_sections_present'] = all(not row.get('missing_sections') for row in rows)
    g = detail['templates'].get('gongwen', {}).get('gongwen_layout') or {}
    checks['gongwen_layout'] = (
        g.get('title_font') == '方正小标宋简体'
        and g.get('title_pt') == 22
        and g.get('title_bold') is False
        and g.get('body_font') == '仿宋_GB2312'
        and g.get('body_pt') == 16
        and g.get('line_exact') is True
        and g.get('line_pt') == 28
        and g.get('indent_pt') == 32
        and g.get('margins_cm') == [3.7, 3.5, 2.8, 2.6]
    )
    detail['generated'] = generated
    return checks, detail


def main() -> int:
    report = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'base': BASE,
        'checks': {},
        'detail': {},
    }
    for name, func in (
        ('skills', check_skills),
        ('search', check_search),
        ('knowledge', check_knowledge),
        ('prewrite', check_prewrite),
        ('templates', check_templates),
    ):
        try:
            checks, detail = func()
        except Exception as exc:  # noqa: BLE001 - 证据脚本要保留失败原因
            checks, detail = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}, {}
        report['checks'][name] = all(bool(value) for value in checks.values())
        report['checks'][name + '_items'] = checks
        report['detail'][name] = detail
        print(f'{name}: {"PASS" if report["checks"][name] else "FAIL"}')
        if not report['checks'][name]:
            print(json.dumps(checks, ensure_ascii=False, indent=2))

    report['all'] = all(
        value for key, value in report['checks'].items() if not key.endswith('_items')
    )
    out = HERE / 'regression.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('RESULT:', 'PASS' if report['all'] else 'FAIL', '->', out)
    return 0 if report['all'] else 1


if __name__ == '__main__':
    sys.exit(main())
