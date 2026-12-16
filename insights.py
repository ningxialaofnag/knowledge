#!/usr/bin/env python3
"""第二阶段数据洞察层

职责:
1. 全量文档清单 (7,650 份) 与编译/入库/异常状态
2. 真实评估指标计算 (文档覆盖/检索命中/证据质量/图谱密度/稳定性)
3. 图谱节点详情聚合
4. 知识页分类统计

所有结果带 TTL 缓存, 扫描 workdocs 不阻塞请求。
"""
import os
import re
import json
import time
import glob
import math
import threading
import collections

import config
import docroots
import rag_utils as ru
import wiki_engine as wiki
import wiki_compiler as wc

BASE = os.path.dirname(os.path.abspath(__file__))
NIGHT_STATE = os.path.join(config.DATA_DIR, 'night_state.json')
TASK_STATE = os.path.join(config.DATA_DIR, 'task_state.json')

# 与 bulk_ingest.EXTS / 文档文件浏览器同一套：Markdown、文本、CSV、网页也能入库，
# 以前这里只列 Office/PDF，导致这些文件「搜得到、文档管理里没有」。
CANDIDATE_EXTS = ('.docx', '.doc', '.pdf', '.xlsx', '.pptx', '.wps',
                  '.md', '.markdown', '.txt', '.csv', '.html')
TEXT_EXTS = ('.md', '.markdown', '.txt', '.csv', '.html')
# 对话/素材库有各自的展示入口；它们的标记/网页页属于那个库，不算私有库文档。
# 但归档里的真实附件（pdf/docx/pptx）仍算原始文件（2026-12-10 的进度条约定）。
LIBRARY_OWNED_PREFIXES = ('对话/', '素材与成稿/')


def is_document_path(rel):
    """一个相对路径是否算「私有文档库的有效资料」（目录扫描/统计同一判据）。"""
    r = str(rel or '').replace('\\', '/')
    fn = os.path.basename(r).lower()
    if not fn.endswith(CANDIDATE_EXTS) or not fn:
        return False
    if fn.endswith(TEXT_EXTS) and r.startswith(LIBRARY_OWNED_PREFIXES):
        return False
    return True
STATUS_LABEL = {
    'completed': '已完成',
    'processing': '处理中',
    'pending': '待处理',
    'failed': '异常',
}
STATUS_COLOR = {
    'completed': '#51cf66',
    'processing': '#4dabf7',
    'pending': '#7d93ad',
    'failed': '#ff6b6b',
}

_lock = threading.RLock()
_cache = {'ts': 0, 'data': None, 'sig': None}
_kpage_cache = {'ts': 0, 'sig': None, 'pages': []}
_eval_cache = {'ts': 0, 'data': None}

# 主题领域归类: 顶层目录 -> 业务域
_DOMAIN_RULES = [
    (('项目汇总', '项目'), '项目管理'),
    (('总结', '计划', '周报', '月报'), '总结计划'),
    (('制度', '规范', '标准', '办法', '流程'), '制度规范'),
    (('技术', '方案', '可研', '设计', '架构'), '技术方案'),
    (('汇报', '报告', '材料'), '汇报材料'),
    (('财务', '费用', '预算', '采购', '招标'), '财务采购'),
    (('安全', '保密', '网络'), '安全网络'),
    (('培训', '会议', '通知'), '行政通知'),
]


def _domain(top, rel=''):
    text = f'{top}/{rel}'
    for keys, name in _DOMAIN_RULES:
        for k in keys:
            if k in text:
                return name
    clean = top
    for ch in '0123456789_-— ':
        clean = clean.replace(ch, '')
    clean = clean.strip()
    return (clean or '其他资料')[:10]


def _rel(path):
    # 原文件目录可能不止一个（docroots）：统一走同一个解析入口，
    # 否则多目录时附加来源的 rel 会带上一层「标签/」，与库里存的 source 对不上。
    r = docroots.rel_of(path)
    if r is not None:
        return r
    try:
        return os.path.relpath(path, config.WORKDOCS_DIR)
    except ValueError:
        return path


def _scan_workdocs():
    """扫描全部原文件目录（主目录 + 只读来源），跳过 0 字节/隐藏文件/临时文件。"""
    out = []
    for p, rel in docroots.walk():
        fn = os.path.basename(p)
        if not is_document_path(rel):
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_size == 0:
            continue
        top = rel.split('/')[0] if '/' in rel else ''
        ext = os.path.splitext(fn)[1].lower().lstrip('.')
        out.append({
            'path': rel,
            'name': fn,
            'ext': ext,
            'type': ext.upper(),
            'domain': _domain(top, rel),
            'folder': os.path.dirname(rel),
            'size': st.st_size,
            'size_text': _size_text(st.st_size),
            'updated': time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime)),
            'mtime': st.st_mtime,
        })
    out.sort(key=lambda x: (-x['mtime'], x['name']))
    return out


