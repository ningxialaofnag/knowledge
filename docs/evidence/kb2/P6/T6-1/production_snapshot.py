#!/usr/bin/env python3
"""T6-1 生产只读快照：数据完整性、接口、服务/端口。

只发 GET 请求，不写生产数据、不改服务；凭据只记录数量/适配器，不输出 token。
用法：KB_BASE=http://127.0.0.1:8765 KB_DATA_DIR=... ./venv/bin/python production_snapshot.py <out.json>
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[5]
BASE = 'http://127.0.0.1:8765'
DATA_DIR = ROOT / 'data'
PRODUCT_DB = DATA_DIR / 'product' / 'langbot.db'
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'production.json'


def get(path: str, **params):
    response = requests.get(BASE + path, params=params, timeout=300)
    response.raise_for_status()
    return response.json()


def listeners() -> list[str]:
    proc = subprocess.run(['bash', '-lc', 'ss -ltnp 2>/dev/null'], capture_output=True, text=True, check=False)
    rows = []
    for line in proc.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5:
            rows.append(' '.join(parts[:5]))
    return rows


def main() -> int:
    health = get('/healthz')
    about = get('/api/about')
    version = get('/api/version')
    product = get('/api/product/status')
    stats = get('/api/stats')
    overview = get('/api/knowledge/overview')
    docs = get('/api/docs', limit=5)
    search = get('/api/search', q='冬季安全生产培训', k=3, slim=1)
    search2 = get('/api/search', q='网络安全等级保护', k=3, slim=1)
    pages = get('/api/kpages', limit=2)
    nebula = get('/api/nebula/meta')
    classify = get('/api/classify/status')
    classify_health = get('/api/classify/health')
    wps = get('/api/wps/status')
    skills = get('/api/skills')
    services = {}
    for unit in ('kb-api', 'kb-app-legacy', 'kb-next', 'kb-next-gw'):
        proc = subprocess.run(['systemctl', 'is-active', unit], capture_output=True, text=True, check=False)
        services[unit] = proc.stdout.strip()
    graph_file = json.loads((DATA_DIR / 'graph.json').read_text(encoding='utf-8'))
    bm25_meta = json.loads((DATA_DIR / 'bm25_fast' / 'meta.json').read_text(encoding='utf-8'))
    kpage_files = sorted((DATA_DIR / 'knowledge_pages').glob('*.json'))
    lancedb = sorted(path.name for path in (DATA_DIR / 'lancedb').glob('*.lance'))
    db_counts = {}
    bots = []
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
    rows = skills.get('skills') or []
    counts = stats.get('doc_status') or {}
    out = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'base': BASE,
        'health': {k: health.get(k) for k in ('code', 'knowledge_ready', 'msg')},
        'about': {k: about.get(k) for k in ('edition', 'product', 'version', 'commit', 'license')},
        'version': version,
        'product_status': product,
        'services': services,
        'listeners': listeners(),
        'stats': {k: stats.get(k) for k in ('docs', 'workdocs', 'chunks', 'nodes', 'edges', 'kpages')},
        'doc_counts': counts,
        'overview': {
            'docs': overview.get('docs'),
            'chunks': overview.get('chunks'),
            'nodes': overview.get('nodes'),
            'edges': overview.get('edges'),
            'kpages': overview.get('kpages'),
            'vector_chunks': (overview.get('vector') or {}).get('chunks'),
            'index_sources': overview.get('index_sources'),
        },
        'files': {
            'bm25_n': bm25_meta.get('n'),
            'bm25_lag_chunks': int(stats.get('chunks') or 0) - int(bm25_meta.get('n') or 0),
            'bm25_built_at': (json.loads((DATA_DIR / 'bm25_fast' / 'stamp.json').read_text(encoding='utf-8'))
                              if (DATA_DIR / 'bm25_fast' / 'stamp.json').is_file() else {}),
            'graph_nodes': len(graph_file.get('nodes') or {}),
            'graph_edges': len(graph_file.get('edges') or []),
            'kpage_files': len(kpage_files),
            'lancedb': lancedb,
            'product_db_exists': PRODUCT_DB.is_file(),
        },
        'db_counts': db_counts,
        'bots': bots,
        'docs': {
            'total': docs.get('total'),
            'counts': docs.get('counts'),
            'sample': [
                {k: row.get(k) for k in ('path', 'name', 'ext', 'status')}
                for row in (docs.get('list') or [])
            ],
        },
        'search': {
            'index_size': search.get('index_size'),
            'mode': search.get('mode'),
            'results': [
                {'source': row.get('source'), 'matched': row.get('matched'), 'score': row.get('score')}
                for row in (search.get('results') or [])
            ],
            'network_grade_query': {
                'count': search2.get('count'),
                'sources': [row.get('source') for row in (search2.get('results') or [])],
            },
        },
        'kpages': {
            'all_total': pages.get('all_total'),
            'sample': [{'id': row.get('id'), 'category': row.get('category')} for row in (pages.get('pages') or [])],
        },
        'nebula': {k: nebula.get(k) for k in ('docs', 'total_nodes', 'total_edges', 'shown_nodes', 'shown_links')},
        'classify': {
            'ready': classify_health.get('ready'),
            'galaxies': classify_health.get('galaxies'),
            'business_docs': classify_health.get('business_docs'),
            'dialogue_docs': classify_health.get('dialogue_docs'),
            'built': (classify.get('current') or {}).get('built'),
        },
        'wps': {
            'auth': wps.get('auth'),
            'config': wps.get('config'),
            'counts': (wps.get('sync') or {}).get('counts'),
        },
        'skills': {
            'count': len(rows),
            'by_kind': {
                kind: sorted(str(row.get('id')) for row in rows if row.get('kind') == kind)
                for kind in ('writing', 'task', 'domain')
            },
            'all_enabled': all(bool(row.get('enabled')) for row in rows),
            'legacy_ids': {
                str(row.get('id')): row.get('legacy_id')
                for row in rows if str(row.get('legacy_id') or '')
            },
        },
    }
    checks = {
        'health_ok': out['health'].get('code') == 0 and out['health'].get('knowledge_ready'),
        'services_active': all(value == 'active' for value in services.values()),
        'docs_empty': None,
        'stats_docs_eq_counts_sum': int(stats.get('docs') or 0) == sum(int(v or 0) for v in counts.values()),
        'chunks_eq_overview': int(stats.get('chunks') or 0) == int((overview.get('vector') or {}).get('chunks') or 0),
        'graph_match': int(stats.get('nodes') or 0) == len(graph_file.get('nodes') or {})
        and int(stats.get('edges') or 0) == len(graph_file.get('edges') or []),
        'kpages_match': int(stats.get('kpages') or 0) == len(kpage_files),
        'bm25_eq_search': int(bm25_meta.get('n') or 0) == int(search.get('index_size') or 0),
        'bm25_lag_bounded': 0 <= int(stats.get('chunks') or 0) - int(bm25_meta.get('n') or 0) <= 2000,
        'lancedb_present': 'documents.lance' in lancedb,
        'search_hits': bool(search.get('results')) and search.get('mode') == 'hybrid',
        'search_known_material': '冬季安全生产培训' in '\n'.join(
            str(row.get('source') or '') for row in (search.get('results') or [])
        ),
        'second_query_hits': bool(search2.get('results')),
        'kpages_list': bool(pages.get('pages')),
        'nebula_match': int(nebula.get('total_nodes') or 0) == int(stats.get('nodes') or 0)
        and int(nebula.get('total_edges') or 0) == int(stats.get('edges') or 0),
        'classify_ready': bool(classify_health.get('ready')),
        'wps_authorized': (wps.get('auth') or {}).get('state') == 'authorized',
        'bots_one_wechat': len(bots) == 1 and bots[0].get('adapter') == 'openclaw-weixin',
        'skills_22': len(rows) == 22,
        'skills_all_enabled': all(bool(row.get('enabled')) for row in rows),
    }
    checks.pop('docs_empty', None)
    out['checks'] = checks
    out['all'] = all(bool(value) for value in checks.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    print('RESULT:', 'PASS' if out['all'] else 'FAIL', '->', OUT)
    return 0 if out['all'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
