from __future__ import annotations

from pathlib import Path

import pytest

from langbot.pkg.product.app import create_app
from langbot.pkg.product.knowledge import KnowledgeServiceError
from langbot.pkg.product.settings import load_settings


def _settings(tmp_path: Path):
    return load_settings(
        {
            "KB_PROFILE": "test",
            "KB_ROOT": str(tmp_path / "kb-root"),
            "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
        }
    )


class FakeKnowledge:
    ready = True
    workers = 2

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.closed = False
        self.fail = False

    def status(self) -> dict:
        return {"ready": True, "workers": 2, "data_root": "/fake/data"}

    async def aclose(self) -> None:
        self.closed = True

    async def search_ex(self, query, **kwargs):
        self.calls.append(("search_ex", query, kwargs))
        if self.fail:
            raise KnowledgeServiceError("知识服务已关闭")
        return {
            "results": [
                {
                    "source": "s/制度.docx",
                    "text": "必须每年开展一次检查。" * 20,
                    "score": 0.12,
                    "vec_score": 0.81,
                    "kw_score": 12.0,
                    "matched": "向量+关键词",
                    "exact": True,
                }
            ],
            "cached": True,
            "bm25_ready": True,
            "index_size": 42,
        }

    async def search(self, query, top_k=8, **kwargs):
        return (await self.search_ex(query, top_k=top_k))["results"]

    async def answer(self, query, k=8, *, history=None, filters=None, provided=None):
        self.calls.append(
            ("answer", query, {"k": k, "history": history, "filters": filters, "provided": provided})
        )
        if self.fail:
            raise KnowledgeServiceError("知识服务已关闭")
        return {"ok": True, "query": query, "answer": "依据证据回答 [1]", "mode": "llm"}

    async def search_stats(self):
        self.calls.append(("search_stats",))
        return {"index": {"ready": True, "chunks": 42}, "cache": {"entries": 3}}

    async def stats(self):
        self.calls.append(("stats",))
        return {
            "index": {"ready": True, "chunks": 42},
            "cache": {"entries": 3},
            "vector": {"sources": 5},
            "graph": {"nodes": 7, "edges": 9},
        }

    async def get(self, source, max_chars=20000):
        self.calls.append(("get", source, max_chars))
        return "文档正文" if source == "s/制度.docx" else None


@pytest.fixture()
def app(tmp_path: Path):
    fake = FakeKnowledge()
    app = create_app(_settings(tmp_path), knowledge=fake)
    return app, fake


async def test_search_contract_and_thread_kwargs(app):
    app, fake = app
    client = app.test_client()
    response = await client.get("/api/search", query_string={"q": "网络安全等级保护", "k": "3"})
    data = await response.get_json()
    assert response.status_code == 200
    assert response.headers["X-KB-Cache"] == "HIT"
    assert data["ok"] is True
    assert data["query"] == "网络安全等级保护"
    assert data["count"] == 1
    assert data["mode"] == "hybrid"
    assert data["cached"] is True
    assert data["bm25_ready"] is True
    assert data["results"][0]["source"] == "s/制度.docx"
    assert fake.calls[0] == (
        "search_ex",
        "网络安全等级保护",
        {"top_k": 3, "min_sim": None, "min_bm25": None, "use_cache": True},
    )


async def test_search_validation_and_empty_query(app):
    app, fake = app
    client = app.test_client()
    assert (await client.get("/api/search", query_string={"q": "长" * 201})).status_code == 400
    assert (await client.get("/api/search?q=x&k=0")).status_code == 400
    assert (await client.get("/api/search?q=x&k=abc")).status_code == 400
    assert (await client.get("/api/search?q=x&min_sim=abc")).status_code == 400
    empty = await (await client.get("/api/search?q=")).get_json()
    assert empty["mode"] == "empty"
    assert empty["results"] == []
    assert fake.calls == []


async def test_search_slim_truncates_text(app):
    app, fake = app
    response = await app.test_client().get("/api/search?q=x&slim=1&max_text=100")
    data = await response.get_json()
    assert len(data["results"][0]["text"]) == 100
    assert data["results"][0]["source"] == "s/制度.docx"


async def test_search_stats_and_knowledge_stats(app):
    app, fake = app
    client = app.test_client()
    stats = await (await client.get("/api/search/stats")).get_json()
    assert stats == {
        "ok": True,
        "index": {"ready": True, "chunks": 42},
        "cache": {"entries": 3},
    }
    full = await (await client.get("/api/knowledge/stats")).get_json()
    assert full["vector"] == {"sources": 5}
    assert full["graph"] == {"nodes": 7, "edges": 9}


async def test_get_content_and_validation(app):
    app, fake = app
    client = app.test_client()
    payload = await (
        await client.get("/api/get", query_string={"source": "s/制度.docx", "max_chars": "10"})
    ).get_json()
    assert payload["ok"] is True
    assert payload["found"] is True
    assert payload["content"] == "文档正文"
    assert fake.calls[-1] == ("get", "s/制度.docx", 500)
    assert (await client.get("/api/get")).status_code == 400
    missing = await (await client.get("/api/get?source=missing.docx")).get_json()
    assert missing["found"] is False
    assert missing["content"] == ""


async def test_ask_forwards_bounded_history_and_provided(app):
    app, fake = app
    fake.calls.clear()
    body = {
        "q": "检查频率要求",
        "k": 99,
        "history": [{"role": "user", "content": str(i)} for i in range(20)],
        "filters": {"ext": "docx"},
        "provided": [{"text": "用户资料", "source": "p"}],
    }
    response = await app.test_client().post("/api/ask", json=body)
    data = await response.get_json()
    assert response.status_code == 200
    assert data["answer"] == "依据证据回答 [1]"
    assert data["flow"] == "ask"
    call = fake.calls[0]
    assert call[0] == "answer"
    assert call[1] == "检查频率要求"
    assert call[2]["k"] == 14
    assert len(call[2]["history"]) == 12
    assert call[2]["history"][-1]["content"] == "19"
    assert call[2]["filters"] == {"ext": "docx"}
    assert call[2]["provided"] == [{"text": "用户资料", "source": "p"}]


async def test_ask_validation_and_service_unavailable(app):
    app, fake = app
    client = app.test_client()
    assert (await client.post("/api/ask", json={"q": ""})).status_code == 400
    assert (await client.post("/api/ask", json={"q": "x", "k": "bad"})).status_code == 400
    fake.fail = True
    unavailable = await client.get("/api/search?q=x")
    assert unavailable.status_code == 503
    data = await unavailable.get_json()
    assert data["ok"] is False
    assert "关闭" in data["error"]


async def test_app_exposes_service_and_closes_on_shutdown(tmp_path: Path):
    fake = FakeKnowledge()
    app = create_app(_settings(tmp_path), knowledge=fake)
    assert app.kb is fake
    assert app.extensions["kb"] is fake
    async with app.test_app():
        assert (await app.test_client().get("/healthz")).status_code == 200
    assert fake.closed is True
