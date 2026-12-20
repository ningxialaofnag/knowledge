from __future__ import annotations

import pytest

from kb_core.tools.registry import ToolError
from kb_core.workflows import long_doc


def test_need_only_rejects_empty_spec(monkeypatch):
    empty_spec = {
        'doctype': '', 'template': '', 'subject': '', 'audience': '',
        'purpose': '', 'issuer': '', 'constraints': [], 'assumptions': [],
        'clarify': [], 'title': '',
    }
    monkeypatch.setattr(long_doc.NS, 'parse_need', lambda *a, **kw: dict(empty_spec))
    with pytest.raises(ToolError, match='没能解析出需求规格'):
        long_doc.generate('写个东西', need_only=True)


def test_need_only_accepts_constraints_only_spec(monkeypatch):
    spec = {
        'constraints': [{'id': 'R1', 'text': '不超过 2000 字', 'kind': 'amount'}],
    }
    monkeypatch.setattr(long_doc.NS, 'parse_need', lambda *a, **kw: spec)
    result = long_doc.generate('写个东西', need_only=True)
    assert result['ok'] is True
    assert '不超过 2000 字' in result['report']
