"""图谱兼容读取：供旧星云/星图数据模块使用的最小 ``app`` 替身。"""

from __future__ import annotations

import time

from kb_core import stats as kb_stats
from kb_core.knowledge import wiki_compiler

_cache = {'key': None, 'graph': None, 'at': 0.0}


def get_graph() -> dict:
    now = time.time()
    if _cache['graph'] is not None and now - _cache['at'] < 10:
        return _cache['graph']
    graph = wiki_compiler.load_graph() or {'nodes': {}, 'edges': []}
    _cache.update(key=(len(graph.get('nodes') or {}), len(graph.get('edges') or [])), graph=graph, at=now)
    return graph


def get_all_stats() -> dict:
    inv = kb_stats.inventory()
    vector = kb_stats.vector_stats()
    graph = get_graph()
    return {
        'docs': int(inv.get('total') or 0),
        'workdocs': int(inv.get('total') or 0),
        'index_sources': int(vector.get('sources') or 0),
        'chunks': int(vector.get('chunks') or 0),
        'nodes': len(graph.get('nodes') or {}),
        'edges': len(graph.get('edges') or []),
    }
