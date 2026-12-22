"""A-05：插件/Runner 的知识库、嵌入、重排 API 必须回到知识中枢与模型服务。"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from langbot.pkg.api.application import capabilities
from langbot.pkg.api.application.capabilities import (
    KNOWLEDGE_HUB_ID,
    invoke_embedding,
    invoke_rerank,
    list_knowledge_bases,
    retrieve_knowledge,
)
from langbot.pkg.api.application.plugin_capabilities import ACTION_CAPABILITIES
from langbot.pkg.plugin.handler import RuntimeConnectionHandler


class FakeKB:
    def __init__(self):
        self.calls = []

    async def search(self, query, top_k=8, **kwargs):
        self.calls.append((query, top_k, kwargs))
        return [
            {
                "source": "s1/长文档.pdf",
                "text": "第 300 块之后的正文",
                "vec_score": 0.91,
                "kw_score": 3.2,
                "score": -0.2,
                "matched": "向量+关键词",
                "exact": True,
            }
        ]


@pytest.mark.asyncio
async def test_retrieve_knowledge_hits_kb_core_and_returns_plugin_shape():
    kb = FakeKB()
    ap = SimpleNamespace(kb=kb)
    ctx = SimpleNamespace(workspace_uuid="w")
    bases = await list_knowledge_bases(ap, ctx)
    assert bases == [{
        "uuid": KNOWLEDGE_HUB_ID,
        "name": "知识中枢",
        "description": capabilities.KNOWLEDGE_HUB_DESCRIPTION,
    }]

    # 旧配置里任何 KB UUID 都映射到唯一知识中枢，避免迁移后失效。
    results = await retrieve_knowledge(ap, ctx, "old-kb-uuid", "第 300 块内容", top_k=3)
    assert kb.calls == [("第 300 块内容", 3, {})]
    assert len(results) == 1
    entry = results[0]
    assert entry["content"] == [{"type": "text", "text": "第 300 块之后的正文"}]
    assert entry["metadata"]["source"] == "s1/长文档.pdf"
    assert entry["metadata"]["matched"] == "向量+关键词"
    assert entry["score"] == 0.91
    assert entry["source"] == "s1/长文档.pdf"
    assert entry["text"] == "第 300 块之后的正文"


@pytest.mark.asyncio
async def test_plugin_handler_registers_and_runs_knowledge_actions(monkeypatch):
    from langbot_plugin.runtime.io import handler as base_handler

    # macOS 的 /var 是到 /private/var 的符号链接；传输根绑定会拒绝符号链接前缀。
    # 把测试夹具解析成真实路径，测的是存储根绑定本身，而不是宿主的路径链接。
    tmp = os.path.realpath(__import__("tempfile").mkdtemp(prefix="a05-handler-"))
    monkeypatch.setattr(base_handler, "FILE_STORAGE_DIR", tmp + "/lbp")
    monkeypatch.setattr(base_handler, "SHARED_WORKER_FILE_STORAGE_DIR", tmp + "/lbps")

    async def disconnect():
        return True

    ap = SimpleNamespace(kb=FakeKB())
    h = RuntimeConnectionHandler(object(), disconnect, ap)

    async def fake_require_plugin_action_context():
        return (
            SimpleNamespace(instance_uuid="i", workspace_uuid="w", placement_generation=1),
            SimpleNamespace(plugin_author="a", plugin_name="p"),
        )

    h._require_plugin_action_context = fake_require_plugin_action_context
    for action_name in (
        "list_knowledge_bases",
        "list_pipeline_knowledge_bases",
        "retrieve_knowledge",
        "retrieve_knowledge_base",
        "invoke_embedding",
        "invoke_rerank",
    ):
        assert action_name in h.actions, action_name
        assert action_name in ACTION_CAPABILITIES
    assert ACTION_CAPABILITIES["retrieve_knowledge"] == "knowledge.read"
    assert ACTION_CAPABILITIES["invoke_embedding"] == "models.invoke"
    assert ACTION_CAPABILITIES["invoke_rerank"] == "models.invoke"

    resp = await h._raw_actions["retrieve_knowledge"](
        {"kb_id": "old-uuid", "query_text": "查询", "top_k": 2}
    )
    assert resp.data["results"][0]["content"][0]["text"] == "第 300 块之后的正文"
    resp2 = await h._raw_actions["retrieve_knowledge_base"](
        {"run_id": "r1", "kb_id": "old-uuid", "query_text": "查询", "top_k": 2}
    )
    assert resp2.data["results"][0]["metadata"]["source"] == "s1/长文档.pdf"
    resp3 = await h._raw_actions["list_knowledge_bases"]({})
    assert resp3.data["knowledge_bases"][0]["uuid"] == KNOWLEDGE_HUB_ID


class FakeProvider:
    async def invoke_embedding(self, model, texts, execution_context=None):
        return [[float(len(t)), 1.0] for t in texts]

    async def invoke_rerank(self, model, query, documents, extra_args=None, execution_context=None):
        return [
            {"index": i, "relevance_score": 0.1 * i} for i, _doc in enumerate(documents)
        ]


class FakeModel:
    model_entity = SimpleNamespace(workspace_uuid="w", extra_args={})

    def __init__(self):
        self.provider = FakeProvider()


class FakeModelMgr:
    async def get_embedding_model_by_uuid(self, ctx, uuid):
        return FakeModel()

    async def get_rerank_model_by_uuid(self, ctx, uuid):
        return FakeModel()


class FakeResult:
    def first(self):
        return ("uuid",)


class FakePersistence:
    async def execute_async(self, statement):
        return FakeResult()


@pytest.mark.asyncio
async def test_invoke_embedding_and_rerank_use_model_manager():
    ap = SimpleNamespace(persistence_mgr=FakePersistence(), model_mgr=FakeModelMgr())
    ctx = SimpleNamespace(workspace_uuid="w")
    emb = await capabilities.embedding_model(ap, ctx, "emb-1")
    vecs = await invoke_embedding(ctx, emb, ["a", "bb"])
    assert vecs == [[1.0, 1.0], [2.0, 1.0]]
    rr = await capabilities.rerank_model(ap, ctx, "rr-1")
    scored = await invoke_rerank(ctx, rr, "q", ["x", "y", "z"], top_k=2)
    assert scored == [{"index": 2, "relevance_score": 0.2}, {"index": 1, "relevance_score": 0.1}]
