from __future__ import annotations

from kb_core import qa as Q


def test_clip_to_query_keeps_fact_at_tail():
    q = "课题二的经费是多少？"
    assert Q._clip_to_query("只有596万元", q) == "只有596万元"
    assert Q._clip_to_query("", q) == ""
    assert Q._clip_to_query(None, q) == ""

    tail = ("无关内容。" * 200) + "课题一经费260万元；课题二“300MW机组”科研经费596万元。"
    c = Q._clip_to_query(tail, q, 700)
    assert "596" in c
    assert len(c) <= 702
    assert c.startswith("…")


def test_clip_to_query_centers_fact_and_falls_back():
    q = "课题二的经费是多少？"
    mid = ("前置内容。" * 250) + "课题二“300MW机组”科研经费596万元。" + ("后置内容。" * 250)
    c2 = Q._clip_to_query(mid, q, 700)
    pos = c2.find("596")
    assert pos >= 0
    assert 0.25 <= pos / max(len(c2), 1) <= 0.75
    assert "前置内容" in c2 and "后置内容" in c2

    assert Q._clip_to_query("x" * 900, "") == "x" * 700
    nohit = Q._clip_to_query("完全无关的一大段。" * 100, "配电柜接地电阻", 300)
    assert nohit.startswith("完全无关")


def test_query_terms_and_evidence_block():
    terms = Q._query_terms("课题二的经费是多少？")
    assert "课题二" in terms
    assert not any(all(ch in Q._STOP_CH for ch in t) for t in terms)
    assert Q._query_terms("") == set()

    tail = ("无关内容。" * 200) + "课题二科研经费596万元。"
    ev = [{"n": 1, "source": "某表.xlsx", "text": tail}]
    blk = Q._evidence_block(ev, "课题二的经费是多少？")
    assert "596" in blk
    assert "[1] 来源：某表.xlsx" in blk
