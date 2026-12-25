# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_write.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_write.py — 把结构化内容写成 Word 文档。

设计取舍：
  模型只负责「写什么」——标题、层级、段落、列表、表格；
  「怎么排」交给 docx_kit，排版才稳定，不同的文档长得一致。

支持：
  - 封面（标题/副标题/文号/单位/日期，单独一节，无页码）
  - 自动目录（TOC 域，Word 打开提示更新即得真目录；不更新也有文字版章节清单）
  - 页眉（可给一个抬头）、页脚「第 X 页 共 Y 页」
  - 四套版式预设：default / gongwen（公文）/ bid（标书）/ promo（对外介绍）
  - 中文编号自动推断层级（「一、」→1 级，「（一）」→2 级，「1.1」→2 级）
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config
from kb_core.tools.docx_kit import DocBuilder, safe_filename
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录


def _normalize_sections(sections) -> list[dict]:
    """把模型给的章节列表收敛成统一结构。"""
    out = []
    for sec in sections or []:
        if isinstance(sec, str):
            sec = {'heading': sec}
        if not isinstance(sec, dict):
            continue
        heading = str(sec.get('heading') or sec.get('title') or '').strip()
        # 模型常把「表 1 重点任务清单要素」当成章节标题传进来，结果目录里多一行、
        # 正文里还和表格标题重复一次（2026-12-06 实测一份通知里出现两遍）。
        # 表号/图号开头的一律当表题处理，不当标题。
        caption_only = ''
        if re.match(r'^(表|图)\s*[0-9一二三四五六七八九十]', heading):
            caption_only, heading = heading, ''
        # 「正文」「通知正文」不是章节名，放进目录很难看
        if heading in ('正文', '通知正文', '文件正文', '本文正文'):
            heading = ''
        paras = sec.get('paragraphs') or sec.get('content') or []
        if isinstance(paras, str):
            paras = [p for p in re.split(r'\n{2,}', paras) if p.strip()]
        bullets = sec.get('bullets') or sec.get('items') or []
        if isinstance(bullets, str):
            bullets = [bullets]
        table = sec.get('table')
        # 图：支持单个 dict 或列表，每项 {path, caption, width_cm}
        images = sec.get('image') or sec.get('images') or None
        if isinstance(images, dict):
            images = [images]
        images = [i for i in (images or []) if isinstance(i, dict) and i.get('path')]
        if caption_only and isinstance(table, dict) and not table.get('caption'):
            table = dict(table, caption=caption_only)
        if not heading and not paras and not bullets and not table and not images:
            continue
        try:
            level = int(sec.get('level') or 0)
        except (TypeError, ValueError):
            level = 0
        if level <= 0:
            level = 1
        out.append({
            'heading': heading,
            'level': max(1, min(level, 3)),
            'paragraphs': [str(p).strip() for p in paras if str(p).strip()],
            'bullets': [str(b).strip() for b in bullets if str(b).strip()],
            'table': table if isinstance(table, dict) else None,
            'images': images,
        })
    return out


def build_document(title: str, sections: list, *, subtitle: str = '',
                   author: str = '', date_text: str = '', doc_no: str = '',
                   style: str | None = None, toc: bool = True,
                   cover: bool = True, header_text: str = '',
                   page_numbers: bool = True, lead: str = '',
                   recipient: str = '') -> tuple[str, int]:
    """真正的构建逻辑，改稿/模板/长文档都复用它。返回 (文本摘要, 章节数)。"""
    secs = _normalize_sections(sections)
    if not secs and not lead:
        raise ToolError('没有可写的内容：sections 为空')

    b = DocBuilder(style)
    if subtitle and doc_no and subtitle.strip() == doc_no.strip():
        subtitle = ''             # 模型把文号又写进副标题，封面会印两遍
    if cover and cover is not False:
        b.cover(title=title, subtitle=subtitle, author=author,
                date_text=date_text, doc_no=doc_no)
    else:
        b.begin_body()
        # 没有封面时标题直接放正文顶部
        p = b.doc.add_paragraph()
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        from kb_core.tools.docx_kit import set_run_font
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(14)
        set_run_font(p.add_run(title.strip()), b.cfg['font_cover'],
                     b.cfg.get('size_title') or b.cfg['size_h1'] + 8,
                     bold=b.cfg.get('title_bold', True),
                     color=b.cfg.get('title_color'))

    if recipient and recipient.strip():
        b.recipient(recipient.strip())
    if lead and lead.strip():
        b.para(lead.strip())

    # 先把标题登记进目录（目录页要排在正文前，所以先扫一遍标题）
    for s in secs:
        if s['heading']:
            b._heading_texts.append((s['level'], s['heading']))

    if toc and len(secs) >= 3:
        b.toc()
    else:
        b._heading_texts.clear()

    for s in secs:
        cap = str((s.get('table') or {}).get('caption') or '').strip()
        cap_key = re.sub(r'\s+', '', cap)
        if s['heading']:
            b.heading(s['heading'], s['level'])
        for para in s['paragraphs']:
            if cap_key and re.sub(r'\s+', '', para.strip()) == cap_key:
                continue          # 表题已经在表格上方排过，正文别再重复一遍
            if para.startswith('- '):
                b.bullets([para[2:].strip()])
            elif re.match(r'^\d+[.、]\s*', para) and len(para) < 120:
                b.bullets([re.sub(r'^\d+[.、]\s*', '', para)], ordered=True)
            else:
                b.para(para)
        if s['bullets']:
            b.bullets(s['bullets'])
        if s['table']:
            b.table(s['table'].get('columns') or [], s['table'].get('rows') or [],
                    caption=str(s['table'].get('caption') or ''))
        for img in (s.get('images') or []):
            b.figure(str(img.get('path') or ''),
                     caption=str(img.get('caption') or ''),
                     width_cm=img.get('width_cm') or None)

    if author and author.strip() and not cover:
        b.sign_off(author, date_text)

    # 没有封面时标题已经在正文顶部，页眉就不再重复标题
    b.finish(header_text=header_text or (title if cover else ''),
             page_numbers=page_numbers)
    return b, len(secs)


