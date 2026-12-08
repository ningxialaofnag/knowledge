#!/usr/bin/env python3
"""dedup_index_clean.py — 把 dedup_plan.py 搬走的文件从索引里摘干净。

为什么单独一段而不是走 `/api/docs/delete`
    网页那条删除接口会给每个来源写一条「下架名单」记录（unlisted），用意是
    「文件还在盘上、只是不想收录」。去重相反：文件已经搬走了，内容在留存的
    那一份里还在库里，写 1600 多条「已下架」只会把列表页刷满、语义也错了。
    所以这里直接按 manifest 批量删块、删知识页，然后 bump 版本让 web 进程
    的缓存和 BM25 自己失效。

读的是 `attic/dedup-*/manifest.json`（搬移时的权威记录），不是计划文件，
避免「计划里有、实际没搬成」的条目被误删索引。

用法：
    ./venv/bin/python dedup_index_clean.py                       # 用最新 manifest，先演练
    ./venv/bin/python dedup_index_clean.py --apply
    ./venv/bin/python dedup_index_clean.py --manifest attic/dedup-20261207_071958/manifest.json --apply
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import config           # noqa: E402
import rag_utils as ru  # noqa: E402

CHUNK = 200

# 这些前缀不是文件来源（对话记录落在 data/conversations），不参与「盘上是否存在」检查
VIRTUAL_PREFIX = ('对话/',)
SRC_ROOTS = (config.SOURCES_DIR, config.WORKDOCS_DIR, config.INBOX_DIR)


def latest_manifest():
    cands = sorted(glob.glob(os.path.join(HERE, 'attic', 'dedup-*', 'manifest.json')))
    return cands[-1] if cands else ''


def prune_missing(apply):
    """索引里有、盘上已经没有的来源。多是历史上目录改名/清理留下的残块，
    会让检索命中一条点不开的结果。"""
    import lancedb
    db = lancedb.connect(config.DB_DIR)
    tbl = db.open_table('documents')
    srcs = sorted(set(tbl.search().select(['source']).to_pandas()['source']
                      .dropna().astype(str)))
    ghosts = []
    for s in srcs:
        if s.startswith(VIRTUAL_PREFIX) or os.path.isabs(s):
            continue
        if not any(os.path.exists(os.path.join(r, s)) for r in SRC_ROOTS):
            ghosts.append(s)
    print('索引来源 %d，幽灵来源 %d' % (len(srcs), len(ghosts)))
    for g in ghosts[:10]:
        print('  ', g)
    if not apply:
        print('（加 --apply 才真删）')
        return 0
    total = 0
    with ru.FileLock(os.path.join(config.DATA_DIR, '.lancedb.write.lock'), timeout=600):
        for i in range(0, len(ghosts), CHUNK):
            chunk = ghosts[i:i + CHUNK]
            pred = 'source IN (%s)' % ','.join("'" + r.replace("'", "''") + "'" for r in chunk)
            before = tbl.count_rows()
            tbl.delete(pred)
            total += before - tbl.count_rows()
    import wiki_engine
    wiki_engine.bump_version()
    print('删除块行数: %d，已 bump 版本' % total)
    return 0


def collect(manifest):
    """manifest → 被搬走的相对路径集合（目录展开成文件）。"""
    root = manifest['root']
    rels = set()
    for it in manifest.get('moved', []):
        rel = it['rel']
        if it['kind'] == 'file':
            rels.add(rel)
            continue
        base = os.path.join(root, rel)
        # 目录已经搬走，盘上没了；按 trash 里的副本展开
        for dp, _dn, fns in os.walk(os.path.join(manifest['trash'], 'dirs', rel)):
            for fn in fns:
                if fn.startswith(('~$', '.')):
                    continue
                rels.add(os.path.relpath(os.path.join(dp, fn), os.path.join(manifest['trash'], 'dirs'))
                         .replace(os.sep, '/'))
    return rels


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', default='')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--prune-missing', action='store_true',
                    help='顺手清掉「索引里有、盘上已经没有」的幽灵来源')
    args = ap.parse_args()

    if args.prune_missing:
        return prune_missing(args.apply)

    mpath = args.manifest or latest_manifest()
    if not mpath or not os.path.exists(mpath):
        print('找不到 manifest')
        return 2
    with open(mpath, 'r', encoding='utf-8') as f:
        manifest = json.load(f)
    rels = sorted(collect(manifest))
    print('manifest: %s' % mpath)
    print('涉及来源: %d 个' % len(rels))

    import lancedb
    db = lancedb.connect(config.DB_DIR)
    tbl = db.open_table('documents')

    def hit(rs):
        if not rs:
            return 0
        pred = 'source IN (%s)' % ','.join(
            "'" + r.replace("'", "''") + "'" for r in rs)
        before = tbl.count_rows()
        tbl.delete(pred)
        return before - tbl.count_rows()

    total = 0
    if args.apply:
        with ru.FileLock(os.path.join(config.DATA_DIR, '.lancedb.write.lock'), timeout=600):
            for i in range(0, len(rels), CHUNK):
                total += hit(rels[i:i + CHUNK])
        print('删除块行数: %d' % total)
    else:
        srcs = set(tbl.search().select(['source']).to_pandas()['source']
                   .dropna().astype(str))
        print('演练：%d / %d 个来源在库里（加 --apply 才真删）'
              % (len(set(rels) & srcs), len(rels)))
        print('（加 --apply 才真删）')
        return 0

    # 知识页（按 source 反查）
    kp_del = 0
    want = set(rels)
    for f in glob.glob(os.path.join(config.KPAGE_DIR, '*.json')):
        kd = ru.read_json(f, None)
        if isinstance(kd, dict) and str(kd.get('source') or '') in want:
            try:
                os.remove(f)
                kp_del += 1
            except OSError:
                pass
    print('删除知识页: %d' % kp_del)

    # nightly 编译/失败清单里记的是绝对路径
    ns_path = os.path.join(config.DATA_DIR, 'night_state.json')
    ns = ru.read_json(ns_path, {}) or {}
    changed = False
    for bucket in ('compiled', 'failed'):
        lst = ns.get(bucket) or []
        keep = [x for x in lst if str(x) not in
                {os.path.join(manifest['root'], r) for r in rels}]
        if len(keep) != len(lst):
            ns[bucket] = keep
            changed = True
    if changed:
        ru.write_json(ns_path, ns)
        print('night_state 已清理')

    # OCR 队列里指向已不存在文件的条目
    q_path = os.path.join(config.DATA_DIR, 'ocr_queue.json')
    q = ru.read_json(q_path, []) or []
    if isinstance(q, list) and q:
        keep = [x for x in q if isinstance(x, dict) and
                os.path.exists(os.path.join(manifest['root'],
                                            str(x.get('path') or x.get('rel') or '')))]
        if len(keep) != len(q):
            if args.apply:
                ru.write_json(q_path, keep)
            print('OCR 队列可清 %d 条（剩 %d）' % (len(q) - len(keep), len(keep)))

    # 通知其他进程：版本变了
    import wiki_engine
    wiki_engine.bump_version()
    print('已 bump 版本；BM25 下一轮刷新会按新集合重建')
    return 0


if __name__ == '__main__':
    sys.exit(main())
