# 由 scripts/extract_kb_core.py 从 rag-stack/tools/pdf_write.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/pdf_write.py — 生成 PDF 报告。

两条路：
  1. 有 chromium 时走 HTML → 打印 PDF。CSS 能排表格、分页，中文字体是
     系统 Noto CJK，嵌入后在任何设备上都正常。
  2. 没 chromium 时退回 reportlab + CID 中文字体（不嵌入，依赖阅读器字体）。
     质量差一档，但保证在任何机器上都能出文件。

页码统一用 PyMuPDF 事后盖章，因为 Chromium 的 --print-to-pdf 不支持 CSS 页码。
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
import time

from kb_core import config
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录

CHROMIUM_CANDIDATES = [
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
]


def _find_chromium() -> str | None:
    for p in CHROMIUM_CANDIDATES:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return shutil.which('chromium') or shutil.which('chromium-browser')


_CSS = """
@page { size: A4; margin: 22mm 20mm 20mm 20mm; }
* { box-sizing: border-box; }
body { font-family: "Noto Serif CJK SC","Noto Sans CJK SC","Source Han Serif SC",
       "Microsoft YaHei", serif; font-size: 11.5pt; line-height: 1.75;
       color: #1f2a37; margin: 0; }
h1.title { font-size: 22pt; text-align: center; margin: 4mm 0 2mm;
           font-family: "Noto Sans CJK SC","Microsoft YaHei",sans-serif; }
p.subtitle { text-align: center; color: #444; font-size: 12pt; margin: 0 0 10mm; }
h2 { font-size: 15pt; margin: 8mm 0 3mm; padding-left: 3mm;
     border-left: 3.5pt solid #1f4e79; font-family: "Noto Sans CJK SC",
     "Microsoft YaHei",sans-serif; page-break-after: avoid; }
h3 { font-size: 12.5pt; margin: 6mm 0 2mm; color: #1f4e79;
     font-family: "Noto Sans CJK SC","Microsoft YaHei",sans-serif;
     page-break-after: avoid; }
p { margin: 0 0 3.5mm; text-indent: 2em; text-align: justify; }
ul { margin: 0 0 4mm 0; padding-left: 6mm; }
li { margin-bottom: 1.6mm; }
table { width: 100%; border-collapse: collapse; margin: 3mm 0 6mm;
        font-size: 10pt; page-break-inside: auto; }
th { background: #1f4e79; color: #fff; font-weight: 600; padding: 2.4mm 2mm;
     border: 0.4pt solid #1f4e79; text-align: center;
     font-family: "Noto Sans CJK SC","Microsoft YaHei",sans-serif; }
td { padding: 2mm; border: 0.4pt solid #c7d2e0; vertical-align: top; }
tr:nth-child(even) td { background: #f5f8fc; }
thead { display: table-header-group; }
.caption { text-align: center; font-size: 9.5pt; color: #555;
           margin: -3mm 0 5mm; text-indent: 0; }
.sign { text-align: right; margin-top: 16mm; text-indent: 0; }
"""


def _esc(v) -> str:
    return html.escape('' if v is None else str(v))


