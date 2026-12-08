#!/usr/bin/env python3
"""把本项目的 Markdown 方案文档转成排版规整的中文 DOCX（无第三方依赖，只用 python-docx）。

用法: python3 md2docx.py 输入.md 输出.docx
"""
import os
import re
import sys

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

BODY_FONT = '宋体'
HEAD_FONT = '黑体'
MONO_FONT = 'Consolas'


# ---------- 基础工具 ----------

def set_run_font(run, ascii_font=BODY_FONT, ea_font=BODY_FONT, size=None,
                 bold=None, color=None, mono=False):
    if mono:
        ascii_font, ea_font = MONO_FONT, '宋体'
    run.font.name = ascii_font
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts')
        rpr.append(rfonts)
    rfonts.set(qn('w:ascii'), ascii_font)
    rfonts.set(qn('w:hAnsi'), ascii_font)
    rfonts.set(qn('w:eastAsia'), ea_font)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor(*color)


def shade_paragraph(p, color):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), color)
    pPr.append(shd)


def shade_cell(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), color)
    tcPr.append(shd)


def cell_margins(table, top=40, bottom=40, left=80, right=80):
    tblPr = table._tbl.tblPr
    mar = OxmlElement('w:tblCellMar')
    for tag, val in (('top', top), ('left', left), ('bottom', bottom), ('right', right)):
        el = OxmlElement(f'w:{tag}')
        el.set(qn('w:w'), str(val))
        el.set(qn('w:type'), 'dxa')
        mar.append(el)
    tblPr.append(mar)


def add_field(paragraph, code, placeholder=''):
    r1 = paragraph.add_run()
    fc = OxmlElement('w:fldChar')
    fc.set(qn('w:fldCharType'), 'begin')
    r1._r.append(fc)

    r2 = paragraph.add_run()
    it = OxmlElement('w:instrText')
    it.set(qn('xml:space'), 'preserve')
    it.text = code
    r2._r.append(it)

    r3 = paragraph.add_run()
    fc2 = OxmlElement('w:fldChar')
    fc2.set(qn('w:fldCharType'), 'separate')
    r3._r.append(fc2)

    if placeholder:
        rp = paragraph.add_run(placeholder)
        set_run_font(rp, size=10.5)

    r4 = paragraph.add_run()
    fc3 = OxmlElement('w:fldChar')
    fc3.set(qn('w:fldCharType'), 'end')
    r4._r.append(fc3)


INLINE_RE = re.compile(r'(\*\*.+?\*\*|`[^`]+`)')


def add_inline(p, text, size=11, base_bold=False, color=None):
    for seg in INLINE_RE.split(text):
        if not seg:
            continue
        if seg.startswith('**') and seg.endswith('**') and len(seg) > 4:
            r = p.add_run(seg[2:-2])
            set_run_font(r, size=size, bold=True, color=color)
        elif seg.startswith('`') and seg.endswith('`') and len(seg) > 2:
            r = p.add_run(seg[1:-1])
            set_run_font(r, size=size - 1, mono=True, color=(0xB0, 0x30, 0x30))
        else:
            r = p.add_run(seg)
            set_run_font(r, size=size, bold=base_bold, color=color)


# ---------- 文档构建 ----------

def build_cover(doc, title, meta_lines):
    for _ in range(4):
        doc.add_paragraph()

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    set_run_font(r, ascii_font=HEAD_FONT, ea_font=HEAD_FONT, size=30, bold=True)

    doc.add_paragraph()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('—— 设计方案 ——')
    set_run_font(r, size=14, color=(0x60, 0x60, 0x60))

    for _ in range(6):
        doc.add_paragraph()

    for line in meta_lines:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(line)
        set_run_font(r, size=12, color=(0x40, 0x40, 0x40))

    doc.add_page_break()


