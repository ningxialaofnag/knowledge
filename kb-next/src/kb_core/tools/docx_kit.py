# 由 scripts/extract_kb_core.py 从 rag-stack/tools/docx_kit.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/docx_kit.py — Word 排版内核（被 doc_write / doc_revise / 模板渲染共用）。

把「怎么排」和「写什么」分开：
  - 写什么：模型只产出「标题 + 段落 + 表格」这种结构
  - 怎么排：字体、字号、行距、页边距、目录域、页码、页眉，全部在这里统一

这样不同工具生成的文档长得一致，改版式只改这一处。

几个关键点（都是踩过的坑）：
  1. 中文字体要同时设 rFonts 的 ascii 和 eastAsia，否则 Word 里英文变宋体、中文变默认。
  2. 目录用 TOC 域，不是手写。域结果先塞一份「纯文字目录」当占位，
     Word 打开时提示更新域就会替换成带页码的真目录；不更新也能当章节清单看。
  3. 页码用 PAGE / NUMPAGES 域，封面那节单独关掉页脚，正文节重新从 1 编。
"""
from __future__ import annotations

import os
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

# --- 版式预设 -------------------------------------------------------------
# 每个预设只描述「长得什么样」，不描述内容。

PRESETS = {
    # 默认：通用方案/报告
    'default': {
        'font_body': '微软雅黑',
        'font_heading': '微软雅黑',
        'font_cover': '微软雅黑',
        'size_body': 11,
        'size_h1': 16, 'size_h2': 14, 'size_h3': 12,
        'line_spacing': 1.5,
        'indent_pt': 22,
        'margin': (2.54, 2.54, 3.18, 3.18),   # 上下左右 cm
    },
    # 公文：仿宋_GB2312 正文、黑体标题、固定 28 磅行距、首行缩进两字
    'gongwen': {
        'font_body': '仿宋_GB2312',
        'font_heading': '黑体',
        'font_cover': '方正小标宋简体',
        'size_title': 22,          # 标题 2 号小标宋
        'title_bold': False,
        'size_body': 16,          # 三号
        'size_h1': 16, 'size_h2': 16, 'size_h3': 16,
        'line_spacing': 1.0,
        'line_exact_pt': 28,
        'indent_pt': 32,          # 两字 = 16pt * 2
        'margin': (3.7, 3.5, 2.8, 2.6),        # 公文标准版心
    },
    # 标书：正文宋体小四，行距 1.5
    'bid': {
        'font_body': '宋体',
        'font_heading': '黑体',
        'font_cover': '宋体',
        'size_body': 12,
        'size_h1': 16, 'size_h2': 14, 'size_h3': 12,
        'line_spacing': 1.5,
        'indent_pt': 24,
        'margin': (2.54, 2.54, 3.0, 2.6),
    },
    # 对外介绍：客户视角短稿。标题与章节用深蓝，正文无首行缩进、行距放宽，
    # 段与段之间靠留白分隔，便于客户快速扫读。
    'promo': {
        'font_body': '微软雅黑',
        'font_heading': '微软雅黑',
        'font_cover': '微软雅黑',
        'title_color': '1F3A5F',
        'heading_color': '1F3A5F',
        'size_title': 24,
        'title_bold': True,
        'size_body': 11,
        'size_h1': 15, 'size_h2': 13, 'size_h3': 12,
        'line_spacing': 1.7,
        'indent_pt': 0,
        'margin': (2.6, 2.6, 2.8, 2.8),
    },
}


def preset(name: str | None) -> dict:
    return dict(PRESETS.get((name or 'default').lower(), PRESETS['default']))


# --- 底层 XML 小工具 -------------------------------------------------------

def set_run_font(run, name: str, size_pt: float | None = None,
                 bold: bool | None = None, color: RGBColor | None = None):
    """中英文字体一起设，避免 Word 里中英文字体不一致。"""
    if name:
        run.font.name = name
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn('w:rFonts'))
        if rfonts is None:
            rfonts = OxmlElement('w:rFonts')
            rpr.insert(0, rfonts)
        rfonts.set(qn('w:ascii'), name)
        rfonts.set(qn('w:hAnsi'), name)
        rfonts.set(qn('w:eastAsia'), name)
        rfonts.set(qn('w:cs'), name)
    if size_pt:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = (
            RGBColor.from_string(str(color).lstrip('#')) if isinstance(color, str) else color
        )


def _run_with(paragraph, oxml_el):
    run = paragraph.add_run()
    run._r.append(oxml_el)
    return run


def _fld_char(kind: str):
    el = OxmlElement('w:fldChar')
    el.set(qn('w:fldCharType'), kind)
    return el


def _instr_el(instr: str):
    el = OxmlElement('w:instrText')
    el.set(qn('xml:space'), 'preserve')
    el.text = instr
    return el


def _text_el(text: str):
    el = OxmlElement('w:t')
    el.set(qn('xml:space'), 'preserve')
    el.text = text
    return el


def add_field(paragraph, instr: str, placeholder: str = '', font=None,
              size_pt: float | None = None):
    """在段落里插入一个完整的域（begin/instr/separate/结果/end）。

    每个 fldChar 单独一个 run — 塞进同一个 run 里 LibreOffice 会丢后半段，
    Word 也会把域当成损坏的域而不更新。
    """
    _run_with(paragraph, _fld_char('begin'))
    _run_with(paragraph, _instr_el(instr))
    _run_with(paragraph, _fld_char('separate'))
    r = paragraph.add_run(placeholder or '')
    if font:
        set_run_font(r, font, size_pt)
    _run_with(paragraph, _fld_char('end'))
    return r


def _field_open(paragraph, instr: str, first_text: str = '', font=None,
                size_pt: float | None = None):
    """TOC 这种跨段落的域：先写 begin/instr/separate + 第一行结果。"""
    _run_with(paragraph, _fld_char('begin'))
    _run_with(paragraph, _instr_el(instr))
    _run_with(paragraph, _fld_char('separate'))
    if first_text:
        r = paragraph.add_run(first_text)
        if font:
            set_run_font(r, font, size_pt)
        return r
    return None


def _field_close(paragraph):
    _run_with(paragraph, _fld_char('end'))


def _mark_fields_dirty(doc):
    """让 Word 打开时提示更新域（目录/页码才会自动算出来）。"""
    try:
        settings = doc.settings.element
        for old in settings.findall(qn('w:updateFields')):
            settings.remove(old)
        upd = OxmlElement('w:updateFields')
        upd.set(qn('w:val'), 'true')
        settings.append(upd)
    except Exception:
        pass


def _set_outline_level(paragraph, level: int):
    """写 outlineLvl，让非样式段落也能进目录。"""
    pPr = paragraph._p.get_or_add_pPr()
    for old in pPr.findall(qn('w:outlineLvl')):
        pPr.remove(old)
    lvl = OxmlElement('w:outlineLvl')
    lvl.set(qn('w:val'), str(max(0, min(int(level) - 1, 8))))
    pPr.append(lvl)


def _shade_cell(cell, hex_fill: str = 'D9E2F3'):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_fill)
    tcPr.append(shd)


def _repeat_header_row(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement('w:tblHeader')
    el.set(qn('w:val'), 'true')
    trPr.append(el)


# --- 正文构建器 -----------------------------------------------------------

class DocBuilder:
    """按预设版式逐块写入文档。"""

    def __init__(self, style: str | dict | None = None):
        self.cfg = preset(style) if isinstance(style, str) or style is None else dict(style)
        self.doc = Document()
        try:                      # 文档属性里写作者/版权（导出物离开本机也留得住名字）
            from kb_core import config as _cfg
            _cfg.stamp_office_props(self.doc)
        except Exception:         # noqa: BLE001 写属性失败不许影响生成
            pass
        self._heading_texts: list[tuple[int, str]] = []
        self._body_section = None
        self._front_sections: list = []   # 目录等前置节：只有页眉、不编页码
        self._fig_no = 0                  # 图号（图 1、图 2……）
        self._setup_page(self.doc.sections[0])

    def _clear_title_pg(self, sec):
        """新节会继承封面节的 titlePg，导致本节首页不显示页眉页脚，必须清掉。"""
        try:
            sec.different_first_page_header_footer = False
        except Exception:
            pass
        try:
            sectPr = sec._sectPr
            for el in sectPr.findall(qn('w:titlePg')):
                sectPr.remove(el)
        except Exception:
            pass

    def _new_section(self):
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        self._setup_page(sec)
        self._clear_title_pg(sec)
        return sec

    # -- 页面 --------------------------------------------------------------
    def _setup_page(self, section):
        top, bottom, left, right = self.cfg['margin']
        section.top_margin = Cm(top)
        section.bottom_margin = Cm(bottom)
        section.left_margin = Cm(left)
        section.right_margin = Cm(right)
        section.header_distance = Cm(1.5)
        section.footer_distance = Cm(1.5)

    def _setup_styles(self):
        d = self.doc
        body = self.cfg['font_body']
        for name, size in (('Normal', self.cfg['size_body']),
                           ('Heading 1', self.cfg['size_h1']),
                           ('Heading 2', self.cfg['size_h2']),
                           ('Heading 3', self.cfg['size_h3'])):
            try:
                st = d.styles[name]
            except KeyError:
                continue
            st.font.name = body
            st.font.size = Pt(size)
            st.font.color.rgb = RGBColor(0, 0, 0)
            st.font.bold = name != 'Normal'
            try:
                rpr = st.element.get_or_add_rPr()
                rfonts = rpr.find(qn('w:rFonts'))
                if rfonts is None:
                    rfonts = OxmlElement('w:rFonts')
                    rpr.insert(0, rfonts)
                font = self.cfg['font_heading'] if name != 'Normal' else body
                for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
                    rfonts.set(qn(attr), font)
            except Exception:
                pass

    # -- 封面 --------------------------------------------------------------
    def cover(self, title: str, subtitle: str = '', author: str = '',
              date_text: str = '', doc_no: str = ''):
        """封面单独一节：不显示页眉页脚、不编页码。"""
        d = self.doc
        sec = d.sections[0]
        sec.different_first_page_header_footer = True
        self._setup_styles()

        for _ in range(3):
            d.add_paragraph()
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(12)
        set_run_font(p.add_run(title.strip()), self.cfg['font_cover'],
                     self.cfg['size_h1'] + 12, bold=True)

        if subtitle and subtitle.strip():
            p2 = d.add_paragraph()
            p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p2.paragraph_format.space_before = Pt(6)
            set_run_font(p2.add_run(subtitle.strip()), self.cfg['font_body'],
                         self.cfg['size_h1'] - 2)

        if doc_no and doc_no.strip():
            p3 = d.add_paragraph()
            p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p3.paragraph_format.space_before = Pt(10)
            set_run_font(p3.add_run(doc_no.strip()), self.cfg['font_body'],
                         self.cfg['size_body'] + 1)

        for _ in range(6):
            d.add_paragraph()

        if author and author.strip():
            p4 = d.add_paragraph()
            p4.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p4.paragraph_format.space_before = Pt(20)
            set_run_font(p4.add_run(author.strip()), self.cfg['font_body'],
                         self.cfg['size_body'] + 3)

        if date_text and date_text.strip():
            p5 = d.add_paragraph()
            p5.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p5.paragraph_format.space_before = Pt(8)
            set_run_font(p5.add_run(date_text.strip()), self.cfg['font_body'],
                         self.cfg['size_body'] + 1)

        # 封面之后开新节，正文从这里重新编页码
        body = self._new_section()
        self._body_section = body
        return body

    def begin_body(self):
        """没要单独封面时，正文仍是第一节。"""
        if self._body_section is None:
            self._body_section = self.doc.sections[0]
        return self._body_section

    def _apply_header_footer(self, header_text: str = '', page_numbers: bool = True):
        body_font = self.cfg['font_body']
        targets = list(self._front_sections)
        body = self._body_section or self.doc.sections[0]
        targets.append(body)

        if header_text and header_text.strip():
            for sec in targets:
                sec.header.is_linked_to_previous = False
                hp = (sec.header.paragraphs[0] if sec.header.paragraphs
                      else sec.header.add_paragraph())
                hp.text = ''
                hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                r = hp.add_run(header_text.strip())
                set_run_font(r, body_font, 9, color=RGBColor(0x66, 0x66, 0x66))
                pPr = hp._p.get_or_add_pPr()
                borders = OxmlElement('w:pBdr')
                bottom = OxmlElement('w:bottom')
                bottom.set(qn('w:val'), 'single')
                bottom.set(qn('w:sz'), '4')
                bottom.set(qn('w:space'), '1')
                bottom.set(qn('w:color'), 'BFBFBF')
                borders.append(bottom)
                pPr.append(borders)

        # 前置节（目录）页脚留空
        for sec in self._front_sections:
            sec.footer.is_linked_to_previous = False
            fp = (sec.footer.paragraphs[0] if sec.footer.paragraphs
                  else sec.footer.add_paragraph())
            fp.text = ''

        if not page_numbers:
            return

        body.footer.is_linked_to_previous = False
        fp = body.footer.paragraphs[0] if body.footer.paragraphs else body.footer.add_paragraph()
        fp.text = ''
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r1 = fp.add_run('第 ')
        set_run_font(r1, body_font, 9)
        add_field(fp, 'PAGE', '1', font=body_font, size_pt=9)
        r2 = fp.add_run(' 页 共 ')
        set_run_font(r2, body_font, 9)
        add_field(fp, 'SECTIONPAGES', '1', font=body_font, size_pt=9)
        r3 = fp.add_run(' 页')
        set_run_font(r3, body_font, 9)

        sectPr = body._sectPr
        for old_el in sectPr.findall(qn('w:pgNumType')):
            sectPr.remove(old_el)
        pg = OxmlElement('w:pgNumType')
        pg.set(qn('w:start'), '1')
        sectPr.append(pg)

    # -- 目录 --------------------------------------------------------------
    def toc(self, title: str = '目  录', levels: str = '1-3'):
        """插入 TOC 域，并预填一份纯文字目录当占位。"""
        d = self.doc
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(12)
        set_run_font(p.add_run(title), self.cfg['font_heading'],
                     self.cfg['size_h1'] + 2, bold=True)

        entries = self._heading_texts or [(1, '（正文尚无标题）')]
        first = True
        last_para = None
        for lvl, text in entries:
            para = self.doc.add_paragraph()
            pf = para.paragraph_format
            pf.space_after = Pt(3)
            pf.left_indent = Pt((lvl - 1) * 18)
            pf.line_spacing = 1.2
            if first:
                _field_open(para, f'TOC \\o "{levels}" \\h \\z \\u', text,
                            font=self.cfg['font_body'], size_pt=self.cfg['size_body'])
                first = False
            else:
                r = para.add_run(text)
                set_run_font(r, self.cfg['font_body'], self.cfg['size_body'])
            last_para = para
        if last_para is not None:
            _field_close(last_para)

        # 目录单独一节（不编页码），正文从下一页重新从 1 开始。
        # 注意：add_section 返回的是「哨兵」节（即正文节），目录内容被归到倒数第二节。
        self._body_section = self._new_section()
        if len(self.doc.sections) >= 2:
            self._front_sections.append(self.doc.sections[-2])

    # -- 内容块 ------------------------------------------------------------
    def heading(self, text: str, level: int = 1):
        level = max(1, min(int(level or 1), 4))
        t = (text or '').strip()
        if not t:
            return
        style = f'Heading {min(level, 3)}'
        try:
            p = self.doc.add_paragraph(style=style)
        except KeyError:
            p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt({1: 16, 2: 12, 3: 10}.get(level, 8))
        pf.space_after = Pt({1: 8, 2: 6, 3: 4}.get(level, 4))
        pf.keep_with_next = True
        r = p.add_run(t)
        size = {1: self.cfg['size_h1'], 2: self.cfg['size_h2'],
                3: self.cfg['size_h3']}.get(level, self.cfg['size_body'] + 1)
        # 公文一级标题顶格（黑体 3 号），不居中；其余级别左对齐。
        if self.cfg.get('font_body', '').startswith('仿宋'):
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        set_run_font(r, self.cfg['font_heading'], size, bold=True,
                     color=self.cfg.get('heading_color'))
        _set_outline_level(p, level)
        self._heading_texts.append((level, t))
        return p

    def para(self, text: str, indent: bool = True, bold_prefix: str = ''):
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_after = Pt(6)
        if self.cfg.get('line_exact_pt'):
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(self.cfg['line_exact_pt'])
        else:
            pf.line_spacing = self.cfg.get('line_spacing', 1.5)
        if indent:
            pf.first_line_indent = Pt(self.cfg.get('indent_pt', 22))
        if bold_prefix:
            rb = p.add_run(bold_prefix)
            set_run_font(rb, self.cfg['font_body'], self.cfg['size_body'], bold=True)
        r = p.add_run(text)
        set_run_font(r, self.cfg['font_body'], self.cfg['size_body'])
        return p

    def recipient(self, text: str):
        """公文主送机关：顶格、无首行缩进。"""
        t = (text or '').strip()
        if not t:
            return None
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf = p.paragraph_format
        pf.first_line_indent = Pt(0)
        pf.space_after = Pt(6)
        if self.cfg.get('line_exact_pt'):
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(self.cfg['line_exact_pt'])
        else:
            pf.line_spacing = self.cfg.get('line_spacing', 1.5)
        r = p.add_run(t)
        set_run_font(r, self.cfg['font_body'], self.cfg['size_body'])
        return p

    def bullets(self, items: list[str], ordered: bool = False):
        for i, item in enumerate(items, 1):
            t = str(item or '').strip()
            if not t:
                continue
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Pt(self.cfg.get('indent_pt', 22) + 6)
            pf.first_line_indent = Pt(-12)
            pf.space_after = Pt(3)
            if self.cfg.get('line_exact_pt'):
                pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                pf.line_spacing = Pt(self.cfg['line_exact_pt'])
            else:
                pf.line_spacing = self.cfg.get('line_spacing', 1.5)
            mark = f'{i}. ' if ordered else '· '
            rm = p.add_run(mark)
            set_run_font(rm, self.cfg['font_body'], self.cfg['size_body'])
            r = p.add_run(t)
            set_run_font(r, self.cfg['font_body'], self.cfg['size_body'])

    def table(self, columns: list, rows: list, caption: str = ''):
        cols = [str(c).strip() for c in (columns or [])]
        body = [list(r) for r in (rows or []) if r]
        if not cols and body:
            cols = [f'列{i + 1}' for i in range(len(body[0]))]
        if not cols:
            return
        if caption and caption.strip():
            cp = self.doc.add_paragraph()
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cp.paragraph_format.space_before = Pt(6)
            cp.paragraph_format.space_after = Pt(3)
            set_run_font(cp.add_run(caption.strip()), self.cfg['font_body'],
                         self.cfg['size_body'] - 0.5, bold=True)

        t = self.doc.add_table(rows=1, cols=len(cols))
        try:
            t.style = 'Table Grid'
        except KeyError:
            pass
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        hdr = t.rows[0]
        _repeat_header_row(hdr)
        for i, name in enumerate(cols):
            cell = hdr.cells[i]
            cell.text = ''
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(name)
            set_run_font(r, self.cfg['font_body'], self.cfg['size_body'] - 0.5, bold=True)
            _shade_cell(cell)
        for row in body:
            cells = t.add_row().cells
            for i in range(len(cols)):
                val = row[i] if i < len(row) else ''
                cells[i].text = ''
                p = cells[i].paragraphs[0]
                r = p.add_run('' if val is None else str(val))
                set_run_font(r, self.cfg['font_body'], self.cfg['size_body'] - 0.5)
        # 表格后留白
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def figure(self, path: str, caption: str = '', width_cm: float | None = None):
        """插图：居中、按版心宽度缩放、自动编图号。

        图片宽度默认取「版心宽」（页宽减左右边距），不写死厘米数——
        A4 与 16 开的版心不一样，写死就会冲出页面或缩成邮票。
        """
        if not path or not os.path.exists(path):
            raise ValueError(f'图片不存在：{path}')
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        if width_cm:
            w = Cm(float(width_cm))
        else:
            sec = self.doc.sections[-1]
            w = sec.page_width - sec.left_margin - sec.right_margin
        p.add_run().add_picture(path, width=w)
        if caption and caption.strip():
            self._fig_no += 1
            self.caption(f'图 {self._fig_no}　{caption.strip()}')

    def page_break(self):
        p = self.doc.add_paragraph()
        p.add_run().add_break(WD_BREAK.PAGE)

    def caption(self, text: str):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(10)
        r = p.add_run(text)
        set_run_font(r, self.cfg['font_body'], self.cfg['size_body'] - 0.5,
                     color=RGBColor(0x59, 0x59, 0x59))

    def sign_off(self, unit: str = '', date_text: str = ''):
        sign_size = self.cfg['size_body'] + (0 if self.cfg.get('line_exact_pt') else 0.5)
        if unit and unit.strip():
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.space_before = Pt(24)
            r = p.add_run(unit.strip())
            set_run_font(r, self.cfg['font_body'], sign_size)
        if date_text and date_text.strip():
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.paragraph_format.space_before = Pt(4)
            r = p.add_run(date_text.strip())
            set_run_font(r, self.cfg['font_body'], sign_size)

    # -- 收尾 --------------------------------------------------------------
    def finish(self, header_text: str = '', page_numbers: bool = True):
        if self._body_section is None:
            self._body_section = self.doc.sections[0]
        self._apply_header_footer(header_text, page_numbers)
        _mark_fields_dirty(self.doc)

    def save(self, path: str) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.doc.save(path)
        return path


# --- 文件名清洗 -----------------------------------------------------------

_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_filename(name: str, default: str = '未命名文档') -> str:
    """文件名清洗（Q-57：实现收到 tools/naming，四个写文件工具共用一份）。"""
    from kb_core.tools.naming import safe_name
    return safe_name(name, default,
                     exts=('.docx', '.doc', '.md', '.txt', '.pptx', '.xlsx', '.pdf'))


def estimate_heading_level(text: str) -> int:
    """从「一、」「1.1」「（一）」这类中文编号推断层级。"""
    t = (text or '').strip()
    if re.match(r'^第[一二三四五六七八九十百]+[章节]', t):
        return 1
    if re.match(r'^[一二三四五六七八九十]+[、.]', t):
        return 1
    if re.match(r'^\(?[一二三四五六七八九十]+\)', t):
        return 2
    if re.match(r'^（[一二三四五六七八九十]+）', t):
        return 2
    if re.match(r'^\d+\.\d+\.\d+', t):
        return 3
    if re.match(r'^\d+\.\d+', t):
        return 2
    if re.match(r'^\d+[、.]', t):
        return 1
    if re.match(r'^[（(]\d+[）)]', t):
        return 2
    return 1
