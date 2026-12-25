from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from kb_core.writing import audit as legacy_audit
from kb_core.writing import draft as legacy_draft
from langbot.pkg.api.application import capabilities
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore


def _service():
    async def context_factory():
        return SimpleNamespace(workspace_uuid='ws-1')

    return ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(_request_context=context_factory),
    )


def test_product_model_audit_chunks_full_draft_and_reports_coverage(monkeypatch):
    async def fake_llm_model(ap, context, model_uuid):
        return SimpleNamespace(model_entity=SimpleNamespace(uuid=model_uuid))

    async def fake_invoke(ap, context, model, messages, **kwargs):
        prompt = messages[-1]['content']
        if 'TAIL_CLAIM' in prompt:
            return SimpleNamespace(content=json.dumps([{
                '原文片段': 'TAIL_CLAIM', '规范原文': '素材依据',
                '不符合点': '尾部未覆盖', '修改建议': '补写尾部',
                '严重程度': '低', '类型': '其他',
            }], ensure_ascii=False))
        return SimpleNamespace(content='[]')

    monkeypatch.setattr(capabilities, 'llm_model', fake_llm_model)
    monkeypatch.setattr(capabilities, 'invoke_llm', fake_invoke)
    service = _service()
    text = 'A' * 7000 + 'TAIL_CLAIM'
    case = {
        'model_uuid': 'test-model',
        'materials': [{'text': '素材依据'}],
        'draft': {'text': text},
    }
    report = {}

    rows = asyncio.run(service._model_audit_rows(
        case, text, legacy_audit, legacy_draft, report=report
    ))

    assert any(row.get('原文片段') == 'TAIL_CLAIM' for row in rows)
    assert report['model_checked'] is True
    assert report['model_attempts'] == 2
    assert report['model_coverage']['text_ranges'] == [[0, 7000], [7000, len(text)]]
    assert report['model_coverage']['covered_text_chars'] == len(text)


def test_product_selfcheck_records_model_failure_not_checked(tmp_path, monkeypatch):
    async def fake_llm_model(ap, context, model_uuid):
        return SimpleNamespace(model_entity=SimpleNamespace(uuid=model_uuid))

    async def fake_invoke(*args, **kwargs):
        raise RuntimeError('model selfcheck down')

    monkeypatch.setattr(capabilities, 'llm_model', fake_llm_model)
    monkeypatch.setattr(capabilities, 'invoke_llm', fake_invoke)
    store = WritingCaseStore(tmp_path / 'cases')
    store.save({
        'case_id': 'case-model-failure',
        'task_text': '说明系统选型。',
        'profile_id': 'notice',
        'profile': {'id': 'notice', 'sections': []},
        'spec': {'task_text': '说明系统选型。', 'sections': []},
        'materials': [{'text': '素材依据。'}],
        'route': {},
        'draft': {'text': '正文内容。'},
        'model_uuid': 'test-model',
        'round': 1,
    })
    service = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(_request_context=lambda: asyncio.sleep(0, result=SimpleNamespace(workspace_uuid='ws-1'))),
        cases=store,
    )

    checked = asyncio.run(service.selfcheck_case({
        'case_id': 'case-model-failure', 'draft': '正文内容。',
    }))

    assert checked['model_checked'] is False
    stored = store.get('case-model-failure')
    audit = stored['audit']
    assert audit['model_checked'] is False
    assert audit['model_status'] == 'failed'
    assert audit['model_errors']
    assert 'model selfcheck down' in audit['model_errors'][0]['error']
