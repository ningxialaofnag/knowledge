"""G2-style smoke: default Agent runs the built-in Runner with plugins disabled.

The test wires the product pieces the way production does: the RunnerRegistry
returns the built-in LocalAgent descriptor, AgentService builds the default
Agent config, and RunnerInvoker calls NativeAgentRunner with the run's
ExecutionContext. A scripted model asks for ``kb_search`` and then answers;
the tool executes through NativeHostAPI. No Plugin Runtime RPC or 8765/8766
connection is allowed.
"""

from __future__ import annotations

import socket
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from langbot_plugin.api.entities.builtin.provider.message import FunctionCall, Message, ToolCall
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.agent.native.descriptor import build_builtin_local_agent_descriptor
from langbot.pkg.agent.runner import host_services
from langbot.pkg.agent.runner.id import (
    BUILTIN_LOCAL_AGENT_RUNNER_ID,
    LEGACY_LOCAL_AGENT_RUNNER_ID,
)
from langbot.pkg.agent.runner.invoker import RunnerInvoker
from langbot.pkg.agent.runner.persistent_state_store import reset_persistent_state_store
from langbot.pkg.agent.runner.registry import RunnerRegistry
from langbot.pkg.agent.runner.session_registry import get_session_registry
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.api.http.service.agent import AgentService
from langbot.pkg.api.http.service.pipeline import PipelineService
from langbot.pkg.entity.persistence.agent_run import AgentRun, AgentRunEvent, AgentRuntime
from langbot.pkg.entity.persistence.base import Base
from langbot.pkg.entity.persistence.event_log import EventLog
from langbot.pkg.entity.persistence.runner_state import RunnerState
from langbot.pkg.entity.persistence.transcript import Transcript


@pytest.fixture(autouse=True)
def _no_local_service_connections(monkeypatch):
    attempts: list[object] = []
    real_connect = socket.socket.connect

    def guarded_connect(self, address):
        attempts.append(address)
        host = address[0] if isinstance(address, tuple) else address
        port = address[1] if isinstance(address, tuple) and len(address) > 1 else None
        if host in {'127.0.0.1', 'localhost', '::1'} and port in {8765, 8766}:
            raise AssertionError(f'Native run attempted a local HTTP connection: {address!r}')
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, 'connect', guarded_connect)
    yield attempts


@pytest.fixture
async def engine(tmp_path):
    engine = create_async_engine(f'sqlite+aiosqlite:///{tmp_path / "g2-smoke.db"}')
    tables = [
        AgentRun.__table__,
        AgentRunEvent.__table__,
        AgentRuntime.__table__,
        Transcript.__table__,
        EventLog.__table__,
        RunnerState.__table__,
    ]
    async with engine.begin() as connection:
        await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
    reset_persistent_state_store()
    yield engine
    reset_persistent_state_store()
    await engine.dispose()


class _Logger:
    def __init__(self):
        self.records: list[tuple[str, str]] = []

    def _record(self, level, message):
        self.records.append((level, str(message)))

    def info(self, message, *args, **kwargs):
        self._record('info', message)

    def warning(self, message, *args, **kwargs):
        self._record('warning', message)

    def error(self, message, *args, **kwargs):
        self._record('error', message)

    def debug(self, message, *args, **kwargs):
        self._record('debug', message)

    def exception(self, message, *args, **kwargs):
        self._record('exception', message)


class _DisabledPluginRuntime:
    """Plugin Runtime is disabled; only local workspace validation is allowed."""

    def __init__(self):
        self.is_enable_plugin = False
        self.calls: list[str] = []

    async def require_workspace_context(self, context):
        self.calls.append('require_workspace_context')
        return EXECUTION_CONTEXT

    def _fail(self, name):
        def call(*args, **kwargs):
            self.calls.append(name)
            raise AssertionError(f'Unexpected Plugin Runtime call: {name}')

        return call

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return self._fail(name)


class _PersistenceMgr:
    def __init__(self, db_engine):
        self._engine = db_engine

    def get_db_engine(self):
        return self._engine

    def can_group_workspace_reads(self, workspace_uuid):
        return False

    @asynccontextmanager
    async def tenant_uow(self, workspace_uuid):
        yield SimpleNamespace(workspace_uuid=workspace_uuid)


class _Requester:
    async def count_tokens(self, *, model, messages, funcs, extra_args):
        return sum(len(str(message.content or '')) for message in messages) + len(funcs) * 7


class _ScriptedProvider:
    """First call asks for kb_search, second call answers with the tool result."""

    def __init__(self):
        self.requester = _Requester()
        self.invoke_calls: list[dict] = []

    async def invoke_llm(self, *, query, model, messages, funcs, extra_args, remove_think, execution_context):
        self.invoke_calls.append({'messages': list(messages), 'funcs': list(funcs)})
        if len(self.invoke_calls) == 1:
            return Message(
                role='assistant',
                content='',
                tool_calls=[
                    ToolCall(
                        id='call-1',
                        type='function',
                        function=FunctionCall(name='kb_search', arguments='{"query": "x"}'),
                    )
                ],
            )
        return Message(role='assistant', content='final answer')

    async def invoke_llm_stream(self, *, query, model, messages, funcs, extra_args, remove_think, execution_context):
        message = await self.invoke_llm(
            query=query,
            model=model,
            messages=messages,
            funcs=funcs,
            extra_args=extra_args,
            remove_think=remove_think,
            execution_context=execution_context,
        )
        yield message


