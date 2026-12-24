"""对外介绍版式：客户视角短稿的 Word 排版参数与内容骨架。"""

from __future__ import annotations

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor

import kb_core.profile as kb_profile
from kb_core.tools import doc_write as doc_write_module
from kb_core.writing.draft import _parse_sections


def _promo_sections():
    return [
        {
            'heading': '是什么',
            'paragraphs': ['知识中枢企业版是一套让企业知识可查、权限可控、接入不阻塞的内部知识中枢。'],
        },
        {
            'heading': '解决什么问题',
            'paragraphs': ['企业知识散落在个人电脑和聊天记录里，找得慢、传得乱、权限不清。'],
        },
        {
            'heading': '能带来什么',
            'paragraphs': ['员工更快找到可信答案，管理者看得清知识资产，接入不打断现有系统。'],
        },
        {
            'heading': '怎么做到',
            'paragraphs': ['从空库起步，按企业现状分级接入目录与 OA，知识权限跟随组织关系。'],
        },
        {
            'heading': '怎么开始',
            'paragraphs': ['先整理一份目录清单，再约定试点部门与接入范围，两周内可看到第一版效果。'],
        },
    ]


def test_promo_docx_style_is_clean_and_keeps_customer_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(doc_write_module, 'EXPORT_DIR', str(tmp_path))
    monkeypatch.setattr(
        kb_profile,
        'defaults',
        lambda **kwargs: {'author': '', 'date_text': '', 'doc_no': ''},
    )
    output = doc_write_module.doc_write(
        title='知识中枢企业版：让企业知识可查、可控、可用',
        sections=_promo_sections(),
        style='promo',
        toc=False,
        cover=False,
        filename='对外介绍样例.docx',
    )
    assert '已生成 Word 文档' in output
    path = next(tmp_path.glob('*.docx'))
    doc = Document(str(path))
    texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    assert texts[0] == '知识中枢企业版：让企业知识可查、可控、可用'
    for heading in ('是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始'):
        assert heading in texts
    joined = '\n'.join(texts)
    for forbidden in ('工作概况', '存在问题', '下一年度打算'):
        assert forbidden not in joined

    section = doc.sections[0]
    assert abs(section.top_margin.cm - 2.6) < 0.02
    assert abs(section.left_margin.cm - 2.8) < 0.02

    title = next(p for p in doc.paragraphs if p.text.strip() == texts[0])
    assert title.alignment == WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.runs[0]
    assert title_run.font.name == '微软雅黑'
    assert title_run.font.size is not None and abs(title_run.font.size.pt - 24) < 0.1
    assert title_run.bold is True
    assert title_run.font.color.rgb == RGBColor(0x1F, 0x3A, 0x5F)

    heading = next(p for p in doc.paragraphs if p.text.strip() == '是什么')
    heading_run = heading.runs[0]
    assert heading.style.name.startswith('Heading')
    assert heading_run.font.name == '微软雅黑'
    assert heading_run.font.size is not None and abs(heading_run.font.size.pt - 15) < 0.1
    assert heading_run.bold is True
    assert heading_run.font.color.rgb == RGBColor(0x1F, 0x3A, 0x5F)

    body = next(p for p in doc.paragraphs if p.text.startswith('知识中枢企业版是一套'))
    body_format = body.paragraph_format
    assert body_format.first_line_indent is None or abs(body_format.first_line_indent.pt) < 0.1
    assert abs(float(body_format.line_spacing) - 1.7) < 0.05
    body_run = body.runs[0]
    assert body_run.font.name == '微软雅黑'
    assert body_run.font.size is not None and abs(body_run.font.size.pt - 11) < 0.1


def test_plain_section_heading_lines_are_parsed_with_expected_names():
    text = (
        '知识中枢企业版介绍\n\n'
        '是什么\n\n'
        '这是产品定位。\n\n'
        '解决什么问题\n\n'
        '这是客户问题。\n'
    )
    sections = _parse_sections(text, ['是什么', '解决什么问题'])
    assert [item['heading'] for item in sections] == ['', '是什么', '解决什么问题']
    assert sections[0]['paragraphs'] == ['知识中枢企业版介绍']
    assert sections[1]['paragraphs'] == ['这是产品定位。']
    assert sections[2]['paragraphs'] == ['这是客户问题。']
    # 不传允许章节名时保持旧行为，不凭猜测把正文短句当标题。
    assert [item['heading'] for item in _parse_sections(text)] == ['']
