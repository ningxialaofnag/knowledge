# 由 scripts/extract_kb_core.py 从 rag-stack/tools/profile.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/profile.py — 单位长期记忆的读写工具（Q-13）。

用户说「我们单位叫××，落款就写××」时，模型调 profile_set 记下来；
之后每轮系统提示里都带着这段信息，不用再重说。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kb_core import profile as P  # noqa: E402
from kb_core.tools.registry import PERM_READ, PERM_WRITE, ToolError, tool  # noqa: E402


@tool(
    name='profile_set',
    description=(
        '记住本单位的固定信息（只记一次，以后自动生效）：单位全称/简称、发文字号前缀、'
        '默认落款、归口部门、联系人电话、文风偏好、标准用语、常用引用标准、禁用词。'
        '用户说「我们单位叫××」「以后落款用××」「文号是××」时调用。'
        '传空字符串表示删掉该条。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'org_full': {'type': 'string', 'description': '单位全称', 'default': ''},
            'org_short': {'type': 'string', 'description': '单位简称', 'default': ''},
            'doc_prefix': {'type': 'string', 'description': '发文字号前缀，如 国电电力〔2026〕', 'default': ''},
            'author': {'type': 'string', 'description': '默认落款单位', 'default': ''},
            'department': {'type': 'string', 'description': '归口主责部门', 'default': ''},
            'contact': {'type': 'string', 'description': '联系人', 'default': ''},
            'phone': {'type': 'string', 'description': '联系电话', 'default': ''},
            'style': {'type': 'string', 'description': '文风偏好', 'default': ''},
            'terms': {'type': 'string', 'description': '标准用语，如「巡检机器人=智能巡检机器人」或「统一用『智能巡检机器人』」', 'default': ''},
            'standards': {'type': 'string', 'description': '常用引用标准号', 'default': ''},
            'banned': {'type': 'string', 'description': '禁用词', 'default': ''},
            'replace': {'type': 'boolean', 'description': 'true=先清空再写（默认合并）', 'default': False},
        },
    },
    permission=PERM_WRITE,
    timeout=30,
)
def profile_set(org_full: str = '', org_short: str = '', doc_prefix: str = '',
                author: str = '', department: str = '', contact: str = '',
                phone: str = '', style: str = '', terms: str = '',
                standards: str = '', banned: str = '',
                replace: bool = False) -> str:
    patch = {k: v for k, v in {
        'org_full': org_full, 'org_short': org_short, 'doc_prefix': doc_prefix,
        'author': author, 'department': department, 'contact': contact,
        'phone': phone, 'style': style, 'terms': terms,
        'standards': standards, 'banned': banned,
    }.items() if str(v).strip()}
    if not patch and not replace:
        raise ToolError('没有要记的内容：至少给一项（如 org_full="××有限公司"）')
    P.save(patch, replace=replace)
    return '已记住：' + P.summary() + '\n（以后写文件会直接套用，不用再说一次）'


@tool(
    name='profile_get',
    description='查看已记住的本单位固定信息（单位全称/落款/文号/文风/标准用语等）。'
                '写公文前想确认落款用哪个名字时先看这里，不要问用户。',
    parameters={'type': 'object', 'properties': {}},
    permission=PERM_READ,
    timeout=15,
)
def profile_get() -> dict:
    p = P.load()
    return {'profile': p, 'summary': P.summary(),
            'note': P.prompt_block() or '（还没有配置；用户给出单位信息时用 profile_set 记一次）'}
