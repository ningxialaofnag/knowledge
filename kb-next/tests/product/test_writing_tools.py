"""T3-4：插件工具挂写作角色（角色策略、requires_tools、授权、冻结与审计）。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from langbot.pkg.product.writing import (
    ProductWritingService,
    WritingCaseStore,
    build_writing_graph,
    validate_writing_skeleton,
)
from langbot.pkg.product.writing_tools import (
    build_tool_snapshot,
    normalize_grants,
    role_required_tools,
    role_tool_plan,
)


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


def _snapshot(
    *,
    grants=None,
    tools=('demo_search',),
    installed=True,
    enabled=True,
    permission_pending=False,
    connected=True,
):
    plugins = {}
    if installed:
        plugins['acme/demo'] = {
            'installed': True,
            'enabled': enabled,
            'permission_pending': permission_pending,
            'tools': list(tools),
            'version': '0.1.0',
            'digest': 'sha256:demo',
        }
    return {
        'grants': dict(grants if grants is not None else {'acme/demo': list(tools)}),
        'plugins': plugins,
        'runtime': {'enabled': True, 'connected': connected},
    }


def _plan(role, *, base=('kb_search',), tools=('demo_search',), roles=None, **snapshot_kw):
    return role_tool_plan(
        role,
        list(base),
        _route_plan(tools, roles if roles is not None else ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8']),
        _snapshot(**snapshot_kw),
        host_tool_names={'kb_search', 'web_search', 'doc_check'},
        role_host_allowed=set(base),
    )


def test_role_policy_blocks_a1_a2_a8_and_allows_a3_to_a7() -> None:
    for role in ('evidence', 'draft', 'initial', 'detailed', 'revise'):
        plan = _plan(role)
        assert plan['plugin'] == ['demo_search'], role
        assert plan['stage'] in {'A3', 'A4', 'A5', 'A6', 'A7'}
    for role in ('interview', 'plan', 'final'):
        plan = _plan(role)
        assert plan['plugin'] == [], role
        assert any(row['reason'] == 'role_blocked' for row in plan['denied']), role


def test_requires_tools_is_required_and_not_copied_from_chat() -> None:
    plan = _plan('draft', tools=())
    assert plan['required'] == []
    assert plan['plugin'] == []
    assert plan['denied'] == []

    snapshot = _snapshot(grants={})
    snapshot['chat_allowed_tools'] = ['demo_search']
    plan = role_tool_plan(
        'draft',
        ['kb_search'],
        _route_plan(['demo_search'], ['A4']),
        snapshot,
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    assert plan['plugin'] == []
    assert plan['denied'][0]['reason'] == 'not_authorized'
    assert '扩展中心' in plan['denied'][0]['fix']


@pytest.mark.parametrize(
    ('snapshot_kw', 'reason'),
    [
        ({'installed': False}, 'plugin_not_installed'),
        ({'enabled': False}, 'plugin_disabled'),
        ({'permission_pending': True}, 'permission_pending'),
    ],
)
def test_missing_plugin_states_deny_with_actionable_reason(snapshot_kw, reason) -> None:
    plan = role_tool_plan(
        'draft',
        ['kb_search'],
        _route_plan(['demo_search'], ['A4']),
        _snapshot(**snapshot_kw),
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    assert plan['plugin'] == []
    assert plan['denied'][0]['reason'] == reason
    assert plan['denied'][0]['fix']


def test_unknown_tool_and_disconnected_runtime_are_denied() -> None:
    disconnected = _snapshot(installed=False, grants={}, connected=False)
    plan = role_tool_plan(
        'draft',
        ['kb_search'],
        _route_plan(['demo_search'], ['A4']),
        disconnected,
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    assert plan['denied'][0]['reason'] == 'plugin_runtime_unavailable'

    plan = role_tool_plan(
        'draft',
        ['kb_search'],
        _route_plan(['demo_search'], ['A4']),
        _snapshot(installed=False, grants={}, connected=True),
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    assert plan['denied'][0]['reason'] == 'plugin_not_installed'


def test_host_tool_not_in_base_is_not_silently_added() -> None:
    plan = role_tool_plan(
        'draft',
        [],
        _route_plan(['kb_search'], ['A4']),
        _snapshot(),
        host_tool_names={'kb_search'},
        role_host_allowed={'kb_search'},
    )
    assert plan['allowed'] == []
    assert plan['denied'][0]['reason'] == 'host_not_selected'


def test_role_required_tools_reads_skill_roles_and_legacy_fallback() -> None:
    plan = _route_plan(['demo_search', 'kb_search'], ['A4', 'A5'])
    assert role_required_tools(plan, 'A4') == ['demo_search', 'kb_search']
    assert role_required_tools(plan, 'A6') == []
    legacy = {'skills': [{'id': 'old'}], 'tools_needed': ['demo_search']}
    assert role_required_tools(legacy, 'A4') == ['demo_search']
    catalog = {'old': {'id': 'old', 'roles': ['A4'], 'requires_tools': ['demo_search']}}
    assert role_required_tools(legacy, 'A4', catalog) == ['demo_search']


def test_snapshot_freezes_skill_revisions_plugin_digest_and_denials() -> None:
    plan = _plan('draft')
    snapshot = build_tool_snapshot(
        {'draft': plan},
        _route_plan(['demo_search'], ['A4']),
        _snapshot(),
        [{'id': 'demo', 'role': 'writing', 'revision': 'rev-1', 'digest': 'sha256:skill'}],
        conversation_id='conv-1',
    )
    assert snapshot['skills'][0]['revision'] == 'rev-1'
    assert snapshot['plugins']['acme/demo']['digest'] == 'sha256:demo'
    assert snapshot['roles']['draft']['plugin'] == ['demo_search']
    assert snapshot['policy']['blocked_stages'] == ['A1', 'A2', 'A8']
    assert snapshot['conversation_id'] == 'conv-1'
    assert normalize_grants({'acme/demo': ['demo_search', 'demo_search']}) == {
        'acme/demo': ['demo_search']
    }


def test_prepare_run_tools_injects_only_open_roles_without_persisting(tmp_path, monkeypatch) -> None:
    from langbot.pkg.product import writing as writing_module

    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )
    graph = build_writing_graph()
    validate_writing_skeleton(graph)

    async def stored_workflow():
        return 'wf', {'graph': build_writing_graph()}

    service._stored_workflow = stored_workflow

    async def fake_snapshot(ap):
        return _snapshot()

    captured: dict = {}
    monkeypatch.setattr(writing_module, 'plugin_runtime_snapshot', fake_snapshot)
    monkeypatch.setattr(
        writing_module,
        'record_tool_plan',
        lambda *args, **kwargs: captured.update(kwargs),
    )
    prep = {
        'prep_id': 'prep-1',
        'case_id': 'case-1',
        'route_plan': _route_plan(['demo_search'], ['A4', 'A5', 'A6', 'A7', 'A8']),
    }
    result = asyncio.run(
        service._prepare_run_tools(
            graph,
            prep,
            SimpleNamespace(workspace_uuid='ws', instance_uuid='inst'),
            {'uuid': 'conv-1'},
            skill_catalog=None,
        )
    )
    nodes = {node['id']: node for node in graph['nodes']}
    for node_id in ('draft', 'review_initial', 'review_detailed', 'revise1'):
        agent = nodes[node_id]['config']['agent']
        assert 'demo_search' in agent['allowed_tools']
        assert agent['_writing_audit']['run_id'] == 'prep-1'
        assert agent['_writing_audit']['case_id'] == 'case-1'
        assert agent['_writing_audit']['conversation_id'] == 'conv-1'
    assert 'demo_search' not in nodes['review_final']['config']['agent']['allowed_tools']
    assert result['roles']['final']['plugin'] == []
    assert result['roles']['final']['denied'][0]['reason'] == 'role_blocked'
    assert captured['run_id'] == 'prep-1'
    assert captured['case_id'] == 'case-1'
    # 注入只运行在本次 graph 副本上；持久化骨架没有被写回。
    stored_graph = asyncio.run(service._stored_workflow())[1]['graph']
    stored_draft = next(node for node in stored_graph['nodes'] if node['id'] == 'draft')
    assert stored_draft['config']['agent']['allowed_tools'] == []


def test_audit_records_plugin_calls_and_denied_decisions(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
    from langbot.pkg.product.writing_tool_audit import (
        record_plugin_tool_call,
        record_tool_plan,
        writing_tool_context,
    )

    scope = SkillScope('ws-1', 'inst-1')
    store = SkillMetaStore(tmp_path / 'langbot.db', scope)
    store.ensure_schema()
    context = SimpleNamespace(workspace_uuid='ws-1', instance_uuid='inst-1')
    ap = SimpleNamespace()
    with writing_tool_context(
        {
            'role': 'draft',
            'role_stage': 'A4',
            'run_id': 'prep-1',
            'case_id': 'case-1',
            'conversation_id': 'conv-1',
        }
    ):
        record_plugin_tool_call(
            ap,
            context,
            tool_name='demo_search',
            plugin_id='acme/demo',
            outcome='ok',
            duration_ms=12,
        )
    record_tool_plan(
        ap,
        context,
        {
            'draft': {
                'stage': 'A4',
                'satisfied': [
                    {'tool': 'demo_search', 'source': 'plugin', 'plugin_id': 'acme/demo'}
                ],
                'denied': [
                    {
                        'tool': 'other_tool',
                        'reason': 'not_authorized',
                        'message': '未授权',
                        'fix': '到扩展中心开启写作授权',
                    }
                ],
            }
        },
        run_id='prep-1',
        case_id='case-1',
        conversation_id='conv-1',
    )
    rows = store.list_audit()
    by_action = {row['action']: row for row in rows}
    assert by_action['writing.tool.call']['target'] == 'demo_search'
    assert by_action['writing.tool.call']['result'] == 'ok'
    assert by_action['writing.tool.call']['run_id'] == 'prep-1'
    assert 'acme/demo' in by_action['writing.tool.call']['detail']
    assert by_action['writing.tool.granted']['target'] == 'demo_search'
    assert by_action['writing.tool.denied']['target'] == 'other_tool'
    assert by_action['writing.tool.denied']['result'] == 'denied'


def test_run_tool_audit_case_ids_do_not_leak_between_cases(tmp_path, monkeypatch) -> None:
    from langbot.pkg.product import writing as writing_module

    service = ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )

    async def stored_workflow():
        return 'wf', {'graph': build_writing_graph()}

    service._stored_workflow = stored_workflow

    async def fake_snapshot(ap):
        return _snapshot()

    monkeypatch.setattr(writing_module, 'plugin_runtime_snapshot', fake_snapshot)
    captured: list[dict] = []
    monkeypatch.setattr(
        writing_module, 'record_tool_plan', lambda *args, **kwargs: captured.append(kwargs)
    )
    for case_id in ('case-A', 'case-B'):
        graph = build_writing_graph()
        prep = {
            'prep_id': f'prep-{case_id}',
            'case_id': case_id,
            'route_plan': _route_plan(['demo_search'], ['A4']),
        }
        result = asyncio.run(
            service._prepare_run_tools(
                graph, prep, SimpleNamespace(workspace_uuid='ws', instance_uuid='inst'),
                {'uuid': 'conv-1'}, skill_catalog=None,
            )
        )
        draft = next(n for n in graph['nodes'] if n['id'] == 'draft')
        assert draft['config']['agent']['_writing_audit']['case_id'] == case_id
        assert result['roles']['draft']['stage'] == 'A4'
    assert [item['case_id'] for item in captured] == ['case-A', 'case-B']


def test_prep_call_agent_uses_temporary_tools_and_audit_context() -> None:
    from langbot.pkg.product.writing_prep import ProductWritingPrepService
    from langbot.pkg.product.writing_tool_audit import current_writing_tool_context

    captured: dict = {}

    class FakeAgentService:
        async def debug_agent(self, context, agent_uuid, payload, **kwargs):
            captured['agent_uuid'] = agent_uuid
            captured['kwargs'] = kwargs
            captured['audit'] = current_writing_tool_context()
            return {'final_text': 'ok'}

    async def request_context():
        return SimpleNamespace(workspace_uuid='ws-1')

    async def agent_uuid(role):
        return 'agent-1'

    service = ProductWritingPrepService(
        SimpleNamespace(agent_service=FakeAgentService()),
        SimpleNamespace(_request_context=request_context),
    )
    service._agent_uuid = agent_uuid
    service._prep_call_overrides['conv-x'] = {
        'allowed_tools': ['kb_search', 'demo_search'],
        'audit_context': {'role': 'evidence', 'role_stage': 'A3', 'run_id': 'prep-1'},
    }
    text = asyncio.run(
        service._call_agent(
            'evidence',
            text='查一下',
            prompt_extra='',
            model_uuid='',
            conversation_id='conv-x',
        )
    )
    assert text == 'ok'
    assert captured['agent_uuid'] == 'agent-1'
    assert captured['kwargs']['allowed_tools'] == ['kb_search', 'demo_search']
    assert captured['audit']['role_stage'] == 'A3'
    assert current_writing_tool_context() is None
    assert 'conv-x' not in service._prep_call_overrides


def test_chat_attach_and_writing_authorization_do_not_copy_each_other(monkeypatch) -> None:
    from langbot.pkg.product import extensions as ext
    from langbot.pkg.product.extensions import ExtensionCenter
    from langbot.pkg.product.settings import chat_agent_api

    class FakeStore:
        def __init__(self):
            self.data = {'writing_tool_grants_json': {}}

        async def values(self):
            return {key: dict(value) if isinstance(value, dict) else value for key, value in self.data.items()}

        async def update(self, key, updater):
            self.data[key] = updater(self.data.get(key) or {})
            return {'key': key}

    class FakeConnector:
        async def get_plugin_info(self, author, name):
            return {
                'components': [
                    {
                        'manifest': {
                            'manifest': {
                                'kind': 'Tool',
                                'metadata': {'name': 'demo_search'},
                            }
                        }
                    }
                ]
            }

    setting = SimpleNamespace(
        plugin_author='acme',
        plugin_name='demo',
        enabled=True,
        permission_snapshot={'capabilities': []},
        permission_declaration=None,
        tombstoned_at=None,
    )
    store = FakeStore()
    ap = SimpleNamespace(product_settings=store, logger=None)
    center = ExtensionCenter(ap)
    center._require_runtime = lambda: FakeConnector()

    async def get_setting(author, name):
        return setting

    center._setting = get_setting
    center._audit = lambda *args, **kwargs: None
    monkeypatch.setattr(ext, 'permission_status', lambda ap, row: {'pending_confirmation': False})

    applied: list[dict] = []

    async def fake_agent(ap):
        return {'agent': {'config': {'allowed_tools': []}}}

    async def fake_apply(ap, payload):
        applied.append(dict(payload))

    monkeypatch.setattr(chat_agent_api, '_agent', fake_agent)
    monkeypatch.setattr(chat_agent_api, '_apply', fake_apply)

    attached = asyncio.run(center.attach_to_chat('acme/demo', True))
    assert attached['chat_tools'] == ['demo_search']
    assert store.data['writing_tool_grants_json'] == {}
    assert len(applied) == 1

    authorized = asyncio.run(center.set_writing_authorization('acme/demo', True))
    assert authorized['tools'] == ['demo_search']
    assert store.data['writing_tool_grants_json'] == {'acme/demo': ['demo_search']}
    assert len(applied) == 1


def test_tool_manager_only_audits_plugin_tool_calls(monkeypatch) -> None:
    from langbot.pkg.product import writing_tool_audit as audit_module
    from langbot.pkg.provider.tools import toolmgr as toolmgr_module
    from langbot.pkg.provider.tools.toolmgr import ToolManager

    called: dict = {}

    def fake_record(ap, context, **kwargs):
        called.update(kwargs)
        called['workspace'] = context.workspace_uuid

    monkeypatch.setattr(
        toolmgr_module,
        'get_query_execution_context',
        lambda query: SimpleNamespace(workspace_uuid='ws-1', instance_uuid='inst-1'),
    )
    monkeypatch.setattr(audit_module, 'record_plugin_tool_call', fake_record)
    manager = ToolManager(SimpleNamespace(logger=None))
    manager._record_writing_plugin_tool(
        name='demo_search',
        source='host',
        source_id=None,
        query=object(),
        outcome='ok',
    )
    assert called == {}
    manager._record_writing_plugin_tool(
        name='demo_search',
        source='plugin',
        source_id='acme/demo',
        query=object(),
        outcome='ok',
        duration_ms=7,
    )
    assert called['tool_name'] == 'demo_search'
    assert called['plugin_id'] == 'acme/demo'
    assert called['outcome'] == 'ok'
    assert called['workspace'] == 'ws-1'


def test_extension_writing_authorization_is_separate_and_requires_confirmation(monkeypatch) -> None:
    from langbot.pkg.product import extensions as ext
    from langbot.pkg.product.extensions import ExtensionCenter, ExtensionError

    class FakeStore:
        def __init__(self):
            self.data = {'writing_tool_grants_json': {}}

        async def values(self):
            return {key: dict(value) if isinstance(value, dict) else value for key, value in self.data.items()}

        async def update(self, key, updater):
            self.data[key] = updater(self.data.get(key) or {})
            return {'key': key}

    class FakeConnector:
        async def get_plugin_info(self, author, name):
            return {
                'components': [
                    {
                        'manifest': {
                            'manifest': {
                                'kind': 'Tool',
                                'metadata': {'name': 'demo_search'},
                            }
                        }
                    }
                ]
            }

    setting = SimpleNamespace(
        plugin_author='acme',
        plugin_name='demo',
        enabled=True,
        permission_snapshot={'capabilities': []},
        permission_declaration=None,
        tombstoned_at=None,
    )
    store = FakeStore()
    ap = SimpleNamespace(product_settings=store, logger=None)
    center = ExtensionCenter(ap)
    center._require_runtime = lambda: FakeConnector()

    async def get_setting(author, name):
        return setting

    center._setting = get_setting
    center._audit = lambda *args, **kwargs: None
    monkeypatch.setattr(ext, 'permission_status', lambda ap, row: {'pending_confirmation': False})

    result = asyncio.run(center.set_writing_authorization('acme/demo', True))
    assert result['role'] == 'writing'
    assert result['tools'] == ['demo_search']
    assert store.data['writing_tool_grants_json'] == {'acme/demo': ['demo_search']}

    result = asyncio.run(center.set_writing_authorization('acme/demo', False))
    assert result['authorized'] is False
    assert store.data['writing_tool_grants_json'] == {}

    monkeypatch.setattr(ext, 'permission_status', lambda ap, row: {'pending_confirmation': True})
    with pytest.raises(ExtensionError) as caught:
        asyncio.run(center.set_writing_authorization('acme/demo', True))
    assert caught.value.code == 'extension_permission_pending'
    assert store.data['writing_tool_grants_json'] == {}

    setting.enabled = False
    monkeypatch.setattr(ext, 'permission_status', lambda ap, row: {'pending_confirmation': False})
    with pytest.raises(ExtensionError) as caught:
        asyncio.run(center.set_writing_authorization('acme/demo', True))
    assert caught.value.code == 'extension_disabled'
