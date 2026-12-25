from __future__ import annotations

import asyncio
from types import SimpleNamespace

from kb_core import qa
from kb_core.writing import router as legacy_router
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore


def test_prepare_surfaces_retrieval_failure_and_keeps_case_auditable(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('vector store down')

    monkeypatch.setattr(qa, 'retrieve', fail)
    monkeypatch.setattr(legacy_router, '_external', lambda *args, **kwargs: ([], False))
    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )

    prepared = asyncio.run(service.prepare_case({
        'text': '写一份关于冬季培训的通知',
        'profile': 'notice',
        'materials': [],
    }))

    assert prepared['retrieval_errors']
    assert prepared['retrieval_error']
    assert prepared['has_retrieval_errors'] is True
    assert '检索异常' in prepared['summary']
    assert '后端失败，不等同于无命中' in prepared['summary']
    stored = service.cases.get(prepared['case_id'])
    assert stored['route']['retrieval_errors']
    assert stored['route']['retrieval_error']
