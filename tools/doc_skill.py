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

import config
from tools.registry import tool, PERM_READ

SKILLS_DIR = os.path.join(config.BASE, 'skills')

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


def _load_all() -> dict[str, dict]:
    out = {}
    try:
        names = sorted(os.listdir(SKILLS_DIR))
    except OSError:
        return out
    for n in names:
        if not n.endswith('.md'):
            continue
        path = os.path.join(SKILLS_DIR, n)
        try:
            with open(path, encoding='utf-8') as f:
                text = f.read()
        except OSError:
            continue
        meta = _parse_meta(text)
        sid = meta.get('id') or os.path.splitext(n)[0]
        body = _FM.sub('', text, count=1).strip()
        out[sid] = {'id': sid, 'path': path, 'meta': meta, 'body': body,
                    'name': meta.get('name') or sid,
                    'summary': meta.get('summary') or '',
                    'doctype': meta.get('doctype') or '',
                    'triggers': meta.get('triggers') or []}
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
    path = os.path.join(config.BASE, 'writing', 'rules', 'master-style.md')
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
    name='doc_skill_list',
    description=(
        '列出写作技能库：每个文种「怎么写才内行」的完整打法（骨架、条款写法、'
        '易错点、自检清单）。写正式文稿前先看有没有对应技能。'
    ),
    parameters={'type': 'object', 'properties': {}},
    permission=PERM_READ,
)
def doc_skill_list() -> str:
    lines = _index_lines()
    if not lines:
        return '技能库为空（skills/ 目录下没有 .md）。'
    return ('写作技能库（用 doc_skill_read 取全文）：\n' + '\n'.join(lines)
            + '\n\n示例：doc_skill_read("zhidu") 取「制度起草」全文。')


@tool(
    name='doc_skill_read',
    description=(
        '读取一个写作技能的完整内容。skill_id 来自 doc_skill_list，'
        '如 zhidu（制度）、fangan（方案）、zhaobiao（招标文件）、guifan（技术规范）、'
        'gongwen（公文）、biaoshu（投标）、jishu-wendang（技术文档）、lunwen（论文）。'
        '写之前读一遍，按里面的骨架和写法组织，别自己发明结构。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'skill_id': {'type': 'string', 'description': '技能 id'},
        },
        'required': ['skill_id'],
    },
    permission=PERM_READ,
)
def doc_skill_read(skill_id: str) -> str:
    all_skills = _load_all()
    sid = (skill_id or '').strip()
    s = all_skills.get(sid)
    if not s:
        for k, v in all_skills.items():
            if sid and (sid in v['name'] or sid in v['triggers']):
                s = v
                break
    if not s:
        return (f'没有「{sid}」这个技能。可用：' + '、'.join(sorted(all_skills))
                + '。用 doc_skill_list 看每个技能讲什么。')
    return f'# {s["name"]}\n\n{s["body"]}'
