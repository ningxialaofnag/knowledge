#!/usr/bin/env python3
"""评测工具自身的测试（tools/eval_answer.py）。

评测工具本身要是算错，后面所有「答对率」都是假的，所以判分逻辑单独测。
跑法：./venv/bin/python tests/test_eval_answer.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import eval_answer as EV

FAIL = []


def check(name, ok, detail=''):
    if ok:
        print('  ✓ ' + name)
    else:
        print('  ✗ ' + name + ('  ' + str(detail) if detail else ''))
        FAIL.append(name)


def res(answer, evidence=()):
    return {'answer': answer,
            'evidence': [{'text': t} for t in evidence]}


def main():
    print('\n== 判分：捞到 / 答对 ==')
    it = {'q': '经费多少', 'expect': '260'}
    r = EV.judge(it, res('课题一科研经费为260万元 [1]。', ['科研经费260万元']))
    check('证据里有 → 捞到', r['evidence'] is True)
    check('回答里有 → 答对', r['answer'] is True)
    check('没有编数', r['fabricated'] == [], r['fabricated'])

    r2 = EV.judge(it, res('课题一科研经费为260万元。', ['与此无关的正文']))
    check('证据里没有 → 没捞到', r2['evidence'] is False)
    check('回答对但证据不在，仍算答对', r2['answer'] is True)

    r3 = EV.judge(it, res('文档里没提到具体金额。', ['科研经费260万元']))
    check('证据在却答不知道 → refused', r3['refused'] is True)
    check('这种情况不算答对', r3['answer'] is False)

    print('\n== 判分：编造数字 ==')
    r4 = EV.judge(it, res('课题一经费260万元，比去年增长37% [1]。', ['课题一经费260万元']))
    check('凭空冒出的 37 被抓出来', '37' in r4['fabricated'], r4['fabricated'])
    r5 = EV.judge(it, res('经费260万元（见第2章）[1]。', ['经费260万元（见第2章）']))
    check('证据里有的数字不误报', r5['fabricated'] == [], r5['fabricated'])

    print('\n== 判分：开头就拒答的不算答对 ==')
    r6 = EV.judge(it, {'answer': '知识库中没有足够信息回答该问题。……（后文要点里抄到 260 万元）',
                       'evidence': [{'n': 2, 'text': '科研经费260万元'}]})
    check('首句拒答 → refused', r6['refused'] is True)
    check('首句拒答 → 不算答对', r6['answer'] is False)

    print('\n== 判分：引用要对得上出处 ==')
    good = EV.judge(it, {'answer': '经费260万元 [2]。',
                         'evidence': [{'n': 1, 'text': '无关段落'},
                                      {'n': 2, 'text': '科研经费260万元'}]})
    check('[2] 指向的证据里有这个数 → 出处对得上', good['cited_ok'] is True)
    bad = EV.judge(it, {'answer': '经费260万元 [1]。',
                        'evidence': [{'n': 1, 'text': '无关段落'},
                                     {'n': 2, 'text': '科研经费260万元'}]})
    check('[1] 指向的证据里没有 → 出处对不上', bad['cited_ok'] is False)
    check('没引用 → 出处不算对上',
          EV.judge(it, {'answer': '经费260万元。', 'evidence': [{'n': 1, 'text': 'x260'}]})['cited_ok'] is False)

    print('\n== 汇总 ==')
    s = EV.summarize([
        {'answer': True, 'evidence': True, 'refused': False, 'fabricated': [], 'seconds': 2},
        {'answer': False, 'evidence': True, 'refused': True, 'fabricated': ['9'], 'seconds': 4},
    ])
    check('答对 1/2', s['correct'] == 1 and s['n'] == 2, s)
    check('正确率 50%', s['acc'] == 50.0, s)
    check('检索命中 100%', s['recall'] == 100.0, s)
    check('编造 1 条', s['fabricated'] == 1, s)
    check('引用出处率字段存在', 'cited_rate' in s, s)
    check('平均耗时 3s', s['avg_seconds'] == 3.0, s)

    print('\n== 题库 ==')
    bank = EV.load_bank()
    check('题库不少于 10 题', len(bank) >= 10, len(bank))
    check('每题都有问句与期望事实',
          all(b.get('q') and b.get('expect') for b in bank))
    md = EV.to_markdown([{'q': '问', 'expect': '1', 'evidence': True, 'answer': True,
                          'fabricated': [], 'seconds': 1, 'answer_head': '答'}],
                        EV.summarize([{'answer': True, 'evidence': True, 'refused': False,
                                       'fabricated': [], 'seconds': 1}]))
    check('Markdown 有表头', '| # | 问题 | 期望 |' in md, md[:80])

    print()
    if FAIL:
        print(f'FAILED {len(FAIL)}:')
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
