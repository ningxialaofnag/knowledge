"""第 17 步设置六节的回归测试（不依赖完整 boot）。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.settings import api as settings_api
from langbot.pkg.product.settings import audit as audit_mod
from langbot.pkg.product.settings import chat_agent_api, extensions_api, workflow_api
from langbot.pkg.product.settings.schema import public_schema


class _FakeWebChat:
    async def ensure_default_chat_agent(self) -> str:
        return 'chat-agent-uuid'

    async def _request_context(self):
        return 'ctx'

    def _default_chat_tools(self) -> list[str]:
        return ['kb_search']


class _FakeAgentService:
    async def get_agent(self, _context, _uuid):
        return {
            'name': '对话助手',
            'config': {
                'runner': {'id': 'local-agent'},
                'runner_config': {'local-agent': {'max-tool-iterations': 10, 'timeout': 300}},
                'allowed_tools': [],
            },
        }


def _chat_client():
    ap = SimpleNamespace(
        product_web_chat=_FakeWebChat(),
        agent_service=_FakeAgentService(),
        logger=None,
    )
    app = Quart(__name__)
    chat_agent_api.register_routes(app, ap)
    return app.test_client()


async def test_chat_agent_rejects_unknown_tools_and_rounds() -> None:
    client = _chat_client()
    response = await client.put(
        '/api/product/settings/chat-agent', json={'tools': ['definitely-not-a-tool']}
    )
    assert response.status_code == 400
    assert '不支持的工具' in (await response.get_json())['error']
    for value in (0, 101, 'x'):
        response = await client.put(
            '/api/product/settings/chat-agent', json={'max_tool_iterations': value}
        )
        assert response.status_code == 400
        assert 'max_tool_iterations' in (await response.get_json())['error']


async def test_chat_agent_rejects_unknown_fields() -> None:
    client = _chat_client()
    response = await client.put(
        '/api/product/settings/chat-agent',
        json={'instructions': 'ok', 'graph': {'nodes': [{'id': 'evil'}]}},
    )
    assert response.status_code == 400
    assert '未知字段' in (await response.get_json())['error']
    response = await client.put(
        '/api/product/settings/chat-agent',
        json={'context': {'window_tokens': 1000, 'evil': 1}},
    )
    assert response.status_code == 400
    assert '未知上下文字段' in (await response.get_json())['error']


def _workflow_client():
    ap = SimpleNamespace(product_writing=object(), logger=None)
    app = Quart(__name__)
    workflow_api.register_routes(app, ap)
    return app.test_client()


async def test_workflow_rejects_unknown_role_and_fields() -> None:
    client = _workflow_client()
    response = await client.put('/api/product/settings/workflow', json={'role': 'hacker'})
    assert response.status_code == 400
    assert '未知写作角色' in (await response.get_json())['error']
    response = await client.put(
        '/api/product/settings/workflow',
        json={'role': 'draft', 'instructions': 'ok', 'graph': {'nodes': []}},
    )
    assert response.status_code == 400
    assert '未知字段' in (await response.get_json())['error']
    response = await client.put(
        '/api/product/settings/workflow/roles/draft',
        json={'instructions': 'ok', 'graph': {'nodes': []}},
    )
    assert response.status_code == 400
    assert '未知字段' in (await response.get_json())['error']
    response = await client.put('/api/product/settings/workflow', json={'role': 'draft'})
    assert response.status_code == 400
    assert '没有可保存的字段' in (await response.get_json())['error']


async def test_extensions_collection_has_no_direct_write_route() -> None:
    class _Ext:
        async def snapshot(self):
            return {
                'ok': True,
                'skills': [{'id': 's1', 'name': '示例 Skill'}],
                'plugins': [],
                'catalog': [],
                'plugin_runtime': {'enabled': False, 'connected': False},
                'plugin_runtime_enabled': False,
                'error': '',
            }

    ap = SimpleNamespace(product_extensions=_Ext(), plugin_connector=None, logger=None)
    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    rules = [rule for rule in app.url_map.iter_rules() if rule.rule == '/api/product/settings/extensions']
    assert len(rules) == 1
    assert 'PUT' not in rules[0].methods and 'POST' not in rules[0].methods
    client = app.test_client()
    response = await client.get('/api/product/settings/extensions')
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['skills'][0]['id'] == 's1'
    assert 'body' not in payload['skills'][0]
    response = await client.put('/api/product/settings/extensions', json={})
    assert response.status_code == 405


async def test_policy_rejects_unknown_keys_over_http(monkeypatch) -> None:
    from langbot.pkg.product.settings.store import normalize_values

    class _Store:
        async def write(self, values, updated_by='local-service'):
            return normalize_values(values)

    ap = SimpleNamespace(product_settings=_Store(), logger=None)
    app = Quart(__name__)
    settings_api.register_routes(app, ap)
    monkeypatch.setattr(settings_api, 'write_generated_config', lambda: {'sha256': 'x'})
    client = app.test_client()
    response = await client.put(
        '/api/product/settings/policy', json={'values': {'hidden_field': 'x'}}
    )
    assert response.status_code == 400
    assert 'unknown' in ((await response.get_json()).get('error') or '')


def test_extensions_schema_writable_after_step18() -> None:
    sections = {section['id']: section for section in public_schema()['sections']}
    assert all(entry['writable'] is True for entry in sections['extensions']['entries'])


def test_audit_records_only_field_names(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit_mod, 'data_root_path', lambda: tmp_path)
    ap = SimpleNamespace(logger=None)
    audit_mod.record(
        ap,
        action='chat-agent.update',
        object_id='chat-agent',
        fields=['instructions', 'tools'],
    )
    line = (tmp_path / 'logs' / 'settings-audit.jsonl').read_text(encoding='utf-8').strip()
    entry = json.loads(line)
    assert set(entry) == {'time', 'actor', 'action', 'object', 'fields'}
    assert entry['fields'] == ['instructions', 'tools']
    assert 'sk-' not in line


async def test_runs_endpoint_returns_workflow_runs() -> None:
    class _Writing:
        cases = SimpleNamespace(root=Path('/nonexistent-cases'))

        async def _stored_workflow(self):
            return 'wf-uuid', {'name': '写作'}

        async def _request_context(self):
            return 'ctx'

    class _WorkflowService:
        async def get_executions(self, _context, _uuid, limit=10):
            return {
                'executions': [
                    {'uuid': 'run-1', 'status': 'failed', 'error': 'model', 'started_at': '', 'finished_at': ''}
                ],
                'total': 3,
            }

    ap = SimpleNamespace(
        product_writing=_Writing(),
        workflow_service=_WorkflowService(),
        logger=None,
    )
    app = Quart(__name__)
    workflow_api.register_routes(app, ap)
    response = await app.test_client().get('/api/product/settings/runs')
    assert response.status_code == 200
    payload = await response.get_json()
    runs = payload['recent_runs']
    assert runs['executions'][0]['uuid'] == 'run-1'
    assert runs['total_executions'] == 3
    assert runs['cases'] == []


def test_provider_key_status_field_matches_settings_ui() -> None:
    from langbot.pkg.product.models import public_provider

    row = public_provider(
        {
            'uuid': 'provider-1',
            'name': 'DeepSeek',
            'requester': 'deepseek-chat-completions',
            'base_url': 'https://api.deepseek.com',
            'api_keys': ['sk-test-not-real'],
        }
    )
    assert row['api_keys_set'] is True
    assert row['api_key_count'] == 1
    assert 'api_keys' not in row

    script = (
        Path(__file__).resolve().parents[2]
        / 'src' / 'langbot' / 'static_user' / 'ui-v2' / 'settings-agent.js'
    ).read_text(encoding='utf-8')
    assert 'p.api_keys_set' in script
    assert 'p.api_key_set' not in script
