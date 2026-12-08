#!/usr/bin/env python3
"""对话 -> 图谱关联补全

把 8 天 542 条对话接入知识图谱:
- 每天一个 conversation 节点, 记录消息/会话统计
- 抽取对话中的实体/概念, 与已有图谱节点合并并建立 mentions 边
- 抽取决策(decision)/想法(idea)节点, 挂接来源对话与涉及实体
- 可选 LLM 抽取, 失败自动回退关键词规则; 全程幂等可重跑
"""
import os
import sys
import re
import json
import glob
import time
import hashlib
import concurrent.futures

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')

import config
import rag_utils as ru
import wiki_compiler as wc

BASE = os.path.dirname(os.path.abspath(__file__))
GRAPH = os.path.join(config.DATA_DIR, 'graph.json')
STATE = os.path.join(config.DATA_DIR, 'conv_graph_state.json')

DECISION_HINTS = ('决定', '确定', '采用', '按照', '就按', '按这个', '改成', '定为',
                  '实施', '方案是', '选择', '优先', '必须', '以后都', '下一步')
IDEA_HINTS = ('想法', '建议', '可以考虑', '思路', '能不能', '是否可以', '设想',
              '希望', '打算', '计划', '试试', '也许可以', '灵感')

PROMPT = '''你是知识图谱抽取器。阅读一天的对话记录，抽取结构化知识。严格输出JSON：
{
 "entities":["对话中明确出现的组织/项目/系统/人名/文件名"],
 "concepts":["对话中讨论的技术或管理概念"],
 "decisions":[{"text":"已经做出的决定（30字内）","evidence":"对话原文摘录（40字内）"}],
 "ideas":[{"text":"提出的想法或建议（30字内）","evidence":"对话原文摘录（40字内）"}]
}
要求：
- entities 最多10个, concepts 最多8个, decisions 最多8条, ideas 最多8条
- 只抽取对话中明确出现的内容, 不编造
- evidence 必须是对话原文逐字摘录
- 全部中文, 简洁'''


