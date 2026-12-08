#!/usr/bin/env python3
"""memory-wiki 工具集: wiki_ingest / wiki_search / wiki_get"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
import rag_utils as ru


def wiki_ingest(path):
    """入库文件或目录"""
    import doc_pipeline
    real = os.path.realpath(os.path.abspath(path))
    if not (real == os.path.realpath(config.SOURCES_DIR) or
            real.startswith(os.path.realpath(config.SOURCES_DIR) + os.sep)):
        raise ValueError('路径必须位于 sources/ 内')
    if os.path.isdir(real):
        return doc_pipeline.ingest_dir(real)
    return doc_pipeline.ingest_file(real)


def wiki_search(query, top_k=5):
    """检索知识库"""
    import wiki_engine
    return wiki_engine.search(query, top_k)


def wiki_get(source, max_chars=3000):
    """按来源取文档全文"""
    import wiki_engine
    if not source:
        return None
    db = wiki_engine.get_db()
    if wiki_engine.table_name() not in db.table_names():
        return None
    tbl = db.open_table(wiki_engine.table_name())
    rows = tbl.search().where(f"source = {ru.sql_quote(source)}").limit(2000).to_list()
    if not rows:
        return None
    rows.sort(key=lambda r: r.get('chunk_idx', 0))
    return '\n\n'.join(r.get('text', '') for r in rows)[:max_chars]


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("用法: tools.py ingest <path> | search <query> | get <source> | stats")
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'ingest':
        print(json.dumps(wiki_ingest(sys.argv[2]), ensure_ascii=False, indent=2))
    elif cmd == 'search':
        k = int(sys.argv[3]) if len(sys.argv) > 3 else 5
        for r in wiki_search(sys.argv[2], k):
            print(f"[{1 - r['score']:.3f}] {r['source']}")
            print(r['text'][:400].replace('\n', ' '))
            print('-' * 70)
    elif cmd == 'get':
        print(wiki_get(sys.argv[2]) or '未找到')
    elif cmd == 'stats':
        import wiki_engine
        print(json.dumps(wiki_engine.stats(), ensure_ascii=False, indent=2))