def build_html(title: str, sections: list, *, subtitle: str = '',
               author: str = '', date_text: str = '') -> str:
    parts = ['<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">',
             f'<style>{_CSS}</style></head><body>']
    parts.append(f'<h1 class="title">{_esc(title)}</h1>')
    if subtitle:
        parts.append(f'<p class="subtitle">{_esc(subtitle)}</p>')

    for sec in sections:
        if not isinstance(sec, dict):
            continue
        head = str(sec.get('heading') or '').strip()
        level = int(sec.get('level') or 1)
        if head:
            tag = 'h2' if level <= 1 else 'h3'
            parts.append(f'<{tag}>{_esc(head)}</{tag}>')
        for para in (sec.get('paragraphs') or []):
            t = str(para or '').strip()
            if t:
                parts.append(f'<p>{_esc(t)}</p>')
        bullets = [str(b).strip() for b in (sec.get('bullets') or []) if str(b).strip()]
        if bullets:
            parts.append('<ul>' + ''.join(f'<li>{_esc(b)}</li>' for b in bullets) + '</ul>')
        tbl = sec.get('table')
        if isinstance(tbl, dict) and tbl.get('columns'):
            cols = tbl.get('columns') or []
            parts.append('<table><thead><tr>' +
                         ''.join(f'<th>{_esc(c)}</th>' for c in cols) +
                         '</tr></thead><tbody>')
            for row in (tbl.get('rows') or []):
                cells = [row[i] if i < len(row) else '' for i in range(len(cols))]
                parts.append('<tr>' + ''.join(f'<td>{_esc(c)}</td>' for c in cells) + '</tr>')
            parts.append('</tbody></table>')
            if tbl.get('caption'):
                parts.append(f'<p class="caption">{_esc(tbl["caption"])}</p>')

    if author or date_text:
        parts.append('<div class="sign">')
        if author:
            parts.append(f'<p>{_esc(author)}</p>')
        if date_text:
            parts.append(f'<p>{_esc(date_text)}</p>')
        parts.append('</div>')
    parts.append('</body></html>')
    return '\n'.join(parts)


def _render_chromium(html_text: str, out_path: str, chromium: str) -> tuple[bool, str]:
    tmpdir = tempfile.mkdtemp(prefix='pdfgen_')
    html_path = os.path.join(tmpdir, 'doc.html')
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html_text)
    cmd = [chromium, '--headless', '--no-sandbox', '--disable-gpu',
           '--disable-dev-shm-usage', '--no-pdf-header-footer',
           '--virtual-time-budget=8000',
           f'--print-to-pdf={out_path}', f'file://{html_path}']
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return False, 'chromium 打印超时'
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    if not os.path.isfile(out_path) or os.path.getsize(out_path) < 1000:
        err = (proc.stderr or b'').decode('utf-8', 'replace')[-300:]
        return False, f'chromium 打印失败：{err}'
    _fix_text_layer(out_path)
    return True, ''


def _fix_text_layer(path: str) -> None:
    """修 Chromium 打印出来的中文文本层（详见 tools/pdf_textfix.py）。

    不改绘制、不改页数，只把 ToUnicode CMap 里的部首码位换成真正的汉字。
    修不了也不能影响出文件，所以异常一律吞掉。
    """
    try:
        try:
            import pdf_textfix as _tf  # manual_pdf.py 直接 import 的场景
        except ImportError:
            from kb_core.tools import pdf_textfix as _tf  # 作为 tools.pdf_write 导入的场景
        _tf.fix_text_layer(path)
    except Exception:
        pass


