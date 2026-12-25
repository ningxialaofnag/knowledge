"""W-12 / S-517：当次运行解析出的模型必须贯通 A5/A6 并发审校与记录。"""

from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

import pytest

from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.writing import (
    ProductWritingError,
    ProductWritingService,
    WritingCaseStore,
    build_writing_graph,
)

OLD_MODEL = 'old-persisted-model'
SELECTED_MODEL = 'selected-nondefault-model'


async def _value(value):
    return value


def _set_graph_models(graph: dict, model: str) -> None:
    for node in graph.get('nodes') or []:
        if node.get('type') != 'agent':
            continue
        agent = copy.deepcopy(node.setdefault('config', {}).setdefault('agent', {}))
        runner_id = str((agent.get('runner') or {}).get('id') or '')
        if not runner_id:
            continue
        values = agent.setdefault('runner_config', {}).setdefault(runner_id, {})
        values['model'] = {'primary': model, 'fallbacks': [], 'reasoning': {}}
        node['config']['agent'] = agent


def _set_node_model(graph: dict, node_id: str, model: str) -> None:
    node = next(item for item in graph['nodes'] if item.get('id') == node_id)
    agent = copy.deepcopy(node.setdefault('config', {}).setdefault('agent', {}))
    runner_id = str((agent.get('runner') or {}).get('id') or '')
    values = agent.setdefault('runner_config', {}).setdefault(runner_id, {})
    values['model'] = {'primary': model, 'fallbacks': [], 'reasoning': {}}
    node['config']['agent'] = agent


def _node_model(graph: dict, node_id: str) -> str:
    node = next(item for item in graph['nodes'] if item.get('id') == node_id)
    agent = (node.get('config') or {}).get('agent') or {}
    runner_id = str((agent.get('runner') or {}).get('id') or '')
    values = (agent.get('runner_config') or {}).get(runner_id) or {}
    selection = values.get('model')
    if isinstance(selection, dict):
        selection = selection.get('primary')
    return str(selection or '')


def _payload_model(payload: dict) -> str:
    agent = payload.get('agent') or {}
    runner_id = str((agent.get('runner') or {}).get('id') or '')
    values = (agent.get('runner_config') or {}).get(runner_id) or {}
    selection = values.get('model')
    if isinstance(selection, dict):
        selection = selection.get('primary')
    return str(selection or '')


class _WorkflowService:
    """替身：在 execute_workflow 内像真实工作流一样调用并发审校 operation。"""

    def __init__(self) -> None:
        self.writing: ProductWritingService | None = None
        self.runtime = None
        self.graph = None
        self.trigger_data = None
        self.calls: list[dict] = []
        self.case = None
        self.case_id = ''
        self.review_result = None

    async def execute_workflow(self, execution, workflow_uuid, **kwargs):
        self.runtime = kwargs['runtime']
        self.graph = kwargs.get('graph')
        self.trigger_data = kwargs.get('trigger_data')
        payload = (self.trigger_data or {}).get('payload') or {}
        assert self.writing is not None
        prepared = await self.writing.prepare_case(
            {
                'text': (self.trigger_data or {}).get('message') or '',
                'profile': payload.get('profile') or '',
                'materials': payload.get('materials') or [],
                'attachments': payload.get('attachments') or [],
                'conversation_id': payload.get('conversation_id') or '',
                'model_uuid': payload.get('model_uuid') or '',
                'retrieval': payload.get('retrieval', True),
                'skill': payload.get('skill') or '',
                'prep': payload.get('prep') or {},
            }
        )
        self.case_id = str(prepared.get('case_id') or '')
        runtime = self.runtime
        calls = self.calls

        async def api(action, data, message):
            assert action == 'run_agent'
            calls.append(copy.deepcopy(data))
            role = 'initial' if str(data.get('step_id') or '').endswith(':initial') else 'detailed'
            return {'text': f'{role}-finding'}

        runtime.api = api
        self.review_result = await self.writing.parallel_review_case(
            {
                'case_id': self.case_id,
                'round': 1,
                'initial_input': '【起草门禁】\nGATE\n\n【待审稿】\nDRAFT',
                'detailed_input': '【强制自检核查表】\nAUDIT\n\n【待审稿】\nDRAFT',
            },
            runtime=runtime,
            message={'text': 'TASK'},
        )
        self.case = self.writing.cases.get(self.case_id)
        return 'exec-1', runtime

    async def get_execution(self, context, workflow_uuid, execution_uuid):
        return {'steps': []}


