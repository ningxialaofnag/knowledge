"""第 8 步：默认写作 Workflow 的结构、门禁与未通过不假通过。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from langbot.pkg.product.files import ProductFileService
from langbot.pkg.product.writing import (
    WRITING_WORKFLOW_DESCRIPTION,
    WRITING_WORKFLOW_MARKER,
    WRITING_WORKFLOW_NAME,
    ProductWritingError,
    ProductWritingService,
    WritingCaseStore,
    _ensure_prepare_skill_param,
    _final_rows,
    _issue_rows,
    _issue_rows_checked,
    _pack_summary,
    _parse_json_object,
    build_fast_writing_graph,
    build_writing_graph,
    clean_public_product_names,
    is_fast_profile,
    load_profiles,
    select_profile,
    validate_writing_fast_skeleton,
    validate_writing_skeleton,
)
from langbot.pkg.workflow.flow import run_seconds
from langbot.pkg.workflow.graph import validate

REPO_ROOT = Path(__file__).resolve().parents[2]
PASS_TEXT = (
    '各生产单位：\n'
    '【小节】通知缘由\n'
    '为做好冬季安全生产工作，举办本次培训。' + '培训安排见有关事项。' * 20 + '\n'
    '【小节】有关事项\n'
    '一、培训时间地点：2026年12月22日上午9:00，办公楼三楼会议室。' + '请按时参加。' * 20 + '\n'
    '二、名单报送：于2026年12月20日前报送名单。\n'
    '【小节】工作要求\n'
    '一、各生产单位负责人带队参加。请于2026年12月20日前将名单报送安全环保部。'
    '联系人：张工；联系电话：020-12345678。\n'
    '【小节】联系方式\n'
    '联系人：张工；联系电话：020-12345678；报名邮箱：safe@example.com。\n'
)
SHORT_WARN_TEXT = (
    '各生产单位：\n'
    '【小节】通知缘由\n'
    '为做好冬季安全生产工作，举办本次培训。' + '请各单位认真组织落实。' * 14 + '\n'
    '【小节】有关事项\n'
    '一、培训安排。请于2026年12月20日前报送名单。\n'
    '【小节】工作要求\n'
    '联系人：张工；联系电话：020-12345678。\n'
    '【小节】联系方式\n'
    '联系人：张工；联系电话：020-12345678。\n'
)
MATERIAL = [
    {
        'title': '培训安排',
        'source': '安全环保部',
        'text': (
            '主送各生产单位。定于2026年12月22日上午9:00在办公楼三楼会议室举办培训。'
            '请于2026年12月20日前报送名单。各生产单位负责人带队参加。'
            '请于2026年12月20日前将名单报送安全环保部。'
            '联系人：张工；联系电话：020-12345678；报名邮箱：safe@example.com。'
        ),
    }
]


def test_builtin_profiles_and_prompts() -> None:
    profiles = load_profiles()
    assert len(profiles) == 11
    assert profiles['notice']['sections'] == ['通知缘由', '有关事项', '工作要求', '联系方式']
    assert profiles['promo']['sections'] == ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始']
    assert profiles['promo']['doc_style'] == 'promo'
    assert profiles['promo']['max_chars'] == 1600
    assert select_profile(profiles, {'genre': '通知'}, '写一份通知')['id'] == 'notice'
    assert select_profile(profiles, {'genre': '产品介绍'}, '给客户写一篇产品介绍')['id'] == 'promo'
    assert select_profile(profiles, {'genre': '对外介绍'}, '给用户做个产品介绍')['id'] == 'promo'
    assert select_profile(profiles, {'genre': '其他'}, '随便写点', 'notice')['id'] == 'notice'
    with pytest.raises(ProductWritingError):
        select_profile(profiles, {}, 'x', 'no-such-profile')


def test_workflow_run_budget_defaults_caps_and_overrides(monkeypatch) -> None:
    monkeypatch.delenv('KB_WORKFLOW_RUN_TIMEOUT_SECONDS', raising=False)
    assert run_seconds(SimpleNamespace()) == 3600
    monkeypatch.setenv('KB_WORKFLOW_RUN_TIMEOUT_SECONDS', '99999')
    assert run_seconds(SimpleNamespace()) == 7200
    monkeypatch.setenv('KB_WORKFLOW_RUN_TIMEOUT_SECONDS', '0')
    assert run_seconds(SimpleNamespace()) == 1
    assert run_seconds(SimpleNamespace(run_timeout_seconds=42)) == 42


def test_writing_graph_structure_and_two_bounded_rounds() -> None:
    graph = build_writing_graph()
    issues = validate(graph)
    assert not [issue for issue in issues if issue['severity'] == 'error']
    nodes = {node['id']: node for node in graph['nodes']}
    assert nodes['round1_pass']['type'] == 'condition'
    assert nodes['round2_pass']['type'] == 'condition'
    assert nodes['draft_short']['type'] == 'condition'
    assert 'gate_final2' in nodes and 'review_final2' in nodes
    assert 'revise' in nodes
    assert 'revise1' in nodes and 'gate_revise1' in nodes and 'review_final' in nodes
    # 修订在终审前；A8 只签最终稿；结构审和事实审彼此看不到结论。
    targets_by_edge = {(edge['from'], edge['to']) for edge in graph['edges']}
    assert ('gate_detailed', 'revise1') in targets_by_edge
    assert ('gate_revise1', 'selfcheck_after1') in targets_by_edge
    assert ('selfcheck_after1', 'review_final') not in targets_by_edge
    assert ('gate_draft_after1', 'review_final') in targets_by_edge
    assert 'gate_initial' not in nodes['review_detailed']['config']['input']
    assert 'gate_initial2' not in nodes['review_detailed2']['config']['input']
    assert 'ignore_reviews' not in nodes['gate_final']['config']['params']
    assert 'ignore_reviews' not in nodes['gate_final2']['config']['params']
    # 只有一套 revise，两轮之后没有回环。
    revise_sources = [edge['from'] for edge in graph['edges'] if edge['to'] == 'revise']
    assert revise_sources == ['round1_pass']
    assert any(
        edge['from'] == 'draft_short' and edge.get('branch') == 'short' and edge['to'] == 'pack_fail'
        for edge in graph['edges']
    )
    assert 'pack_fail' in nodes and 'reply_fail' in nodes
    # 角色节点统一 collect / 无历史；审核角色不会写回用户 transcript。
    agents = [node for node in graph['nodes'] if node['type'] == 'agent']
    assert {node['config']['role'] for node in agents} == {'draft', 'initial', 'detailed', 'final', 'revise'}
    assert all(node['config']['deliver'] == 'collect' for node in agents)
    assert all(node['config']['use_history'] is False for node in agents)
    assert 'gate_draft2.result.summary' in nodes['review_initial2']['config']['input']
    assert 'gate_draft.result.summary' not in nodes['review_initial2']['config']['input']
    assert nodes['prepare']['config']['params']['skill'] == '{{ trigger.payload.skill }}'
    # 没有 MCP / 旧知识库节点。
    assert not any(node['type'] in {'knowledge', 'tool'} for node in graph['nodes'])
    # 交付 reply 支持文件部件，并且失败稿文件与成稿文件分开。
    pass_parts = nodes['reply_pass']['config']['content']
    fail_parts = nodes['reply_fail']['config']['content']
    assert sum(1 for part in pass_parts if part['type'] == 'file') == 5
    assert sum(1 for part in fail_parts if part['type'] == 'file') == 3
    assert 'pack_fail.result.summary' in next(part['text'] for part in fail_parts if part['type'] == 'text')
    validate_writing_skeleton(graph)
    tampered = json.loads(json.dumps(graph))
    tampered['nodes'] = [node for node in tampered['nodes'] if node['id'] != 'selfcheck']
    tampered['edges'] = [
        edge for edge in tampered['edges'] if 'selfcheck' not in (edge['from'], edge['to'])
    ]
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(tampered)
    tampered = json.loads(json.dumps(graph))
    next(node for node in tampered['nodes'] if node['id'] == 'gate_final2')['config']['params']['round'] = 1
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(tampered)
    tampered = json.loads(json.dumps(graph))
    next(node for node in tampered['nodes'] if node['id'] == 'draft')['config']['agent']['allowed_tools'] = [
        'doc_write'
    ]
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(tampered)


def test_fast_writing_graph_keeps_draft_and_independent_final_with_one_repair_round() -> None:
    full = build_writing_graph()
    fast = build_fast_writing_graph()
    nodes = {node['id']: node for node in fast['nodes']}
    assert set(nodes) == {
        'start', 'prepare', 'has_material', 'draft', 'selfcheck', 'gate_draft',
        'draft_short', 'review_final', 'gate_final', 'round1_pass',
        'revise', 'gate_revise', 'selfcheck2', 'gate_draft2', 'review_final2',
        'gate_final2', 'round2_pass', 'pack_pass', 'pack_fail', 'reply_pass',
        'reply_fail', 'reply_no_material',
    }
    assert 'review_initial' not in nodes and 'review_detailed' not in nodes
    assert 'revise1' not in nodes and 'review_initial2' not in nodes
    assert 'review_detailed2' not in nodes
    assert {node['config']['role'] for node in fast['nodes'] if node['type'] == 'agent'} == {
        'draft', 'final', 'revise'
    }
    final_input = nodes['review_final']['config']['input']
    assert '【待终审稿】' in final_input
    assert '{{ selfcheck.result.text }}' in final_input
    assert 'gate_initial' not in final_input
    assert nodes['gate_final']['config']['params']['draft'] == '{{ selfcheck.result.text }}'
    assert 'ignore_reviews' not in nodes['gate_final']['config']['params']
    assert any(
        edge['from'] == 'round1_pass' and edge.get('branch') == 'revise' and edge['to'] == 'revise'
        for edge in fast['edges']
    )
    assert any(
        edge['from'] == 'round2_pass' and edge.get('branch') == 'pass' and edge['to'] == 'pack_pass'
        for edge in fast['edges']
    )
    assert any(
        edge['from'] == 'round2_pass' and edge.get('branch') == 'fail' and edge['to'] == 'pack_fail'
        for edge in fast['edges']
    )
    assert '{{ gate_final.result.summary }}' in nodes['revise']['config']['input']
    assert '{{ selfcheck.result.text }}' in nodes['revise']['config']['input']
    assert '{{ selfcheck2.result.text }}' in nodes['review_final2']['config']['input']
    assert 'ignore_reviews' not in nodes['gate_final2']['config']['params']
    assert nodes['gate_final2']['config']['params']['round'] == 2
    validate_writing_fast_skeleton(fast)
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(fast)

    tampered = json.loads(json.dumps(fast))
    tampered['nodes'] = [node for node in tampered['nodes'] if node['id'] != 'selfcheck']
    tampered['edges'] = [edge for edge in tampered['edges'] if 'selfcheck' not in (edge['from'], edge['to'])]
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)
    tampered = json.loads(json.dumps(fast))
    next(node for node in tampered['nodes'] if node['id'] == 'gate_final')['config']['params'][
        'ignore_reviews'
    ] = True
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)
    tampered = json.loads(json.dumps(fast))
    next(node for node in tampered['nodes'] if node['id'] == 'gate_final2')['config']['params'][
        'ignore_reviews'
    ] = True
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)
    tampered = json.loads(json.dumps(fast))
    next(node for node in tampered['nodes'] if node['id'] == 'revise')['config']['input'] = (
        '只改写，不看终审'
    )
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)
    tampered = json.loads(json.dumps(fast))
    tampered['nodes'].append(json.loads(json.dumps(next(
        node for node in full['nodes'] if node['id'] == 'review_initial'
    ))))
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)

    # 快速通道复制当前完整图，用户给起草/终审设置过的模型与提示词不丢。
    stored = build_writing_graph()
    draft = next(node for node in stored['nodes'] if node['id'] == 'draft')
    draft['config']['agent']['runner_config'][next(iter(draft['config']['agent']['runner_config']))][
        'model'
    ] = {'primary': 'model-draft'}
    review = next(node for node in stored['nodes'] if node['id'] == 'review_final')
    review['config']['instructions'] = '自定义终审'
    copied = build_fast_writing_graph(base_graph=stored)
    copied_nodes = {node['id']: node for node in copied['nodes']}
    assert copied_nodes['draft']['config']['agent']['runner_config'][
        next(iter(copied_nodes['draft']['config']['agent']['runner_config']))
    ]['model']['primary'] == 'model-draft'
    assert copied_nodes['review_final']['config']['instructions'] == '自定义终审'
    assert is_fast_profile('promo')
    assert not is_fast_profile('notice')
    assert not is_fast_profile('no-such-profile')


def test_customer_copy_drops_upstream_product_names_and_fast_summary_is_honest():
    cleaned = clean_public_product_names(
        {
            'title': '知识中枢企业版：在 LangBot 上补齐组织与权限',
            'must_include': ['LangBot 已有账号、登录与工作区', '沿用 LangBot 用户'],
            'sections': [
                {'key_points': ['已有的 LangBot 工作环境不另造系统', '朗布特现有角色同步']}
            ],
        }
    )
    rendered = json.dumps(cleaned, ensure_ascii=False)
    assert 'LangBot' not in rendered and '朗布特' not in rendered
    assert '在现有平台上' in cleaned['title']
    assert '现有平台已有账号' in rendered
    assert '沿用现有账号' in rendered
    # 快速通道没有初审/详审/修订，交付话术不能冒充走过 A5/A6/A7。
    fast = _pack_summary('知识中枢企业版介绍', fast=True)
    full = _pack_summary('知识中枢企业版介绍', fast=False)
    assert '短稿快速通道' in fast and '初审' not in fast and '详审' not in fast
    assert '初审、详审、终审' in full


def test_committed_writing_json_matches_builder() -> None:
    committed = json.loads((REPO_ROOT / 'builtin' / 'workflows' / 'writing.json').read_text(encoding='utf-8'))
    assert committed == build_writing_graph()


def test_old_workflow_gets_prepare_skill_param_migration() -> None:
    old = json.loads(json.dumps(build_writing_graph()))
    old_prepare = next(node for node in old['nodes'] if node['id'] == 'prepare')
    old_prepare['config']['params'].pop('skill')
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(old)
    assert _ensure_prepare_skill_param(old) is True
    validate_writing_skeleton(old)
    assert _ensure_prepare_skill_param(old) is False


def test_ensure_workflow_persists_prepare_skill_migration(tmp_path) -> None:
    old = json.loads(json.dumps(build_writing_graph()))
    next(node for node in old['nodes'] if node['id'] == 'prepare')['config']['params'].pop('skill')

    class _WorkflowService:
        def __init__(self) -> None:
            self.updated = None

        async def get_workflows(self, context):
            return [{'uuid': 'wf-old', 'name': WRITING_WORKFLOW_NAME}]

        async def get_workflow(self, context, workflow_uuid):
            return {
                'description': f'固定骨架 {WRITING_WORKFLOW_MARKER}',
                'graph': old,
            }

        async def validate_graph(self, context, graph):
            return []

        async def update_workflow(self, context, workflow_uuid, payload):
            self.updated = payload

    workflows = _WorkflowService()

    async def request_context():
        return None

    async def default_model():
        return ''

    service = ProductWritingService(
        SimpleNamespace(workflow_service=workflows),
        SimpleNamespace(_request_context=request_context),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    service._default_model = default_model
    assert asyncio.run(service.ensure_workflow()) == 'wf-old'
    assert workflows.updated is not None
    params = next(
        node for node in workflows.updated['graph']['nodes'] if node['id'] == 'prepare'
    )['config']['params']
    assert params['skill'] == '{{ trigger.payload.skill }}'


def _v2_graph_before_parallel_review() -> dict:
    graph = json.loads(json.dumps(build_writing_graph()))
    graph['nodes'] = [
        node
        for node in graph['nodes']
        if node['id'] not in ('review_parallel', 'review_parallel2')
    ]
    old_gate_refs = {
        'gate_initial': '{{ review_initial.text }}',
        'gate_detailed': '{{ review_detailed.text }}',
        'gate_initial2': '{{ review_initial2.text }}',
        'gate_detailed2': '{{ review_detailed2.text }}',
    }
    for node in graph['nodes']:
        if node['id'] in old_gate_refs:
            node['config']['params']['text'] = old_gate_refs[node['id']]
    new_edges = {
        ('draft_short', 'ok', 'review_parallel'),
        ('review_parallel', None, 'gate_initial'),
        ('gate_initial', None, 'gate_detailed'),
        ('gate_draft2', None, 'review_parallel2'),
        ('review_parallel2', None, 'gate_initial2'),
        ('gate_initial2', None, 'gate_detailed2'),
    }
    old_edges = [
        {'from': 'draft_short', 'branch': 'ok', 'to': 'review_initial'},
        {'from': 'review_initial', 'to': 'gate_initial'},
        {'from': 'gate_initial', 'to': 'review_detailed'},
        {'from': 'review_detailed', 'to': 'gate_detailed'},
        {'from': 'gate_draft2', 'to': 'review_initial2'},
        {'from': 'review_initial2', 'to': 'gate_initial2'},
        {'from': 'gate_initial2', 'to': 'review_detailed2'},
        {'from': 'review_detailed2', 'to': 'gate_detailed2'},
    ]
    graph['edges'] = [
        edge
        for edge in graph['edges']
        if (edge['from'], edge.get('branch'), edge['to']) not in new_edges
    ] + old_edges
    return graph


def test_a5_a6_are_config_roles_and_run_through_parallel_operation() -> None:
    graph = build_writing_graph()
    nodes = {node['id']: node for node in graph['nodes']}
    edges = {
        (edge['from'], edge.get('branch'), edge['to']) for edge in graph['edges']
    }
    assert nodes['review_initial']['type'] == 'agent'
    assert nodes['review_detailed']['type'] == 'agent'
    assert nodes['review_parallel']['type'] == 'operation'
    assert nodes['review_parallel']['config']['operation'] == 'product.writing.review.parallel'
    assert ('draft_short', 'ok', 'review_parallel') in edges
    assert ('review_parallel', None, 'gate_initial') in edges
    assert ('gate_initial', None, 'gate_detailed') in edges
    assert ('review_initial', None, 'gate_initial') not in edges
    assert ('review_detailed', None, 'gate_detailed') not in edges
    assert ('gate_draft2', None, 'review_parallel2') in edges
    assert ('review_parallel2', None, 'gate_initial2') in edges
    assert ('gate_initial2', None, 'gate_detailed2') in edges
    params = nodes['review_parallel']['config']['params']
    assert 'review_initial' not in params['detailed_input']
    assert 'review_detailed' not in params['initial_input']
    assert 'gate_initial' not in params['initial_input']
    assert 'gate_initial' not in params['detailed_input']
    assert nodes['gate_initial']['config']['params']['text'] == '{{ review_parallel.result.initial }}'
    assert nodes['gate_detailed']['config']['params']['text'] == '{{ review_parallel.result.detailed }}'


def test_parallel_review_operation_is_registered() -> None:
    from langbot.pkg.api.application.writing_operations import operations as writing_operations

    assert 'product.writing.review.parallel' in {
        operation.operation_id for operation in writing_operations()
    }


def test_parallel_review_operation_gets_runtime_from_workflow_context() -> None:
    from langbot.pkg.api.application import writing_operations
    from langbot.pkg.api.application.workflow_context import reset_workflow, set_workflow

    captured: dict = {}

    class Service:
        async def parallel_review_case(self, payload, *, runtime=None, message=None):
            captured.update(payload=payload, runtime=runtime, message=message)
            return {'initial': 'a', 'detailed': 'b', 'summary': 'ok'}

    runtime = object()
    workflow = SimpleNamespace(runtime=runtime, message={'text': 'TASK'})
    # The application operation receives RequestContext, not the workflow context.
    request_context = SimpleNamespace()
    token = set_workflow(workflow)
    try:
        result = asyncio.run(
            writing_operations.review_parallel(
                SimpleNamespace(product_writing=Service()),
                request_context,
                writing_operations.WritingReviewParallelInput(case_id='case-1'),
            )
        )
    finally:
        reset_workflow(token)
    assert result['initial'] == 'a'
    assert captured['runtime'] is runtime
    assert captured['message'] == {'text': 'TASK'}


def test_workflow_operation_adapter_sets_and_resets_current_workflow(monkeypatch) -> None:
    from langbot.pkg.api.application import granted_operations, workflow_operations
    from langbot.pkg.api.application.workflow_context import current_workflow

    seen: list = []

    async def fake_request_context(ap, context):
        return 'request-context'

    async def fake_call(ap, request_context, operation_id, arguments, *, consumer):
        seen.append((request_context, operation_id, consumer, current_workflow()))
        return {'ok': True, 'result': {}, 'operation': {'id': operation_id}}

    monkeypatch.setattr(workflow_operations, '_request_context', fake_request_context)
    monkeypatch.setattr(granted_operations, 'call', fake_call)
    workflow = SimpleNamespace(
        runtime=SimpleNamespace(depth=0),
        operations=frozenset({'product.writing.review.parallel'}),
        message={'text': 'TASK'},
    )
    data = SimpleNamespace(
        operation_id='product.writing.review.parallel',
        arguments={'case_id': 'case-1'},
    )
    result = asyncio.run(
        workflow_operations.call_application_operation(SimpleNamespace(), workflow, data)
    )
    assert result['ok'] is True
    assert seen == [
        ('request-context', 'product.writing.review.parallel', 'processor', workflow)
    ]
    assert current_workflow() is None


def test_parallel_review_runs_both_roles_concurrently_without_sharing(tmp_path, monkeypatch) -> None:
    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )
    graph = build_writing_graph()

    async def stored():
        return 'wf-test', {'graph': graph}

    monkeypatch.setattr(service, '_stored_workflow', stored)
    calls: list[dict] = []
    events: list[dict] = []

    async def listener(event):
        events.append(event)

    async def scenario():
        both_started = asyncio.Event()

        async def api(action, payload, message):
            assert action == 'run_agent'
            calls.append(payload)
            if len(calls) == 2:
                both_started.set()
            await asyncio.wait_for(both_started.wait(), 2)
            role = 'initial' if payload['step_id'].endswith(':initial') else 'detailed'
            return {'text': f'{role}-finding'}

        runtime = SimpleNamespace(api=api, step_listener=listener)
        return await service.parallel_review_case(
            {
                'case_id': '',
                'round': 1,
                'initial_input': '【起草门禁】\nGATE\n\n【强制自检核查表】\nAUDIT\n\n【待审稿】\nDRAFT',
                'detailed_input': '【强制自检核查表】\nAUDIT\n\n【起草门禁】\nGATE\n\n【待审稿】\nDRAFT',
            },
            runtime=runtime,
            message={'text': 'TASK'},
        )

    result = asyncio.run(scenario())

    assert result['initial'] == 'initial-finding'
    assert result['detailed'] == 'detailed-finding'
    assert len(calls) == 2
    by_step = {payload['step_id']: payload for payload in calls}
    assert by_step['parallel_review:1:initial']['text'].startswith('【起草门禁】')
    assert by_step['parallel_review:1:detailed']['text'].startswith('【强制自检核查表】')
    assert all(payload['deliver'] is False for payload in calls)
    assert all(payload['use_history'] is False for payload in calls)
    states = [(event['node_id'], event['state']) for event in events]
    started_positions = [index for index, (_, state) in enumerate(states) if state == 'started']
    completed_positions = [
        index for index, (_, state) in enumerate(states) if state == 'completed'
    ]
    assert len(started_positions) == 2 and len(completed_positions) == 2
    assert max(started_positions) < min(completed_positions)
    assert {node_id for node_id, state in states if state == 'started'} == {
        'review_initial',
        'review_detailed',
    }
    completed_events = [event for event in events if event['state'] == 'completed']
    assert len(completed_events) == 2
    assert all(isinstance(event.get('elapsed_ms'), int) for event in completed_events)


def test_ensure_workflow_migrates_v2_serial_reviews_to_parallel(tmp_path) -> None:
    old = _v2_graph_before_parallel_review()
    custom = next(node for node in old['nodes'] if node['id'] == 'review_initial')
    custom_config = custom['config']
    custom_config['instructions'] = 'CUSTOM INITIAL PROMPT'
    custom_agent = custom_config['agent']
    custom_runner = str((custom_agent.get('runner') or {}).get('id') or '')
    assert custom_runner
    custom_values = custom_agent['runner_config'][custom_runner]
    custom_values['prompt'] = [{'role': 'system', 'content': 'CUSTOM INITIAL PROMPT'}]
    custom_values['model'] = {'primary': 'custom-model', 'fallbacks': [], 'reasoning': {}}
    custom_config['timeout_seconds'] = 1234
    custom_values['timeout'] = 1234

    class _WorkflowService:
        def __init__(self) -> None:
            self.updated = None

        async def get_workflows(self, context):
            return [{'uuid': 'wf-v2', 'name': WRITING_WORKFLOW_NAME}]

        async def get_workflow(self, context, workflow_uuid):
            return {'description': '固定骨架 writing=v2', 'graph': old}

        async def validate_graph(self, context, graph):
            return []

        async def update_workflow(self, context, workflow_uuid, payload):
            self.updated = payload

    workflows = _WorkflowService()

    async def request_context():
        return None

    async def default_model():
        return ''

    service = ProductWritingService(
        SimpleNamespace(workflow_service=workflows),
        SimpleNamespace(_request_context=request_context),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    service._default_model = default_model
    assert asyncio.run(service.ensure_workflow()) == 'wf-v2'
    assert workflows.updated is not None
    assert workflows.updated['description'] == WRITING_WORKFLOW_DESCRIPTION
    updated_nodes = {
        node['id']: node for node in workflows.updated['graph']['nodes']
    }
    updated_edges = {
        (edge['from'], edge.get('branch'), edge['to'])
        for edge in workflows.updated['graph']['edges']
    }
    assert 'review_parallel' in updated_nodes
    assert 'review_parallel2' in updated_nodes
    assert ('draft_short', 'ok', 'review_parallel') in updated_edges
    assert ('gate_initial', None, 'gate_detailed') in updated_edges
    preserved = updated_nodes['review_initial']['config']
    assert preserved['instructions'] == 'CUSTOM INITIAL PROMPT'
    preserved_agent = preserved['agent']
    preserved_values = preserved_agent['runner_config'][custom_runner]
    assert preserved_values['prompt'][0]['content'] == 'CUSTOM INITIAL PROMPT'
    assert preserved_values['model']['primary'] == 'custom-model'
    assert preserved['timeout_seconds'] == 1234
    assert (tmp_path / 'writing-workflow-v2-backup.json').is_file()


def test_model_status_is_owned_by_product_operation() -> None:
    issues = _issue_rows(
        '{"issues":[{"loc":"某句","problem":"问题","severity":"high","fix":"改法","status":"fixed"}]}'
    )
    assert issues[0]['status'] == 'open'
    items, verdict, error = _final_rows(
        '{"items":[{"name":"检查","verdict":"pass","note":"ok"}],"verdict":"needs_revision"}'
    )
    assert error is None
    assert verdict == 'needs_revision'
    assert any(item['verdict'] == 'fail' for item in items)
    items, verdict, error = _final_rows('not json')
    assert items == [] and verdict == '' and error
    rows, error = _issue_rows_checked('{"foo":1}')
    assert rows == [] and error
    rows, error = _issue_rows_checked('{"issues":"none"}')
    assert rows == [] and error
    items, verdict, error = _final_rows('{"verdict":"pass","items":"none"}')
    assert items == [] and verdict == '' and error
    items, verdict, error = _final_rows('{"verdict":"pass","items":[]}')
    assert items == [] and verdict == '' and error
    fenced = """说明：这里有花括号 {不是 JSON}。
