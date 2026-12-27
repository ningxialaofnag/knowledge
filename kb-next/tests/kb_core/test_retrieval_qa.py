from __future__ import annotations

import os

import numpy as np
import pytest

from kb_core import config, model_port, qa, retrieval, stats


def test_query_quality_and_relevance_gate():
    assert retrieval.query_is_meaningful("的") is False
    assert retrieval.query_is_meaningful("网络安全等级保护") is True
    bad = retrieval.search_hybrid_ex("的", 5, use_cache=False)
    assert bad["results"] == []
    assert "输入更具体" in (bad.get("reason") or "")
    assert retrieval.passes_relevance(0.8, 0) is True
    assert retrieval.passes_relevance(0.05, 0) is False
    assert retrieval.passes_relevance(0.05, 20) is True


def test_retrieve_assembles_evidence_with_numbers(monkeypatch):
    hits = [
        {"source": "a/制度.docx", "text": "制度要求一", "score": 0.1, "kw_score": 12},
        {"source": "a/制度.docx", "text": "制度要求一", "score": 0.1},
        {"source": "b/方案.docx", "text": "方案要求二", "score": 0.2},
    ]
    monkeypatch.setattr(retrieval, "search_hybrid", lambda *a, **k: hits)
    out = qa.retrieve("制度要求", k=5)
    assert [x["n"] for x in out] == [1, 2]
    assert out[0]["source_name"] == "制度.docx"
    assert out[1]["text"] == "方案要求二"


def test_answer_synthesizes_with_injected_port(monkeypatch):
    port = model_port.ScriptedPort("依据证据，结论是……[1]")
    model_port.set_port(port)
    monkeypatch.setattr(qa, "retrieve", lambda *a, **k: [{
        "n": 1, "source": "a/制度.docx", "source_name": "制度.docx",
        "text": "必须每年开展一次检查。", "similarity": 91.0,
    }])
    try:
        res = qa.answer("检查频率要求", k=1)
    finally:
        model_port.set_port(None)
    assert res["ok"] and not res["insufficient"]
    assert res["mode"] == "llm"
    assert res["cited"] == [1]
    assert "证据" in res["answer"]
    assert res["provided_count"] == 0
    assert any(t["name"] == "6 引用核对" for t in res["trace"])


def test_hybrid_fusion_exact_match(monkeypatch):
    class FakeBM25:
        def __len__(self):
            return 1

        def get_scores(self, tokens):
            return np.array([9.0])

    monkeypatch.setattr(retrieval.wiki, "search", lambda q, k: [{
        "source": "a/通知.docx", "text": "三条验证全部通过", "score": 0.1,
    }])
    monkeypatch.setattr(retrieval, "_current_fingerprint", lambda: "fp-test")
    monkeypatch.setattr(retrieval, "_in_quiet_window", lambda: False)
    monkeypatch.setattr(retrieval, "_STATE", {
        "bm25": FakeBM25(),
        "meta": [{"source": "a/通知.docx", "text": "三条验证全部通过"}],
        "fingerprint": "fp-test",
        "built_at": 0,
    })
    res = retrieval.search_hybrid_ex("三条验证全部通过", 3, use_cache=False)
    assert res["results"]
    top = res["results"][0]
    assert top["exact"] is True
    assert top["source"] == "a/通知.docx"
    assert "关键词" in top["matched"]


def test_hybrid_fusion_exact_short_keyword_survives_low_bm25(monkeypatch):
    """S-707：小库中精确短关键词的 BM25 低于全局阈值时不能被过滤掉。"""
    text = "夜间机房应急演练的唯一口令是蓝鲸七号。"

    class LowBM25:
        def __len__(self):
            return 1

        def get_scores(self, tokens):
            return np.array([1.91])

    monkeypatch.setattr(retrieval.wiki, "search", lambda q, k: [{
        "source": "win2068-night-drill.docx", "text": text, "score": 1.52,
    }])
    monkeypatch.setattr(retrieval, "_current_fingerprint", lambda: "fp-test")
    monkeypatch.setattr(retrieval, "_in_quiet_window", lambda: False)
    monkeypatch.setattr(retrieval, "_STATE", {
        "bm25": LowBM25(),
        "meta": [{"source": "win2068-night-drill.docx", "text": text}],
        "fingerprint": "fp-test",
        "built_at": 0,
    })
    res = retrieval.search_hybrid_ex("蓝鲸七号", 3, use_cache=False)
    assert len(res["results"]) == 1
    top = res["results"][0]
    assert top["exact"] is True
    assert top["kw_score"] == 1.91
    assert top["vec_score"] < 0
    assert top["matched"] == "向量+关键词"
    for query in ("蓝鲸", "七号"):
        short = retrieval.search_hybrid_ex(query, 3, use_cache=False)
        assert len(short["results"]) == 1
        assert short["results"][0]["exact"] is True


def test_single_chunk_negative_bm25_exact_match_s709(monkeypatch):
    """S-709：单块语料的 BM25 IDF 全为负，查询原文精确词仍应命中。"""
    text = "机房夜间巡检复核口令：青松九号。夜间值班负责人：周宁。"

    class NegativeBM25:
        def __len__(self):
            return 1

        def get_scores(self, tokens):
            return np.array([-0.5493])

    monkeypatch.setattr(retrieval.wiki, "search", lambda q, k: [{
        "source": "kbqa-standard-user-a10.txt", "text": text, "score": 0.99,
    }])
    monkeypatch.setattr(retrieval, "_current_fingerprint", lambda: "fp-test")
    monkeypatch.setattr(retrieval, "_in_quiet_window", lambda: False)
    monkeypatch.setattr(retrieval, "_STATE", {
        "bm25": NegativeBM25(),
        "meta": [{"source": "kbqa-standard-user-a10.txt", "text": text}],
        "fingerprint": "fp-test",
        "built_at": 0,
    })
    res = retrieval.search_hybrid_ex("青松九号", 3, use_cache=False)
    assert len(res["results"]) == 1
    top = res["results"][0]
    assert top["exact"] is True
    assert top["kw_score"] < 0
    assert top["matched"] == "向量+关键词"


def test_meta_answer_counts_files_without_retrieval(monkeypatch, tmp_path):
    # 测试数据根来自 conftest；这里只增加一个工作文档，验证 meta 统计走盘上口径。
    doc = os.path.join(config.KB_WORKDOCS_DIR, "meta统计样本.md")
    os.makedirs(config.KB_WORKDOCS_DIR, exist_ok=True)
    with open(doc, "w", encoding="utf-8") as f:
        f.write("这是一份用于统计样本的文档正文。\n")

    def boom(*args, **kwargs):
        raise AssertionError("整库统计问题不应进入检索")

    monkeypatch.setattr(qa, "retrieve", boom)
    res = qa.answer("知识库现在有多少份资料")
    assert res["mode"] == "meta"
    assert "工作文档" in res["answer"]
    assert "向量库" in res["answer"]
    assert res["evidence"] == []
    inv = stats.inventory(force=True)
    assert inv["total"] >= 1
    assert inv["counts"]["pending"] >= 1


@pytest.mark.parametrize("query", [
    "知识库里关于网络安全等级保护的要求有哪些",
    "这份文档里有多少条数据",
    "公司有多少台主变",
    "设备台账怎么做",
])
def test_meta_answer_does_not_misclassify_content_questions(query):
    assert qa.meta_answer(query) is None
