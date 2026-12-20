# 由 scripts/extract_kb_core.py 从 rag-stack/tools/doc_skill.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/doc_skill.py — 写作技能库（相当于 DSH 的 skill）。

一个技能 = 一个文种「怎么写才像内行」的完整打法：骨架、条款写法、范式、
易错点、自检清单。写的时候按需加载，不是常驻上下文。

和 doc_rules 的分工：
    doc_rules  是「规范」——国标、格式、数字用法，事实性条文
    doc_skill  是「打法」——怎么组织、怎么下笔、怎么避坑，经验性知识
"""
from __future__ import annotations

import os
import re

from kb_core import config
from kb_core.tools.registry import PERM_READ, tool

SKILLS_DIR = config.KB_BUILTIN_SKILLS_DIR

_FM = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.S)


def _parse_meta(text: str) -> dict:
    m = _FM.match(text or '')
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        v = v.strip()
        if k.strip() == 'triggers':
            meta['triggers'] = [x.strip() for x in re.split(r'[,，]', v) if x.strip()]
        else:
            meta[k.strip()] = v
    return meta


def _load_all(*, include_disabled: bool = False) -> dict[str, dict]:
    """统一从 agent.skills 取（内置 + 用户目录，尊重开关）。"""
    from kb_core import skills as SK
    out = {}
    for sid, s in SK.all_skills(include_disabled=include_disabled).items():
        out[sid] = {'id': sid, 'path': s['path'], 'meta': {}, 'body': s['body'],
                    'name': s['name'], 'summary': s['summary'],
                    'doctype': s.get('doctype') or s.get('kind') or '',
                    'triggers': s['triggers'],
                    'enabled': s.get('enabled', True)}
    return out


def skill_text(skill_id: str, limit: int = 6000) -> str:
    """给内部调用（长文档编排）用：取一个技能的正文。"""
    s = _load_all().get((skill_id or '').strip())
    return (s['body'] if s else '')[:limit]


def skill_for_doctype(doc_type: str) -> str:
    """按文种找对应技能，返回正文（找不到返回空串）。"""
    if not doc_type:
        return ''
    for s in _load_all().values():
        if s['doctype'] == doc_type:
            return s['body'][:6000]
    return ''


def master_style(limit: int = 7000) -> str:
    """取「大师范」写法标准（反例/正例对照）。写正式文稿时注入写作提示。

    这是最能拉开差距的一份材料：模型缺的不是词汇量，是「一句话里必须
    有主体、动作、时限、留痕」这个意识。对照表比抽象要求管用得多。
    """
    path = os.path.join(config.KB_WRITING_RULES_DIR, 'master-style.md')
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()[:limit]
    except OSError:
        return ''


def _index_lines() -> list[str]:
    lines = []
    for s in sorted(_load_all().values(), key=lambda x: x['id']):
        trig = '、'.join(s['triggers'][:5])
        lines.append(f'- {s["id"]}：{s["name"]}——{s["summary"]}'
                     + (f'（适用：{trig}）' if trig else ''))
    return lines


@tool(
    name='skill_list',
    description=(
        '列出技能库：每类活「怎么做才内行」的完整打法（骨架、写法、易错点、自检清单），'
        '以及这个技能在什么情况下用。拿不准该读哪个时先看它；系统提示里也有常驻索引。'
    ),
    parameters={'type': 'object', 'properties': {}},
    permission=PERM_READ,
)
def skill_list() -> str:
    lines = _index_lines()
    if not lines:
        return '技能库为空（skills/ 目录下没有 .md）。'
    return ('技能库（用 skill_load(id) 取全文；已关闭的技能不在列表里）：\n' + '\n'.join(lines)
            + '\n\n示例：skill_load("zhidu") 取「制度起草」全文。')


@tool(
    name='skill_load',
    description=(
        '读取一个技能的完整内容（骨架 + 条款/段落写法 + 易错点 + 自检清单）。'
        'skill_id 用在系统提示「可用技能」里看到的 id，或 skill_list 查。'
        '写正式文稿、做 PPT/台账、质检、改稿之前读一遍，按里面的骨架组织，别自己发明结构。'
        '本轮已自动注入的技能不必再读。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'skill_id': {'type': 'string', 'description': '技能 id，如 zhidu'},
        },
        'required': ['skill_id'],
    },
    permission=PERM_READ,
)
def skill_load(skill_id: str) -> str:
    from kb_core import skills as SK
    s = SK.get((skill_id or '').strip(), include_disabled=True)
    if not s:
        return (f'没有「{(skill_id or "").strip()}」这个技能。可用：'
                + '、'.join(sorted(SK.all_skills())) + '。用 skill_list 看每个技能讲什么。')
    if not s.get('enabled', True):
        return (f'技能「{s["name"]}」当前是关闭状态（用户在设置里关掉了），不要按它写。'
                f'可用的有：' + '、'.join(sorted(SK.all_skills())) + '。')
    SK.log(f'load skill={s["id"]} by=tool chars={len(s["body"])}')
    out = f'# {s["name"]}\n\n{s["body"]}'
    files = s.get('files') or []
    if files:
        listing = '\n'.join(f'- {f["path"]}（{max(1, f["bytes"] // 1024)} KB）' for f in files[:40])
        out += (f'\n\n## 这个技能是「包」，带 {len(files)} 个附件\n{listing}\n\n'
                f'要看书里的细节，用 skill_read_file(skill_id="{s["id"]}", path="上面某个路径") 读。')
    return out


@tool(
    name='skill_read_file',
    description=(
        '读技能包里的一个章节/附录文件（md/txt/csv）。技能用 skill_load 读到的正文里，'
        '末尾会列出包内文件；要核对具体例子、术语表、原书章节细节时读它。'
        '不要一次读很多个，按需要的那一章读。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'skill_id': {'type': 'string', 'description': '技能 id'},
            'path': {'type': 'string', 'description': '包内相对路径，如 chapters/ch01.md'},
        },
        'required': ['skill_id', 'path'],
    },
    permission=PERM_READ,
)
def skill_read_file(skill_id: str, path: str) -> str:
    from kb_core import skills as SK
    s = SK.get((skill_id or '').strip(), include_disabled=True)
    if not s:
        return f'没有「{(skill_id or "").strip()}」这个技能。'
    if not s.get('package'):
        return f'「{s["name"]}」是单文件技能，没有附件可读。'
    body = SK.resource_text(s['id'], path)
    if not body:
        avail = '、'.join(f['path'] for f in (s.get('files') or [])[:20])
        return f'读不到「{path}」。包里有：{avail}'
    return f'# {s["name"]} / {path}\n\n{body}'
