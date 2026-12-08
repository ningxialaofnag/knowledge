#!/usr/bin/env python3
"""轻量统计向量库真实来源数（不导入 torch，避免干扰测温）。"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import config  # noqa: E402
import lancedb  # noqa: E402


def main():
    db = lancedb.connect(config.DB_DIR)
    if 'documents' not in db.table_names():
        print(0)
        return
    tbl = db.open_table('documents')
    df = tbl.search().select(['source']).to_pandas()
    print(int(df['source'].nunique()))


if __name__ == '__main__':
    main()
