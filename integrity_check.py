#!/usr/bin/env python3
"""入库数据完整性检查：重复来源/重复块/块号连续性/空向量。"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import config  # noqa: E402
import lancedb  # noqa: E402


def main():
    db = lancedb.connect(config.DB_DIR)
    tbl = db.open_table('documents')
    df = tbl.search().select(
        ['source', 'chunk_idx', 'chunk_total', 'text']).to_pandas()
    n = len(df)
    sources = df['source'].nunique()
    dup_pairs = int(df.duplicated(subset=['source', 'chunk_idx']).sum())
    bad_total = df[df['chunk_idx'] >= df['chunk_total']]
    bad_text = df[df['text'].isna() | (df['text'].astype(str).str.len() == 0)]
    # 每篇文档：块数是否等于 chunk_total，块号是否从 0 连续
    g = df.groupby('source')
    sizes = g.size()
    expected = g['chunk_total'].max()
    mismatch = sizes[sizes != expected]
    mins = g['chunk_idx'].min()
    maxs = g['chunk_idx'].max()
    non_zero_min = mins[mins != 0]
    non_contig = maxs[maxs != expected - 1]

    print(f'总块数={n} 唯一来源={sources}')
    print(f'重复(source,chunk_idx)={dup_pairs}')
    print(f'chunk_idx 越界={len(bad_total)}  空文本={len(bad_text)}')
    print(f'块数!=chunk_total 的文档={len(mismatch)}')
    print(f'最小块号!=0 的文档={len(non_zero_min)}  最大块号!=chunk_total-1={len(non_contig)}')
    if len(mismatch):
        print(mismatch.head(5))
    ok = (dup_pairs == 0 and len(bad_total) == 0 and len(bad_text) == 0
          and len(mismatch) == 0 and len(non_zero_min) == 0 and len(non_contig) == 0)
    print('结论:', 'PASS 数据一致，无重复/断块' if ok else 'FAIL 请检查上面异常')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
