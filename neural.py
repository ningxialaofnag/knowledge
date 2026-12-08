#!/usr/bin/env python3
"""知识神经图：把图谱聚合成一张「中心放射」的数据底稿。

只做聚合，不画图；前端拿去渲染 SVG。原则：
  1. 只读，不改任何状态；
  2. 任何一步失败都降级成空数据，绝不把异常抛给主站（看板挂了不能拖垮知识中枢）；
  3. 结果缓存 30s，50k 条边只遍历一次。
"""
import time
import threading

CACHE_TTL = 30.0
_cache = {'ts': 0.0, 'data': None}
_lock = threading.Lock()

# 六条主分支：id -> (显示名, 颜色, 角度(0=正右, 顺时针), 说明)
DOMAINS = [
    ('source',       '文档',      '#4C8DFF', -90, '原始文件'),
    ('entity',       '实体',      '#22D3EE', -30, '单位/系统/项目'),
    ('concept',      '概念',      '#A78BFA',  30, '主题与术语'),
    ('kpage',        '知识页',    '#34D399',  90, '编译成形的条目'),
    ('decision',     '决策',      '#FBBF24', 150, '拍过板的事'),
    ('idea',         '想法',      '#F472B6', 210, '待验证的点子'),
]

# 图谱节点类型 -> 分支 id
TYPE2DOMAIN = {
    'source': 'source', 'entity': 'entity', 'concept': 'concept',
    'decision': 'decision', 'idea': 'idea', 'conversation': 'concept',
}

TOP_N = 14          # 图里画多少个主题叶节点
LIST_N = 16         # 右侧榜单 / 图里主题数


def _deg(edges):
    """出度：和 /api/topics 保持同一口径，避免两个页面数字打架。"""
    d = {}
    for e in edges:
        f = e.get('from')
        if f:
            d[f] = d.get(f, 0) + 1
    return d


def _payload():
    import app  # 延迟导入：避免循环依赖
    g = app.get_graph()
    nodes = g.get('nodes') or {}
    edges = g.get('edges') or []
    stats = app.get_all_stats()

    deg = _deg(edges)

    # 每个分支的节点数（知识页不在图里，取编译产物数）
    kpages = int(stats.get('kpages') or 0)
    type_count = stats.get('types') or {}
    counts = {
        'source': int(type_count.get('source') or 0),
        'entity': int(type_count.get('entity') or 0),
        'concept': int(type_count.get('concept') or 0),
        'kpage': kpages,
        'decision': int(type_count.get('decision') or 0),
        'idea': int(type_count.get('idea') or 0),
    }

    domains = []
    for did, label, color, ang, note in DOMAINS:
        domains.append({
            'id': did, 'label': label, 'color': color, 'angle': ang,
            'count': counts.get(did, 0), 'note': note,
        })

    # 概念按出度排名 —— 直接复用 /api/topics 的排序口径
    concepts = []
    for nid, n in nodes.items():
        if n.get('type') == 'concept':
            concepts.append((deg.get(nid, 0), nid, n.get('label') or nid))
    concepts.sort(key=lambda x: -x[0])
    top = concepts[:LIST_N]

    # 主题归属哪个分支：看它的出边指向哪类节点最多
    want = {nid: name for _, nid, name in top}
    tally = {nid: {} for nid in want}
    for e in edges:
        f = e.get('from')
        if f in tally:
            t = nodes.get(e.get('to'), {}).get('type')
            if t:
                d = TYPE2DOMAIN.get(t)
                if d:
                    tally[f][d] = tally[f].get(d, 0) + 1

    # 每个分支内的主题排个序，用来算同一分支内的角度偏移
    by_domain = {}
    topics = []
    for rank, (cnt, nid, name) in enumerate(top):
        t = tally.get(nid) or {}
        dom = max(t.items(), key=lambda kv: kv[1])[0] if t else 'concept'
        topics.append({'name': name, 'count': cnt, 'domain': dom, 'node': nid})
        by_domain.setdefault(dom, []).append(len(topics) - 1)
    for dom, idxs in by_domain.items():
        base = next((d['angle'] for d in domains if d['id'] == dom), 0)
        n = len(idxs)
        span = 46.0 if n <= 2 else 58.0
        for k, i in enumerate(idxs):
            off = 0.0 if n == 1 else (-span / 2 + span * k / (n - 1))
            topics[i]['angle'] = base + off
            topics[i]['slot'] = (k, n)

    doc_status = stats.get('doc_status') or {}
    return {
        'ts': int(time.time()),
        'core': {
            'label': '知识中枢',
            'docs': int(stats.get('docs') or 0),
            'nodes': int(stats.get('nodes') or 0),
            'edges': int(stats.get('edges') or 0),
            'kpages': kpages,
            'chunks': int(stats.get('chunks') or 0),
            'conv_days': int(stats.get('conv_days') or 0),
            'conv_msgs': int(stats.get('conv_msgs') or 0),
            'workdocs': int(stats.get('workdocs') or 0),
        },
        'domains': domains,
        'topics': topics,
        'pipeline': {
            'completed': int(doc_status.get('completed') or 0),
            'pending': int(doc_status.get('pending') or 0),
            'processing': int(doc_status.get('processing') or 0),
            'failed': int(doc_status.get('failed') or 0),
        },
        'nightly': stats.get('nightly') or {},
        'uptime_s': stats.get('uptime_s') or 0,
    }


def payload():
    """带缓存 + 全量兜底的取数入口。永不抛异常。"""
    now = time.time()
    with _lock:
        if _cache['data'] and now - _cache['ts'] < CACHE_TTL:
            return _cache['data']
    try:
        data = _payload()
    except Exception:
        try:
            import rag_utils as ru
            ru.log.exception('neural: 聚合失败，返回空底稿')
        except Exception:
            pass
        data = {
            'ts': int(now), 'degraded': True,
            'core': {'label': '知识中枢', 'docs': 0, 'nodes': 0, 'edges': 0,
                     'kpages': 0, 'chunks': 0, 'conv_days': 0, 'conv_msgs': 0, 'workdocs': 0},
            'domains': [{'id': d, 'label': l, 'color': c, 'angle': a, 'count': 0, 'note': n}
                        for d, l, c, a, n in DOMAINS],
            'topics': [], 'pipeline': {}, 'nightly': {}, 'uptime_s': 0,
        }
    with _lock:
        _cache['ts'] = time.time()
        _cache['data'] = data
    return data


_PAGE = None


def render_page():
    """读 templates/neural.html；改了文件不用重启（按 mtime 重读）。"""
    global _PAGE
    import os
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'neural.html')
    try:
        mtime = os.stat(p).st_mtime
    except OSError:
        return '<!doctype html><meta charset="utf-8"><h1>神经图模板缺失</h1>'
    if not _PAGE or _PAGE[0] != mtime:
        with open(p, 'r', encoding='utf-8') as f:
            _PAGE = (mtime, f.read())
    return _PAGE[1]
