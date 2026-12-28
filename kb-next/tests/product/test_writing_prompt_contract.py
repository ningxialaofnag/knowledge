"""22C quality fix: writer input and prewriting prompt contracts."""

from __future__ import annotations

from pathlib import Path

from langbot.pkg.product.writing import _brief
from langbot.pkg.product.writing_prep import PREP_AGENT_VERSION, PREP_LEGACY_PROMPT_SHA256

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
    assert '能直接写就不问' in interview
    assert '一个问题都不要问' in interview
    assert '会议地点、议题、联系人、落款' in interview
    assert '最多提问 1 轮' in interview
    assert '1~2 个问题' in interview
    assert '就按推荐' in interview
    assert 'need_brief' in interview and 'task_type' in interview
    assert '不得编造' in interview
    assert '至少完成 2 轮' not in interview
    assert 'kb_conv_search' in interview
    assert '豆包' in interview
    assert '章节名称、顺序和数量' in plan
    assert '不得要求 Markdown、表格、对比表、进度表、对应表' in plan
    assert PREP_AGENT_VERSION == '20261228-4'
    # 生产 2026-12-21 装上的默认访谈提示词（a2f3f11e…）仍需在升级时被识别为默认，
    # 这样重启后能换成本次减负版；用户手工改过的提示词不会命中。
    assert 'a2f3f11e6c7cbe7f0df673555dbe06366301b692397f062e8fecedc015463c22' in (
        PREP_LEGACY_PROMPT_SHA256['interview']
    )


def test_review_prompts_do_not_treat_identifiers_as_metric_conflicts():
    detailed = (ROOT / 'builtin' / 'prompts' / 'review_detailed.md').read_text(
        encoding='utf-8'
    )
    final = (ROOT / 'builtin' / 'prompts' / 'review_final.md').read_text(
        encoding='utf-8'
    )
    assert 'arXiv 编号' in detailed and '不是可比较的数值指标' in detailed
    assert '真实的数值前后不一致仍必须指出' in detailed
    assert 'arXiv 编号' in final and '要继续核对' in final
