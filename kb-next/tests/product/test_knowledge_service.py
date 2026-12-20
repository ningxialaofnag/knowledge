from __future__ import annotations

import asyncio
import socket
import threading
import time

import pytest

from langbot.pkg.product.knowledge import (
    KnowledgeService,
    KnowledgeServiceError,
    build_knowledge_service,
)


def _started(workers: int = 2) -> KnowledgeService:
    return KnowledgeService(workers=workers).start()


def test_search_runs_in_pool_and_returns_meta(monkeypatch):
    from kb_core import retrieval

    seen: dict = {"calls": []}

    def fake_search(query, **kwargs):
        seen["thread"] = threading.get_ident()
        seen["calls"].append(kwargs)
        return {
            "results": [{"source": "s/制度.docx", "text": "必须每年检查一次", "vec_score": 0.8}],
            "cached": False,
            "bm25_ready": True,
            "query": query,
            "index_size": 3,
        }

    monkeypatch.setattr(retrieval, "search_hybrid_ex", fake_search)
    service = _started(2)
    try:
        async def go():
            seen["loop_thread"] = threading.get_ident()
            meta = await service.search_ex("检查频率", top_k=2, use_cache=False)
            assert threading.get_ident() == seen["loop_thread"]
            return meta

        meta = asyncio.run(go())
        results = asyncio.run(service.search("检查频率", top_k=2))
    finally:
        service.close()

    assert meta["results"][0]["source"] == "s/制度.docx"
    assert results == meta["results"]
    assert seen["thread"] != seen["loop_thread"]
    assert seen["calls"][0]["top_k"] == 2
    assert seen["calls"][0]["use_cache"] is False
    assert seen["calls"][1]["use_cache"] is True


def test_pool_bounds_parallel_queries(monkeypatch):
    from kb_core import retrieval

    active = 0
    peak = 0
    lock = threading.Lock()

    def fake_search(query, **kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return {"results": [], "cached": False}

    monkeypatch.setattr(retrieval, "search_hybrid_ex", fake_search)
    service = _started(2)
    try:
        async def go():
            await asyncio.gather(*(service.search_ex(f"问题{i}") for i in range(6)))

        asyncio.run(go())
        assert service.workers == 2
        assert peak == 2
    finally:
        service.close()


def test_answer_forwards_history_filters_and_provided(monkeypatch):
    from kb_core import qa

    seen: dict = {}

    def fake_answer(query, **kwargs):
        seen["query"] = query
        seen.update(kwargs)
        return {"ok": True, "query": query, "answer": "依据证据回答 [1]"}

    monkeypatch.setattr(qa, "answer", fake_answer)
    service = _started(2)
    history = [{"role": "user", "content": "上一轮"}]
    filters = {"ext": "docx"}
    provided = [{"text": "用户资料", "source": "p"}]
    try:
        result = asyncio.run(
            service.answer(
                "检查频率要求",
                k=5,
                history=history,
                filters=filters,
                provided=provided,
            )
        )
    finally:
        service.close()

    assert result["answer"] == "依据证据回答 [1]"
    assert seen["query"] == "检查频率要求"
    assert seen["k"] == 5
    assert seen["history"] == history
    assert seen["filters"] == filters
    assert seen["provided"] == provided


def test_stats_are_same_process_and_shape(monkeypatch):
    from kb_core import retrieval, stats

    monkeypatch.setattr(retrieval, "index_info", lambda: {"ready": True, "chunks": 9})
    monkeypatch.setattr(retrieval, "cache_stats", lambda: {"entries": 2})
    monkeypatch.setattr(stats, "vector_stats", lambda: {"sources": 4, "chunks": 9})
    monkeypatch.setattr(stats, "graph_stats", lambda: {"nodes": 3, "edges": 5})

    service = _started(2)
    try:
        search_stats = asyncio.run(service.search_stats())
        full = asyncio.run(service.stats())
    finally:
        service.close()

    assert search_stats == {"index": {"ready": True, "chunks": 9}, "cache": {"entries": 2}}
    assert full["vector"] == {"sources": 4, "chunks": 9}
    assert full["graph"] == {"nodes": 3, "edges": 5}


def test_closed_service_refuses_work_and_restart():
    service = _started(2)
    assert service.ready is True
    service.close()
    service.close()
    assert service.ready is False
    with pytest.raises(KnowledgeServiceError):
        asyncio.run(service.search_ex("检查频率"))
    with pytest.raises(KnowledgeServiceError):
        service.start()


def test_kb_search_tool_makes_no_local_8765_8766_call(monkeypatch):
    """一次 kb_search 工具调用不得向 127.0.0.1:8765/8766 建立连接。"""
    from kb_core import stats
    from kb_core.tools import kb_search as kb_search_module

    monkeypatch.setattr(
        stats,
        "relevant_hits",
        lambda *a, **k: [{"source": "s/制度.docx", "text": "每年检查一次", "score": 0.1}],
    )
    attempts: list[tuple] = []
    original_connect = socket.socket.connect

    def guard(self, address, *args, **kwargs):
        if (
            isinstance(address, tuple)
            and len(address) >= 2
            and address[0] in ("127.0.0.1", "localhost", "::1")
            and address[1] in (8765, 8766)
        ):
            attempts.append(address)
            raise AssertionError(f"禁止知识工具自调用 {address}")
        return original_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guard)
    output = kb_search_module.kb_search("网络安全等级保护", top_k=1, max_chars=120)
    assert "来源" in output
    assert attempts == []


def test_build_knowledge_service_starts_and_closes():
    service = build_knowledge_service()
    try:
        assert service.ready is True
        assert service.workers >= 1
    finally:
        service.close()
    assert service.ready is False