def _size_text(n):
    if n >= 1024 * 1024:
        return f'{n / 1024 / 1024:.1f} MB'
    if n >= 1024:
        return f'{n / 1024:.0f} KB'
    return f'{n} B'


def _load_states():
    ns = ru.read_json(NIGHT_STATE, {}) or {}
    compiled = set()
    for p in ns.get('compiled', []) or []:
        if isinstance(p, str):
            compiled.add(_rel(p) if os.path.isabs(p) else p)
    failed = set()
    for p in ns.get('failed', []) or []:
        if isinstance(p, str):
            failed.add(_rel(p) if os.path.isabs(p) else p)
    attempts = ns.get('failed_attempts', {}) or {}
    task = ru.read_json(TASK_STATE, {}) or {}
    running = {}
    for name, st in task.items():
        if not isinstance(st, dict) or not st.get('pid'):
            continue
        try:
            os.kill(int(st['pid']), 0)
            running[name] = st
        except (OSError, ValueError):
            pass
    return compiled, failed, attempts, running


def _docs_ingested(include_archives=False):
    """向量库中真实可检索的文档来源。

    include_archives=False 是**统计口径**（对话记忆单独算，不进文档数）；
    True 是**判定口径**：归档目录里的附件（对话/xiaomi/附件/*.pdf 之类）也是真文件，
    判定单份文档「是否已入库」必须带上它们。2026-12-10 就是这样卡的：10 份附件
    明明在库里，却被这个过滤排除 → 状态永远停「已抽取知识，待补向量索引」，
    进度条 99.82% 到不了 100%，用户以为入库停了。
    """
    try:
        srcs = wiki.all_sources()
    except Exception as e:
        ru.log.warning('读取向量来源失败: %s', e)
        srcs = []
    if include_archives:
        return set(str(s) for s in srcs)
    return set(s for s in srcs if not str(s).startswith('对话/'))


def _kpage_sig():
    files = glob.glob(os.path.join(config.KPAGE_DIR, '*.json'))
    mtimes = []
    for f in files:
        try:
            mtimes.append(os.stat(f).st_mtime_ns)
        except OSError:
            pass
    return (len(files), max(mtimes) if mtimes else 0)


def load_kpages(force=False):
    now = time.time()
    sig = _kpage_sig()
    with _lock:
        if not force and _kpage_cache['sig'] == sig and now - _kpage_cache['ts'] < 20:
            return list(_kpage_cache['pages'])
    pages = []
    for f in sorted(glob.glob(os.path.join(config.KPAGE_DIR, '*.json'))):
        d = ru.read_json(f, None)
        if isinstance(d, dict):
            d.setdefault('quality', {})
            pages.append(d)
    pages.sort(key=lambda p: str(p.get('created', '')), reverse=True)
    with _lock:
        _kpage_cache.update({'ts': now, 'sig': sig, 'pages': pages})
    return list(pages)


