# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_read.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_read.py — 读文档工具。

支持 docx / pdf / pptx / xlsx / txt / md / csv，以及图片（png/jpg 等，走 OCR）。
只允许读「知识中枢自己的目录」和「当前会话的附件目录」，
以及用户在「文档管理 → 对话助手资料文件夹」里登记的只读来源，避免模型被诱导
去读系统文件。
"""
from __future__ import annotations

import os

from kb_core import config
from kb_core.tools.registry import PERM_READ, ToolError, progress, tool

# 图片单独列：走 OCR，和「解析文档」不是一条路，返回里会注明识别方式
IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tif', '.tiff'}
ALLOWED_EXT = {'.docx', '.doc', '.pdf', '.pptx', '.ppt',
               '.xlsx', '.xls', '.txt', '.md', '.markdown', '.csv'} | IMAGE_EXT

# OCR 很慢（单页约 40-60 秒），超过这个大小的图先拒掉，免得白等
_MAX_IMAGE_MB = 20

# 允许读取的根目录；realpath 归一后再比前缀
def _allowed_roots() -> list[str]:
    roots = [
        getattr(config, 'AGENT_ATTACH_DIR', ''),
        getattr(config, 'AGENT_IM_INBOX', ''),
        config.KB_INBOX_DIR,
        getattr(config, 'SOURCES_DIR', ''),
        config.KB_WORKDOCS_DIR,
        getattr(config, 'DATA_DIR', ''),
        config.KB_OUTPUT_ROOT,
    ]
    out = []
    for r in roots:
        if r:
            try:
                out.append(os.path.realpath(r))
            except Exception:
                pass
    for _label, extra in _extra_roots():
        if extra not in out:
            out.append(extra)
    return out


def _extra_roots() -> list[tuple[str, str]]:
    """对话助手资料文件夹（docroots 只读附加来源）[(标签, 真实路径)]。"""
    try:
        from kb_core.knowledge import docroots

        out = []
        for root in docroots.roots()[1:]:
            path = str(root.get('path') or '')
            if not path or not os.path.isdir(path):
                continue
            label = str(root.get('label') or os.path.basename(path.rstrip(os.sep)) or '资料')
            real = os.path.realpath(path)
            if all(real != p for _lb, p in out):
                out.append((label, real))
        return out
    except Exception:  # noqa: BLE001 - 资料清单读不到时退回原有目录，不阻断读取
        return []


# 用户和模型给的文件名经常不是完整路径：
#   「文档库/测试公文.docx」「导出/报告.pdf」「测试公文.docx」
# 以前一律拒掉（模型只能反问用户「文件在哪」），IM 场景直接卡死。
# 这里把它猜成允许范围内的真实路径——只猜这些目录下**存在**的文件，安全边界不变。
ROOT_ALIASES = (
    ('文档库', 'WORKDOCS_DIR'),
    ('资料库', 'WORKDOCS_DIR'),
    ('资料', 'SOURCES_DIR'),
    ('导出文件', 'EXPORT_DIR'),
    ('导出', 'EXPORT_DIR'),
    ('附件', 'AGENT_ATTACH_DIR'),
    ('上传', 'AGENT_IM_INBOX'),
    ('收件箱', 'AGENT_IM_INBOX'),
    ('入库', 'INBOX_DIR'),
)

# 按文件名模糊查找分两组：
#   hot     —— 用户刚发来的、刚导出的（上传/附件/导出/入库），优先找，几十个文件
#   archive —— 17G 的存量资料，只在 hot 找不到时浅层找一遍，且单独限流
# 不分组的话，workdocs 一家就有 4000+ 文件，预算会被它吃光，用户刚发的文件反而搜不到。
_HOT = ('AGENT_IM_INBOX', 'AGENT_ATTACH_DIR', 'EXPORT_DIR', 'INBOX_DIR')
_ARCHIVE = ('WORKDOCS_DIR', 'SOURCES_DIR')


def _dir_of(name: str) -> str:
    """按名字取目录配置（EXPORT_DIR 现在就是 config.KB_OUTPUT_ROOT，取不到再退回旧的 exports）。"""
    if name == 'EXPORT_DIR':
        return config.KB_OUTPUT_ROOT or os.path.join(config.KB_ROOT, 'exports')
    return getattr(config, name, '') or ''


def _named_roots() -> list[tuple[str, str]]:
    """[(给人看的名字, 绝对路径)]，只留真实存在的目录（用于提示与解别名）。"""
    out, seen = [], set()
    for cfg_name in _HOT + _ARCHIVE:
        label = next((lb for lb, nm in ROOT_ALIASES if nm == cfg_name), cfg_name)
        d = _dir_of(cfg_name)
        if not d or not os.path.isdir(d):
            continue
        real = os.path.realpath(d)
        if real in seen:
            continue
        seen.add(real)
        out.append((label, real))
    for label, real in _extra_roots():
        if real in seen:
            continue
        seen.add(real)
        out.append((label, real))
    return out


def _roots_of(names) -> list[tuple[str, str]]:
    out = []
    for cfg_name in names:
        d = _dir_of(cfg_name)
        if d and os.path.isdir(d):
            label = next((lb for lb, nm in ROOT_ALIASES if nm == cfg_name), cfg_name)
            out.append((label, os.path.realpath(d)))
    return out


def _match_name(fn: str, name: str) -> bool:
    """收件箱里的文件名是「1723-abc-原名」，所以也要认后缀形式。"""
    return (fn == name or fn.endswith('-' + name) or fn.endswith('_' + name)
            or fn.endswith(' ' + name) or fn.endswith(name))


def _search_by_name(name: str, roots=None, max_files=4000, max_depth=2, max_hits=5) -> list[str]:
    """在指定目录里按文件名找；同名的取最近改过的。"""
    hits, scanned = [], 0
    for _, root in (roots if roots is not None else _named_roots()):
        base_depth = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath.rstrip(os.sep).count(os.sep) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            for fn in filenames:
                scanned += 1
                if scanned > max_files:
                    break
                if _match_name(fn, name):
                    hits.append(os.path.join(dirpath, fn))
            if scanned > max_files:
                break
        if scanned > max_files:
            break
    uniq = list(dict.fromkeys(hits))
    uniq.sort(key=lambda p: (os.path.getmtime(p) if os.path.exists(p) else 0), reverse=True)
    return uniq[:max_hits]


def _resolve_friendly(raw: str) -> str:
    """把「文档库/xx.docx」「xx.docx」猜成真实路径；猜不到返回空串。"""
    text = raw.replace('\\', '/').strip()
    while text.startswith('./'):
        text = text[2:]
    text = text.lstrip('/')
    if not text:
        return ''

    # 1) 「别名/相对路径」：上传/xx.docx、导出/报告.pdf、文档库/xx.pdf
    head, _, rest = text.partition('/')
    for label, cfg_name in ROOT_ALIASES:
        if head != label or not rest:
            continue
        d = _dir_of(cfg_name)
        if not d:
            continue
        cand = os.path.realpath(os.path.join(d, rest))
        if os.path.isfile(cand):
            return cand
        for hit in _search_by_name(os.path.basename(rest),
                                   roots=[(label, os.path.realpath(d))]):
            return os.path.realpath(hit)
    for label, root in _extra_roots():
        if head != label or not rest:
            continue
        cand = os.path.realpath(os.path.join(root, rest))
        if os.path.isfile(cand):
            return cand
        hits = _search_by_name(os.path.basename(rest), roots=[(label, root)])
        if hits:
            return os.path.realpath(hits[0])

    # 2) 纯文件名或相对路径：先在热目录里按真实路径试，再全量按名找
    for _, root in _roots_of(_HOT + _ARCHIVE):
        cand = os.path.realpath(os.path.join(root, text))
        if os.path.isfile(cand):
            return cand
    base = os.path.basename(text)
    # 3) 热目录（用户刚发的、刚导出的）
    hits = _search_by_name(base, roots=_roots_of(_HOT), max_files=2000, max_depth=2)
    if hits:
        return os.path.realpath(hits[0])
    # 4) 存量资料（浅层，避免 17G 全扫）
    hits = _search_by_name(base, roots=_roots_of(_ARCHIVE), max_files=6000, max_depth=1)
    if hits:
        return os.path.realpath(hits[0])
    # 5) 用户登记的对话助手资料文件夹（只进浅层查找，预算单独限住）
    hits = _search_by_name(base, roots=_extra_roots(), max_files=3000, max_depth=1)
    return os.path.realpath(hits[0]) if hits else ''


def _roots_hint() -> str:
    lines = ['可以读的目录：']
    for label, path in _named_roots():
        lines.append(f'  - {label}：{path}')
    lines.append('给我完整路径，或者只给文件名 / 「文档库/xxx.docx」这种，我会在上面这些目录里找。')
    return '\n'.join(lines)


def safe_path(path: str) -> str:
    """校验并归一化路径，越界直接拒绝；「文档库/xx.docx」「xx.docx」会先试着解析。"""
    if not path or not str(path).strip():
        raise ToolError('文件路径为空')
    raw = str(path).strip()
    p = os.path.realpath(os.path.expanduser(raw))
    roots = _allowed_roots()

    def inside(cand: str) -> bool:
        return any(cand == r or cand.startswith(r + os.sep) for r in roots)

    if not inside(p):
        # 只在「允许的目录里真的存在这个文件」时才改写路径，安全边界不动
        resolved = _resolve_friendly(raw)
        if resolved and inside(resolved):
            p = resolved
    if not inside(p):
        raise ToolError(f'路径不在可读范围内：{p}\n' + _roots_hint())
    if not os.path.exists(p):
        raise ToolError(f'文件不存在：{p}')
    if not os.path.isfile(p):
        raise ToolError(f'不是文件：{p}')
    ext = os.path.splitext(p)[1].lower()
    if ext not in ALLOWED_EXT:
        raise ToolError(f'不支持的文件类型 {ext}；支持：{", ".join(sorted(ALLOWED_EXT))}')
    return p


# --- 各格式提取 -----------------------------------------------------------

def _read_docx(path: str, max_chars: int) -> str:
    from docx import Document
    doc = Document(path)
    parts = []
    for para in doc.paragraphs:
        t = (para.text or '').strip()
        if not t:
            continue
        style = (para.style.name or '') if para.style else ''
        if style.lower().startswith('heading'):
            level = ''.join(ch for ch in style if ch.isdigit()) or '1'
            parts.append('#' * min(int(level), 6) + ' ' + t)
        else:
            parts.append(t)
    # 表格
    for ti, table in enumerate(doc.tables, 1):
        rows = []
        for row in table.rows:
            cells = [(c.text or '').strip().replace('\n', ' ') for c in row.cells]
            if any(cells):
                rows.append(' | '.join(cells))
        if rows:
            parts.append(f'[表 {ti}]\n' + '\n'.join(rows))
    return '\n\n'.join(parts)


def _read_pdf(path: str, max_chars: int, max_pages: int) -> str:
    import pdfplumber
    parts = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages[:max_pages], 1):
            txt = (page.extract_text() or '').strip()
            if txt:
                parts.append(f'--- 第 {i} 页 ---\n{txt}')
            if sum(len(x) for x in parts) > max_chars * 2:
                parts.append('（后续页面已省略）')
                break
    return '\n\n'.join(parts)


def _read_pptx(path: str, max_chars: int) -> str:
    from pptx import Presentation
    prs = Presentation(path)
    parts = []
    for i, slide in enumerate(prs.slides, 1):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = (shape.text_frame.text or '').strip()
                if t:
                    texts.append(t)
        if texts:
            parts.append(f'--- 第 {i} 页幻灯片 ---\n' + '\n'.join(texts))
    return '\n\n'.join(parts)


def _read_xlsx(path: str, max_chars: int, max_rows: int) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        rows = []
        for ri, row in enumerate(ws.iter_rows(values_only=True)):
            if ri >= max_rows:
                rows.append('…（超出显示行数）')
                break
            cells = ['' if v is None else str(v) for v in row]
            if any(c.strip() for c in cells):
                rows.append(' | '.join(cells))
        if rows:
            parts.append(f'--- 工作表：{ws.title} ---\n' + '\n'.join(rows))
    try:
        wb.close()
    except Exception:
        pass
    return '\n\n'.join(parts)


def _read_image(path: str) -> str:
    """图片读文字：手机拍照、截图、扫描件都走这里。

    IM 场景里用户最常做的就是「拍一张发过来」，模型本身没有视觉能力，
    所以要靠本机 OCR 把字抠出来。OCR 是 CPU 重活（单张 40-60 秒），
    因此这里先报进度，失败也要给出能执行下去的提示，而不是一句「不支持」。
    """
    size_bytes = os.path.getsize(path)
    size_mb = size_bytes / 1048576
    if size_mb > _MAX_IMAGE_MB:
        raise ToolError(f'图片 {size_mb:.1f}MB 超过 {_MAX_IMAGE_MB}MB，先压缩再读')
    if size_bytes < 1024:
        # 1KB 以下的图基本是纯色块/占位图，不会有字；别为它启一次 OCR（要几十秒）
        raise ToolError(
            f'图片只有 {size_bytes} 字节，太小了，里面没有可识别的文字。'
            '如果要我认字，发一张正常大小的截图或照片。')
    progress('正在识别图片里的文字（OCR，约 10-60 秒）')
    try:
        import ocr_engine
        text = ocr_engine.ocr_image(path) or ''
    except Exception as e:
        raise ToolError(f'图片识别失败（OCR 不可用）：{type(e).__name__}: {e}')
    if not text.strip():
        raise ToolError(
            '这张图里没识别出文字（可能是纯照片、图表或字太小）。\n'
            '图片本身已经存下来了；告诉我你想用它做什么（存进知识库？照着写一份？），我照样能办。')
    return text


def _read_text(path: str) -> str:
    for enc in ('utf-8', 'gbk', 'gb18030', 'latin-1'):
        try:
            with open(path, 'r', encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    with open(path, 'rb') as f:
        return f.read().decode('utf-8', 'replace')


@tool(
    name='doc_read',
    description=(
        '读取一份文档的正文内容。支持 Word(docx)、PDF、PPT(pptx)、Excel(xlsx)、'
        '纯文本/ Markdown，以及图片（png/jpg 等，用本机 OCR 认字，约 10-60 秒）。'
        '用户说「读一下这个文件」「总结这份文档」「看看这张图里写的什么」时用它。'
        'path 可以是完整路径，也可以是「文档库/xxx.docx」「导出/xxx.pdf」或只给文件名，'
        '我会在附件、上传、文档库、导出，以及文档管理里登记的「对话助手资料文件夹」里找。'
        '返回带结构的正文（标题层级、表格、分页），超长会自动截断。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'path': {'type': 'string', 'description': '文件路径'},
            'max_chars': {'type': 'integer', 'description': '最多返回多少字符，默认 12000', 'default': 12000},
            'max_pages': {'type': 'integer', 'description': 'PDF/PPT 最多读多少页，默认 50', 'default': 50},
            'max_rows': {'type': 'integer', 'description': 'Excel 每个工作表最多读多少行，默认 200', 'default': 200},
        },
        'required': ['path'],
    },
    permission=PERM_READ,
)
def doc_read(path: str, max_chars: int = 12000, max_pages: int = 50,
             max_rows: int = 200) -> str:
    p = safe_path(path)
    ext = os.path.splitext(p)[1].lower()
    mc = max(500, min(int(max_chars or 12000), 60000))
    mp = max(1, min(int(max_pages or 50), 300))
    mr = max(5, min(int(max_rows or 200), 2000))

    try:
        if ext == '.docx':
            text = _read_docx(p, mc)
        elif ext == '.pdf':
            text = _read_pdf(p, mc, mp)
        elif ext == '.pptx':
            text = _read_pptx(p, mc)
        elif ext == '.xlsx':
            text = _read_xlsx(p, mc, mr)
        elif ext in IMAGE_EXT:
            text = _read_image(p)
        elif ext in ('.txt', '.md', '.markdown', '.csv'):
            text = _read_text(p)
        else:
            raise ToolError(f'暂不支持 {ext} 格式的直接读取（老版 .doc/.xls 请先另存为新格式）')
    except ToolError:
        raise
    except Exception as e:
        raise ToolError(f'解析 {os.path.basename(p)} 失败：{type(e).__name__}: {e}')

    text = (text or '').strip()
    if not text:
        return f'文件 {os.path.basename(p)} 解析出来是空的（可能是扫描件或纯图片）。'

    truncated = len(text) > mc
    body = text[:mc]
    how = '（图片，OCR 识别）' if ext in IMAGE_EXT else ''
    head = (f'文件：{os.path.basename(p)}（{ext}，{os.path.getsize(p) / 1024:.0f} KB）{how}\n'
            f'正文长度：{len(text)} 字{"，已截断" if truncated else ""}\n'
            f'{"-" * 40}\n')
    tail = f'\n{"-" * 40}\n（正文已截断，只返回了前 {mc} 字）' if truncated else ''
    return head + body + tail
