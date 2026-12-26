# ruff: noqa: E501, E702, F841, I001
#!/usr/bin/env python3
"""知识星云：把知识图谱聚合成一张星云图的数据底稿。

输出严格是渲染层要的三段式：
    {'clusters': [{id,name,color}], 'nodes': [{id,label,cluster}], 'links': [{from,to,w}]}

原则与 neural.py 一致：
  1. 只读，不改任何状态；
  2. 任何一步失败都降级成空底稿，绝不把异常抛给主站；
  3. 结果缓存 60s —— 全库 1.6 万点、8.6 万边，每次请求都全量排序会拖慢页面。

选点口径（不是全画，是「画得出来且有信息量」）：
  - 每个类型按**度数**取前若干名。星云的视觉是「中心亮、边缘暗」，
    度数高的节点天然该在簇心，度数低的画上去只是一层看不见的灰；
  - 每类有配额（见 QUOTAS），保证小类（决策/想法/对话）不被大类挤掉；
  - 连线只保留两端都被选中的，按权重取前 LINK_MAX 条；跨簇的「桥」单独保底配额；
  - 节点名截到 LABEL_MAX 个字，文件名类标签本来就很长，完整名字在悬停卡片里给。
"""
import hashlib
import json
import os
import threading
import time

CACHE_TTL = 60.0
# 底稿「新鲜」窗口。超过它**不重建**，先把旧底稿发出去、后台再重算：
# 全量重算实测 1.9s（NAS 单核），以前以 60s 为 TTL 同步重建，
# 用户隔一会儿打开页面就正好撞上这 1.9s，表现为「第一下很卡、等半天」。
GRAPH_TTL = 180.0
_cache = {'ts': 0.0, 'data': None, 'blob': None, 'etag': '', 'sig': ''}
_search_cache = {'ts': 0.0, 'graph': None, 'adj': None}
_lock = threading.Lock()
_refresh_lock = threading.Lock()
_refreshing = [False]
# 坐标缓存：sig -> [(x,y)]。布局 0.5s、只在数据变化时算，同一份数据反复重算没有意义。
_layout_cache = {}
_layout_lock = threading.Lock()

# 类型 -> (显示名, 颜色, 配额)
# 颜色要和深空底拉开：太灰的簇在星云里会糊成一片，看不出来是六类
# 顺序 = 环形上的角度顺序。相邻两个颜色要拉开（青/绿/紫/粉/金/蓝），
# 否则同类色挨在一起会在叠加区糊成一片白（2026-12-08 实测：青+紫相邻必成白团）。
CLUSTERS = [
    ('entity',       '实体',   '#38BDF8', 430),
    ('conversation', '对话',   '#34D399',  70),
    ('concept',      '概念',   '#A78BFA', 430),
    ('idea',         '想法',   '#F472B6',  70),
    ('decision',     '决策',   '#FBBF24',  70),
    ('source',       '文档',   '#4C8DFF', 300),
]
TYPE2CLUSTER = {cid: cid for cid, _, _, _ in CLUSTERS}

LABEL_MAX = 22
# 连线数：900 条时 838 个点平均每点只摊到一条，画面上连不成网，只有几根直铁丝
# （2026-12-08 用户实测反馈「没有连线、关系看不出来」）。提到 4200 且跨簇保底，
# 才能织出"关系"的密度；每条约 8 个 float，内存/解析都还很小。
LINK_MAX = 4200
# 跨簇边保底：两簇之间的桥说明"这类知识跟那类有关"，比簇内一团连线更能读出结构，
# 所以先按权重取够 CROSS_MAX 条跨簇边，再用簇内边补满 LINK_MAX。
# 但必须**按簇对配额**：权重最高的那些边几乎全落在同一对簇上（实体↔文档），
# 1400 条平行线叠成一根白色光柱（2026-12-08 实测）。每对簇上限 CROSS_PER_PAIR 条，
# 桥才会分散成关系网，而不是一根水管。
CROSS_MAX = 420
CROSS_PER_PAIR = 16
# 1 跳补邻居：只按度数取 850 个点时，838/16438≈5%，一个度 29 的点在画面上
# 平均只有 1.5 个可见邻居 —— 用户点开一颗星只看到一根线，等于「关系画不出来」。
# 把已选点的邻居补进来，边才连得成网。
NEIGHBOR_FILL = 0
# 实时增长：只按度数挑，新入库的知识永远在边缘，图上就永远看不出增加。
# 额外取最近创建的一批节点，并给每个最近节点保底 2 条边，让新星星有名字、
# 有连线，前端能看出「图谱刚刚长出来」。配额小，不改变总体密度。
RECENT_QUOTA = 80
RECENT_LINKS = 2
# 最近新增/被修正的边（LLM 深层关联、自动跨页关联）也要进画布；它们权重通常很低，
# 如果只按权重截断，用户永远看不到这些新逻辑关系。
RECENT_EDGE_QUOTA = 120
MIN_LINK_W = 1


