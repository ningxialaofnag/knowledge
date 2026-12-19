"""Wiring tests: built-in LocalAgent descriptor, registry, invoker and defaults."""

from __future__ import annotations

import copy
import time
from types import SimpleNamespace

import pytest
import yaml
from langbot_plugin.api.entities.builtin.runner.delivery import DeliveryContext
from langbot_plugin.api.entities.builtin.runner.event import ActorContext
from langbot_plugin.api.entities.builtin.runner.input import AgentInput

from langbot.pkg.agent.native.descriptor import (
    BUILTIN_LOCAL_AGENT_RUNNER_ID,
    build_builtin_local_agent_descriptor,
    builtin_runner_descriptors,
)
from langbot.pkg.agent.runner import session_controls
from langbot.pkg.agent.runner.descriptor import RunnerDescriptor, is_builtin, is_local_agent
from langbot.pkg.agent.runner.errors import RunnerExecutionError, RunnerNotFoundError
from langbot.pkg.agent.runner.host_models import AgentBinding, AgentEventEnvelope, ResourcePolicy
from langbot.pkg.agent.runner.id import (
    BUILTIN_RUNNER_ALIASES,
    LEGACY_LOCAL_AGENT_RUNNER_ID,
    canonical_runner_id,
    format_runner_id,
    is_builtin_runner_id,
    is_plugin_runner_id,
    parse_runner_id,
)
from langbot.pkg.agent.runner.invoker import RunnerInvoker
from langbot.pkg.agent.runner.registry import RunnerRegistry
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.api.http.service.agent import AgentService
from langbot.pkg.api.http.service.pipeline import PipelineService
from langbot.pkg.api.http.service.workflow_builder import LOCAL_AGENT, default_agent
from langbot.pkg.plugin.errors import PluginRuntimeNotConnectedError

EXECUTION_CONTEXT = ExecutionContext(
    instance_uuid='instance-1',
    workspace_uuid='workspace-1',
    placement_generation=1,
)


class _Logger:
    def __init__(self):
        self.records = []

    def _record(self, level, message):
        self.records.append((level, str(message)))

    def info(self, message):
        self._record('info', message)

    def warning(self, message):
        self._record('warning', message)

    def error(self, message):
        self._record('error', message)

    def debug(self, message):
        self._record('debug', message)


class _PluginRunnerDescriptorFactory:
    @staticmethod
    def build(runner_id='plugin:acme/Other/default', *, label='Other'):
        parsed = parse_runner_id(runner_id)
        return RunnerDescriptor(
            id=runner_id,
            source='plugin',
            label={'en_US': label},
            plugin_author=parsed.plugin_author,
            plugin_name=parsed.plugin_name,
            runner_name=parsed.runner_name,
            usages=['agent'],
        )


def _manifest(runner_id='plugin:acme/Other/default'):
    return {
        'id': runner_id,
        'name': 'default',
        'label': {'en_US': 'Other'},
        'usages': ['agent'],
    }


class _PluginConnector:
    """Plugin runtime double: every unexpected call is recorded and rejected."""

    def __init__(self, *, enabled=False, runners=None, disconnected=False):
        self.is_enable_plugin = enabled
        self.runners = list(runners or [])
        self.calls = []
        self.disconnected = disconnected

    async def require_workspace_context(self, context):
        self.calls.append('require_workspace_context')
        if self.disconnected:
            raise PluginRuntimeNotConnectedError('Plugin runtime is not connected')
        return EXECUTION_CONTEXT

    async def validate_workspace_context(self, context):
        self.calls.append('validate_workspace_context')
        return EXECUTION_CONTEXT

    async def list_runners(self, bound_plugins=None):
        self.calls.append('list_runners')
        if not self.is_enable_plugin:
            raise AssertionError('list_runners must not be called while plugins are disabled')
        return list(self.runners)

    async def wait_for_runner_plugin(self, plugin_author, plugin_name):
        self.calls.append(f'wait_for_runner_plugin:{plugin_author}/{plugin_name}')
        raise AssertionError('Built-in runners must not wait for plugin runners')

    async def run_runner(self, **kwargs):
        self.calls.append('run_runner')
        context = kwargs['context']
        yield {'type': 'run.completed', 'run_id': context['run_id'], 'sequence': 1, 'data': {}}

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.calls.append(name)
            raise AssertionError(f'Unexpected Plugin Runtime call: {name}')

        return call


