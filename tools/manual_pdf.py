#!/usr/bin/env python3
"""tools/manual_pdf.py — 把 docs/用户手册.md 排成可打印的 PDF。

为什么单独写一个：tools/doc_write.py 和 tools/pdf_write.py 吃的是结构化
sections（模型产出的），而手册是 Markdown 源码，里面全是命令块和表格。
这个脚本做两件事——Markdown 子集 → HTML，再复用 pdf_write 的 chromium
打印管线（中文字体嵌入、页码戳），不重复造排版。

    ./venv/bin/python tools/manual_pdf.py                 # 输出到 dist/用户手册.pdf
    ./venv/bin/python tools/manual_pdf.py --out /tmp/x.pdf
"""
import argparse
import html
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import pdf_write  # noqa: E402

EXTRA_CSS = """
pre { background: #f4f6f8; border: 0.6pt solid #d5dce3; border-radius: 2mm;
      padding: 3mm 3.5mm; margin: 3mm 0 4mm; font-family: "Noto Sans Mono CJK SC",
      "DejaVu Sans Mono", monospace; font-size: 9pt; line-height: 1.55;
      white-space: pre-wrap; word-break: break-all; page-break-inside: avoid; }
code { background: #eef1f4; padding: 0 0.6mm; border-radius: 1mm;
       font-family: "Noto Sans Mono CJK SC","DejaVu Sans Mono",monospace;
       font-size: 9.8pt; }
pre code { background: none; padding: 0; font-size: 9pt; }
blockquote { margin: 3mm 0 4mm; padding: 2.5mm 4mm; background: #fbf7ec;
             border-left: 3pt solid #d0a94a; color: #4a4232; }
blockquote p { text-indent: 0; margin: 0 0 1.5mm; }
h1.title { font-size: 21pt; }
p.subtitle { margin-bottom: 6mm; }
table { font-size: 10pt; }
td, th { vertical-align: top; }
hr { border: none; border-top: 0.6pt solid #ccd4dc; margin: 5mm 0; }
ul, ol { margin: 0 0 4mm 0; }
li { text-indent: 0; }
"""


def _inline(text):
    """行内标记：`code` → <code>，**粗** → <strong>，[x](y) → 链接。先转义再替换。"""
    s = html.escape(text)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', s)
    return s


def _table(rows):
    """rows: ['| a | b |', '|---|---|', ...] → <table>。"""
    def cells(line):
        return [c.strip() for c in line.strip().strip('|').split('|')]
    head = cells(rows[0])
    body = [cells(r) for r in rows[2:] if r.strip()]
    out = ['<table><thead><tr>' + ''.join('<th>%s</th>' % _inline(c) for c in head) + '</tr></thead><tbody>']
    for r in body:
        out.append('<tr>' + ''.join('<td>%s</td>' % _inline(c) for c in r) + '</tr>')
    out.append('</tbody></table>')
    return ''.join(out)


def md_to_html(md):
    lines = md.split('\n')
    out, i = [], 0
    title, subtitle = '', ''
    list_open = None       # 'ul' / 'ol' / None

    def close_list():
        nonlocal list_open
        if list_open:
            out.append('</%s>' % list_open)
            list_open = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith('```'):
            close_list()
            fence = stripped[3:].strip()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith('```'):
                buf.append(lines[i])
                i += 1
            i += 1
            code = html.escape('\n'.join(buf))
            out.append('<pre><code class="lang-%s">%s</code></pre>' % (fence or 'text', code))
            continue

        if stripped.startswith('|') and '|' in stripped[1:]:
            close_list()
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(lines[i])
                i += 1
            if len(rows) >= 2:
                out.append(_table(rows))
            continue

        m = re.match(r'^(#{1,4})\s+(.*)$', stripped)
        if m:
            close_list()
            level, text = len(m.group(1)), m.group(2).strip()
            if level == 1:
                if not title:
                    title = text
                else:
                    out.append('<h2>%s</h2>' % _inline(text))
            elif level == 2:
                out.append('<h2>%s</h2>' % _inline(text))
            else:
                out.append('<h3>%s</h3>' % _inline(text))
            i += 1
            continue

        if stripped.startswith('> '):
            close_list()
            buf = []
            while i < len(lines) and lines[i].strip().startswith('>'):
                buf.append(lines[i].strip().lstrip('>').strip())
                i += 1
            out.append('<blockquote>' + ''.join('<p>%s</p>' % _inline(b) for b in buf if b) +
                       '</blockquote>')
            continue

        if re.match(r'^(-{3,}|\*{3,})$', stripped):
            close_list()
            out.append('<hr>')
            i += 1
            continue

        m = re.match(r'^[-*]\s+(.*)$', stripped)
        if m:
            if list_open != 'ul':
                close_list()
                out.append('<ul>')
                list_open = 'ul'
            out.append('<li>%s</li>' % _inline(m.group(1)))
            i += 1
            continue

        m = re.match(r'^\d+\.\s+(.*)$', stripped)
        if m:
            if list_open != 'ol':
                close_list()
                out.append('<ol>')
                list_open = 'ol'
            out.append('<li>%s</li>' % _inline(m.group(1)))
            i += 1
            continue

        if not stripped:
            close_list()
            i += 1
            continue

        close_list()
        out.append('<p>%s</p>' % _inline(stripped))
        i += 1

    close_list()
    # 第一段里的「版本 1.0 ｜ 2026-12-05」当副标题
    if out and out[0].startswith('<p>') and '｜' in out[0]:
        subtitle = re.sub(r'</?p>', '', out.pop(0))
    return title or '用户手册', subtitle, '\n'.join(out)


def build(md, *, title_suffix=''):
    title, subtitle, body = md_to_html(md)
    head = ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<style>%s\n%s</style></head><body>' % (pdf_write._CSS, EXTRA_CSS))
    head += '<h1 class="title">%s</h1>' % html.escape(title + title_suffix)
    if subtitle:
        head += '<p class="subtitle">%s</p>' % _inline(subtitle)
    return head + body + '</body></html>'


def main(argv=None):
    ap = argparse.ArgumentParser(description='手册 Markdown → PDF')
    ap.add_argument('--src', default=os.path.join(ROOT, 'docs', '用户手册.md'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist', '用户手册.pdf'))
    args = ap.parse_args(argv)

    if not os.path.exists(args.src):
        print('找不到源文件：%s' % args.src, file=sys.stderr)
        return 1
    with open(args.src, encoding='utf-8') as f:
        md = f.read()
    if len(md) < 1000:
        print('源文件太短，可能拿错文件了', file=sys.stderr)
        return 1

    chromium = pdf_write._find_chromium()
    if not chromium:
        print('找不到 chromium，无法排版（本机应有 /usr/bin/chromium）', file=sys.stderr)
        return 1

    html_text = build(md)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    ok, err = pdf_write._render_chromium(html_text, args.out, chromium)
    if not ok:
        print('排版失败：%s' % err, file=sys.stderr)
        return 1
    pdf_write._stamp_page_numbers(args.out)
    kb = os.path.getsize(args.out) / 1024
    print('已生成 %s（%.0f KB，源 %d 行 / %d 字）' % (
        args.out, kb, md.count('\n') + 1, len(md)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
