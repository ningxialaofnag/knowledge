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

BASE = os.path.dirname(os.path.abspath(__file__))
CLASSIFY = os.path.join(BASE, 'data', 'classify')
DOC_ROOTS = [os.path.join(BASE, 'sources', 'workdocs'), os.path.join(BASE, 'sources')]

_lock = threading.Lock()
_cache = {'key': None, 'tree': None}


def _load_json(name, default):
    try:
        with open(os.path.join(CLASSIFY, name), 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _index():
    out = []
    for name in ('tree_index.json', 'renames.json'):
        try:
            out.append(os.stat(os.path.join(CLASSIFY, name)).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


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
    idx = _load_json('tree_index.json', {}) or {}
    gal = _load_json('galaxies_k14.json', {'galaxies': []}).get('galaxies') or []
    gmap = {g['id']: g['name'] for g in gal}
    if src in (idx.get('biz') or {}):
        out['galaxy'] = gmap.get(idx['biz'][src], '')
    if src in (idx.get('conv') or {}):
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
        import app
        g = app.get_graph()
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
        import config
        t = lancedb.connect(config.DB_DIR).open_table('documents')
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