def inventory(force=False):
    """返回全量文档清单与统计。缓存 30s / 文件变化自动失效。

    整个计算在 RLock 内完成：并发进来时只有第一个真的扫盘，其余等它算完
    直接读缓存（30s）。以前先读缓存再放锁再扫描，10 个并发会各扫一遍。
    """
    start = time.time()
    with _lock:
        if _cache['data'] is not None and (
                (not force and start - _cache['ts'] < 30) or _cache['ts'] > start):
            return _cache['data']
        docs = _scan_workdocs()
        ingested = _docs_ingested()                 # 统计口径（不含对话归档）
        ingested_any = _docs_ingested(True)          # 判定口径（含归档里的真附件）
        compiled, failed, attempts, running = _load_states()
        pages = load_kpages()
        kpage_map = {}
        for p in pages:
            src = str(p.get('source') or '')
            if src:
                kpage_map.setdefault(src, {'id': p.get('id'), 'title': p.get('title'),
                                          'category': p.get('category')})
        for d in docs:
            rel = d['path']
            if rel in ingested_any:
                d['status'] = 'completed'
                d['progress'] = 100
                d['status_note'] = '已解析入库，可检索'
            elif rel in compiled:
                d['status'] = 'processing'
                d['progress'] = 70
                d['status_note'] = '已抽取知识，待补向量索引'
            elif rel in failed:
                d['status'] = 'failed'
                a = attempts.get(docroots.abs_of(rel), 0) if isinstance(attempts, dict) else 0
                d['progress'] = min(90, 20 + int(a) * 20)
                d['status_note'] = f'解析失败（已重试 {a}/3 次）'
            else:
                d['status'] = 'pending'
                d['progress'] = 0
                d['status_note'] = '等待编译排期'
            d['status_label'] = STATUS_LABEL[d['status']]
            d['status_color'] = STATUS_COLOR[d['status']]
            d['kpage'] = kpage_map.get(rel)
            d['ingested'] = rel in ingested_any
            d['compiled'] = rel in compiled
        counts = {k: 0 for k in STATUS_LABEL}
        by_type = collections.Counter()
        by_domain = collections.Counter()
        total_size = 0
        for d in docs:
            counts[d['status']] = counts.get(d['status'], 0) + 1
            by_type[d['type']] += 1
            by_domain[d['domain']] += 1
            total_size += d['size']
        data = {
            'docs': docs,
            'total': len(docs),
            'counts': counts,
            'by_type': dict(by_type),
            'by_domain': by_domain.most_common(30),
            'total_size': total_size,
            'total_size_text': _size_text(total_size),
            'kpage_total': len(pages),
            'kpage_covered': sum(1 for d in docs if d['kpage']),
            'vector_sources': len(ingested),
            'compiled_total': len(compiled),
            # 按行算：只有文档清单里真的显示「异常」的才叫失败（S-24）。
            # 以前用 len(failed) —— 那是 night_state 里的历史名单，只增不减，
            # 实测 266 条里 262 份早在库里、2 份文件已删，真正失败的只有 2 份。
            'failed_total': counts.get('failed', 0),
            'failed_stale': max(0, len(failed) - counts.get('failed', 0)),
            'running_tasks': running,
            'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        }
        _cache.update({'ts': time.time(), 'data': data})
        return data


def query_docs(q='', status='', dtype='', domain='', page=1, page_size=50,
               sort='updated', order='desc'):
    inv = inventory()
    docs = inv['docs']
    q = (q or '').strip().lower()
    statuses = set(x for x in str(status or '').split(',') if x)
    types = set(x.upper() for x in str(dtype or '').split(',') if x)
    domains = set(x for x in str(domain or '').split(',') if x)
    rows = []
    for d in docs:
        if statuses and d['status'] not in statuses:
            continue
        if types and d['type'] not in types:
            continue
        if domains and d['domain'] not in domains:
            continue
        if q and q not in d['name'].lower() and q not in d['path'].lower() \
                and q not in d['domain'].lower():
            continue
        rows.append(d)
    reverse = str(order).lower() != 'asc'
    if sort == 'name':
        rows.sort(key=lambda x: x['name'], reverse=reverse)
    elif sort == 'size':
        rows.sort(key=lambda x: x['size'], reverse=reverse)
    elif sort == 'status':
        prio = {'failed': 0, 'processing': 1, 'pending': 2, 'completed': 3}
        rows.sort(key=lambda x: (prio.get(x['status'], 9), -x['mtime']), reverse=not reverse)
    else:
        rows.sort(key=lambda x: x['mtime'], reverse=reverse)
    try:
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 200))
    except (TypeError, ValueError):
        page, page_size = 1, 50
    total = len(rows)
    pages = max(1, math.ceil(total / page_size))
    page = min(page, pages)
    start = (page - 1) * page_size
    return {
        'total': inv['total'],
        'filtered': total,
        'page': page,
        'page_size': page_size,
        'pages': pages,
        'counts': inv['counts'],
        'by_type': inv['by_type'],
        'by_domain': inv['by_domain'],
        'kpage_covered': inv['kpage_covered'],
        'generated_at': inv['generated_at'],
        'running_tasks': inv['running_tasks'],
        'list': rows[start:start + page_size],
    }


_ks_cache = {'ts': 0.0, 'data': None}


def kpage_summary():
    now = time.time()
    if _ks_cache['data'] is not None and now - _ks_cache['ts'] < 10:
        return _ks_cache['data']
    pages = load_kpages()
    cats = collections.Counter()
    qualities = []
    for p in pages:
        cats[p.get('category') or '其他'] += 1
        q = p.get('quality') or {}
        if isinstance(q.get('score'), (int, float)):
            qualities.append(int(q['score']))
    data = {
        'total': len(pages),
        'categories': cats.most_common(),
        'avg_quality': round(sum(qualities) / len(qualities)) if qualities else 0,
        'quality_checked': len(qualities),
        'with_evidence': sum(1 for p in pages if any((x or {}).get('evidence') for x in (p.get('points') or []))),
    }
    _ks_cache.update({'ts': now, 'data': data})
    return data


_gs_cache = {'ts': 0.0, 'data': None}


