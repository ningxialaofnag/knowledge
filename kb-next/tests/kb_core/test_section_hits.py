from __future__ import annotations

from kb_core.writing import audit as A
from kb_core.writing import workflows as W


def test_body_words_do_not_satisfy_missing_section_heading():
    text = '本次会议对问题进行了研究，要求限期整改。'
    assert W._section_hits(text, ['存在问题']) == (0, ['存在问题'])
    assert W._section_hits(text, ['工作要求']) == (0, ['工作要求'])


def test_formal_heading_and_alias_heading_pass():
    text = '【小节】存在问题\n正文指出具体问题。\n【小节】要求\n正文提出要求。'
    assert W._section_hits(text, ['存在问题', '工作要求']) == (2, [])
    assert W._headings(text) == ['存在问题', '要求']


def test_explicit_plain_controlled_heading_passes_but_prose_does_not():
    text = '是什么\n产品用于文档管理。\n解决什么问题\n减少检索成本。'
    assert W._section_hits(text, ['是什么', '解决什么问题']) == (2, [])

    prose = '本篇介绍产品是什么，以及它能解决什么问题。'
    assert W._section_hits(prose, ['是什么', '解决什么问题']) == (0, ['是什么', '解决什么问题'])


def test_draft_gate_and_audit_both_catch_missing_section():
    text = '关于工作的通知\n本次会议对问题进行了研究，要求限期整改。'
    gate = W.draft_gate(text, {'sections': ['存在问题', '工作要求']})
    sections = next(check for check in gate['checks'] if check['id'] == 'sections')
    assert sections['ok'] is False
    assert sections['blocking'] is True
    assert gate['pass'] is False

    rows = A._check_sections(text, {'sections': ['存在问题']})
    assert len(rows) == 1
    assert '存在问题' in rows[0]['不符合点']


def test_heading_in_one_section_does_not_cover_other_section_body_terms():
    text = '【小节】工作要求\n要研究问题并限期整改。'
    assert W._section_hits(text, ['工作要求', '存在问题']) == (1, ['存在问题'])
