"""S-720：confirm 把 prep.mode=quick 传给写正文，运行时自动选择快写图。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore


async def _async_value(value):
    return value


def test_run_selects_fast_graph_for_quick_prep(tmp_path, monkeypatch) -> None:
    captured: dict = {}

    class _WorkflowService:
        async def execute_workflow(self, execution, workflow_uuid, **kwargs):
            captured['runtime'] = kwargs['runtime']
            return 'exec-1', kwargs['runtime']

        async def get_execution(self, context, workflow_uuid, execution_uuid):
            return {'steps': []}

    ap = SimpleNamespace(workflow_service=_WorkflowService())
    webchat = SimpleNamespace(
        skill_preloader=None,
        ensure_local_owner=lambda: _async_value('acct-1'),
        _request_context=lambda: _async_value(None),
    )
    writing = ProductWritingService(ap, webchat, cases=WritingCaseStore(tmp_path / 'cases'))

    async def _ensure() -> str:
        return 'wf-1'

    async def _graph(model_uuid='', *, fast=False, quick=False, task='write'):
        captured['fast'] = fast
        captured['quick'] = quick
        return {'nodes': [{'id': 'fast' if fast else 'full'}], 'edges': []}, 'model-1'

    async def _execution(workspace_uuid=None):
        return ExecutionContext(instance_uuid='i', workspace_uuid='w', placement_generation=1)

    monkeypatch.setattr(writing, 'ensure_workflow', _ensure)
    monkeypatch.setattr(writing, '_graph_for_run', _graph)
    monkeypatch.setattr(writing, '_execution_context', _execution)

    result = asyncio.run(
        writing.run(
            {
                'context': SimpleNamespace(workspace_uuid='w'),
                'conversation': {'uuid': 'conv-1'},
                'text': '写一份通知',
                'profile': 'notice',
                'prep': {
                    'mode': 'quick',
                    'profile_id': 'notice',
                    'task_type': 'write',
                    'brief': {'task': '写一份通知'},
                },
            },
            lambda event: _async_value(None),
        )
    )
    assert captured['fast'] is True
    assert captured['quick'] is True
    assert captured['runtime'].writing_run_graph['nodes'][0]['id'] == 'fast'
    assert result['status'] == 'completed'


def test_quick_graph_is_draft_only_and_passes_validation() -> None:
    from langbot.pkg.product.writing import (
        QUICK_WRITING_NODE_TYPES,
        build_quick_writing_graph,
        validate_writing_quick_skeleton,
    )

    graph = build_quick_writing_graph()
    validate_writing_quick_skeleton(graph)
    ids = {node['id'] for node in graph['nodes']}
    assert ids == set(QUICK_WRITING_NODE_TYPES)
    assert 'selfcheck' not in ids and 'final' not in ids
    assert 'review_final' not in ids


def test_quick_gate_strips_markers_and_packs_without_review(tmp_path, monkeypatch) -> None:
    from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore

    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份明天上午9点开全体会议的会议通知，约300字。',
                'profile': 'notice',
                'materials': [
                    {
                        'title': '用户本次需求',
                        'source': '用户输入',
                        'text': '写一份明天上午9点开全体会议的会议通知，约300字。',
                    }
                ],
                'retrieval': False,
                'conversation_id': 'conv-quick',
                'prep': {
                    'mode': 'quick',
                    'task_type': 'write',
                    'profile_id': 'notice',
                    'brief': {
                        'task': '写一份明天上午9点开全体会议的会议通知',
                        'doc_type': '通知',
                        'audience': '全体员工',
                        'length': '约300字',
                        'must_include': ['会议时间：2026年12月29日上午9:00', '参会人员：全体员工'],
                        'must_avoid': [],
                    },
                },
            }
        )
    )
    case_id = prepared['case_id']
    assert service.cases.get(case_id)['quick'] is True
    draft = (
        '【小节】通知缘由\n'
        '经研究，定于2026年12月29日（星期二）上午9:00召开全体会议。'
        '【无检索依据，属于推演内容，需人工确认】\n\n'
        '【小节】有关事项\n'
        '一、会议时间：2026年12月29日（星期二）上午9:00。\n'
        '二、参会人员：全体员工。\n\n'
        '【小节】工作要求\n请全体员工按时参会。\n\n'
        '【小节】联系方式\n联系人：待确认。\n'
    )
    checked = asyncio.run(
        service.gate_draft_case({'case_id': case_id, 'text': draft, 'unsupported': 3})
    )
    assert checked['pass'] is True
    assert '【小节】' not in checked['text']
    assert '无检索依据' not in checked['text']
    stored = service.cases.get(case_id)
    assert stored['finals']['1']['all_pass'] is True
    packed = asyncio.run(service.pack_case({'case_id': case_id}, success=True))
    assert packed['deliverables']['docx']['path']
    assert packed['deliverables']['docx']['path'].endswith('.docx')