def log(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def slug(s):
    return re.sub(r'[^\w\u4e00-\u9fff]+', '-', str(s or '')).strip('-')[:60] or 'x'


def parse_json(resp):
    if not resp:
        return None
    s = resp.find('{')
    if s < 0:
        return None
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
            return json.loads(resp[s:e])
        except json.JSONDecodeError:
            return None
    return None


def load_days():
    out = []
    for f in sorted(glob.glob(os.path.join(config.CONV_DIR, '*.json'))):
        msgs = ru.read_json(f, []) or []
        if not isinstance(msgs, list):
            continue
        msgs = [m for m in msgs if isinstance(m, dict) and str(m.get('text') or '').strip()]
        if not msgs:
            continue
        day = os.path.basename(f).replace('.json', '')
        sessions = sorted({str(m.get('session') or '') for m in msgs if m.get('session')})
        out.append({'day': day, 'msgs': msgs, 'sessions': sessions})
    return out


def heuristic_extract(day):
    decisions, ideas = [], []
    for m in day['msgs']:
        text = str(m.get('text') or '')
        role = m.get('role')
        for raw in re.split(r'[。！？!?\n]+', text):
            s = raw.strip(' \t-*#`')
            if not (6 <= len(s) <= 90):
                continue
            if any(h in s for h in DECISION_HINTS):
                decisions.append({'text': s[:60], 'evidence': s[:80]})
            elif any(h in s for h in IDEA_HINTS):
                ideas.append({'text': s[:60], 'evidence': s[:80]})
            if len(decisions) >= 6 and len(ideas) >= 6:
                break
        if len(decisions) >= 6 and len(ideas) >= 6:
            break
    return {'entities': [], 'concepts': [], 'decisions': decisions[:6], 'ideas': ideas[:6]}


def llm_extract(day):
    import llm_client
    import config_manager as cm
    user_lines = []
    for m in day['msgs']:
        if m.get('role') != 'user':
            continue
        user_lines.append(f"[{m.get('time', '')}] {str(m.get('text') or '')[:600]}")
    if not user_lines:
        user_lines = [f"[{m.get('time', '')}] {str(m.get('text') or '')[:300]}"
                      for m in day['msgs'][:20]]
    context = '\n'.join(user_lines)
    if len(context) > 7000:
        context = context[:3500] + '\n...\n' + context[-3500:]
    resp = llm_client.chat(
        [{'role': 'system', 'content': PROMPT},
         {'role': 'user', 'content': f'日期：{day["day"]}\n消息数：{len(day["msgs"])}\n\n{context}'}],
        model=cm.get('ai.model', 'deepseek-v4-flash'),
        temperature=0.1, max_tokens=2500)
    d = parse_json(resp)
    if not isinstance(d, dict):
        raise ValueError('JSON解析失败')
    return d


def match_labels(text, labels, limit=60):
    hits = {}
    for label, nid, ntype in labels:
        if not label:
            continue
        n = text.count(label)
        if n:
            hits[nid] = (min(n, 20), label, ntype)
    ranked = sorted(hits.items(), key=lambda kv: -kv[1][0])[:limit]
    return [(nid, v[1], v[2], v[0]) for nid, v in ranked]


def extraction_kinds():
    """按设置返回要写入图谱的对话抽取类型。"""
    import config_manager as cm
    kinds = []
    if cm.get('conversation.extract_decisions', True):
        kinds.append(('decisions', 'dec:', '决策'))
    if cm.get('conversation.extract_ideas', True):
        kinds.append(('ideas', 'idea:', '想法'))
    return kinds


def main():
    use_llm = '--no-llm' not in sys.argv
    days = load_days()
    total_msgs = sum(len(d['msgs']) for d in days)
    log(f'对话天数={len(days)} 消息={total_msgs} LLM={use_llm}')
    graph = wc.load_graph()

    # 幂等: 清除上一轮对话/决策/想法节点及其边
    old_ids = {nid for nid in graph['nodes'] if nid.startswith(('conv:', 'dec:', 'idea:'))}
    if old_ids:
        graph['nodes'] = {k: v for k, v in graph['nodes'].items() if k not in old_ids}
        graph['edges'] = [e for e in graph['edges']
                          if e['from'] not in old_ids and e['to'] not in old_ids]

    labels = []
    for nid, n in graph['nodes'].items():
        if n.get('type') in ('entity', 'concept'):
            lb = str(n.get('label') or '').strip()
            if 2 <= len(lb) <= 24:
                labels.append((lb, nid, n['type']))
    labels.sort(key=lambda x: -len(x[0]))
    log(f'可用标签={len(labels)}')

    extractions = {}
    if use_llm:
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            futs = {ex.submit(llm_extract, d): d['day'] for d in days}
            for fut in concurrent.futures.as_completed(futs):
                day = futs[fut]
                try:
                    extractions[day] = fut.result()
                    log(f'LLM抽取 {day} 实体{len(extractions[day].get("entities") or [])} '
                        f'概念{len(extractions[day].get("concepts") or [])} '
                        f'决策{len(extractions[day].get("decisions") or [])} '
                        f'想法{len(extractions[day].get("ideas") or [])}')
                except Exception as e:
                    log(f'LLM抽取失败 {day}: {str(e)[:100]}, 回退规则')
                    extractions[day] = heuristic_extract(next(d for d in days if d['day'] == day))

    covered = 0
    stat = {'days': 0, 'messages': 0, 'entities': 0, 'concepts': 0,
            'decisions': 0, 'ideas': 0, 'mentions': 0, 'llm_days': 0}
    for day in days:
        nid = 'conv:' + day['day']
        ex = extractions.get(day['day']) or heuristic_extract(day)
        if day['day'] in extractions:
            stat['llm_days'] += 1
        text_all = '\n'.join(str(m.get('text') or '') for m in day['msgs'])
        user_msgs = sum(1 for m in day['msgs'] if m.get('role') == 'user')
        wc.add_node(graph, nid, 'conversation', f'对话 {day["day"]}', {
            'day': day['day'], 'messages': len(day['msgs']), 'sessions': len(day['sessions']),
            'user_messages': user_msgs, 'chars': len(text_all),
            'desc': f'{len(day["msgs"])} 条消息 · {len(day["sessions"])} 个会话'})

        matched = match_labels(text_all, labels, limit=70)
        for mid, mlb, mtype, cnt in matched:
            wc.add_edge(graph, nid, mid, 'mentions', min(cnt, 10))
            stat['mentions'] += 1

        # LLM 新实体/概念
        for e in (ex.get('entities') or [])[:10]:
            name = str(e if isinstance(e, str) else (e or {}).get('name') or '').strip()
            if not name or len(name) > 40:
                continue
            eid = 'ent:' + slug(name)
            if eid not in graph['nodes']:
                wc.add_node(graph, eid, 'entity', name, {'desc': '对话中提及', 'from_conversation': True})
                stat['entities'] += 1
            wc.add_edge(graph, nid, eid, 'mentions', 1)
        for c in (ex.get('concepts') or [])[:8]:
            name = str(c if isinstance(c, str) else (c or {}).get('name') or '').strip()
            if not name or len(name) > 40:
                continue
            cid = 'con:' + slug(name)
            if cid not in graph['nodes']:
                wc.add_node(graph, cid, 'concept', name, {'desc': '对话中讨论', 'from_conversation': True})
                stat['concepts'] += 1
            wc.add_edge(graph, nid, cid, 'mentions', 1)

        kinds = extraction_kinds()
        for kind, prefix, etype in kinds:
            items = (ex.get(kind) or [])[:8]
            seen = set()
            for item in items:
                if isinstance(item, str):
                    txt, ev = item, ''
                elif isinstance(item, dict):
                    txt, ev = item.get('text') or '', item.get('evidence') or ''
                else:
                    continue
                txt = str(txt).strip()[:90]
                if len(txt) < 4 or txt in seen:
                    continue
                seen.add(txt)
                # 同一决策在不同天保留独立节点, 便于追踪来源
                did = prefix + hashlib.md5(f'{day["day"]}|{txt}'.encode()).hexdigest()[:12]
                wc.add_node(graph, did, 'decision' if prefix == 'dec:' else 'idea', txt, {
                    'day': day['day'], 'evidence': str(ev)[:160], 'source': f'对话/{day["day"]}',
                    'desc': f'{etype} · 来自 {day["day"]} 对话'})
                wc.add_edge(graph, nid, did, '产生', 1)
                # 决策/想法涉及的对象
                for mid, mlb, mtype, cnt in match_labels(txt + ' ' + str(ev), labels, limit=5):
                    wc.add_edge(graph, did, mid, '涉及', 1)
                stat[etype == '决策' and 'decisions' or 'ideas'] += 1
        stat['days'] += 1
        stat['messages'] += len(day['msgs'])
        covered += len(day['msgs'])
        log(f'{day["day"]}: 消息{len(day["msgs"])} 关联{len(matched)} '
            f'决策{len(ex.get("decisions") or [])} 想法{len(ex.get("ideas") or [])}')

    wc.save_graph(graph)
    state = {'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
             'messages_covered': covered, 'stats': stat,
             'nodes': len(graph['nodes']), 'edges': len(graph['edges'])}
    ru.write_json(STATE, state)
    log(f'完成: 覆盖消息 {covered}/{total_msgs} 节点 {len(graph["nodes"])} 边 {len(graph["edges"])}')
    log(json.dumps(stat, ensure_ascii=False))


if __name__ == '__main__':
    main()
