#!/usr/bin/env python3
"""长证据取证窗口（qa_engine._clip_to_query）的测试。

背景（Q-61，2026-12-06 实测）：问「课题二经费是多少」，检索到的表格块里
「课题二…596万元」在**第 730 个字符**上，而证据按 `text[:700]` 一律砍前 700 字
—— 检索捞到了、模型看不见，于是答「知识库中没有足够信息」。截断位置决定
答对答不对，这是最阴的一种「不准」。

跑法：./venv/bin/python tests/test_qa_clip.py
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
    q = '课题二的经费是多少？'

    print('\n== 短文本原样返回 ==')
    check('不截断', Q._clip_to_query('只有596万元', q) == '只有596万元')
    check('空文本不崩', Q._clip_to_query('', q) == '')
    check('None 不崩', Q._clip_to_query(None, q) == '')

    print('\n== 事实在结尾：必须带进窗口 ==')
    tail = ('无关内容。' * 200) + '课题一经费260万元；课题二“300MW机组”科研经费596万元。'
    c = Q._clip_to_query(tail, q, 700)
    check('结尾的 596 带进来了', '596' in c, c[-60:])
    check('窗口长度不超限', len(c) <= 702, len(c))
    check('做了省略标记', c.startswith('…'), c[:10])

    print('\n== 事实在中间：要落在窗口中间，前后都有上下文 ==')
    mid = ('前置内容。' * 250) + '课题二“300MW机组”科研经费596万元。' + ('后置内容。' * 250)
    c2 = Q._clip_to_query(mid, q, 700)
    pos = c2.find('596')
    check('中间的 596 带进来了', pos >= 0, pos)
    check('大致居中（0.25~0.75）', 0.25 <= pos / max(len(c2), 1) <= 0.75, round(pos / len(c2), 2))
    check('前后都有上下文', '前置内容' in c2 and '后置内容' in c2)

    print('\n== 兜底 ==')
    check('没有问句时砍前 700', Q._clip_to_query('x' * 900, '') == 'x' * 700)
    nohit = Q._clip_to_query('完全无关的一大段。' * 100, '配电柜接地电阻', 300)
    check('一个词都没命中时保留开头', nohit.startswith('完全无关'), nohit[:20])

    print('\n== 关键词切分 ==')
    terms = Q._query_terms('课题二的经费是多少？')
    check('切出了「课题二」', '课题二' in terms, list(terms)[:8])
    check('虚词片段被滤掉', not any(all(ch in Q._STOP_CH for ch in t) for t in terms))
    check('空问句没有关键词', Q._query_terms('') == set())

    print('\n== 证据块确实用了窗口 ==')
    ev = [{'n': 1, 'source': '某表.xlsx', 'text': tail}]
    blk = Q._evidence_block(ev, q)
    check('证据块里出现 596', '596' in blk, blk[-80:])
    check('证据块带来源行', '[1] 来源：某表.xlsx' in blk, blk[:40])

    print()
    if FAIL:
        print(f'FAILED {len(FAIL)}:')
        for f in FAIL:
            print('  -', f)
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
