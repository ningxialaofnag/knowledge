#!/usr/bin/env python3
"""A-50：长文档不得默认被 70 块截断；默认 0=不限，只按文本上限/显式参数约束。

用临时数据根 + 假编码器/假 LanceDB，不碰生产索引。
跑法：./venv/bin/python tests/test_chunk_cap_1212.py
末行必须是 `== CHUNK-CAP: OK ==`。
"""
import os
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix='kb-a50-')
for key, sub in {
    'RAG_DATA_DIR': 'data', 'RAG_DB_DIR': 'data/lancedb', 'RAG_WIKI_DIR': 'wiki',
    'RAG_KPAGE_DIR': 'data/knowledge_pages', 'RAG_SOURCES_DIR': 'sources',
    'RAG_WORKDOCS_DIR': 'sources/workdocs', 'RAG_OUTPUT_DIR': 'outputs',
    'RAG_INBOX_DIR': 'inbox', 'RAG_LOG_DIR': 'logs',
    'RAG_MODEL_PATH': 'models', 'RAG_ONNX_MODEL': 'models/onnx.onnx',
}.items():
    os.environ[key] = os.path.join(TMP, sub)
for sub in ('data', 'data/lancedb', 'data/knowledge_pages', 'sources/workdocs',
            'outputs', 'inbox', 'logs', 'models', 'wiki'):
    os.makedirs(os.path.join(TMP, sub), exist_ok=True)
sys.path.insert(0, BASE)

import numpy as np       # noqa: E402

import bulk_ingest as bi  # noqa: E402
import config            # noqa: E402
import rag_utils as ru   # noqa: E402
import wiki_engine as wiki  # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


class FakeEnc:
    def encode(self, parts, batch_size=8, show_progress_bar=False):
        return [np.zeros(3) for _ in parts]


class FakeTable:
    def __init__(self, rows):
        self.rows = rows

    def delete(self, where):
        pass

    def add(self, rows):
        self.rows.extend(rows)


class FakeDB:
    def __init__(self):
        self.rows = []
        self.tbl = FakeTable(self.rows)

    def table_names(self):
        return []

    def create_table(self, name, data):
        self.rows.extend(data)
        return self.tbl

    def open_table(self, name):
        return self.tbl


def main():
    args = bi.build_parser().parse_args([])
    check('默认 --max-chunks = 0（不限）', args.max_chunks == 0, args.max_chunks)
    app = bi.BulkIngest(args)
    fake_db = FakeDB()
    saved = (wiki.get_db, wiki.table_name, wiki.bump_version, wiki._invalidate_stats, ru.FileLock)

    class DummyLock:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    wiki.get_db = lambda: fake_db
    wiki.table_name = lambda: 'documents'
    wiki.bump_version = lambda: None
    wiki._invalidate_stats = lambda: None
    ru.FileLock = DummyLock
    try:
        app.get_encoder = lambda: FakeEnc()
        app.check_temp = lambda *a, **k: None
        # 100 个独立段落，每段 700 字 → chunk_text 至少 100 块。
        para = '测试段落内容。' * 100
        text = '\n\n'.join(para for _ in range(100))
        chunks = wiki.chunk_text(text, max_len=800, overlap=80)
        check('测试文本超过 70 块', len(chunks) > 70, len(chunks))
        n, truncated, total = app.ingest_text(text, '测试/长文档.txt', '.txt', {'filename': '长文档.txt'})
        check('默认不再截断（入库块数 == 总分块数）', n == total and total == len(chunks) and not truncated,
              (n, total, len(chunks), truncated))
        check('入库行数完整（>70 全部落库）', len(fake_db.rows) == total and total > 70,
              (len(fake_db.rows), total))
        check('meta 不含 truncated 标记',
              all('"truncated": true' not in str(r.get('meta')) for r in fake_db.rows))
        # 显式 --max-chunks 仍可作为应急硬上限。
        app.args.max_chunks = 70
        n2, t2, total2 = app.ingest_text(text, '测试/长文档2.txt', '.txt', {'filename': '长文档2.txt'})
        check('显式 --max-chunks 70 仍可截断', t2 and n2 == 70 and total2 == len(chunks),
              (n2, total2, t2))
    finally:
        wiki.get_db, wiki.table_name, wiki.bump_version, wiki._invalidate_stats, ru.FileLock = saved

    print()
    if FAILS:
        print('FAILED %d: %s' % (len(FAILS), FAILS))
        return 1
    print('== CHUNK-CAP: OK ==')
    return 0


if __name__ == '__main__':
    sys.exit(main())