def graph_summary(force=False):
    """图谱规模/类型汇总（10s 缓存；settings 与 eval 会在同一次请求里各问一次）。"""
    now = time.time()
    if not force and _gs_cache['data'] is not None and now - _gs_cache['ts'] < 10:
        return _gs_cache['data']
    g = wc.load_graph()
    types = collections.Counter(n.get('type') for n in g['nodes'].values())
    edge_types = collections.Counter(e.get('type') for e in g['edges'])
    deg = collections.Counter()
    for e in g['edges']:
        deg[e['from']] += 1
        deg[e['to']] += 1
    iso = sum(1 for nid in g['nodes'] if deg.get(nid, 0) == 0)
    data = {
        'nodes': len(g['nodes']),
        'edges': len(g['edges']),
        'types': dict(types),
        'edge_types': edge_types.most_common(30),
        'isolated': iso,
        'max_degree': max(deg.values()) if deg else 0,
        'density': round(len(g['edges']) / max(len(g['nodes']), 1), 3),
    }
    _gs_cache.update({'ts': now, 'data': data})
    return data


def node_detail(node_id, limit=60):
    g = wc.load_graph()
    n = g['nodes'].get(node_id)
    if not n:
        return None
    adj = []
    for e in g['edges']:
        if e['from'] == node_id:
            other = e['to']
            direction = 'out'
        elif e['to'] == node_id:
            other = e['from']
            direction = 'in'
        else:
            continue
        on = g['nodes'].get(other) or {'id': other, 'label': other, 'type': 'unknown'}
        adj.append({'id': other, 'label': on.get('label'), 'type': on.get('type'),
                    'dir': direction, 'rel': e.get('type'), 'weight': e.get('weight', 1),
                    'desc': (on.get('meta') or {}).get('desc', '')})
    rel_stat = collections.Counter(a['rel'] for a in adj)
    type_stat = collections.Counter(a['type'] for a in adj)
    adj.sort(key=lambda x: (-x['weight'], x['label'] or ''))
    # 关联知识页: 文档节点按 source 匹配; 实体/概念按名称出现在页要点
    pages = load_kpages()
    related_pages = []
    label = n.get('label') or ''
    src_path = (n.get('meta') or {}).get('path') or ''
    for p in pages:
        hit = False
        if n.get('type') == 'source':
            hit = (p.get('source_name') == label) or (src_path and p.get('source') == src_path)
        if not hit and label:
            text = ' '.join([str(p.get('title') or '')] + [str(x.get('text') or '')
                                                           for x in (p.get('points') or [])]
                            + [str(t) for t in (p.get('tags') or [])])
            hit = label in text
        if hit:
            related_pages.append({'id': p.get('id'), 'title': p.get('title'),
                                  'category': p.get('category')})
        if len(related_pages) >= 8:
            break
    return {
        'node': n,
        'degree': len(adj),
        'in_degree': sum(1 for a in adj if a['dir'] == 'in'),
        'out_degree': sum(1 for a in adj if a['dir'] == 'out'),
        'type_stat': dict(type_stat),
        'rel_stat': rel_stat.most_common(20),
        'neighbors': adj[:limit],
        'neighbor_total': len(adj),
        'related_pages': related_pages,
        'source_docs': [a['label'] for a in adj if a['type'] == 'source'][:10],
        'topics': [a['label'] for a in adj if a['type'] == 'concept'][:10],
    }


def relevant_hits(query, k=3, max_distance=0.95):
    """真实相关性过滤: BGE 余弦距离超过阈值视为不相关。

    LanceDB 的 hybrid 检索始终返回 top-k, 分数是 RRF(负值), 不能判断是否相关;
    因此用向量距离做诚实拒答/命中判定。
    """
    try:
        rs = wiki.search(query, max(k * 3, k))
    except Exception as e:
        ru.log.warning('向量检索失败 %s: %s', query, e)
        return []
    return [r for r in rs if float(r.get('score') or 9) <= max_distance][:k]


def search_benchmark(queries, k=3):
    """真实检索命中测试: 返回命中率/平均耗时/逐条结果。"""
    rows = []
    hit = 0
    lat = []
    for q in queries:
        t = time.time()
        rs = relevant_hits(q, k)
        ms = round((time.time() - t) * 1000, 1)
        lat.append(ms)
        ok = bool(rs)
        hit += 1 if ok else 0
        rows.append({'q': q, 'hit': ok, 'n': len(rs), 'ms': ms,
                     'distance': round(float(rs[0]['score']), 3) if rs else None,
                     'top': (rs[0].get('source') if rs else None)})
    return {
        'queries': len(queries),
        'hits': hit,
        'rate': round(hit / max(len(queries), 1) * 100),
        'avg_ms': round(sum(lat) / max(len(lat), 1), 1),
        'rows': rows,
    }


