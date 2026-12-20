# ruff: noqa: E501, E702, F841, I001
#!/usr/bin/env python3
"""doc_preview.py — 把交付物（Word / Excel / Markdown）变成手机上能直接读的一页 HTML。

用户原话（2026-12-08）：
    「他应该在对话框里把原文打出来……如果放在一个文件里边，那么这个文件要能打开啊，
      就是怎么打开，这是个问题。因为现在是远程嘛，不在同一个IP段打开这个文件是有困难的。」

问题不在网络，在**交付形态**：docx 存在 NAS 上，手机微信内置浏览器点下载多半只预览、
或者干脆拦掉；给一个 /vol2/... 的服务器路径更是只有本机能用。
所以这里改成「在页面里直接看」：

    /api/out?run=<run_id>&f=docx|audit_xlsx|pending_md|materials_md

- docx 用 mammoth 转 HTML（venv 里已有，纯 Python，20ms 级）
- xlsx 用 openpyxl 读前若干个单元格渲染成表格
- md 先转义再按 Markdown 渲染（不许把文件里的 HTML 当代码执行）

为什么不引第三方在线预览（OnlyOffice / PDF.js / LibreOffice）：
交付物只有这三类、结构简单，上面三条路已经把「看得见」解决掉，
再装一套服务只会多一个坏点，而且手机弱网下更慢。
"""
from __future__ import annotations

import html
import os
import re

_MAX_ROWS = 200        # xlsx 预览最多渲染 200 行，再多给下载
_MAX_COLS = 14
_MAX_TEXT = 400_000    # 单页正文上限，防止畸形文件把内存吃满


def _s(v) -> str:
    return '' if v is None else str(v)


def _render_docx_fallback(path: str) -> tuple[str, str]:
    """没有 mammoth 时用 python-docx 直接渲染段落与表格，保证预览不 500。"""
    import docx as _docx

    document = _docx.Document(path)
    parts: list[str] = []
    paragraphs: list[str] = []
    for paragraph in document.paragraphs:
        text = str(paragraph.text or '').strip()
        if not text:
            continue
        paragraphs.append(text)
        style = str(getattr(getattr(paragraph, 'style', None), 'name', '') or '').lower()
        tag = 'h2' if style.startswith(('heading', '标题')) else 'p'
        parts.append(f'<{tag}>{html.escape(text)}</{tag}>')
    for table in document.tables:
        rows = []
        text_rows = []
        for row in table.rows:
            cells = [str(cell.text or '').strip() for cell in row.cells]
            if not any(cells):
                continue
            rows.append('<tr>' + ''.join(f'<td>{html.escape(cell)}</td>' for cell in cells) + '</tr>')
            text_rows.append(' | '.join(cells))
        if rows:
            parts.append('<table>' + ''.join(rows) + '</table>')
            paragraphs.extend(text_rows)
    return ''.join(parts), '\n'.join(paragraphs)[:_MAX_TEXT]


def render_docx(path: str) -> tuple[str, str]:
    """docx → (html, 纯文本)。纯文本给「复制全文」用，不依赖前端再解析。"""
    try:
        import mammoth
    except ImportError:
        return _render_docx_fallback(path)
    with open(path, 'rb') as fh:
        res = mammoth.convert_to_html(fh)
    inner = res.value or ''
    # mammoth 只输出段落/标题/表格/加粗，正常不会带 <script>；仍然清一道，
    # 因为 docx 是模型生成的、以后也可能来自用户上传。
    inner = re.sub(r'<\s*(script|style|iframe)\b[^>]*>.*?<\s*/\s*\1\s*>', '',
                   inner, flags=re.I | re.S)
    try:
        import docx as _docx
        d = _docx.Document(path)
        paras = [p.text.strip() for p in d.paragraphs]
        txt = '\n'.join(x for x in paras if x)
        for t in d.tables:
            for row in t.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    txt += '\n' + ' | '.join(cells)
    except Exception:                                   # noqa: BLE001 纯文本失败不影响看
        txt = re.sub(r'<[^>]+>', '', inner)
    return inner, txt[:_MAX_TEXT]


def render_md(path: str) -> tuple[str, str]:
    """Markdown → (html, 纯文本)。先整体转义：文件里的 <script> 只当字。"""
    with open(path, encoding='utf-8', errors='replace') as fh:
        txt = fh.read()[:_MAX_TEXT]
    try:
        import markdown as _md
        # 先转义 HTML 标签，再按 Markdown 渲染：列表/表格/标题照常，裸标签不执行
        body = _md.markdown(html.escape(txt), extensions=['tables', 'fenced_code',
                                                          'sane_lists'])
    except Exception:                                   # noqa: BLE001 没装 markdown 也要能看
        body = '<p>' + html.escape(txt).replace('\n', '<br>') + '</p>'
    return body, txt