class _Model:
    def __init__(self, model_id, provider):
        self.model_entity = SimpleNamespace(
            uuid=model_id,
            name=model_id,
            workspace_uuid='ws-1',
            abilities=['func_call', 'reasoning'],
            extra_args={},
        )
        self.provider = provider
        self.reasoning_config_override = None


class _ModelMgr:
    def __init__(self):
        self.models: dict[str, _Model] = {}

    async def get_model_by_uuid(self, context, model_uuid):
        model = self.models.get(model_uuid)
        if model is None:
            raise ValueError(f'model {model_uuid} not found')
        return model


class _ToolManager:
    def __init__(self):
        self.detail_calls: list[dict] = []
        self.call_calls: list[dict] = []

    async def get_tool_detail(self, context, name, source_ref=None):
        self.detail_calls.append({'context': context, 'name': name, 'source_ref': source_ref})
        if name == 'kb_search':
            return {
                'name': name,
                'description': 'search knowledge base',
                'human_desc': 'search knowledge base',
                'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
            }
        return None

    async def execute_func_call(self, *, name, parameters, query, source_ref=None):
        self.call_calls.append({'name': name, 'parameters': parameters, 'query': query, 'source_ref': source_ref})
        if name == 'kb_search':
            return {'results': [{'title': 'hit', 'content': 'hello'}]}
        raise RuntimeError(f'unknown tool {name}')


class _ArtifactService:
    """Only used if a run touches outputs; rejects unexpected calls."""

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def call(*args, **kwargs):
            raise AssertionError(f'Unexpected artifact service call: {name}')

        return call


class _App:
    def __init__(self, db_engine):
        self.logger = _Logger()
        self.plugin_connector = _DisabledPluginRuntime()
        self.persistence_mgr = _PersistenceMgr(db_engine)
        self.artifact_service = _ArtifactService()
        self.model_mgr = _ModelMgr()
        self.tool_mgr = _ToolManager()
        self.rag_mgr = None
        self.box_service = None


EXECUTION_CONTEXT = ExecutionContext(
    instance_uuid='instance-1',
    workspace_uuid='ws-1',
    placement_generation=1,
    bot_uuid='bot-1',
)


def _resources():
    return {
        'models': [{'model_id': 'model-1', 'model_type': 'llm', 'operations': ['invoke', 'stream', 'count_tokens']}],
        'tools': [
            {
                'tool_name': 'kb_search',
                'tool_type': 'host',
                'operations': ['detail', 'call'],
                'description': 'search',
                'parameters': {'type': 'object', 'properties': {}},
                'source': 'host',
                'source_id': None,
            }
        ],
        'knowledge_bases': [
            {'kb_id': 'kb-1', 'kb_name': 'KB One', 'kb_type': 'local', 'operations': ['list', 'retrieve']}
        ],
        'skills': [],
        'storage': {'plugin_storage': False, 'workspace_storage': False},
        'platform_capabilities': {},
        'workspace_operations': [],
    }


AVAILABLE_APIS = {
    'box': False,
    'run_outputs': False,
    'input_attachments': False,
    'input_attachment_chunks': False,
    'prompt_get': True,
    'history_page': True,
    'history_search': False,
    'event_get': False,
    'event_page': False,
    'state': True,
    'steering_pull': False,
    'steering_ack': False,
    'run_get': True,
    'run_list': False,
    'run_events_page': False,
    'interactions': False,
}


def _payload(run_id, resources, config):
    return {
        'run_id': run_id,
        'trigger': {'type': 'message.received', 'source': 'api'},
        'conversation': {
            'conversation_id': 'conv-1',
            'bot_id': 'bot-1',
            'workspace_id': 'ws-1',
            'launcher_type': 'person',
            'launcher_id': 'user-1',
            'sender_id': 'user-1',
        },
        'event': {
            'event_id': f'evt-{run_id}',
            'event_type': 'message.received',
            'source': 'api',
            'data': {},
        },
        'actor': {'actor_type': 'user', 'actor_id': 'user-1', 'actor_name': 'Tester'},
        'subject': None,
        'input': {'text': 'please search the knowledge base', 'contents': [], 'attachments': []},
        'delivery': {'surface': 'api', 'automatic_reply': False, 'supports_streaming': False},
        'resources': resources,
        'context': {'conversation_id': 'conv-1', 'available_apis': dict(AVAILABLE_APIS)},
        'state': {},
        'runtime': {
            'langbot_version': 'test',
            'trace_id': None,
            'deadline_at': None,
            'metadata': {'workspace_id': 'ws-1', 'bot_id': 'bot-1', 'streaming_supported': False},
        },
        'config': dict(config),
        'adapter': {'extra': {}},
        'metadata': {},
        'variables': {},
    }