def compute_eval():
    """七维质量指标 — 全部来自真实数据, 不使用硬编码。"""
    now = time.time()
    with _lock:
        if _eval_cache['data'] is not None and now - _eval_cache['ts'] < 120:
            return _eval_cache['data']
    inv = inventory()
    gs = graph_summary()
    ks = kpage_summary()
    pages = load_kpages()
    docs = inv['docs']
    total = max(inv['total'], 1)
    ingested = inv['counts'].get('completed', 0)
    failed = inv['counts'].get('failed', 0)
    pending = inv['counts'].get('pending', 0)
    processing = inv['counts'].get('processing', 0)

    # a1 文档覆盖: 已入库 / 全部有效文档
    a1 = min(100, round(ingested / total * 100))
    # a2 检索命中: 使用知识页标题构造真实查询做小样本命中测试
    qs = []
    for p in pages[:6]:
        t = str(p.get('title') or '').strip()
        if len(t) >= 3:
            qs.append(t)
    fallback = ['数据贯通', '智慧企业', '大数据平台', '技术规范', '项目可研']
    for f in fallback:
        if len(qs) >= 5:
            break
        qs.append(f)
    bench = search_benchmark(qs[:5], k=3)
    a2 = bench['rate']
    # a3 证据覆盖: 知识页中有原文证据的要点占比
    points = [x for p in pages for x in (p.get('points') or [])]
    with_ev = [x for x in points if str(x.get('evidence') or '').strip()]
    a3 = round(len(with_ev) / max(len(points), 1) * 100) if points else 0
    # a4 引用有效: 知识页来源可定位到原文 / 知识页总数
    valid_src = 0
    for p in pages:
        src = p.get('source')
        if src and os.path.isfile(docroots.abs_of(src)):
            valid_src += 1
    a4 = round(valid_src / max(len(pages), 1) * 100) if pages else 0
    # a5 忠于证据: 质量校验平均分
    a5 = ks['avg_quality'] if pages else 0
    # a6 诚实拒答: 用无意义查询测试是否返回空
    noise = relevant_hits('量子纠缠水母量子计算机的烹饪方法', 3)
    a6 = 100 if not noise else max(0, 100 - len(noise) * 20)
    # a7 异常稳健: 图谱完整性 + 服务健康 + 失败率
    integrity = 100
    integrity -= min(30, gs['isolated'] * 2)
    self_loop = 0
    dangling = 0
    graph = wc.load_graph()
    for e in graph['edges']:
        if e['from'] == e['to']:
            self_loop += 1
        if e['from'] not in graph['nodes'] or e['to'] not in graph['nodes']:
            dangling += 1
    integrity -= min(40, self_loop * 5 + dangling * 5)
    fail_penalty = min(40, round(failed / total * 100 * 4))
    a7 = max(0, integrity - fail_penalty)

    metrics = [
        {'key': 'a1', 'name': 'a1 回答完成', 'label': '文档覆盖率', 'value': a1,
         'formula': f'已入库 {ingested} / 有效文档 {total}',
         'detail': '可被检索回答的文档占全部有效资料的比例'},
        {'key': 'a2', 'name': 'a2 检索命中', 'label': '检索命中率', 'value': a2,
         'formula': f'{bench["hits"]}/{bench["queries"]} 个真实查询命中',
         'detail': f'平均检索耗时 {bench["avg_ms"]} ms'},
        {'key': 'a3', 'name': 'a3 证据覆盖', 'label': '证据覆盖率', 'value': a3,
         'formula': f'{len(with_ev)}/{len(points)} 个要点带原文证据',
         'detail': '知识页每个要点均应挂接可核对原文'},
        {'key': 'a4', 'name': 'a4 引用有效', 'label': '引用有效率', 'value': a4,
         'formula': f'{valid_src}/{len(pages)} 个知识页来源可定位',
         'detail': '引用来源必须真实存在于原始资料库'},
        {'key': 'a5', 'name': 'a5 忠于证据', 'label': '证据忠实度', 'value': a5,
         'formula': f'知识页质量校验平均分（{ks["quality_checked"]} 页）',
         'detail': '要点与原文证据的逐字匹配质量'},
        {'key': 'a6', 'name': 'a6 诚实拒答', 'label': '拒答正确率', 'value': a6,
         'formula': '无意义查询应返回 0 条证据',
         'detail': '知识库没有内容时明确说明，不编造'},
        {'key': 'a7', 'name': 'a7 异常稳健', 'label': '服务稳健度', 'value': a7,
         'formula': f'图谱完整性 100 - 孤立 {gs["isolated"]} - 自环 {self_loop} - 悬空 {dangling} - 失败率惩罚',
         'detail': '图谱一致性与编译异常对稳定性的影响'},
    ]
    weights = {'a1': 0.22, 'a2': 0.18, 'a3': 0.15, 'a4': 0.12,
               'a5': 0.14, 'a6': 0.09, 'a7': 0.10}
    total_score = round(sum(m['value'] * weights.get(m['key'], 1 / 7) for m in metrics))
    risks = []
    if a1 < 50:
        risks.append({'level': 'high', 'title': '文档覆盖率偏低',
                      'desc': f'仅 {ingested}/{total} 份文档可检索，剩余 {pending + processing} 份待编译',
                      'action': '在系统设置中启动文档编译，或等待夜间任务'})
    if a4 < 80 and pages:
        risks.append({'level': 'medium', 'title': '知识页引用缺失',
                      'desc': f'{len(pages) - valid_src} 个知识页的来源无法定位',
                      'action': '核对原文路径后重新生成'})
    if a5 < 70 and pages:
        risks.append({'level': 'high', 'title': '证据忠实度不足',
                      'desc': f'知识页平均质量 {a5} 分，存在要点缺乏原文支撑',
                      'action': '运行知识页质量校验并重生低分页'})
    if a6 < 100:
        risks.append({'level': 'medium', 'title': '拒答边界不清',
                      'desc': '无关问题仍返回了证据片段，可能产生过度回答',
                      'action': '提高召回阈值'})
    if failed:
        risks.append({'level': 'medium', 'title': '存在解析失败文档',
                      'desc': f'{failed} 份文档多次重试仍失败，多为扫描件/旧版 .doc',
                      'action': '在文档管理中筛选“异常”并重新处理，或补充 OCR'})
    if gs['isolated']:
        risks.append({'level': 'low', 'title': '图谱孤立节点',
                      'desc': f'{gs["isolated"]} 个节点没有任何关联边',
                      'action': '运行夜间图谱优化补充关联'})
    # 问题用例定位: 给出具体可点击文档
    problem_docs = [d for d in docs if d['status'] == 'failed'][:8]
    missing_kpages = [d for d in docs if d['status'] == 'completed' and not d.get('kpage')][:8]
    data = {
        'total_score': total_score,
        'grade': '优秀' if total_score >= 85 else '良好' if total_score >= 70 else
                 '合格' if total_score >= 55 else '待改进',
        'metrics': metrics,
        'weights': weights,
        'bench': bench,
        'risks': risks,
        'problem_docs': [{'path': d['path'], 'name': d['name'], 'status': d['status'],
                          'note': d['status_note']} for d in problem_docs],
        'missing_kpages': [{'path': d['path'], 'name': d['name']} for d in missing_kpages],
        'facts': {
            'docs': inv['total'], 'ingested': ingested, 'compiled': inv['compiled_total'],
            'failed': failed, 'pending': pending, 'processing': processing,
            'kpages': len(pages), 'kpage_covered': inv['kpage_covered'],
            'nodes': gs['nodes'], 'edges': gs['edges'], 'density': gs['density'],
            'chunks': wiki.stats().get('chunks', 0),
            'conv_msgs': sum(d.get('count', 0) for d in _conv_days()),
            'isolated': gs['isolated'],
        },
        'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
    }
    with _lock:
        _eval_cache.update({'ts': now, 'data': data})
    return data


