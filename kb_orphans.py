#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""kb_orphans.py — 盘上的原始文件没了，索引侧还留着引用，全部找出来收拾干净。

为什么要有这个
    去重/清理是把 `sources/` 里的重复文件物理删掉。库这边（向量库、BM25、知识页、
    图谱、夜间编译台账）还按原样记着那些路径。结果就是检索命中一条、点开却没有
    原文件——「错误：文档不存在」。所以每清一次盘，必须跟着清一遍库。

判据（只认盘上有这个文件）
    1. 向量库 `source` 列：sources/ 下（workdocs、2026-12、inbox）都不存在 → 幽灵块，删行
    2. BM25 缓存 `meta[i].source`：同上 → 删块后整体重建（bm25_build.py）
    3. 知识页 `data/knowledge_pages/*.json` 的 `source`：不存在 → 整页删
    4. 图谱 `type=source` 的节点：label（文件名）在盘上找不到 → 节点与相连边一起删
    5. 夜间台账 `night_state.json` 的 compiled/failed：存的是**绝对路径**，
       应用搬过家（trim.openclaw → trim.knowledgehub）后全部指向旧目录，
       按当前资料目录重写；重写后仍不存在的直接丢掉

用法
    ./venv/bin/python kb_orphans.py              # 只报告
    ./venv/bin/python kb_orphans.py --apply      # 真清（含 bump 版本）
    ./venv/bin/python kb_orphans.py --apply --rebuild-bm25
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config                      # noqa: E402
import rag_utils as ru             # noqa: E402

VIRTUAL_PREFIX = ('对话/',)
SRC_ROOTS = (config.SOURCES_DIR, config.WORKDOCS_DIR, config.INBOX_DIR)
CHUNK = 200
OLD_PREFIX = '/vol2/@appdata/trim.openclaw/rag-stack/'


# ---------------- 盘上的真相 ----------------
def disk_index():
    """返回 (相对路径集合, 文件名集合)。相对路径按各源根算。"""
    rels, names, by_name = set(), set(), collections.defaultdict(list)
    for root in SRC_ROOTS:
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if not d.startswith('.')]
            for fn in fns:
                if fn.startswith(('~$', '.')):
                    continue
                full = os.path.join(dp, fn)
                rel = os.path.relpath(full, root).replace(os.sep, '/')
                names.add(fn)
                rels.add(rel)
                by_name[fn].append(rel)
    for v in by_name.values():
        v.sort(key=lambda r: (r.count('/'), len(r), r))
    return rels, names, by_name


def pick_alt(name, by_name):
    """同名文件还在（去重时留了别处那一份）→ 给一个能用的替代路径。"""
    cand = by_name.get(name) or []
    return cand[0] if cand else None


def abs_of(rel):
    for root in SRC_ROOTS:
        p = os.path.join(root, rel)
        if os.path.exists(p):
            return p
    return os.path.join(SRC_ROOTS[0], rel)


def on_disk(rel, rels):
    rel = str(rel or '').replace(os.sep, '/').lstrip('./')
    if not rel:
        return False
    if rel.startswith(VIRTUAL_PREFIX) or os.path.isabs(rel):
        return True                      # 对话/绝对路径不走这套判据
    if rel in rels:
        return True
    # 有些来源存的是 'workdocs/xxx' 或 'sources/xxx' 前缀
    for p in ('workdocs/', 'sources/'):
        if rel.startswith(p) and rel[len(p):] in rels:
            return True
    return False


# ---------------- 五处引用 ----------------
def vec_sources():
    import lancedb
    db = lancedb.connect(config.DB_DIR)
    tbl = db.open_table('documents')
    srcs = sorted(set(tbl.search().select(['source']).to_pandas()['source']
                      .dropna().astype(str)))
    return tbl, srcs


def kpage_sources():
    out = []
    for f in glob.glob(os.path.join(config.KPAGE_DIR, '*.json')):
        d = ru.read_json(f, None)
        if isinstance(d, dict):
            out.append((f, str(d.get('source') or ''), d.get('source_name') or d.get('id')))
    return out


def graph_sources():
    path = os.path.join(config.DATA_DIR, 'graph.json')
    if not os.path.exists(path):
        return None, {}
    g = ru.read_json(path, {}) or {}
    nodes = g.get('nodes') or {}
    return g, {k: v for k, v in nodes.items() if v.get('type') == 'source'}


def night_state():
    path = os.path.join(config.DATA_DIR, 'night_state.json')
    if not os.path.exists(path):
        return None
    return ru.read_json(path, {}) or {}


