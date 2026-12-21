# 由 scripts/extract_kb_core.py 从 rag-stack/graph_tools.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""graph_tools.py — 让知识图谱跟知识库保持一致、彼此连通的几件事。

2026-12-07 审计发现（用户的原话：图谱"太假、不更新、都是点"）：
  · 5833 个文档节点里 4197 个一条边都没有 —— 12-04 用 graph_backfill.py 一次性灌进去的
    占位点，只是把文件清单画成了点，没有任何抽取结果；
  · 其中 1066 个的文件已在去重时被物理删除；599 个带着抽取结果却指向已删除的副本；
    376 个早期节点根本没记路径；盘上另有 1172 份文档在图里没有节点；
  · 网页「下架」只删向量块和知识页，不改图谱，编译器也不认下架名单（夜里还会编回来）；
    改名/移动只改向量库、知识页和编译状态，图谱里的路径不改。

设计原则（闭环）：知识库里发生什么，图谱就跟到什么 ——
  新文档     → night_worker 编译成功时建点（默认只在夜间窗口跑，见 night_run.sh）
  去重/外删  → reconcile_sources 每批开始时对账：空点清掉，带着抽取结果的并到留存的那一份
  网页下架   → notify_removed 立刻摘掉；编译进程正忙时记进待办，由它下一批开头执行
  改名/移动  → notify_moved 改路径和名字（同上）

这里提供：
  reconcile_sources   文档节点与盘上文件对账
  link_aliases        去掉公司后缀后同名的实体之间连 same_as 边（只连不并，不丢信息）
  link_related_docs   文档与文档之间按「共有的稀有实体」打分，连 related 边
  link_cooccurrence   在多篇文档里一起被提到的实体之间连 co_occur 边
  remove_source / repoint_source / notify_removed / notify_moved / apply_pending
                      网页那边发生的下架、改名怎么落到图谱上
  stale_stats         给体检用的一组数

    ./venv/bin/python graph_tools.py            # 只报告，不改
    ./venv/bin/python graph_tools.py --apply    # 立刻对账一次（有编译进程在跑时别用，会被它的存盘覆盖）

原则：
  · 图里只留真正抽取过的文档节点。盘上有、还没编译的文档，等编译成功时再由 night_worker 建点，
    不再预先放占位点。
  · 带着抽取结果的节点不能因为文件被去重删了就丢：并到留存的那一份上。