def _conv_days():
    days = []
    for f in sorted(glob.glob(os.path.join(config.CONV_DIR, '*.json')), reverse=True):
        try:
            msgs = ru.read_json(f, []) or []
        except Exception:
            msgs = []
        days.append({'day': os.path.basename(f).replace('.json', ''),
                     'count': len(msgs) if isinstance(msgs, list) else 0})
    return days


def conversation_detail(day):
    if not day or '/' in day or '\\' in day or not day.replace('-', '').isdigit():
        return None
    f = os.path.join(config.CONV_DIR, day + '.json')
    msgs = ru.read_json(f, None)
    if not isinstance(msgs, list):
        return None
    # 精简返回, 单条最多 2000 字
    rows = [{'seq': m.get('seq'), 'role': m.get('role'), 'time': m.get('time'),
             'text': str(m.get('text') or '')[:2000]}
            for m in msgs if isinstance(m, dict)]
    return {'day': day, 'count': len(rows), 'messages': rows}


def service_status():
    ok = True
    details = {}
    try:
        st = wiki.stats()
        details['vector'] = {'ok': True, 'sources': st.get('sources'), 'chunks': st.get('chunks')}
    except Exception as e:
        ok = False
        details['vector'] = {'ok': False, 'error': str(e)[:120]}
    try:
        gs = graph_summary()
        details['graph'] = {'ok': True, 'nodes': gs['nodes'], 'edges': gs['edges']}
    except Exception as e:
        ok = False
        details['graph'] = {'ok': False, 'error': str(e)[:120]}
    try:
        inv = inventory()
        details['docs'] = {'ok': True, 'total': inv['total'], 'counts': inv['counts']}
    except Exception as e:
        details['docs'] = {'ok': False, 'error': str(e)[:120]}
    try:
        import shutil
        du = shutil.disk_usage(BASE)
        details['disk'] = {'ok': du.free > 1024 ** 3,
                           'total_gb': round(du.total / 1024 ** 3, 1),
                           'free_gb': round(du.free / 1024 ** 3, 1),
                           'used_pct': round(du.used / du.total * 100, 1)}
    except Exception as e:
        details['disk'] = {'ok': False, 'error': str(e)[:80]}
    details['memory'] = _mem_info()
    return {'ok': ok, 'details': details}


