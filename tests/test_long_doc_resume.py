#!/usr/bin/env python3
"""长文档：空返回恢复 + 逐章落盘 + 断点续写 测试。

守的两条底线：
  1. 模型偶发返回空，不能整章丢——要按 finish_reason 对症重试，
     而且要知道为什么空（日志里得有 finish/usage）。
  2. 跑了一半断掉（限流、重启、用户关页面），重跑不能把写好的章再写一遍。
     用户只是想要回那三分钟。

跑法：venv/bin/python tests/test_long_doc_resume.py
"""
from __future__ import annotations

import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.workflows import long_doc as LD  # noqa: E402

CALLS: list[dict] = []
# head -> 前 N 次调用返回空（模拟限流/思维链吃满上限）
FAIL_PLAN: dict[str, int] = {}


def _head_of(user: str) -> str:
    """从提示词里认出这次在写哪一章（正文/补写/核对几种写法）。"""
    m = re.search(r'《[^》]+》的「([^」]+)」', user)
    if m:
        return m.group(1).strip()
    for line in user.splitlines():
        if '本次只写这一章：' in line:
            return line.split('本次只写这一章：', 1)[1].strip()
        if '一章现在只有' in line and '「' in line:
            return line.split('「', 1)[1].split('」', 1)[0].strip()
    return ''


def _kind_of(user: str) -> str:
    if '本次只写这一章' in user:
        return 'prose'
    if '一章现在只有' in user:
        return 'expand'
    if '还差下面几项' in user:
        return 'gap'
    if '逐条判断正文' in user:
        return 'judge'
    return 'other'


def _fake_llm(system, user, max_tokens=2000, temperature=0.4):
    head = _head_of(user)
    CALLS.append({'head': head, 'cap': max_tokens, 'temp': temperature,
                  'kind': _kind_of(user)})
    left = FAIL_PLAN.get(head, 0)
    if left:
        FAIL_PLAN[head] = left - 1
        return {'content': '', '_finish_reason': 'length',
                '_usage': {'completion_tokens': max_tokens,
                           'completion_tokens_details': {'reasoning_tokens': max_tokens}}}
    body = f'{head}的正文。' + ('这一章要写清楚责任人、时限和留痕要求。' * 30)
    return {'content': body, '_finish_reason': 'stop', '_usage': {}}


class _FakeBuilder:
    pass


def _fake_build(title, written, **kw):
    return _FakeBuilder(), len(written)


def _fake_save(builder, title, filename=''):
    p = os.path.join(tempfile.gettempdir(), 'fake_long_doc.docx')
    open(p, 'w', encoding='utf-8').close()
    return p


def _patch():
    LD._llm_msg = _fake_llm
    LD.gather_evidence = lambda *a, **k: []
    LD.gather_section_evidence = lambda *a, **k: []
    LD.DRAFT_DIR = tempfile.mkdtemp(prefix='drafts-')
    import tools.doc_write as DW
    DW.build_document = _fake_build
    DW.save_document = _fake_save
    import tools.doc_check as DC
    DC.check_document = lambda *a, **k: {'score': 90, 'issues': []}


OUTLINE = [{'heading': '第一章 总则', 'level': 1, 'brief': '范围与依据'},
           {'heading': '第二章 管理职责', 'level': 1, 'brief': '分工'},
           {'heading': '第三章 监督检查', 'level': 1, 'brief': '检查方式'}]


def _run(**kw):
    CALLS.clear()
    return LD.generate('测试主题：某公司安全管理办法', outline=OUTLINE,
                       target_words=2400, filename='t.docx', **kw)


def t_empty_recovered():
    """空返回会重试；finish_reason=length 时把 max_tokens 调大再审。"""
    _patch()
    FAIL_PLAN.clear()
    FAIL_PLAN['第二章 管理职责'] = 2
    r = _run()
    assert not r['failed'], f'不该有失败章：{r["failed"]}'
    caps = [c['cap'] for c in CALLS if c['head'] == '第二章 管理职责'
            and c['kind'] == 'prose']
    assert len(caps) >= 2, f'空返回后应重试，实际只调了 {len(caps)} 次'
    assert caps[1] > caps[0], f'length 截断应调大 max_tokens：{caps}'
    print('  ok 空返回按 finish_reason 重试，max_tokens 已上调', caps)


def t_resume_after_crash():
    """第二章崩掉后，重跑只写第二章，第一、三章复用。"""
    _patch()
    FAIL_PLAN.clear()
    FAIL_PLAN['第二章 管理职责'] = 99
    r1 = _run(fresh=True)
    assert r1['failed'], '第二章应写空并报出'
    # 再跑一次：第二章恢复正常
    FAIL_PLAN.clear()
    CALLS.clear()
    r2 = LD.generate('测试主题：某公司安全管理办法', outline=OUTLINE,
                     target_words=2400, filename='t.docx')
    assert not r2['failed'], r2['failed']
    # 第一章、第三章已落盘，只有第二章要重写
    assert r2['reused'] == 2, f'应复用 2 章，实际 {r2.get("reused")}'
    heads = [c['head'] for c in CALLS if c['kind'] == 'prose']
    assert heads == ['第二章 管理职责'], f'只该重写第二章，实际写了 {heads}'
    print('  ok 断点续写：复用', r2['reused'], '章，只重写', heads)


def t_rewrite_sections():
    """点名重写某章：只重写它，别的复用。"""
    _patch()
    FAIL_PLAN.clear()
    _run(fresh=True)
    CALLS.clear()
    r = LD.generate('测试主题：某公司安全管理办法', outline=OUTLINE,
                    target_words=2400, filename='t.docx',
                    rewrite_sections=['第三章 监督检查'])
    heads = [c['head'] for c in CALLS if c['kind'] == 'prose']
    assert heads == ['第三章 监督检查'], f'只该重写第三章，实际 {heads}'
    assert r['reused'] == 2, r['reused']
    print('  ok 点名重写：', heads, '复用', r['reused'], '章')


def t_draft_saved_atomically():
    """落盘必须是完整 JSON，且没有 .tmp 残留。"""
    _patch()
    FAIL_PLAN.clear()
    _run(fresh=True)
    files = os.listdir(LD.DRAFT_DIR)
    assert files and all(f.endswith('.json') for f in files), files
    import json
    d = json.load(open(os.path.join(LD.DRAFT_DIR, files[0]), encoding='utf-8'))
    assert len(d['sections']) == 3, d['sections']
    assert d['sections'][0]['paragraphs'], '落盘内容不能是空的'
    print('  ok 落盘完整：', files, '章节数', len(d['sections']))


if __name__ == '__main__':
    for fn in (t_empty_recovered, t_resume_after_crash,
               t_rewrite_sections, t_draft_saved_atomically):
        print(fn.__name__)
        fn()
    print('ALL PASS')
