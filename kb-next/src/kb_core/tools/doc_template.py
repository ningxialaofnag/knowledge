# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_template.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_template.py — 文档模板库。

模板不是「样式文件」，是「写作骨架」：
  - 章节该有哪些（outline）
  - 每章写什么、写多长（guide / words）
  - 用哪套版式（style）

模型拿到骨架后逐章填内容，长文档才不会跑题、不会漏章节。
样式母版（docx）归 docx_kit 的 PRESETS 管，这里只管结构。
"""
from __future__ import annotations

import json
import os

from kb_core import config
from kb_core.tools.registry import PERM_READ, PERM_WRITE, ToolError, tool

TPL_DIR = getattr(config, 'AGENT_DOC_TEMPLATES',
                  config.KB_DOC_TEMPLATES_DIR)

_cache: dict[str, dict] = {}
_cache_sig: tuple = ()


def _signature():
    try:
        entries = sorted(
            (n, os.path.getmtime(os.path.join(TPL_DIR, n)))
            for n in os.listdir(TPL_DIR) if n.endswith('.json')
        )
        return tuple(entries)
    except OSError:
        return ()


def load_templates(force: bool = False) -> dict[str, dict]:
    global _cache, _cache_sig
    sig = _signature()
    if not force and _cache and sig == _cache_sig:
        return _cache
    out: dict[str, dict] = {}
    try:
        names = sorted(n for n in os.listdir(TPL_DIR) if n.endswith('.json'))
    except OSError:
        names = []
    for n in names:
        path = os.path.join(TPL_DIR, n)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            continue
        tid = str(data.get('id') or os.path.splitext(n)[0])
        data['id'] = tid
        data.setdefault('name', tid)
        data.setdefault('aliases', [])
        data.setdefault('outline', [])
        out[tid] = data
    _cache, _cache_sig = out, sig
    return out


def find_template(name: str) -> dict | None:
    """按 id / 名称 / 别名 / 模糊包含 找模板。"""
    if not name:
        return None
    key = str(name).strip().lower()
    tpls = load_templates()
    if key in tpls:
        return tpls[key]
    for t in tpls.values():
        cands = [str(t.get('id', '')), str(t.get('name', ''))] + \
                [str(a) for a in (t.get('aliases') or [])]
        if any(key == c.lower() for c in cands if c):
            return t
    for t in tpls.values():
        cands = [str(t.get('name', ''))] + [str(a) for a in (t.get('aliases') or [])]
        if any(c and (c in key or key in c.lower()) for c in cands):
            return t
    return None


def outline_text(tpl: dict, with_guide: bool = True) -> str:
    lines = []
    for i, sec in enumerate(tpl.get('outline') or [], 1):
        head = str(sec.get('heading') or '').strip()
        if not head:
            continue
        indent = '  ' * (max(1, int(sec.get('level') or 1)) - 1)
        words = sec.get('words')
        suffix = f'（约 {words} 字）' if words else ''
        lines.append(f'{indent}{head}{suffix}')
        if with_guide and sec.get('guide'):
            lines.append(f'{indent}   › {sec["guide"]}')
    return '\n'.join(lines)


@tool(
    name='doc_template_list',
    description=(
        '列出可用的文档模板（方案、制度、技术规范、标准、招标文件、投标文件、公文、报告）。'
        '用户要写正式文稿但没说结构时，先看这里有没有对口模板。'
    ),
    parameters={'type': 'object', 'properties': {}},
    permission=PERM_READ,
)
def doc_template_list() -> str:
    tpls = load_templates(force=True)
    if not tpls:
        return '模板库为空。'
    lines = [f'共 {len(tpls)} 套模板：', '']
    for t in tpls.values():
        heads = [str(s.get('heading')) for s in (t.get('outline') or []) if s.get('heading')]
        lines.append(f'· {t["id"]}｜{t["name"]}：{t.get("description", "")}')
        lines.append(f'  章节：{" / ".join(heads[:8])}{" …" if len(heads) > 8 else ""}')
    return '\n'.join(lines)


@tool(
    name='doc_template_outline',
    description=(
        '取一套模板的章节骨架和每章写作要点。'
        '写长文档前先调它拿到骨架，再逐章填内容，这样不会漏章节、不会跑题。'
        'name 可以是 id（fangan/zhidu/guifan/biaozhun/zhaobiao/biaoshu/gongwen/baogao）或中文名（方案/制度/技术规范/招标文件/通知/总结）。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'name': {'type': 'string', 'description': '模板 id 或中文名'},
        },
        'required': ['name'],
    },
    permission=PERM_READ,
)
def doc_template_outline(name: str) -> str:
    tpl = find_template(name)
    if tpl is None:
        avail = '、'.join(f'{t["id"]}({t["name"]})' for t in load_templates().values())
        raise ToolError(f'没有找到模板「{name}」。可用：{avail}')
    head = (f'模板：{tpl["name"]}（{tpl["id"]}）\n'
            f'用途：{tpl.get("description", "")}\n'
            f'版式：{tpl.get("style", "default")}｜'
            f'封面：{"有" if tpl.get("cover", True) else "无"}｜'
            f'目录：{"有" if tpl.get("toc", True) else "无"}\n')
    note = tpl.get('notes')
    body = outline_text(tpl, with_guide=True)
    tail = ''
    if note:
        tail = f'\n\n格式提示：{note}'
    return head + '\n章节骨架（› 后是该章的写作要点）：\n' + body + tail


@tool(
    name='doc_from_template',
    description=(
        '按模板骨架生成 Word 文档。先调 doc_template_outline 拿骨架，'
        '再把每章内容按 {heading: [段落...]} 传进来，缺的章节会留占位提示。'
        '比直接 doc_write 更省事，且保证章节齐全、层级正确。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'template': {'type': 'string', 'description': '模板 id 或中文名'},
            'title': {'type': 'string', 'description': '文档标题'},
            'contents': {
                'type': 'object',
                'description': '章节内容 {"章节标题": ["段落1","段落2"]}；标题要和模板骨架一致',
            },
            'subtitle': {'type': 'string', 'description': '副标题', 'default': ''},
            'author': {'type': 'string', 'description': '落款单位', 'default': ''},
            'date_text': {'type': 'string', 'description': '成文日期', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名', 'default': ''},
        },
        'required': ['template', 'title'],
    },
    permission=PERM_WRITE,
)
def doc_from_template(template: str, title: str, contents: dict | None = None,
                      subtitle: str = '', author: str = '', date_text: str = '',
                      filename: str = '') -> str:
    tpl = find_template(template)
    if tpl is None:
        avail = '、'.join(f'{t["id"]}({t["name"]})' for t in load_templates().values())
        raise ToolError(f'没有找到模板「{template}」。可用：{avail}')
    if not title or not str(title).strip():
        raise ToolError('缺少文档标题')

    contents = contents or {}
    if not isinstance(contents, dict):
        raise ToolError('contents 必须是对象 {"章节标题": ["段落"]}')

    sections = []
    missing = []
    for sec in tpl.get('outline') or []:
        head = str(sec.get('heading') or '').strip()
        if not head:
            continue
        val = contents.get(head)
        if val is None:
            # 容错：允许用去空格/去编号的标题匹配
            for k, v in contents.items():
                if str(k).strip().replace(' ', '') == head.replace(' ', ''):
                    val = v
                    break
        if isinstance(val, str):
            val = [val]
        paras = [str(p).strip() for p in (val or []) if str(p).strip()]
        if not paras:
            missing.append(head)
            paras = [f'（待补充：{sec.get("guide", "本章内容")}）']
        item = {'heading': head, 'level': int(sec.get('level') or 1),
                'paragraphs': paras}
        if sec.get('table'):
            item['table'] = sec['table']
        sections.append(item)

    from kb_core.tools.doc_write import build_document, save_document
    builder, _ = build_document(
        str(title).strip(), sections, subtitle=subtitle, author=author,
        date_text=date_text, style=tpl.get('style', 'default'),
        toc=bool(tpl.get('toc', True)), cover=bool(tpl.get('cover', True)))
    out = save_document(builder, title, filename)
    msg = f'已按模板「{tpl["name"]}」生成：{out}'
    if missing:
        msg += f'\n以下章节没有给内容，已留占位：{"、".join(missing)}'
    return msg
