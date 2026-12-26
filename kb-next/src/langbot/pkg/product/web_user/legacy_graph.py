"""图谱兼容读取：供旧星云/星图数据模块使用的最小 ``app`` 替身。"""

from __future__ import annotations

import os
import time

from kb_core import stats as kb_stats
from kb_core.knowledge import wiki_compiler

_cache = {'key': None, 'graph': None, 'at': 0.0, 'file_key': None}


def _graph_file_key():
    """graph.json 的 (mtime_ns, size)：文件被编译子进程改写时立刻重读。

    S-633：原来只凭 10 秒时间窗缓存，星云后台重算若撞进窗口会拿到旧图，
    还会把旧图当成新底稿（此时 nebula 已记下新文件键）继续缓存到 180 秒 TTL。
    """
    try:
        st = os.stat(wiki_compiler.GRAPH_FILE)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def get_graph() -> dict:
    now = time.time()
    file_key = _graph_file_key()
    if (_cache['graph'] is not None and now - _cache['at'] < 10
            and _cache.get('file_key') == file_key):
        return _cache['graph']
    graph = wiki_compiler.load_graph() or {'nodes': {}, 'edges': []}
    _cache.update(key=(len(graph.get('nodes') or {}), len(graph.get('edges') or [])),
                  graph=graph, at=now, file_key=file_key)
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