def _label(nid, n):
    """返回 (画布标签, 完整名)。画布上名字最多 22 字，卡片里给全名。"""
    lab = (n.get('label') or '').strip() or nid
    lab = lab.replace('\n', ' ').strip()
    if len(lab) > LABEL_MAX:
        return lab[:LABEL_MAX - 1] + '…', lab
    return lab, lab


def _build():
    from . import legacy_graph as app
    g = app.get_graph()
    nodes = g.get('nodes') or {}
    edges = g.get('edges') or []

    deg_in = {}
    deg_out = {}
    for e in edges:
        f, t = e.get('from'), e.get('to')
        if f:
            deg_out[f] = deg_out.get(f, 0) + 1
        if t:
            deg_in[t] = deg_in.get(t, 0) + 1

    def score(nid):
        return deg_out.get(nid, 0) + deg_in.get(nid, 0)

    # 按类型分桶，取度数前 N
    buckets = {}
    for nid, n in nodes.items():
        t = n.get('type')
        if t in TYPE2CLUSTER:
            buckets.setdefault(t, []).append(nid)

    picked = {}
    for cid, _name, _color, quota in CLUSTERS:
        arr = buckets.get(cid) or []
        arr.sort(key=score, reverse=True)
        for nid in arr[:quota]:
            picked[nid] = cid

    # 1 跳补邻居：见 NEIGHBOR_FILL 注释。补进来的点按全库度数排序取前 N，
    # 簇心仍然是高价值的点，不至于把星云摊平。
    adj = {}
    for e in edges:
        a, b = e.get('from'), e.get('to')
        if not a or not b or a == b:
            continue
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    extra = {}
    for nid in list(picked):
        for m in adj.get(nid, ()):
            if m in picked or m in extra:
                continue
            if (nodes.get(m) or {}).get('type') in TYPE2CLUSTER:
                extra[m] = score(m)
    for m, _s in sorted(extra.items(), key=lambda kv: -kv[1])[:NEIGHBOR_FILL]:
        picked[m] = (nodes.get(m) or {}).get('type')

    # 最近创建的节点：即使度数为 0 也试着放进画布，让知识增加在图上可见。
    recent_ids = set()
    if RECENT_QUOTA > 0:
        def _created(nid):
            return str((nodes.get(nid) or {}).get('created') or '')
        recent = [nid for nid, n in nodes.items()
                  if n.get('type') in TYPE2CLUSTER and nid not in picked]
        recent.sort(key=lambda nid: (_created(nid), nid), reverse=True)
        for nid in recent[:RECENT_QUOTA]:
            picked[nid] = (nodes.get(nid) or {}).get('type')
            recent_ids.add(nid)

    # 最近新增/被修正的关系边：LLM 深层关联（包含/依赖/支撑/演进/对立）权重通常只有 1，
    # 如果只按权重取前 4200 条，它们永远进不了画布。这里按 created/updated 取最近一批，
    # 连同两端节点一起纳入抽样，并在下面强制保留这些边。
    recent_edge_keys = set()
    recent_mark = set(recent_ids)
    if RECENT_EDGE_QUOTA > 0:
        redges = []
        for e in edges:
            ts = str(e.get('updated') or e.get('created') or '')
            if ts:
                redges.append((ts, e))
        redges.sort(key=lambda x: x[0], reverse=True)
        for _ts, e in redges[:RECENT_EDGE_QUOTA]:
            a, b = e.get('from'), e.get('to')
            if not a or not b or a == b:
                continue
            ta = (nodes.get(a) or {}).get('type')
            tb = (nodes.get(b) or {}).get('type')
            if ta not in TYPE2CLUSTER or tb not in TYPE2CLUSTER:
                continue
            picked.setdefault(a, ta)
            picked.setdefault(b, tb)
            et = str(e.get('type') or 'related')
            recent_edge_keys.add((a, b, et) if a < b else (b, a, et))
            recent_mark.add(a); recent_mark.add(b)

    # 连线：两端都在，按「无向点对 + 关系类型」去重，保留高权重，按权重降序截断。
    # 关系类型进 power payload：同一条线是「提到 / 共现 / 属于 / 负责 / 支撑」有本质区别。
    seen = set()
    cand = []
    for e in edges:
        a, b = e.get('from'), e.get('to')
        if a not in picked or b not in picked or a == b:
            continue
        et = str(e.get('type') or 'related')
        key = (a, b, et) if a < b else (b, a, et)
        if key in seen:
            continue
        seen.add(key)
        w = e.get('weight') or 1
        try:
            w = float(w)
        except (TypeError, ValueError):
            w = 1.0
        if w < MIN_LINK_W:
            continue
        cand.append((w, a, b, et))
    cand.sort(key=lambda x: -x[0])
    # 最近节点的边不走跨簇配额（它们通常是新文档→老实体），否则全被高权重老边挤掉，
    # 新节点就成孤星、被下面的 linked 检查删掉。每个最近节点保底 2 条。
    forced = []
    forced_keys = set()
    cand_by_key = {}
    for t in cand:
        k = (t[1], t[2], t[3]) if t[1] < t[2] else (t[2], t[1], t[3])
        cand_by_key.setdefault(k, t)
    if recent_ids:
        by_node = {}
        for t in cand:
            by_node.setdefault(t[1], []).append(t)
            by_node.setdefault(t[2], []).append(t)
        for rid in sorted(recent_ids):
            for t in by_node.get(rid, [])[:RECENT_LINKS]:
                key = (t[1], t[2], t[3]) if t[1] < t[2] else (t[2], t[1], t[3])
                if key in forced_keys:
                    continue
                forced_keys.add(key)
                forced.append(t)
    for key in recent_edge_keys:
        if key in forced_keys:
            continue
        t = cand_by_key.get(key)
        if t is None:
            continue
        forced_keys.add(key)
        forced.append(t)
    # 每点保底 2 条边：纯按权重取，配额会被 hub 之间的边吃光，边缘点一根线都没有，
    # 用户点开只看到 1 根线（2026-12-08 实测「关联 1 · 全库 27」）。
    # 先给每个点保住前 2 条，剩下的再按权重分——网才铺得开。
    per_node = {}
    guar, rest = [], []
    for t in cand:
        a, b = t[1], t[2]
        if ((a, b, t[3]) if a < b else (b, a, t[3])) in forced_keys:
            continue
        if picked[a] != picked[b]:
            rest.append(t)          # 跨簇边不走保底，统一交给下面的簇对配额
            continue
        if per_node.get(a, 0) < 2 or per_node.get(b, 0) < 2:
            per_node[a] = per_node.get(a, 0) + 1
            per_node[b] = per_node.get(b, 0) + 1
            guar.append(t)
        else:
            rest.append(t)
    cross = [t for t in rest if picked[t[1]] != picked[t[2]]]
    inner = [t for t in rest if picked[t[1]] == picked[t[2]]]
    # 按簇对配额取跨簇边：同一对簇之间只留权重最高的 CROSS_PER_PAIR 条，
    # 否则最高权重的那一对会独占全部配额、在画面上叠成一根白柱。
    per_pair = {}
    kept_cross = []
    for t in cross:
        a, b = t[1], t[2]
        ca, cb = picked[a], picked[b]
        k = (ca, cb) if ca < cb else (cb, ca)     # 按**簇对**配额，不是按节点对
        n = per_pair.get(k, 0)
        if n >= CROSS_PER_PAIR:
            continue
        per_pair[k] = n + 1
        kept_cross.append(t)
        if len(kept_cross) >= CROSS_MAX:
            break
    keep_cross = len(kept_cross)
    budget = max(0, LINK_MAX - len(forced) - len(guar) - keep_cross)
    cand = forced + guar + kept_cross + inner[:budget]

    # 一条边都没留下的点（补邻居补进来的边缘点）在图上只是游离的孤星，
    # 点了也看不到任何关系，直接不画，省得用户点了个「什么都没有」。
    linked = set()
    for _w, a, b, _t in cand:
        linked.add(a); linked.add(b)

    # 每个点的可见邻居：全景靠线看「哪些簇有往来」，单点靠名字看「它跟谁有关」。
    # 画面上一个度 32 的点只连得到 2 根线，光看线会以为它很孤立——卡片里列出邻居名，
    # 关系才读得出来（2026-12-08 用户实测：点开一颗星只看到两根线）。
    nbmap = {}
    for _w, a, b, _t in cand:
        nbmap.setdefault(a, []).append(b)
        nbmap.setdefault(b, []).append(a)

    out_nodes = []
    for nid, cid in picked.items():
        if nid not in linked:
            continue
        short, full = _label(nid, nodes[nid] or {})
        n = {'id': nid, 'label': short, 'cluster': cid, 'd': score(nid)}
        if nid in recent_mark:
            n['r'] = 1
        # 文档节点带上真实路径：关系网里点一颗文档星要能进详细页（用户 2026-12-11
        # 「关联性也没有」——从图谱点进去是最短的一条路）。只给 source，实体不需要。
        if (nodes[nid] or {}).get('type') == 'source':
            _p = ((nodes[nid] or {}).get('meta') or {}).get('path')
            if _p:
                n['p'] = _p
        if full != short:
            n['full'] = full        # 只在被截断时才带全名，省一半体积
        # 只带名字，不带 id：卡片只需要「跟谁有关」，不需要再点进去（体积也小一半）。
        # nbt 与 nb 一一对应：右侧面板要按「文档/实体/概念」分组列，光有名字分不出类型
        # （2026-12-09 用户：点一颗星要能看出关联的是文件还是实体）。
        nbs = []
        nbt = []
        for x in (nbmap.get(nid) or [])[:6]:
            lb = _label(x, nodes.get(x) or {})[0]
            if lb and lb not in nbs:
                nbs.append(lb)
                nbt.append((nodes.get(x) or {}).get('type') or '')
        if nbs:
            n['nb'] = nbs
            n['nbt'] = nbt
        out_nodes.append(n)

    clusters = [{'id': cid, 'name': name, 'color': color}
                for cid, name, color, _q in CLUSTERS]

    stats = {}
    try:
        stats = app.get_all_stats() or {}
    except Exception:
        pass

    return {
        'ts': int(time.time()),
        'clusters': clusters,
        'nodes': out_nodes,
        'links': [{'from': a, 'to': b, 'w': w, 't': t} for w, a, b, t in cand],
        'meta': {
            'shown_nodes': len(out_nodes),
            'shown_links': len(cand),
            'total_nodes': len(nodes),
            'total_edges': len(edges),
            'docs': int(stats.get('index_sources') or stats.get('docs') or 0),
        },
    }


