"""A-08：非 RAG 运行依赖 beautifulsoup4 / pynacl 可导入且真实使用。"""

from __future__ import annotations


def test_bs4_and_nacl_importable_and_web_page_extracts():
    import bs4  # noqa: F401
    import nacl  # noqa: F401

    from langbot.pkg.utils.web_page import _extract

    title, text, links = _extract(
        '<html><head><title>测试页</title></head><body><nav>导航</nav>'
        '<main><p>正文内容</p><a href="/next">下一页</a></main></body></html>',
        'https://example.com/start',
    )
    assert title == '测试页'
    assert '正文内容' in text
    assert ('下一页', 'https://example.com/next') in links
    assert '导航' not in text
