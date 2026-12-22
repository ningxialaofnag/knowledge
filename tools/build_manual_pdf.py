#!/usr/bin/env python3
"""把 docs/用户手册.md 重新打印成可分发 PDF（A-43）。

用法：
    ./venv/bin/python tools/build_manual_pdf.py
    ./venv/bin/python tools/build_manual_pdf.py --out docs/知识中枢-用户手册.pdf \
        --also dist/用户手册.pdf

先写临时文件再原子替换：旧 PDF 在新 PDF 生成并校验之前一直留在原位。
"""
from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'

CSS = r"""
@page { size: A4; }
* { box-sizing: border-box; }
body {
  margin: 0;
  color: #1f2530;
  font-family: "Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC",
               "Microsoft YaHei", sans-serif;
  font-size: 10.5pt;
  line-height: 1.75;
  -webkit-font-smoothing: antialiased;
}
h1 {
  text-align: center;
  font-size: 22pt;
  font-weight: 700;
  margin: 6pt 0 18pt;
  letter-spacing: 0.01em;
}
h2 {
  font-size: 15pt;
  color: #1f3a5f;
  border-left: 4px solid #1f3a5f;
  padding-left: 10px;
  margin: 22pt 0 10pt;
  page-break-after: avoid;
}
h3 {
  font-size: 12.5pt;
  color: #27364a;
  margin: 16pt 0 6pt;
  page-break-after: avoid;
}
h4 { font-size: 11pt; margin: 12pt 0 4pt; page-break-after: avoid; }
p { margin: 6pt 0; }
blockquote {
  background: #fbf7ef;
  border-left: 3px solid #c9b99a;
  padding: 10px 14px;
  margin: 10pt 0;
  color: #333;
}
blockquote p { margin: 4pt 0; }
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 9.5pt;
  margin: 10pt 0;
}
th {
  background: #1f3a5f;
  color: #fff;
  font-weight: 600;
  padding: 6px 8px;
  border: 1px solid #1f3a5f;
  text-align: left;
}
td {
  padding: 6px 8px;
  border: 1px solid #d9dee5;
  vertical-align: top;
}
tr:nth-child(even) td { background: #f7f9fb; }
tr { page-break-inside: avoid; }
code {
  font-family: "DejaVu Sans Mono", "Noto Sans Mono CJK SC", monospace;
  font-size: 9pt;
  background: #f2f4f7;
  padding: 1px 4px;
  border-radius: 3px;
}
pre {
  background: #f4f6f8;
  border: 1px solid #dde3ea;
  border-radius: 6px;
  padding: 10px 12px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 9pt;
  line-height: 1.6;
  page-break-inside: avoid;
}
pre code { background: transparent; padding: 0; }
hr { border: 0; border-top: 1px solid #dfe3e8; margin: 18pt 0; }
a { color: #1f3a5f; text-decoration: none; }
ul, ol { margin: 6pt 0 10pt 20pt; padding-left: 14pt; }
li { margin: 3pt 0; }
img { max-width: 100%; }
"""

FOOTER = """
<div style="width:100%;font-size:8px;color:#7a7a7a;text-align:center;
            font-family:'Noto Sans CJK SC',sans-serif;margin:0 12mm;">
  第 <span class="pageNumber"></span> 页 共 <span class="totalPages"></span> 页
</div>
"""


def render_html(source: str) -> str:
    body = markdown.markdown(
        source,
        extensions=['tables', 'fenced_code', 'sane_lists', 'attr_list'],
        output_format='html5',
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<title>知识中枢 · 用户手册</title>'
        f'<style>{CSS}</style></head><body>{body}</body></html>'
    )


def build(src: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    html = render_html(src.read_text(encoding='utf-8'))
    fd, tmp_name = tempfile.mkstemp(prefix=out.name + '.', suffix='.pdf', dir=str(out.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    # 通过同目录 HTML 文件打开，让 Markdown 里的 screenshots/xxx.jpg 相对路径能真正加载。
    # 用 set_content 时文档没有 file:// 基准地址，Chromium 会把所有相对图片当成破图。
    html_path = src.parent / f'.{out.stem}.{os.getpid()}.html'
    html_path.write_text(html, encoding='utf-8')
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=CHROMIUM,
                                        args=['--no-sandbox', '--disable-dev-shm-usage'])
            try:
                page = browser.new_page()
                page.goto(html_path.resolve().as_uri(), wait_until='load')
                page.pdf(
                    path=str(tmp),
                    format='A4',
                    print_background=True,
                    display_header_footer=True,
                    header_template='<span></span>',
                    footer_template=FOOTER,
                    margin={'top': '18mm', 'bottom': '20mm', 'left': '16mm', 'right': '16mm'},
                )
            finally:
                browser.close()
        if tmp.stat().st_size < 1000:
            raise RuntimeError('生成的 PDF 为空')
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            tmp.unlink()
        html_path.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description='把用户手册 Markdown 打印为 PDF')
    ap.add_argument('--src', default=str(ROOT / 'docs' / '用户手册.md'))
    ap.add_argument('--out', default=str(ROOT / 'docs' / '知识中枢-用户手册.pdf'))
    ap.add_argument('--also', action='append', default=[],
                    help='额外输出位置（可重复），例如 dist/用户手册.pdf')
    args = ap.parse_args()
    src = Path(args.src)
    if not src.is_file():
        raise SystemExit(f'找不到 Markdown：{src}')
    build(src, Path(args.out))
    print(f'wrote {args.out}')
    for extra in args.also:
        build(src, Path(extra))
        print(f'wrote {extra}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