def _empty():
    return {
        'ts': int(time.time()), 'degraded': True,
        'clusters': [{'id': cid, 'name': name, 'color': color}
                     for cid, name, color, _q in CLUSTERS],
        'nodes': [], 'links': [],
        'meta': {'shown_nodes': 0, 'shown_links': 0, 'total_nodes': 0, 'total_edges': 0, 'docs': 0},
    }


def _graph_key():
    """当前 graph.json 的 (mtime_ns, size)。

    S-633：编译任务是子进程（fast_compile.py / night_worker.py），它调用的
    invalidate() 清的是子进程自己的 _cache，碰不到本进程；只靠 TTL 会让刚编译完的
    图谱最多 180 秒仍显示旧底稿。每次取底稿时比一下文件键，变了就按过期处理。
    """
    try:
        from kb_core.knowledge import wiki_compiler
        st = os.stat(wiki_compiler.GRAPH_FILE)
        return (st.st_mtime_ns, st.st_size)
    except Exception:
        return (0, 0)


def _stale(age):
    """底稿是否该重算：超过 TTL，或磁盘上的 graph.json 已被别的进程改过。"""
    return age > GRAPH_TTL or _cache.get('graph_key') != _graph_key()


def _build_store():
    """重算一次底稿，并把 JSON 文本、ETag、签名一起缓存。

        为什么要连文本一起存：/api/nebula.js 每次都要发这 1.19MB，
        每条请求再 json.dumps 一遍是白花钱（实测 18ms/次），存下来直接吐。
    """
    graph_key = _graph_key()
    try:
        data = _build()
    except Exception:
        try:
            from kb_core import rag_utils as ru
            ru.log.exception('nebula_data: 聚合失败，返回空底稿')
        except Exception:
            pass
        data = _empty()
    # 防止 </script> 截断：JSON 里的 < 统一转义成 \u003c
    # sig：前端发现「抽样图内容真的变了」的唯一凭据（加/删节点、加/删关系、权重或
    # 关系类型变化都要让它变）。不再用「首尾节点 + 数量」这种弱哈希——LLM 修正关系
    # 类型/权重时首尾往往不变，弱哈希会骗前端说没变化。
    try:
        _ns = data.get('nodes') or []
        _ls = data.get('links') or []
        _parts = []
        for _n in sorted(_ns, key=lambda x: str(x.get('id', ''))):
            _parts.append('n|%s|%s|%s|%s|%s' % (
                _n.get('id', ''), _n.get('cluster', ''), _n.get('label', ''),
                _n.get('d', ''), _n.get('r', '')))
        for _l in sorted(_ls, key=lambda x: (str(x.get('from', '')), str(x.get('to', '')), str(x.get('t', '')))):
            _parts.append('l|%s|%s|%s|%s' % (
                _l.get('from', ''), _l.get('to', ''), _l.get('w', ''), _l.get('t', '')))
        data['sig'] = hashlib.md5('\n'.join(_parts).encode('utf-8')).hexdigest()[:12]
    except Exception:
        data['sig'] = ''
    # 坐标在服务端算（前端那份 260 轮力的 JS 实测 899ms，是「第一下很卡」的主因）。
    # 失败就不带坐标，前端会自己 layout() 兜底 —— 图还是要画得出来。
    try:
        from . import nebula_layout
        sig = data.get('sig') or ''
        with _layout_lock:
            pos = _layout_cache.get(sig)
        if pos is None or len(pos) != len(data.get('nodes') or []):
            pos = nebula_layout.compute(data.get('nodes') or [], data.get('links') or [])
            if pos:
                with _layout_lock:
                    if len(_layout_cache) >= 4:
                        _layout_cache.clear()
                    _layout_cache[sig] = pos
        if pos:
            for nd, (px_, py_) in zip(data['nodes'], pos):
                nd['x'] = px_; nd['y'] = py_
            data.setdefault('meta', {})['layout'] = 'server'
    except Exception:
        try:
            from kb_core import rag_utils as _ru
            _ru.log.warning('nebula_data: 坐标预计算失败，前端会自己布局', exc_info=True)
        except Exception:
            pass
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    etag = hashlib.md5(blob.encode('utf-8')).hexdigest()[:16]
    with _lock:
        _cache.update(ts=time.time(), data=data, blob=blob, etag=etag, sig=etag[:10],
                      graph_key=graph_key)
        return dict(_cache)


