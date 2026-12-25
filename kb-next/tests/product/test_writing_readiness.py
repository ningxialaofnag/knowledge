"""T3-6：缺技能包/缺工具的可操作提示、入口与运行前停住。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product import writing as writing_module
from langbot.pkg.product.writing import ProductWritingReadinessError, ProductWritingService
from langbot.pkg.product.writing_prep import (
    ProductWritingPrepReadinessError,
    ProductWritingPrepService,
)
from langbot.pkg.product.writing_readiness import (
    SETTINGS_EXT_URL,
    SETTINGS_FLOW_URL,
    build_readiness,
)
from langbot.pkg.product.writing_route import ProductWritingRouteService
from langbot.pkg.product.writing_tools import build_tool_snapshot, role_tool_plan


async def _no_model(**_kwargs):  # pragma: no cover - 规则快路径不应调用模型
    raise AssertionError('fast path must not call model')


class _FakePreloader:
    def __init__(self, *, missing=None):
        self.missing = list(missing or [])

    async def prepare(self, text, **kwargs):
        return {
            'text': '',
            'skills': [],
            'snapshot': {'skills': []},
            'missing': self.missing,
            'budget': {},
            'catalog': None,
        }


def _route_plan(tools, roles):
    return {
        'skills': [
            {
                'id': 'demo',
                'role': 'writing',
                'name': '演示包',
                'roles': list(roles),
                'requires_tools': list(tools),
            }
        ],
        'tools_needed': list(tools),
    }


def _base_graph():
    nodes = []
    for node_id, role in (
        ('draft', 'draft'),
        ('review_initial', 'initial'),
        ('review_detailed', 'detailed'),
        ('revise', 'revise'),
        ('review_final', 'final'),
    ):
        nodes.append(
            {
                'id': node_id,
                'type': 'agent',
                'name': role,
                'config': {
                    'role': role,
                    'agent': {'allowed_tools': ['kb_search']},
                },
            }
        )
    return {'nodes': nodes, 'edges': []}


def _plugin_snapshot(*, enabled=True, installed=True, granted=True, connected=True):
    plugins = {}
    if installed:
        plugins['acme/demo'] = {
            'installed': True,
            'enabled': enabled,
            'permission_pending': False,
            'tools': ['demo_search'],
            'version': '0.1.0',
            'digest': 'sha256:demo',
        }
    return {
        'grants': {'acme/demo': ['demo_search']} if granted else {},
        'plugins': plugins,
        'runtime': {'enabled': True, 'connected': connected},
    }


def test_ready_route_with_plugin_tool_has_no_blocking_issue() -> None:
    plan = role_tool_plan(
        'draft',
        ['kb_search'],
        _route_plan(['demo_search'], ['A4', 'A5', 'A6', 'A7']),
        _plugin_snapshot(),
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    readiness = build_readiness(
        tool_snapshot=build_tool_snapshot({'draft': plan}, _route_plan(['demo_search'], ['A4']), _plugin_snapshot())
    )
    assert readiness['blocking'] is False
    assert readiness['status'] == 'ready'
    assert plan['plugin'] == ['demo_search']


@pytest.mark.parametrize(
    'reason',
    [
        'plugin_not_installed',
        'plugin_disabled',
        'permission_pending',
        'not_authorized',
        'ambiguous_plugin',
        'plugin_runtime_unavailable',
        'role_blocked',
        'host_not_selected',
        'host_role_blocked',
    ],
)
def test_missing_tool_points_to_the_matching_settings_entry(reason) -> None:
    readiness = build_readiness(
        tool_snapshot={
            'roles': {
                'initial': {
                    'stage': 'A5',
                    'denied': [
                        {
                            'tool': 'demo_search',
                            'reason': reason,
                            'message': '工具当前不可用',
                            'fix': '按提示处理',
                        }
                    ],
                }
            }
        }
    )
    assert readiness['blocking'] is True
    issue = readiness['issues'][0]
    assert issue['message'].startswith('A5（结构审）')
    assert issue['fix'] == '按提示处理'
    expected = (
        SETTINGS_FLOW_URL
        if reason in {'host_not_selected', 'host_role_blocked'}
        else SETTINGS_EXT_URL
    )
    assert issue['action']['url'] == expected
    assert issue['action']['target'] == '_parent'


def test_missing_and_disabled_skills_block_but_stale_revision_only_warns() -> None:
    readiness = build_readiness(
        skill_missing=[
            {'id': 'ehs-expert', 'role': 'domain', 'kind': 'missing'},
            {'id': 'gongwen', 'role': 'writing', 'kind': 'disabled'},
            {'id': 'lunwen', 'role': 'writing', 'kind': 'revision_unavailable'},
        ]
    )
    assert readiness['blocking'] is True
    assert readiness['blocking_count'] == 2
    assert readiness['warning_count'] == 1
    actions = {row['skill_id']: row['action'] for row in readiness['issues'] if row['action']}
    assert actions['ehs-expert']['url'] == SETTINGS_EXT_URL
    assert actions['gongwen']['url'] == SETTINGS_EXT_URL


def test_tool_preparation_error_is_blocking() -> None:
    readiness = build_readiness(tool_snapshot={'error': 'runtime down', 'roles': {}})
    assert readiness['blocking'] is True
    assert readiness['issues'][0]['code'] == 'tool_preparation_error'
    assert readiness['issues'][0]['action']['url'] == SETTINGS_EXT_URL


def test_missing_user_skill_has_install_entry_and_enable_keeps_existing_action() -> None:
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    catalog = {
        'writing-task': {
            'id': 'writing-task',
            'kind': 'task',
            'name': '写作',
            'description': '写作任务',
            'triggers': ['写一份'],
            'task': 'write',
            'domain': '',
            'enabled': True,
            'revision': 'r1',
            'aliases': [],
            'legacy_id': '',
            'excludes': [],
            'compatible_with': [],
            'source': 'builtin',
            'primary': True,
        }
    }
    result = asyncio.run(
        service.route(
            {
                'genre': {'id': 'gongwen', 'name': '公文'},
                'domains': [],
                'task': {'id': 'write', 'name': '写作'},
            },
            text='写一份通知',
            catalog=catalog,
            explicit=[{'id': 'ghost-writing', 'role': 'writing'}],
        )
    )
    missing = next(row for row in result['missing'] if row.get('id') == 'ghost-writing')
    assert missing['kind'] == 'not_installed'
    assert missing['install']['url'] == SETTINGS_EXT_URL
    assert missing['install']['target'] == '_parent'
    assert 'enable' not in missing


def _setup_run(tmp_path, monkeypatch, *, preloader, route_plan, plugin_snapshot):
    executed = {'called': False}

    class _WorkflowService:
        async def execute_workflow(self, *args, **kwargs):  # pragma: no cover - 应在之前停下
            executed['called'] = True
            raise AssertionError('readiness 失败时不应启动写作流程')

    async def _ensure() -> str:
        return 'wf-1'

    async def _graph(model_uuid='', *, fast=False):
        return _base_graph(), 'model-1'

    async def _execution(workspace_uuid):
        return ExecutionContext(instance_uuid='i', workspace_uuid=workspace_uuid, placement_generation=1)

    async def _value(value):
        return value

    async def _plugin_snapshot(_ap):
        return plugin_snapshot

    webchat = SimpleNamespace(
        skill_preloader=preloader,
        ensure_local_owner=lambda: _value('acct-1'),
        _request_context=lambda: _value(None),
    )
    service = ProductWritingService(
        SimpleNamespace(workflow_service=_WorkflowService()), webchat, cases=[]
    )
    monkeypatch.setattr(service, 'ensure_workflow', _ensure)
    monkeypatch.setattr(service, '_graph_for_run', _graph)
    monkeypatch.setattr(service, '_execution_context', _execution)
    monkeypatch.setattr(writing_module, 'plugin_runtime_snapshot', _plugin_snapshot)
    monkeypatch.setattr(writing_module, 'record_tool_plan', lambda *args, **kwargs: None)
    result = asyncio.run(
        service.run(
            {
                'context': SimpleNamespace(workspace_uuid='w'),
                'conversation': {'uuid': 'conv-1'},
                'text': '写一份通知',
                'prep': {'route_plan': route_plan, 'skills': ['demo']},
            },
            lambda event: _value(None),
        )
    )
    return result, executed


def test_run_stops_before_workflow_when_required_plugin_tool_is_missing(
    tmp_path, monkeypatch
) -> None:
    with pytest.raises(ProductWritingReadinessError) as caught:
        _setup_run(
            tmp_path,
            monkeypatch,
            preloader=_FakePreloader(),
            route_plan=_route_plan(['demo_search'], ['A4']),
            plugin_snapshot=_plugin_snapshot(enabled=False),
        )
    readiness = caught.value.readiness
    assert readiness['blocking'] is True
    assert readiness['issues'][0]['code'] == 'plugin_disabled'
    assert readiness['issues'][0]['action']['url'] == SETTINGS_EXT_URL


def test_run_stops_before_workflow_when_confirmed_skill_disappeared(
    tmp_path, monkeypatch
) -> None:
    with pytest.raises(ProductWritingReadinessError) as caught:
        _setup_run(
            tmp_path,
            monkeypatch,
            preloader=_FakePreloader(
                missing=[{'id': 'gongwen', 'role': 'writing', 'kind': 'missing'}]
            ),
            route_plan=_route_plan([], ['A4']),
            plugin_snapshot=_plugin_snapshot(),
        )
    readiness = caught.value.readiness
    assert readiness['blocking'] is True
    assert readiness['issues'][0]['skill_id'] == 'gongwen'
    assert readiness['issues'][0]['action']['url'] == SETTINGS_EXT_URL


def test_evidence_role_missing_tool_stops_before_agent(monkeypatch) -> None:
    called = {'agent': False}

    async def fake_tools(role):
        return ['kb_search']

    async def fake_material(*args, **kwargs):
        return ''

    async def fake_skill(*args, **kwargs):
        return '', 0

    async def fake_evidence_plan(state, role):
        return {
            'role': 'evidence',
            'stage': 'A3',
            'base': ['kb_search'],
            'required': ['demo_search'],
            'plugin': [],
            'allowed': [],
            'satisfied': [],
            'denied': [
                {
                    'tool': 'demo_search',
                    'reason': 'not_authorized',
                    'message': '插件还没授权给写作角色',
                    'fix': '到扩展中心开启写作授权',
                }
            ],
            'plugins': {},
        }

    async def fake_agent(*args, **kwargs):  # pragma: no cover - 应在调用前停下
        called['agent'] = True
        raise AssertionError('缺工具时不应调用 A3')

    service = ProductWritingPrepService(SimpleNamespace(), SimpleNamespace())
    monkeypatch.setattr(service, '_configured_prep_tools', fake_tools)
    monkeypatch.setattr(service, '_material_block', fake_material)
    monkeypatch.setattr(service, '_skill_context', fake_skill)
    monkeypatch.setattr(service, '_prep_role_tool_plan', fake_evidence_plan)
    monkeypatch.setattr(service, '_call_agent', fake_agent)
    state = {
        'prep_id': 'prep-1',
        'brief': {'task': '写一份通知'},
        'profile': {'id': 'default', 'name': '默认'},
        'model_uuid': '',
        'skill': '',
        'original_text': '写一份通知',
        'route_plan': _route_plan(['demo_search'], ['A3']),
    }
    with pytest.raises(ProductWritingPrepReadinessError) as caught:
        asyncio.run(
            service._plan_and_evidence(
                {'uuid': 'conv-1', 'material_sid': ''},
                state,
                [],
                include_plan=False,
            )
        )
    assert caught.value.readiness['blocking'] is True
    assert caught.value.readiness['issues'][0]['action']['url'] == SETTINGS_EXT_URL
    assert called['agent'] is False
