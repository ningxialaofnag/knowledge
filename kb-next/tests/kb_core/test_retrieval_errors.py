from __future__ import annotations

import sys
from types import SimpleNamespace

from kb_core import qa
from kb_core.writing import pack as P
from kb_core.writing import router as R


def test_internal_retrieval_failure_is_collected_not_reported_as_empty(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('vector store down')

    monkeypatch.setattr(qa, 'retrieve', fail)
    monkeypatch.setattr(R, '_external', lambda *args, **kwargs: ([], False))
    result = R.route({
        'genre': '通知', 'keywords': ['冬季', '培训'],
        'task_text': '写一份关于冬季培训的通知',
    })

    assert result['materials'] == []
    assert result['retrieval_errors']
    first = result['retrieval_errors'][0]
    assert first['lib'] == R.LIB_INTERNAL
    assert 'vector store down' in first['error']
    assert first['query']
    assert 'vector store down' in result['retrieval_error']


def test_external_retrieval_failure_is_collected(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('external db down')

    fake_extlib = SimpleNamespace(
        config=SimpleNamespace(is_enabled=lambda cat: True),
        store=SimpleNamespace(search=fail),
    )
    monkeypatch.setitem(sys.modules, 'extlib', fake_extlib)
    monkeypatch.setattr(R, '_internal', lambda *args, **kwargs: [])
    result = R.route({'genre': '通知', 'keywords': ['冬季'], 'task_text': '写通知'})

    errors = result['retrieval_errors']
    assert errors
    assert any(err['lib'] == R.LIB_STD for err in errors)
    assert any('external db down' in err['error'] for err in errors)


def test_normal_empty_retrieval_has_no_errors(monkeypatch):
    monkeypatch.setattr(qa, 'retrieve', lambda *args, **kwargs: [])
    monkeypatch.setattr(R, '_external', lambda *args, **kwargs: ([], False))
    result = R.route({'genre': '通知', 'keywords': ['冬季'], 'task_text': '写通知'})

    assert result['materials'] == []
    assert result['retrieval_errors'] == []
    assert result['retrieval_error'] == ''


def test_materials_index_discloses_retrieval_failure(tmp_path):
    route_result = {
        'libs_used': [], 'libs_disabled': [],
        'retrieval_errors': [{
            'lib': R.LIB_INTERNAL, 'query': '冬季 培训',
            'error': 'RuntimeError: vector store down',
        }],
    }
    path = P._materials_md([], route_result, str(tmp_path), {})
    text = (tmp_path / '素材索引清单.md').read_text(encoding='utf-8')

    assert path
    assert '检索异常：1 条' in text
    assert '不等同于正常无命中' in text
    assert 'vector store down' in text