def bm25_meta_sources():
    """线上 BM25 索引是 data/bm25_fast/（meta.json 里带每块的 source）。

    老文件 data/bm25_cache.pkl 只是进程内构建用的历史缓存，线上检索不读它，
    2026-12-07 已删；这里只认 bm25_fast。145MB 的 meta.json 用正则流式抽
    source，比 json.load 全解省一半内存。
    """
    path = os.path.join(config.DATA_DIR, 'bm25_fast', 'meta.json')
    if not os.path.exists(path):
        return None
    import re
    pat = re.compile(r'"source"\s*:\s*"((?:[^"\\]|\\.)*)"')
    srcs = set()
    with open(path, 'r', encoding='utf-8', errors='ignore') as fh:
        for line in fh:
            for m in pat.finditer(line):
                srcs.add(m.group(1))
    return sorted(srcs)


# ---------------- 报告 ----------------
def report():
    rels, names, by_name = disk_index()
    print('盘上来源：%d 个相对路径 / %d 个文件名' % (len(rels), len(names)))

    tbl, srcs = vec_sources()
    ghost_vec = [s for s in srcs if not on_disk(s, rels)]
    print('向量库来源 %d，盘上没有的 %d' % (len(srcs), len(ghost_vec)))

    kps = kpage_sources()
    ghost_kp = [(f, s, n) for f, s, n in kps if not on_disk(s, rels)]
    print('知识页 %d，原文不在的 %d' % (len(kps), len(ghost_kp)))

    g, snodes = graph_sources()
    ghost_graph = [(k, v.get('label')) for k, v in snodes.items()
                   if v.get('label') and v['label'] not in names]
    print('图谱来源节点 %d，盘上找不到同名文件的 %d' % (len(snodes), len(ghost_graph)))
    dangling_edges = 0
    if g and ghost_graph:
        ids = {k for k, _ in ghost_graph}
        dangling_edges = len([e for e in (g.get('edges') or [])
                              if e.get('from') in ids or e.get('to') in ids])
        print('   连着这些节点的边 %d 条' % dangling_edges)

    bm = bm25_meta_sources()
    if bm is not None:
        ghost_bm = [s for s in bm if not on_disk(s, rels)]
        print('BM25 来源 %d，盘上没有的 %d（删块后需重建）' % (len(bm), len(ghost_bm)))
    else:
        ghost_bm = []
        print('BM25 缓存：没有')

    ns = night_state()
    if ns is not None:
        def fix(p):
            p = str(p)
            if p.startswith(OLD_PREFIX):
                p = os.path.join(HERE, p[len(OLD_PREFIX):])
            return p
        for key in ('compiled', 'failed'):
            lst = ns.get(key) or []
            old = [p for p in lst if str(p).startswith(OLD_PREFIX)]
            gone = [p for p in lst if not os.path.exists(fix(p))]
            print('夜间台账 %-9s %d 条，旧前缀 %d 条，重写后仍不存在 %d 条'
                  % (key, len(lst), len(old), len(gone)))
    else:
        print('夜间台账：没有')

    return {
        'disk_rels': len(rels), 'disk_names': len(names),
        'vec_sources': len(srcs), 'vec_ghosts': len(ghost_vec), 'vec_ghost_sample': ghost_vec[:10],
        'kpages': len(kps), 'kpage_ghosts': len(ghost_kp),
        'kpage_ghost_sample': [n for _f, _s, n in ghost_kp[:10]],
        'graph_source_nodes': len(snodes), 'graph_ghosts': len(ghost_graph),
        'graph_dangling_edges': dangling_edges,
        'graph_ghost_sample': [lb for _k, lb in ghost_graph[:10]],
        'bm25_ghosts': len(ghost_bm),
    }


