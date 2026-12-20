# 由 scripts/extract_kb_core.py 从 rag-stack/tools/ppt_write.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/ppt_write.py — 生成 pptx 汇报材料。

设计：
  模型只给「每页写什么」（标题 + 要点 + 可选表格），版式在这里统一：
  封面页、章节过渡页、要点页、表格页，全篇同一套配色与字号。

为什么不用模板文件：pptx 母版一换字体全乱，反而难控；用代码直接
画形状，字号、行距、留白都能算准，而且不依赖外部母版文件。
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录

# 16:9
SLIDE_W = 13.333
SLIDE_H = 7.5

FONT = '微软雅黑'
COLOR_INK = (0x1F, 0x2A, 0x37)
COLOR_MUTED = (0x6B, 0x77, 0x85)
COLOR_ACCENT = (0x1F, 0x4E, 0x79)
COLOR_LIGHT = (0xED, 0xF2, 0xF8)


def _rgb(t):
    from pptx.dml.color import RGBColor
    return RGBColor(*t)


def _pt(v):
    from pptx.util import Pt
    return Pt(v)


def _right():
    from pptx.enum.text import PP_ALIGN
    return PP_ALIGN.RIGHT


def _set_font(run, size=None, bold=None, color=None, name=FONT):
    """中英文字体一起设：python-pptx 只设 latin，中文会退回宋体。"""
    from pptx.oxml.ns import qn
    from pptx.util import Pt

    f = run.font
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if color:
        f.color.rgb = _rgb(color)
    if name:
        f.name = name
        rPr = run._r.get_or_add_rPr()
        for tag in ('a:ea', 'a:cs'):
            el = rPr.find(qn(tag))
            if el is None:
                el = rPr.makeelement(qn(tag), {})
                rPr.append(el)
            el.set('typeface', name)


def _textbox(slide, left, top, width, height, *, align=None, anchor=None):
    from pptx.util import Inches
    tb = slide.shapes.add_textbox(Inches(left), Inches(top),
                                  Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    if align is not None:
        tf.paragraphs[0].alignment = align
    if anchor is not None:
        tf.vertical_anchor = anchor
    return tb


def _rect(slide, left, top, width, height, color, line=False):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                 Inches(width), Inches(height))
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(color)
    if not line:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


