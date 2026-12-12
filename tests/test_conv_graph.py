#!/usr/bin/env python3
"""tests/test_conv_graph.py — 对话→图谱抽取的纯函数回归（S-80）。

为什么补这一组：
  `conv_graph.py` 每天把对话整理成「决策 / 想法 / 实体 / 概念」写进图谱，
  成果会出现在知识图谱和首页统计里，但它此前没有测试。
  真正容易悄悄坏掉的是**解析**这一层：
    - LLM 回一段带 ```json 围栏和前后废话的文本 → 解析不出来就整条丢失
    - 启发式抽取的「决策/想法」判定 → 判错了图谱里就多出莫名其妙的节点
    - slug() 生成的节点 id → 变了就把同一件事拆成两个节点
  这几处都不连网、不花钱，适合钉住。

跑法：./venv/bin/python tests/test_conv_graph.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import conv_graph as cg  # noqa: E402

PASS = FAIL = 0
FAILED = []


def check(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ✓ %s' % name)
    else:
        FAIL += 1
        FAILED.append(name)
        print('  ✗ %s  %s' % (name, detail))


def main():
    # ---- 1. slug：节点 id 要稳定（变了 = 同一件事裂成两个节点）----
    check('[1] 中文保留、标点变连字符', cg.slug('知识中枢 v2.0 上线!') == '知识中枢-v2-0-上线',
          cg.slug('知识中枢 v2.0 上线!'))
    check('[1b] 同一输入永远同一输出', cg.slug('决策：换成 PostgreSQL') == cg.slug('决策：换成 PostgreSQL'))
    check('[1c] 长度封顶 60', len(cg.slug('长' * 200)) == 60, len(cg.slug('长' * 200)))
    check('[1d] 空值给占位而不是空 id', cg.slug('') == 'x' and cg.slug(None) == 'x', (cg.slug(''), cg.slug(None)))

    # ---- 2. parse_json：LLM 很爱包一层围栏和废话 ----
    raw = '好的，结果如下：\n```json\n{"entities":["知识中枢"],"decisions":[]}\n```\n希望有帮助'
    d = cg.parse_json(raw)
    check('[2] 能扒出 ```json 围栏里的对象', isinstance(d, dict) and d.get('entities') == ['知识中枢'], d)
    d = cg.parse_json('{"a": 1}')
    check('[2b] 裸 JSON 也能解析', d == {'a': 1}, d)
    check('[2c] 空回复返回 None（不抛异常）', cg.parse_json('') is None)
    check('[2d] 完全不是 JSON 返回 None', cg.parse_json('抱歉，我无法完成') is None)

    # ---- 3. heuristic_extract：LLM 不可用时的兜底，判错会写脏图谱 ----
    day = {'day': '2026-12-01', 'msgs': [
        {'role': 'user', 'text': '决定采用方案 B，下周就上。'},
        {'role': 'assistant', 'text': '可以考虑加一个缓存层试试。'},
        {'role': 'user', 'text': '嗯。'},
    ], 'sessions': []}
    r = cg.heuristic_extract(day)
    dt = ' '.join(x['text'] for x in r['decisions'])
    it = ' '.join(x['text'] for x in r['ideas'])
    check('[3] 「决定」句进 decisions', '采用方案 B' in dt, dt)
    check('[3b] 「可以考虑」句进 ideas', '缓存层' in it, it)
    check('[3c] 太短的句子不进（「嗯。」）',
          not any(len(x['text']) < 6 for x in r['decisions'] + r['ideas']), r)
    check('[3d] 决策与想法不重叠',
          not (set(x['text'] for x in r['decisions']) & set(x['text'] for x in r['ideas'])), r)
    check('[3e] 各自最多 6 条', len(r['decisions']) <= 6 and len(r['ideas']) <= 6, r)
    check('[3f] 每条都带 evidence（图谱要靠它回原文）',
          all(x.get('evidence') for x in r['decisions'] + r['ideas']), r)

    many = {'day': '2026-12-02',
            'msgs': [{'role': 'user', 'text': '决定这件事第%d个，按方案来推进。' % i}
                     for i in range(20)], 'sessions': []}
    r = cg.heuristic_extract(many)
    check('[3g] 20 句也只取 6 条（不刷爆图谱）', len(r['decisions']) == 6, len(r['decisions']))

    # ---- 4. match_labels：实体挂边按出现次数排序 ----
    labels = [('知识中枢', 'n1', '实体'), ('图谱', 'n2', '概念'), ('从未出现', 'n3', '实体')]
    hits = cg.match_labels('知识中枢 与 图谱：知识中枢 又提到 知识中枢，图谱一次', labels)
    check('[4] 没出现的 label 不挂边', all(h[0] != 'n3' for h in hits), hits)
    check('[4b] 按出现次数排序', hits[0][0] == 'n1', hits)
    check('[4c] 次数封顶 20（防一次长文刷爆）',
          cg.match_labels('知识中枢 ' * 100, labels)[0][3] == 20,
          cg.match_labels('知识中枢 ' * 100, labels)[0][3])
    check('[4d] limit 生效',
          len(cg.match_labels('知识中枢 图谱', labels, limit=1)) == 1)

    # ---- 5. extraction_kinds：设置里的开关要真的生效 ----
    import config_manager as cm
    real_get = cm.get
    try:
        cm.get = lambda k, d=None: True
        k1 = [x[0] for x in cg.extraction_kinds()]
        cm.get = lambda k, d=None: False
        k2 = [x[0] for x in cg.extraction_kinds()]
        cm.get = lambda k, d=None: (k == 'conversation.extract_ideas')
        k3 = [x[0] for x in cg.extraction_kinds()]
    finally:
        cm.get = real_get
    check('[5] 两个开关都开 → decisions + ideas', k1 == ['decisions', 'ideas'], k1)
    check('[5b] 都关 → 一条都不写', k2 == [], k2)
    check('[5c] 只开想法 → 只写 ideas', k3 == ['ideas'], k3)
    # 节点 id 前缀（dec:/idea:）和显示名是图谱里的既有约定，改了等于把老节点拆成两组
    try:
        cm.get = lambda k, d=None: True
        ks = cg.extraction_kinds()
    finally:
        cm.get = real_get
    check('[5d] 类型元组与图谱约定一致（dec:/idea: 前缀）',
          ks == [('decisions', 'dec:', '决策'), ('ideas', 'idea:', '想法')], ks)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    if FAILED:
        print('失败: ' + ', '.join(FAILED))
        return 1
    print('ALL PASS')
    return 0


sys.exit(main())