def _app(connector):
    return SimpleNamespace(logger=_Logger(), plugin_connector=connector)


def test_builtin_descriptor_is_copied_from_local_agent_manifest_and_strips_plugin_permissions():
    descriptor = build_builtin_local_agent_descriptor()
    manifest_path = (
        'src/langbot/pkg/agent/native/localagent/components/runner/default.yaml'
    )
    with open(manifest_path, 'r', encoding='utf-8') as stream:
        manifest = yaml.safe_load(stream)

    assert descriptor.id == 'builtin:knowledgehub/LocalAgent/default'
    assert descriptor.source == 'builtin'
    assert descriptor.plugin_author == 'knowledgehub'
    assert descriptor.plugin_name == 'LocalAgent'
    assert descriptor.runner_name == 'default'
    assert descriptor.label == manifest['metadata']['label']
    assert descriptor.label['en_US'] and descriptor.label['zh_Hans']
    assert descriptor.config_schema == manifest['spec']['config']
    assert descriptor.supports_streaming() is True
    assert descriptor.supports_tool_calling() is True
    assert descriptor.supports_knowledge_retrieval() is True
    assert descriptor.usages == ['agent']
    assert is_builtin(descriptor) and is_local_agent(descriptor)

    dumped = descriptor.permissions.model_dump()
    assert 'workspace_operations' not in dumped
    assert 'mcp' not in dumped
    assert dumped['models'] == ['count_tokens', 'invoke', 'stream', 'rerank']
    assert dumped['tools'] == ['detail', 'call']
    assert dumped['knowledge_bases'] == ['list', 'retrieve']
    assert dumped['history'] == ['page']
    assert dumped['interactions'] == ['request']
    assert dumped['events'] == []
    assert dumped['storage'] == []

    fresh = build_builtin_local_agent_descriptor()
    fresh.config_schema.clear()
    assert build_builtin_local_agent_descriptor().config_schema
    assert [item.id for item in builtin_runner_descriptors()] == [BUILTIN_LOCAL_AGENT_RUNNER_ID]


def test_runner_id_supports_builtin_and_legacy_alias():
    parts = parse_runner_id('builtin:knowledgehub/LocalAgent/default')
    assert (parts.source, parts.plugin_author, parts.plugin_name, parts.runner_name) == (
        'builtin',
        'knowledgehub',
        'LocalAgent',
        'default',
    )
    assert format_runner_id('builtin', 'knowledgehub', 'LocalAgent', 'default') == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert is_builtin_runner_id(BUILTIN_LOCAL_AGENT_RUNNER_ID)
    assert not is_plugin_runner_id(BUILTIN_LOCAL_AGENT_RUNNER_ID)
    assert is_plugin_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID)
    assert canonical_runner_id(LEGACY_LOCAL_AGENT_RUNNER_ID) == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert BUILTIN_RUNNER_ALIASES == {LEGACY_LOCAL_AGENT_RUNNER_ID: BUILTIN_LOCAL_AGENT_RUNNER_ID}

    for invalid in (
        'builtin:knowledgehub/LocalAgent',
        'builtin:/LocalAgent/default',
        'other:knowledgehub/LocalAgent/default',
        'knowledgehub/LocalAgent/default',
    ):
        with pytest.raises(ValueError):
            parse_runner_id(invalid)
    with pytest.raises(ValueError):
        format_runner_id('other', 'knowledgehub', 'LocalAgent', 'default')


