#!/usr/bin/env python3
"""「整库多大 / 入库到哪了」这类元问题直接答数字（qa_engine.meta_answer）。

背景（Q-59，2026-12-06 实测）：问「知识中枢现在有多少份资料」，检索把**以前的
对话记录**当成证据捞出来，答成「根据检索到的 3 条证据…[12-05 15:51] 用户：
知识库里现在有多少份资料？」——用户问系统状态，系统在翻旧账。

跑法：./venv/bin/python tests/test_meta_answer.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import qa_engine as Q

FAIL = []


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def main():
    print('\n== 该判成元问题的 ==')
    for q in ('知识中枢现在有多少份资料', '知识库现在多大规模', '入库进度到哪了',
              '扫描件还剩多少', 'OCR队列还有多久跑完', '索引里一共几个检索块',
              '还有多少篇文档没入库'):
        check(q, Q.meta_answer(q) is not None)

    print('\n== 不该判成元问题的（问的是内容） ==')
    for q in ('知识库里关于网络安全等级保护的要求有哪些',
              '这份文档里有多少条数据',
              '公司有多少台主变',
              '亚临界机组综合升级的成果是什么',
              '设备台账怎么做'):
        check(q, Q.meta_answer(q) is None, '被误判成元问题了')

    print('\n== 答案里得是真数字 ==')
    r = Q.meta_answer('知识中枢现在有多少份资料')
    a = r['answer']
    check('带「工作文档」', '工作文档' in a, a[:60])
    check('带「向量库」', '向量库' in a, a[:60])
    check('带「扫描件队列」', '扫描件队列' in a, a[:60])
    check('数字不是 0 份', not a.startswith('知识库现状（实时统计，不是从资料里检索出来的）：\n· 工作文档 0 份'), a[:80])
    check('不引用证据', r['evidence'] == [])
    check('mode=meta', r['mode'] == 'meta', r['mode'])
    check('confidence=1.0', r['confidence'] == 1.0, r['confidence'])
    check('给了追问建议', bool(r['followups']))

    print('\n== answer() 要短路，不去检索 ==')
    def _boom(*a, **k):
        raise AssertionError('元问题不该走检索')
    old = Q.retrieve
    Q.retrieve = _boom
    try:
        r2 = Q.answer('知识中枢现在有多少份资料')
        check('answer 直接返回统计', r2.get('mode') == 'meta', r2.get('mode'))
    finally:
        Q.retrieve = old

    print('\n== 旧入口（insights.agent_answer）也要走同一套 ==')
    import insights
    r3 = insights.agent_answer('知识中枢现在有多少份资料', 3)
    check('旧入口也回统计', '工作文档' in (r3.get('answer') or ''), (r3.get('answer') or '')[:60])
    check('旧入口 mode=meta', r3.get('mode') == 'meta', r3.get('mode'))
    r4 = insights.agent_answer('设备台账怎么做', 3)
    check('旧入口的内容问题照常检索', r4.get('mode') != 'meta', r4.get('mode'))

    print()
    if FAIL:
        print(f'FAILED {len(FAIL)}:')
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
