#!/usr/bin/env python3
"""T6-1 整座中枢 2.0 全量验收探针（隔离 dev）。

只读 dev（18765）的对外接口与数据副本；模板生成写到本目录 artifacts/templates。
不写生产数据、不改服务、不新增端口。
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path

import requests
from docx import Document
from docx.enum.text import WD_LINE_SPACING

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
KB_SRC = ROOT / 'kb-next' / 'src'
BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
DATA_DIR = Path(os.environ.get('KB_DATA_DIR', ROOT / 'kb-next-dev' / 'kb-root' / 'data'))
PRODUCT_DB = DATA_DIR / 'product' / 'langbot.db'
RUNTIME = HERE / '_runtime'
TEMPLATES_DIR = HERE / 'artifacts' / 'templates'

# 模板生成进程内必须钉死隔离根，避免落到生产输出目录。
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
NEW_2 = ['power-expert', 'engineering-expert']
CORE_24 = LEGACY_13 + EXTENSION_9 + NEW_2
REQUIRED_TEMPLATES = ['baogao', 'biaoshu', 'biaozhun', 'fangan', 'gongwen', 'guifan', 'zhaobiao', 'zhidu']
PREWRITE_SESSIONS = {
    'write': 'd3b89b75-16fa-4ad5-b0f2-6a66cbc86047',
    'review_polish': '20321c53-84bb-4a6a-b72c-4ed5dbfd8b65',
}
SEARCH_QUERIES = ['冬季安全生产培训', '网络安全等级保护', '实时数据接入']


def get(path: str, **params):
    response = requests.get(BASE + path, params=params, timeout=120)
    response.raise_for_status()
    return response.json()


def _text_ok(value) -> bool:
    return bool(str(value or '').strip())


def check_system() -> tuple[dict, dict]:
    health = get('/healthz')
    health_api = get('/api/health')
    about = get('/api/about')
    version = get('/api/version')
    product = get('/api/product/status')
    services = {}
    for unit in ('kb-api', 'kb-app-legacy', 'kb-next', 'kb-next-gw'):
        proc = subprocess.run(
            ['systemctl', 'is-active', unit],
            capture_output=True, text=True, check=False, timeout=10,
        )
        services[unit] = proc.stdout.strip()
    ports = {}
    for port in (8765, 8770, 8766, 18765):
        proc = subprocess.run(
            ['bash', '-lc', f"ss -ltnp 2>/dev/null | grep -E ':{port}\\b' | head -3"],
            capture_output=True, text=True, check=False, timeout=10,
        )
        ports[str(port)] = proc.stdout.strip()
    checks = {
        'healthz_ok': bool(health.get('code') == 0 and health.get('knowledge_ready')),
        'health_ok': health_api.get('status') == 'ok',
        'about_ok': bool(about.get('ok')),
        'version_ok': bool(version.get('ok')),
        'profile_dev': version.get('profile') == 'dev',
        'product_capabilities': all(
            bool((product.get('capabilities') or {}).get(key))
            for key in ('agent', 'channels', 'knowledge', 'writing')
        ),
        'four_services_active': all(value == 'active' for value in services.values()),
        'ports_8765_8770_8766_listening': all(
            bool(ports.get(str(port))) for port in (8765, 8770, 8766)
        ),
        'dev_18765_listening': bool(ports.get('18765')),
    }
    detail = {
        'services': services,
        'ports_raw': ports,
        'about': {
            key: about.get(key)
            for key in ('edition', 'product', 'version', 'commit', 'license', 'upstream')
        },
        'version': version,
        'health': {key: health.get(key) for key in ('code', 'knowledge_ready', 'msg')},
    }
    return checks, detail


def check_data() -> tuple[dict, dict]:
    stats = get('/api/stats')
    overview = get('/api/knowledge/overview')
    docs = get('/api/docs', limit=5)
    search = get('/api/search', q='冬季安全生产培训', k=2, slim=1)
    graph_file = json.loads((DATA_DIR / 'graph.json').read_text(encoding='utf-8'))
    bm25_meta = json.loads((DATA_DIR / 'bm25_fast' / 'meta.json').read_text(encoding='utf-8'))
    kpage_files = sorted((DATA_DIR / 'knowledge_pages').glob('*.json'))
    lancedb = sorted(path.name for path in (DATA_DIR / 'lancedb').glob('*.lance'))
    bm25_files = sorted(path.name for path in (DATA_DIR / 'bm25_fast').glob('*'))
    db_counts = {}
    bots = []
    if PRODUCT_DB.is_file():
        con = sqlite3.connect(f'file:{PRODUCT_DB}?mode=ro', uri=True)
        try:
            for table in (
                'kbx_skill_meta', 'kbx_skill_install', 'kbx_skill_version', 'kbx_skill_alias',
                'kbx_skill_settings', 'kbx_audit_log', 'kbx_writing_state', 'product_conversations',
            ):
                db_counts[table] = con.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
            cols = [row[1] for row in con.execute('PRAGMA table_info(bots)')]
            for row in con.execute('SELECT * FROM bots'):
                data = dict(zip(cols, row))
                bots.append({
                    'name': data.get('name'),
                    'adapter': data.get('adapter'),
                    'enable': data.get('enable'),
                    'uuid': data.get('uuid'),
                })
        finally:
            con.close()
    counts = stats.get('doc_status') or {}
    total_counts = sum(int(value or 0) for value in counts.values())
    graph_nodes = len(graph_file.get('nodes') or {})
    graph_edges = len(graph_file.get('edges') or [])
    checks = {
        'stats_docs_eq_counts_sum': int(stats.get('docs') or 0) == total_counts,
        'stats_chunks_eq_overview': int(stats.get('chunks') or 0) == int(
            ((overview.get('vector') or {}).get('chunks')) or 0
        ),
        'stats_nodes_eq_graph': int(stats.get('nodes') or 0) == graph_nodes,
        'stats_edges_eq_graph': int(stats.get('edges') or 0) == graph_edges,
        'stats_kpages_eq_files': int(stats.get('kpages') or 0) == len(kpage_files),
        'bm25_index_matches_search': int(bm25_meta.get('n') or 0) == int(search.get('index_size') or 0),
        'bm25_files_complete': all(
            name in bm25_files
            for name in ('data.npy', 'doclen.npy', 'idf.npy', 'indices.npy', 'indptr.npy', 'meta.json', 'vocab.json')
        ),
        'lancedb_present': 'documents.lance' in lancedb,
        'docs_list_ok': int(docs.get('total') or 0) > 0 and bool(docs.get('list')),
        'docs_rows_have_fields': all(
            _text_ok(row.get('path')) and _text_ok(row.get('name'))
            for row in (docs.get('list') or [])[:5]
        ),
        'channels_single_wechat': len(bots) == 1
        and bots[0].get('adapter') == 'openclaw-weixin' and int(bots[0].get('enable') or 0) == 1,
    }
    detail = {
        'stats': {
            key: stats.get(key)
            for key in ('docs', 'workdocs', 'chunks', 'nodes', 'edges', 'kpages', 'kpage_covered')
        },
        'doc_counts': counts,
        'files': {
            'bm25_n': bm25_meta.get('n'),
            'bm25_files': bm25_files,
            'graph_nodes': graph_nodes,
            'graph_edges': graph_edges,
            'kpage_files': len(kpage_files),
            'lancedb': lancedb,
            'product_db_exists': PRODUCT_DB.is_file(),
        },
        'search_index_size': search.get('index_size'),
        'db_counts': db_counts,
        'bots': bots,
        'docs_sample': [
            {key: row.get(key) for key in ('path', 'name', 'ext', 'status')}
            for row in (docs.get('list') or [])[:5]
        ],
    }
    return checks, detail


def check_search() -> tuple[dict, dict]:
    detail_rows = []
    all_ok = True
    for query in SEARCH_QUERIES:
        meta = get('/api/search', q=query, k=5)
        rows = meta.get('results') or []
        ok = bool(
            meta.get('ok') and rows
            and meta.get('mode') == 'hybrid'
            and all(_text_ok(row.get('source')) and _text_ok(row.get('text')) for row in rows)
        )
        if query == SEARCH_QUERIES[0]:
            sources = '\n'.join(str(row.get('source') or '') for row in rows)
            ok = ok and ('2026年冬季安全生产培训安排' in sources or '冬季安全生产' in sources)
        all_ok = all_ok and ok
        detail_rows.append({
            'query': query,
            'ok': ok,
            'mode': meta.get('mode'),
            'count': meta.get('count'),
            'elapsed_ms': meta.get('elapsed_ms'),
            'index_size': meta.get('index_size'),
            'sources': [row.get('source') for row in rows],
            'matched': [row.get('matched') for row in rows],
            'top_text': str((rows[0] or {}).get('text') or '')[:160] if rows else '',
        })
    first = get('/api/search', q=SEARCH_QUERIES[0], k=2, slim=1)
    source = str(((first.get('results') or [{}])[0]).get('source') or '')
    content = get('/api/get', source=source, max_chars=500) if source else {}
    checks = {
        'three_queries_hybrid_hits': all_ok,
        'get_by_source': bool(content.get('ok')) and _text_ok(content.get('content')),
    }
    detail = {
        'queries': detail_rows,
        'get': {
            'source': source,
            'chars': content.get('chars'),
            'preview': str(content.get('content') or '')[:200],
        },
    }
    return checks, detail


def check_knowledge_views() -> tuple[dict, dict]:
    stats = get('/api/stats')
    pages = get('/api/kpages', limit=3)
    page_rows = pages.get('pages') or []
    page_detail = {}
    if page_rows:
        page_id = str(page_rows[0].get('id') or '')
        page_detail = get('/api/kpages/' + urllib.parse.quote(page_id, safe='')) if page_id else {}
    nebula_meta = get('/api/nebula/meta')
    nebula_search = get('/api/nebula/search', q='安全生产')
    topics = get('/api/topics')
    evaluation = get('/api/eval')
    classify = get('/api/classify/status')
    classify_health = get('/api/classify/health')
    wps = get('/api/wps/status')
    checks = {
        'kpages_list_ok': bool(page_rows) and int(pages.get('all_total') or 0) == int(stats.get('kpages') or 0),
        'kpage_detail_ok': bool(page_detail.get('ok')) and bool((page_detail.get('page') or {}).get('id')),
        'nebula_meta_counts': int(nebula_meta.get('total_nodes') or 0) == int(stats.get('nodes') or 0)
        and int(nebula_meta.get('total_edges') or 0) == int(stats.get('edges') or 0),
        'nebula_search_hits': bool(nebula_search.get('items')),
        'topics_ok': bool(topics.get('topics')),
        'eval_ok': bool(evaluation.get('metrics')),
        'classify_ready': bool(classify_health.get('ready'))
        and bool((classify.get('current') or {}).get('galaxies')),
        'classify_galaxies': int(classify_health.get('galaxies') or 0) > 0,
        'wps_authorized': (wps.get('auth') or {}).get('state') == 'authorized'
        and bool((wps.get('auth') or {}).get('installed')),
        'wps_sync_files': int(((wps.get('sync') or {}).get('counts') or {}).get('files') or 0) > 0,
    }
    detail = {
        'kpages': {
            'all_total': pages.get('all_total'),
            'categories': pages.get('categories'),
            'sample': [
                {'id': row.get('id'), 'category': row.get('category'), 'chars': row.get('chars')}
                for row in page_rows
            ],
            'detail_page': (page_detail.get('page') or {}).get('id'),
        },
        'nebula': {
            'meta': {key: nebula_meta.get(key) for key in ('docs', 'total_nodes', 'total_edges', 'shown_nodes', 'shown_links')},
            'search_items': len(nebula_search.get('items') or []),
            'top': str(((nebula_search.get('items') or [{}])[0]).get('id') or ''),
        },
        'topics': {'count': len(topics.get('topics') or [])},
        'eval': {
            'docs': evaluation.get('docs'),
            'kpages': evaluation.get('kpages'),
            'edges': evaluation.get('edges'),
            'grade': evaluation.get('grade'),
            'metric_count': len(evaluation.get('metrics') or []),
        },
        'classify': {
            'ready': classify_health.get('ready'),
            'galaxies': classify_health.get('galaxies'),
            'business_docs': classify_health.get('business_docs'),
            'dialogue_docs': classify_health.get('dialogue_docs'),
            'built': (classify.get('current') or {}).get('built'),
        },
        'wps': {
            'auth': wps.get('auth'),
            'config': (wps.get('config') or {}),
            'counts': (wps.get('sync') or {}).get('counts'),
        },
    }
    return checks, detail


def check_settings() -> tuple[dict, dict]:
    settings = get('/api/settings/status')
    config = get('/api/config')
    skills = get('/api/skills')
    extensions = get('/api/product/settings/extensions')
    rows = skills.get('skills') or []
    by_id = {str(row.get('id') or ''): row for row in rows}
    kinds = {}
    for row in rows:
        kinds.setdefault(str(row.get('kind') or ''), []).append(str(row.get('id') or ''))
    checks = {
        'settings_status_ok': bool(settings.get('ok')),
        'settings_inventory_matches': int((settings.get('inventory') or {}).get('total') or 0)
        == int((get('/api/stats')).get('docs') or 0),
        'config_ok': bool(config.get('ai')) and bool(config.get('graph')),
        'skills_total_24': len(rows) == 24,
        'skills_all_core_present': all(name in by_id for name in CORE_24),
        'skills_all_enabled': all(bool(row.get('enabled')) for row in rows),
        'skills_legacy_ids_kept': all(
            bool(str((by_id.get(name) or {}).get('legacy_id') or '')) for name in LEGACY_13
        ) and str((by_id.get('capital-21c') or {}).get('legacy_id') or '') == '21世纪资本论',
        'skills_metadata_complete': all(
            _text_ok(row.get('name')) and _text_ok(row.get('summary') or row.get('purpose'))
            for row in rows
        ),
        'skills_kind_counts': (
            len(kinds.get('writing') or []) == 13
            and len(kinds.get('task') or []) == 6
            and len(kinds.get('domain') or []) == 5
        ),
        'extensions_ok': bool(extensions.get('ok')),
        'extensions_skills_24': len(extensions.get('skills') or []) == 24,
        'extensions_plugin_runtime': bool(
            (extensions.get('plugin_runtime') or {}).get('connected')
        ),
    }
    detail = {
        'settings': {
            'config_saved_at': settings.get('config_saved_at'),
            'inventory': settings.get('inventory'),
            'kpages': settings.get('kpages'),
            'graph': settings.get('graph'),
            'services': settings.get('services'),
            'effects': len(settings.get('effects') or {}),
        },
        'skills': {
            'count': len(rows),
            'by_kind': {key: sorted(value) for key, value in kinds.items()},
            'ids': sorted(by_id),
            'legacy_ids': {name: (by_id.get(name) or {}).get('legacy_id') for name in LEGACY_13},
        },
        'extensions': {
            'plugin_runtime': extensions.get('plugin_runtime'),
            'plugin_runtime_enabled': extensions.get('plugin_runtime_enabled'),
            'plugins': len(extensions.get('plugins') or []),
            'catalog': len(extensions.get('catalog') or []),
            'skills': len(extensions.get('skills') or []),
            'skill_settings': extensions.get('skill_settings'),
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
    for tid in ids:
        tpl = templates[tid]
        headings = _section_headings(tpl)
        contents = {
            heading: [
                f'{heading}：这是 T6-1 模板回归的正文段落，用于验证章节完整、版式可生成。',
                '文档不引用外部事实，仅检查 Word 生成链路与章节/样式结构。',
            ]
            for heading in headings
        }
        result = doc_from_template(
            tid,
            f'T6-1 模板回归：{tpl.get("name") or tid}',
            contents,
            author='知识中枢回归',
            date_text='2026年12月25日',
        )
        out_line = result.splitlines()[0]
        out_path = Path(out_line.split('：', 1)[1]) if '：' in out_line else Path('')
        if not out_path.is_file():
            detail['templates'][tid] = {'error': 'not generated', 'result': result}
            checks[f'generated_{tid}'] = False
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
            headings_text = [p.text.strip() for p in para_list]
            idx = next((i for i, value in enumerate(headings_text) if value.startswith('一、发文缘由')), None)
            body = para_list[idx + 1] if idx is not None and idx + 1 < len(para_list) else None
            title = doc.paragraphs[0] if doc.paragraphs else None
            section = doc.sections[0]
            title_run = title.runs[0] if title and title.runs else None
            body_run = body.runs[0] if body and body.runs else None
            row['gongwen_layout'] = {
                'title_font': title_run.font.name if title_run else None,
                'title_pt': title_run.font.size.pt if title_run and title_run.font.size else None,
                'title_bold': title_run.bold if title_run else None,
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
        checks[f'generated_{tid}'] = not missing and len(paragraphs) >= 2
        detail['templates'][tid] = row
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
    return checks, detail


def main() -> int:
    report = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'base': BASE,
        'data_dir': str(DATA_DIR),
        'checks': {},
        'detail': {},
    }
    for name, func in (
        ('system', check_system),
        ('data', check_data),
        ('search', check_search),
        ('knowledge_views', check_knowledge_views),
        ('settings', check_settings),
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
    out = HERE / 'acceptance.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('RESULT:', 'PASS' if report['all'] else 'FAIL', '->', out)
    return 0 if report['all'] else 1


if __name__ == '__main__':
    sys.exit(main())