async def test_registry_lists_builtin_when_plugin_runtime_is_disabled():
    connector = _PluginConnector(enabled=False)
    registry = RunnerRegistry(_app(connector))

    runners = await registry.list_runners(EXECUTION_CONTEXT)
    assert [runner.id for runner in runners] == [BUILTIN_LOCAL_AGENT_RUNNER_ID]
    assert runners[0].source == 'builtin'
    assert connector.calls == ['require_workspace_context']

    # An empty bound-plugin allowlist must not hide the product's built-in Runner.
    runners = await registry.list_runners(EXECUTION_CONTEXT, bound_plugins=['acme/Other'])
    assert [runner.id for runner in runners] == [BUILTIN_LOCAL_AGENT_RUNNER_ID]

    # Built-in lookup never resolves a Workspace through the plugin runtime,
    # and the legacy LocalAgent plugin ID is only a migration-compatible alias.
    before = list(connector.calls)
    assert (await registry.get(EXECUTION_CONTEXT, BUILTIN_LOCAL_AGENT_RUNNER_ID)).id == BUILTIN_LOCAL_AGENT_RUNNER_ID
    alias = await registry.get(EXECUTION_CONTEXT, LEGACY_LOCAL_AGENT_RUNNER_ID)
    assert alias.id == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert connector.calls == before

    with pytest.raises(RunnerNotFoundError):
        await registry.get(EXECUTION_CONTEXT, 'builtin:knowledgehub/Missing/default')
    assert connector.calls == before


async def test_registry_keeps_builtin_available_while_plugin_runtime_is_disconnected():
    connector = _PluginConnector(
        enabled=True,
        runners=[
            {
                'plugin_author': 'acme',
                'plugin_name': 'Other',
                'runner_name': 'default',
                'manifest': _manifest('plugin:acme/Other/default'),
            }
        ],
        disconnected=True,
    )
    registry = RunnerRegistry(_app(connector))

    runners = await registry.list_runners(EXECUTION_CONTEXT)
    assert [runner.id for runner in runners] == [BUILTIN_LOCAL_AGENT_RUNNER_ID]
    assert 'list_runners' not in connector.calls
    assert (await registry.get(EXECUTION_CONTEXT, LEGACY_LOCAL_AGENT_RUNNER_ID)).id == BUILTIN_LOCAL_AGENT_RUNNER_ID

    # The failed snapshot was not cached: plugin runners return after reconnect.
    connector.disconnected = False
    runners = await registry.list_runners(EXECUTION_CONTEXT)
    assert [runner.id for runner in runners] == [BUILTIN_LOCAL_AGENT_RUNNER_ID, 'plugin:acme/Other/default']


async def test_registry_merges_builtin_with_plugin_runners_and_hides_legacy_duplicate():
    legacy_manifest = _manifest(LEGACY_LOCAL_AGENT_RUNNER_ID)
    other_manifest = _manifest('plugin:acme/Other/default')
    connector = _PluginConnector(
        enabled=True,
        runners=[
            {
                'plugin_author': 'langbot-team',
                'plugin_name': 'LocalAgent',
                'runner_name': 'default',
                'manifest': legacy_manifest,
            },
            {
                'plugin_author': 'acme',
                'plugin_name': 'Other',
                'runner_name': 'default',
                'manifest': other_manifest,
            },
        ],
    )
    registry = RunnerRegistry(_app(connector))

    runners = await registry.list_runners(EXECUTION_CONTEXT)
    ids = [runner.id for runner in runners]
    assert ids[0] == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert 'plugin:acme/Other/default' in ids
    assert LEGACY_LOCAL_AGENT_RUNNER_ID not in ids
    assert (await registry.get(EXECUTION_CONTEXT, 'plugin:acme/Other/default')).source == 'plugin'
    assert (await registry.get(EXECUTION_CONTEXT, LEGACY_LOCAL_AGENT_RUNNER_ID)).id == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert not any(call.startswith('wait_for_runner_plugin') for call in connector.calls)


def _runner_context():
    now = time.time()
    return {
        'run_id': 'run-1',
        'runtime': {'deadline_at': now + 60},
    }