def _make_writing(tmp_path, workflow_service, stored_graph: dict, monkeypatch):
    webchat = SimpleNamespace(
        ensure_local_owner=lambda: _value('acct-1'),
        _request_context=lambda: _value(None),
        skill_preloader=None,
    )
    writing = ProductWritingService(
        SimpleNamespace(workflow_service=workflow_service),
        webchat,
        cases=WritingCaseStore(tmp_path / 'cases'),
    )

    async def stored():
        return 'wf-test', {'graph': copy.deepcopy(stored_graph)}

    monkeypatch.setattr(writing, '_stored_workflow', stored)
    return writing


def _run_writing(
    writing: ProductWritingService,
    monkeypatch,
    *,
    model_uuid: str = '',
    prep: dict | None = None,
    default_model: str = '',
):
    async def ensure():
        return 'wf-test'

    async def execution(_workspace):
        return ExecutionContext(
            instance_uuid='i', workspace_uuid='w', placement_generation=1
        )

    async def chosen_default():
        return default_model

    monkeypatch.setattr(writing, 'ensure_workflow', ensure)
    monkeypatch.setattr(writing, '_execution_context', execution)
    if default_model:
        monkeypatch.setattr(writing, '_default_model', chosen_default)
    return asyncio.run(
        writing.run(
            {
                'context': SimpleNamespace(workspace_uuid='w'),
                'conversation': {'uuid': 'conv-1'},
                'text': '写一份冬季安全生产培训通知。',
                'writing_model_uuid': model_uuid,
                'retrieval': False,
                'prep': copy.deepcopy(prep or {}),
            },
            lambda event: _value(None),
        )
    )


def _parallel_inputs(round_no: int) -> dict:
    return {
        'round': round_no,
        'initial_input': '【起草门禁】\nGATE\n\n【待审稿】\nDRAFT',
        'detailed_input': '【强制自检核查表】\nAUDIT\n\n【待审稿】\nDRAFT',
    }


def test_explicit_model_override_reaches_a5_a6_payload_case_and_round2(
    tmp_path, monkeypatch
) -> None:
    stored_graph = build_writing_graph()
    _set_graph_models(stored_graph, OLD_MODEL)
    workflow_service = _WorkflowService()
    writing = _make_writing(tmp_path, workflow_service, stored_graph, monkeypatch)
    workflow_service.writing = writing

    result = _run_writing(writing, monkeypatch, model_uuid=SELECTED_MODEL)

    calls = {item['step_id']: item for item in workflow_service.calls}
    assert set(calls) == {'parallel_review:1:initial', 'parallel_review:1:detailed'}
    assert {_payload_model(item) for item in calls.values()} == {SELECTED_MODEL}
    # A4/A7/A8 与 A5/A6 在本次运行图中都是所选模型
    for node_id in ('draft', 'review_initial', 'review_detailed', 'revise', 'review_final'):
        assert _node_model(workflow_service.graph, node_id) == SELECTED_MODEL
    expected = {'initial': SELECTED_MODEL, 'detailed': SELECTED_MODEL}
    assert workflow_service.review_result['models'] == expected
    assert workflow_service.case['parallel_reviews']['1']['models'] == expected
    assert result['model_uuid'] == SELECTED_MODEL
    # 显式覆盖只作用于本次运行，不得写回持久化旧图
    assert {
        _node_model(stored_graph, node['id'])
        for node in stored_graph['nodes']
        if node.get('type') == 'agent'
    } == {OLD_MODEL}

    # 第二轮 A5/A6 也必须用本次解析结果，而不是持久化 review_initial2/detailed2 旧模型
    workflow_service.calls.clear()
    second = asyncio.run(
        writing.parallel_review_case(
            {'case_id': workflow_service.case_id, **_parallel_inputs(2)},
            runtime=workflow_service.runtime,
            message={'text': 'TASK'},
        )
    )
    calls2 = {item['step_id']: item for item in workflow_service.calls}
    assert set(calls2) == {'parallel_review:2:initial', 'parallel_review:2:detailed'}
    assert {_payload_model(item) for item in calls2.values()} == {SELECTED_MODEL}
    assert second['models'] == expected
    case = writing.cases.get(workflow_service.case_id)
    assert case['parallel_reviews']['2']['models'] == expected


