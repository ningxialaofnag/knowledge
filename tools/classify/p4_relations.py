#!/usr/bin/env python3
"""P4 摸底：让模型在文档之间建"内在关系"（只读，不改库）。

用户口径（2026-12-11）：知识图谱的价值不在好看的图，而在**能显示出逻辑关系**——
向量只解决"像不像"，LLM 解决"什么关系"；关系随知识增删变，用户可查、可改。

用法：
    ./venv/bin/python tools/classify/p4_relations.py --demo        # 抽 8 篇建关系
    ./venv/bin/python tools/classify/p4_relations.py --query 知识中枢
"""
import argparse
import json
import os
import re
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, BASE)
os.chdir(BASE)
import config

CACHE = os.path.join(config.DATA_DIR, 'classify')
OUT = os.path.join(CACHE, 'relations_demo.json')

REL_TYPES = ['细化', '引用', '前置', '导致', '冲突', '重复', '同主题', '依赖']

SEEDS = [
    '2026-12/知识中枢技术架构说明文档.docx',
    '2026-12/知识中枢系统方案.docx',
    '2026-12/附件1数据同步与调度建设项目可研报告.docx',
    '2026-12/附件2网络安全和信息化项目费用编制.docx',
    '2026-12/附件3网络安全和信息化项目审批及备案申请表.docx',
]


def fetch(sources):
    import lancedb
    import config
    t = lancedb.connect(config.DB_DIR).open_table('documents')
    tb = t.to_arrow().select(['source', 'chunk_idx', 'text'])
    want = set(sources)
    acc = {}
    for s, i, x in zip(tb['source'].to_pylist(), tb['chunk_idx'].to_pylist(), tb['text'].to_pylist()):
        if s in want:
            acc.setdefault(s, []).append((i, x or ''))
    return {s: ''.join(x for _, x in sorted(v)) for s, v in acc.items()}


def ask_llm(prompt, max_tokens=2000):
    import llm_client as L
    for _ in range(3):
        try:
            r = L.chat([{'role': 'user', 'content': prompt}], temperature=0.1,
                       max_tokens=max_tokens, retries=2)
        except Exception as e:      # 上游偶发 500，这里重试；别让一次抖动弄丢整轮命名
            print(f'  LLM 异常，重试：{str(e)[:80]}', file=sys.stderr)
            time.sleep(5)
            continue
        if r and r.strip():
            return r.strip()
        max_tokens *= 2
    return ''


def demo(seed_sources, extra=3):
    import pickle
    allsrc = [str(s) for s in pickle.load(open(os.path.join(CACHE, 'sources.pkl'), 'rb'))]
    seen, sources = set(), []
    for s in seed_sources:                      # 同一份文件的多个副本只留一篇，否则关系里全是"重复"
        if s in allsrc and os.path.basename(s) not in seen:
            seen.add(os.path.basename(s)); sources.append(s)
    # 再补几篇"同主题但不同目录"的，好让关系有跨类可连
    pool = [s for s in allsrc if not s.startswith('对话/') and s not in sources
            and re.search(r'知识中枢|数据同步|网络安全和信息化|数字化转型', s)]
    for s in pool:
        if len(sources) >= 8:
            break
        if os.path.basename(s) not in seen:
            seen.add(os.path.basename(s)); sources.append(s)
    txt = {s: re.sub(r'\s+', ' ', txt) for s, txt in fetch(sources).items()}

    lines = []
    for i, s in enumerate(sources, 1):
        body = txt.get(s, '')[:260]
        lines.append(f'[D{i}] {s}\n    {body}')
    prompt = f"""下面是 {len(sources)} 篇企业文档（国电电力信息化/数字化条线）。

{chr(10).join(lines)}

请找出这些文档之间**真实存在的逻辑关系**。只连你能从上面文字里看出依据的，
不要为了凑数硬连。关系类型只能是：{ ' / '.join(REL_TYPES) }。

- 细化：后者是前者的一部分或展开
- 引用：后者引用前者的结论/标准
- 前置：后者是前者开展的前提
- 导致：前者的问题/结论造成后者
- 冲突：两篇对同一件事的说法矛盾
- 重复：内容高度重合
- 同主题：同一业务但无直接因果

输出 JSON 数组，每条：
{{"from":"D1","to":"D2","type":"细化","why":"一句话","evidence":"原文里支撑这句的短句"}}

只输出 JSON，不要解释。宁可少几条，也不要编。"""
    raw = ask_llm(prompt)
    m = re.search(r'\[.*\]', raw, re.S)
    edges = json.loads(m.group(0)) if m else []
    ok = []
    for e in edges:
        f, t = e.get('from', ''), e.get('to', '')
        if re.fullmatch(r'D\d+', f) and re.fullmatch(r'D\d+', t) and f != t and e.get('type') in REL_TYPES \
                and os.path.basename(sources[int(f[1:]) - 1]) != os.path.basename(sources[int(t[1:]) - 1]):
            ok.append({'from': sources[int(f[1:]) - 1], 'to': sources[int(t[1:]) - 1],
                       'type': e['type'], 'why': e.get('why', ''), 'evidence': e.get('evidence', ''),
                       'verdict': 'ai'})
    json.dump({'docs': sources, 'edges': ok}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

    print(f'\n## 文档 {len(sources)} 篇，模型给出 {len(ok)} 条关系\n')
    print('| 从 | 关系 | 到 | 依据 |')
    print('|---|---|---|---|')
    for e in ok:
        print(f"| {os.path.basename(e['from'])[:22]} | **{e['type']}** | {os.path.basename(e['to'])[:22]} | {e['why'][:40]} |")
    print(f'\n写入 {OUT}', file=sys.stderr)


def query(kw):
    d = json.load(open(OUT, encoding='utf-8'))
    docs = d['docs']
    edges = d['edges']
    hit = [s for s in docs if kw in os.path.basename(s)]
    if not hit:
        import pickle
        pass
    print(f'\n## 查询：{kw}\n')
    if not hit:
        print('（文件名没命中，真实实现里会退到全文检索 + 向量召回）')
        return
    for h in hit:
        print(f'**{h}**')
        for e in edges:
            if e['from'] == h:
                print(f'  --{e["type"]}--> {e["to"]}　（{e["why"]}）')
            elif e['to'] == h:
                print(f'  <--{e["type"]}-- {e["from"]}　（{e["why"]}）')
        print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--demo', action='store_true')
    ap.add_argument('--query', default='')
    a = ap.parse_args()
    if a.demo:
        demo(SEEDS)
    if a.query:
        query(a.query)


if __name__ == '__main__':
    main()
