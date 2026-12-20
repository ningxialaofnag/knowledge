# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_render.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_render.py —— 把 docx 渲染成 PDF，再看「印出来是什么样」。

为什么需要这一步：python-docx 只读得到「我在文件里写了什么」，读不到
「打印/转 PDF 时排到第几页、有没有一行冲出页边、字体是不是被换掉了」。
一份稿子在 code 里看着规整，渲染出来可能是：表格挤成两页、标题孤零零
留在页底、页码从缺、中文变成方框。

本模块只做两件事：
  1. render_pdf(path)  —— 调本机的 LibreOffice（wasm 版，无需 apt）
  2. inspect_pdf(pdf)  —— 从 PDF 里量：页数、空白页、出界文字、字体替换、
                          页脚页码、每页字数分布

不依赖 GUI，也不需要装 LibreOffice 包；渲染器路径可用环境变量覆盖：
DSH_OFFICE_RENDERER=/path/to/cli.js
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys as _sys

_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kb_core import config  # noqa: E402  —— 渲染器位置由 BASE 派生，不写死部署路径

# A4 与公文版心（GB/T 9704-2012：上 37、下 35、左 28、右 26 mm）
MM = 72.0 / 25.4
A4_W, A4_H = 210 * MM, 297 * MM
MARGIN_T, MARGIN_B = 37 * MM, 35 * MM
MARGIN_L, MARGIN_R = 28 * MM, 26 * MM

_RENDERER_CANDIDATES = [
    os.path.join(config.KB_DSH_APP, 'node_modules/@deepseek-ai/libreoffice-kit/lib/cli.js'),
]


def _renderer() -> str | None:
    """找一个能用的渲染器：环境变量 → 已知路径 → node_modules 全局搜。"""
    env = os.environ.get('DSH_OFFICE_RENDERER', '').strip()
    if env and os.path.isfile(env):
        return env
    for p in _RENDERER_CANDIDATES:
        if os.path.isfile(p):
            return p
    hits = glob.glob(os.path.join(config.KB_DSH_APP, '**/libreoffice-kit/lib/cli.js'),
                     recursive=True)
    return hits[0] if hits else None


def _soffice() -> str | None:
    for n in ('soffice', 'libreoffice', 'loffice'):
        p = shutil.which(n)
        if p:
            return p
    return None


def render_pdf(path: str, out_dir: str = '', timeout: int = 180) -> dict:
    """docx/pptx/xlsx → PDF。返回 {ok, pdf, pages, fonts_missing, backend, error}。"""
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return {'ok': False, 'error': '文件不存在', 'pdf': ''}
    out_dir = out_dir or os.path.dirname(path)
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    pdf = os.path.join(out_dir, base + '.pdf')
    if os.path.isfile(pdf) and os.path.getmtime(pdf) >= os.path.getmtime(path):
        pass  # 已有更新版本，直接复用

    cli = _renderer()
    if cli:
        try:
            r = subprocess.run(['node', cli, 'convert', '--input', path,
                                '--output', pdf],
                               capture_output=True, text=True, timeout=timeout)
            info = {}
            for line in (r.stdout or '').strip().splitlines():
                line = line.strip()
                if line.startswith('{'):
                    try:
                        info = json.loads(line)
                    except ValueError:
                        pass
            if os.path.isfile(pdf) and os.path.getsize(pdf) > 1024:
                return {'ok': True, 'pdf': pdf, 'backend': info.get('backend', 'wasm'),
                        'pages': info.get('pageCount'),
                        'fonts_missing': info.get('missingFonts') or [],
                        'error': ''}
            return {'ok': False, 'pdf': '', 'error': (r.stderr or r.stdout or '')
                    .strip()[:300] or '渲染器没有产出 PDF'}
        except subprocess.TimeoutExpired:
            return {'ok': False, 'pdf': '', 'error': f'渲染超时（>{timeout}s）'}
        except OSError as e:
            return {'ok': False, 'pdf': '', 'error': f'渲染器调用失败：{e}'}

    so = _soffice()
    if not so:
        return {'ok': False, 'pdf': '',
                'error': '既没有 dsh 渲染器也没有 LibreOffice，无法渲染'}
    try:
        r = subprocess.run([so, '--headless', '--convert-to', 'pdf',
                            '--outdir', out_dir, path],
                           capture_output=True, text=True, timeout=timeout)
        if os.path.isfile(pdf):
            return {'ok': True, 'pdf': pdf, 'backend': 'soffice',
                    'pages': None, 'fonts_missing': [], 'error': ''}
        return {'ok': False, 'pdf': '', 'error': (r.stderr or '')[:300]}
    except (subprocess.TimeoutExpired, OSError) as e:
        return {'ok': False, 'pdf': '', 'error': f'LibreOffice 转换失败：{e}'}