def test_task_review_explicit_model_reaches_parallel_review_roles(
    tmp_path, monkeypatch
) -> None:
    stored_graph = build_writing_graph()
    _set_graph_models(stored_graph, OLD_MODEL)
    workflow_service = _WorkflowService()
    writing = _make_writing(tmp_path, workflow_service, stored_graph, monkeypatch)
    workflow_service.writing = writing

    _run_writing(
        writing,
        monkeypatch,
        model_uuid=SELECTED_MODEL,
        prep={'task_type': 'review', 'base_draft': '原稿正文。'},
    )

    node_ids = {node.get('id') for node in workflow_service.graph['nodes']}
    # 任务路径图不复制 A5/A6 角色节点（由并发 op 从主图角色调用）
    assert 'review_initial' not in node_ids and 'review_detailed' not in node_ids
    assert _node_model(workflow_service.graph, 'review_final') == SELECTED_MODEL
    calls = {item['step_id']: item for item in workflow_service.calls}
    assert set(calls) == {'parallel_review:1:initial', 'parallel_review:1:detailed'}
    assert {_payload_model(item) for item in calls.values()} == {SELECTED_MODEL}
    expected = {'initial': SELECTED_MODEL, 'detailed': SELECTED_MODEL}
    assert workflow_service.case['parallel_reviews']['1']['models'] == expected
    assert {
        _node_model(stored_graph, node['id'])
        for node in stored_graph['nodes']
        if node.get('type') == 'agent'
    } == {OLD_MODEL}


def test_default_run_respects_distinct_per_role_models_for_a5_a6(
    tmp_path, monkeypatch
) -> None:
    stored_graph = build_writing_graph()
    _set_graph_models(stored_graph, 'default-model')
    for node_id, model in (
        ('draft', 'draft-model'),
        ('review_initial', 'initial-model'),
        ('review_detailed', 'detailed-model'),
        ('revise', 'revise-model'),
        ('review_final', 'final-model'),
    ):
        _set_node_model(stored_graph, node_id, model)
    workflow_service = _WorkflowService()
    writing = _make_writing(tmp_path, workflow_service, stored_graph, monkeypatch)
    workflow_service.writing = writing

    result = _run_writing(writing, monkeypatch, default_model='default-model')

    calls = {item['step_id']: item for item in workflow_service.calls}
    assert _payload_model(calls['parallel_review:1:initial']) == 'initial-model'
    assert _payload_model(calls['parallel_review:1:detailed']) == 'detailed-model'
    assert _node_model(workflow_service.graph, 'draft') == 'draft-model'
    assert _node_model(workflow_service.graph, 'revise') == 'revise-model'
    assert _node_model(workflow_service.graph, 'review_final') == 'final-model'
    expected = {'initial': 'initial-model', 'detailed': 'detailed-model'}
    assert workflow_service.review_result['models'] == expected
    assert workflow_service.case['parallel_reviews']['1']['models'] == expected
    assert workflow_service.case['model_uuid'] == 'default-model'
    assert result['model_uuid'] == 'default-model'


