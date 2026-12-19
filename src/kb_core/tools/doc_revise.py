# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_revise.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_revise.py — 改稿。

需求：传一份旧稿 + 一句要求（「改得更正式」「压缩到两页」「统一用第三人称」），
得到改好的稿子和一份能一眼看出改了什么的对比稿。

实现要点：
  1. 直接在原 docx 上改——保留原样式、页眉页脚、表格、图片。重新生成一份
     会把这些全丢掉。
  2. 按批送模型（每批若干段），返回「哪些段改成什么」。空段、超长段、表格
     不送，避免模型乱动结构。
  3. 对比稿用「原文 / 改后 / 说明」三列表格，改没改、为什么改一目了然。
"""
from __future__ import annotations

import json
import os
import re
import time

from kb_core import config, model_port
from kb_core.tools.doc_read import safe_path
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

EXPORT_DIR = config.KB_OUTPUT_ROOT   # Q-57：一处配置，测试用 RAG_EXPORT_DIR 指到临时目录

BATCH_PARAS = 8          # 每次送模型几段
MAX_PARAS = 200          # 一份稿子最多改多少段，防失控
MIN_PARA_LEN = 8         # 太短的段（编号、题头）不动

EDITOR_SYSTEM = (
    '你是一名资深文字编辑，负责按用户要求修改正式文稿。\n'
    '规则：\n'
    '1. 只改用户要求涉及的方面，不要顺手改无关内容。\n'
    '2. 保持原意、保持事实与数字不变（除非用户明确要求改）。\n'
    '3. 保持段落原有编号（如「一、」「（一）」）不动。\n'
    '4. 改后长度与原文相当，除非用户要求扩写或压缩。\n'
    '5. 不输出任何解释文字，只输出 JSON。'
)


def _json_block(text: str):
    if not text:
        return None
    t = text.strip()
    fence = re.search(r'```(?:json)?\s*(.+?)```', t, re.S)
    if fence:
        t = fence.group(1).strip()
    start, end = t.find('{'), t.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(t[start:end + 1])
    except json.JSONDecodeError:
        return None


def _load_paragraphs(path: str):
    """返回 (doc, [{idx, text, style}])，只保留有文字的正文段落。"""
    from docx import Document
    doc = Document(path)
    items = []
    for i, p in enumerate(doc.paragraphs):
        text = (p.text or '').strip()
        if len(text) < MIN_PARA_LEN:
            continue
        items.append({'idx': i, 'text': text,
                      'style': (p.style.name if p.style else '') or ''})
        if len(items) >= MAX_PARAS:
            break
    return doc, items


def _ask_batch(instruction: str, batch: list[dict], title: str) -> list[dict]:
    payload = [{'i': it['idx'], 'text': it['text']} for it in batch]
    user = (
        f'文稿标题：{title}\n'
        f'修改要求：{instruction}\n\n'
        f'以下是待修改的段落（i 是段落编号）：\n'
        f'{json.dumps(payload, ensure_ascii=False, indent=1)}\n\n'
        '对每个真正需要改的段落输出一条记录；不需要改的不要输出。\n'
        '输出 JSON：{"changes":[{"i": 段落编号, "new": "改后的文字", '
        '"why": "改了什么，12 字以内"}]}'
    )
    msg = model_port.chat_message(
        [{'role': 'system', 'content': EDITOR_SYSTEM},
         {'role': 'user', 'content': user}],
        temperature=0.25, max_tokens=3000, retries=2)
    data = _json_block((msg.get('content') or ''))
    if not isinstance(data, dict):
        return []
    out = []
    valid = {it['idx'] for it in batch}
    for c in data.get('changes') or []:
        if not isinstance(c, dict):
            continue
        try:
            idx = int(c.get('i'))
        except (TypeError, ValueError):
            continue
        new = str(c.get('new') or '').strip()
        if idx not in valid or not new:
            continue
        out.append({'i': idx, 'new': new,
                    'why': str(c.get('why') or '').strip()[:30]})
    return out


def _replace_paragraph_text(p, text: str):
    """保留段落样式，把文字换掉（整段替换，不动 pPr）。"""
    runs = p.runs
    if not runs:
        p.add_run(text)
        return
    first = runs[0]
    first.text = text
    for r in runs[1:]:
        r._element.getparent().remove(r._element)


def revise(path: str, instruction: str) -> dict:

    src = safe_path(path)
    ext = os.path.splitext(src)[1].lower()
    if ext != '.docx':
        raise ToolError(f'改稿目前只支持 .docx（收到 {ext}）。'
                        f'可以先另存为 docx，或让我读出来重写一份。')
    ins = (instruction or '').strip()
    if not ins:
        raise ToolError('请说明要怎么改（例如「改得更正式」「压缩三分之一」）')

    doc, paras = _load_paragraphs(src)
    if not paras:
        raise ToolError('这份文档没有可修改的正文段落')

    title = os.path.splitext(os.path.basename(src))[0]
    for p in doc.paragraphs[:6]:
        t = (p.text or '').strip()
        if 4 <= len(t) <= 40 and not re.match(r'^[一二三四五六七八九十\d]+[、.]', t):
            title = t
            break

    changes: list[dict] = []
    seen = set()
    batches = [paras[i:i + BATCH_PARAS] for i in range(0, len(paras), BATCH_PARAS)]
    for bi, batch in enumerate(batches, 1):
        try:
            got = _ask_batch(ins, batch, title)
        except Exception as e:  # noqa: BLE001 模型端口未配置或调用失败必须如实报错
            raise ToolError(
                f'模型调用失败，改稿没有完成：{type(e).__name__}: {e}') from e
        for c in got:
            if c['i'] in seen:
                continue
            seen.add(c['i'])
            changes.append(c)

    if not changes:
        return {'ok': True, 'path': src, 'changed': 0,
                'report': '按这条要求看，原稿不需要改动（或模型没给出有效修改）。'}

    by_idx = {it['idx']: it for it in paras}
    changes.sort(key=lambda c: c['i'])
    for c in changes:
        old = by_idx[c['i']]['text']
        c['old'] = old

    # 1) 改稿：在原文件副本上就地替换
    stamp = time.strftime('%Y%m%d_%H%M%S')
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', title).strip('. ') or '改稿'
    os.makedirs(EXPORT_DIR, exist_ok=True)
    revised_path = os.path.join(EXPORT_DIR, f'{base}_改稿_{stamp}.docx')
    for c in changes:
        p = doc.paragraphs[c['i']]
        _replace_paragraph_text(p, c['new'])
    doc.save(revised_path)

    # 2) 对比稿
    diff_path = os.path.join(EXPORT_DIR, f'{base}_对比稿_{stamp}.docx')
    _build_diff(diff_path, title, ins, changes)

    return {'ok': True, 'path': revised_path, 'diff_path': diff_path,
            'changed': len(changes), 'total_paras': len(paras),
            'report': (f'已按「{ins}」修改，共改动 {len(changes)}/{len(paras)} 段。\n'
                       f'改稿：{revised_path}\n'
                       f'对比稿：{diff_path}')}


def _build_diff(out_path: str, title: str, instruction: str,
                changes: list[dict]):
    from docx import Document
    from docx.shared import Cm, Pt, RGBColor

    from kb_core.tools.docx_kit import _shade_cell, set_run_font

    doc = Document()
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Cm(2.0)

    p = doc.add_paragraph()
    set_run_font(p.add_run(f'{title}｜改稿对比'), '微软雅黑', 16, bold=True)
    p2 = doc.add_paragraph()
    set_run_font(p2.add_run(f'修改要求：{instruction}　｜　改动 {len(changes)} 处'),
                 '微软雅黑', 10, color=RGBColor(0x66, 0x66, 0x66))

    table = doc.add_table(rows=1, cols=4)
    table.style = 'Table Grid'
    heads = ['序', '原文', '改后', '说明']
    widths = [30, 260, 260, 90]
    for i, h in enumerate(heads):
        cell = table.rows[0].cells[i]
        cell.text = ''
        set_run_font(cell.paragraphs[0].add_run(h), '微软雅黑', 10, bold=True)
        _shade_cell(cell)

    for n, c in enumerate(changes, 1):
        row = table.add_row().cells
        set_run_font(row[0].paragraphs[0].add_run(str(n)), '微软雅黑', 9)
        set_run_font(row[1].paragraphs[0].add_run(c.get('old') or ''),
                     '微软雅黑', 9, color=RGBColor(0x99, 0x33, 0x33))
        set_run_font(row[2].paragraphs[0].add_run(c.get('new') or ''),
                     '微软雅黑', 9, color=RGBColor(0x1F, 0x4E, 0x79))
        set_run_font(row[3].paragraphs[0].add_run(c.get('why') or ''),
                     '微软雅黑', 8, color=RGBColor(0x66, 0x66, 0x66))

    for row in table.rows:
        for i, w in enumerate(widths):
            try:
                row.cells[i].width = Pt(w)
            except Exception:
                pass

    doc.save(out_path)


@tool(
    name='doc_revise',
    description=(
        '按指令修改一份已有的 Word 文档，输出「改稿」和「对比稿」两个文件。'
        '用户说「这份稿子帮我改改」「改得更正式些」「压缩一下」「统一措辞」时用它。'
        '会保留原文档的样式、页眉页脚、表格和图片，只改正文文字。'
        '不传 path 时，默认改当前会话里最近上传/生成的那份文档。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'path': {'type': 'string', 'description': '要改的 docx 路径'},
            'instruction': {'type': 'string', 'description': '怎么改，一句话说清要求'},
        },
        'required': ['path', 'instruction'],
    },
    permission=PERM_WRITE,
    timeout=600,
)
def doc_revise(path: str, instruction: str) -> str:
    res = revise(path, instruction)
    if res.get('changed', 0) == 0:
        return res.get('report') or '没有改动'
    return res['report']
