"""T3-3：任务包→角色子集、独立任务路径与任务交付包。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing import (
    TASK_ROLE_SUBSETS,
    ProductWritingError,
    ProductWritingService,
    WritingCaseStore,
    _structure_headings,
    build_task_writing_graph,
    build_writing_graph,
    task_from_prep,
    task_from_route_plan,
    validate_task_writing_skeleton,
    validate_writing_skeleton,
)
from langbot.pkg.product.writing_pipeline import (
    apply_prep_result,
    begin_writing,
    new_pipeline,
)
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepService,
)
from langbot.pkg.product.writing_route import ProductWritingRouteService

ORIGINAL = (
    '一、总体要求\n\n'
    '2026年要完成50%的整改任务。\n\n'
    '二、主要措施\n\n'
    '加强检查。'
)


def _plan(task: str) -> dict:
    return {
        'route_version': 'route-v2',
        'skills': [
            {
                'id': f'{task}-task',
                'role': 'task',
                'name': task,
                'task': [task],
                'roles': list(TASK_ROLE_SUBSETS[task]),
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


def _prepare(service: ProductWritingService, task: str) -> dict:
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
                    'base_draft': ORIGINAL,
                },
            }
        )
    )


def _issues(text: str = '数字缺依据') -> str:
    return json.dumps(
        {
            'issues': [
                {
                    'loc': '一、总体要求',
                    'problem': text,
                    'severity': 'high',
                    'fix': '补依据',
                }
            ]
        },
        ensure_ascii=False,
    )


def _final_pass() -> str:
    return json.dumps(
        {
            'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}],
            'verdict': 'pass',
        },
        ensure_ascii=False,
    )


def test_task_graphs_use_role_subsets_without_touching_write_skeleton() -> None:
    base = build_writing_graph()
    validate_writing_skeleton(base)
    before = json.dumps(base, sort_keys=True, ensure_ascii=False)
    for task, expected in (
        ('revise', {'draft', 'revise', 'final'}),
        ('review', {'final'}),
        ('polish', {'revise', 'final'}),
    ):
        graph = build_task_writing_graph(task, base_graph=base)
        validate_task_writing_skeleton(graph, task)
        nodes = {node['id']: node for node in graph['nodes']}
        agents = {
            str(node['config']['role'])
            for node in graph['nodes']
            if node['type'] == 'agent'
        }
        assert agents == expected
        assert nodes['gate_final']['config']['params']['task'] == task
        assert nodes['gate_final']['config']['params']['allow_revise'] is False
        assert 'ignore_reviews' not in nodes['gate_final']['config']['params']
        assert nodes['pack_pass']['config']['operation'] == 'product.writing.task.pack'
        if task == 'review':
            assert 'draft' not in nodes and 'task_draft' not in nodes
            assert nodes['review_parallel']['config']['operation'] == 'product.writing.review.parallel'
            initial = nodes['review_parallel']['config']['params']['initial_input']
            detailed = nodes['review_parallel']['config']['params']['detailed_input']
            assert 'review_detailed' not in initial and 'review_initial' not in detailed
        if task == 'polish':
            assert 'review_parallel' not in nodes
    assert json.dumps(base, sort_keys=True, ensure_ascii=False) == before
    tampered = build_task_writing_graph('review', base_graph=base)
    tampered['nodes'] = [node for node in tampered['nodes'] if node['id'] != 'review_final']
    with pytest.raises(ProductWritingError):
        validate_task_writing_skeleton(tampered, 'review')


def test_structure_headings_ignore_body_changes_but_catch_structure_edits() -> None:
    original = (
        '一、培训时间地点。2026年12月22日上午9:00。\n'
        '（一）总体要求。按原要求执行。\n'
        '3.1 实时数据库 指存储实时数据的数据库，接入对象为现有系统。\n'
        '5.7、5.8、5.9所列判定条件均按本条第（3）项执行。\n'
        '## 附录 说明\n'
    )
    polished = original.replace('2026年12月22日上午9:00', '2026年12月22日 9:00')
    polished = polished.replace('按原要求执行', '按原要求严格落实')
    polished = polished.replace(
        '指存储实时数据的数据库，接入对象为现有系统',
        '指用于存储实时数据的数据库，接入对象包括现有系统',
    )
    assert _structure_headings(original) == _structure_headings(polished)
    added = polished + '\n4.1 新增子标题\n'
    assert _structure_headings(original) != _structure_headings(added)
    renamed = polished.replace('## 附录 说明', '## 附录 补充说明')
    assert _structure_headings(original) != _structure_headings(renamed)
    assert _structure_headings('5.7、5.8、5.9所列判定条件均按本条第（3）项执行。') == []


def test_task_pack_node_params_match_operation_input() -> None:
    from langbot.pkg.api.application.writing_operations import WritingTaskPackInput

    base = build_writing_graph()
    for task in ('revise', 'review', 'polish'):
        graph = build_task_writing_graph(task, base_graph=base)
        nodes = {node['id']: node for node in graph['nodes']}
        for node_id in ('pack_pass', 'pack_fail'):
            params = set((nodes[node_id]['config'].get('params') or {}).keys())
            assert params <= set(WritingTaskPackInput.model_fields), (task, node_id, params)


def test_review_final_uses_opinion_prompt_not_draft_acceptance() -> None:
    base = build_writing_graph()
    review = build_task_writing_graph('review', base_graph=base)
    nodes = {node['id']: node for node in review['nodes']}
    prompt = nodes['review_final']['config']['instructions']
    assert '只对《审校意见》签字' not in prompt  # 角色提示词，输入模板另算
    assert '原稿的成稿质量不在本次判定范围' in prompt
    assert '不得要求原稿通过' in prompt
    assert '高风险意见完整就是合格产出' in prompt
    agent = nodes['review_final']['config']['agent']
    runner_id = agent['runner']['id']
    system = agent['runner_config'][runner_id]['prompt'][0]['content']
    assert system == prompt
    # 写任务与修改/润色任务的 A8 仍是原终审提示词
    write_nodes = {node['id']: node for node in base['nodes']}
    assert '原稿的成稿质量不在本次判定范围' not in write_nodes['review_final']['config']['instructions']
    for task in ('revise', 'polish'):
        graph = build_task_writing_graph(task, base_graph=base)
        row = {node['id']: node for node in graph['nodes']}['review_final']
        assert '原稿的成稿质量不在本次判定范围' not in row['config']['instructions']


def test_revise_and_polish_use_their_own_resign_prompts() -> None:
    base = build_writing_graph()
    for task, marker in (
        ('revise', '本次不是 write 任务的成稿验收'),
        ('polish', '原稿已有问题不是失败理由'),
    ):
        graph = build_task_writing_graph(task, base_graph=base)
        nodes = {node['id']: node for node in graph['nodes']}
        prompt = nodes['review_final']['config']['instructions']
        assert marker in prompt
        assert '依据给定的【需求单】、【写作方案】' not in prompt
        agent = nodes['review_final']['config']['agent']
        runner_id = agent['runner']['id']
        assert agent['runner_config'][runner_id]['prompt'][0]['content'] == prompt

    polish = build_task_writing_graph('polish', base_graph=base)
    nodes = {node['id']: node for node in polish['nodes']}
    assert '本次任务不是修改、不是重写、不是审校' in nodes['task_revise']['config']['instructions']
    assert '不得增删或改变规范性用语' in nodes['task_revise']['config']['instructions']
    assert '没有增删或改变“应/必须/不得/宜/可”等规范性用语' in nodes['review_final']['config']['instructions']
    assert '只改语言表达与衔接' in nodes['task_revise']['config']['input']
    assert 'prepare.result.skill_block' in nodes['task_revise']['config']['input']
    assert 'prepare.result.brief' not in nodes['task_revise']['config']['input']
    assert 'prepare.result.skill_block' in nodes['review_final']['config']['input']
    revise = build_task_writing_graph('revise', base_graph=base)
    revise_nodes = {node['id']: node for node in revise['nodes']}
    assert '本次任务不是修改、不是重写、不是审校' not in revise_nodes['task_revise']['config']['instructions']
    assert 'prepare.result.brief' in revise_nodes['review_final']['config']['input']


def test_route_plan_and_prep_keep_task_metadata() -> None:
    catalog = {
        'review-task': {
            'id': 'review-task',
            'kind': 'task',
            'name': '审校',
            'description': '审校',
            'triggers': ['审校'],
            'task': 'review',
            'roles': list(TASK_ROLE_SUBSETS['review']),
            'deliverable': '审校意见',
            'enabled': True,
            'revision': 'r1',
            'digest': 'd1',
        }
    }
    plan = asyncio.run(
        ProductWritingRouteService().route(
            {'task': {'id': 'review', 'name': '审校'}},
            text='请审校',
            catalog=catalog,
            explicit=['review-task'],
            allow_auto=False,
        )
    )
    row = next(item for item in plan['skills'] if item['role'] == 'task')
    assert row['task'] == ['review']
    assert row['roles'] == list(TASK_ROLE_SUBSETS['review'])
    assert row['deliverable'] == '审校意见'
    task, by_plan = task_from_route_plan(plan)
    assert task == 'review' and by_plan['id'] == 'review-task'
    fallback, _ = task_from_prep({'task_type': 'polish'})
    assert fallback == 'polish'


def test_prep_pipeline_marks_unused_roles_skipped() -> None:
    prep = apply_prep_result(
        new_pipeline(),
        {'status': 'awaiting_confirm', 'task_type': 'review'},
    )
    states = {item['role']: item['state'] for item in prep['roles']}
    assert states['interview'] == 'completed'
    assert states['plan'] == 'skipped' and states['evidence'] == 'skipped'
    assert states['draft'] == 'skipped' and states['revise'] == 'skipped'
    writing = begin_writing(prep, task='review')
    states = {item['role']: item['state'] for item in writing['roles']}
    assert states['initial'] == 'pending' and states['detailed'] == 'pending'
    assert states['final'] == 'pending' and states['draft'] == 'skipped'


class _PrepConversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: list[dict] = []

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        row = self.rows[conversation_uuid]
        if 'meta' in kwargs:
            row['meta'] = kwargs['meta']
        return row

    async def update_meta(self, workspace_uuid, conversation_uuid, updater):
        row = self.rows.get(conversation_uuid)
        if row is None:
            return None
        meta = dict(row.get('meta')) if isinstance(row.get('meta'), dict) else {}
        updated = updater(meta)
        if updated is None:
            return meta
        row['meta'] = updated
        return updated

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        self.messages.append({'conversation': conversation_uuid, **kwargs})
        return {'ok': True}


class _PrepWebchat:
    def __init__(self, route) -> None:
        self.ap = SimpleNamespace()
        self.router = ProductRouter()
        self.conversations = _PrepConversations()
        self.skill_preloader = None
        self.route = route

    async def _execution_context(self, *, workspace_uuid=None):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')


class _ReviewRoute:
    async def route(self, need_brief, **kwargs):
        return {
            'route_version': 'route-v2',
            'skills': [
                {
                    'id': 'gongwen',
                    'role': 'writing',
                    'name': '公文写作',
                    'revision': 'r1',
                    'digest': 'd1',
                    'enabled': True,
                },
                {
                    'id': 'review-task',
                    'role': 'task',
                    'name': '审校',
                    'task': ['review'],
                    'roles': list(TASK_ROLE_SUBSETS['review']),
                    'deliverable': '审校意见',
                    'revision': 'r1',
                    'digest': 'd2',
                    'enabled': True,
                },
            ],
            'missing': [],
            'unbound': [],
            'conflicts': [],
            'catalog_snapshot': 'snap-test',
            'catalog_size': 3,
            'model': {},
        }


def test_review_prep_skips_plan_and_evidence_agents() -> None:
    webchat = _PrepWebchat(_ReviewRoute())
    webchat.conversations.rows['conv-review'] = {
        'uuid': 'conv-review',
        'workspace_uuid': 'ws-1',
        'meta': {},
        'material_sid': '',
    }
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    service._round_policy = lambda: (1, 3)

    async def material_block(conversation, materials):
        return ''

    service._material_block = material_block
    called: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        called.append(role)
        return '需求已清楚。\n' + STATE_SENTINEL + '\n' + json.dumps(
            {
                'ready': True,
                'frontier': [],
                'task_type': 'review',
                'need_brief': {
                    'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
                    'domains': [],
                    'task': {'id': 'review', 'name': '审校'},
                    'audience': '',
                    'format': 'docx',
                    'constraints': [],
                },
                'brief': {'task': '审校这份通知', 'doc_type': '通知'},
            },
            ensure_ascii=False,
        )

    service._call_agent = fake_agent

    async def run():
        return [item async for item in service.run_message(webchat.conversations.rows['conv-review'], '请审校这份通知')]

    events = asyncio.run(run())
    state = webchat.conversations.rows['conv-review']['meta']['writing_prep']
    assert called == ['interview']
    assert state['status'] == 'awaiting_confirm'
    assert state['task_type'] == 'review'
    assert state['task_roles'] == list(TASK_ROLE_SUBSETS['review'])
    assert state['plan']['title'] == '审校意见'
    skipped = {
        item['role']
        for item in events
        if item.get('type') == 'role_progress' and item.get('state') == 'skipped'
    }
    assert skipped == {'plan', 'evidence'}
    assert '确认并开始审校' in state['plan_text']


def test_review_to_revise_keeps_findings_behind_explicit_confirm() -> None:
    webchat = _PrepWebchat(_ReviewRoute())
    route_plan = {
        'route_version': 'route-v2',
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'revision': 'r1', 'digest': 'd1'},
            {
                'id': 'review-task',
                'role': 'task',
                'name': '审校',
                'task': ['review'],
                'roles': list(TASK_ROLE_SUBSETS['review']),
                'revision': 'r1',
                'digest': 'd2',
            },
        ],
        'frozen': True,
        'frozen_at': '2026-12-24 22:40:00',
    }
    revise_plan = {
        'route_version': 'route-v2',
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'revision': 'r1', 'digest': 'd1'},
            {
                'id': 'revise-task',
                'role': 'task',
                'name': '修改',
                'task': ['revise'],
                'roles': list(TASK_ROLE_SUBSETS['revise']),
                'deliverable': '修改稿+改动对照',
                'revision': 'r1',
                'digest': 'd3',
            },
        ],
        'frozen': False,
        'missing': [],
        'unbound': [],
        'conflicts': [],
    }
    context = {
        'task_type': 'review',
        'case_id': 'case-review',
        'findings': [{'loc': '一、总体要求', 'problem': '缺依据', 'fix': '补依据'}],
        'final': {'all_pass': True, 'items': []},
    }
    state = {
        'prep_id': 'prep-review',
        'status': 'completed',
        'created_at': '2026-12-24 22:30:00',
        'original_text': '请审校这份通知',
        'model_uuid': '',
        'skill': 'gongwen',
        'profile_id': 'notice',
        'requested_skills': ['gongwen', 'review-task'],
        'answer_rounds': 1,
        'min_rounds': 1,
        'max_rounds': 3,
        'confirmed_at': '2026-12-24 22:30:00',
        'need_brief': {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'task': {'id': 'review', 'name': '审校'},
        },
        'brief': {'task': '审校这份通知', 'doc_type': '通知'},
        'plan': {'title': '审校意见', 'sections': []},
        'evidence': {'items': [], 'gaps': []},
        'route_plan': route_plan,
        'skills': ['gongwen', 'review-task'],
        'route_version': route_plan['route_version'],
        'body_written': True,
        'version_no': 1,
        'versions': [],
        'last_body': ORIGINAL,
        'case_id': 'case-review',
        'outputs': [],
        'task_type': 'review',
        'task_roles': list(TASK_ROLE_SUBSETS['review']),
        'task_context': context,
        'switch_pending': {
            'id': 'switch-review-revise',
            'requested_skills': ['gongwen', 'revise-task'],
            'route_plan': revise_plan,
        },
    }
    webchat.conversations.rows['conv-review'] = {
        'uuid': 'conv-review',
        'workspace_uuid': 'ws-1',
        'meta': {'writing_prep': state},
        'material_sid': '',
    }
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    next_state = asyncio.run(
        service.decide_switch(webchat.conversations.rows['conv-review'], 'keep')
    )
    assert next_state['status'] == 'awaiting_confirm'
    assert next_state['task_type'] == 'revise'
    assert next_state['task_roles'] == list(TASK_ROLE_SUBSETS['revise'])
    assert next_state['base_draft'] == ORIGINAL
    assert next_state['review_context']['findings'][0]['problem'] == '缺依据'
    assert next_state['version_no'] == 2
    assert next_state['versions'][-1]['route_plan']['skills'][1]['task'] == ['review']
    assert next_state['plan']['notes'][0].startswith('修改任务')
    assert '确认并开始修改' in next_state['plan_text']


def test_review_task_only_outputs_opinion(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'review')
    case_id = prepared['case_id']
    case = service.cases.get(case_id)
    assert case['task_type'] == 'review'
    assert case['task_roles'] == list(TASK_ROLE_SUBSETS['review'])
    assert case['original_draft'] == ORIGINAL
    assert case['draft']['text'] == ORIGINAL
    for stage in ('initial', 'detailed'):
        result = asyncio.run(
            service.gate_review_case(
                {
                    'case_id': case_id,
                    'stage': stage,
                    'round': 1,
                    'text': _issues(),
                    'draft': ORIGINAL,
                    'task': 'review',
                }
            )
        )
        # 审校任务的高风险问题是产出，不是审校失败。
        assert result['pass'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': _final_pass(),
                'draft': ORIGINAL,
                'ignore_reviews': True,
                'task': 'review',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True
    prep = ProductWritingPrepService(SimpleNamespace(), SimpleNamespace(writing=service))
    context = prep._case_task_context(case_id)
    assert context['task_type'] == 'review'
    assert context['findings'][0]['loc'] == '一、总体要求'
    assert context['final']['all_pass'] is True
    packed = asyncio.run(service.pack_task_case({'case_id': case_id, 'task': 'review'}, success=True))
    assert set(packed['deliverables']) == {'review_md'}
    assert 'docx' not in packed['deliverables']
    content = open(packed['deliverables']['review_md']['path'], encoding='utf-8').read()
    assert '# 审校意见' in content
    assert 'A5 结构审' in content and 'A6 事实审' in content and 'A8 终审' in content
    assert '不改动原稿' in content and '数字缺依据' in content
    assert service.cases.get(case_id)['draft']['text'] == ORIGINAL


def test_revise_task_keeps_original_modified_and_diff(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'revise')
    case_id = prepared['case_id']
    a4 = ORIGINAL.replace('加强检查。', '加强检查和整改闭环。')
    captured = asyncio.run(service.capture_task_draft({'case_id': case_id, 'text': a4}))
    assert captured['text'] == a4
    for stage in ('initial', 'detailed'):
        reviewed = asyncio.run(
            service.gate_review_case(
                {
                    'case_id': case_id,
                    'stage': stage,
                    'round': 1,
                    'text': '{"issues":[]}',
                    'draft': a4,
                    'task': 'revise',
                }
            )
        )
        assert reviewed['pass'] is True
    revised = ORIGINAL.replace('加强检查。', '加强检查，确保闭环。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': case_id,
                'round': 1,
                'task': 'revise',
                'text': json.dumps(
                    {
                        'revised': revised,
                        'changes': [
                            {'before': a4, 'after': revised, 'why': '补上闭环表述'}
                        ],
                    },
                    ensure_ascii=False,
                ),
            }
        )
    )
    assert collected['applied'] is True
    assert '补上闭环表述' in collected['changes_text']
    assert '加强检查，确保闭环。' in collected['changes_text']
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': _final_pass(),
                'draft': revised,
                'ignore_reviews': True,
                'task': 'revise',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True
    packed = asyncio.run(service.pack_task_case({'case_id': case_id, 'task': 'revise'}, success=True))
    assert set(packed['deliverables']) == {
        'revised_docx',
        'diff_md',
        'original_md',
        'task_history_md',
    }
    assert packed['deliverables']['revised_docx']['path'].endswith('.docx')
    diff = open(packed['deliverables']['diff_md']['path'], encoding='utf-8').read()
    original = open(packed['deliverables']['original_md']['path'], encoding='utf-8').read()
    assert '修改对照' in diff and '改前' in diff and '加强检查，确保闭环' in diff
    assert '一、总体要求' in original and '加强检查。' in original
    case = service.cases.get(case_id)
    assert case['original_draft'] == ORIGINAL
    assert case['draft']['text'] == revised


def test_polish_task_rejects_fact_or_number_changes(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'polish')
    case_id = prepared['case_id']
    changed = ORIGINAL.replace('2026年', '2027年').replace('50%', '60%')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': case_id,
                'round': 1,
                'task': 'polish',
                'text': json.dumps({'revised': changed, 'changes': []}, ensure_ascii=False),
            }
        )
    )
    assert collected['applied'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': _final_pass(),
                'draft': changed,
                'ignore_reviews': True,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is False
    assert any(item['name'] == '数字和事实未被改动' for item in final['items'])
    with pytest.raises(ProductWritingError):
        asyncio.run(service.pack_task_case({'case_id': case_id, 'task': 'polish'}, success=True))


def test_polish_task_valid_flow_keeps_facts_and_structure(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'lanbot-data'))
    service = _service(tmp_path)
    prepared = _prepare(service, 'polish')
    case_id = prepared['case_id']
    revised = ORIGINAL.replace('加强检查。', '加强检查，确保整改闭环。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': case_id,
                'round': 1,
                'task': 'polish',
                'text': json.dumps(
                    {
                        'revised': revised,
                        'changes': [
                            {'before': '加强检查。', 'after': '加强检查，确保整改闭环。', 'why': '衔接更清楚'}
                        ],
                    },
                    ensure_ascii=False,
                ),
            }
        )
    )
    assert collected['applied'] is True
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': _final_pass(),
                'draft': revised,
                'ignore_reviews': True,
                'task': 'polish',
                'allow_revise': False,
            }
        )
    )
    assert final['all_pass'] is True
    packed = asyncio.run(service.pack_task_case({'case_id': case_id, 'task': 'polish'}, success=True))
    assert set(packed['deliverables']) == {
        'polished_docx',
        'diff_md',
        'original_md',
        'task_history_md',
    }
    diff = open(packed['deliverables']['diff_md']['path'], encoding='utf-8').read()
    assert '润色对照' in diff and '确保整改闭环' in diff
