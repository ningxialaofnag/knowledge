# 由 scripts/extract_kb_core.py 从 rag-stack/tools/kb_ingest.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/kb_ingest.py — 让模型主动把内容存进知识库。

两个来源：
  1. 用户说「把刚才这个结论存起来」→ 模型调 kb_ingest 存一段文字
  2. IM 通道收到的附件 → 走 attachments 落盘后由后台任务入库

第 3 步只迁落盘与排队信号；内容解析/向量化 worker 后由产品层接入。
"""
from __future__ import annotations

import os
import re
import time

from kb_core import config
from kb_core.tools.registry import PERM_WRITE, ToolError, tool

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# 过程产物不进知识库（用户 2026-12-08 定）：只收定稿正文。
# 收进去会被下一轮当「过往定稿」召回，系统开始引用自己的过程输出。
_ARTIFACT = re.compile(r'审稿|复核|核查表|疑点清单|素材索引|运行报表|自检报告|流水线')


def _safe_name(name: str, default: str = '未命名') -> str:
    n = _BAD.sub('_', (name or '').strip()).strip('. ')
    return (n or default)[:80]


@tool(
    name='kb_ingest',
    description=(
        '把一段内容保存进知识库，之后可以用 kb_search 检索到。'
        '用户说「把这个存到知识库」「记下来以后能查到」时用它。'
        '注意：已经在知识库里的文档不需要重复存。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'content': {'type': 'string', 'description': '要保存的正文内容（Markdown 即可）'},
            'title': {'type': 'string', 'description': '条目标题，会作为文件名和检索时的来源名'},
            'folder': {
                'type': 'string',
                'description': '知识库分类目录，默认「对话/手动」。可用「对话/微信」「对话/QQ」「方案」等',
                'default': '对话/手动',
            },
        },
        'required': ['content', 'title'],
    },
    permission=PERM_WRITE,
)
def kb_ingest(content: str, title: str, folder: str = '对话/手动') -> str:
    text = (content or '').strip()
    if not text:
        raise ToolError('内容为空，没有可保存的东西')
    if _ARTIFACT.search(title or ''):
        raise ToolError(
            '过程产物不进知识库：%s。\n'
            '入库口径只收成稿正文——审稿意见、合规差异核查表、疑点清单、'
            '素材索引这些中间产物会被下一轮写作当「过往定稿」召回，'
            '等于系统引用自己写的过程结论。' % title)
    if len(text) > 500_000:
        raise ToolError(f'内容过长（{len(text)} 字），请先分段')

    name = _safe_name(title) + '.md'
    body = (f'# {title}\n\n'
            f'> 入库时间：{time.strftime("%Y-%m-%d %H:%M:%S")}｜来源：智能体手动入库\n\n'
            f'{text}\n').encode('utf-8')

    try:
        from kb_core import ingest as uh
        dst = uh.save_upload(name, body, folder=folder or '对话/手动')
    except Exception as e:
        raise ToolError(f'写入知识库目录失败：{type(e).__name__}: {e}')

    queued = False
    try:
        from kb_core import ingest as uh
        uh.trigger_ingest(background=True)
        queued = True
    except Exception as e:
        return (f'已保存到 {dst}，但启动入库失败：{e}\n'
                f'文件在收件箱里，稍后可由后台任务拾取。')

    state = '已登记待入库' if queued else '待后台任务接收'
    return (f'已存入知识收件箱：{dst}\n'
            f'分类：{folder}｜{state}（后台解析/向量化 worker 尚未迁入本步）。')


@tool(
    name='kb_list_folders',
    description='列出知识库里的分类目录，帮用户决定内容存到哪里。',
    parameters={'type': 'object', 'properties': {}},
    permission='read',
)
def kb_list_folders() -> str:
    try:
        # 直接扫文档目录，避开额外的索引查询
        roots = [config.KB_WORKDOCS_DIR, config.KB_INBOX_DIR]
        seen = set()
        for r in roots:
            if not r or not os.path.isdir(r):
                continue
            for dirpath, dirnames, _ in os.walk(r):
                rel = os.path.relpath(dirpath, r)
                if rel != '.' and rel.count(os.sep) < 2:
                    seen.add(rel.replace(os.sep, '/'))
                if rel.count(os.sep) >= 2:
                    dirnames[:] = []
        if not seen:
            return '知识库还没有分类目录。'
        return '现有分类：\n' + '\n'.join('· ' + s for s in sorted(seen)[:50])
    except Exception as e:
        return f'列目录失败：{e}'