def _spawn_refresh():
    """后台重算。同一时刻只跑一个，跑完才允许下一个。"""
    if not _refresh_lock.acquire(blocking=False):
        return
    if _refreshing[0]:
        _refresh_lock.release()
        return

    def _work():
        try:
            _build_store()
        except Exception:
            pass
        finally:
            _refreshing[0] = False
            _refresh_lock.release()

    _refreshing[0] = True
    try:
        threading.Thread(target=_work, name='nebula-refresh', daemon=True).start()
    except Exception:
        _refreshing[0] = False
        _refresh_lock.release()


def payload():
    """带缓存 + 过期先发旧值 + 全量兜底的取数入口。永不抛异常。"""
    with _lock:
        data = _cache['data']
        age = time.time() - _cache['ts']
    if data is None:
        return _build_store()['data']
    if _stale(age):
        _spawn_refresh()          # 旧值照发，重建在后台，用户不等
    return data


def invalidate():
    """图谱一写入就标脏：下一次 /api/nebula* 请求会后台重算，不必等 3 分钟 TTL。

    LLM 修正关系类型、增删边，或新文档入图时，wiki_compiler.save_graph() 会调用这里；
    旧底稿先照发，重算完成后 sig 变化，前端下一轮 meta 轮询就会拉新图。"""
    with _lock:
        _cache['ts'] = 0.0


