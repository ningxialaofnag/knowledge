"""B-22：/mcp 暴露知识库工具，且检索经 kb_core。"""
from __future__ import annotations

import asyncio

from langbot.pkg.api.application.service_operations import (
    KnowledgeRetrieveInput,
    operations,
)
from langbot.pkg.api.mcp.declarative import MCP_EXPOSURES


def _tool_names():
    return {item.tool_name for item in MCP_EXPOSURES}


def test_mcp_exposes_knowledge_tools():
    names = _tool_names()
    for name in (
        'list_knowledge_bases', 'get_knowledge_base', 'retrieve_knowledge_base',
        'list_knowledge_files', 'list_knowledge_engines', 'list_knowledge_parsers',
    ):
        assert name in names, name
    ids = {op.operation_id for op in operations()}
    for oid in (
        'knowledge.base.list', 'knowledge.base.get', 'knowledge.base.retrieve',
        'knowledge.file.list', 'knowledge.engine.list', 'knowledge.parser.list',
    ):
        assert oid in ids, oid


def test_knowledge_retrieve_operation_calls_kb_core():
    op = next(o for o in operations() if o.operation_id == 'knowledge.base.retrieve')

    class KB:
        def __init__(self):
            self.calls = []

        async def search(self, query, top_k=5):
            self.calls.append((query, top_k))
            return [{'text': '片段一', 'source': '文档.md', 'score': -0.2, 'matched': '关键词'}]

    class AP:
        kb = KB()

    out = asyncio.run(op.handler(AP(), object(), KnowledgeRetrieveInput(
        kb_uuid='knowledgehub', query='测试问题', retrieval_settings={'top_k': 3},
    )))
    assert out['results'][0]['text'] == '片段一'
    assert AP.kb.calls == [('测试问题', 3)]
