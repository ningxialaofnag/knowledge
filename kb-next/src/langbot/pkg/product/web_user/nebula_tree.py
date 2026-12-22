# ruff: noqa: E501, E702, F841, I001
#!/usr/bin/env python3
"""层级视图的数据层：把分类索引变成「一级 → 二级 → 三级 → 文档」的树。

为什么单独一个模块：
    graph2d.html 是星云视图，层级视图是**同一页的另一个菜单**。两者共用
    「文档全集」这一份事实，但树要看的是归属与篇数，不是坐标与连线。
    数据来源全部只读，构建失败一律降级成空树，不把异常抛给页面。

依赖（由 tools/classify/p5_index.py 生成）：
    data/classify/tree_index.json   source -> 星系 / (来源, 主题)
    data/classify/galaxies_k14.json 星系名/描述/代表文档
    data/classify/tree_dialogue.json 对话来源/主题名
    data/classify/relations_demo.json 关系层样例（带 why/evidence）

文档文件根：sources/workdocs（实际文件），缺失时退回 sources，再不行标「仅索引」。
"""
import json
import os
import threading

from kb_core import config as _kb_config

CLASSIFY = os.path.join(_kb_config.KB_DATA_ROOT, 'classify')
DOC_ROOTS = [_kb_config.KB_WORKDOCS_DIR, _kb_config.KB_SOURCES_ROOT]

_lock = threading.Lock()
_cache = {'key': None, 'tree': None}


def _graph():
    from . import legacy_graph
    return legacy_graph.get_graph()