def payload_js():
    """返回 (window.__NEBULA_DATA__ 的 JSON 文本, ETag)。给 /api/nebula.js 用。"""
    with _lock:
        blob = _cache['blob']
        etag = _cache['etag']
        age = time.time() - _cache['ts']
    if blob is None:
        c = _build_store()
        return c['blob'], c['etag']
    if _stale(age):
        _spawn_refresh()
    return blob, etag


def warm():
    """启动时预热：进程刚起、或在后台闲置很久之后，第一个访客不用付 1.9s。"""
    try:
        payload()
    except Exception:
        pass


def _search_index():
    """检索索引：全库节点 + 邻接表，60s 缓存（和星云底稿同节奏）。

    为什么不复用 _build 里的 nbmap：那张表只含「画出来的 318 个点」。
    用户在搜索框里找的多半是没画出来的点（1.7 万点只画得出 300 来个），
    所以要一份全库的邻接表 —— 8.6 万条边扫一遍约 60ms，比每次请求重扫划算。
    """
    now = time.time()
    with _lock:
        if _search_cache['adj'] is not None and now - _search_cache['ts'] < CACHE_TTL:
            return _search_cache
    from . import legacy_graph as app
    g = app.get_graph()
    nodes = g.get('nodes') or {}
    edges = g.get('edges') or []
    adj = {}
    for e in edges:
        a, b = e.get('from'), e.get('to')
        if not a or not b or a == b:
            continue
        try:
            w = float(e.get('weight') or 1)
        except (TypeError, ValueError):
            w = 1.0
        adj.setdefault(a, []).append((w, b))
        adj.setdefault(b, []).append((w, a))
    with _lock:
        _search_cache.update(ts=now, graph=g, adj=adj)
    return _search_cache