def test_default_model_regression_and_legacy_runtime_fallback(tmp_path, monkeypatch) -> None:
    stored_graph = build_writing_graph()
    _set_graph_models(stored_graph, 'default-model')
    workflow_service = _WorkflowService()
    writing = _make_writing(tmp_path, workflow_service, stored_graph, monkeypatch)
    workflow_service.writing = writing

    _run_writing(writing, monkeypatch, default_model='default-model')

    calls = {item['step_id']: item for item in workflow_service.calls}
    assert {_payload_model(item) for item in calls.values()} == {'default-model'}
    expected = {'initial': 'default-model', 'detailed': 'default-model'}
    assert workflow_service.review_result['models'] == expected
    assert workflow_service.case['parallel_reviews']['1']['models'] == expected

    # 旧 runtime（没有新增 run 级字段）直接调用并发审校：仍按持久化角色模型执行并如实记录
    legacy_graph = build_writing_graph()
    _set_graph_models(legacy_graph, 'default-model')
    _set_node_model(legacy_graph, 'review_initial', 'old-initial')
    _set_node_model(legacy_graph, 'review_detailed', 'old-detailed')
    legacy_writing = _make_writing(tmp_path / 'legacy', SimpleNamespace(), legacy_graph, monkeypatch)
    prepared = asyncio.run(
        legacy_writing.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知。',
                'materials': [],
                'retrieval': False,
                'model_uuid': 'default-model',
            }
        )
    )
    legacy_calls: list[dict] = []

    async def legacy_api(action, data, message):
        legacy_calls.append(copy.deepcopy(data))
        role = 'initial' if str(data.get('step_id') or '').endswith(':initial') else 'detailed'
        return {'text': f'{role}-finding'}

    legacy_runtime = SimpleNamespace(api=legacy_api, step_listener=None)
    legacy_result = asyncio.run(
        legacy_writing.parallel_review_case(
            {'case_id': prepared['case_id'], **_parallel_inputs(1)},
            runtime=legacy_runtime,
            message={'text': 'TASK'},
        )
    )
    legacy_by_step = {item['step_id']: item for item in legacy_calls}
    assert _payload_model(legacy_by_step['parallel_review:1:initial']) == 'old-initial'
    assert _payload_model(legacy_by_step['parallel_review:1:detailed']) == 'old-detailed'
    legacy_expected = {'initial': 'old-initial', 'detailed': 'old-detailed'}
    assert legacy_result['models'] == legacy_expected
    legacy_case = legacy_writing.cases.get(prepared['case_id'])
    assert legacy_case['parallel_reviews']['1']['models'] == legacy_expected


def test_parallel_review_failure_writes_no_model_record(tmp_path, monkeypatch) -> None:
    stored_graph = build_writing_graph()
    _set_graph_models(stored_graph, 'default-model')
    _set_node_model(stored_graph, 'review_initial', 'old-initial')
    _set_node_model(stored_graph, 'review_detailed', 'old-detailed')
    writing = _make_writing(tmp_path, SimpleNamespace(), stored_graph, monkeypatch)
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知。',
                'materials': [],
                'retrieval': False,
                'model_uuid': 'default-model',
            }
        )
    )
    attempted: list[dict] = []

    async def failing_api(action, data, message):
        attempted.append(copy.deepcopy(data))
        if str(data.get('step_id') or '').endswith(':detailed'):
            raise RuntimeError('detailed failed')
        return {'text': 'initial-finding'}

    runtime = SimpleNamespace(api=failing_api, step_listener=None)
    with pytest.raises(ProductWritingError):
        asyncio.run(
            writing.parallel_review_case(
                {'case_id': prepared['case_id'], **_parallel_inputs(1)},
                runtime=runtime,
                message={'text': 'TASK'},
            )
        )
    assert len(attempted) == 2
    case = writing.cases.get(prepared['case_id'])
    assert 'parallel_reviews' not in case
