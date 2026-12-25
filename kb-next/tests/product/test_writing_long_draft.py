"""W-14 / S-516：长原稿全文入 case、分段处理、全文校验与覆盖记录。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.writing import (
    ProductWritingService,
    WritingCaseStore,
    _brief,
    build_task_writing_graph,
    build_writing_graph,
)
from langbot.pkg.product.writing_long_draft import (
    LONG_DRAFT_CHUNK_CHARS,
    LongDraftError,
    bounded_preview,
    coverage_entry,
    merge_issue_answers,
    pair_segments,
    preview_for_prompt,
    run_writing_long_draft,
    split_spans,
)
from langbot.pkg.product.writing_prep import ProductWritingPrepService

TASK_ROLES = {
    'write': ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'],
    'revise': ['A1', 'A2', 'A4', 'A5', 'A6', 'A7', 'A8'],
    'review': ['A1', 'A5', 'A6', 'A8'],
    'polish': ['A1', 'A7', 'A8'],
}
TAIL_MARK = 'TAIL-SENTINEL-2026'
TAIL_NUMBER = '98.7%'
ORIGINAL = (
    '一、总体要求\n\n'
    '2026年要完成50%的整改任务。\n\n'
    '二、主要措施\n\n'
    '加强检查。'
)


def _make_long_draft(min_chars: int = 30000) -> str:
    """构造一份带编号章节、数字、且尾部在 24000 字之后的原稿。"""

    parts = [
        '一、总体要求\n\n'
        '2026年要完成50%的整改任务，各单位按季度报送进展。\n\n',
        '二、主要措施\n\n'
        '加强检查，完善台账，对发现的问题限期整改。\n\n',
    ]
    index = 3
    while sum(len(item) for item in parts) < min_chars - 600:
        parts.append(
            f'{index}、具体事项{index}\n\n'
            f'第{index}项工作由责任单位牵头，于2026年12月前完成。'
            '要建立清单，逐项复核，确保措施落地见效。\n\n'
        )
        index += 1
    parts.append(
        f'九、附则\n\n'
        f'尾部条款保留数字{TAIL_NUMBER}与标记{TAIL_MARK}，未经批准不得改动。'
    )
    return ''.join(parts)


def _make_exact_long_draft(total: int = 100000) -> str:
    body = _make_long_draft()
    head, sep, tail = body.rpartition('九、附则')
    padding = total - len(body)
    assert padding >= 0
    draft = head + ('补充说明内容。' * (padding // 7 + 1))[:padding] + sep + tail
    assert len(draft) == total
    return draft


def _plan(task: str) -> dict:
    return {
        'route_version': 'route-v2',
        'skills': [
            {
                'id': f'{task}-task',
                'role': 'task',
                'name': task,
                'task': [task],
                'roles': list(TASK_ROLES[task]),
                'deliverable': '审校意见' if task == 'review' else f'{task}交付',
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
            }
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'catalog_snapshot': 'snap-test',
        'catalog_size': 4,
        'model': {},
    }


def _service(tmp_path) -> ProductWritingService:
    return ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )


def _prepare(
    service: ProductWritingService, task: str, draft: str
) -> dict:
    return asyncio.run(
        service.prepare_case(
            {
                'text': f'{task}这份稿子',
                'profile': 'default',
                'materials': [],
                'retrieval': False,
                'prep': {
                    'task_type': task,
                    'route_plan': _plan(task),
                    'base_draft': draft,
                },
            }
        )
    )


def _polish_payload(case_id: str, revised: str) -> dict:
    return {
        'case_id': case_id,
        'round': 1,
        'task': 'polish',
        'text': json.dumps(
            {
                'revised': revised,
                'changes': [
                    {
                        'before': '加强检查，完善台账，对发现的问题限期整改。',
                        'after': '加强检查，完善工作台账，对发现的问题限期整改。',
                        'why': '语言更顺',
                    }
                ],
            },
            ensure_ascii=False,
        ),
    }


def test_prepare_persists_full_long_original_draft(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    assert len(draft) > 24000 and draft.endswith('未经批准不得改动。')
    prepared = _prepare(service, 'polish', draft)

    assert prepared['original_draft'] == draft
    assert prepared['original_draft_chars'] == len(draft)
    case_id = prepared['case_id']
    case = service.cases.get(case_id)
    assert case['original_draft'] == draft
    assert case['draft']['text'] == draft
    assert TAIL_MARK in case['original_draft']
    raw = json.loads(service.cases.path(case_id).read_text(encoding='utf-8'))
    assert raw['original_draft'] == draft
    assert len(raw['original_draft']) == len(draft)


def test_prepare_returns_full_text_and_labeled_preview_for_long_draft(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    assert len(prepared['original_draft']) == len(draft)
    preview = prepared['original_draft_preview']
    assert preview != draft and len(preview) < len(draft)
    assert '预览' in preview
    assert str(len(draft)) in preview
    assert TAIL_MARK not in preview
    coverage = prepared['original_draft_coverage']
    assert coverage['total_chars'] == len(draft)
    assert coverage['covered_chars'] == len(draft)
    assert coverage['truncated'] is False
    assert coverage['segments'] >= 2


def test_polish_long_tail_wording_change_applies_and_keeps_tail(
    tmp_path, monkeypatch
) -> None:
    """尾部仅语言变化的润色不能被误判成结构变化而回退到截断稿。"""

    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    revised = draft.replace(
        '加强检查，完善台账，对发现的问题限期整改。',
        '加强检查，完善工作台账，对发现的问题限期整改。',
    )
    revised = revised.replace('未经批准不得改动。', '未经批准不得擅自改动。')
    result = asyncio.run(
        service.collect_revision(_polish_payload(prepared['case_id'], revised))
    )
    assert result['applied'] is True
    assert result['text'] == revised
    assert result['text'].endswith('未经批准不得擅自改动。')
    assert TAIL_MARK in result['text']
    assert len(result['text']) == len(revised)
    case = service.cases.get(prepared['case_id'])
    assert case['draft']['text'] == revised
    assert case['original_draft'] == draft


def test_polish_tail_structure_change_rejects_and_keeps_full_original(
    tmp_path, monkeypatch
) -> None:
    """尾部新增章节必须判为结构变化；回退目标是完整原稿而不是 24000 截断稿。"""

    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    revised = draft + '\n\n十、新增章节\n\n未经批准不得新增条款。'
    result = asyncio.run(
        service.collect_revision(_polish_payload(prepared['case_id'], revised))
    )
    assert result['applied'] is False
    assert '章节结构' in result['summary']
    assert result['text'] == draft
    assert len(result['text']) == len(draft)
    assert TAIL_MARK in result['text']


def test_polish_tail_number_change_fails_full_text_gate(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    revised = draft.replace(TAIL_NUMBER, '99.8%')
    collected = asyncio.run(
        service.collect_revision(_polish_payload(prepared['case_id'], revised))
    )
    assert collected['applied'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'items': json.dumps(
                    {
                        'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}],
                        'verdict': 'pass',
                    },
                    ensure_ascii=False,
                ),
                'draft': revised,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is False
    assert any(item['name'] == '数字和事实未被改动' for item in final['items'])


def test_text_helpers_use_full_texts_for_long_draft() -> None:
    draft = _make_long_draft()
    out = _brief(
        {'task_text': '请润色'},
        {'id': 'default', 'name': '默认', 'sections': ['总体要求']},
        [],
        prep={
            'brief': {'task': '请润色'},
            'plan': {'title': '润色', 'sections': []},
            'evidence': {'items': [], 'gaps': []},
            'base_draft': draft,
        },
    )
    assert '预览' in out
    assert str(len(draft)) in out
    assert TAIL_MARK not in out


def test_task_context_labels_preview_with_total_chars(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'review', draft)
    prep = ProductWritingPrepService(SimpleNamespace(), SimpleNamespace(writing=service))
    context = prep._case_task_context(prepared['case_id'])
    assert len(context['original_draft']) < len(draft)
    assert '预览' in context['original_draft']
    assert str(len(draft)) in context['original_draft']


def test_task_graph_marks_long_draft_nodes_without_changing_role_skeleton() -> None:
    base = build_writing_graph()
    for task, node_id in (
        ('review', 'review_final'),
        ('revise', 'task_draft'),
        ('revise', 'task_revise'),
        ('polish', 'task_revise'),
        ('polish', 'review_final'),
    ):
        graph = build_task_writing_graph(task, base_graph=base)
        node = next(item for item in graph['nodes'] if item['id'] == node_id)
        assert '_writing_long_draft' in node['config']['agent']
    polish = build_task_writing_graph('polish', base_graph=base)
    nodes = {node['id']: node for node in polish['nodes']}
    assert 'prepare.result.original_draft_preview' in nodes['task_revise']['config']['input']
    assert '{{ prepare.result.original_draft }}' not in nodes['task_revise']['config']['input']


def test_split_spans_is_lossless_and_covers_tail() -> None:
    draft = _make_exact_long_draft(100000)
    spans = split_spans(draft)
    assert len(spans) >= 2
    assert ''.join(item['text'] for item in spans) == draft
    assert sum(len(item['text']) for item in spans) == len(draft)
    assert spans[0]['start'] == 0 and spans[-1]['end'] == len(draft)
    assert all(item['end'] - item['start'] <= LONG_DRAFT_CHUNK_CHARS for item in spans)
    assert all(a['end'] == b['start'] for a, b in zip(spans, spans[1:]))
    assert TAIL_MARK in spans[-1]['text']
    coverage = coverage_entry(len(draft), [(item['start'], item['end']) for item in spans])
    assert coverage['covered_chars'] == len(draft)
    assert coverage['truncated'] is False
    assert len(coverage['ranges']) == len(spans)
    assert '预览' in preview_for_prompt(draft)
    assert '预览' in bounded_preview(draft)


def test_prepare_accepts_100k_draft_and_returns_full_text(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_exact_long_draft(100000)
    prepared = _prepare(service, 'polish', draft)
    assert prepared['original_draft'] == draft
    assert prepared['original_draft_chars'] == 100000
    preview = prepared['original_draft_preview']
    assert len(preview) < 2000
    assert '预览' in preview and '100000' in preview
    case = service.cases.get(prepared['case_id'])
    assert case['original_draft'] == draft
    assert case['draft']['text'] == draft
    coverage = case['original_draft_coverage']
    assert coverage['total_chars'] == 100000
    assert coverage['covered_chars'] == 100000
    assert coverage['truncated'] is False
    assert coverage['segments'] == len(split_spans(draft))
    assert coverage['threshold'] == 24000
    assert coverage['chunk_chars'] == LONG_DRAFT_CHUNK_CHARS


def test_short_draft_keeps_existing_behavior(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = ORIGINAL
    prepared = _prepare(service, 'polish', draft)
    assert prepared['original_draft'] == draft
    assert prepared['original_draft_preview'] == draft
    coverage = prepared['original_draft_coverage']
    assert coverage['mode'] == 'full'
    assert coverage['segments'] == 1
    assert coverage['truncated'] is False
    revised = draft.replace('加强检查。', '加强检查，确保整改闭环。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'task': 'polish',
                'text': json.dumps({'revised': revised, 'changes': []}, ensure_ascii=False),
            }
        )
    )
    assert collected['applied'] is True
    assert collected['text'] == revised
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'items': json.dumps(
                    {
                        'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}],
                        'verdict': 'pass',
                    },
                    ensure_ascii=False,
                ),
                'draft': revised,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True


def test_short_base_draft_brief_has_no_preview_marker() -> None:
    out = _brief(
        {'task_text': '请润色'},
        {'id': 'default', 'name': '默认', 'sections': []},
        [],
        prep={
            'brief': {'task': '请润色'},
            'plan': {'title': '润色', 'sections': []},
            'evidence': {'items': [], 'gaps': []},
            'base_draft': '短原稿。',
        },
    )
    assert '短原稿。' in out
    assert '预览' not in out


def _task_base_text(task: str, node_id: str, *, draft_preview: str, final_preview: str = '') -> str:
    graph = build_task_writing_graph(task)
    node = next(item for item in graph['nodes'] if item['id'] == node_id)
    text = str(node['config']['input'])
    text = text.replace('{{ prepare.result.brief }}', 'BRIEF')
    text = text.replace('{{ prepare.result.skill_block }}', 'SKILL')
    text = text.replace('{{ prepare.result.original_draft_preview }}', draft_preview)
    text = text.replace('{{ task_capture.result.text_preview }}', draft_preview)
    text = text.replace('{{ task_collect.result.text_preview }}', final_preview or draft_preview)
    return text


def test_long_draft_agent_text_strategy_covers_tail_and_merges(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'revise', draft)
    base_text = _task_base_text(
        'revise', 'task_draft', draft_preview=preview_for_prompt(draft)
    )
    calls: list[dict] = []

    async def fake_run_agent(
        ap, runtime, message, *, config, text, deliver, use_history, step_id, processor_id=None
    ):
        calls.append(
            {
                'text': text,
                'config': config,
                'deliver': deliver,
                'use_history': use_history,
                'step_id': step_id,
            }
        )
        return f'REVISED-SEG-{len(calls)}'

    monkeypatch.setattr('langbot.pkg.workflow.agents.run_agent', fake_run_agent)
    result = asyncio.run(
        run_writing_long_draft(
            SimpleNamespace(product_writing=service),
            SimpleNamespace(),
            {},
            plain_config={'runner': {'id': 'builtin:test'}},
            marker={
                'case_id': prepared['case_id'],
                'stage': 'revise.draft',
                'source': 'original_draft',
                'strategy': 'text',
                'round': 1,
            },
            text=base_text,
            step_id='task_draft',
            processor_id=None,
        )
    )
    spans = split_spans(draft)
    assert len(calls) == len(spans)
    assert sum(TAIL_MARK in item['text'] for item in calls) == 1
    assert all('系统分段' in item['text'] for item in calls)
    assert all('prepare.result' not in item['text'] for item in calls)
    assert all(item['deliver'] is False and item['use_history'] is False for item in calls)
    expected = ''.join(
        f'REVISED-SEG-{index}'
        + draft[span['start'] : span['end']][
            len(draft[span['start'] : span['end']].rstrip()) :
        ]
        for index, span in enumerate(spans, 1)
    )
    assert result == expected
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages'][
        'revise.draft.round1'
    ]
    assert coverage['total_chars'] == len(draft)
    assert coverage['covered_chars'] == len(draft)
    assert coverage['segments'] == len(spans)
    assert coverage['truncated'] is False
    assert coverage['ranges'] == [[span['start'], span['end']] for span in spans]


def test_long_draft_agent_json_revised_merges_tail_and_changes(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    base_text = _task_base_text(
        'polish', 'task_revise', draft_preview=preview_for_prompt(draft)
    )
    calls: list[str] = []

    async def fake_run_agent(
        ap, runtime, message, *, config, text, deliver, use_history, step_id, processor_id=None
    ):
        calls.append(text)
        index = len(calls)
        revised = f'POLISHED-SEG-{index}'
        if TAIL_MARK in text:
            revised += ' ' + TAIL_MARK
        return json.dumps(
            {
                'revised': revised,
                'changes': [
                    {'before': f'before-{index}', 'after': f'after-{index}', 'why': f'why-{index}'}
                ],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr('langbot.pkg.workflow.agents.run_agent', fake_run_agent)
    result = asyncio.run(
        run_writing_long_draft(
            SimpleNamespace(product_writing=service),
            SimpleNamespace(),
            {},
            plain_config={'runner': {'id': 'builtin:test'}},
            marker={
                'case_id': prepared['case_id'],
                'stage': 'polish',
                'source': 'original_draft',
                'strategy': 'json_revised',
                'round': 1,
            },
            text=base_text,
            step_id='task_revise',
            processor_id=None,
        )
    )
    spans = split_spans(draft)
    assert len(calls) == len(spans)
    assert sum(TAIL_MARK in item for item in calls) == 1
    data = json.loads(result)
    assert TAIL_MARK in data['revised']
    assert len(data['changes']) == len(spans)
    assert 'POLISHED-SEG-1' in data['revised']
    assert f'POLISHED-SEG-{len(spans)}' in data['revised']
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages']['polish.round1']
    assert coverage['total_chars'] == len(draft)
    assert coverage['covered_chars'] == len(draft)
    assert coverage['segments'] == len(spans)
    assert coverage['truncated'] is False


def test_long_draft_agent_verify_pair_merges_verdicts(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'revise', draft)
    revised = draft.replace('未经批准不得改动。', '未经批准不得擅自改动。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'task': 'revise',
                'text': json.dumps(
                    {
                        'revised': revised,
                        'changes': [
                            {
                                'before': '未经批准不得改动。',
                                'after': '未经批准不得擅自改动。',
                                'why': '语言更顺',
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
            }
        )
    )
    assert collected['applied'] is True
    base_text = _task_base_text(
        'revise',
        'review_final',
        draft_preview=preview_for_prompt(draft),
        final_preview=preview_for_prompt(revised),
    )
    calls: list[str] = []

    async def fake_run_agent(
        ap, runtime, message, *, config, text, deliver, use_history, step_id, processor_id=None
    ):
        calls.append(text)
        index = len(calls)
        return json.dumps(
            {
                'items': [{'name': '复签', 'verdict': 'pass', 'note': f'seg-{index}'}],
                'verdict': 'pass',
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr('langbot.pkg.workflow.agents.run_agent', fake_run_agent)
    result = asyncio.run(
        run_writing_long_draft(
            SimpleNamespace(product_writing=service),
            SimpleNamespace(),
            {},
            plain_config={'runner': {'id': 'builtin:test'}},
            marker={
                'case_id': prepared['case_id'],
                'stage': 'final',
                'source': 'pair',
                'strategy': 'verify_pair',
                'round': 1,
            },
            text=base_text,
            step_id='review_final',
            processor_id=None,
        )
    )
    segments = pair_segments(draft, revised)
    assert len(calls) == len(segments) >= 2
    assert any(TAIL_MARK in text for text in calls)
    data = json.loads(result)
    assert data['verdict'] == 'pass'
    assert len(data['items']) == 1
    assert data['items'][0]['name'] == '复签'
    assert f'seg-{len(calls)}' in data['items'][0]['note']
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages']['final.round1']
    assert coverage['total_chars'] == len(revised)
    assert coverage['covered_chars'] == len(revised)
    assert coverage['segments'] == len(segments)
    assert coverage['truncated'] is False
    assert coverage['original_total_chars'] == len(draft)
    assert coverage['original_covered_chars'] == len(draft)
    assert coverage['original_truncated'] is False


def test_long_draft_agent_short_path_records_full_coverage_without_chunking(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'polish', ORIGINAL)
    base_text = _task_base_text('polish', 'task_revise', draft_preview=ORIGINAL)

    async def fake_run_agent(*args, **kwargs):
        raise AssertionError('短稿不应走分段 helper 的模型调用')

    monkeypatch.setattr('langbot.pkg.workflow.agents.run_agent', fake_run_agent)
    result = asyncio.run(
        run_writing_long_draft(
            SimpleNamespace(product_writing=service),
            SimpleNamespace(),
            {},
            plain_config={'runner': {'id': 'builtin:test'}},
            marker={
                'case_id': prepared['case_id'],
                'stage': 'polish',
                'source': 'original_draft',
                'strategy': 'json_revised',
                'round': 1,
            },
            text=base_text,
            step_id='task_revise',
            processor_id=None,
        )
    )
    assert result is None
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages']['polish.round1']
    assert coverage['mode'] == 'full'
    assert coverage['segments'] == 1
    assert coverage['total_chars'] == len(ORIGINAL)
    assert coverage['covered_chars'] == len(ORIGINAL)
    assert coverage['truncated'] is False


def test_long_draft_agent_invalid_chunk_fails_closed(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    base_text = _task_base_text(
        'polish', 'task_revise', draft_preview=preview_for_prompt(draft)
    )
    calls = 0

    async def fake_run_agent(
        ap, runtime, message, *, config, text, deliver, use_history, step_id, processor_id=None
    ):
        nonlocal calls
        calls += 1
        if calls == 2:
            return 'not-json'
        return json.dumps({'revised': 'ok', 'changes': []}, ensure_ascii=False)

    monkeypatch.setattr('langbot.pkg.workflow.agents.run_agent', fake_run_agent)
    with pytest.raises(LongDraftError):
        asyncio.run(
            run_writing_long_draft(
                SimpleNamespace(product_writing=service),
                SimpleNamespace(),
                {},
                plain_config={'runner': {'id': 'builtin:test'}},
                marker={
                    'case_id': prepared['case_id'],
                    'stage': 'polish',
                    'source': 'original_draft',
                    'strategy': 'json_revised',
                    'round': 1,
                },
                text=base_text,
                step_id='task_revise',
                processor_id=None,
            )
        )
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages']['polish.round1']
    assert coverage['truncated'] is True
    assert coverage['covered_chars'] < len(draft)


def test_parallel_review_chunks_long_draft_and_records_coverage(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'review', draft)
    graph = build_writing_graph()

    async def stored():
        return 'wf-test', {'graph': graph}

    monkeypatch.setattr(service, '_stored_workflow', stored)
    calls: list[dict] = []

    async def api(action, payload, message):
        assert action == 'run_agent'
        calls.append(payload)
        role = 'initial' if ':initial' in payload['step_id'] else 'detailed'
        segment = 1
        if ':seg' in payload['step_id']:
            segment = int(payload['step_id'].rsplit(':seg', 1)[1])
        return {
            'text': json.dumps(
                {
                    'issues': [
                        {
                            'loc': f'第{segment}段',
                            'problem': f'{role}-seg{segment}',
                            'severity': 'medium',
                            'fix': '核对',
                        }
                    ]
                },
                ensure_ascii=False,
            )
        }

    preview = preview_for_prompt(draft)
    initial_input = f'【任务】\n请审校\n\n【待审校原稿】\n{preview}\n\n只审结构。只输出 JSON issues。'
    detailed_input = f'【任务】\n请审校\n\n【待审校原稿】\n{preview}\n\n只审事实。只输出 JSON issues。'
    result = asyncio.run(
        service.parallel_review_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'initial_input': initial_input,
                'detailed_input': detailed_input,
            },
            runtime=SimpleNamespace(api=api, step_listener=None),
            message={},
        )
    )
    spans = split_spans(draft)
    assert len(calls) == len(spans) * 2
    assert sum(TAIL_MARK in item['text'] for item in calls) == 2
    assert all('系统分段' in item['text'] for item in calls)
    initial_data = json.loads(result['initial'])
    detailed_data = json.loads(result['detailed'])
    assert len(initial_data['issues']) == len(spans)
    assert len(detailed_data['issues']) == len(spans)
    assert any(row['problem'] == f'initial-seg{len(spans)}' for row in initial_data['issues'])
    assert any(row['problem'] == f'detailed-seg{len(spans)}' for row in detailed_data['issues'])
    case = service.cases.get(prepared['case_id'])
    for role in ('initial', 'detailed'):
        coverage = case['coverage']['stages'][f'parallel_review.round1.{role}']
        assert coverage['total_chars'] == len(draft)
        assert coverage['covered_chars'] == len(draft)
        assert coverage['segments'] == len(spans)
        assert coverage['truncated'] is False
        assert coverage['ranges'] == [[span['start'], span['end']] for span in spans]
    assert case['parallel_reviews']['1']['coverage']['initial']['segments'] == len(spans)


def test_parallel_review_short_task_keeps_single_call(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'review', ORIGINAL)
    graph = build_writing_graph()

    async def stored():
        return 'wf-test', {'graph': graph}

    monkeypatch.setattr(service, '_stored_workflow', stored)
    calls: list[dict] = []
    answer = json.dumps({'issues': []}, ensure_ascii=False)

    async def api(action, payload, message):
        calls.append(payload)
        return {'text': answer}

    initial_input = f'【待审校原稿】\n{ORIGINAL}\n\n只审结构。'
    detailed_input = f'【待审校原稿】\n{ORIGINAL}\n\n只审事实。'
    result = asyncio.run(
        service.parallel_review_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'initial_input': initial_input,
                'detailed_input': detailed_input,
            },
            runtime=SimpleNamespace(api=api, step_listener=None),
            message={},
        )
    )
    assert len(calls) == 2
    assert {item['step_id'] for item in calls} == {
        'parallel_review:1:initial',
        'parallel_review:1:detailed',
    }
    assert result['initial'] == answer and result['detailed'] == answer
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages'][
        'parallel_review.round1.initial'
    ]
    assert coverage['mode'] == 'full'
    assert coverage['segments'] == 1
    assert coverage['total_chars'] == len(ORIGINAL)
    assert coverage['truncated'] is False


def test_gate_final_and_collect_use_full_case_text_when_draft_is_preview_or_missing(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'polish', draft)
    revised = draft.replace('未经批准不得改动。', '未经批准不得擅自改动。')
    collected = asyncio.run(
        service.collect_revision(_polish_payload(prepared['case_id'], revised))
    )
    assert collected['applied'] is True
    assert collected['text_preview'] == preview_for_prompt(revised)
    passing = json.dumps(
        {
            'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}],
            'verdict': 'pass',
        },
        ensure_ascii=False,
    )
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'items': passing,
                'draft': preview_for_prompt(revised),
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True
    case = service.cases.get(prepared['case_id'])
    checks = case['coverage']['stages']['polish.final_checks.round1']
    assert checks['total_chars'] == len(revised)
    assert checks['covered_chars'] == len(revised)
    assert checks['original_total_chars'] == len(draft)
    assert checks['original_covered_chars'] == len(draft)
    assert checks['structure_checked'] is True
    assert checks['numbers_checked'] is True
    assert checks['truncated'] is False
    assert checks['original_truncated'] is False
    packed = asyncio.run(
        service.pack_task_case({'case_id': prepared['case_id'], 'task': 'polish'}, success=True)
    )
    original_doc = open(packed['deliverables']['original_md']['path'], encoding='utf-8').read()
    diff_doc = open(packed['deliverables']['diff_md']['path'], encoding='utf-8').read()
    assert TAIL_MARK in original_doc
    assert '覆盖范围' in diff_doc and '覆盖记录' in diff_doc
    # 不传 draft 时同样从 case 读取全文，不会因为空稿误判。
    final_again = asyncio.run(
        service.gate_final_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'items': passing,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final_again['all_pass'] is True


def test_merge_issue_answers_keeps_parse_error_for_invalid_chunk() -> None:
    merged = merge_issue_answers(['{"issues": []}', 'not-json'])
    assert 'issues' not in merged or merged.startswith('分段审校')
    assert '分段审校' in merged


def test_gate_review_without_draft_uses_full_case_draft(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    draft = _make_long_draft()
    prepared = _prepare(service, 'review', draft)
    result = asyncio.run(
        service.gate_review_case(
            {
                'case_id': prepared['case_id'],
                'stage': 'initial',
                'round': 1,
                'text': json.dumps(
                    {
                        'issues': [
                            {
                                'loc': '九、附则',
                                'problem': '数字缺依据',
                                'severity': 'high',
                                'fix': '补依据',
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                'task': 'review',
            }
        )
    )
    assert result['pass'] is True
    coverage = service.cases.get(prepared['case_id'])['coverage']['stages'][
        'review.gate_review.round1.initial'
    ]
    assert coverage['total_chars'] == len(draft)
    assert coverage['covered_chars'] == len(draft)
    assert coverage['truncated'] is False


def test_legacy_case_without_coverage_fields_still_works(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'polish', ORIGINAL)
    case = service.cases.get(prepared['case_id'])
    for key in ('original_draft_chars', 'original_draft_coverage', 'coverage'):
        case.pop(key, None)
    service.cases.save(case)
    revised = ORIGINAL.replace('加强检查。', '加强检查，确保整改闭环。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'task': 'polish',
                'text': json.dumps({'revised': revised, 'changes': []}, ensure_ascii=False),
            }
        )
    )
    assert collected['applied'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'items': json.dumps(
                    {
                        'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}],
                        'verdict': 'pass',
                    },
                    ensure_ascii=False,
                ),
                'draft': revised,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True
    case = service.cases.get(prepared['case_id'])
    assert 'polish.collect.round1' in case['coverage']['stages']


def test_workflow_run_agent_uses_long_draft_hook_only_with_marker(monkeypatch) -> None:
    from langbot.pkg.workflow import agents as workflow_agents

    captured: dict = {}

    async def fake_helper(
        ap, runtime, message, *, plain_config, marker, text, step_id, processor_id
    ):
        captured.update(
            {
                'plain_config': plain_config,
                'marker': marker,
                'text': text,
                'step_id': step_id,
            }
        )
        return 'merged-answer'

    monkeypatch.setattr(
        'langbot.pkg.product.writing_long_draft.run_writing_long_draft', fake_helper
    )
    result = asyncio.run(
        workflow_agents.run_agent(
            SimpleNamespace(),
            SimpleNamespace(),
            {},
            config={
                'runner': {'id': 'builtin:test'},
                '_writing_long_draft': {
                    'case_id': 'case-1',
                    'stage': 'polish',
                    'source': 'original_draft',
                    'strategy': 'json_revised',
                    'round': 1,
                },
            },
            text='TEMPLATE',
            deliver=False,
            use_history=False,
            step_id='task_revise',
            processor_id=None,
        )
    )
    assert result == 'merged-answer'
    assert '_writing_long_draft' not in captured['plain_config']
    assert captured['plain_config']['runner'] == {'id': 'builtin:test'}
    assert captured['marker']['case_id'] == 'case-1'
    assert captured['text'] == 'TEMPLATE'
    assert captured['step_id'] == 'task_revise'


def test_pair_segments_caps_original_context_for_single_line_long_draft() -> None:
    original = '甲' * 30000 + '尾标记'
    final = original.replace('尾标记', '尾标记改')
    segments = pair_segments(original, final)
    assert len(segments) >= 2
    assert all(len(item['orig_text']) <= LONG_DRAFT_CHUNK_CHARS * 2 for item in segments)
    coverage = coverage_entry(
        len(original), [(item['orig_start'], item['orig_end']) for item in segments]
    )
    assert coverage['covered_chars'] == len(original)
    assert coverage['truncated'] is False
    assert '尾标记改' in segments[-1]['final_text']


def test_prepare_input_length_limit_still_100k() -> None:
    from langbot.pkg.api.application.writing_operations import WritingPrepareInput

    payload = WritingPrepareInput(text='x' * 100000)
    assert len(payload.text) == 100000
    with pytest.raises(Exception):
        WritingPrepareInput(text='x' * 100001)
