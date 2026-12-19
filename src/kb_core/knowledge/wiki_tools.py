"""知识库 wiki 读取函数（旧根 tools.py 的纯读取部分）。"""
from __future__ import annotations

from kb_core import rag_utils as ru


def wiki_ingest(path: str):
    """旧入口保留；内容解析/入库 worker 不在第 3 步迁移范围内。"""
    raise RuntimeError("wiki_ingest 的解析/入库 worker 尚未迁入 kb_core")


def wiki_search(query: str, top_k: int = 5):
    from kb_core import wiki_engine
    return wiki_engine.search(query, top_k)


def wiki_get(source: str, max_chars: int = 3000):
    if not source:
        return None
    from kb_core import wiki_engine
    db = wiki_engine.get_db()
    if wiki_engine.table_name() not in db.table_names():
        return None
    table = db.open_table(wiki_engine.table_name())
    rows = (table.search().where(f"source = {ru.sql_quote(source)}")
            .limit(2000).to_list())
    if not rows:
        return None
    rows.sort(key=lambda r: r.get("chunk_idx", 0))
    return "\n\n".join(r.get("text", "") for r in rows)[:max_chars]


__all__ = ["wiki_ingest", "wiki_search", "wiki_get"]