class Deck:
    def __init__(self, accent=COLOR_ACCENT):
        from pptx import Presentation
        from pptx.util import Inches
        self.prs = Presentation()
        try:                      # 演示文稿属性里写作者/版权
            from kb_core import config as _cfg
            _cfg.stamp_office_props(self.prs, '演示文稿')
        except Exception:         # noqa: BLE001
            pass
        self.prs.slide_width = Inches(SLIDE_W)
        self.prs.slide_height = Inches(SLIDE_H)
        self.accent = accent
        self.blank = self.prs.slide_layouts[6]
        self.page = 0
        self.footer_text = ''

    def _new(self):
        return self.prs.slides.add_slide(self.blank)

    def _footer(self, slide, show_page=True):
        if self.footer_text:
            tb = _textbox(slide, 0.6, SLIDE_H - 0.55, 8.0, 0.35)
            r = tb.text_frame.paragraphs[0].add_run()
            r.text = self.footer_text
            _set_font(r, 10, color=COLOR_MUTED)
        if show_page:
            tb = _textbox(slide, SLIDE_W - 1.4, SLIDE_H - 0.55, 0.9, 0.35,
                          align=_right())
            r = tb.text_frame.paragraphs[0].add_run()
            r.text = str(self.page)
            _set_font(r, 10, color=COLOR_MUTED)

    def cover(self, title: str, subtitle: str = '', org: str = '', date_text: str = ''):
        slide = self._new()
        self.page += 1
        _rect(slide, 0, 0, SLIDE_W, 2.1, self.accent)
        _rect(slide, 0, 2.1, SLIDE_W, 0.06, COLOR_LIGHT)

        tb = _textbox(slide, 0.9, 2.9, SLIDE_W - 1.8, 1.6)
        p = tb.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = title
        _set_font(r, 40, bold=True, color=COLOR_INK)

        if subtitle:
            tb2 = _textbox(slide, 0.95, 4.35, SLIDE_W - 1.9, 0.9)
            r2 = tb2.text_frame.paragraphs[0].add_run()
            r2.text = subtitle
            _set_font(r2, 20, color=COLOR_ACCENT)

        if org or date_text:
            tb3 = _textbox(slide, 0.95, 5.9, SLIDE_W - 1.9, 0.9)
            p3 = tb3.text_frame.paragraphs[0]
            r3 = p3.add_run()
            r3.text = '　'.join(x for x in (org, date_text) if x)
            _set_font(r3, 14, color=COLOR_MUTED)
        return slide

    def section(self, title: str, index: int | None = None):
        slide = self._new()
        self.page += 1
        _rect(slide, 0, 0, 0.35, SLIDE_H, self.accent)
        tb = _textbox(slide, 1.4, 3.1, SLIDE_W - 2.8, 1.4)
        p = tb.text_frame.paragraphs[0]
        if index is not None:
            r0 = p.add_run()
            r0.text = f'{index:02d}  '
            _set_font(r0, 34, bold=True, color=COLOR_LIGHT)
        r = p.add_run()
        r.text = title
        _set_font(r, 34, bold=True, color=COLOR_INK)
        return slide

    def content(self, title: str, bullets: list, lead: str = ''):
        slide = self._new()
        self.page += 1
        _rect(slide, 0.55, 0.62, 0.11, 0.52, self.accent)
        tb = _textbox(slide, 0.78, 0.52, SLIDE_W - 1.6, 0.8)
        r = tb.text_frame.paragraphs[0].add_run()
        r.text = title
        _set_font(r, 26, bold=True, color=COLOR_INK)

        top = 1.55
        if lead:
            lb = _textbox(slide, 0.8, top, SLIDE_W - 1.7, 0.7)
            lr = lb.text_frame.paragraphs[0].add_run()
            lr.text = lead
            _set_font(lr, 15, color=COLOR_MUTED)
            top += 0.75

        items = [str(b).strip() for b in (bullets or []) if str(b).strip()]
        if not items:
            return slide
        body = _textbox(slide, 0.8, top, SLIDE_W - 1.7, SLIDE_H - top - 0.8)
        tf = body.text_frame
        n = len(items)
        size = 18 if n <= 5 else (16 if n <= 7 else 14)
        for i, item in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = _pt(10)
            p.line_spacing = 1.25
            marker = p.add_run()
            marker.text = '▪ '
            _set_font(marker, size, color=self.accent)
            # 「小标题：说明」这种写法加粗小标题
            m = re.match(r'^([^：:]{2,18})[：:]\s*(.+)$', item)
            if m:
                r1 = p.add_run()
                r1.text = m.group(1) + '：'
                _set_font(r1, size, bold=True, color=COLOR_INK)
                r2 = p.add_run()
                r2.text = m.group(2)
                _set_font(r2, size, color=COLOR_INK)
            else:
                r = p.add_run()
                r.text = item
                _set_font(r, size, color=COLOR_INK)
        self._footer(slide)
        return slide

    def table(self, title: str, columns: list, rows: list, note: str = ''):
        from pptx.util import Inches
        slide = self._new()
        self.page += 1
        _rect(slide, 0.55, 0.62, 0.11, 0.52, self.accent)
        tb = _textbox(slide, 0.78, 0.52, SLIDE_W - 1.6, 0.8)
        r = tb.text_frame.paragraphs[0].add_run()
        r.text = title
        _set_font(r, 26, bold=True, color=COLOR_INK)

        cols = [str(c) for c in (columns or [])]
        data = [list(r) for r in (rows or []) if r]
        if not cols or not data:
            return slide
        n_rows = min(len(data), 10) + 1
        height = min(SLIDE_H - 2.3, 0.45 * n_rows)
        shape = slide.shapes.add_table(n_rows, len(cols),
                                       Inches(0.8), Inches(1.55),
                                       Inches(SLIDE_W - 1.7), Inches(height))
        tbl = shape.table
        for j, name in enumerate(cols):
            cell = tbl.cell(0, j)
            cell.text = ''
            pr = cell.text_frame.paragraphs[0]
            rr = pr.add_run()
            rr.text = name
            _set_font(rr, 13, bold=True)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb(self.accent)
            rr.font.color.rgb = _rgb((0xFF, 0xFF, 0xFF))
        for i, row in enumerate(data[:10], 1):
            for j in range(len(cols)):
                cell = tbl.cell(i, j)
                cell.text = ''
                pr = cell.text_frame.paragraphs[0]
                val = row[j] if j < len(row) else ''
                rr = pr.add_run()
                rr.text = '' if val is None else str(val)
                _set_font(rr, 12)
                cell.fill.solid()
                cell.fill.fore_color.rgb = _rgb((0xFA, 0xFB, 0xFD) if i % 2 else (0xFF, 0xFF, 0xFF))
        if note:
            nb = _textbox(slide, 0.8, SLIDE_H - 1.1, SLIDE_W - 1.7, 0.5)
            nr = nb.text_frame.paragraphs[0].add_run()
            nr.text = note
            _set_font(nr, 11, color=COLOR_MUTED)
        self._footer(slide)
        return slide

    def save(self, path: str) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.prs.save(path)
        return path


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe(name: str) -> str:
    """文件名清洗（Q-57：与 docx/xlsx/pdf 共用 tools/naming 一份）。"""
    from kb_core.tools.naming import safe_name
    return safe_name(name, '未命名演示', exts=('.pptx',))


