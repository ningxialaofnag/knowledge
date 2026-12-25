from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from kb_core.writing import audit as legacy_audit
from kb_core.writing import draft as legacy_draft
from langbot.pkg.api.application import capabilities
from langbot.pkg.product.writing import ProductWritingService


def test_product_model_audit_uses_normalized_severity_and_forced_gate(monkeypatch):
    async def context_factory():
        return SimpleNamespace(workspace_uuid='ws-1')

    async def fake_llm_model(ap, context, model_uuid):
        return SimpleNamespace(model_entity=SimpleNamespace(uuid=model_uuid))

    async def fake_invoke(ap, context, model, messages, **kwargs):
        return SimpleNamespace(content=json.dumps([
            {
                '原文片段': '年度安排', '规范原文': '必须每年测评',
                '不符合点': '漏写必须每年测评的强制要求',
                '修改建议': '补写年度测评', '严重程度': '中', '类型': '强制遗漏',
            },
            {
                '原文片段': '标题', '规范原文': '标题宜简洁',
                '不符合点': '标题略长', '修改建议': '精简标题',
                '严重程度': '低', '类型': '其他',
            },
        ], ensure_ascii=False))

    monkeypatch.setattr(capabilities, 'llm_model', fake_llm_model)
    monkeypatch.setattr(capabilities, 'invoke_llm', fake_invoke)
    service = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(_request_context=context_factory),
    )
    case = {
        'model_uuid': 'test-model',
        'draft': {'text': '年度安排。'},
        'materials': [{'text': '必须每年测评。'}],
    }

    rows = asyncio.run(
        service._model_audit_rows(case, '年度安排。', legacy_audit, legacy_draft)
    )

    assert [row['严重程度'] for row in rows] == ['高', '低']