def search(q, limit=12):
    """按名字检索全库节点，带回它的类型、度数和最相关的邻居。

    排序口径：名完全相同 > 以它开头 > 名字短 > 度数高。
    星云图上看不到的点，检索到之后前端会把它「钉」到画面中心（见 draw_virtual），
    这样「搜出来就能看见它跟谁连着」这件事才能成立。
    """
    q = (q or '').strip()
    if not q:
        return {'q': q, 'total': 0, 'items': []}
    try:
        limit = max(1, min(30, int(limit)))
    except (TypeError, ValueError):
        limit = 12
    idx = _search_index()
    nodes = idx['graph'].get('nodes') or {}
    adj = idx['adj']
    ql = q.lower()
    hits = []
    for nid, n in nodes.items():
        lab = (n.get('label') or nid) or ''
        if ql in lab.lower() or ql in nid.lower():
            hits.append(nid)

    def _k(nid):
        lab = ((nodes.get(nid) or {}).get('label') or nid).lower()
        return (0 if lab == ql else 1 if lab.startswith(ql) else 2, len(lab), -len(adj.get(nid) or ()))

    hits.sort(key=_k)
    out = []
    for nid in hits[:limit]:
        n = nodes.get(nid) or {}
        # 邻居用**完整名**，不用画布上的截断名：面板里要能点着名字继续查，
        # 截成「附件2网络安全和信息化项目费用编制…」之后点下去永远匹配不到原节点。
        # 同一对节点之间常有多条边（不同关系类型），按名字去重，否则列表里出现两次同样的名字。
        nbs = []
        seen_lb = set()
        for _w, other in sorted(adj.get(nid) or [], key=lambda t: -t[0])[:14]:
            o = nodes.get(other) or {}
            lb = (o.get('label') or other)
            if lb in seen_lb:
                continue
            seen_lb.add(lb)
            nbs.append({'l': lb, 't': o.get('type') or ''})
            if len(nbs) >= 10:
                break
        out.append({
            'id': nid,
            'label': _label(nid, n)[0],
            'full': (n.get('label') or nid),
            'type': n.get('type') or '',
            'deg': len(adj.get(nid) or ()),
            'nb': nbs,
        })
    return {'q': q, 'total': len(hits), 'items': out}


def render_page():
    """返回图谱页的**骨架**，数据由 api/nebula.js 延迟加载。

    为什么不再内联数据（2026-12-10 改）：
      内联时整页 795KB（含 1.19MB JSON），浏览器必须把这坨解析完才能画第一笔 ——
      实测首屏空白 1.2s（桌面、软件渲染），手机更久，用户的原话是「第一下很卡，等半天」。
      拆开后 HTML 只剩 ~66KB：骨架先上屏，数据（113KB gzip、带 ETag）并行取回再画图。
    模板改了不用重启（每次按 mtime 重读；2026-12-09 起换成平面图 templates/graph2d.html）。
    """
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'graph2d.html')
    try:
        with open(p, 'r', encoding='utf-8') as f:
            return f.read()
    except OSError:
        return '<!doctype html><meta charset="utf-8"><h1>星云模板缺失</h1>'