@tool(
    name='ppt_write',
    description=(
        '生成可编辑的 PPT（pptx）。参数 slides 是每页内容数组：\n'
        '  {title:"页标题", bullets:["要点1","要点2"], lead:"一句话导语（可省）"}\n'
        '  {title:"表格页", table:{columns:[...], rows:[[...]], note:"表注"}}\n'
        '  {title:"章节标题", section:true}  → 生成章节过渡页\n'
        '要点写「小标题：说明」的形式效果最好。'
        '做汇报材料、方案宣贯、工作总结 PPT 时用它。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'title': {'type': 'string', 'description': 'PPT 主标题'},
            'slides': {
                'type': 'array',
                'description': '幻灯片数组，不含封面',
                'items': {
                    'type': 'object',
                    'properties': {
                        'title': {'type': 'string', 'description': '页标题'},
                        'bullets': {'type': 'array', 'items': {'type': 'string'},
                                    'description': '要点'},
                        'lead': {'type': 'string', 'description': '导语，可省略'},
                        'section': {'type': 'boolean', 'description': 'true=章节过渡页'},
                        'table': {
                            'type': 'object',
                            'properties': {
                                'columns': {'type': 'array', 'items': {'type': 'string'}},
                                'rows': {'type': 'array',
                                         'items': {'type': 'array', 'items': {'type': 'string'}}},
                                'note': {'type': 'string'},
                            },
                        },
                    },
                    'required': ['title'],
                },
            },
            'subtitle': {'type': 'string', 'description': '副标题', 'default': ''},
            'org': {'type': 'string', 'description': '汇报单位', 'default': ''},
            'date_text': {'type': 'string', 'description': '汇报日期', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名', 'default': ''},
        },
        'required': ['title', 'slides'],
    },
    permission=PERM_WRITE,
)
def ppt_write(title: str, slides: list, subtitle: str = '', org: str = '',
              date_text: str = '', filename: str = '') -> str:
    if not title or not str(title).strip():
        raise ToolError('缺少 PPT 标题')
    if not isinstance(slides, list) or not slides:
        raise ToolError('slides 不能为空，至少给一页')

    deck = Deck()
    deck.footer_text = str(title).strip()[:40]
    deck.cover(str(title).strip(), subtitle, org, date_text)

    made = 0
    for i, s in enumerate(slides, 1):
        if not isinstance(s, dict):
            continue
        head = str(s.get('title') or '').strip()
        if not head:
            continue
        if s.get('section'):
            deck.section(head)
            made += 1
        elif isinstance(s.get('table'), dict) and s['table'].get('columns'):
            deck.table(head, s['table'].get('columns') or [],
                       s['table'].get('rows') or [],
                       note=str(s['table'].get('note') or ''))
            made += 1
        else:
            deck.content(head, s.get('bullets') or [],
                         lead=str(s.get('lead') or ''))
            made += 1

    if made == 0:
        raise ToolError('所有页都缺少 title，没有内容可生成')

    os.makedirs(EXPORT_DIR, exist_ok=True)
    out = os.path.join(EXPORT_DIR, f'{_safe(filename or title)}_'
                                   f'{time.strftime("%Y%m%d_%H%M%S")}.pptx')
    deck.save(out)
    return (f'已生成 PPT：{out}\n'
            f'共 {made + 1} 页（含封面）｜大小 {os.path.getsize(out) / 1024:.0f} KB')
