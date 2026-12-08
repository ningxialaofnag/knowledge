#!/usr/bin/env python3
"""tests/test_workflows.py — 按文种的三阶段工作流 + 可配置流程。

用户口径（2026-12-06 夜）：「工作流是来限制他写乱写、写不好的问题的。
默认工作流：第一步写草稿，第二步审核修改润色，第三步最终审核修改完善、校核、审计，
至少这三步；不同的文章有不同的工作流。最好做成可配置的——写文章什么流程、
问问题什么流程、写标准什么流程都能规定。」

这一组钉住五件事：
  1. 文种 → 流程：纪要/通知/请示/方案…各挑各的预设，关键词兜底，未知走通用
  2. 起草门禁：章节/占位符/篇幅/必含要素是硬门禁，无依据句比例只是提醒
  3. 审稿门禁：高风险未闭环就不过；改稿留占位符不过
  4. 终审门禁：任一项 fail 就不过（这正是「打回重改」的触发条件）
  5. 配置：保存/删除/恢复默认、开关阶段、阈值改动、问答流程参数

跑法：./venv/bin/python tests/test_workflows.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

import workflow_config as WCF      # noqa: E402
from writing_v2 import workflows as W   # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def main():
    tmp = tempfile.mkdtemp(prefix='wf_')
    WCF.CONF = os.path.join(tmp, 'agent_workflows.json')

    print('\n[1] 文种 → 流程')
    cases = [('会议纪要', '写一份纪要', 'minutes'), ('通知', '发个通知', 'notice'),
             ('请示', '写个请示', 'request'), ('报告', '写报告', 'report'),
             ('技术方案', '做个方案', 'plan'), ('总结', '写总结', 'summary'),
             ('审查意见', '出审查意见', 'review'), ('其他', '随便写点', 'default'),
             ('其他', '写一份企业标准草案', 'standard')]
    for genre, task, expect in cases:
        p = W.pick({'genre': genre, 'sections': [], 'task_type': '起草'}, task)
        check('「%s」走 %s 流程' % (genre, expect), p['id'] == expect, p['id'])
    p = W.pick({'genre': '其他', 'sections': [], 'task_type': '修改'}, '把这份稿子润色一下')
    check('改稿类走 polish', p['id'] == 'polish', p['id'])
    p = W.pick({'genre': '其他', 'sections': ['某章'], 'task_type': '起草'}, '整理一下材料')
    check('未知文种走通用且沿用 spec 骨架',
          p['id'] == 'default' and p['sections'] == ['某章'], (p['id'], p['sections']))

    print('\n[2] 起草门禁')
    minutes = W.PRESETS['minutes']
    good = ('【小节】会议基本情况\n2026年12月5日召开一期储能并网专题会，工程部、设备部参加。\n\n'
            '【小节】议定事项\n一、2027年6月30日前并网，总投资1.2亿元。\n\n'
            '【小节】责任分工与时限\n工程部负责并网手续，2027年5月31日前完成；'
            '运维中心负责调试，2027年6月20日前完成。') + '各责任部门按节点推进，超期书面说明。' * 12
    g = W.draft_gate(good, dict(minutes), 0)
    check('好稿通过门禁', g['pass'], g['reasons'])
    bad = '【小节】会议基本情况\n会议研究了相关事项。'
    g2 = W.draft_gate(bad, dict(minutes), 0)
    check('缺章节 + 太短 → 不过', not g2['pass'], g2['reasons'])
    check('缺章节原因写清楚', any('章节' in r for r in g2['reasons']), g2['reasons'])
    ph = W.draft_gate(good.replace('2027年5月31日前完成', '具体条款待补充核实'),
                      dict(minutes), 0)
    check('含占位符 → 不过', not ph['pass'], ph['reasons'])
    alias = good.replace('责任分工与时限', '会议要求')
    g3 = W.draft_gate(alias, dict(minutes), 0)
    check('「责任分工与时限」写成「会议要求」也算命中', g3['pass'], g3['reasons'])
    nomust = W.draft_gate(good.replace('负责', '参与').replace('日前', '')
                          .replace('责任部门', '各单位'), dict(minutes), 0)
    check('缺责任主体/时限 → 不过', not nomust['pass'], nomust['reasons'])
    draft_ratio = W.draft_gate(good, dict(minutes, max_marked_ratio=0.0), 5)
    check('无依据句超过配置上限只是提醒，不拦稿',
          draft_ratio['pass'] and draft_ratio['warns'], draft_ratio)

    print('\n[3] 审稿门禁')
    r1 = W.review_gate([{'loc': '第一条', 'problem': '缺时限', 'severity': 'high',
                         'status': 'open'}], [], '正文')
    check('高风险未闭环 → 不过', not r1['pass'], r1['reasons'])
    r2 = W.review_gate([{'loc': '第一条', 'problem': '缺时限', 'severity': 'high',
                         'status': 'fixed'}], [{'before': 'a', 'after': 'b'}], '正文')
    check('高风险已闭环 → 通过', r2['pass'], r2['reasons'])
    r3 = W.review_gate([], [], '【小节】x\n具体条款待补充核实')
    check('改稿留下占位符 → 不过', not r3['pass'], r3['reasons'])

    print('\n[4] 终审门禁')
    f1 = W.final_gate([{'name': '要素', 'verdict': 'pass'},
                       {'name': '可执行性', 'verdict': 'fail', 'note': '无责任人'}])
    check('任一项不合规 → 不过', not f1['pass'], f1['reasons'])
    check('不合规项被点名', '可执行性' in (f1['fails'] or []), f1)
    f2 = W.final_gate([{'name': '要素', 'verdict': 'pass'},
                       {'name': '数据', 'verdict': 'warn', 'note': '一处待确认'}])
    check('只有 warn → 通过（待确认交人工）', f2['pass'], f2['reasons'])
    check('一项都没判 → 不过', not W.final_gate([])['pass'])

    print('\n[5] 可配置流程')
    d = WCF.public()
    check('默认流程里有问答 + 各文种', len(d['flows']) >= 8, len(d['flows']))
    check('问答流程唯一且带 6 阶段',
          len([f for f in d['flows'] if f['kind'] == 'ask']) == 1
          and len([f for f in d['flows'] if f['kind'] == 'ask'][0]['stages']) == 6)
    flow = json.loads(json.dumps([f for f in d['flows'] if f['id'] == 'write:minutes'][0]))
    flow['min_chars'] = 900
    for st in flow['stages']:
        if st['key'] == 'review':
            st['enabled'] = False
    WCF.save_flow(flow)
    saved = WCF.get('write:minutes')
    check('保存后阈值生效', saved['min_chars'] == 900, saved['min_chars'])
    check('保存后阶段开关生效', saved['stages'][1]['enabled'] is False, saved['stages'])
    picked = WCF.flow_for_write({'genre': '会议纪要', 'sections': []}, '写纪要')
    check('运行时按配置挑到同一条', picked['id'] == 'write:minutes', picked.get('id'))
    preset = W.preset_from_flow(picked, {'genre': '会议纪要', 'sections': ['a']})
    check('配置转运行时预设（阈值/开关）',
          preset['min_chars'] == 900 and preset['stages_enabled']['review'] is False, preset)
    try:
        WCF.delete_flow('ask:default')
        ok_guard = False
    except ValueError:
        ok_guard = True
    check('问答流程不许删', ok_guard)
    WCF.reset('write:minutes')
    check('单条恢复默认', WCF.get('write:minutes')['min_chars'] == 420)
    WCF.reset()
    check('全部恢复默认', WCF.get('write:minutes')['min_chars'] == 420
          and len(WCF.all_flows()) >= 8, len(WCF.all_flows()))
    ask = WCF.get('ask:default')
    ask['opts'] = {'rewrite': False, 'rerank': False, 'max_evidence': 3, 'min_evidence': 2}
    WCF.save_flow(ask)
    o = WCF.ask_opts()
    check('问答流程参数生效', o['rewrite'] is False and o['max_evidence'] == 3, o)
    bad = json.loads(json.dumps(ask))
    bad['id'] = 'write:broken'
    bad['stages'] = []
    try:
        WCF.save_flow(bad)
        rejected = False
    except ValueError:
        rejected = True
    check('没有阶段的流程被拒绝', rejected)
    shutil.rmtree(tmp, ignore_errors=True)

    print('\n%s' % ('全部通过' if not FAILS else '失败 %d 项: %s' % (len(FAILS), FAILS)))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