async def _register_session(run_id, resources):
    registry = get_session_registry()
    query = host_services.build_run_query(EXECUTION_CONTEXT)
    from langbot_plugin.api.entities.builtin.provider import session as provider_session

    query.session = provider_session.Session(
        launcher_type=provider_session.LauncherTypes.PERSON,
        launcher_id='user-1',
        sender_id='user-1',
        bot_uuid='bot-1',
    )
    query.sender_id = 'user-1'
    await registry.register(
        run_id=run_id,
        runner_id=BUILTIN_LOCAL_AGENT_RUNNER_ID,
        query_id=None,
        plugin_identity='knowledgehub/LocalAgent',
        resources=resources,
        conversation_id='conv-1',
        bot_id='bot-1',
        workspace_id='ws-1',
        thread_id=None,
        available_apis=dict(AVAILABLE_APIS),
        state_policy={'enable_state': True, 'state_scopes': ['conversation', 'actor']},
        state_context={
            'scope_keys': {'conversation': 'conversation:conv-1', 'actor': 'actor:user-1'},
            'binding_identity': 'binding-1',
            'bot_id': 'bot-1',
            'workspace_id': 'ws-1',
            'conversation_id': 'conv-1',
            'thread_id': None,
            'actor_type': 'user',
            'actor_id': 'user-1',
            'subject_type': None,
            'subject_id': None,
        },
        execution_query=query,
        platform_context={'bot_id': 'bot-1', 'delivery': {'reply_target': {}}},
        processor_type='agent',
        processor_id='agent-1',
    )
    return await registry.get(run_id), query


async def test_default_agent_runs_native_runner_and_kb_search_with_plugin_runtime_disabled(
    engine, _no_local_service_connections
):
    app = _App(engine)
    provider = _ScriptedProvider()
    app.model_mgr.models['model-1'] = _Model('model-1', provider)

    # Product wiring: the registry is the real one; plugin runtime is disabled.
    app.runner_registry = RunnerRegistry(app)
    app.pipeline_service = SimpleNamespace(
        _get_default_values_from_schema=PipelineService._get_default_values_from_schema
    )

    # 1) The default Agent is the built-in Runner even with no plugin runtime.
    default_config = await AgentService(app)._get_default_agent_config(EXECUTION_CONTEXT)
    assert default_config['runner']['id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
    runner_config = default_config['runner_config'][BUILTIN_LOCAL_AGENT_RUNNER_ID]
    assert runner_config['model'] == {'primary': '', 'fallbacks': [], 'reasoning': {}}
    runner_config['model'] = {'primary': 'model-1', 'fallbacks': [], 'reasoning': {}}
    runner_config['knowledge-bases'] = ['kb-1']
    runner_config['timeout'] = 0
    runner_config['max-tool-iterations'] = 3
    runner_config['box-enabled'] = False

    # 2) Registry lists the built-in descriptor; legacy LocalAgent ID is an alias.
    listed = await app.runner_registry.list_runners(EXECUTION_CONTEXT)
    assert [runner.id for runner in listed] == [BUILTIN_LOCAL_AGENT_RUNNER_ID]
    descriptor = await app.runner_registry.get(EXECUTION_CONTEXT, BUILTIN_LOCAL_AGENT_RUNNER_ID)
    assert descriptor.source == 'builtin'
    alias = await app.runner_registry.get(EXECUTION_CONTEXT, LEGACY_LOCAL_AGENT_RUNNER_ID)
    assert alias.id == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert descriptor.id == build_builtin_local_agent_descriptor().id

    # 3) Full conversation through RunnerInvoker -> NativeAgentRunner -> NativeHostAPI.
    run_id = f'run-{uuid.uuid4().hex}'
    resources = _resources()
    await _register_session(run_id, resources)
    payload = _payload(run_id, resources, runner_config)

    invoker = RunnerInvoker(app)
    frames = [
        frame
        async for frame in invoker.invoke(descriptor, payload, execution_context=EXECUTION_CONTEXT)
    ]
    types = [frame['type'] for frame in frames]
    assert 'run.started' not in types
    assert 'tool.call.started' in types
    assert 'tool.call.completed' in types
    assert types[-1] == 'run.completed'
    assert len(provider.invoke_calls) == 2
    assert app.tool_mgr.call_calls and app.tool_mgr.call_calls[-1]['name'] == 'kb_search'
    assert app.tool_mgr.call_calls[-1]['source_ref'] == {'source': 'host', 'source_id': None}
    final = next(frame for frame in reversed(frames) if frame['type'] == 'message.completed')
    assert final['data']['message']['content'] == 'final answer'

    # 4) No Plugin Runtime RPC and no local HTTP service (8765/8766) connection.
    assert app.plugin_connector.calls
    assert all(call == 'require_workspace_context' for call in app.plugin_connector.calls)
    assert _no_local_service_connections == []
