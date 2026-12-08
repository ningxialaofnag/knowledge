#!/usr/bin/env python3
"""知识自我优化: 定期回顾知识页,发现新关联/合并重复概念/优化结构"""
import os, sys, json, glob, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import config_manager as cm
import wiki_compiler as wc
import llm_client
import rag_utils as ru

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(config.DATA_DIR, 'evolve_state.json')
PAGES = config.KPAGE_DIR
LOCK = os.path.join(config.DATA_DIR, '.evolve.lock')


def load_state():
    s = ru.read_json(STATE, None)
    if isinstance(s, dict):
        s.setdefault('merges', [])
        s.setdefault('links', [])
        return s
    return {'last_run': None, 'runs': 0, 'merges': [], 'links': []}


def save_state(s):
    s['merges'] = s.get('merges', [])[-200:]
    s['links'] = s.get('links', [])[-200:]
    s['similar_links'] = s.get('similar_links', [])[-200:]
    ru.write_json(STATE, s)


def slug(s):
    import re
    return re.sub(r'[^\w\u4e00-\u9fff]+', '-', s).strip('-')[:60]


def find_duplicate_concepts(graph, threshold=0.85):
    """找重复/高度相似的概念节点,准备合并"""
    import difflib
    concepts = [(nid, n) for nid, n in graph['nodes'].items() if n.get('type') == 'concept']
    dup = []
    seen = set()
    for i in range(len(concepts)):
        a_id, a = concepts[i]
        la = a.get('label') or ''
        if not la or a_id in seen:
            continue
        for j in range(i + 1, len(concepts)):
            b_id, b = concepts[j]
            lb = b.get('label') or ''
            if not lb or b_id in seen:
                continue
            # 快速剪枝: 长度差异过大时不可能 >= 0.85
            if max(len(la), len(lb)) and min(len(la), len(lb)) / max(len(la), len(lb)) < 0.5:
                continue
            r = difflib.SequenceMatcher(None, la, lb).ratio()
            if r >= threshold:
                keep, merge = (a_id, b_id) if len(la) >= len(lb) else (b_id, a_id)
                dup.append({'keep': keep, 'merge': merge, 'a': la, 'b': lb,
                            'ratio': round(r, 3)})
                seen.add(merge)
    return dup


def merge_duplicates(graph, dups):
    """合并重复概念,转移边; 最后统一去重并清理自环。"""
    merged = 0
    for d in dups:
        keep, mg = d['keep'], d['merge']
        if keep not in graph['nodes'] or mg not in graph['nodes']:
            continue
        for e in graph['edges']:
            if e['from'] == mg:
                e['from'] = keep
            if e['to'] == mg:
                e['to'] = keep
        graph['nodes'].pop(mg, None)
        merged += 1
    if merged:
        seen = set()
        newedges = []
        for e in graph['edges']:
            if e['from'] == e['to']:
                continue
            k = (e['from'], e['to'], e['type'])
            if k in seen:
                continue
            seen.add(k)
            newedges.append(e)
        graph['edges'] = newedges
    return merged


def find_cross_links(graph, max_links=30):
    """发现知识页之间的新关联(共同提及同一实体)"""
    from collections import defaultdict
    ent2pages = defaultdict(set)
    for e in graph['edges']:
        if e.get('type') == 'mentions':
            src, tgt = e['from'], e['to']
            if src.startswith(('src:', 'conv:')) and tgt.startswith('ent:'):
                ent2pages[tgt].add(src)
    edge_pairs = {(e['from'], e['to']) for e in graph['edges']}
    new_links = []
    for ent, pages in ent2pages.items():
        pl = sorted(pages)
        if len(pl) < 2:
            continue
        for i in range(len(pl)):
            for j in range(i + 1, min(len(pl), i + 4)):
                a, b = pl[i], pl[j]
                if (a, b) not in edge_pairs:
                    new_links.append({'from': a, 'to': b, 'via': ent, 'weight': 1})
                    if len(new_links) >= max_links:
                        return new_links
    return new_links


def add_cross_links(graph, links):
    """添加知识页之间的关联边"""
    added = 0
    for l in links:
        if l['from'] not in graph['nodes'] or l['to'] not in graph['nodes']:
            continue
        wc.add_edge(graph, l['from'], l['to'], 'related', 1)
        added += 1
    return added


def link_settings():
    """读取设置页的自动关联开关与阈值(每次运行重新读取, 无需重启)。"""
    auto_link = bool(cm.get('graph.auto_link', True))
    try:
        threshold = float(cm.get('graph.link_threshold', 0.72))
    except (TypeError, ValueError):
        threshold = 0.72
    threshold = max(0.0, min(threshold, 1.0))
    return auto_link, threshold


def _page_source_map(graph):
    """知识页 source 路径 / 文件名 -> 图谱 source 节点 id。"""
    by_path, by_name = {}, {}
    for nid, n in graph['nodes'].items():
        if n.get('type') != 'source':
            continue
        meta = n.get('meta') or {}
        path = str(meta.get('path') or '')
        if path:
            by_path[path] = nid
        label = str(n.get('label') or '')
        if label:
            by_name[label] = nid
    return by_path, by_name


def _page_text(p):
    parts = [str(p.get('title') or ''), str(p.get('summary') or '')]
    parts.extend(str(t) for t in (p.get('tags') or []))
    for pt in (p.get('points') or [])[:6]:
        if isinstance(pt, dict):
            parts.append(str(pt.get('text') or ''))
    return ' '.join(parts)