def _load_json(name, default):
    try:
        with open(os.path.join(CLASSIFY, name), 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _index():
    out = []
    for name in ('tree_index.json', 'renames.json', 'current.json'):
        try:
            out.append(os.stat(os.path.join(CLASSIFY, name)).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def _current():
    """分类设置应用后的结果（S-27/28/29）；没有就返回空，继续走旧离线文件。"""
    cur = _load_json('current.json', None)
    return cur if isinstance(cur, dict) and cur.get('business') and cur.get('dialogue') else None


def _build_from_current(cur):
    biz = cur.get('business') or {}
    dlg = cur.get('dialogue') or {}
    assign = cur.get('assignments') or {}
    bmap = assign.get('biz') or {}
    cmap = assign.get('conv') or {}
    submap = assign.get('biz_sub') or {}
    by_g, by_c = {}, {}
    for src, gid in bmap.items():
        by_g.setdefault(gid, []).append(src)
    for src, gid in cmap.items():
        by_c.setdefault(gid, []).append(src)
    biz_children = []
    for g in biz.get('galaxies') or []:
        gid = g.get('id')
        rows = by_g.get(gid) or []
        kids = []
        if g.get('children'):
            for ch in g['children']:
                n = sum(1 for s in rows if submap.get(s) == ch.get('id'))
                kids.append({'id': 'biz/%s/c:%s' % (gid, ch.get('id')), 'name': ch.get('name'),
                             'n': n, 'kind': 'galaxy', 'desc': ch.get('desc') or ''})
        else:
            dirs = {}
            for src in rows:
                d = _split(src)[0]
                dirs[d] = dirs.get(d, 0) + 1
            kids = [{'id': 'biz/%s/d:%s' % (gid, d), 'name': d, 'n': n, 'kind': 'dir',
                     'desc': '%d 篇' % n} for d, n in sorted(dirs.items(), key=lambda kv: -kv[1])][:80]
        biz_children.append({'id': 'biz/%s' % gid, 'name': g.get('name'), 'n': len(rows),
                             'kind': 'galaxy', 'desc': g.get('desc') or '', 'children': kids})
    biz_children.sort(key=lambda x: -x['n'])
    biz_domain = {'id': 'biz', 'name': '业务文档', 'n': len(bmap), 'kind': 'domain',
                  'desc': '%d 篇业务文档，按主题聚成 %d 个星系' % (len(bmap), len(biz_children)),
                  'children': biz_children}
    conv_children = []
    for ch in dlg.get('children') or []:
        cid = ch.get('id')
        conv_children.append({'id': 'conv/%s' % cid, 'name': ch.get('name'),
                              'n': len(by_c.get(cid) or []), 'kind': 'topic',
                              'desc': ch.get('desc') or '', 'fold': bool(ch.get('fold')),
                              'children': []})
    conv_children.sort(key=lambda x: -x['n'])
    conv_domain = {'id': 'conv', 'name': dlg.get('name') or '对话记录', 'n': len(cmap),
                   'kind': 'domain', 'desc': dlg.get('desc') or '', 'children': conv_children}
    return {'domains': [conv_domain, biz_domain], 'built': cur.get('built'), 'warn': []}


def _split(src):
    """source -> (顶层目录, 文件名, 月份)"""
    p = src.split('/')
    return (p[0] if p else ''), os.path.basename(src), _month(src)


def _month(src):
    # 2026-12/xxx.docx 或 对话/2026-12-08/... 都取年月
    for part in src.split('/')[:3]:
        if len(part) >= 7 and part[:4].isdigit() and part[4] == '-':
            return part[:7]
    return ''


def build():
    """构造整棵树（带缓存；索引文件 mtime 变了才重建）。"""
    m = _index()
    with _lock:
        if _cache['tree'] is not None and _cache['key'] == m:
            return _cache['tree']
    cur = _current()
    if cur:
        out = _build_from_current(cur)
        with _lock:
            _cache['tree'] = out
            _cache['key'] = m
        return out
    idx = _load_json('tree_index.json', None) or {}
    gal = _load_json('galaxies_k14.json', {'galaxies': []}).get('galaxies') or []
    # 人改过的名字放 renames.json（gid -> 新名）；AI 原名留在 galaxies_k14.json 不动，
    # 这正合「名字是标签、不是身份」：改名不触发重新分类（见 docs/PLAN-分类设置.md §4.4）。
    ren = _load_json('renames.json', {}) or {}
    for i, g in enumerate(gal):
        if ren.get(g.get('id')):
            gal[i] = dict(g, name=ren[g['id']])
    tree_d = _load_json('tree_dialogue.json', []) or []
    conv = idx.get('conv') or {}
    biz = idx.get('biz') or {}

    # ── 对话记录：来源 -> 主题 ──
    tmeta = {g.get('key'): g for g in tree_d}
    by_ch = {}
    for src, pair in conv.items():
        ch, t = (pair + [-1])[:2] if isinstance(pair, list) else (pair, -1)
        by_ch.setdefault(ch, []).append((src, int(t)))
    conv_children = []
    for ch, rows in sorted(by_ch.items(), key=lambda kv: -len(kv[1])):
        meta = tmeta.get(ch) or {}
        name = meta.get('name') or ch
        topics = meta.get('topics') or []
        groups = {}
        for src, t in rows:
            groups[t] = groups.get(t, 0) + 1
        kids = []
        for t, n in sorted(groups.items(), key=lambda kv: -kv[1]):
            if t < 0 or t >= len(topics):
                kids.append({'id': 'conv/%s/t%d' % (ch, t), 'name': '不细分', 'n': n,
                             'kind': 'topic', 'desc': '来源内不足 100 个会话，按日期看'})
            else:
                tt = topics[t]
                kids.append({'id': 'conv/%s/t%d' % (ch, t), 'name': tt.get('name') or '主题 %d' % (t + 1),
                             'n': n, 'kind': 'topic', 'desc': tt.get('desc') or ''})
        conv_children.append({'id': 'conv/%s' % ch, 'name': name, 'n': len(rows), 'kind': 'source',
                              'desc': '对话来源 · %d 个会话' % len(rows), 'children': kids})
    conv_domain = {'id': 'conv', 'name': '对话记录', 'n': len(conv), 'kind': 'domain',
                   'desc': '%d 个会话（DSH / 豆包 / 小米等客户端）' % len(conv), 'children': conv_children}

    # ── 业务文档：星系 -> 一级目录 ──
    by_g = {}
    for src, gid in biz.items():
        by_g.setdefault(gid, []).append(src)
    biz_children = []
    for g in gal:
        rows = by_g.get(g['id']) or []
        dirs = {}
        for src in rows:
            d = _split(src)[0]
            dirs[d] = dirs.get(d, 0) + 1
        kids = [{'id': 'biz/%s/d:%s' % (g['id'], d), 'name': d, 'n': n, 'kind': 'dir',
                 'desc': '%d 篇' % n} for d, n in sorted(dirs.items(), key=lambda kv: -kv[1])][:80]
        biz_children.append({'id': 'biz/%s' % g['id'], 'name': g['name'], 'n': len(rows), 'kind': 'galaxy',
                             'desc': g.get('desc') or '', 'children': kids})
    biz_children.sort(key=lambda x: -x['n'])
    biz_domain = {'id': 'biz', 'name': '业务文档', 'n': len(biz), 'kind': 'domain',
                  'desc': '%d 篇业务文档，按主题聚成 %d 个星系' % (len(biz), len(biz_children)),
                  'children': biz_children}

    out = {'domains': [conv_domain, biz_domain], 'built': idx.get('built'),
           'warn': idx.get('warn') or []}
    with _lock:
        _cache['tree'] = out
        _cache['key'] = m
    return out


def _parse(node_id):
    """'biz/g01/d:xxx' -> ('biz', 'g01', 'xxx')；'conv/dsh/t3' -> ('conv','dsh','t3')"""
    p = node_id.split('/')
    dom = p[0] if p else ''
    a = p[1] if len(p) > 1 else ''
    b = p[2] if len(p) > 2 else ''
    return dom, a, b


def docs_of(node_id):
    """节点下的文档 path 列表（与原 source 一致）。"""
    cur = _current()
    dom, a, b = _parse(node_id)
    if cur:
        assign = cur.get('assignments') or {}
        if dom == 'conv':
            cmap = assign.get('conv') or {}
            return [s for s, g in cmap.items() if g == a] if a else list(cmap)
        if dom == 'biz':
            bmap = assign.get('biz') or {}
            rows = [s for s, g in bmap.items() if g == a] if a else list(bmap)
            if b.startswith('d:'):
                rows = [s for s in rows if _split(s)[0] == b[2:]]
            elif b.startswith('c:'):
                sub = assign.get('biz_sub') or {}
                rows = [s for s in rows if sub.get(s) == b[2:]]
            return rows
        return []
    idx = _load_json('tree_index.json', {}) or {}
    conv = idx.get('conv') or {}
    biz = idx.get('biz') or {}
    dom, a, b = _parse(node_id)
    if dom == 'conv':
        rows = [s for s, pair in conv.items() if pair and pair[0] == a] if a else list(conv)
        if b.startswith('t'):
            try:
                t = int(b[1:])
            except ValueError:
                t = -1
            rows = [s for s in rows if int((conv[s] + [-1])[1]) == t]
        return rows
    if dom == 'biz':
        rows = [s for s, gid in biz.items() if gid == a] if a else list(biz)
        if b.startswith('d:'):
            d = b[2:]
            rows = [s for s in rows if _split(s)[0] == d]
        return rows
    return []


def _exists(src):
    for root in DOC_ROOTS:
        p = os.path.join(root, src)
        if os.path.isfile(p):
            return p
    return ''


def list_docs(node_id, q='', offset=0, limit=40):
    rows = docs_of(node_id)
    q = (q or '').strip().lower()
    if q:
        rows = [s for s in rows if q in s.lower()]
    total = len(rows)
    rows = sorted(rows)
    page = rows[offset:offset + limit]
    items = []
    for s in page:
        d, name, m = _split(s)
        items.append({'path': s, 'name': name, 'dir': d, 'month': m,
                      'exists': bool(_exists(s))})
    return {'node': node_id, 'total': total, 'offset': offset, 'limit': limit, 'items': items}


def doc_file(src):
    """安全解析：只允许落在 sources/workdocs 或 sources 内。返回真实路径或 ''。"""
    src = (src or '').replace('\\', '/').lstrip('/')
    if not src or '..' in src.split('/'):
        return ''
    for root in DOC_ROOTS:
        base = os.path.realpath(root)
        p = os.path.realpath(os.path.join(base, src))
        if p == base or not p.startswith(base + os.sep):
            continue
        if os.path.isfile(p):
            return p
    return ''


def doc_meta(src):
    """文档卡片：名字/目录/月份/是否存在/在图谱里的邻居（只对已抽图的 3000 篇有）。"""
    d, name, m = _split(src)
    has_file = bool(_exists(src))
    out = {'path': src, 'name': name, 'dir': d, 'month': m, 'exists': has_file,
           'has_text': (not has_file) and bool(doc_text(src, 1)),
           'galaxy': '', 'topic': '', 'neighbors': [], 'degree': 0}
    cur = _current()
    if cur:
        assign = cur.get('assignments') or {}
        bmap, cmap = assign.get('biz') or {}, assign.get('conv') or {}
        if src in bmap:
            gid = bmap[src]
            g = next((x for x in ((cur.get('business') or {}).get('galaxies') or [])
                      if x.get('id') == gid), {})
            out['galaxy'] = g.get('name') or gid
        if src in cmap:
            cid = cmap[src]
            g = next((x for x in ((cur.get('dialogue') or {}).get('children') or [])
                      if x.get('id') == cid), {})
            out['galaxy'] = (cur.get('dialogue') or {}).get('name') or '对话记录'
            out['topic'] = g.get('name') or ''
    idx = _load_json('tree_index.json', {}) or {}
    gal = _load_json('galaxies_k14.json', {'galaxies': []}).get('galaxies') or []
    gmap = {g['id']: g['name'] for g in gal}
    if not cur and src in (idx.get('biz') or {}):
        out['galaxy'] = gmap.get(idx['biz'][src], '')
    if not cur and src in (idx.get('conv') or {}):
        pair = idx['conv'][src]
        ch = pair[0] if pair else ''
        t = int(pair[1]) if len(pair) > 1 else -1
        tree_d = _load_json('tree_dialogue.json', []) or []
        meta = next((x for x in tree_d if x.get('key') == ch), None)
        out['galaxy'] = (meta or {}).get('name') or ch
        if meta and 0 <= t < len(meta.get('topics') or []):
            out['topic'] = meta['topics'][t].get('name') or ''
    # 图谱邻居（仅已抽图的文档）
    try:
        g = _graph()
        nid = 'src:' + src.replace('/', '-').replace('.', '-')  # 兜底；下面按 meta.path 精确找
        nodes = g.get('nodes') or {}
        hit = None
        for k, n in nodes.items():
            if n.get('type') == 'source' and (n.get('meta') or {}).get('path') == src:
                hit = k
                break
        if hit:
            nb = [e for e in (g.get('edges') or []) if e.get('from') == hit or e.get('to') == hit]
            out['degree'] = len(nb)
            names = []
            for e in nb[:12]:
                other = e.get('to') if e.get('from') == hit else e.get('from')
                n2 = nodes.get(other) or {}
                if n2:
                    names.append({'name': n2.get('label') or other, 'type': n2.get('type') or ''})
            out['neighbors'] = names
    except Exception:  # noqa: BLE001 图谱坏了不影响看文档
        pass
    return out


def doc_text(src, cap=400000):
    """原文件不在本机时（对话日志只有索引），从向量库按 source 取回正文。

    lancedb 0.42 没有 `to_lance()`（缺 pylance），但 search().where() 支持过滤下推，
    只扫 source 命中的 chunk；一话 2~10 块，毫秒级。
    """
    try:
        import lancedb
        from kb_core import config as _kb_config
        t = lancedb.connect(_kb_config.KB_DB_DIR).open_table('documents')
        rows = t.search().where("source = '%s'" % src.replace("'", "''")) \
                .select(['chunk_idx', 'text']).limit(20000).to_list()
        rows.sort(key=lambda r: r.get('chunk_idx') or 0)
        return '\n\n'.join((r.get('text') or '') for r in rows)[:cap]
    except Exception:  # noqa: BLE001 读不到就返回空，页面自己给提示
        return ''


def relations():
    """关系层样例：8 篇文档、6 条带类型/依据的边。"""
    d = _load_json('relations_demo.json', {'docs': [], 'edges': []}) or {'docs': [], 'edges': []}
    docs = []
    for s in d.get('docs') or []:
        docs.append(doc_meta(s))
    return {'docs': docs, 'edges': d.get('edges') or []}


# ── 单篇文档的「详细页」数据 ──────────────────────────────────────────────
# 用户 2026-12-11 的原话：「到最后这个详细页的时候就还是有问题……关联性也没有」。
# 旧接口 doc_meta 只给 12 个邻居的「名字+类型」，既不可点、也不说为什么相关，
# 所以详情页只有几个标签。这里补三件能点、能说清依据的东西：
#   ① 归属链（域 › 星系 › 目录），点一下回到那一层
#   ② 同主题文档（同一个 L3 下的兄弟篇，不依赖图谱抽没抽过）
#   ③ 共用实体 / 相似文档（来自图谱，edge 上写着 why）
# 图谱 17,795 点 / 102,036 边，每次请求全扫太浪费，按 (点数, 边数) 缓存邻接索引。
_GI = {'key': None, 'e2d': {}, 'd2e': {}, 'd2d': {}, 'label': {}}


def _graph_adj():
    from . import legacy_graph as app
    g = app.get_graph()
    nodes = g.get('nodes') or {}
    edges = g.get('edges') or []
    key = (len(nodes), len(edges))
    if _GI['key'] == key:
        return _GI
    e2d, d2e, d2d, label = {}, {}, {}, {}
    typ = {}
    for k, n in nodes.items():
        typ[k] = n.get('type') or ''
        label[k] = n.get('label') or k.split(':', 1)[-1]
    for e in edges:
        a, b = e.get('from'), e.get('to')
        w = e.get('weight') or 1
        ta, tb = typ.get(a, ''), typ.get(b, '')
        if ta == 'source' and tb in ('entity', 'concept'):
            d2e.setdefault(a, {})[b] = d2e.get(a, {}).get(b, 0) + w
            e2d.setdefault(b, {})[a] = e2d.get(b, {}).get(a, 0) + w
        elif tb == 'source' and ta in ('entity', 'concept'):
            d2e.setdefault(b, {})[a] = d2e.get(b, {}).get(a, 0) + w
            e2d.setdefault(a, {})[b] = e2d.get(a, {}).get(b, 0) + w
        elif ta == 'source' and tb == 'source':
            d2d.setdefault(a, {})[b] = (e.get('type') or 'related', w)
            d2d.setdefault(b, {})[a] = (e.get('type') or 'related', w)
    _GI.update({'key': key, 'e2d': e2d, 'd2e': d2e, 'd2d': d2d, 'label': label})
    return _GI


def _doc_chain(src):
    """文档在树里的归属链：[{id,name,kind,n}]，从域到目录/主题。"""
    cur = _current()
    if cur:
        assign = cur.get('assignments') or {}
        bmap, cmap = assign.get('biz') or {}, assign.get('conv') or {}
        if src in bmap:
            gid = bmap[src]
            g = next((x for x in ((cur.get('business') or {}).get('galaxies') or [])
                      if x.get('id') == gid), {})
            out = [{'id': 'biz', 'kind': 'domain', 'name': '业务文档', 'n': len(bmap)}]
            if gid:
                out.append({'id': 'biz/' + gid, 'kind': 'galaxy',
                            'name': g.get('name') or gid, 'n': g.get('n') or 0})
            d = _split(src)[0]
            if d:
                out.append({'id': 'biz/%s/d:%s' % (gid, d), 'kind': 'dir', 'name': d,
                            'n': len([s for s in bmap if _split(s)[0] == d])})
            return out
        if src in cmap:
            cid = cmap[src]
            g = next((x for x in ((cur.get('dialogue') or {}).get('children') or [])
                      if x.get('id') == cid), {})
            out = [{'id': 'conv', 'kind': 'domain',
                    'name': (cur.get('dialogue') or {}).get('name') or '对话记录',
                    'n': len(cmap)}]
            if cid:
                out.append({'id': 'conv/' + cid, 'kind': 'topic',
                            'name': g.get('name') or cid, 'n': g.get('n') or 0})
            return out
        return []
    idx = _load_json('tree_index.json', {}) or {}
    # 注意：src 是文件路径（0000项目汇总/...），不带 biz/ 前缀；域要按索引归属判断，
    # 早先写成 src.split('/')[0] 永远不等于 'biz'，归属链和同主题兄弟全空。
    dom = 'biz' if src in (idx.get('biz') or {}) else 'conv' if src in (idx.get('conv') or {}) else ''
    out = []
    if dom == 'biz':
        gid = (idx.get('biz') or {}).get(src) or ''
        gmap = {g['id']: g for g in (_load_json('galaxies_k14.json', {'galaxies': []}).get('galaxies') or [])}
        d = _split(src)[0]
        out.append({'id': 'biz', 'kind': 'domain', 'name': '业务文档', 'n': len(idx.get('biz') or {})})
        if gid:
            g = gmap.get(gid) or {}
            out.append({'id': 'biz/' + gid, 'kind': 'galaxy', 'name': g.get('name') or gid,
                        'n': len(g.get('members') or g.get('docs') or []) or 0})
        if d:
            out.append({'id': 'biz/%s/d:%s' % (gid, d), 'kind': 'dir', 'name': d,
                        'n': len([s for s in (idx.get('biz') or {}) if _split(s)[0] == d])})
    elif dom == 'conv':
        pair = (idx.get('conv') or {}).get(src) or ['', -1]
        ch = pair[0] if pair else ''
        t = int(pair[1]) if len(pair) > 1 else -1
        tmap = {x.get('key'): x for x in (_load_json('tree_dialogue.json', []) or [])}
        meta = tmap.get(ch) or {}
        out.append({'id': 'conv', 'kind': 'domain', 'name': '对话记录', 'n': len(idx.get('conv') or {})})
        if ch:
            out.append({'id': 'conv/' + ch, 'kind': 'galaxy', 'name': meta.get('name') or ch,
                        'n': len([s for s, p in (idx.get('conv') or {}).items() if p and p[0] == ch])})
        if t >= 0 and (meta.get('topics') or [])[t:t + 1]:
            out.append({'id': 'conv/%s/t%d' % (ch, t), 'kind': 'topic', 'name': meta['topics'][t].get('name') or ('主题 %d' % t),
                        'n': meta['topics'][t].get('n') or 0})
    return out


def doc_detail(src):
    """详细页：基础信息 + 归属链 + 同主题兄弟 + 共用实体 + 相似文档 + 正文摘要。

    关联性口径（按可信度从高到低，前端按这个顺序展示）：
      1. 同主题：同一个 L3 节点下的其它文档 —— 结构上必然相关，不依赖抽图
      2. 共用实体：图谱里两边都 mention 同一个实体，权重按实体热度加权
      3. 相似文档：图谱里直接有 doc→doc 的 related/same_as 边
    """
    base = doc_meta(src)
    base['chain'] = _doc_chain(src)
    out = dict(base)
    out['entities'] = []
    out['related'] = []
    out['siblings'] = {'total': 0, 'items': []}
    out['snippet'] = ''

    # ① 同主题兄弟：取最后一个链节点（L3），退回上一级
    node = ''
    for c in reversed(base['chain']):
        if c['kind'] in ('dir', 'topic'):
            node = c['id']
            break
    if not node and base['chain']:
        node = base['chain'][-1]['id']
    if node:
        sib = [s for s in docs_of(node) if s != src]
        out['siblings'] = {'node': node, 'total': len(sib),
                           'items': [{'path': s, 'name': _split(s)[1], 'exists': bool(_exists(s))}
                                     for s in sorted(sib)[:10]]}

    # ②③ 图谱：共用实体 + 直接相关
    try:
        gi = _graph_adj()
        hit = None
        for k, n in (_graph().get('nodes') or {}).items():
            if n.get('type') == 'source' and (n.get('meta') or {}).get('path') == src:
                hit = k
                break
        if hit:
            ents = gi['d2e'].get(hit) or {}
            ent_total = len(ents)
            # 只留热度最高的 8 个实体：冷门实体几乎每个只连一篇，点进去是空的
            top = sorted(ents.items(), key=lambda kv: -len(gi['e2d'].get(kv[0]) or {}))[:8]
            for eid, w in top:
                others = gi['e2d'].get(eid) or {}
                out['entities'].append({
                    'id': eid, 'name': gi['label'].get(eid) or eid.split(':', 1)[-1],
                    'type': eid.split(':', 1)[0], 'w': round(w, 1),
                    'docs': len(others), 'docs_other': max(0, len(others) - 1)})
            # 相似文档：共用实体数排序，补上直接边
            score = {}
            for eid, w in ents.items():
                for o, w2 in (gi['e2d'].get(eid) or {}).items():
                    if o == hit:
                        continue
                    sc = score.setdefault(o, {'n': 0, 'why': [], 'w': 0})
                    sc['n'] += 1
                    sc['w'] += w + w2
                    if len(sc['why']) < 3:
                        sc['why'].append(gi['label'].get(eid) or eid.split(':', 1)[-1])
            for o, (t, w) in (gi['d2d'].get(hit) or {}).items():
                sc = score.setdefault(o, {'n': 0, 'why': [], 'w': 0})
                sc['n'] += 2
                sc['w'] += w
                sc['why'].insert(0, '图谱直连')
            order = sorted(score.items(), key=lambda kv: (-kv[1]['n'], -kv[1]['w']))[:12]
            for o, sc in order:
                p = ((_graph().get('nodes', {}).get(o) or {}).get('meta') or {}).get('path') or ''
                out['related'].append({
                    'path': p, 'name': gi['label'].get(o) or o, 'n': sc['n'],
                    'why': '、'.join(dict.fromkeys(sc['why']))[:60],
                    'exists': bool(p and _exists(p))})
            out['related'] = [r for r in out['related'] if r['path']]
            out['ent_total'] = ent_total
    except Exception:  # noqa: BLE001 图谱坏了不影响看文档
        out['ent_total'] = 0

    # 正文摘要：有文件读文件，没文件从向量库拼
    try:
        if out.get('has_text'):
            t = doc_text(src, 600) or ''
        else:
            t = doc_text(src, 600) or ''
        # 正文里混着 docx 转出来的图片 data URI（几万字符 base64），摘要里先剔掉
        import re as _re
        t = _re.sub(r'!\[[^\]]*\]\((?:data:image[^)]{0,4000}|[^)]{0,200})\)', '', t)
        t = _re.sub(r'data:image/[a-z+]+;base64,[A-Za-z0-9+/=]+', '', t)
        t = ' '.join(t.replace('|', ' ').split())
        out['snippet'] = t[:420]
    except Exception:  # noqa: BLE001
        pass
    return out


def entity_docs(eid, limit=40):
    """某个实体/概念连着的文档（点共用实体进去看的那一屏）。"""
    eid = (eid or '')[:200]
    if not eid:
        return {'id': '', 'name': '', 'total': 0, 'items': []}
    gi = _graph_adj()
    others = gi['e2d'].get(eid) or {}
    nodes = _graph().get('nodes') or {}
    items = []
    for o, w in sorted(others.items(), key=lambda kv: -kv[1])[:limit]:
        n = nodes.get(o) or {}
        p = (n.get('meta') or {}).get('path') or ''
        if not p:
            continue
        items.append({'path': p, 'name': _split(p)[1], 'w': round(w, 1),
                      'exists': bool(_exists(p))})
    return {'id': eid, 'name': gi['label'].get(eid) or eid.split(':', 1)[-1],
            'type': eid.split(':', 1)[0], 'total': len(others), 'items': items}