def _mem_info():
    try:
        with open('/proc/meminfo', encoding='utf-8') as f:
            d = {}
            for line in f:
                k, v = line.split(':', 1)
                d[k] = int(v.strip().split()[0])
        total = d.get('MemTotal', 0)
        avail = d.get('MemAvailable', 0)
        return {'total_mb': total // 1024, 'available_mb': avail // 1024,
                'used_pct': round((total - avail) / max(total, 1) * 100, 1)}
    except Exception:
        pass
    try:
        import psutil
        vm = psutil.virtual_memory()
        return {'total_mb': int(vm.total // (1024 * 1024)),
                'available_mb': int(vm.available // (1024 * 1024)),
                'used_pct': round(vm.percent, 1)}
    except Exception:
        return {}


def invalidate_model_status():
    """模型配置/密钥变更后让连通性缓存立即失效。"""
    with _lock:
        _cache.pop('__model_status__', None)


def model_status():
    """LLM 连通性检查(缓存 5 分钟), 不阻塞页面。"""
    key = '__model_status__'
    with _lock:
        item = _cache.get(key)
        if item and time.time() - item[0] < 300:
            return item[1]
    import config_manager as cm
    model = cm.get('ai.model', 'deepseek-v4-flash')
    out = {'configured': False, 'connected': False, 'model': model,
           'provider': 'DeepSeek', 'provider_id': None, 'latency_ms': None,
           'models': [], 'key_source': None}
    try:
        import model_manager as mm
        pid, prov = mm.active_provider(model)
        if pid:
            pub = mm.public_provider(pid, prov)
            out['provider_id'] = pid
            out['provider'] = prov.get('name') or pid
            out['models'] = list(prov.get('models') or [])
            out['key_source'] = pub.get('apiKeySource')
            out['base_url'] = prov.get('baseUrl')
            out['configured'] = bool(pub.get('apiKeySet'))
    except Exception as e:
        out['provider_error'] = str(e)[:120]
    try:
        import llm_client
        base, k = llm_client._cfg()
        out['configured'] = bool(k)
        out['base_url'] = base
        t = time.time()
        # 探针预算 5 个 token 对推理模型是假阴性：思维链把 5 个全吃掉、正文为空，
        # finish_reason=length → 被当成「连不上」，系统设置红着、accept.sh 报红。
        # 2026-12-12 实测 deepseek-v4-flash：5 tokens 必空，256 tokens 1.1 秒回「OK」。
        # 给足预算（64，空则翻倍重试一次），并兜住「思维链占满预算」这种其实是通的回复。
        llm_client.chat([{'role': 'user', 'content': '只回复OK'}], model=model,
                        temperature=0, max_tokens=64, retries=2)
        out['connected'] = True
        out['latency_ms'] = round((time.time() - t) * 1000)
    except Exception as e:
        msg = str(e)
        # reasoning_tokens>0 说明模型真回了、只是正文被思维链挤光：通道与 Key 都正常。
        m = re.search(r'reasoning_tokens=(\d+)', msg)
        if m and int(m.group(1)) > 0:
            out['connected'] = True
            out['latency_ms'] = round((time.time() - t) * 1000)
            out['note'] = '推理模型思维链占满预算，通道正常'
        else:
            out['error'] = msg[:160]
    with _lock:
        _cache[key] = (time.time(), out)
    return out


def clean_snippet(text, limit=300):
    """清理原文中的图片/base64/表格噪声, 输出适合展示的短片段。"""
    t = str(text or '')
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', t)
    t = re.sub(r'!\[[^\]]*\]\[[^\]]*\]', '', t)
    t = re.sub(r'data:image/[^\s)\'"]+', '', t)
    t = re.sub(r'<[^>]{1,80}>', ' ', t)
    t = re.sub(r'<!--.*?-->', ' ', t, flags=re.S)
    t = re.sub(r'\|?\s*:?-{3,}:?\s*\|', ' ', t)
    t = t.replace('**', '').replace('__', '').replace('`', '')
    t = re.sub(r'NaN', '', t)
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    lines = []
    for ln in t.splitlines():
        ln = ln.strip()
        if not ln or set(ln) <= set('-|: '):
            continue
        # Markdown 表格行: 提取单元格, 去掉空值/NaN, 用 · 连接
        if ln.startswith('|') or ln.count('|') >= 2:
            cells = [c.strip().strip('*_`') for c in ln.strip('|').split('|')]
            cells = [c for c in cells if c and c.lower() not in ('nan', 'none')]
            ln = ' · '.join(cells)
        ln = ln.lstrip('#').strip()
        ln = ln.replace('Slide number:', '').strip()
        if ln:
            lines.append(ln)
        if sum(len(x) for x in lines) > limit * 1.6:
            break
    t = '\n'.join(lines).strip()
    if len(t) > limit:
        cut = t[:limit]
        for sep in ('。', '；', '\n', '，'):
            pos = cut.rfind(sep)
            if pos > limit * 0.55:
                cut = cut[:pos + 1]
                break
        t = cut.rstrip() + ('…' if len(t) > len(cut) else '')
    return t


def agent_answer(query, k=6, max_distance=0.95):
    """抽取式知识问答: 只基于真实检索证据回答, 带 [n] 引用编号。

    设计原则: 不调用 LLM 生成未在知识库中出现的内容; 证据不足时明确拒答。
    """
    q = (query or '').strip()
    if not q:
        return {'ok': False, 'error': '问题不能为空'}
    # 「整库多大 / 入库到哪了」直接数，不检索（Q-59）：早先这类问题会命中
    # 以前的对话记录，答成「根据检索到的 3 条证据…用户：知识库里有多少资料？」。
    try:
        import qa_engine
        meta = qa_engine.meta_answer(q)
        if meta:
            meta['related_pages'] = []
            return meta
    except Exception:                      # noqa: BLE001
        pass
    hits = relevant_hits(q, k, max_distance=max_distance)
    pages = load_kpages()
    src2page = {}
    for p in pages:
        if p.get('source'):
            src2page[str(p['source'])] = {'id': p.get('id'), 'title': p.get('title'),
                                          'category': p.get('category')}
    if not hits:
        return {
            'ok': True, 'query': q, 'answer': '',
            'insufficient': True,
            'message': '知识库中未找到相关内容。建议先补充相关文档，或换用更具体的关键词。',
            'evidence': [], 'confidence': 0, 'related_pages': [],
        }
    evidence = []
    seen = set()
    for i, r in enumerate(hits, 1):
        raw = str(r.get('text') or '').strip()
        snippet = clean_snippet(raw, 280)
        key = snippet[:80]
        if not snippet or key in seen:
            continue
        seen.add(key)
        sim = max(0, round((1 - float(r.get('score') or 1)) * 100))
        src = r.get('source')
        page = src2page.get(str(src))
        evidence.append({
            'n': len(evidence) + 1, 'text': snippet, 'full_text': raw[:1200],
            'source': src, 'source_name': os.path.basename(str(src or '')),
            'similarity': sim, 'distance': round(float(r.get('score') or 0), 4),
            'kpage': page,
        })
    if not evidence:
        return {'ok': True, 'query': q, 'answer': '', 'insufficient': True,
                'message': '知识库中未找到可读的相关内容。建议补充文档或换用更具体的关键词。',
                'evidence': [], 'confidence': 0, 'related_pages': []}
    top = evidence[0]
    answer = (f'根据知识库中检索到的 {len(evidence)} 条证据，与问题最相关的内容如下：\n\n'
              f'{top["text"]} [1]\n')
    if len(evidence) > 1:
        answer += f'\n此外，《{evidence[1]["source_name"]}》中也提到：{evidence[1]["text"]} [2]\n'
    answer += ('\n以上回答仅摘录知识库原文，未做超出证据的推测。'
               '可点击引用编号查看右侧原文证据。')
    return {
        'ok': True, 'query': q, 'answer': answer, 'insufficient': False,
        'message': '', 'evidence': evidence, 'confidence': top['similarity'],
        'related_pages': [e['kpage'] for e in evidence if e.get('kpage')][:5],
        'mode': 'extractive',
    }


def scheduler_status():
    import config_manager as cm
    ns = str(cm.get('schedule.night_start', '18:00'))
    ne = str(cm.get('schedule.night_end', '08:30'))
    now = time.localtime()
    cur = now.tm_hour * 60 + now.tm_min
    try:
        sh, sm = map(int, ns.split(':'))
        eh, em = map(int, ne.split(':'))
    except ValueError:
        sh, sm, eh, em = 18, 0, 8, 30
    start, end = sh * 60 + sm, eh * 60 + em
    if start <= end:
        in_window = start <= cur <= end
        next_min = start if cur < start else start + 24 * 60
    else:
        in_window = cur >= start or cur <= end
        next_min = start if cur < start else start
        if in_window and cur <= end:
            next_min = start
    hh, mm = divmod(next_min % (24 * 60), 60)
    return {
        'start': ns, 'end': ne, 'in_window': bool(in_window),
        'now': time.strftime('%H:%M'),
        'next_run': f'{hh:02d}:{mm:02d}',
        'enable_night': bool(cm.get('schedule.enable_night', True)),
        'enable_kpage': bool(cm.get('schedule.enable_kpage', True)),
    }