def find_similar_page_links(graph, pages, threshold=0.72, max_links=30):
    """按标题/摘要/标签相似度建立知识页关联, 阈值来自 graph.link_threshold。

    与 find_cross_links(共同实体) 互补: 这里覆盖"内容相似但没有共同实体"的页面。
    """
    import difflib
    by_path, by_name = _page_source_map(graph)
    rows, seen_src = [], set()
    for p in pages[:120]:
        if not isinstance(p, dict):
            continue
        src = (by_path.get(str(p.get('source') or ''))
               or by_name.get(str(p.get('source_name') or '')))
        if not src or src in seen_src:
            continue
        tags = {str(t).strip() for t in (p.get('tags') or []) if str(t).strip()}
        text = _page_text(p)
        if not text.strip():
            continue
        seen_src.add(src)
        rows.append({'src': src, 'text': text, 'tags': tags,
                     'title': str(p.get('title') or '')})
    edge_pairs = {(e['from'], e['to']) for e in graph['edges']}
    out = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if (a['src'], b['src']) in edge_pairs or (b['src'], a['src']) in edge_pairs:
                continue
            seq = difflib.SequenceMatcher(None, a['text'], b['text']).ratio()
            union = a['tags'] | b['tags']
            jac = (len(a['tags'] & b['tags']) / len(union)) if union else 0.0
            score = max(seq, jac)
            if score < threshold:
                continue
            out.append({'from': a['src'], 'to': b['src'],
                        'score': round(score, 3), 'threshold': threshold,
                        'a': a['title'], 'b': b['title']})
            edge_pairs.add((a['src'], b['src']))
            if len(out) >= max_links:
                return out
    return out


def optimize_with_llm(graph, pages_sample):
    """用LLM优化概念描述和关系类型"""
    if not pages_sample:
        return 0
    prompt = '''你是知识图谱优化专家。分析以下知识页要点，找出概念之间的深层关联。

输出严格JSON：
{"links":[{"from":"概念A","to":"概念B","type":"包含/依赖/支撑/演进/对立","reason":"简要说明"}]}

要求：最多10条，只输出确实存在逻辑关联的概念对，不要编造。'''
    text = json.dumps(pages_sample[:8], ensure_ascii=False)[:3500]
    try:
        resp = llm_client.chat([
            {'role': 'system', 'content': prompt},
            {'role': 'user', 'content': text},
        ], max_tokens=2500)
        s = resp.find('{')
        d = None
        if s >= 0:
            depth = 0
            e = -1
            ins = False
            esc = False
            for k in range(s, len(resp)):
                ch = resp[k]
                if esc:
                    esc = False
                    continue
                if ch == '\\':
                    esc = True
                    continue
                if ch == '"':
                    ins = not ins
                    continue
                if ins:
                    continue
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        e = k + 1
                        break
            if e > 0:
                try:
                    d = json.loads(resp[s:e])
                except json.JSONDecodeError:
                    pass
        if not d:
            return 0
        lbl2id = {n['label']: nid for nid, n in graph['nodes'].items()}
        added = 0
        for l in (d.get('links') or [])[:10]:
            if not isinstance(l, dict):
                continue
            a = lbl2id.get((l.get('from') or '').strip())
            b = lbl2id.get((l.get('to') or '').strip())
            if a and b and a != b:
                wc.add_edge(graph, a, b, l.get('type') or 'related')
                added += 1
        return added
    except Exception as e:
        ru.log.warning('LLM 关联分析失败: %s', e)
        return 0


def main():
    try:
        lock = ru.FileLock(LOCK, timeout=0)
        lock.acquire()
    except TimeoutError:
        ru.log.warning('已有知识优化任务在运行, 跳过')
        return
    try:
        _main()
    finally:
        lock.release()


def _main():
    state = load_state()
    graph = wc.load_graph()
    before = (len(graph['nodes']), len(graph['edges']))
    log = []

    def L(m):
        print(m, flush=True)
        log.append(m)

    L(f'优化前: 节点{before[0]} 边{before[1]}')

    auto_link, threshold = link_settings()
    L(f'关联设置: auto_link={auto_link} 阈值={threshold}')

    dups = find_duplicate_concepts(graph)
    if dups:
        merged = merge_duplicates(graph, dups)
        L(f'合并重复概念: {merged} 组')
        state['merges'] = state.get('merges', []) + dups[:20]

    pages = []
    for f in sorted(glob.glob(os.path.join(PAGES, '*.json')))[:120]:
        d = ru.read_json(f, None)
        if isinstance(d, dict):
            pages.append(d)

    if auto_link:
        links = find_cross_links(graph)
        if links:
            added = add_cross_links(graph, links)
            L(f'新增跨页关联: {added} 条')
            state['links'] = state.get('links', []) + [{'via': l['via'], 'n': 1} for l in links[:20]]

        sim_links = find_similar_page_links(graph, pages, threshold=threshold)
        if sim_links:
            added = add_cross_links(graph, sim_links)
            L(f'新增相似关联: {added} 条 (阈值 {threshold})')
            state['similar_links'] = state.get('similar_links', []) + sim_links[:20]

        if pages:
            n = optimize_with_llm(graph, pages)
            L(f'LLM深层关联: 新增 {n} 条')
    else:
        L('自动关联已关闭, 跳过跨页/相似/LLM关联')

    wc.save_graph(graph)
    after = (len(graph['nodes']), len(graph['edges']))
    L(f'优化后: 节点{after[0]} 边{after[1]}')
    state['last_run'] = time.strftime('%Y-%m-%d %H:%M:%S')
    state['last_threshold'] = threshold
    state['last_auto_link'] = auto_link
    state['runs'] = state.get('runs', 0) + 1
    save_state(state)


if __name__ == '__main__':
    main()
