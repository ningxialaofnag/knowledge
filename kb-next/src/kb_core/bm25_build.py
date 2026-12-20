# 由 scripts/extract_kb_core.py 从 rag-stack/bm25_build.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立进程重建 BM25 索引（供 kb-app 的定时刷新调用）。

为什么要单独一个进程（2026-12-07 实测）：
    全量重切 14.7 万块约 5~6 分钟，峰值要申请 ~2.5GB 的 numpy/切词临时对象。
    放在 web 进程里做，glibc 释放后不把堆还给内核，RSS 从 700MB 涨到 3.5GB
    并且**再也降不下来**，只能重启服务才能收回（见 rag_utils.malloc_trim 注释）。
    改成子进程构建：峰值留给这个短命进程，退出即归还；web 进程只花 2 秒
    mmap 加载落盘的索引，常驻内存不受影响。

用法：
    ./venv/bin/python bm25_build.py [--limit N] [--batch 2048]

退出码：
    0  构建并保存成功
    2  没有数据 / 已有构建在跑（调用方保持旧索引即可）
    1  失败
"""
import argparse
import fcntl
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault('HF_HUB_OFFLINE', '1')

from kb_core import bm25 as bm25_fast  # noqa: E402
from kb_core import config  # noqa: E402

LOCK_FILE = os.path.join(config.KB_DATA_ROOT, '.bm25_build.lock')


def _tok(text):
    """与 hybrid_search._tok 保持逐字一致（否则词表口径不同，检索结果会漂）。"""
    import re

    import jieba
    text = re.sub(r'\s+', ' ', text or '')
    return [w for w in jieba.cut(text) if w.strip()]


def _stream(batch_size=2048, limit=None):
    """流式产出 (token_list, meta_dict)。

    不用 wiki.all_rows()：它把 14.7 万行的 text 一次性转成 Python dict 列表，
    构建前就吃掉约 600MB。这里按 Arrow RecordBatch 走，边读边切。
    """
    from kb_core import wiki_engine as wiki
    db = wiki.get_db()
    name = wiki.table_name()
    if name not in db.table_names():
        return
    tbl = db.open_table(name)
    n = 0
    try:
        batches = tbl.to_batches(columns=['id', 'source', 'text'])
    except Exception:                 # noqa: BLE001  —— 老版本 lancedb 没有 to_batches
        batches = None
    if batches is None:
        for r in wiki.all_rows(['id', 'source', 'text']):
            text = r.get('text') or ''
            yield _tok(text) if text.strip() else [], {
                'source': r.get('source'), 'text': text, 'id': r.get('id')}
            n += 1
            if limit and n >= limit:
                return
        return
    for b in batches:
        cols = b.to_pydict()
        ids = cols.get('id') or []
        srcs = cols.get('source') or []
        texts = cols.get('text') or []
        for i in range(len(ids)):
            text = texts[i] or ''
            yield _tok(text) if text.strip() else [], {
                'source': srcs[i], 'text': text, 'id': ids[i]}
            n += 1
            if limit and n >= limit:
                return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--batch', type=int, default=2048)
    args = ap.parse_args()

    os.makedirs(config.KB_DATA_ROOT, exist_ok=True)
    lock = open(LOCK_FILE, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print('[bm25] 已有构建在跑，跳过', flush=True)
        return 2

    import jieba
    try:
        jieba.initialize()
    except Exception:                 # noqa: BLE001
        pass

    meta_all = []

    def tokens():
        for toks, m in _stream(args.batch, args.limit or None):
            meta_all.append(m)
            yield toks

    t0 = time.time()
    bm, meta = bm25_fast.build(tokens(), meta=meta_all,
                               progress=lambda n: print(f'[bm25] 已切 {n} 块', flush=True))
    if bm is None or len(bm) == 0:
        print('[bm25] 没有可切的块，保持旧索引', flush=True)
        return 2
    bm25_fast.save(bm, meta, config.KB_DATA_ROOT)
    n_bytes = bm25_fast.size_mb(config.KB_DATA_ROOT)
    print(f'[bm25] 构建完成: {len(bm)} 块, {n_bytes}MB, 用时 {time.time() - t0:.1f}s',
          flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