def _render_reportlab(html_text: str, out_path: str) -> tuple[bool, str]:
    """兜底方案：reportlab + CID 中文字体。只支持标题/段落/列表，表格简化。"""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    doc = SimpleDocTemplate(out_path, pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=22 * mm, bottomMargin=20 * mm)
    h1 = ParagraphStyle('h1', fontName='STSong-Light', fontSize=20, leading=30,
                        alignment=1, spaceAfter=10)
    h2 = ParagraphStyle('h2', fontName='STSong-Light', fontSize=14, leading=22,
                        spaceBefore=12, spaceAfter=6)
    body = ParagraphStyle('body', fontName='STSong-Light', fontSize=11, leading=20,
                          firstLineIndent=22, spaceAfter=6)
    story = []
    for line in html_text.split('\n'):
        s = line.strip()
        if not s:
            continue
        if s.startswith('<h1'):
            story.append(Paragraph(re.sub(r'<[^>]+>', '', s), h1))
        elif s.startswith('<h2') or s.startswith('<h3'):
            story.append(Paragraph(re.sub(r'<[^>]+>', '', s), h2))
        elif s.startswith('<p'):
            txt = re.sub(r'<[^>]+>', '', s)
            if txt.strip():
                story.append(Paragraph(html.escape(txt), body))
        elif s.startswith('<li'):
            txt = re.sub(r'<[^>]+>', '', s)
            story.append(ListFlowable([ListItem(Paragraph(html.escape(txt), body))],
                                      bulletType='bullet'))
        elif s.startswith('<tr'):
            cells = [re.sub(r'<[^>]+>', '', c) for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', s)]
            if cells:
                story.append(Paragraph(html.escape('　|　'.join(cells)), body))
        else:
            story.append(Spacer(1, 3))
    doc.build(story)
    return (True, '') if os.path.getsize(out_path) > 500 else (False, 'reportlab 输出为空')


def _stamp_page_numbers(path: str):
    """给每页底部盖「第 X 页 共 Y 页」。"""
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz  # type: ignore
        except ImportError:
            return
    try:
        doc = fitz.open(path)
    except Exception:
        return
    total = doc.page_count
    for i, page in enumerate(doc, 1):
        text = f'第 {i} 页 共 {total} 页'
        w = page.rect.width
        h = page.rect.height
        page.insert_text((w / 2 - len(text) * 3.2, h - 28),
                         text, fontname='china-s', fontsize=8.5,
                         color=(0.45, 0.45, 0.45))
    tmp = path + '.tmp'
    doc.save(tmp)
    doc.close()
    os.replace(tmp, path)


_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe(name: str) -> str:
    """文件名清洗（Q-57：与 docx/xlsx/pptx 共用 tools/naming 一份）。"""
    from kb_core.tools.naming import safe_name
    return safe_name(name, '未命名文档', exts=('.pdf',))


@tool(
    name='pdf_write',
    description=(
        '生成 PDF 报告文件。参数结构和 doc_write 一样（sections 数组），'
        '排版自动处理：标题、章节、正文、项目符号、表格、落款、页码。'
        '适合需要「发出去不会被改」的正式材料、对外报送件、打印件。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'title': {'type': 'string', 'description': '文档标题'},
            'sections': {
                'type': 'array',
                'description': '章节列表',
                'items': {
                    'type': 'object',
                    'properties': {
                        'heading': {'type': 'string'},
                        'level': {'type': 'integer'},
                        'paragraphs': {'type': 'array', 'items': {'type': 'string'}},
                        'bullets': {'type': 'array', 'items': {'type': 'string'}},
                        'table': {
                            'type': 'object',
                            'properties': {
                                'columns': {'type': 'array', 'items': {'type': 'string'}},
                                'rows': {'type': 'array',
                                         'items': {'type': 'array', 'items': {'type': 'string'}}},
                                'caption': {'type': 'string'},
                            },
                        },
                    },
                    'required': ['heading'],
                },
            },
            'subtitle': {'type': 'string', 'description': '副标题', 'default': ''},
            'author': {'type': 'string', 'description': '落款单位', 'default': ''},
            'date_text': {'type': 'string', 'description': '日期', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名', 'default': ''},
        },
        'required': ['title', 'sections'],
    },
    permission=PERM_WRITE,
    timeout=180,
)
def pdf_write(title: str, sections: list, subtitle: str = '', author: str = '',
              date_text: str = '', filename: str = '') -> str:
    if not title or not str(title).strip():
        raise ToolError('缺少文档标题')
    if not isinstance(sections, list) or not sections:
        raise ToolError('sections 不能为空')

    os.makedirs(EXPORT_DIR, exist_ok=True)
    out = os.path.join(EXPORT_DIR, f'{_safe(filename or title)}_'
                                   f'{time.strftime("%Y%m%d_%H%M%S")}.pdf')
    html_text = build_html(str(title).strip(), sections, subtitle=subtitle,
                           author=author, date_text=date_text)

    chromium = _find_chromium()
    engine, warn = '', ''
    if chromium:
        ok, warn = _render_chromium(html_text, out, chromium)
        engine = 'chromium'
    else:
        ok = False
        warn = '未找到 chromium'

    if not ok:
        ok, warn2 = _render_reportlab(html_text, out)
        engine = 'reportlab'
        if not ok:
            raise ToolError(f'PDF 生成失败：{warn} / {warn2}')

    _stamp_page_numbers(out)
    size_kb = os.path.getsize(out) / 1024
    note = '' if engine == 'chromium' else '（兜底排版，字体未嵌入）'
    return (f'已生成 PDF：{out}\n'
            f'大小 {size_kb:.0f} KB{note}')