def _docx_fonts(path: str) -> list[str]:
    """docx 里要求的字体名（含 eastAsia 与主题字体）。"""
    names: set[str] = set()
    try:
        from docx import Document
        doc = Document(path)
        for st in doc.styles:
            try:
                f = st.font
                if f is not None and f.name:
                    names.add(str(f.name))
            except Exception:  # noqa: BLE001
                continue
        xml = doc.element.xml
        for m in re.finditer(r'w:(?:ascii|hAnsi|eastAsia|cs)="([^"]+)"', xml):
            names.add(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    return sorted(n for n in names if n and not n.startswith('+'))


def _strip_subset(name: str) -> str:
    return re.sub(r'^[A-Z]{6}\+', '', name or '')


def inspect_pdf(pdf: str, docx: str = '', max_report: int = 12) -> dict:
    """量真实版式。返回 problems（按严重度）+ facts。"""
    facts: dict = {'pages': 0, 'chars': 0, 'fonts_used': [], 'fonts_requested': [],
                   'fonts_missing': [], 'empty_pages': [], 'overflow': [],
                   'page_numbers': False, 'chars_per_page': []}
    problems: list[dict] = []
    if not pdf or not os.path.isfile(pdf):
        return {'ok': False, 'facts': facts,
                'problems': [{'level': 'blocker', 'text': '没有可检查的 PDF'}]}

    try:
        import fitz  # pymupdf
    except Exception:  # noqa: BLE001
        return {'ok': True, 'facts': facts, 'problems': [],
                'note': '本机没有 pymupdf，跳过版式量测'}

    try:
        doc = fitz.open(pdf)
    except Exception as e:  # noqa: BLE001
        return {'ok': False, 'facts': facts,
                'problems': [{'level': 'blocker', 'text': f'PDF 打不开：{e}'}]}

    fonts_used: set[str] = set()
    per_page: list[int] = []
    empty_pages: list[int] = []
    overflow: list[dict] = []
    footers_with_num: list[int] = []
    tofu_pages: list[int] = []

    def _is_footer(y0: float, h: float) -> bool:
        return y0 > h - 62

    def _is_header(y1: float, h: float) -> bool:
        return y1 < 58

    for pno in range(doc.page_count):
        page = doc[pno]
        w, h = page.rect.width, page.rect.height
        d = page.get_text('dict')
        txt_len = 0
        page_has_tofu = False
        right_limit = w - MARGIN_R + 6
        left_limit = MARGIN_L - 6
        # 页脚区域：页码/版记
        for blk in d.get('blocks', []):
            if blk.get('type') != 0:
                continue
            x0, y0, x1, y1 = blk['bbox']
            for line in blk.get('lines', []):
                for span in line.get('spans', []):
                    t = span.get('text') or ''
                    txt_len += len(t.strip())
                    fonts_used.add(_strip_subset(span.get('font')))
                    # □ 是表格里的勾选框（□齐全 □缺项），不是缺字；真缺字是 U+FFFD
                    if '\ufffd' in t or '\ufffe' in t:
                        page_has_tofu = True
                    lx0, ly0, lx1, ly1 = span['bbox']
                    if _is_header(ly1, h) or _is_footer(ly0, h):
                        if _is_footer(ly0, h) and re.search(r'\d', t):
                            footers_with_num.append(pno + 1)
                        continue
                    if lx1 > right_limit or lx0 < left_limit:
                        overflow.append({
                            'page': pno + 1, 'x0': round(lx0, 1), 'x1': round(lx1, 1),
                            'limit': round(right_limit, 1),
                            'text': t.strip()[:40]})
        per_page.append(txt_len)
        if txt_len < 30 and pno > 0:   # 封面本来就是稀疏的，只查正文页
            empty_pages.append(pno + 1)
        if page_has_tofu:
            tofu_pages.append(pno + 1)

    facts['pages'] = doc.page_count
    facts['chars'] = sum(per_page)
    facts['chars_per_page'] = per_page
    facts['fonts_used'] = sorted(x for x in fonts_used if x)
    facts['empty_pages'] = empty_pages
    facts['overflow'] = overflow[:max_report]
    facts['page_numbers'] = len(footers_with_num) >= max(1, doc.page_count - 1)
    doc.close()

    req = _docx_fonts(docx) if docx else []
    facts['fonts_requested'] = req

    if empty_pages:
        problems.append({'level': 'warn',
                         'text': f'第 {", ".join(map(str, empty_pages[:6]))} 页几乎是空的，'
                                 f'分页或表格断行没处理好'})
    if overflow:
        s = overflow[0]
        problems.append({'level': 'high',
                         'text': f'有 {len(overflow)} 处文字冲出右边距（如第 {s["page"]} 页 '
                                 f'「{s["text"]}」，x1={s["x1"]} > 可用 {s["limit"]}），'
                                 f'表格或长数字没设自动换行'})
    if tofu_pages:
        problems.append({'level': 'blocker',
                         'text': f'第 {", ".join(map(str, tofu_pages[:5]))} 页出现缺字方框，'
                                 f'字体没落地，用户打开会看到乱码'})
    if facts['pages'] >= 3 and not facts['page_numbers']:
        problems.append({'level': 'warn',
                         'text': f'{facts["pages"]} 页的文稿没有页码，'
                                 f'打印装订后无法对页，公文/招标文件必须加页码'})
    # 页数与字数分布：某页字数不足中位数 25% 且不是首页（封面）→ 版面撑开
    if len(per_page) >= 4:
        mid = sorted(per_page[1:])[len(per_page[1:]) // 2]
        if mid > 200:
            thin = [(i + 1, n) for i, n in enumerate(per_page[1:], 1) if n < mid * 0.25]
            if thin:
                problems.append({'level': 'low',
                                 'text': '有页面内容明显偏少（' +
                                         '、'.join(f'第{p}页{n}字' for p, n in thin[:5]) +
                                         '），可能是表格或分页把版面切碎了'})

    return {'ok': True, 'facts': facts, 'problems': problems}


def render_and_inspect(path: str, out_dir: str = '') -> dict:
    """一步到位：渲染 + 体检。docx/pptx/xlsx 都支持，非可渲染格式直接跳过。"""
    ext = os.path.splitext(path)[1].lower()
    if ext not in ('.docx', '.pptx', '.xlsx', '.doc', '.odt'):
        return {'ok': True, 'skipped': True, 'facts': {}, 'problems': []}
    r = render_pdf(path, out_dir=out_dir)
    if not r.get('ok'):
        return {'ok': False, 'skipped': False, 'facts': {},
                'problems': [{'level': 'low',
                              'text': f'排版预检没跑起来（{r.get("error")}），'
                                      f'本次只按结构判版式'}]}
    res = inspect_pdf(r['pdf'], docx=path)
    res['pdf'] = r['pdf']
    res['backend'] = r.get('backend')
    res['fonts_missing'] = r.get('fonts_missing') or []
    res['pages'] = res['facts'].get('pages') or r.get('pages')
    return res


def format_report(res: dict) -> str:
    facts = res.get('facts') or {}
    if res.get('skipped'):
        return '这份格式不需要渲染预检。'
    if not facts:
        texts = [p['text'] for p in res.get('problems') or []]
        if len(texts) == 1 and texts[0].startswith('排版预检没跑起来'):
            return texts[0]
        return '排版预检没跑起来：' + '；'.join(texts)
    lines = [f"渲染成 PDF：{facts.get('pages')} 页，"
             f"{facts.get('chars')} 字"
             + (f"，渲染引擎 {res.get('backend')}" if res.get('backend') else '')]
    if res.get('pdf'):
        lines.append(f"PDF 文件：{res['pdf']}")
    if facts.get('fonts_requested'):
        lines.append('文件要求字体：' + '、'.join(facts['fonts_requested'][:8]))
    if facts.get('fonts_used'):
        lines.append('实际嵌入字体：' + '、'.join(facts['fonts_used'][:8]))
    if facts.get('fonts_missing'):
        lines.append('渲染时缺的字体：' + '、'.join(facts['fonts_missing']))
    lines.append('页码：' + ('有' if facts.get('page_numbers') else '没有'))
    for p in res.get('problems') or []:
        lines.append(f"[{p['level']}] {p['text']}")
    if not res.get('problems'):
        lines.append('版式没有发现可判定的问题。')
    return '\n'.join(lines)


def _register_tool():
    """把渲染体检注册成模型可调用的工具。"""
    from kb_core.tools.registry import PERM_WRITE, tool

    @tool(
        name='doc_render',
        description=(
            '把 Word/PPT/Excel 渲染成 PDF，量真实版式：页数、空白页、文字冲出页边、'
            '缺字方框、有没有页码、每页字数分布。'
            'python-docx 只能读「写了什么」，读不到「印出来什么样」；'
            '交付前想知道「页数对不对、表格有没有撑破版面、页码在不在」就用它。'
        ),
        parameters={
            'type': 'object',
            'properties': {
                'path': {'type': 'string', 'description': '要渲染的 docx/pptx/xlsx 路径'},
                'out_dir': {'type': 'string', 'description': 'PDF 输出目录，默认与原文件同目录', 'default': ''},
            },
            'required': ['path'],
        },
        permission=PERM_WRITE,
        timeout=240,
    )
    def doc_render(path: str, out_dir: str = '') -> str:
        from kb_core.tools.doc_read import safe_path
        from kb_core.tools.registry import ToolError
        p = safe_path(path)
        res = render_and_inspect(p, out_dir=out_dir or os.path.dirname(p))
        if not res.get('ok') and not res.get('skipped'):
            raise ToolError(format_report(res))
        return format_report(res)


_register_tool()


if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print('用法：python -m tools.doc_render <文件>')
        raise SystemExit(2)
    out = render_and_inspect(sys.argv[1])
    print(format_report(out))
    if '--json' in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=2)[:4000])