def _cell(v) -> str:
    s = _s(v).strip()
    return html.escape(s)


def render_xlsx(path: str) -> tuple[str, str]:
    """xlsx → (html, 纯文本)。每张表一个 <table>，行/列超限就截断并注明。"""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts, txts = [], []
    try:
        for ws in wb.worksheets:
            rows = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i > _MAX_ROWS:
                    break
                cells = list(row)[:_MAX_COLS]
                if not any(_s(c).strip() for c in cells):
                    continue
                rows.append(cells)
            if not rows:
                continue
            head = rows[0]
            body = rows[1:]
            # 列多时给表格一个下限宽度：6 列挤在 334px 里每列只剩 40px，中文一行两字，
            # 反倒不如让它横滑（.tb 已经是 overflow-x:auto）。
            _minw = max(380, 90 * max(1, len(head)))
            h = ('<div class="shd">%s · %d 行</div><div class="tb"><table style="min-width:%dpx">'
                 '<thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>') % (
                html.escape(ws.title), max(0, len(rows) - 1),
                _minw,
                ''.join('<th>%s</th>' % _cell(c) for c in head),
                ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % _cell(c) for c in r)
                        for r in body))
            parts.append(h)
            txts.append(ws.title + '\n' + '\n'.join(
                ' | '.join(_s(c) for c in r) for r in rows))
    finally:
        try:
            wb.close()
        except Exception:                          # noqa: BLE001
            pass
    return ''.join(parts), '\n\n'.join(txts)[:_MAX_TEXT]


def paper(title: str, inner: str, note: str = '') -> str:
    """把正文片段套成「一张纸」：手机上左右留白小、字号够、表格可横滑。"""
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>__TITLE__</title><style>
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#eef1f5;font:16px/1.85 -apple-system,"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;color:#1c2430;
  -webkit-text-size-adjust:100%}
.paper{max-width:820px;margin:0 auto;background:#fff;min-height:100vh;padding:22px 18px calc(34px + env(safe-area-inset-bottom))}
.hd{font-size:12px;color:#7b8798;border-bottom:1px solid #e6eaf0;padding-bottom:8px;margin-bottom:16px;display:flex;gap:8px;flex-wrap:wrap}
.hd b{color:#2b3a4d;font-weight:600}
h1{font-size:18px;line-height:1.55;margin:20px 0 9px;text-align:left;font-weight:700}
.paper > h1:first-of-type{text-align:center;font-size:19px;margin-top:8px}
h2{font-size:17px;line-height:1.5;margin:20px 0 8px}
h3{font-size:16px;margin:16px 0 6px}
p{margin:0 0 10px;text-align:justify;word-break:break-word}
p+p{text-indent:2em}
ul,ol{margin:0 0 10px;padding-left:1.4em}
li{margin:3px 0}
img{max-width:100%;height:auto}
.tb{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:8px 0 16px}
table{border-collapse:collapse;width:100%;font-size:13px;min-width:420px}
th,td{border:1px solid #dfe5ec;padding:6px 8px;text-align:left;vertical-align:top;word-break:break-word}
th{background:#f5f7fa;font-weight:600;white-space:nowrap}
.shd{font-size:12.5px;color:#5b6b80;margin:14px 0 2px;font-weight:600}
.note{font-size:12px;color:#7b8798;margin-top:18px;border-top:1px dashed #e6eaf0;padding-top:10px}
pre{background:#f6f8fa;padding:10px;border-radius:8px;overflow-x:auto;font-size:13px}
code{background:#f2f4f7;padding:1px 4px;border-radius:4px;font-size:.92em}
@media(max-width:420px){.paper{padding:16px 13px calc(28px + env(safe-area-inset-bottom))}
  body{font-size:15.5px}}
</style></head><body><div class="paper">
<div class="hd"><b>__TITLE__</b><span>__HINT__</span></div>
__INNER__
__NOTE__
</div></body></html>""".replace('__TITLE__', html.escape(title)).replace(
        '__HINT__', '在线预览 · 不用下载').replace(
        '__NOTE__', ('<div class="note">%s</div>' % note) if note else '').replace(
        '__INNER__', inner)


def render(path: str) -> tuple[str, str]:
    """按扩展名分派，返回 (html 片段, 纯文本)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == '.docx':
        return render_docx(path)
    if ext == '.md':
        return render_md(path)
    if ext in ('.xlsx', '.xlsm'):
        return render_xlsx(path)
    if ext in ('.txt',):
        with open(path, encoding='utf-8', errors='replace') as fh:
            t = fh.read()[:_MAX_TEXT]
        return '<pre>%s</pre>' % html.escape(t), t
    raise ValueError('不支持预览的类型：%s' % ext)