"""
import collections
import hashlib
import heapq
import itertools
import json
import math
import os
import re
import sys
import time

from kb_core import config
from kb_core import rag_utils as ru
from kb_core.knowledge import wiki_compiler as wc

ORG_SUFFIX = re.compile(r'(股份有限公司|有限责任公司|有限公司|分公司|公司|集团|本部)$')
SOURCE_KINDS = ('entity', 'concept')
RELATED_STATE = os.path.join(config.KB_DATA_ROOT, 'graph_links_state.json')
RECON_STATE = os.path.join(config.KB_DATA_ROOT, 'graph_reconcile_state.json')
OPS_FILE = os.path.join(config.KB_DATA_ROOT, 'graph_ops.jsonl')      # 网页递给编译进程的图谱待办
OPS_LOCK = OPS_FILE + '.lock'
WORKER_LOCK = os.path.join(config.KB_DATA_ROOT, '.night_worker.lock')


def norm_rel(p):
    """各种写法的资料路径统一成「相对 workdocs」。"""
    p = re.sub(r'/{2,}', '/', str(p or '').strip().replace(os.sep, '/'))
    for pre in ('sources/', 'workdocs/'):
        if p.startswith(pre):
            return p[len(pre):]
    return p


def _squash(s):
    """比对用：去掉所有空白和标点，只留文字、数字、字母。"""
    return re.sub(r'[\W_]+', '', str(s or ''))


def edge_touch(graph):
    """每个节点连着几条边。"""
    touch = collections.Counter()
    for e in graph['edges']:
        touch[e['from']] += 1
        touch[e['to']] += 1
    return touch


def doc_terms(graph):
    """{文档节点 id: {它提到的实体/概念 id}}。"""
    nodes = graph['nodes']
    terms_of = collections.defaultdict(set)
    for e in graph['edges']:
        a, b = e.get('from'), e.get('to')
        ta = (nodes.get(a) or {}).get('type')
        tb = (nodes.get(b) or {}).get('type')
        if ta == 'source' and tb in SOURCE_KINDS:
            terms_of[a].add(b)
        elif tb == 'source' and ta in SOURCE_KINDS:
            terms_of[b].add(a)
    return terms_of


def merge_nodes(graph, a, b):
    """把文档节点 a 并入 b：边改挂到 b 上，同键边权重相加，丢掉自环，删除 a。"""
    out, acc = [], {}
    for e in graph['edges']:
        f = b if e['from'] == a else e['from']
        t = b if e['to'] == a else e['to']
        if f == t:
            continue
        key = (f, t, e.get('type') or 'related')
        if key in acc:
            acc[key]['weight'] = float(acc[key].get('weight') or 1) + float(e.get('weight') or 1)
        else:
            e2 = dict(e)
            e2['from'], e2['to'] = f, t
            acc[key] = e2
            out.append(e2)
    graph['edges'] = out
    graph['nodes'].pop(a, None)


def _source_adj(graph):
    """source 节点 id -> 它 mentions 的实体/概念名列表。"""
    nodes = graph['nodes']
    adj = collections.defaultdict(list)
    for e in graph['edges']:
        a, b = e.get('from'), e.get('to')
        na, nb = nodes.get(a) or {}, nodes.get(b) or {}
        if na.get('type') == 'source' and nb.get('type') in SOURCE_KINDS:
            adj[a].append(nb.get('label') or '')
        elif nb.get('type') == 'source' and na.get('type') in SOURCE_KINDS:
            adj[b].append(na.get('label') or '')
    return {k: [x for x in v if x] for k, v in adj.items()}


def unlisted_set():
    """下架名单（相对 workdocs 的路径集合）。读不到就当空的，不影响别的。"""
    try:
        from kb_core.knowledge import unlisted
        return {norm_rel(k) for k in (unlisted.load() or {})}
    except Exception:
        return set()


def _load_tried():
    """按正文比对过、没定下来的节点：{节点 id: 当时它带的实体个数}。
    实体个数没变就不再重试（重试也是同样的结果，白白把候选文件都转一遍）。"""
    try:
        return dict(json.load(open(RECON_STATE, encoding='utf-8')).get('tried') or {})
    except (OSError, ValueError):
        return {}


def _save_tried(tried):
    try:
        ru.write_json(RECON_STATE, {'tried': tried, 'updated': time.strftime('%Y-%m-%d %H:%M:%S')})
    except Exception as e:
        ru.log.warning('写图谱对账记录失败: %s', e)


def _idf(graph):
    """每个实体/概念的稀有度：提到它的文档越少越稀有（1/ln(1+篇数)）。"""
    n = collections.Counter()
    for ts in doc_terms(graph).values():
        for t in ts:
            n[t] += 1
    return {t: 1.0 / math.log(1 + c) for t, c in n.items()}


def same_document(a, b, idf, need=0.6):
    """两份抽取结果像不像同一份文档：共有的实体按稀有度加权，要占到较小一边的 need 成以上，
    且至少 3 个。「国电电力」「科技信息部」这种到处都出现的词权重很低，几份不相干的文件
    光靠它们凑不够。"""
    a, b = a or set(), b or set()
    if len(a) < 3 or len(b) < 3:
        return False
    both = a & b
    if len(both) < 3:
        return False
    # fsum：精确求和。普通 sum 按集合遍历顺序逐个加，恰好卡在 60% 边界上的两个节点会时过时不过
    w = lambda s: math.fsum(idf.get(t, 1.0) for t in s)
    return w(both) >= need * min(w(a), w(b)) - 1e-12


def reconcile_sources(graph, docs, resolve_budget_s=0.0, convert=None, unlisted=None, tried=None):
    """文档节点与盘上文件对账。docs 是 collect_docs() 那样的绝对路径列表。

    改动直接落在 graph 上，由调用方存盘。一个文档节点 = 一份文档；同一份文档在盘上有几个
    副本时，节点指着其中一份（meta.path），其余记在 meta.also。判定「是不是同一份文档」靠：
      1）同名、抽取到的实体大部分相同 → 是同一份文档的副本，并成一个；
      2）路径失效的节点：它关联的实体名在哪一份同名文件正文里出现得最多 → 认那一份
         （resolve_budget_s 限制最多花多少秒；convert 用来取正文，默认走 doc_pipeline，不开 OCR）。
    两条都定不了的原样留着（知识不丢，只是点开原文时会找不到文件），记进 tried，实体没变就不再重试。
    """
    nodes = graph['nodes']
    st = collections.Counter()
    touch = edge_touch(graph)
    idf = _idf(graph)

    def paths_of(nid):
        meta = nodes[nid].get('meta') or {}
        return [norm_rel(meta.get('path'))] + [norm_rel(x) for x in (meta.get('also') or [])]

    def note_alias(keep, gone):
        """并掉的节点原来指着哪份文件，记在留下的节点上：那份文件再编译时复用这个节点。"""
        p = norm_rel((nodes.get(gone) or {}).get('meta', {}).get('path'))
        meta = nodes[keep].setdefault('meta', {})
        if p and p != norm_rel(meta.get('path')) and p not in [norm_rel(x) for x in (meta.get('also') or [])]:
            meta.setdefault('also', []).append(p)

    # 0) 一条边都没有的文档节点就是占位点：图里只留真正抽取过的
    for nid in [k for k, n in nodes.items() if n.get('type') == 'source' and not touch[k]]:
        del nodes[nid]
        st['removed_empty'] += 1

    # 0b) 用户已下架的文档：文件可能还在盘上，但知识库里不该再有它
    if unlisted is None:
        unlisted = unlisted_set()
    if unlisted:
        for nid in [k for k, n in nodes.items() if n.get('type') == 'source' and any(p in unlisted for p in paths_of(k))]:
            for p in [x for x in paths_of(nid) if x in unlisted]:
                if nid in nodes:
                    remove_source(graph, p)
                    st['removed_unlisted'] += 1

    rel_of, name_docs = {}, collections.defaultdict(list)
    for p in docs:
        rel = norm_rel(os.path.relpath(p, config.KB_WORKDOCS_DIR))
        rel_of[rel] = p
        name_docs[os.path.basename(p)].append(rel)
    for v in name_docs.values():
        v.sort()

    by_path = collections.defaultdict(list)
    for k, n in nodes.items():
        if n.get('type') == 'source':
            pth = norm_rel((n.get('meta') or {}).get('path'))
            if pth:
                by_path[pth].append(k)

    owner = {}       # rel -> 认领它的节点 id
    # 1) 路径仍然有效的直接认领；同一路径上有好几个节点时，连接最多的留下，其余并入
    for rel, ks in by_path.items():
        if rel not in rel_of:
            continue
        ks = sorted((k for k in ks if k in nodes), key=lambda k: (-touch[k], k))
        if not ks:
            continue
        owner[rel] = ks[0]
        for k in ks[1:]:
            note_alias(ks[0], k)
            merge_nodes(graph, k, ks[0])
            st['merged_same_path'] += 1

    # 1b) 同名、抽取结果基本相同 → 同一份文档的几个副本（去重前各处都存了一份）：并成一个。
    #     不并的话，夜里把它们各编一遍，图谱里就是一簇同名的点。
    terms = doc_terms(graph)
    groups = collections.defaultdict(list)
    for k in set(owner.values()):
        groups[nodes[k].get('label') or ''].append(k)
    for label, ks in groups.items():
        if len(ks) < 2:
            continue
        ks = sorted((k for k in ks if k in nodes), key=lambda k: (-touch[k], k))
        hub, hs = ks[0], terms.get(ks[0]) or set()
        for k in ks[1:]:
            if k in nodes and same_document(hs, terms.get(k) or set(), idf):
                note_alias(hub, k)
                merge_nodes(graph, k, hub)
                for rel, kk in list(owner.items()):
                    if kk == k:
                        owner[rel] = hub
                st['merged_same_label'] += 1

    # 2) 路径失效、或早期没记路径、但带着抽取结果的节点
    owned = set(owner.values())
    adj = _source_adj(graph)
    terms = doc_terms(graph)
    sq_of = {k: {x for x in (_squash(v) for v in vals) if len(x) >= 2} for k, vals in adj.items()}
    by_label = collections.defaultdict(list)
    for k in owned:
        by_label[nodes[k].get('label') or ''].append(k)
    cache = {}
    t0 = time.time()
    if tried is None:
        tried = _load_tried()        # 调用方没给就自己读：不管谁调，都不会每遍都白转一遍候选文件

    def text_of(rel):
        if rel not in cache:
            try:
                if convert is not None:
                    cache[rel] = convert(rel_of[rel])
                else:
                    import doc_pipeline
                    cache[rel] = doc_pipeline.convert_to_md(rel_of[rel], allow_ocr=False)
            except Exception:
                cache[rel] = ''
        return cache[rel]

    def adopt(nid, rel):
        if rel in owner:                       # 留存的那一份自己已经有节点：并过去
            merge_nodes(graph, nid, owner[rel])
            st['merged_into_twin'] += 1
        else:                                  # 留存的那一份还没节点：直接改指过去
            nodes[nid].setdefault('meta', {})['path'] = rel
            owner[rel] = nid
            st['repointed'] += 1

    for nid in [k for k, n in nodes.items() if n.get('type') == 'source' and k not in owned]:
        if nid not in nodes:
            continue
        label = nodes[nid].get('label') or ''
        mine = sq_of.get(nid) or set()
        # 主副本被删了、但副本清单里还有在盘上的：直接让副本顶上，不用猜
        alive = [a for a in paths_of(nid)[1:] if a in rel_of]
        if alive:
            meta = nodes[nid].setdefault('meta', {})
            meta['path'] = alive[0]
            meta['also'] = [a for a in paths_of(nid)[1:] if a != alive[0]]
            owner[alive[0]] = nid
            st['promoted_alias'] += 1
            continue
        # 证据 1：图里已有同名节点、抽取到的实体大部分相同 —— 同一份文档的另一份副本（扫描件没有
        # 文字层，靠正文比对定不了，等留存的那一份夜里编完，这条就能把它并过去）
        twin = None
        for m in by_label.get(label, []):
            if m == nid or m not in nodes:
                continue
            if same_document(terms.get(nid), terms.get(m), idf):
                twin = m
                break
        if twin is not None:
            note_alias(twin, nid)
            merge_nodes(graph, nid, twin)
            st['merged_same_label'] += 1
            tried.pop(nid, None)
            continue
        cands = name_docs.get(label) or []
        if not cands:
            st['no_file'] += 1                 # 盘上连同名文件都没有：知识留着，不乱指
        elif len(cands) == 1:
            adopt(nid, cands[0])
            tried.pop(nid, None)
        elif tried.get(nid) == len(mine):
            st['ambiguous'] += 1               # 比对过、没定下来，实体没变就不再重来
        elif resolve_budget_s <= 0 or time.time() - t0 > resolve_budget_s:
            st['ambiguous'] += 1
            st['budget_out'] += 1
        else:
            need = max(2, int(0.9 * len(mine)))
            best, best_hit = None, 0
            for rel in cands:
                t = _squash(text_of(rel))
                hit = sum(1 for x in mine if x in t) if t else 0
                if hit > best_hit or (hit == best_hit and best is not None and rel not in owner and best in owner):
                    best, best_hit = rel, hit
                if hit >= need:
                    break                      # 几份副本往往一模一样：头一份就几乎全中，不必再把其余的都转一遍
            if best is not None and mine and best_hit >= 2 and best_hit >= 0.3 * len(mine):
                adopt(nid, best)
                st['resolved_by_content'] += 1
                tried.pop(nid, None)
                continue
            st['ambiguous'] += 1
            st['low_hit' if cache else 'no_text'] += 1
            tried[nid] = len(mine)
    # 副本清单只留盘上还在的（并进来的是已被去重删掉的副本时，记下的路径并不存在）
    for k, nd in nodes.items():
        if nd.get('type') != 'source':
            continue
        also = [norm_rel(x) for x in ((nd.get('meta') or {}).get('also') or [])]
        keep = [x for x in also if x in rel_of]
        if keep != also:
            if keep:
                nd['meta']['also'] = keep
            else:
                nd['meta'].pop('also', None)
            st['pruned_alias'] += len(also) - len(keep)
    for k in list(tried):
        if k not in nodes:
            tried.pop(k, None)
    _save_tried(tried)
    st['changed'] = sum(v for k, v in st.items() if k not in ('ambiguous', 'no_file', 'budget_out', 'low_hit', 'no_text'))
    return dict(st)


def core_name(s):
    """去掉末尾的机构性质后缀：「国电电力发展股份有限公司」与「国电电力发展有限公司」是同一家。"""
    return ORG_SUFFIX.sub('', re.sub(r'\s+', '', str(s or '')))


def link_aliases(graph):
    """去掉公司后缀后同名的实体之间连 same_as 边。只连不并：不删任何节点，不丢任何信息。"""
    nodes = graph['nodes']
    groups = collections.defaultdict(list)
    for nid, n in nodes.items():
        if n.get('type') == 'entity':
            c = core_name(n.get('label'))
            if len(c) >= 2:
                groups[c].append(nid)
    if not groups:
        return 0
    linked = set()
    for e in graph['edges']:
        linked.add((e['from'], e['to']))
        linked.add((e['to'], e['from']))
    touch = edge_touch(graph)
    added = 0
    for c, ids in groups.items():
        if len(ids) < 2:
            continue
        ids = sorted(ids, key=lambda k: (-touch[k], k))      # 连接最多的当中心，连成星形
        hub = ids[0]
        for other in ids[1:]:
            if (hub, other) in linked:
                continue
            graph['edges'].append({'from': hub, 'to': other, 'type': 'same_as', 'weight': 1})
            linked.add((hub, other))
            linked.add((other, hub))
            added += 1
    return added


def link_related_docs(graph, source_ids=None, top_k=4, min_score=1.0):
    """文档与文档之间按「共有的稀有实体」打分，连 related 边。

    分值 = Σ 1/ln(1+提到该实体的文档数)：只一起提到「国电电力」这种大枢纽不算相关，
    一起提到几处专属名词才算。source_ids 给了就只算这几篇（增量），不给就全量算一遍。
    """
    nodes = graph['nodes']
    docs_of, terms_of, existing = collections.defaultdict(set), collections.defaultdict(set), set()
    for e in graph['edges']:
        a, b = e.get('from'), e.get('to')
        ta = (nodes.get(a) or {}).get('type')
        tb = (nodes.get(b) or {}).get('type')
        if ta == 'source' and tb in SOURCE_KINDS:
            docs_of[b].add(a)
            terms_of[a].add(b)
        elif tb == 'source' and ta in SOURCE_KINDS:
            docs_of[a].add(b)
            terms_of[b].add(a)
        elif ta == 'source' and tb == 'source':
            existing.add((a, b) if a < b else (b, a))
    idf = {t: 1.0 / math.log(1 + len(ds)) for t, ds in docs_of.items()}
    targets = [d for d in (source_ids if source_ids is not None else terms_of) if d in terms_of]
    added = 0
    for d in targets:
        score = collections.defaultdict(float)
        for t in terms_of[d]:
            w = idf[t]
            for d2 in docs_of[t]:
                if d2 != d:
                    score[d2] += w
        for d2, s in heapq.nlargest(top_k, score.items(), key=lambda kv: (kv[1], kv[0])):
            if s < min_score:
                break
            key = (d, d2) if d < d2 else (d2, d)
            if key in existing:
                continue
            existing.add(key)
            graph['edges'].append({'from': d, 'to': d2, 'type': 'related',
                                   'weight': round(min(s, 9.0), 2)})
            added += 1
    return added


def link_cooccurrence(graph, min_docs=3):
    """在 >= min_docs 篇文档里一起被提到的实体/概念之间连 co_occur 边，权重 = 共现篇数。

    文档 → 实体是「谁提到了谁」；实体 ↔ 实体原来是模型抽出来的零星关系。「数字化转型」和
    「数据治理」在 40 篇文档里同时出现，这本身就是一条很有分量的关系，而且随文档增多自己会长。
    已有的边只更新权重，不重复加。
    """
    nodes = graph['nodes']
    terms_of = doc_terms(graph)
    same_as = set()
    for e in graph['edges']:
        if e.get('type') == 'same_as':
            a, b = e['from'], e['to']
            same_as.add((a, b) if a < b else (b, a))
    pair = collections.Counter()
    for ts in terms_of.values():
        for a, b in itertools.combinations(sorted(ts), 2):
            pair[(a, b)] += 1
    have = {}
    for i, e in enumerate(graph['edges']):
        if e.get('type') == 'co_occur':
            a, b = e['from'], e['to']
            have[(a, b) if a < b else (b, a)] = i
    added = updated = 0
    for (a, b), n in pair.items():
        if n < min_docs or (a, b) in same_as or a not in nodes or b not in nodes:
            continue
        w = float(min(n, 9))
        i = have.get((a, b))
        if i is not None:
            if graph['edges'][i].get('weight') != w:
                graph['edges'][i]['weight'] = w
                updated += 1
        else:
            graph['edges'].append({'from': a, 'to': b, 'type': 'co_occur', 'weight': w})
            added += 1
    return {'added': added, 'updated': updated}


def related_full_done():
    """全量的文档相关边是否已经算过一次（之后只增量算新编译的）。"""
    try:
        return bool(json.load(open(RELATED_STATE, encoding='utf-8')).get('full_at'))
    except (OSError, ValueError):
        return False


def mark_related_full():
    try:
        ru.write_json(RELATED_STATE, {'full_at': time.strftime('%Y-%m-%d %H:%M:%S')})
    except Exception:
        pass


# ── 网页上的下架 / 改名，怎么落到图谱上 ────────────────────────────────


def _nodes_at(graph, rel):
    """指着这份文件的文档节点（它是主副本，或在副本清单里）。"""
    rel = norm_rel(rel)
    if not rel:
        return []
    return [k for k, n in graph['nodes'].items()
            if n.get('type') == 'source'
            and (norm_rel((n.get('meta') or {}).get('path')) == rel
                 or rel in [norm_rel(x) for x in ((n.get('meta') or {}).get('also') or [])])]


def source_id_for(graph, path):
    """一份文件对应的文档节点 id：先按路径找现成的（含副本清单），再认早期不带路径哈希的旧 id，
    都没有才新建。"""
    name = os.path.basename(path)
    try:
        rel = norm_rel(os.path.relpath(path, config.KB_WORKDOCS_DIR))
    except ValueError:
        rel = norm_rel(path)
    have = sorted(_nodes_at(graph, rel))
    if have:
        return have[0]
    old = 'src:' + wc.slug(name)
    if old in graph['nodes'] and graph['nodes'][old].get('label') == name:
        return old
    return 'src:' + wc.slug(name) + '-' + hashlib.md5(rel.encode('utf-8')).hexdigest()[:8]


def text_twin(graph, label, sha):
    """图里有没有「同名、正文指纹相同」的文档节点 —— 同一份文档在别处的另一份副本。"""
    for k, n in graph['nodes'].items():
        if n.get('type') == 'source' and n.get('label') == label and (n.get('meta') or {}).get('txt_sha') == sha:
            return k
    return None


def add_copy(graph, nid, rel):
    """把一份副本登记到现成的节点上（不新建节点）。"""
    meta = graph['nodes'][nid].setdefault('meta', {})
    also = [norm_rel(x) for x in (meta.get('also') or [])]
    r = norm_rel(rel)
    if r and r != norm_rel(meta.get('path')) and r not in also:
        also.append(r)
        meta['also'] = also


def keep_copies(graph, nid, prev_path):
    """节点原来指着的那份文件别弄丢：主副本换成新编的这份之后，原来那份记进副本清单。"""
    meta = (graph['nodes'].get(nid) or {}).setdefault('meta', {})
    prev = norm_rel(prev_path)
    also = [norm_rel(x) for x in (meta.get('also') or [])]
    if prev and prev != norm_rel(meta.get('path')) and prev not in also:
        also.append(prev)
        meta['also'] = also


def remove_source(graph, rel):
    """把一份文档从图谱里摘掉：文档节点、连着它的边，以及因此再没有任何边的实体/概念点。
    这份文件只是某个节点的其中一个副本时，只把它从副本清单里去掉，节点留给其余副本。"""
    rel = norm_rel(rel)
    if not rel:
        return 0
    ids, changed = set(), 0
    for k in _nodes_at(graph, rel):
        meta = graph['nodes'][k].setdefault('meta', {})
        also = [norm_rel(x) for x in (meta.get('also') or []) if norm_rel(x) != rel]
        if norm_rel(meta.get('path')) == rel:
            if also:
                meta['path'] = also.pop(0)       # 主副本没了，其余副本顶上
            else:
                ids.add(k)                        # 仅此一份：整个节点摘掉
        meta['also'] = also
        changed += 1
    if not ids:
        return changed
    graph['edges'] = [e for e in graph['edges'] if e['from'] not in ids and e['to'] not in ids]
    touch = edge_touch(graph)
    gone = 0
    for k in list(graph['nodes']):
        n = graph['nodes'][k]
        if k in ids or (n.get('type') in SOURCE_KINDS and not touch[k]):
            del graph['nodes'][k]
            gone += 1
    return changed + gone


def _repoint(graph, old, new):
    """改名/移动：这个路径上的文档节点改指过去；是目录的话，它下面的也都跟着改。
    主副本和副本清单一起改。"""
    old, new = norm_rel(old), norm_rel(new)
    if not old or not new or old == new:
        return 0

    def map_rel(r):
        if r == old:
            return new
        if r.startswith(old + '/'):
            return new + r[len(old):]
        return None

    n = 0
    for nd in graph['nodes'].values():
        if nd.get('type') != 'source':
            continue
        meta = nd.setdefault('meta', {})
        m = map_rel(norm_rel(meta.get('path')))
        if m:
            meta['path'] = m
            nd['label'] = os.path.basename(m)
            n += 1
        also = [norm_rel(x) for x in (meta.get('also') or [])]
        if also:
            new_also = [map_rel(x) or x for x in also]
            if new_also != also:
                meta['also'] = new_also
                n += 1
    return n





def _apply_op(graph, op):
    if op.get('op') == 'remove':
        return remove_source(graph, op.get('rel'))
    if op.get('op') == 'move':
        return _repoint(graph, op.get('rel'), op.get('to'))
    return 0


def _enqueue(ops):
    with ru.FileLock(OPS_LOCK, timeout=10):
        with open(OPS_FILE, 'a', encoding='utf-8') as f:
            for op in ops:
                f.write(json.dumps(op, ensure_ascii=False) + '\n')


def apply_pending(graph):
    """执行网页递来的待办（下架、改名）。返回实际改动的节点数。"""
    n = 0
    try:
        with ru.FileLock(OPS_LOCK, timeout=10):
            try:
                with open(OPS_FILE, encoding='utf-8') as f:
                    lines = f.readlines()
            except OSError:
                lines = []
            if not lines:
                return 0
            for ln in lines:
                try:
                    op = json.loads(ln)
                except ValueError:
                    continue
                try:
                    n += _apply_op(graph, op)
                except Exception as e:
                    ru.log.warning('图谱待办执行失败 %s: %s', ln.strip()[:80], e)
            with open(OPS_FILE, 'w', encoding='utf-8'):
                pass
    except Exception as e:
        ru.log.warning('读图谱待办失败: %s', e)
    return n


def _idle_edit(ops):
    """网页进程要改图谱：没有编译进程在跑就直接改文件；正在跑就记进待办。

    编译进程一批之内手里是一份内存图，每编完一篇整体存盘一次 —— 这时直接改文件会被它的
    下一次存盘覆盖掉。所以先拿它的锁探一下：拿得到说明它没在跑。
    返回摘掉/改动的节点数，或者 'deferred'（已记入待办，下一批开头执行）。
    """
    try:
        lock = ru.FileLock(WORKER_LOCK, timeout=0)
        lock.acquire()
    except Exception:
        _enqueue(ops)
        return 'deferred'
    try:
        graph = wc.load_graph()
        n = sum(_apply_op(graph, op) for op in ops)
        if n:
            wc.save_graph(graph)
        return n
    finally:
        lock.release()


def notify_removed(rels):
    """网页下架了文档：图谱里马上摘掉（走 _idle_edit）。"""
    ops = [{'op': 'remove', 'rel': norm_rel(r)} for r in (rels or []) if norm_rel(r)]
    return _idle_edit(ops) if ops else 0


def notify_moved(old, new):
    """网页改名/移动了文档：图谱里的路径和名字跟着改（走 _idle_edit）。"""
    if not norm_rel(old) or not norm_rel(new):
        return 0
    return _idle_edit([{'op': 'move', 'rel': norm_rel(old), 'to': norm_rel(new)}])


# ---- 知识页的类别、标签 → 图谱文档节点 ----------------------------------------------
# 用户定的四级结构：宇宙（知识中枢）→ 大分类 → 细分类 → 文章。系统里现成的分级就是知识页：
# 大模型给每篇文档判一个类别（制度/技术方案/项目/汇报/规范/其他）和几个主题标签。
# 以前这两样只存在知识页里，图谱节点不知道自己属于哪一类 —— 这里把它们盖到节点上，
# 并且每批都盖一遍：大模型修正了分类，图谱最晚下一批就跟着变。
KPAGES_DIR = config.KB_KPAGE_DIR


def kpage_index():
    """知识页按原文路径索引：{相对路径: {'category': …, 'tags': […]}}。只读类别和标签，不读要点。"""
    out = {}
    try:
        names = os.listdir(KPAGES_DIR)
    except OSError:
        return out
    for fn in names:
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(KPAGES_DIR, fn), encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        src = norm_rel(str(d.get('source') or ''))
        cat = str(d.get('category') or '').strip()[:24]
        if not src or not cat:
            continue
        tags = []
        for t in (d.get('tags') or []):
            t = str(t).strip()[:24]
            if t and t not in tags:
                tags.append(t)
        out[src] = {'category': cat, 'tags': tags[:8]}
    return out


def _rel_key(p):
    """相对 workdocs 的路径；sources/、workdocs/ 两级前缀都去掉（norm_rel 只去一级）。"""
    p = norm_rel(p)
    while True:
        q = norm_rel(p)
        if q == p:
            return p
        p = q


def _doc_paths(n):
    """文档节点对应的原文相对路径：主副本在前，其余副本在后。"""
    m = n.get('meta') or {}
    return [_rel_key(p) for p in [m.get('path')] + list(m.get('also') or []) if p]


def docs_missing_pages(graph, limit=30, first=(), skip=()):
    """图谱里有节点、却还没有知识页的文档（盘上还在的）。first 里的排最前（本批刚编译的），其余按路径。
    skip 里的不再列（试过几次都生成不了的，每批都重试一次要白耗一两分钟）。"""
    pages = kpage_index()
    skip = set(skip)
    seen, out = set(), []
    for n in (graph.get('nodes') or {}).values():
        if not isinstance(n, dict) or n.get('type') != 'source':
            continue
        paths = _doc_paths(n)
        if not paths or any(pages.get(p) for p in paths):
            continue
        full = os.path.join(config.KB_WORKDOCS_DIR, *paths[0].split('/'))
        if full in skip:
            continue
        if os.path.isfile(full):
            seen.add(full)
            out.append(full)
    head = [p for p in first if p in seen]
    return head + sorted(p for p in out if p not in set(head))[:max(0, limit - len(head))]


def ensure_pages(paths, allow_ocr=True, limit_s=0, on_fail=None):
    """给已经有图谱节点、却还没有知识页的文档补知识页（类别 + 标签）。

    连续 3 篇失败就停（多半是模型调不通），返回 (成功, 失败, 是否中止)。allow_ocr=False 时不碰 OCR。
    写盘和 knot.main 一个路数；knot.main 靠「已有知识页的不再生成」认它们，不用另记进度。
    """
    import doc_pipeline
    import knot
    made = failed = streak = 0
    t0 = time.time()
    for p in paths:
        if limit_s and time.time() - t0 > limit_s:
            break
        try:
            if allow_ocr:
                page = knot.gen_page(p)
            else:
                orig = doc_pipeline.convert_to_md
                doc_pipeline.convert_to_md = lambda path, allow_ocr=True, _o=orig: _o(path, allow_ocr=False)
                try:
                    page = knot.gen_page(p)
                finally:
                    doc_pipeline.convert_to_md = orig
        except Exception as e:
            # 白天模式不跑 OCR：扫描件这时必然报「内容不足」，这不是这份文档的错。
            # 记进搁置会让它白等一周（夜里带 OCR 一跑就成 —— 2026-12-12 实测
            # 「专家签字页.pdf」「专家评审意见.pdf」两例，白天判失败、夜里一次成功）。
            if not allow_ocr and '内容不足' in str(e):
                ru.log.info('补知识页暂缓（白天不跑 OCR，留给夜里）%s', os.path.basename(p)[:40])
                continue
            failed += 1
            streak += 1
            ru.log.warning('补知识页失败 %s: %s', os.path.basename(p)[:40], str(e)[:100])
            if on_fail:
                try:
                    on_fail(p)
                except Exception:
                    pass
            if streak >= 3:
                return made, failed, True
            continue
        streak = 0
        ru.write_json(os.path.join(KPAGES_DIR, str(page.get('id') or 'page') + '.json'), page)
        made += 1
    return made, failed, False


def stamp_categories(graph, pages=None):
    """把知识页的类别、标签盖到文档节点上（meta.cat / meta.tags）。没有知识页的不动。返回改动的节点数。"""
    pages = kpage_index() if pages is None else pages
    changed = 0
    for n in (graph.get('nodes') or {}).values():
        if not isinstance(n, dict) or n.get('type') != 'source':
            continue
        m = n.get('meta')
        if not isinstance(m, dict):
            m = n['meta'] = {}
        info = None
        for p in _doc_paths(n):
            info = pages.get(p)
            if info:
                break
        if not info:
            continue
        if m.get('cat') != info['category'] or m.get('tags') != info['tags']:
            m['cat'] = info['category']
            m['tags'] = list(info['tags'])
            changed += 1
    return changed


def stale_stats(graph, tried=None):
    """体检用：文档节点里路径有效 / 空占位 / 带着抽取结果却指向不存在文件的各有多少。

    「指向不存在」再分两种，否则体检会永远报同一条警告（2026-12-12 实测：3 个节点在
    night.log 里每批都写「同名多处、还没定」，doctor 照样每 30 分钟 WARN 一次，永远好不了）：
      · pending    —— 还没比对过（或实体变多了），下一批对账会处理；
      · undecided  —— 比对过、盘上确实有多份同名副本，自动定不了哪一份（记在 tried 里）。
                     知识没丢，只是「点开原文」找不到文件；属于已知残留，不该按故障报。
    """
    nodes = graph['nodes']
    touch = edge_touch(graph)
    if tried is None:
        tried = _load_tried()
    out = {'total': 0, 'valid': 0, 'empty': 0, 'stale': 0, 'undecided': 0, 'pending': 0}
    for k, n in nodes.items():
        if n.get('type') != 'source':
            continue
        out['total'] += 1
        if not touch[k]:
            out['empty'] += 1
            continue
        p = (n.get('meta') or {}).get('path')
        if p and os.path.exists(os.path.join(config.KB_WORKDOCS_DIR, norm_rel(p))):
            out['valid'] += 1
        else:
            out['stale'] += 1
            if k in tried:
                out['undecided'] += 1
    out['pending'] = out['stale'] - out['undecided']
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    apply = '--apply' in argv
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    graph = wc.load_graph()
    before = stale_stats(graph)
    print('对账前：文档节点 %(total)d（路径有效 %(valid)d / 空占位 %(empty)d / 指向已不存在的文件 %(stale)d）' % before)
    if not apply:
        print('（只报告；加 --apply 才真改。平时不用手工跑：night_worker 每批开始会自动对账。）')
        return 0
    import night_worker as nw
    docs = nw.collect_docs(0)
    pending = apply_pending(graph)
    st = reconcile_sources(graph, docs, resolve_budget_s=120.0, unlisted=unlisted_set(), tried=_load_tried())
    al = link_aliases(graph)
    rel = link_related_docs(graph)
    co = link_cooccurrence(graph)
    mark_related_full()
    wc.save_graph(graph)
    after = stale_stats(graph)
    print('图谱待办：执行 %d 项' % pending)
    print('对账结果：', json.dumps(st, ensure_ascii=False))
    print('同名实体关联边 %d 条；文档相关边 %d 条；实体共现边 新增 %d / 更新 %d 条' % (al, rel, co['added'], co['updated']))
    print('对账后：文档节点 %(total)d（路径有效 %(valid)d / 空占位 %(empty)d / 指向已不存在的文件 %(stale)d）' % after)
    return 0


if __name__ == '__main__':
    sys.exit(main())