async def test_invoker_calls_native_agent_runner_without_plugin_runtime(monkeypatch):
    import langbot.pkg.agent.native.host_api as native_host_api
    import langbot.pkg.agent.native.runner as native_runner

    created = []
    built = []

    class _FakeNativeRunner:
        def __init__(self, ap, host_api_factory=None):
            self.ap = ap
            self.host_api_factory = host_api_factory
            self.invoked = []
            created.append(self)

        async def invoke(self, context):
            self.invoked.append(context)
            if self.host_api_factory is not None:
                self.api = self.host_api_factory(self.ap, SimpleNamespace(run_id=context['run_id']))
            yield {'type': 'message.delta', 'run_id': context['run_id'], 'sequence': 1, 'data': {'delta': 'hi'}}
            yield {'type': 'run.completed', 'run_id': context['run_id'], 'sequence': 2, 'data': {}}

    def fake_build_host_api(ap, ctx, *, execution_context=None):
        built.append((ap, ctx, execution_context))
        return SimpleNamespace(marker='native-host-api')

    monkeypatch.setattr(native_runner, 'NativeAgentRunner', _FakeNativeRunner)
    monkeypatch.setattr(native_host_api, 'build_host_api', fake_build_host_api)

    connector = _PluginConnector(enabled=False)
    invoker = RunnerInvoker(_app(connector))
    descriptor = build_builtin_local_agent_descriptor()

    frames = [
        frame
        async for frame in invoker.invoke(descriptor, _runner_context(), execution_context=EXECUTION_CONTEXT)
    ]
    assert [frame['type'] for frame in frames] == ['message.delta', 'run.completed']
    assert len(created) == 1 and created[0].invoked[0]['run_id'] == 'run-1'
    assert built and built[0][2] is EXECUTION_CONTEXT
    assert built[0][1].run_id == 'run-1'
    assert connector.calls == []


async def test_invoker_keeps_plugin_runner_path(monkeypatch):
    import langbot.pkg.agent.native.runner as native_runner

    class _NoNativeRunner:
        def __init__(self, *args, **kwargs):
            raise AssertionError('the plugin Runner path must not construct NativeAgentRunner')

    monkeypatch.setattr(native_runner, 'NativeAgentRunner', _NoNativeRunner)
    connector = _PluginConnector(enabled=True)
    invoker = RunnerInvoker(_app(connector))
    descriptor = _PluginRunnerDescriptorFactory.build()

    frames = [frame async for frame in invoker.invoke(descriptor, _runner_context())]
    assert [frame['type'] for frame in frames] == ['run.completed']
    assert connector.calls == ['run_runner']

    disabled = _PluginConnector(enabled=False)
    with pytest.raises(RunnerExecutionError, match='Plugin system is disabled'):
        async for _ in RunnerInvoker(_app(disabled)).invoke(descriptor, _runner_context()):
            pass


class _StaticRegistry:
    def __init__(self, runners):
        self.runners = list(runners)

    async def list_runners(self, context, bound_plugins=None, use_cache=True, usage='agent'):
        return list(self.runners)

    async def get(self, context, runner_id, bound_plugins=None):
        for runner in self.runners:
            if runner.id == runner_id:
                return runner
        if runner_id == LEGACY_LOCAL_AGENT_RUNNER_ID:
            return next(
                (runner for runner in self.runners if runner.id == BUILTIN_LOCAL_AGENT_RUNNER_ID),
                None,
            )
        raise RunnerNotFoundError(runner_id)


def _pipeline_service_stub(app):
    return SimpleNamespace(
        _get_default_values_from_schema=PipelineService._get_default_values_from_schema,
        ap=app,
    )


