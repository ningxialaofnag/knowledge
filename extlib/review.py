#!/usr/bin/env python3
"""extlib.review — 采集库的审核小工具（列表 / 通过 / 删除 / 质量标记）。

只在 store 之上做一层很薄的封装，审批动作全部落到 store.set_status /
store.delete_doc：页面上「通过」= pending→current，「删掉」= 真删，
删掉的文档不会再出现在 search() 里。这里不缓存任何状态，避免和页面看到的不一致。
"""
from __future__ import annotations

import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

import extlib.store as store


def pending_list(cat: str | None = None, limit: int = 100) -> list[dict]:
    """待人工审核的条目（默认两个库都查）。"""
    return store.list_docs(cat=cat, status='pending', limit=limit)


def approve(doc_id: str) -> dict:
    """审核通过：pending → current，之后正常参与检索。"""
    return store.set_status(doc_id, 'current')


def flag(doc_id: str, status: str = 'pending') -> dict:
    """打质量标记（人工认为可疑 → 退回 pending；确认作废 → superseded）。"""
    return store.set_status(doc_id, status)


def reject(doc_id: str) -> dict:
    """删掉（不满意一键删，不再被检索）。"""
    return store.delete_doc(doc_id)


def summary() -> dict:
    """审核页顶部的数字：各库规模 + 待审数。"""
    st = store.stats()
    return {
        'stats': st,
        'pending': sum(v.get('pending') or 0 for v in st.values()),
        'current': sum(v.get('current') or 0 for v in st.values()),
    }
