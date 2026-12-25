"""第 13 步：模型桥、会话/写作覆盖口径与模型状态。"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from langbot_plugin.api.entities.builtin.provider.message import Message

from langbot.pkg.agent.runner.config_schema import set_llm_model_selection
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.model_bridge import LangBotModelBridge, ModelBridgeError, ModelBridgeTimeout
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import (
    ProductWritingService,
    WritingCaseStore,
    _role_progress_payload,
    build_writing_graph,
)
from langbot.pkg.utils.workspace_secret import decrypt_keys, encrypt_keys


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _LLMService:
    def __init__(self, models):
        self.models = models
        self.default = models[0]['uuid']
        self.default_writes = []

    async def get_default_model(self, context):
        return self.default

    async def get_llm_models(self, context, include_secret=False):
        return [dict(item) for item in self.models]

    async def get_llm_model(self, context, uuid):
        item = next((row for row in self.models if row['uuid'] == uuid), None)
        return dict(item) if item is not None else None


class _Provider:
    def __init__(self):
        self.calls = []
        self.fail_first = False
        self.delay = 0

    async def invoke_llm(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError('primary provider failed')
        if self.delay:
            await asyncio.sleep(self.delay)
        return Message(role='assistant', content='你好')


class _Model:
    def __init__(self, uuid='m1', name='deepseek-v4-flash', provider=None, abilities=None):
        self.model_entity = SimpleNamespace(
            uuid=uuid,
            name=name,
            workspace_uuid='ws-1',
            abilities=list(abilities or ['func_call', 'reasoning']),
            extra_args={},
        )
        self.provider = provider
        self.reasoning_config_override = None


class _ModelMgr:
    def __init__(self, model):
        self.model = model

    async def get_model_by_uuid(self, context, uuid):
        return self.model


class _Ctx:
    workspace_uuid = 'ws-1'


def _bridge(llm_service, model, loop):
    ap = SimpleNamespace(
        llm_model_service=llm_service,
        model_mgr=_ModelMgr(model),
    )

    async def _context():
        return _Ctx()

    return LangBotModelBridge(ap, loop=loop, context_factory=_context)


def _run_loop_thread():
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    return loop, thread


def _stop_loop(loop, thread):
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)
    loop.close()


def test_provider_keys_are_encrypted_at_rest_and_legacy_plaintext_still_reads() -> None:
    ap = SimpleNamespace(
        instance_config=SimpleNamespace(data={'system': {'jwt': {'secret': 'unit-test-secret'}}})
    )
    encrypted = encrypt_keys(ap, 'ws-1', ['sk-plain-secret'])
    assert encrypted and encrypted[0].startswith('wsec:v1:')
    assert 'sk-plain-secret' not in encrypted[0]
    assert decrypt_keys(ap, 'ws-1', encrypted) == ['sk-plain-secret']
    assert decrypt_keys(ap, 'ws-1', ['sk-legacy-plaintext']) == ['sk-legacy-plaintext']


def test_request_model_override_preserves_fallbacks_and_reasoning() -> None:
    descriptor = SimpleNamespace(
        config_schema=[
            {
                'name': 'model',
                'type': 'model-fallback-selector',
                'default': {'primary': '', 'fallbacks': [], 'reasoning': {}},
            }
        ]
    )
    config = {
        'model': {
            'primary': 'm-old',
            'fallbacks': ['fb-1', 'm-new', 'fb-2'],
            'reasoning': {'m-old': 'low'},
        }
    }
    assert set_llm_model_selection(descriptor, config, 'm-new') is True
    assert config['model'] == {
        'primary': 'm-new',
        'fallbacks': ['fb-1', 'fb-2'],
        'reasoning': {'m-old': 'low'},
    }


def test_model_bridge_resolves_default_name_and_provider_alias() -> None:
    models = [
        {
            'uuid': 'm1',
            'name': 'deepseek-v4-flash',
            'provider': {'name': 'knowledgehub-deepseek', 'requester': 'deepseek-chat-completions'},
        },
        {
            'uuid': 'm2',
            'name': 'deepseek-reasoner',
            'provider': {'name': 'knowledgehub-deepseek', 'requester': 'deepseek-chat-completions'},
        },
    ]
    loop = asyncio.new_event_loop()
    try:
        bridge = _bridge(_LLMService(models), _Model(), loop)

        async def _check() -> None:
            ctx = _Ctx()
            assert await bridge.resolve_model_uuid(None, ctx) == 'm1'
            assert await bridge.resolve_model_uuid('', ctx) == 'm1'
            assert await bridge.resolve_model_uuid('m2', ctx) == 'm2'
            assert await bridge.resolve_model_uuid('deepseek-reasoner', ctx) == 'm2'
            assert await bridge.resolve_model_uuid('deepseek', ctx) == 'm1'
            with pytest.raises(ModelBridgeError):
                await bridge.resolve_model_uuid('no-such-model', ctx)

        asyncio.run(_check())
    finally:
        loop.close()


def test_model_bridge_sync_call_maps_thinking_and_retries() -> None:
    provider = _Provider()
    model = _Model(provider=provider)
    models = [
        {
            'uuid': 'm1',
            'name': 'deepseek-v4-flash',
            'provider': {'name': 'knowledgehub-deepseek', 'requester': 'deepseek-chat-completions'},
        }
    ]
    loop, thread = _run_loop_thread()
    try:
        bridge = _bridge(_LLMService(models), model, loop)
        text = bridge.chat(
            [{'role': 'user', 'content': '你好'}],
            temperature=0.2,
            max_tokens=64,
            retries=0,
            extra={'thinking': {'type': 'disabled'}},
        )
        assert text == '你好'
        call = provider.calls[0]
        assert call['extra_args']['temperature'] == 0.2
        assert call['extra_args']['max_tokens'] == 64
        assert 'thinking' not in call['extra_args']
        assert call['model'].reasoning_config_override == {'level': 'disabled'}
        assert bridge._provider()['model'] == 'deepseek-v4-flash'

        provider.fail_first = True
        text = bridge.chat([{'role': 'user', 'content': '你好'}], retries=1)
        assert text == '你好'
        assert len(provider.calls) == 3
    finally:
        _stop_loop(loop, thread)


def test_model_bridge_enforces_single_call_timeout() -> None:
    provider = _Provider()
    provider.delay = 1.0
    model = _Model(provider=provider)
    models = [
        {
            'uuid': 'm1',
            'name': 'deepseek-v4-flash',
            'provider': {'name': 'knowledgehub-deepseek', 'requester': 'deepseek-chat-completions'},
        }
    ]
    loop, thread = _run_loop_thread()
    try:
        bridge = _bridge(_LLMService(models), model, loop)
        bridge.timeout = 0.05
        started = time.monotonic()
        with pytest.raises(ModelBridgeTimeout):
            bridge.chat([{'role': 'user', 'content': '慢'}], retries=0)
        assert time.monotonic() - started < 0.8
    finally:
        _stop_loop(loop, thread)


@pytest.mark.asyncio
async def test_session_model_selection_only_writes_conversation() -> None:
    from langbot.pkg.product.router import ProductRouter
    from langbot.pkg.product.webchat import ProductChatError, ProductWebChatService

    class _Conversations:
        def __init__(self):
            self.rows = {
                'c1': {
                    'uuid': 'c1',
                    'model_uuid': None,
                    'title': '旧会话',
                    'kind': 'chat',
                    'source': 'web',
                    'agent_uuid': 'agent-1',
                }
            }
            self.updates = []

        async def get(self, workspace_uuid, conversation_uuid):
            return self.rows.get(conversation_uuid)

        async def update(self, workspace_uuid, conversation_uuid, **kwargs):
            self.updates.append(kwargs)
            self.rows[conversation_uuid].update(kwargs)
            return self.rows[conversation_uuid]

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

    conversations = _Conversations()
    llm = _LLMService(
        [
            {'uuid': 'm1', 'name': 'deepseek-v4-flash'},
            {'uuid': 'm2', 'name': 'deepseek-reasoner'},
        ]
    )
    ap = SimpleNamespace(
        workspace_service=_Workspace(),
        llm_model_service=llm,
    )
    service = ProductWebChatService(ap, router=ProductRouter(), conversations=conversations)

    async def _context(**kwargs):
        return _Ctx()

    service._request_context = _context
    session = await service.apply_session_model('ws-1', conversations.rows['c1'], 'm2')
    assert session['model_uuid'] == 'm2'
    assert conversations.updates == [{'model_uuid': 'm2'}]
    assert llm.default == 'm1'
    assert llm.default_writes == []
    with pytest.raises(ProductChatError):
        await service.apply_session_model('ws-1', conversations.rows['c1'], 'missing')


def test_chat_request_uses_conversation_model_override() -> None:
    from langbot.pkg.product.router import ProductRouter
    from langbot.pkg.product.webchat import ProductWebChatService

    class _Conversations:
        async def get(self, workspace_uuid, conversation_uuid):
            return None

    captured = {}

    async def _runner(request, on_result):
        captured.update(request)
        return {'final_text': 'ok', 'run_id': 'run-1'}

    async def _request_context(**kwargs):
        return _Ctx()

    async def _skill_context(text, **kwargs):
        return {'text': '', 'catalog': None}

    ap = SimpleNamespace(workspace_service=_Workspace())
    service = ProductWebChatService(ap, router=ProductRouter(), conversations=_Conversations())
    service.chat_runner = _runner
    service._request_context = _request_context
    service._skill_context = _skill_context
    conversation = {'uuid': 'c1', 'model_uuid': 'm2', 'agent_uuid': 'agent-1'}

    async def _run() -> None:
        events = [event async for event in service._stream_chat(
            SimpleNamespace(workspace_uuid='ws-1'), conversation, '你好', []
        )]
        assert any(event.get('type') == 'run_end' for event in events)

    asyncio.run(_run())
    assert captured['model_uuid'] == 'm2'


def test_migration_prefers_contract_model_over_old_order(tmp_path) -> None:
    spec = importlib.util.spec_from_file_location(
        'migrate_legacy_for_test',
        str(Path(__file__).resolve().parents[2] / 'scripts' / 'migrate_legacy.py'),
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    config = tmp_path / 'data' / 'config'
    config.mkdir(parents=True)
    (config / 'models.json').write_text(
        json.dumps(
            {
                'providers': {
                    'deepseek': {
                        'name': 'DeepSeek',
                        'type': 'deepseek',
                        'baseUrl': 'https://api.deepseek.com',
                        'models': ['some-other-model', 'deepseek-v4-flash'],
                        'apiKeyEnc': 'enc:v1:placeholder',
                    }
                }
            }
        ),
        encoding='utf-8',
    )
    legacy = module._legacy_deepseek(tmp_path)
    assert legacy['model_name'] == 'deepseek-v4-flash'


def _async_value(value):
    async def _inner():
        return value

    return _inner()


def test_writing_run_ignores_chat_model_uuid(tmp_path, monkeypatch) -> None:
    class _WorkflowService:
        async def execute_workflow(self, execution, workflow_uuid, **kwargs):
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
    seen: list[str] = []

    async def _ensure() -> str:
        return 'wf-1'

    async def _graph(model_uuid='', *, fast=False):
        assert fast is False
        seen.append(model_uuid)
        return {'nodes': [], 'edges': []}, 'chosen'

    async def _execution(workspace_uuid):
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
                'model_uuid': 'session-only-model',
            },
            lambda event: _async_value(None),
        )
    )
    assert result['status'] == 'completed'
    assert seen == ['']


def test_pipeline_empty_agent_falls_back_to_workspace_default() -> None:
    from langbot.pkg.pipeline.preproc.preproc import PreProcessor

    class _LLM:
        async def get_default_model(self, context):
            return 'workspace-default'

    ap = SimpleNamespace(
        llm_model_service=_LLM(),
        logger=SimpleNamespace(debug=lambda *args, **kwargs: None),
    )
    processor = PreProcessor(ap)
    context = ExecutionContext(
        instance_uuid='i', workspace_uuid='w', placement_generation=1
    )
    query = SimpleNamespace(
        _execution_context=context, bot_uuid=None, pipeline_uuid=None, query_uuid=None
    )
    assert asyncio.run(processor._effective_primary_uuid(query, '')) == 'workspace-default'
    assert asyncio.run(processor._effective_primary_uuid(query, 'explicit')) == 'explicit'


def test_writing_request_does_not_apply_chat_session_model() -> None:
    class _Conversations:
        def __init__(self):
            self.rows = {}

        async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
            conversation_uuid = conversation_uuid or 'conv-writing'
            row = {
                'uuid': conversation_uuid,
                'title': kwargs.get('title') or '新对话',
                'kind': kwargs.get('kind') or 'writing',
                'source': 'web',
                'agent_uuid': None,
                'model_uuid': None,
            }
            self.rows[conversation_uuid] = row
            return row

        async def get(self, workspace_uuid, conversation_uuid):
            return self.rows.get(conversation_uuid)

        async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
            return None

        async def update(self, workspace_uuid, conversation_uuid, **kwargs):
            row = self.rows.get(conversation_uuid)
            if row is not None and 'meta' in kwargs:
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

    route = {
        'kind': 'writing',
        'is_task': True,
        'task_type': 'doc',
        'genre': '通知',
        'reason': '写作请求',
        'hint': '',
    }
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=SimpleNamespace(classify=lambda text, attachments: dict(route)),
        conversations=_Conversations(),
    )
    applied: list[str] = []

    async def _apply(workspace_uuid, conversation, model_uuid):
        applied.append(model_uuid)

    service.apply_session_model = _apply
    service.writing_runner = None

    async def _run() -> list[dict]:
        return [event async for event in service.stream_events('写一份通知', model_uuid='m2')]

    events = asyncio.run(_run())
    assert applied == []
    assert any(event.get('type') == 'error' for event in events)


def test_chat_explicit_empty_model_clears_session_but_omitted_keeps() -> None:
    class _Conversations:
        def __init__(self):
            self.rows = {}

        async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
            conversation_uuid = conversation_uuid or 'conv-chat'
            row = {
                'uuid': conversation_uuid,
                'title': kwargs.get('title') or '新对话',
                'kind': kwargs.get('kind') or 'chat',
                'source': 'web',
                'agent_uuid': None,
                'model_uuid': None,
            }
            self.rows[conversation_uuid] = row
            return row

        async def get(self, workspace_uuid, conversation_uuid):
            return self.rows.get(conversation_uuid)

        async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
            return None

    route = {
        'kind': 'chat',
        'is_task': False,
        'task_type': '',
        'genre': '',
        'reason': '普通对话',
        'hint': '',
    }
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=SimpleNamespace(classify=lambda text, attachments: dict(route)),
        conversations=_Conversations(),
    )
    applied: list[str] = []

    async def _apply(workspace_uuid, conversation, model_uuid):
        applied.append(model_uuid)

    async def _no_chat(execution, conversation, text, attachments, **kwargs):
        if False:
            yield {}

    service.apply_session_model = _apply
    service._stream_chat = _no_chat

    async def _run(**kwargs) -> list[dict]:
        return [event async for event in service.stream_events('你好', **kwargs)]

    events = asyncio.run(_run(model_uuid=''))
    assert applied == ['']
    assert events[0]['type'] == 'session'

    events = asyncio.run(_run())
    assert applied == ['']
    assert events[0]['type'] == 'session'


def _graph_with_role_models() -> dict:
    graph = build_writing_graph()
    for node in graph['nodes']:
        if node.get('type') != 'agent':
            continue
        role = str((node.get('config') or {}).get('role') or '')
        agent = node['config']['agent']
        runner_id = agent['runner']['id']
        model_uuid = 'm-draft' if role == 'draft' else 'm-review'
        agent['runner_config'][runner_id]['model'] = {
            'primary': model_uuid,
            'fallbacks': ['fb-draft'] if role == 'draft' else [],
            'reasoning': {'m-draft': 'low'} if role == 'draft' else {},
        }
    return graph


def test_writing_role_model_override_is_request_scoped(tmp_path, monkeypatch) -> None:
    graph = _graph_with_role_models()
    stored = {'graph': graph}
    updates = []

    class _WorkflowService:
        async def update_workflow(self, context, workflow_uuid, payload):
            updates.append(payload)

    ap = SimpleNamespace(workflow_service=_WorkflowService())
    writing = ProductWritingService(
        ap, SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )

    async def _stored():
        return 'wf-1', stored

    async def _default():
        return 'm-default'

    async def _context():
        return _Ctx()

    monkeypatch.setattr(writing, '_stored_workflow', _stored)
    monkeypatch.setattr(writing, '_default_model', _default)
    monkeypatch.setattr(writing, '_request_context', _context)

    async def _run() -> None:
        normal, chosen = await writing._graph_for_run()
        assert chosen == 'm-default'
        assert updates == []
        roles = {
            node['config']['role']: node['config']['agent']['runner_config'][
                node['config']['agent']['runner']['id']
            ]['model']['primary']
            for node in normal['nodes']
            if node.get('type') == 'agent'
        }
        assert roles['draft'] == 'm-draft'
        assert roles['initial'] == 'm-review'

        overridden, chosen = await writing._graph_for_run('m-once')
        assert chosen == 'm-once'
        assert updates == []
        for node in overridden['nodes']:
            if node.get('type') == 'agent':
                runner_id = node['config']['agent']['runner']['id']
                selection = node['config']['agent']['runner_config'][runner_id]['model']
                assert selection['primary'] == 'm-once'
                if node['config']['role'] == 'draft':
                    assert selection['fallbacks'] == ['fb-draft']
                    assert selection['reasoning'] == {'m-draft': 'low'}
        # 存储中的角色配置没有因本次覆盖改变。
        assert stored['graph']['nodes'] == graph['nodes']

    asyncio.run(_run())


def test_writing_role_progress_logs_distinct_models() -> None:
    graph = _graph_with_role_models()
    nodes = {node['id']: node for node in graph['nodes']}
    draft = nodes['draft']
    initial = nodes['review_initial']
    a = _role_progress_payload({'node_id': 'draft', 'state': 'started', 'elapsed_ms': 3}, draft)
    b = _role_progress_payload({'node_id': 'review_initial', 'state': 'started', 'elapsed_ms': 4}, initial)
    assert a and b
    assert a['model_uuid'] == 'm-draft'
    assert b['model_uuid'] == 'm-review'
    assert a['model_uuid'] != b['model_uuid']
