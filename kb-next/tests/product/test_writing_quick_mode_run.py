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

    async def _graph(model_uuid='', *, fast=False, task='write'):
        captured['fast'] = fast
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
    assert captured['runtime'].writing_run_graph['nodes'][0]['id'] == 'fast'
    assert result['status'] == 'completed'