# ---------------- 清理 ----------------
def clean(rebuild_bm25=False):
    rels, names, by_name = disk_index()
    del_n = 0

    # 1) 向量库
    tbl, srcs = vec_sources()
    ghosts = [s for s in srcs if not on_disk(s, rels)]
    if ghosts:
        with ru.FileLock(os.path.join(config.DATA_DIR, '.lancedb.write.lock'), timeout=600):
            before = tbl.count_rows()
            for i in range(0, len(ghosts), CHUNK):
                part = ghosts[i:i + CHUNK]
                pred = 'source IN (%s)' % ','.join(
                    "'" + s.replace("'", "''") + "'" for s in part)
                tbl.delete(pred)
            del_n = before - tbl.count_rows()
    print('向量库：删 %d 个来源 / %d 条块' % (len(ghosts), del_n))

    # 2) 知识页：路径没了但同名文件还在 → 把 source 改指向留下那份；
    #    连同名都没有，才是真的没原文了，整页删掉。
    kp_n = kp_move = 0
    for f, src, _n in kpage_sources():
        if on_disk(src, rels):
            continue
        alt = pick_alt(os.path.basename(src), by_name)
        if alt:
            d = ru.read_json(f, None)
            if isinstance(d, dict):
                d['source'] = alt
                ru.write_json(f, d)
                kp_move += 1
                continue
        try:
            os.remove(f)
            kp_n += 1
        except OSError:
            pass
    print('知识页：删 %d 页 / 重指向 %d 页' % (kp_n, kp_move))

    # 3) 图谱
    g, snodes = graph_sources()
    gnode_n = gedge_n = 0
    if g:
        gone = {k for k, v in snodes.items()
                if v.get('label') and v['label'] not in names}
        if gone:
            for k in gone:
                g['nodes'].pop(k, None)
            keep = []
            for e in (g.get('edges') or []):
                if e.get('from') in gone or e.get('to') in gone:
                    gedge_n += 1
                else:
                    keep.append(e)
            g['edges'] = keep
            gnode_n = len(gone)
            ru.write_json(os.path.join(config.DATA_DIR, 'graph.json'), g)
    print('图谱：删 %d 个来源节点 / %d 条边' % (gnode_n, gedge_n))

    # 4) 夜间台账：绝对路径按当前目录重写，重写后不存在的丢掉
    ns = night_state()
    ns_n = ns_old = ns_fix = 0
    if ns:
        for key in ('compiled', 'failed'):
            lst = ns.get(key) or []
            out = []
            for p in lst:
                q = str(p)
                if q.startswith(OLD_PREFIX):
                    q = os.path.join(HERE, q[len(OLD_PREFIX):])
                    ns_old += 1
                if not os.path.exists(q):
                    alt = pick_alt(os.path.basename(q), by_name)
                    if alt:
                        q = abs_of(alt)
                        ns_fix += 1
                if os.path.exists(q):
                    out.append(q)
                else:
                    ns_n += 1
            ns[key] = out
        ru.write_json(os.path.join(config.DATA_DIR, 'night_state.json'), ns)
    print('夜间台账：重写旧路径 %d 条 / 按同名改指 %d 条 / 丢掉已不存在 %d 条'
          % (ns_old, ns_fix, ns_n))

    # 5) 版本 + BM25
    import wiki_engine
    wiki_engine.bump_version()
    print('已 bump 版本')
    if rebuild_bm25:
        print('重建 BM25（约 5-6 分钟，子进程）…')
        t0 = time.time()
        r = subprocess.run([sys.executable, os.path.join(HERE, 'bm25_build.py')],
                           cwd=HERE, capture_output=True, text=True)
        print('BM25 退出码 %d，用时 %.1fs' % (r.returncode, time.time() - t0))
        if r.stdout:
            print(r.stdout[-500:])
    return {'vec_sources': len(ghosts), 'vec_chunks': del_n,
            'kpages': kp_n, 'kpages_moved': kp_move, 'graph_nodes': gnode_n, 'graph_edges': gedge_n,
            'night_dropped': ns_n, 'night_rewritten': ns_old, 'night_moved': ns_fix}


def verify(sample=6):
    """收尾自检：检索几条，每条结果的 source 都必须在盘上。

    2026-12-12 修：这里原来调 `hybrid_search.search()`——那个函数名从来不存在（真名是
    `search_hybrid` / `search_hybrid_ex`），于是这一整段自检从写下起就没跑成过，每次都只打
    一句「自检检索失败」，`--apply` 之后看起来像「没有幽灵结果」，其实一条都没验。
    """
    rels, _n, _b = disk_index()
    bad = []
    qs = ('智慧企业', '宁夏新能源', '网络安全', '可研报告', '验收', '招标')
    try:
        import hybrid_search
        for q in qs:
            res = hybrid_search.search_hybrid(q, top_k=sample) or []
            for r in res:
                s = str(r.get('source') or '')
                if s and not on_disk(s, rels):
                    bad.append((q, s))
    except Exception as e:                                  # noqa: BLE001
        print('自检检索失败：%s' % e)
        return None
    print('抽检 %d 个查询：命中里指向已删文件的 %d 条' % (len(qs), len(bad)))
    for q, s in bad[:5]:
        print('   %s → %s' % (q, s))
    return len(bad)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='真清（会删索引行/知识页/图谱节点）')
    ap.add_argument('--rebuild-bm25', action='store_true', help='清完顺带重建 BM25')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--no-verify', action='store_true')
    args = ap.parse_args()

    if not args.apply:
        d = report()
        if args.json:
            print(json.dumps(d, ensure_ascii=False, indent=2))
        print('\n（只报告；加 --apply 才真清）')
        return 0

    d = clean(rebuild_bm25=args.rebuild_bm25)
    print('\n=== 清理完成 ===')
    print(json.dumps(d, ensure_ascii=False))
    if not args.no_verify:
        verify()
    return 0


if __name__ == '__main__':
    sys.exit(main())
