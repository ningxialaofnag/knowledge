from __future__ import annotations

import asyncio
from types import SimpleNamespace

from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore


def test_selfcheck_recomputes_ungrounded_text_and_records_it(tmp_path):
    store = WritingCaseStore(tmp_path / 'cases')
    store.save({
        'case_id': 'case-grounding',
        'task_text': '说明系统选型。',
        'profile_id': 'notice',
        'profile': {'id': 'notice', 'sections': []},
        'spec': {'task_text': '说明系统选型。', 'sections': []},
        'materials': [{'text': '本单位采用自主架构。', 'title': '选型记录'}],
        'route': {'support_text': ''},
        'draft': {'text': '系统采用国密算法加密存储，由信息中心负责日常运维。'},
        'round': 1,
    })
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=store)

    checked = asyncio.run(
        service.selfcheck_case({
            'case_id': 'case-grounding',
            'draft': '系统采用国密算法加密存储，由信息中心负责日常运维。',
        })
    )

    assert '【无检索依据，属于推演内容，需人工确认】' in checked['text']
    assert checked['ungrounded'] >= 1
    stored = store.get('case-grounding')
    assert '【无检索依据，属于推演内容，需人工确认】' in stored['draft']['text']
    assert stored['draft']['unsupported']
    assert any(row.get('无依据') for row in stored['audit']['rows'])