async def test_agent_default_config_prefers_and_falls_back_to_builtin_runner():
    builtin = build_builtin_local_agent_descriptor()
    plugin = _PluginRunnerDescriptorFactory.build()
    for runners in ([], [plugin], [plugin, builtin]):
        app = SimpleNamespace(
            logger=_Logger(),
            runner_registry=_StaticRegistry(runners),
            pipeline_service=_pipeline_service_stub(None),
        )
        config = await AgentService(app)._get_default_agent_config(EXECUTION_CONTEXT)
        assert config['runner']['id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
        assert BUILTIN_LOCAL_AGENT_RUNNER_ID in config['runner_config']
        assert config['runner_config'][BUILTIN_LOCAL_AGENT_RUNNER_ID]['model'] == {
            'primary': '',
            'fallbacks': [],
            'reasoning': {},
        }


async def test_pipeline_defaults_and_workflow_agent_use_builtin_runner():
    builtin = build_builtin_local_agent_descriptor()
    plugin = _PluginRunnerDescriptorFactory.build()

    class _ModelService:
        async def apply_default_model(self, context, schema, values):
            return values

    app = SimpleNamespace(
        logger=_Logger(),
        runner_registry=_StaticRegistry([plugin, builtin]),
        llm_model_service=_ModelService(),
        pipeline_service=None,
    )
    service = PipelineService(app)
    config = await service.get_default_pipeline_config(EXECUTION_CONTEXT)
    assert config['ai']['runner']['id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert set(config['ai']['runner_config']) == {BUILTIN_LOCAL_AGENT_RUNNER_ID}

    app.pipeline_service = _pipeline_service_stub(app)
    draft_agent = await default_agent(app, EXECUTION_CONTEXT)
    assert LOCAL_AGENT == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert draft_agent['runner']['id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
    assert set(draft_agent['runner_config']) == {BUILTIN_LOCAL_AGENT_RUNNER_ID}
    assert draft_agent['runner_config'][BUILTIN_LOCAL_AGENT_RUNNER_ID]['remove-think'] is True


class _ConfigureService(PipelineService):
    def __init__(self, app, pipeline):
        super().__init__(app)
        self.pipeline = pipeline
        self.updated = None

    async def get_pipeline(self, context, pipeline_uuid, include_secret=False):
        return copy.deepcopy(self.pipeline)

    async def update_pipeline(self, context, pipeline_uuid, pipeline_data):
        self.updated = copy.deepcopy(pipeline_data)


async def test_configure_local_agent_writes_builtin_id_and_carries_legacy_settings():
    class _ModelMgr:
        async def get_model_by_uuid(self, context, model_uuid):
            return SimpleNamespace(uuid=model_uuid)

    class _KnowledgeService:
        async def get_knowledge_base(self, context, kb_uuid):
            return SimpleNamespace(uuid=kb_uuid)

    builtin = build_builtin_local_agent_descriptor()
    app = SimpleNamespace(
        logger=_Logger(),
        runner_registry=_StaticRegistry([builtin]),
        model_mgr=_ModelMgr(),
        knowledge_service=_KnowledgeService(),
    )
    pipeline = {
        'uuid': 'pipeline-1',
        'config': {
            'ai': {
                'runner': {'id': LEGACY_LOCAL_AGENT_RUNNER_ID, 'expire-time': 60},
                'runner_config': {
                    LEGACY_LOCAL_AGENT_RUNNER_ID: {
                        'model': {'primary': 'old-model', 'fallbacks': ['fallback-model'], 'reasoning': {'a': 1}},
                        'prompt': [{'role': 'system', 'content': 'old'}],
                        'knowledge-bases': ['old-kb'],
                        'remove-think': True,
                        'box-enabled': False,
                    }
                },
            }
        },
        'extensions_preferences': {'enable_all_plugins': True},
    }
    service = _ConfigureService(app, pipeline)
    await service.configure_local_agent(
        EXECUTION_CONTEXT,
        'pipeline-1',
        'model-new',
        'new system prompt',
        ['kb-new'],
    )
    ai = service.updated['config']['ai']
    assert ai['runner']['id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
    local = ai['runner_config'][BUILTIN_LOCAL_AGENT_RUNNER_ID]
    assert local['model'] == {
        'primary': 'model-new',
        'fallbacks': ['fallback-model'],
        'reasoning': {'a': 1},
    }
    assert local['prompt'] == [{'role': 'system', 'content': 'new system prompt'}]
    assert local['knowledge-bases'] == ['kb-new']
    assert local['remove-think'] is True
    assert local['box-enabled'] is False


class _PluginLookup(Exception):
    """Raised when code reaches into the Plugin Runtime for an installation."""


class _UntouchableConnector:
    def __getattr__(self, name):
        raise _PluginLookup(name)


async def test_builtin_runner_ignores_legacy_workspace_operations_without_plugin_lookup():
    from langbot.pkg.agent.runner.resource_builder import AgentResourceBuilder

    descriptor = build_builtin_local_agent_descriptor()
    binding = AgentBinding(
        binding_id='binding-legacy',
        runner_id=descriptor.id,
        resource_policy=ResourcePolicy(allowed_workspace_operations=['bot.list', 'schedule.create']),
    )
    app = SimpleNamespace(
        logger=_Logger(),
        plugin_connector=_UntouchableConnector(),
        tool_mgr=None,
        skill_mgr=None,
    )
    builder = AgentResourceBuilder(app)
    event = SimpleNamespace(event_id='event-1')

    resources = await builder.build_resources_from_binding(EXECUTION_CONTEXT, event, binding, descriptor)
    assert resources.get('workspace_operations') == []

    # The same legacy binding on a plugin Runner still resolves its installation
    # through the Plugin Runtime: the isolation is keyed on descriptor.source.
    plugin = _PluginRunnerDescriptorFactory.build()
    plugin_binding = AgentBinding(
        binding_id='binding-plugin',
        runner_id=plugin.id,
        resource_policy=ResourcePolicy(allowed_workspace_operations=['bot.list']),
    )
    with pytest.raises(_PluginLookup, match='_setting_for_plugin'):
        await builder.build_resources_from_binding(EXECUTION_CONTEXT, event, plugin_binding, plugin)


def _session_controls_descriptor(source):
    controls = {'commands': {'new': 'Start a new session'}, 'owners_config': 'owners'}
    descriptor = (
        build_builtin_local_agent_descriptor()
        if source == 'builtin'
        else _PluginRunnerDescriptorFactory.build()
    )
    descriptor = descriptor.model_copy(deep=True)
    descriptor.raw_manifest = {**descriptor.raw_manifest, 'metadata': {'session_controls': controls}}
    return descriptor


def test_session_controls_declaration_explicitly_rejects_builtin_runner():
    config = {'owners': {'bot-1': 'user-1'}}
    builtin = _session_controls_descriptor('builtin')
    assert session_controls.declaration(builtin, config) is None

    plugin = _session_controls_descriptor('plugin')
    assert session_controls.declaration(plugin, config) == {
        'commands': {'new': 'Start a new session'},
        'owners_config': 'owners',
    }


class _SessionContextBuilder:
    async def build_context_from_event(self, *, execution_context, event, binding, descriptor, resources):
        return {'run_id': 'run-session', 'state': {'conversation': {}}, 'context': {}, 'runtime': {}}


class _RecordingInvoker:
    def __init__(self):
        self.calls = []

    async def invoke(self, descriptor, payload, *, execution_context=None):
        self.calls.append((descriptor, payload, execution_context))
        if False:
            yield {}


async def test_session_operation_passes_execution_context_to_invoker():
    descriptor = _session_controls_descriptor('plugin')
    binding = AgentBinding(
        binding_id='binding-session',
        runner_id=descriptor.id,
        runner_config={'owners': {'bot-1': 'user-1'}},
    )
    event = AgentEventEnvelope(
        event_id='event-session',
        event_type='message.received',
        source='platform',
        bot_id='bot-1',
        workspace_id=EXECUTION_CONTEXT.workspace_uuid,
        conversation_id='person_user-1',
        actor=ActorContext(actor_type='user', actor_id='user-1'),
        input=AgentInput(),
        delivery=DeliveryContext(surface='platform'),
    )
    invoker = _RecordingInvoker()
    orchestrator = SimpleNamespace(
        session_admission=session_controls.SessionAdmission(),
        context_builder=_SessionContextBuilder(),
        invoker=invoker,
    )
    with pytest.raises(ValueError, match='Runner session operation failed'):
        await session_controls.session_operation(
            orchestrator,
            EXECUTION_CONTEXT,
            event,
            binding,
            descriptor,
            'describe',
        )
    assert len(invoker.calls) == 1
    used_descriptor, payload, execution_context = invoker.calls[0]
    assert used_descriptor is descriptor
    assert payload['session_control']['operation'] == 'describe'
    assert execution_context is EXECUTION_CONTEXT
