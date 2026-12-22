"""A-06：workflow knowledge 节点恢复，兼容旧图并通过 kb_core 检索。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from langbot.pkg.api.application import capabilities, workflow_operations
from langbot.pkg.workflow import flow, graph, steps
from langbot.pkg.workflow.graph import CATALOG


def test_knowledge_node_catalog_and_validation_shape():
    assert "knowledge" in CATALOG
    assert CATALOG["knowledge"]["outputs"] == ["text", "chunks"]
    assert "knowledge" in flow.RETRYABLE
    draft = {
        "nodes": [
            {"id": "start", "type": "start", "config": {"type": "message"}},
            {"id": "kb", "type": "knowledge", "config": {"kb_uuid": "knowledgehub", "query": "{{ trigger.text }}"}},
        ],
        "edges": [{"from": "start", "to": "kb"}],
    }
    issues = graph.validate(draft)
    assert issues == [], issues


class FakeKB:
    def __init__(self):
        self.calls = []

    async def search(self, query, top_k=8, **kwargs):
        self.calls.append((query, top_k))
        return [
            {"source": "a.pdf", "text": "第一段", "vec_score": 0.8, "kw_score": 1.0, "score": -0.2},
            {"source": "b.pdf", "text": "第二段", "vec_score": 0.7, "kw_score": 0.5, "score": -0.3},
        ]


@pytest.mark.asyncio
async def test_workflow_knowledge_operation_calls_kb_core():
    kb = FakeKB()
    ap = SimpleNamespace(kb=kb)
    data = SimpleNamespace(kb_id="old-uuid", query_text="查询", top_k=2, filters={})
    result = await workflow_operations.retrieve_knowledge(
        ap, SimpleNamespace(execution=SimpleNamespace(workspace_uuid="w")), data
    )
    assert kb.calls == [("查询", 2)]
    assert len(result["results"]) == 2
    assert result["results"][0]["content"][0]["text"] == "第一段"
    operation, _ = workflow_operations.WORKFLOW_HANDLERS["execution.retrieve_knowledge"]
    assert operation.scope == "workflow"


@pytest.mark.asyncio
async def test_knowledge_step_returns_upstream_chunks_and_text():
    calls = []

    async def api(action, payload, message):
        calls.append((action, payload, message))
        return {
            "results": [
                {"id": "c1", "content": [{"type": "text", "text": "甲"}, {"type": "image", "url": "x"}],
                 "metadata": {}, "distance": -0.1, "score": 0.9},
                {"id": "c2", "content": [{"type": "text", "text": "乙"}],
                 "metadata": {}, "distance": -0.2, "score": 0.8},
            ]
        }

    runtime = SimpleNamespace(api=api)
    out = await steps.via_api(
        "knowledge",
        "node-1",
        {"kb_uuid": "knowledgehub", "query": "问题", "top_k": 2},
        {"text": "问题"},
        SimpleNamespace(),
        runtime,
    )
    assert calls == [
        ("retrieve_knowledge", {"kb_id": "knowledgehub", "query_text": "问题", "top_k": 2}, {"text": "问题"})
    ]
    assert out == {"chunks": [{"id": "c1", "text": "甲"}, {"id": "c2", "text": "乙"}], "text": "甲\n乙"}
