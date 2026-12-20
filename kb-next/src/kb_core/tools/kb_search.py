# 由 scripts/extract_kb_core.py 从 rag-stack/tools/kb_search.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/kb_search.py — 知识库检索工具。

给模型用的不是「相似度列表」，而是「带出处的证据块」：
模型需要知道这段话出自哪份文件，才敢在回答里引用。
"""
from __future__ import annotations

import os

from kb_core.tools.registry import PERM_READ, tool


def _display_source(src: str) -> str:
    """来源怎么让模型看见。

    文档取文件名；对话记录取「渠道/日期#会话-块号」，因为对对话来说
    「谁在哪说的」比文件名重要——只给个日期，模型没法判断这是微信里说的话
    还是某份正式文件里的条款。
    """
    s = str(src or '')
    if not s:
        return '未知来源'
    parts = s.split('/')
    if len(parts) >= 2 and parts[0] == '对话':
        return '/'.join(parts[1:])
    return os.path.basename(s) or s


def _fmt_hit(i: int, hit: dict, max_chars: int) -> str:
    src = str(hit.get('source') or '')
    name = _display_source(src)
    text = str(hit.get('text') or '').strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + '…'
    dist = hit.get('score')
    try:
        sim = max(0, round((1 - float(dist)) * 100))
        sim_s = f'{sim}%'
    except (TypeError, ValueError):
        sim_s = '—'
    return f'[{i}] 来源：{name}\n    相关度：{sim_s}\n    内容：{text}'


@tool(
    name='kb_search',
    description=(
        '在知识库里检索资料。知识库包含公司文档、历史对话记录、用户上传的文件。'
        '凡涉及公司事实、数据、制度、历史说法、要找依据或素材，都先用它检索，'
        '不要凭印象回答。返回带出处的证据片段，可直接在回答里引用。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'query': {'type': 'string', 'description': '检索关键词，尽量具体，2-10 个字'},
            'top_k': {'type': 'integer', 'description': '返回条数，默认 5，最多 10', 'default': 5},
            'max_chars': {'type': 'integer', 'description': '每条片段最多字符数，默认 400', 'default': 400},
        },
        'required': ['query'],
    },
    permission=PERM_READ,
)
def kb_search(query: str, top_k: int = 5, max_chars: int = 400) -> str:
    q = (query or '').strip()
    if not q:
        return '检索关键词为空。'
    k = max(1, min(int(top_k or 5), 10))
    mc = max(80, min(int(max_chars or 400), 2000))

    hits = []
    try:
        from kb_core import stats
        hits = stats.relevant_hits(q, k=k)
    except Exception as e:
        # 严格的向量距离判定失败时退回混合检索，宁可多给几条也别直接说没有
        try:
            from kb_core import retrieval as hybrid_search
            hits = hybrid_search.search_hybrid(q, top_k=k)
        except Exception as e2:
            return f'检索失败：{type(e).__name__}: {e2}'

    # 同一段内容常被混合检索的两路都召回，去重后更像人给的结果
    dedup, seen = [], set()
    for h in hits:
        key = (str(h.get('source') or ''),
               (str(h.get('text') or '').strip()[:120]))
        if key in seen:
            continue
        seen.add(key)
        dedup.append(h)
    hits = dedup

    if not hits:
        return (f'知识库里没有找到与「{q}」相关的内容。'
                f'可以换个说法再试，或告诉用户这部分资料还没有入库。')

    lines = [f'检索「{q}」，命中 {len(hits)} 条：', '']
    for i, hit in enumerate(hits, 1):
        lines.append(_fmt_hit(i, hit, mc))
        lines.append('')
    lines.append('引用时请注明来源文件名。若这些片段不足以回答，直接说明，不要编。')
    return '\n'.join(lines)


@tool(
    name='kb_stats',
    description='查看知识库规模（文档数、分块数、知识页数）。用户问「知识库有多少资料」时用。',
    parameters={'type': 'object', 'properties': {}},
    permission=PERM_READ,
)
def kb_stats() -> str:
    """口径统一走 wiki_engine.stats()，它才是向量库的真数。"""
    parts = []
    try:
        from kb_core import wiki_engine as wiki
        st = wiki.stats() or {}
        parts.append(f"已入库文档 {int(st.get('sources') or 0)} 份，"
                     f"切分 {int(st.get('chunks') or 0)} 个检索块")
    except Exception as e:
        parts.append(f'向量库统计读取失败：{type(e).__name__}')

    try:
        from kb_core import stats
        inv = stats.inventory() or {}
        parts.append(f"文档库台账 {int(inv.get('total') or 0)} 份"
                     f"（已解析 {int(inv.get('compiled_total') or 0)} 份）")
        parts.append(f"知识页 {int(inv.get('kpage_total') or 0)} 个")
    except Exception:
        pass

    return '；'.join(parts) + '。'
