from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING

from kb_core.writing import pack as P

REPO_ROOT = Path(__file__).resolve().parents[2]
TITLE = '安全环保部关于2026年冬季安全生产培训的通知'
SHORT_TITLE = '关于2026年冬季安全生产培训的通知'

NOTICE_TEXT = f'''{TITLE}

各生产单位：

【小节】通知缘由
为做好2026年冬季安全生产工作，根据年度培训计划和《2026年冬季安全生产培训安排》（安全环保部会议材料），现将有关事项通知如下：

【小节】有关事项
一、培训时间地点。2026年12月22日上午9:00，办公楼三楼会议室。

【小节】工作要求
一、各生产单位于2026年12月20日前将参训人员名单报送安全环保部。

【小节】联系方式
联系人：张工；联系电话：020-12345678。

特此通知。

安全环保部
2026年12月19日'''

SPEC = {
    'task_text': '写一份关于2026年冬季安全生产培训的通知',
    'task_type': '起草',
    'genre': '通知',
    'sections': ['通知缘由', '有关事项', '工作要求', '联系方式'],
}


def test_notice_pack_uses_gongwen_layout_and_one_formal_title(tmp_path, monkeypatch):
    monkeypatch.setattr(P, '_xlsx', lambda audit, out_dir: str(tmp_path / 'audit.xlsx'))
    record = P.pack(
        'gongwen-pack',
        SPEC,
        {'materials': [], 'libs_used': [], 'libs_disabled': [], 'conflicts': []},
        {'sections': [], 'unsupported': [], 'gate_failed': [], 'gate_warns': [],
         'missing_sections': []},
        {'rows': [], 'score': 100, 'by_lib': {}},
        {'text': NOTICE_TEXT, 'changes': [], 'skipped': []},
        out_dir=str(tmp_path / 'out'),
        run_root=str(tmp_path / 'runs'),
    )

    assert record['title'] == TITLE
    assert record['doc_style'] == 'gongwen'
    assert record['doc_recipient'] == '各生产单位：'
    assert record['doc_author'] == '安全环保部'
    assert record['doc_date'] == '2026年12月19日'
    assert record['format_audit']['pass'] is True, record['format_audit']
    assert '公文版式自动校验：通过' in Path(record['outputs']['pending_md']).read_text(
        encoding='utf-8'
    )

    doc = Document(record['outputs']['docx'])
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    assert paragraphs[0].text.strip() == TITLE
    assert sum(1 for p in paragraphs if p.text.strip() == TITLE) == 1
    assert paragraphs[1].text.strip() == '各生产单位：'
    assert paragraphs[1].paragraph_format.first_line_indent.pt == 0

    title_run = paragraphs[0].runs[0]
    assert title_run.font.name == '方正小标宋简体'
    assert title_run.font.size.pt == 22
    assert title_run.bold is False
    assert paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER

    body = next(p for p in paragraphs if p.text.startswith('为做好2026年冬季安全生产工作'))
    assert body.runs[0].font.name == '仿宋_GB2312'
    assert body.runs[0].font.size.pt == 16
    assert body.paragraph_format.line_spacing_rule == WD_LINE_SPACING.EXACTLY
    assert body.paragraph_format.line_spacing.pt == 28
    assert body.paragraph_format.first_line_indent.pt == 32

    section = doc.sections[0]
    assert round(section.top_margin.cm, 1) == 3.7
    assert round(section.bottom_margin.cm, 1) == 3.5
    assert round(section.left_margin.cm, 1) == 2.8
    assert round(section.right_margin.cm, 1) == 2.6

    assert paragraphs[-2].text.strip() == '安全环保部'
    assert paragraphs[-1].text.strip() == '2026年12月19日'
    assert paragraphs[-2].alignment == WD_ALIGN_PARAGRAPH.RIGHT
    assert paragraphs[-1].alignment == WD_ALIGN_PARAGRAPH.RIGHT


def test_format_audit_catches_the_accepted_sample_defects():
    sample = (REPO_ROOT / 'docs/evidence/step-19/user-acceptance/notice/'
              '关于2026年冬季安全生产培训的通知_定稿.docx')
    if not sample.is_file():
        # 该旧验收样例是 .gitignore 排除的 .docx，只在 NAS 开发目录存在，
        # 干净检出（含本发布树）没有它；依赖本机私有样例的检查不能冒充已回归。
        pytest.skip('缺少未入库的 step-19 验收样例 docx，跳过依赖私有样例的格式审计')
    result = P._format_audit(str(sample), TITLE)
    assert result['pass'] is False
    text = '；'.join(result['issues'])
    assert '标题不在正文首段' in text
    assert '微软雅黑' not in text  # 报的是具体字体不符，不是把默认字体名当成标题
    assert '字体/字号不符' in text


def test_doc_style_selection_keeps_work_documents_default():
    assert P._doc_style({'genre': '通知'}) == 'gongwen'
    assert P._doc_style({'genre': '方案'}) == 'default'
    assert P._reconcile_title(SHORT_TITLE, [{
        'heading': '', 'paragraphs': [TITLE, '各生产单位：']
    }], '通知')[0] == TITLE
