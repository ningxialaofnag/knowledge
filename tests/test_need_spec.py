#!/usr/bin/env python3
"""需求规格书（need_spec）测试。

守三条底线：
  1. 用户提的硬要求必须逐条进 constraints——漏一条，正文就少一块。
  2. 用户没说的不许塞进 constraints（那是 assumptions 的位置）；
     把「我猜的」混进「用户说的」里，确认单就会失真，用户核对时被误导。
  3. 模型挂了/返回空，不能把整次生成卡死，也不能凭空造约束。

跑法：venv/bin/python tests/test_need_spec.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.workflows import need_spec as NS  # noqa: E402


def _fake(data: dict):
    NS._json_call = lambda *a, **k: data


def t_constraints_extracted():
    """用户原话里的每条硬要求都要进 constraints，编号连续。"""
    _fake({
        'doctype': '招标文件', 'subject': '机房巡检机器人采购',
        'audience': '潜在投标人', 'purpose': '选定供应商',
        'constraints': [
            {'text': '预算180万元', 'kind': 'amount'},
            {'text': '要求国产化', 'kind': 'technical'},
            {'text': '三个月内到货', 'kind': 'deadline'},
        ],
        'assumptions': [{'text': '公开招标', 'why': '金额达到标准'}],
        'clarify': [],
    })
    s = NS.parse_need('编个机房巡检机器人的招标文件，预算180万，国产化，三个月到货')
    assert s['doctype'] == '招标文件', s['doctype']
    assert s['template'] == 'zhaobiao', s['template']
    assert [c['id'] for c in s['constraints']] == ['R1', 'R2', 'R3'], s['constraints']
    assert '预算180万元' in [c['text'] for c in s['constraints']]
    print('  ok 约束逐条入册：', [c['id'] for c in s['constraints']])


def t_assumptions_not_constraints():
    """系统自己补的只能进 assumptions，不能冒充用户要求。"""
    _fake({
        'doctype': '招标文件', 'subject': 'X 采购',
        'constraints': [{'text': '预算180万元', 'kind': 'amount'}],
        'assumptions': [
            {'text': '采用公开招标', 'why': '惯例'},
            {'text': '综合评估法', 'why': '能承载演示评分'},
        ],
        'clarify': [{'question': '是采购方还是投标方的文件？', 'default': '招标文件'}],
    })
    s = NS.parse_need('编个招标文件，预算180万')
    assert len(s['constraints']) == 1, f'只该有 1 条用户要求：{s["constraints"]}'
    assert len(s['assumptions']) == 2, s['assumptions']
    assert len(s['clarify']) == 1, s['clarify']
    card = NS.render_card(s)
    assert '你提的 1 条硬要求' in card, card
    assert '按惯例先按这样写' in card, card
    assert '默认' in card, card
    print('  ok 用户要求 / 系统假设 / 待确认 三类分得开')


def t_rule_fallback():
    """模型返回空：用正则从原话里兜出带数字的约束，不许造。"""
    NS._json_call = lambda *a, **k: {}
    s = NS.parse_need('写个采购方案，预算30万元，两个月内完成')
    texts = [c['text'] for c in s['constraints']]
    assert any('30万' in t for t in texts), texts
    assert all(t.strip() for t in texts), texts
    print('  ok 模型空返回时按原话兜底：', texts)


def t_coverage_rules():
    """规则层能判出「数字没落地」，不用每次叫模型。"""
    spec = {'constraints': [
        {'id': 'R1', 'text': '预算180万元', 'kind': 'amount'},
        {'id': 'R2', 'text': '质保三年', 'kind': 'quality'},
    ]}
    ok = NS.check_coverage(spec, '本项目预算180万元，质保三年，含税总价。')
    assert all(c['covered'] for c in ok), ok
    # 「180万元」「质保三年」都按数值核对（中文数字已归一化）
    assert [c['how'] for c in ok] == ['数值核对', '数值核对'], ok

    # 数字对不上 → 必须交给语义判，绝不能因为含「预算」「质保」就放过
    NS._json_call = lambda *a, **k: {'missed': ['R1', 'R2']}
    bad = NS.check_coverage(spec, '本项目预算200万元，质保一年。')
    assert all(not c['covered'] for c in bad), bad
    assert all(c['how'] == '语义核验' for c in bad), bad
    print('  ok 覆盖率规则层判定正确')


def t_doctype_guess():
    """不靠模型也能认出常见文种（模型没传 template 时兜底）。"""
    assert NS._guess_template('帮我写份招标文件') == ('招标文件', 'zhaobiao')
    assert NS._guess_template('写个投标文件')[1] == 'biaoshu'
    assert NS._guess_template('按上次那个采购方案改')[1] == 'fangan'
    print('  ok 文种规则兜底')


if __name__ == '__main__':
    for fn in (t_constraints_extracted, t_assumptions_not_constraints,
               t_rule_fallback, t_coverage_rules, t_doctype_guess):
        print(fn.__name__)
        fn()
    print('ALL PASS')
