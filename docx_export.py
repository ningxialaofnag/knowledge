#!/usr/bin/env python3
"""把知识中枢的素材汇编结果导出为可编辑的 Word 文档。"""
import os
import time
import uuid

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'exports')
FONT = '微软雅黑'


def _run(p, text, size=10.5, bold=False, color=None, italic=False):
    r = p.add_run(text)
    r.font.name = FONT
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), FONT)
    if color:
        r.font.color.rgb = RGBColor(*color)
    return r


def _para(doc, text, size=10.5, bold=False, color=None, indent=True, space_after=4):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.line_spacing = 1.5
    if indent:
        pf.first_line_indent = Pt(size * 2)
    _run(p, text, size=size, bold=bold, color=color)
    return p


def _heading(doc, text, level=1):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(6)
    _run(p, text, size=15 if level == 1 else 12.5, bold=True,
         color=(0x1F, 0x3A, 0x5F))
    return p


def build_materials(data, out_dir=None):
    """data: qa_engine.materials() 的返回。返回生成的 docx 路径。"""
    doc = Document()
    try:                          # 文档属性写作者/版权
        import config as _cfg
        _cfg.stamp_office_props(doc, '素材汇编')
    except Exception:             # noqa: BLE001
        pass
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Pt(72)
    sec.left_margin = sec.right_margin = Pt(80)

    style = doc.styles['Normal']
    style.font.name = FONT
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn('w:eastAsia'), FONT)

    title = data.get('title') or data.get('topic') or '写作素材'
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _run(p, title, size=20, bold=True, color=(0x10, 0x22, 0x38))

    meta = (f"依据知识库 {len(data.get('sources') or [])} 份资料整理 · "
            f"{len(data.get('evidence') or [])} 条证据 · "
            f"生成于 {time.strftime('%Y-%m-%d %H:%M')}")
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _run(p, meta, size=9, color=(0x80, 0x8A, 0x96))

    _para(doc, '说明：文中 [n] 为知识库原文证据编号，对应文末“引用证据”附录，可直接核对。',
          size=9, color=(0x80, 0x8A, 0x96), indent=False)

    for i, s in enumerate(data.get('outline') or [], 1):
        _heading(doc, f"{i}. {s.get('section') or ''}")
        for pt in (s.get('points') or []):
            _para(doc, f"· {pt}")

    facts = data.get('facts') or []
    if facts:
        _heading(doc, '可引用事实与数据')
        for f in facts:
            _para(doc, f"· {f}")

    gaps = data.get('gaps') or []
    if gaps:
        _heading(doc, '资料缺口（建议补充）')
        for g in gaps:
            _para(doc, f"· {g}", color=(0x9A, 0x5B, 0x00))

    evidence = data.get('evidence') or []
    if evidence:
        _heading(doc, '引用证据')
        for e in evidence:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(3)
            _run(p, f"[{e['n']}] {e.get('source') or ''}", size=9, bold=True,
                 color=(0x1F, 0x3A, 0x5F))
            p2 = doc.add_paragraph()
            p2.paragraph_format.space_after = Pt(8)
            p2.paragraph_format.left_indent = Pt(12)
            _run(p2, (e.get('text') or '')[:600], size=9, color=(0x44, 0x4A, 0x52))

    srcs = data.get('sources') or []
    if srcs:
        _heading(doc, '参考文档')
        for s in srcs:
            _para(doc, f"· {s}", size=9)

    out = out_dir or OUT_DIR
    os.makedirs(out, exist_ok=True)
    safe = ''.join(c for c in title if c not in '\\/:*?"<>|')[:40] or '写作素材'
    path = os.path.join(out, f"{safe}_{uuid.uuid4().hex[:6]}.docx")
    doc.save(path)
    return path


if __name__ == '__main__':
    demo = {'title': '示例', 'topic': '示例', 'sources': ['a.docx'],
            'evidence': [{'n': 1, 'source': 'a.docx', 'text': '示例证据'}],
            'outline': [{'section': '背景', 'points': ['要点一 [1]']}],
            'facts': ['事实一 [1]'], 'gaps': ['缺 X']}
    print(build_materials(demo, '/tmp'))
