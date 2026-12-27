"""S-708：检索证据摘录必须围绕命中词，不能把命中词截在 600 字之外。"""
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_search_excerpt_centers_on_match():
    html = (REPO_ROOT / "templates" / "main.html").read_text(encoding="utf-8")
    assert "function _searchExcerpt(text, limit)" in html
    assert "_searchHighlight(_searchExcerpt(r.text||'',600))" in html
    assert "_searchHighlight((r.text||'').slice(0,600))" not in html
    # 命中词位于 600 字之后时，摘录以命中位置为锚点向两侧展开。
    assert "at-Math.floor(max*0.35)" in html
    assert "return (start>0?'…':'')+s.slice(start,end)" in html
