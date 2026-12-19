from __future__ import annotations

from kb_core import retrieval as hs


def test_meaningless_query_is_rejected_with_reason():
    assert hs.query_is_meaningful("的") is False
    assert hs.query_is_meaningful("a") is False
    assert hs.query_is_meaningful("三条验证全部通过") is True
    res = hs.search_hybrid_ex("的", 5, use_cache=False)
    assert res["results"] == []
    assert "输入更具体" in (res.get("reason") or "")