```json
{"items":[{"name":"检查","verdict":"pass","note":"ok"}],"verdict":"pass"}
```
结束。"""
    assert _parse_json_object(fenced) is not None
    items, verdict, error = _final_rows(fenced)
    assert error is None and verdict == 'pass' and items


def test_review_and_final_gates_reject_missing_arrays(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份关于冬季培训的通知。',
                'profile': 'notice',
                'materials': MATERIAL,
                'retrieval': False,
            }
        )
    )
    case_id = prepared['case_id']
    review = asyncio.run(
        service.gate_review_case(
            {
                'case_id': case_id,
                'stage': 'initial',
                'round': 1,
                'text': '{"foo":1}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert review['pass'] is False and review['parse_error']
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': '{"verdict":"pass","items":"none"}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert final['pass'] is False and final['all_pass'] is False
    assert final['parse_error']


def test_failed_case_can_never_be_packed_as_pass(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    store = WritingCaseStore(tmp_path / 'cases')
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=store)
    case = {
        'case_id': 'case-fail',
        'task_text': '写一份通知',
        'conversation_id': 'conv-1',
        'profile': {'doc': '通知', 'sections': []},
        'spec': {'task_text': '写一份通知'},
        'draft': {'text': '很短的未通过稿'},
        'audit': {'rows': [], 'score': 100},
        'round': 2,
        'finals': {'2': {'all_pass': False, 'items': []}},
        'reviews': {},
        'route': {},
    }
    store.save(case)
    with pytest.raises(ProductWritingError):
        asyncio.run(service.pack_case({'case_id': 'case-fail'}, success=True))


def test_promo_selfcheck_removes_upstream_names_before_final_review(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '给客户写一份知识中枢企业版对外介绍，1,200～1,600 字。',
                'profile': 'promo',
                'materials': MATERIAL,
                'retrieval': False,
            }
        )
    )
    draft = (
        '知识中枢企业版介绍\n\n是什么\n'
        '企业已经在用的 LangBot 提供账号、登录与工作区，员工账号沿用 LangBot 用户。\n\n'
        '解决什么问题\n企业缺组织与权限。\n\n能带来什么\n按岗可见。\n\n'
        '怎么做到\n在 LangBot 上补组织层与权限层。\n\n怎么开始\n从试点开始。'
    )
    checked = asyncio.run(
        service.selfcheck_case({'case_id': prepared['case_id'], 'draft': draft})
    )
    assert 'LangBot' not in checked['text']
    assert '现有平台' in checked['text']
    stored = service.cases.get(prepared['case_id'])
    assert 'LangBot' not in (stored.get('draft') or {}).get('text', '')


def test_pack_pass_sends_confirmed_plan_title_to_legacy_pack(tmp_path, monkeypatch) -> None:
    from docx import Document

    from kb_core.writing import pack as legacy_pack

    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    monkeypatch.setattr(legacy_pack, 'OUT_ROOT', str(tmp_path / 'writing_v2'))
    monkeypatch.setattr(legacy_pack, 'RUN_ROOT', str(tmp_path / 'runs'))
    store = WritingCaseStore(tmp_path / 'cases')
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=store)
    service._file_service = ProductFileService(root=tmp_path / 'files')

    task_text = (
        '写一份关于举办2026年冬季安全生产培训的通知，发给各生产单位：'
        '2026年12月22日上午9:00在办公楼三楼会议室举办培训；'
        '请于2026年12月20日前报送名单；联系人张工，联系电话020-12345678。'
    )
    plan_title = '华东公司关于举办2026年冬季安全生产培训的通知'
    draft_text = (
        '各生产单位：\n\n'
        '【小节】通知缘由\n'
        '为做好2026年冬季安全生产工作，华东公司决定举办冬季安全生产培训。'
        '现将有关事项通知如下：\n\n'
        '【小节】有关事项\n'
        '一、培训时间：2026年12月22日上午9:00。\n'
        '二、培训地点：办公楼三楼会议室。\n\n'
        '【小节】工作要求\n'
        '一、各生产单位于2026年12月20日前将参训人员名单报送安全环保部。\n\n'
        '【小节】联系方式\n'
        '联系人：张工；联系电话：020-12345678。\n\n'
        '特此通知。\n\n'
        '华东公司\n'
        '2026年12月19日'
    )
    case = {
        'case_id': 'case-title',
        'task_text': task_text,
        'conversation_id': 'conv-1',
        'profile': {'doc': '通知', 'sections': ['通知缘由', '有关事项', '工作要求', '联系方式']},
        'spec': {
            'task_text': task_text,
            'task_type': '起草',
            'genre': '通知',
            'sections': ['通知缘由', '有关事项', '工作要求', '联系方式'],
        },
        'prep': {'plan': {'title': plan_title}},
        'draft': {'text': draft_text},
        'audit': {'rows': [], 'score': 100},
        'round': 1,
        'finals': {'1': {'all_pass': True}},
        'reviews': {},
        'route': {},
        'materials': [],
        'revisions': {},
    }
    store.save(case)

    packed = asyncio.run(service.pack_case({'case_id': case['case_id']}, success=True))

    assert packed['title'] == plan_title
    stored = store.get(case['case_id'])
    assert stored['pack_record']['title'] == plan_title
    assert stored['pack_record']['format_audit']['pass'] is True, stored['pack_record']['format_audit']
    assert stored['deliverables']['docx']['name'] == plan_title + '_定稿.docx'
    doc = Document(stored['deliverables']['docx']['path'])
    paragraphs = [p for p in doc.paragraphs if p.text.strip()]
    assert paragraphs[0].text.strip() == plan_title
    assert sum(1 for p in paragraphs if p.text.strip() == plan_title) == 1


def test_gate_flow_marks_missing_must_and_failed_final(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份关于冬季培训的通知，不要编造。',
                'profile': 'notice',
                'materials': MATERIAL,
                'retrieval': False,
                'conversation_id': 'conv-1',
            }
        )
    )
    case_id = prepared['case_id']
    checked = asyncio.run(service.selfcheck_case({'case_id': case_id, 'draft': PASS_TEXT}))
    assert checked['ungrounded'] == 0
    draft_gate = asyncio.run(
        service.gate_draft_case({'case_id': case_id, 'text': PASS_TEXT, 'unsupported': checked['ungrounded']})
    )
    assert draft_gate['pass'] is True
    initial = asyncio.run(
        service.gate_review_case(
            {
                'case_id': case_id,
                'stage': 'initial',
                'round': 1,
                'text': '{"issues":[]}',
                'draft': PASS_TEXT,
            }
        )
    )
    detailed = asyncio.run(
        service.gate_review_case(
            {
                'case_id': case_id,
                'stage': 'detailed',
                'round': 1,
                'text': '{"issues":[]}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert initial['pass'] is True and detailed['pass'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': '{"items":[{"name":"检查","verdict":"pass","note":""}],"verdict":"pass"}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert final['all_pass'] is True
    # 强制失败：终审返回 needs_revision，产品门禁不得把它包装成通过。
    failed = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': '{"items":[],"verdict":"needs_revision"}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert failed['all_pass'] is False
    assert failed['pass'] is False
    # profile 允许的修订轮数为 1 时，第一轮不通过不得进入 revise。
    case = service.cases.get(case_id)
    case['profile']['max_rounds'] = 1
    service.cases.save(case)
    no_revision = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': '{"items":[],"verdict":"needs_revision"}',
                'draft': PASS_TEXT,
            }
        )
    )
    assert no_revision['all_pass'] is False
    assert no_revision['should_revise'] is False


def test_failed_reports_are_named_not_final(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    monkeypatch.setenv('KB_OUTPUT_DIR', str(tmp_path / 'outputs'))
    monkeypatch.setenv('KB_DATA_DIR', str(tmp_path / 'kb-data'))
    monkeypatch.setenv('KB_ROOT', str(tmp_path / 'kb'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    service._file_service = ProductFileService(root=tmp_path / 'files')
    case = {
        'case_id': 'case-fail-pack',
        'task_text': '写一份通知',
        'conversation_id': 'conv-1',
        'profile': {'doc': '通知', 'sections': []},
        'spec': {'task_text': '写一份通知'},
        'draft': {'text': '正文' * 120},
        'audit': {'rows': [], 'score': 100},
        'round': 2,
        'finals': {'2': {'all_pass': False, 'items': [{'name': '篇幅', 'verdict': 'fail', 'note': '太短'}]}},
        'reviews': {},
        'route': {},
    }
    service.cases.save(case)
    packed = asyncio.run(service.pack_case({'case_id': case['case_id']}, success=False))
    names = [item['name'] for item in packed['deliverables'].values()]
    assert any('未通过说明' in name for name in names)
    assert any('未通过稿' in name for name in names)
    assert not any('定稿' in name for name in names)
    assert '未通过' in packed['summary']


def test_draft_gate_warnings_persist_and_clear_after_revision(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份关于冬季培训的通知。',
                'profile': 'notice',
                'materials': MATERIAL,
                'retrieval': False,
            }
        )
    )
    case_id = prepared['case_id']
    gate = asyncio.run(
        service.gate_draft_case(
            {'case_id': case_id, 'text': SHORT_WARN_TEXT, 'unsupported': 0}
        )
    )
    assert gate['pass'] is True
    assert gate['warns']
    case = service.cases.get(case_id)
    assert case['draft']['gate_failed'] == []
    assert case['draft']['gate_warns'] == gate['warns']
    asyncio.run(
        service.collect_revision(
            {
                'case_id': case_id,
                'round': 2,
                'text': json.dumps({'revised': PASS_TEXT, 'changes': []}, ensure_ascii=False),
            }
        )
    )
    case = service.cases.get(case_id)
    assert case['draft']['gate_failed'] == []
    assert case['draft']['gate_warns'] == []
    assert case['draft']['missing_sections'] == []


def test_failed_report_does_not_claim_final_when_draft_blocked(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    monkeypatch.setenv('KB_OUTPUT_DIR', str(tmp_path / 'outputs'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    service._file_service = ProductFileService(root=tmp_path / 'files')
    case = {
        'case_id': 'case-draft-short',
        'task_text': '写一份通知',
        'conversation_id': 'conv-1',
        'profile': {'doc': '通知', 'sections': []},
        'spec': {'task_text': '写一份通知'},
        'draft': {'text': '太短'},
        'audit': {'rows': [], 'score': 100},
        'round': 1,
        'gates': {'draft': {'pass': False, 'too_short': True}},
        'finals': {},
        'reviews': {},
        'route': {},
    }
    service.cases.save(case)
    packed = asyncio.run(service.pack_case({'case_id': case['case_id']}, success=False))
    notice = Path(packed['deliverables']['notice']['path']).read_text(encoding='utf-8')
    assert '起草门禁' in notice
    assert '终审未通过' not in notice
    assert '终审' not in packed['summary']


def test_failed_report_names_review_gate_not_final(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    monkeypatch.setenv('KB_OUTPUT_DIR', str(tmp_path / 'outputs'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    service._file_service = ProductFileService(root=tmp_path / 'files')
    case = {
        'case_id': 'case-review-failed',
        'task_text': '写一份通知',
        'conversation_id': 'conv-1',
        'profile': {'doc': '通知', 'sections': []},
        'spec': {'task_text': '写一份通知'},
        'draft': {'text': PASS_TEXT},
        'audit': {'rows': [], 'score': 100},
        'round': 1,
        'finals': {
            '1': {
                'pass': True,
                'all_pass': False,
                'items': [{'name': '终审项', 'verdict': 'pass', 'note': ''}],
            }
        },
        'reviews': {
            'initial': {'1': {'pass': False, 'issues': [{'severity': 'high', 'problem': '缺项'}]}},
            'detailed': {'1': {'pass': True, 'issues': []}},
        },
        'route': {},
    }
    service.cases.save(case)
    packed = asyncio.run(service.pack_case({'case_id': case['case_id']}, success=False))
    notice = Path(packed['deliverables']['notice']['path']).read_text(encoding='utf-8')
    assert '初审/详审门禁' in notice
    assert '终审未通过' not in notice
    assert '初审/详审门禁' in packed['summary']


def test_v1_graph_migrates_roles_tools_and_models_without_losing_old_archive(tmp_path) -> None:
    import copy

    old = copy.deepcopy(build_writing_graph())
    # 去掉 v2 新增节点/连接，模拟上一版 v1 的图；迁移本身不校验旧图，但角色配置要被保留。
    for node_id in ('revise1', 'gate_revise1', 'selfcheck_after1', 'gate_draft_after1'):
        old['nodes'] = [node for node in old['nodes'] if node.get('id') != node_id]
    remove = {('gate_detailed', 'revise1'), ('revise1', 'gate_revise1'), ('gate_revise1', 'selfcheck_after1'),
              ('selfcheck_after1', 'gate_draft_after1'), ('gate_draft_after1', 'review_final')}
    old['edges'] = [edge for edge in old['edges'] if (edge['from'], edge['to']) not in remove]
    old['edges'].append({'from': 'gate_detailed', 'to': 'review_final'})
    draft = next(node for node in old['nodes'] if node['id'] == 'draft')
    draft['config']['agent']['runner_config']['builtin:knowledgehub/LocalAgent/default']['model'] = {
        'primary': 'model-old',
        'fallbacks': [],
        'reasoning': {},
    }
    draft['config']['timeout_seconds'] = 333
    draft['config']['agent']['allowed_tools'] = ['kb_search', 'doc_read']
    old['nodes'] = [node for node in old['nodes'] if 'prep' not in (node.get('config') or {}).get('params', {})]
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    new = service._migrate_v1_graph(old)
    validate_writing_skeleton(new)
    migrated = next(node for node in new['nodes'] if node['id'] == 'draft')
    config = migrated['config']
    model = config['agent']['runner_config']['builtin:knowledgehub/LocalAgent/default']['model']
    assert model['primary'] == 'model-old'
    assert config['timeout_seconds'] == 333
    assert config['agent']['allowed_tools'] == ['kb_search', 'doc_read']


def test_final_gate_blocks_old_review_flags_without_closure_and_signs_after_closure(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service = ProductWritingService(SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases'))
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份关于冬季培训的通知。',
                'profile': 'notice',
                'materials': MATERIAL,
                'retrieval': False,
            }
        )
    )
    case_id = prepared['case_id']
    case = service.cases.get(case_id)
    issue_loc = '一、培训时间地点：2026年12月22日上午9:00'
    fixed = PASS_TEXT.replace('上午9:00', '上午9:30')
    case['draft'] = {'text': PASS_TEXT}
    case['reviews'] = {
        'initial': {
            '1': {
                'pass': False,
                'issues': [
                    {
                        'id': 'initial-1-1',
                        'loc': issue_loc,
                        'problem': '培训时间与素材不一致',
                        'severity': 'high',
                        'fix': '按素材修正培训时间',
                        'status': 'open',
                    }
                ],
            }
        },
        'detailed': {'1': {'pass': True, 'issues': []}},
    }
    service.cases.save(case)
    import json as _json
    items = _json.dumps(
        {'items': [{'name': '检查', 'verdict': 'pass', 'note': ''}], 'verdict': 'pass'},
        ensure_ascii=False,
    )
    # S-518 旧 bug 样例：A5 fail + A6 pass + A8 pass + ignore_reviews=True
    # 曾被放行；现在没有逐条闭环证据就必须阻断交付。
    blocked = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': items,
                'draft': PASS_TEXT,
                'ignore_reviews': True,
            }
        )
    )
    assert blocked['all_pass'] is False
    assert blocked['pass'] is False
    assert blocked['review_closures'][0]['status'] == 'open'
    with pytest.raises(ProductWritingError):
        asyncio.run(service.pack_case({'case_id': case_id}, success=True))

    # A7 真实改稿并留下可核对记录后，A8 才能在逐条闭环后签最终稿。
    case = service.cases.get(case_id)
    case['draft'] = {'text': fixed}
    case['revisions'] = {
        '1': {
            'text': fixed,
            'applied': True,
            'base_text': PASS_TEXT,
            'changes': [
                {
                    'before': issue_loc,
                    'after': issue_loc.replace('上午9:00', '上午9:30'),
                    'why': 'initial-1-1 按素材修正培训时间',
                }
            ],
        }
    }
    service.cases.save(case)
    new = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': items,
                'draft': fixed,
                'ignore_reviews': True,
            }
        )
    )
    assert new['all_pass'] is True
    assert new['pass'] is True
    assert new['review_closures'][0]['status'] == 'closed'