def build_toc(doc):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run('目　录')
    set_run_font(r, ascii_font=HEAD_FONT, ea_font=HEAD_FONT, size=18, bold=True)
    doc.add_paragraph()

    p = doc.add_paragraph()
    add_field(p, 'TOC \\o "1-2" \\h \\z \\u',
              '（在 Word / WPS 中按 F9 或右键“更新域”生成目录）')
    doc.add_page_break()


def split_row(line):
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    if line.endswith('|'):
        line = line[:-1]
    return [c.strip() for c in line.split('|')]


def is_sep_row(line):
    s = line.strip().strip('|')
    return bool(s) and set(s.replace(' ', '')) <= set('-:|')


def build_table(doc, rows):
    header, body = rows[0], rows[1:]
    ncol = max(len(r) for r in rows)
    table = doc.add_table(rows=1, cols=ncol)
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell_margins(table)

    hdr = table.rows[0].cells
    for i in range(ncol):
        txt = header[i] if i < len(header) else ''
        hdr[i].text = ''
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_inline(p, txt, size=10, base_bold=True)
        shade_cell(hdr[i], 'E8EEF7')

    for row in body:
        cells = table.add_row().cells
        for i in range(ncol):
            txt = row[i] if i < len(row) else ''
            cells[i].text = ''
            p = cells[i].paragraphs[0]
            add_inline(p, txt, size=10)

    # 尽量让整张表落在同一页
    for row in table.rows[:-1]:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True

    # 表头跨页重复；行内不拆页
    trPr = table.rows[0]._tr.get_or_add_trPr()
    th = OxmlElement('w:tblHeader')
    th.set(qn('w:val'), 'true')
    trPr.append(th)
    for row in table.rows:
        rp = row._tr.get_or_add_trPr()
        cs = OxmlElement('w:cantSplit')
        rp.append(cs)

    # 按内容长度分配列宽（总宽 15.4cm）
    weights = []
    for i in range(ncol):
        longest = 0
        for r in rows:
            if i < len(r):
                longest = max(longest, len(r[i]))
        weights.append(max(3, min(longest, 28)))
    total = sum(weights)
    usable = 15.4
    table.autofit = False
    for i, w in enumerate(weights):
        width = Cm(max(1.6, usable * w / total))
        for row in table.rows:
            row.cells[i].width = width

    doc.add_paragraph()
    return table