# 模型经常自己把日期写进文件名（「关于XX的通知_20261205」），再拼一次时间戳
# 就成了「..._20261205_20261205_172606」。这里先把尾部日期剥掉，只留一个时间戳。
# 只剥看起来像公历日期的尾部（19xx/20xx + 8 位）；随便 8 位数字或十六进制
# 片段（例如 host-tool-real-04037880 里的随机数）不能被误当成日期。
_TAIL_DATE_RE = re.compile(r'[-_ ]?(?:19|20)\d{6}(?:[-_ ]\d{4,6})?$')


def save_document(builder, title: str, filename: str = '') -> str:
    os.makedirs(EXPORT_DIR, exist_ok=True)
    base = safe_filename(filename or title)
    stripped = base
    while True:                      # 可能粘了两层日期，循环剥干净
        nxt = _TAIL_DATE_RE.sub('', stripped).strip(' -_')
        if not nxt or nxt == stripped:
            break
        stripped = nxt
    if stripped:
        base = stripped
    out = os.path.join(EXPORT_DIR, f'{base}_{time.strftime("%Y%m%d_%H%M%S")}.docx')
    builder.save(out)
    return out


@tool(
    name='doc_write',
    description=(
        '把内容写成一份 Word 文档并保存到 export 目录，返回文件路径。'
        '参数 sections 是章节数组，每项 {heading, level, paragraphs, bullets, table}：\n'
        '  heading   章节标题\n'
        '  level     层级 1/2/3，默认 1\n'
        '  paragraphs 段落文字数组（正文，会自动首行缩进）\n'
        '  bullets   项目符号数组，可省略\n'
        '  table     可选表格 {columns:[...], rows:[[...]], caption:"表标题"}\n'
        '会自动生成封面、目录、页眉页码。style 可选 default/gongwen/bid/promo。'
        '写方案、报告、通知、标准、总结这类正式文稿时用它。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'title': {'type': 'string', 'description': '文档主标题'},
            'sections': {
                'type': 'array',
                'description': '章节列表',
                'items': {
                    'type': 'object',
                    'properties': {
                        'heading': {'type': 'string', 'description': '章节标题'},
                        'level': {'type': 'integer', 'description': '层级，默认 1'},
                        'paragraphs': {
                            'type': 'array',
                            'description': '正文段落',
                            'items': {'type': 'string'},
                        },
                        'bullets': {
                            'type': 'array',
                            'description': '项目符号列表',
                            'items': {'type': 'string'},
                        },
                        'table': {
                            'type': 'object',
                            'description': '表格 {columns, rows, caption}',
                            'properties': {
                                'columns': {'type': 'array', 'items': {'type': 'string'}},
                                'rows': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}},
                                'caption': {'type': 'string'},
                            },
                        },
                    },
                    'required': ['heading'],
                },
            },
            'subtitle': {'type': 'string', 'description': '副标题', 'default': ''},
            'author': {'type': 'string', 'description': '落款单位/作者', 'default': ''},
            'date_text': {'type': 'string', 'description': '成文日期，如 2026年12月5日', 'default': ''},
            'doc_no': {'type': 'string', 'description': '文号，如 X办发〔2026〕12号', 'default': ''},
            'recipient': {'type': 'string', 'description': '主送机关（公文标题下顶格），如「各生产单位：」', 'default': ''},
            'style': {'type': 'string', 'description': '版式：default/gongwen/bid/promo', 'default': 'default'},
            'toc': {'type': 'boolean', 'description': '是否生成目录，默认 true', 'default': True},
            'cover': {'type': 'boolean', 'description': '是否生成封面，默认 true', 'default': True},
            'header_text': {'type': 'string', 'description': '页眉文字，省略用标题', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名，省略用标题', 'default': ''},
        },
        'required': ['title', 'sections'],
    },
    permission=PERM_WRITE,
)
def doc_write(title: str, sections: list, subtitle: str = '', author: str = '',
              date_text: str = '', doc_no: str = '', style: str = 'default',
              toc: bool = True, cover: bool = True, header_text: str = '',
              filename: str = '', recipient: str = '') -> str:
    if not title or not str(title).strip():
        raise ToolError('缺少文档标题')
    if not isinstance(sections, list) or not sections:
        raise ToolError('sections 必须是非空数组，至少给一个章节')

    # 落款、日期、文号没给就用单位长期记忆里的（Q-13）：用户交代过一次，
    # 就不该每次生成都出现「××公司」或者空着落款。
    try:
        from kb_core import profile as _P
        d = _P.defaults(author=author, date_text=date_text, doc_no=doc_no)
        author, date_text, doc_no = d['author'], d['date_text'], d['doc_no']
    except Exception:  # noqa: BLE001 没配置就照旧
        pass

    builder, written = build_document(
        str(title).strip(), sections, subtitle=subtitle, author=author,
        date_text=date_text, doc_no=doc_no, style=style, toc=toc,
        cover=cover, header_text=header_text, recipient=recipient)
    out = save_document(builder, title, filename)
    size_kb = os.path.getsize(out) / 1024
    heads = sum(1 for s in _normalize_sections(sections) if s['heading'])
    return (f'已生成 Word 文档：{out}\n'
            f'标题：{title}｜章节：{heads} 个｜大小：{size_kb:.0f} KB\n'
            f'打开后如提示「更新域」，选「是」即可生成带页码的目录。')
