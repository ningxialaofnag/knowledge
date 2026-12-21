"""22C quality fix: writer input and prewriting prompt contracts."""

from __future__ import annotations

from pathlib import Path

from langbot.pkg.product.writing import _brief
from langbot.pkg.product.writing_prep import PREP_AGENT_VERSION

ROOT = Path(__file__).resolve().parents[2]


def test_writer_brief_drops_open_questions_risks_and_evidence_requests():
    out = _brief(
        {'task_text': '写一份通知'},
        {'id': 'plan', 'name': '方案', 'sections': ['现状与问题', '总体思路', '技术路线', '实施步骤', '保障措施']},
        [],
        prep={
            'brief': {
                'task': '写一份通知',
                'must_include': ['培训时间'],
                'open_questions': ['假期起止'],
                'evidence_queries': ['安全生产法原文'],
            },
            'plan': {
                'title': '培训通知',
                'sections': [{'title': '现状与问题', 'goal': '说明原因'}],
                'must_include': ['培训时间'],
                'must_avoid': ['编造标准号'],
                'risks': ['技术路线替代'],
                'evidence_needs': ['安全生产法'],
                'open_questions': ['部门设置'],
            },
            'evidence': {'items': [], 'gaps': []},
        },
    )
    for omitted in ('open_questions', 'evidence_queries', 'evidence_needs', '假期起止', '部门设置', '技术路线替代'):
        assert omitted not in out
    assert '培训时间' in out
    assert '技术路线' in out


def test_prewriting_prompts_forbid_unconfirmed_or_unsupported_requirements():
    interview = (ROOT / 'builtin' / 'prompts' / 'writing_interview.md').read_text(encoding='utf-8')
    plan = (ROOT / 'builtin' / 'prompts' / 'writing_plan.md').read_text(encoding='utf-8')
    assert '不得删、合并、改名' in interview
    assert 'Markdown、表格、对比表、进度表、对应表' in interview
    assert '不写给写手的编写口径' in interview
    assert '章节名称、顺序和数量' in plan
    assert '不得要求 Markdown、表格、对比表、进度表、对应表' in plan
    assert PREP_AGENT_VERSION == '20261221-3'