def build(md_path, out_path):
    with open(md_path, encoding='utf-8') as f:
        lines = f.read().split('\n')

    title = '知识中枢系统方案'
    meta = []
    for ln in lines:
        if ln.startswith('# '):
            title = ln[2:].strip()
            break
    for ln in lines:
        m = re.match(r'\*\*(版本|日期|适用范围)\*\*\s*(.+)', ln.strip())
        if m:
            meta.append(f'{m.group(1)}：{m.group(2).strip()}')

    doc = Document()

    # 页面设置
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.5)
    sec.left_margin = sec.right_margin = Cm(2.8)

    # 正文样式
    normal = doc.styles['Normal']
    normal.font.name = BODY_FONT
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn('w:eastAsia'), BODY_FONT)
    normal.paragraph_format.line_spacing = 1.45
    normal.paragraph_format.space_after = Pt(4)

    build_cover(doc, title, meta)
    build_toc(doc)

    i = 0
    in_code = False
    code_buf = []
    first_h1_done = False
    emitted_blocks = 0

    while i < len(lines):
        line = lines[i]

        # 代码块
        if line.strip().startswith('```'):
            if in_code:
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.3)
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.space_before = Pt(4)
                p.paragraph_format.space_after = Pt(8)
                shade_paragraph(p, 'F5F5F5')
                for j, cl in enumerate(code_buf):
                    if j:
                        p.add_run().add_break()
                    r = p.add_run(cl if cl.strip() else ' ')
                    set_run_font(r, size=9, mono=True)
                code_buf = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        stripped = line.strip()

        # 空行
        if not stripped:
            i += 1
            continue

        # 分隔线
        if re.fullmatch(r'-{3,}|\*{3,}', stripped):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            pPr = p._p.get_or_add_pPr()
            pbdr = OxmlElement('w:pBdr')
            bottom = OxmlElement('w:bottom')
            bottom.set(qn('w:val'), 'single')
            bottom.set(qn('w:sz'), '6')
            bottom.set(qn('w:color'), 'BBBBBB')
            pbdr.append(bottom)
            pPr.append(pbdr)
            i += 1
            continue

        # 图片  ![说明](相对或绝对路径)
        m = re.match(r'^!\[([^\]]*)\]\(([^)]+)\)\s*$', stripped)
        if m:
            alt, src = m.group(1), m.group(2).strip()
            if not os.path.isabs(src):
                src = os.path.join(os.path.dirname(os.path.abspath(md_path)), src)
            if os.path.exists(src):
                pic = doc.add_paragraph()
                pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
                pic.paragraph_format.space_before = Pt(6)
                pic.paragraph_format.space_after = Pt(4)
                pic.add_run().add_picture(src, width=Cm(15.5))
                if alt:
                    cap = doc.add_paragraph()
                    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    cap.paragraph_format.space_after = Pt(10)
                    r = cap.add_run(alt)
                    set_run_font(r, size=9, color=(0x88, 0x88, 0x88))
                emitted_blocks += 1
            else:
                print('warn: 图片不存在', src)
            i += 1
            continue

        # 表格
        if stripped.startswith('|') and i + 1 < len(lines) and is_sep_row(lines[i + 1]):
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                if not is_sep_row(lines[i]):
                    rows.append(split_row(lines[i]))
                i += 1
            if rows:
                build_table(doc, rows)
                emitted_blocks += 1
            continue

        # 标题
        m = re.match(r'^(#{1,4})\s+(.*)$', stripped)
        if m:
            level = len(m.group(1))
            text = m.group(2).strip()
            if level == 1 and not first_h1_done:
                first_h1_done = True
                i += 1
                continue  # 封面已用
            emitted_blocks += 1
            p = doc.add_paragraph(style=f'Heading {min(level, 3)}')
            p.paragraph_format.space_before = Pt(16 if level <= 2 else 10)
            p.paragraph_format.space_after = Pt(8 if level <= 2 else 6)
            r = p.add_run(text)
            size = {1: 18, 2: 14.5, 3: 12.5, 4: 11.5}[level]
            set_run_font(r, ascii_font=HEAD_FONT, ea_font=HEAD_FONT,
                         size=size, bold=True)
            i += 1
            continue

        # 引用
        if stripped.startswith('>'):
            text = stripped.lstrip('>').strip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(1.0)
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            add_inline(p, text, size=11, base_bold=False, color=(0x44, 0x44, 0x44))
            i += 1
            continue

        # 无序列表
        m = re.match(r'^[-*]\s+(.*)$', stripped)
        if m:
            p = doc.add_paragraph(style='List Bullet')
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.4
            add_inline(p, m.group(1), size=11)
            i += 1
            continue

        # 有序列表
        m = re.match(r'^(\d+)\.\s+(.*)$', stripped)
        if m:
            p = doc.add_paragraph(style='List Number')
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.4
            add_inline(p, m.group(2), size=11)
            i += 1
            continue

        # 封面已展示的元信息行，正文不再重复
        if emitted_blocks == 0 and re.match(
                r'^\*\*(版本|日期|适用范围)\*\*', stripped):
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Pt(22)
        add_inline(p, stripped, size=11)
        emitted_blocks += 1
        i += 1

    # 页脚页码
    footer = doc.sections[0].footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run('— ')
    set_run_font(r, size=9, color=(0x88, 0x88, 0x88))
    add_field(fp, 'PAGE')
    r = fp.add_run(' —')
    set_run_font(r, size=9, color=(0x88, 0x88, 0x88))

    doc.save(out_path)
    print('saved:', out_path)


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
