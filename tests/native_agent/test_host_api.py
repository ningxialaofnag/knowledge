"""NativeHostAPI tests: same-process Core services, frozen grants, zero RPC.

The tests use a temporary SQLite database and temporary data root. Models,
tools, Box and Artifact services are small fakes; the run session registry and
the real transcript/run/state/event stores are used so authorization and
persistence follow the production paths.
"""

from __future__ import annotations

import base64
import hashlib
import socket
import time
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from langbot_plugin.api.entities.builtin.platform import message as platform_message
from langbot_plugin.api.entities.builtin.provider.message import FunctionCall, Message, MessageChunk, ToolCall
from langbot_plugin.api.entities.builtin.resource.tool import LLMTool
from langbot_plugin.api.entities.builtin.runner.context import RunnerContext
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.agent.native.host_api import (
    HostAPIError,
    HostAPIPermissionDenied,
    HostAPIUnavailableError,
    NativeHostAPI,
    build_host_api,
)
from langbot.pkg.agent.native.runner import NativeAgentRunner
from langbot.pkg.agent.runner import host_services, input_spool
from langbot.pkg.agent.runner.event_log_store import EventLogStore
from langbot.pkg.agent.runner.persistent_state_store import reset_persistent_state_store
from langbot.pkg.agent.runner.run_ledger_store import RunLedgerStore
from langbot.pkg.agent.runner.session_registry import get_session_registry
from langbot.pkg.agent.runner.transcript_store import TranscriptStore
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.entity.persistence.agent_run import AgentRun, AgentRunEvent, AgentRuntime
from langbot.pkg.entity.persistence.base import Base
from langbot.pkg.entity.persistence.event_log import EventLog
from langbot.pkg.entity.persistence.runner_state import RunnerState
from langbot.pkg.entity.persistence.transcript import Transcript


@pytest.fixture(autouse=True)
def _no_local_service_connections(monkeypatch):
    """Fail loudly if any code path opens 8765/8766 or the Product HTTP port."""
    attempts: list[object] = []
    real_connect = socket.socket.connect

    def guarded_connect(self, address):
        attempts.append(address)
        host = address[0] if isinstance(address, tuple) else address
        port = address[1] if isinstance(address, tuple) and len(address) > 1 else None
        if host in {"127.0.0.1", "localhost", "::1"} and port in {8765, 8766}:
            raise AssertionError(f"NativeHostAPI attempted a local HTTP connection: {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    yield attempts


@pytest.fixture
async def engine(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'host-api.db'}")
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

    def _record(self, level: str, message: str) -> None:
        self.records.append((level, str(message)))

    def info(self, message, *args, **kwargs):
        self._record("info", message)

    def warning(self, message, *args, **kwargs):
        self._record("warning", message)

    def error(self, message, *args, **kwargs):
        self._record("error", message)

    def debug(self, message, *args, **kwargs):
        self._record("debug", message)

    def exception(self, message, *args, **kwargs):
        self._record("exception", message)


class _RpcTripwire:
    """Any Plugin Runtime call is a test failure; the native path must not use it."""

    def __init__(self):
        self.calls: list[tuple[str, tuple, dict]] = []
        self.is_enable_plugin = False

    def _fail(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            raise AssertionError(f"Unexpected Plugin Runtime call: {name}")

        return call

    def __getattr__(self, name):
        if name.startswith("__"):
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


class _ArtifactService:
    def __init__(self):
        self.created_outputs: list[dict] = []
        self.created_inputs: list[dict] = []
        self.committed: list[tuple[str, list[str]]] = []
        self.expired = 0

    async def create_run_output(self, context, filename, content, mime_type):
        self.created_outputs.append(
            {
                "filename": filename,
                "content": content,
                "mime_type": mime_type,
                "workspace": context.workspace_uuid,
                "run_id": context.trigger_principal.run_id if context.trigger_principal else None,
            }
        )
        return self._metadata(filename, content, mime_type, f"artifact-{len(self.created_outputs)}")

    @staticmethod
    def _metadata(filename, content, mime_type, artifact_id):
        return {
            "id": artifact_id,
            "name": filename,
            "mime_type": mime_type,
            "size": len(content),
            "digest": hashlib.sha256(content).hexdigest(),
            "created_at": int(time.time()),
        }

    async def get_run_output_metadata(self, context, artifact_id):
        return {"id": artifact_id}

    async def read_run_output(self, context, artifact_id, *, max_bytes=None):
        return {
            "content": self._last_content,
            "metadata": self._last_metadata,
        }

    async def commit_run_outputs(self, context, artifact_ids, *, manager_context=None, publication=None):
        self.committed.append((context.workspace_uuid, list(artifact_ids)))
        return [
            self._metadata("out.txt", self._last_content, "text/plain", artifact_id)
            for artifact_id in artifact_ids
        ]

    async def expire_run_outputs(self, context):
        self.expired += 1

    async def create_run_input(self, context, name, payload, mime_type):
        self.created_inputs.append({"name": name, "payload": payload, "mime_type": mime_type})
        return self._metadata(name, payload, mime_type, f"input-{len(self.created_inputs)}")

    async def authorize_output_delivery(self, context):
        return None


class _Requester:
    def __init__(self):
        self.count_calls: list[dict] = []

    async def count_tokens(self, *, model, messages, funcs, extra_args):
        self.count_calls.append(
            {
                "model": model,
                "messages": list(messages),
                "funcs": list(funcs),
                "extra_args": dict(extra_args or {}),
            }
        )
        # Deterministic character-based count; the fake provider never tokenizes.
        return sum(len(str(message.content or "")) for message in messages) + len(funcs) * 7


class _Provider:
    def __init__(self, *, reply="ok", chunks=None, usage=None, fail=False):
        self.reply = reply
        self.chunks = list(chunks or [])
        self.usage = usage
        self.fail = fail
        self.requester = _Requester()
        self.invoke_calls: list[dict] = []
        self.stream_calls: list[dict] = []

    async def invoke_llm(self, *, query, model, messages, funcs, extra_args, remove_think, execution_context):
        self.invoke_calls.append(
            {
                "model": model,
                "messages": list(messages),
                "funcs": list(funcs),
                "extra_args": dict(extra_args or {}),
                "remove_think": remove_think,
                "execution_context": execution_context,
                "reasoning_override": getattr(model, "reasoning_config_override", None),
            }
        )
        if self.fail:
            raise RuntimeError("model failed")
        if self.usage is not None and query is not None:
            query.variables["_llm_usage"] = dict(self.usage)
        return Message(role="assistant", content=self.reply)

    async def invoke_llm_stream(self, *, query, model, messages, funcs, extra_args, remove_think, execution_context):
        self.stream_calls.append(
            {
                "messages": list(messages),
                "funcs": list(funcs),
                "extra_args": dict(extra_args or {}),
                "remove_think": remove_think,
                "reasoning_override": getattr(model, "reasoning_config_override", None),
            }
        )
        for chunk in self.chunks:
            yield chunk
        if self.usage is not None and query is not None:
            query.variables["_llm_usage"] = dict(self.usage)


class _Model:
    def __init__(self, model_id, provider, *, workspace="ws-1", abilities=None, extra_args=None):
        self.model_entity = SimpleNamespace(
            uuid=model_id,
            name=model_id,
            workspace_uuid=workspace,
            abilities=list(abilities or ["func_call", "reasoning"]),
            extra_args=dict(extra_args or {}),
        )
        self.provider = provider
        self.reasoning_config_override = None


class _ScriptedProvider(_Provider):
    """First call asks for kb_search, second call answers with the tool result."""

    async def invoke_llm(self, *, query, model, messages, funcs, extra_args, remove_think, execution_context):
        self.invoke_calls.append({"messages": list(messages), "funcs": list(funcs)})
        if len(self.invoke_calls) == 1:
            return Message(
                role="assistant",
                content="",
                tool_calls=[
                    ToolCall(
                        id="call-1",
                        type="function",
                        function=FunctionCall(name="kb_search", arguments='{"query": "x"}'),
                    )
                ],
            )
        return Message(role="assistant", content="final answer")


class _ModelMgr:
    def __init__(self):
        self.models: dict[str, _Model] = {}

    async def get_model_by_uuid(self, context, model_uuid):
        model = self.models.get(model_uuid)
        if model is None:
            raise ValueError(f"model {model_uuid} not found")
        return model


class _ToolManager:
    def __init__(self):
        self.detail_calls: list[dict] = []
        self.call_calls: list[dict] = []

    async def get_tool_detail(self, context, name, source_ref=None):
        self.detail_calls.append({"context": context, "name": name, "source_ref": source_ref})
        if name in {"kb_search", "doc_read", "doc_write", "doc_check", "std_check"}:
            return {
                "name": name,
                "description": f"{name} description",
                "human_desc": f"{name} description",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            }
        return None

    async def execute_func_call(self, *, name, parameters, query, source_ref=None):
        self.call_calls.append(
            {"name": name, "parameters": parameters, "query": query, "source_ref": source_ref}
        )
        if name == "kb_search":
            return {"results": [{"title": "hit", "content": "hello"}]}
        if name == "doc_write":
            return {"ok": True}
        if name == "doc_read":
            raise ValueError("bad document id")
        raise RuntimeError(f"unknown tool {name}")


class _RagEntry:
    def __init__(self, text):
        self.text = text

    def model_dump(self, mode="json"):
        return {"content": self.text, "score": 0.9}


class _KnowledgeBase:
    def __init__(self):
        self.retrieve_calls: list[dict] = []

    def get_name(self):
        return "KB One"

    def get_knowledge_engine_plugin_id(self):
        return "kb-engine"

    async def retrieve(self, execution_context, query_text, settings=None):
        self.retrieve_calls.append({"query_text": query_text, "settings": settings})
        return [_RagEntry("chunk from KB")]


class _RagMgr:
    def __init__(self):
        self.kb = _KnowledgeBase()

    async def get_knowledge_base_by_uuid(self, execution_context, kb_id):
        return self.kb if kb_id == "kb-1" else None


class _FakeBoxClient:
    def __init__(self, sessions):
        self.sessions = sessions

    async def get_sessions(self, action_context=None):
        return list(self.sessions)


class _FakeBoxService:
    def __init__(self, ap):
        self.ap = ap
        self.enabled = True
        self.managed_admission_required = False
        self._ATTACHMENT_MAX_FILES = 10
        self._ATTACHMENT_MAX_TOTAL_BYTES = 10 * 1024 * 1024
        self._action_context = lambda context: context
        self.client = _FakeBoxClient(
            [
                {
                    "session_id": "box-1",
                    "status": "idle",
                    "session_generation": "gen-1",
                    "backend_name": "local",
                    "durable_workspace": None,
                }
            ]
        )
        self.created_specs: list[dict] = []
        self.exported_paths: list[tuple[str, ...]] = []
        self.materialize_calls: list[str] = []

    async def get_status(self, context):
        return {"available": True, "capacity": {"limit": 2, "used": 1, "remaining": 1}, "connector_error": None}

    async def custom_session_scope(self, context):
        return False

    async def resolve_workspace_selection(self, context):
        return {"backend": None, "e2b": None, "limits": {}}

    async def require_workspace_sandbox(self, context):
        return context

    async def create_session(
        self,
        context,
        spec,
        *,
        selected_backend=None,
        selected_e2b_config=None,
        selected_limits=None,
        query=None,
    ):
        self.created_specs.append({"spec": spec, "backend": selected_backend})
        return {
            "session_id": spec["session_id"],
            "status": "idle",
            "session_generation": "gen-1",
            "backend_name": "local",
        }

    async def materialize_inbound_attachments(self, query, resolved=None):
        self.materialize_calls.append(str(getattr(query, "query_uuid", "")))
        return [{"id": "att-1", "name": "a.txt", "type": "File", "size": 4, "path": "/inbox/a.txt"}]

    async def collect_selected_files(self, query, paths):
        self.exported_paths.append(tuple(paths))
        return [
            {
                "name": "out.txt",
                "type": "File",
                "size": 5,
                "content": b"hello",
                "mime_type": "text/plain",
                "digest": "digest-out",
            }
        ]

    async def clear_selected_files(self, query, items):
        return None


class _App:
    def __init__(self, db_engine):
        self.logger = _Logger()
        self.plugin_connector = _RpcTripwire()
        self.persistence_mgr = _PersistenceMgr(db_engine)
        self.artifact_service = _ArtifactService()
        self.model_mgr = _ModelMgr()
        self.tool_mgr = _ToolManager()
        self.rag_mgr = _RagMgr()
        self.box_service = None


EXECUTION_CONTEXT = ExecutionContext(
    instance_uuid="instance-1",
    workspace_uuid="ws-1",
    placement_generation=1,
    bot_uuid="bot-1",
)


def _resources(*, model_operations=None, tools=None, kbs=None):
    return {
        "models": [
            {
                "model_id": "model-1",
                "model_type": "llm",
                "operations": list(model_operations or ["invoke", "stream", "count_tokens"]),
            },
            {"model_id": "model-2", "model_type": "llm", "operations": ["invoke"]},
        ],
        "tools": tools
        if tools is not None
        else [
            {
                "tool_name": "kb_search",
                "tool_type": "host",
                "operations": ["detail", "call"],
                "description": "search",
                "parameters": {"type": "object", "properties": {}},
                "source": "host",
                "source_id": None,
            },
            {
                "tool_name": "doc_read",
                "tool_type": "host",
                "operations": ["detail"],
                "description": "read",
                "parameters": None,
                "source": "host",
                "source_id": None,
            },
        ],
        "knowledge_bases": kbs
        if kbs is not None
        else [{"kb_id": "kb-1", "kb_name": "KB One", "kb_type": "local", "operations": ["list", "retrieve"]}],
        "skills": [],
        "storage": {"plugin_storage": False, "workspace_storage": False},
        "platform_capabilities": {},
        "workspace_operations": [],
    }


AVAILABLE_APIS = {
    "box": True,
    "run_outputs": True,
    "input_attachments": True,
    "input_attachment_chunks": True,
    "prompt_get": True,
    "history_page": True,
    "history_search": True,
    "event_get": True,
    "event_page": True,
    "state": True,
    "steering_pull": True,
    "steering_ack": True,
    "run_get": True,
    "run_list": True,
    "run_events_page": True,
    "interactions": False,
}


def _payload(run_id, resources, *, conversation_id="conv-1", available_apis=None, config=None):
    return {
        "run_id": run_id,
        "trigger": {"type": "message.received", "source": "api"},
        "conversation": {
            "conversation_id": conversation_id,
            "bot_id": "bot-1",
            "workspace_id": "ws-1",
            "launcher_type": "person",
            "launcher_id": "user-1",
            "sender_id": "user-1",
        },
        "event": {
            "event_id": f"evt-{run_id}",
            "event_type": "message.received",
            "source": "api",
            "data": {},
        },
        "actor": {"actor_type": "user", "actor_id": "user-1", "actor_name": "Tester"},
        "subject": None,
        "input": {"text": "hello", "contents": [], "attachments": []},
        "delivery": {"surface": "api", "automatic_reply": False, "supports_streaming": True},
        "resources": resources,
        "context": {
            "conversation_id": conversation_id,
            "available_apis": dict(available_apis or AVAILABLE_APIS),
        },
        "state": {},
        "runtime": {
            "langbot_version": "test",
            "trace_id": None,
            "deadline_at": None,
            "metadata": {"workspace_id": "ws-1", "bot_id": "bot-1", "streaming_supported": True},
        },
        "config": dict(config or {}),
        "adapter": {"extra": {}},
        "metadata": {},
        "variables": {},
    }


async def _register_session(
    run_id,
    resources,
    *,
    conversation_id="conv-1",
    available_apis=None,
    prompt_extensions=None,
    platform_context=None,
):
    registry = get_session_registry()
    query = host_services.build_run_query(EXECUTION_CONTEXT)
    from langbot_plugin.api.entities.builtin.provider import session as provider_session

    query.session = provider_session.Session(
        launcher_type=provider_session.LauncherTypes.PERSON,
        launcher_id="user-1",
        sender_id="user-1",
        bot_uuid="bot-1",
    )
    query.sender_id = "user-1"
    await registry.register(
        run_id=run_id,
        runner_id="builtin:knowledgehub/LocalAgent/default",
        query_id=None,
        plugin_identity="knowledgehub/LocalAgent",
        resources=resources,
        conversation_id=conversation_id,
        bot_id="bot-1",
        workspace_id="ws-1",
        thread_id=None,
        available_apis=dict(available_apis or AVAILABLE_APIS),
        state_policy={"enable_state": True, "state_scopes": ["conversation", "actor"]},
        state_context={
            "scope_keys": {
                "conversation": f"conversation:{conversation_id}",
                "actor": "actor:user-1",
            },
            "binding_identity": "binding-1",
            "bot_id": "bot-1",
            "workspace_id": "ws-1",
            "conversation_id": conversation_id,
            "thread_id": None,
            "actor_type": "user",
            "actor_id": "user-1",
            "subject_type": None,
            "subject_id": None,
        },
        execution_query=query,
        platform_context=platform_context or {"bot_id": "bot-1", "delivery": {"reply_target": {}}},
        processor_type="agent",
        processor_id="agent-1",
        prompt_extensions=prompt_extensions,
    )
    return await registry.get(run_id), query


def _api(app, run_id, resources, *, config=None, available_apis=None):
    ctx = RunnerContext.model_validate(
        _payload(run_id, resources, config=config, available_apis=available_apis)
    )
    return ctx, NativeHostAPI(app, ctx, execution_context=EXECUTION_CONTEXT)


def _unused_run_id():
    return f"run-{uuid.uuid4().hex}"


# ----------------------------------------------------------------------
# Resources / zero RPC
# ----------------------------------------------------------------------
async def test_resources_are_frozen_and_no_plugin_runtime_is_used(engine, _no_local_service_connections):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    ctx, api = _api(app, run_id, resources)

    models = api.get_allowed_models()
    assert [model.model_id for model in models] == ["model-1", "model-2"]
    assert [tool.tool_name for tool in api.get_allowed_tools()] == ["kb_search", "doc_read"]
    assert [kb.kb_id for kb in api.get_allowed_knowledge_bases()] == ["kb-1"]
    assert [item["name"] for item in await api.list_tools()] == ["kb_search"]
    assert [item["uuid"] for item in await api.list_knowledge_bases()] == ["kb-1"]

    # Callers receive copies; mutating them cannot widen the frozen grant.
    models[0].model_id = "tampered"
    ctx.resources.models[0].model_id = "tampered"
    assert api.get_allowed_models()[0].model_id == "model-1"

    assert app.plugin_connector.calls == []
    assert _no_local_service_connections == []


# ----------------------------------------------------------------------
# Models
# ----------------------------------------------------------------------
async def test_model_invoke_usage_stream_and_token_counting(engine, _no_local_service_connections):
    app = _App(engine)
    usage = {"prompt_tokens": 6, "completion_tokens": 4, "total_tokens": 10}
    provider = _Provider(reply="model answer", usage=usage)
    app.model_mgr.models["model-1"] = _Model("model-1", provider)
    app.model_mgr.models["model-2"] = _Model("model-2", _Provider(reply="fallback"))

    run_id = _unused_run_id()
    resources = _resources()
    # Only model-1 is authorized; model-2 stays in the grant list for fallback ordering.
    resources["models"] = [
        {"model_id": "model-1", "operations": ["invoke", "stream", "count_tokens"]},
        {"model_id": "model-2", "operations": ["invoke"]},
    ]
    _, api = _api(app, run_id, resources)

    message = await api.invoke_llm("model-1", [Message(role="user", content="hi")], remove_think=True)
    assert isinstance(message, Message)
    assert message.content == "model answer"
    call = provider.invoke_calls[-1]
    assert call["reasoning_override"] is None
    assert call["remove_think"] is True
    assert call["funcs"] == []  # no tools were passed

    result = await api.invoke_llm_with_usage(
        "model-1",
        [Message(role="user", content="hi again")],
        reasoning_level="high",
    )
    assert result["message"].content == "model answer"
    assert result["usage"] == usage
    assert provider.invoke_calls[-1]["reasoning_override"] == {"level": "high"}

    with pytest.raises(HostAPIPermissionDenied):
        await api.invoke_llm("model-missing", [Message(role="user", content="no")])

    chunks = [
        MessageChunk(role="assistant", content="streamed ", is_final=False),
        MessageChunk(role="assistant", content="answer", is_final=True),
    ]
    provider.chunks = chunks
    events = [event async for event in api.invoke_llm_stream_events("model-1", [Message(role="user", content="go")])]
    assert [event["chunk"]["content"] for event in events if "chunk" in event] == ["streamed ", "answer"]
    assert events[-1]["usage"] == usage
    streamed = [chunk async for chunk in api.invoke_llm_stream("model-1", [Message(role="user", content="go")])]
    assert [chunk.content for chunk in streamed] == ["streamed ", "answer"]

    async def _placeholder_tool(**kwargs):
        return kwargs

    count = await api.count_tokens(
        "model-1",
        [Message(role="user", content="abcd")],
        funcs=[LLMTool(name="t", human_desc="t", description="t", parameters={}, func=_placeholder_tool)],
    )
    assert count == 4 + 7
    suffix_tokens, full_tokens = await api.count_tokens_with_suffix(
        "model-1",
        [Message(role="system", content="12345"), Message(role="user", content="abcd")],
        suffix_start=1,
        max_suffix_tokens=100,
    )
    assert suffix_tokens == 4
    assert full_tokens == 9
    suffix = await api.find_history_suffix(
        "model-1",
        [Message(role="system", content="12345"), Message(role="user", content="abcd")],
        max_tokens=4,
    )
    assert suffix == (1, 4)

    assert app.plugin_connector.calls == []
    assert _no_local_service_connections == []


async def test_model_permission_operation_and_unavailable_provider(engine):
    app = _App(engine)
    app.model_mgr.models["model-1"] = _Model("model-1", _Provider())
    run_id = _unused_run_id()
    resources = _resources(model_operations=["invoke"])
    _, api = _api(app, run_id, resources)

    with pytest.raises(HostAPIPermissionDenied):
        await api.count_tokens("model-1", [Message(role="user", content="x")])

    with pytest.raises(HostAPIPermissionDenied):
        await api.invoke_rerank("rerank-1", "q", ["doc"])

    # A provider without token counting is reported, not silently estimated.
    app.model_mgr.models["model-1"] = _Model("model-1", _Provider())
    app.model_mgr.models["model-1"].provider.requester = SimpleNamespace()
    _, api2 = _api(app, _unused_run_id(), _resources())
    with pytest.raises(HostAPIUnavailableError):
        await api2.count_tokens("model-1", [Message(role="user", content="x")])


# ----------------------------------------------------------------------
# Tools
# ----------------------------------------------------------------------
async def test_tool_detail_and_call_use_frozen_source_and_run_query(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    session, query = await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)

    detail = await api.get_tool_detail("kb_search")
    assert detail["name"] == "kb_search"
    assert app.tool_mgr.detail_calls[-1]["source_ref"] == {"source": "host", "source_id": None}

    result = await api.call_tool("kb_search", {"query": "网络安全"})
    assert result == {"results": [{"title": "hit", "content": "hello"}]}
    call = app.tool_mgr.call_calls[-1]
    assert call["name"] == "kb_search"
    assert call["parameters"] == {"query": "网络安全"}
    assert call["source_ref"] == {"source": "host", "source_id": None}
    assert call["query"] is query
    assert getattr(call["query"], "_agent_run_session", None) is session

    with pytest.raises(HostAPIPermissionDenied):
        await api.call_tool("doc_read", {"id": "1"})  # granted detail only
    with pytest.raises(HostAPIPermissionDenied):
        await api.call_tool("unknown_tool", {})

    # The tool loader failure keeps the plugin action's error shape.
    resources2 = _resources(
        tools=[
            {
                "tool_name": "doc_read",
                "tool_type": "host",
                "operations": ["detail", "call"],
                "description": "read",
                "parameters": None,
                "source": "host",
                "source_id": None,
            }
        ]
    )
    run_id2 = _unused_run_id()
    await _register_session(run_id2, resources2)
    _, api2 = _api(app, run_id2, resources2)
    with pytest.raises(HostAPIError, match="Failed to execute tool doc_read"):
        await api2.call_tool("doc_read", {"id": "1"})

    with pytest.raises(HostAPIPermissionDenied):
        await api2.get_tool_detail("kb_search")
    assert app.plugin_connector.calls == []


# ----------------------------------------------------------------------
# History / prompt
# ----------------------------------------------------------------------
async def test_history_page_search_and_prompt(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    session, query = await _register_session(
        run_id,
        resources,
        prompt_extensions=[{"role": "system", "content": "extension"}],
    )
    store = TranscriptStore(engine)
    await store.append_transcript(
        None, "evt-1", "conv-1", "user", bot_id="bot-1", workspace_id="ws-1", content="first question"
    )
    await store.append_transcript(
        None, "evt-2", "conv-1", "assistant", bot_id="bot-1", workspace_id="ws-1", content="first answer"
    )
    query.prompt = SimpleNamespace(messages=[Message(role="system", content="base prompt")])
    _, api = _api(app, run_id, resources)

    page = await api.history_page(limit=10)
    assert page["has_more"] is False
    assert [item["content"] for item in page["items"]] == ["first answer", "first question"]
    with pytest.raises(HostAPIPermissionDenied):
        await api.history_page(conversation_id="other-conversation")

    found = await api.history_search("question")
    assert found["total_count"] == 1
    assert found["items"][0]["content"] == "first question"

    prompt = await api.get_prompt()
    assert prompt[0]["role"] == "system"
    assert prompt[0]["content"] == "base prompt"
    assert prompt[1] == {"role": "system", "content": "extension"}

    # A session that does not expose the API rejects it instead of faking history.
    session["authorization"]["available_apis"]["history_page"] = False
    with pytest.raises(HostAPIPermissionDenied):
        await api.history_page(limit=10)
    assert app.plugin_connector.calls == []


# ----------------------------------------------------------------------
# Run ledger / state / steering
# ----------------------------------------------------------------------
async def test_run_get_state_and_steering_claim_ack(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    session, _query = await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)

    ledger = RunLedgerStore(engine)
    await ledger.create_run(
        run_id=run_id,
        event_id=f"evt-{run_id}",
        binding_id="binding-1",
        runner_id="builtin:knowledgehub/LocalAgent/default",
        conversation_id="conv-1",
        bot_id="bot-1",
        workspace_id="ws-1",
        status="created",
    )
    run = await api.run_get()
    assert run["run_id"] == run_id
    assert run["status"] == "created"

    await api.state_set("conversation", "checkpoint.summary", {"summary": "done"})
    assert await api.state_get("conversation", "checkpoint.summary") == {"value": {"summary": "done"}}
    with pytest.raises(HostAPIError, match="not enabled"):
        await api.state_get("runner", "x")

    event_store = EventLogStore(engine)
    await event_store.append_event(
        event_id="evt-steer",
        event_type="message.received",
        source="api",
        bot_id="bot-1",
        workspace_id="ws-1",
        conversation_id="conv-1",
        input_summary="follow up",
        metadata={"steering": {"status": "queued", "source_event_id": "evt-steer"}},
    )
    registry = get_session_registry()
    now = int(time.time())
    await registry.enqueue_steering(
        run_id,
        {
            "event": {
                "event_id": "evt-steer",
                "event_type": "message.received",
                "source": "api",
                "data": {},
            },
            "input": {"text": "follow up", "contents": [], "attachments": []},
            "conversation": {
                "conversation_id": "conv-1",
                "bot_id": "bot-1",
                "workspace_id": "ws-1",
                "thread_id": None,
            },
            "actor": {"actor_type": "user", "actor_id": "user-1"},
            "subject": None,
            "claimed_run_id": run_id,
            "runner_id": "builtin:knowledgehub/LocalAgent/default",
            "claimed_at": now,
        },
    )
    pulled = await api.steering_pull(mode="all", claim=True)
    assert len(pulled["items"]) == 1
    delivery_id = pulled["items"][0]["delivery_id"]
    assert delivery_id
    ack = await api.steering_ack([delivery_id])
    assert ack == {"acknowledged": [delivery_id], "unknown": []}
    assert session["steering_queue"] == []
    assert app.plugin_connector.calls == []


# ----------------------------------------------------------------------
# Box / outputs
# ----------------------------------------------------------------------
async def test_box_status_acquire_bind_import_export_and_outputs(engine):
    app = _App(engine)
    box = _FakeBoxService(app)
    app.box_service = box
    app.artifact_service._last_content = b"hello"
    app.artifact_service._last_metadata = {
        "id": "artifact-1",
        "name": "out.txt",
        "mime_type": "text/plain",
        "size": 5,
        "digest": "digest-out",
    }
    run_id = _unused_run_id()
    resources = _resources()
    _session, query = await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)

    status = await api.get_box_status()
    assert status.available is True
    assert status.remaining == 1

    acquired = await api.acquire_box("user-1")
    assert acquired.id.startswith("runner-")
    assert box.created_specs[-1]["spec"]["session_id"] == acquired.id

    bound = await api.bind_box("box-1")
    assert bound.box_id == "box-1"
    assert bound.outbox == f"/workspace/outbox/{run_id}"

    object.__setattr__(
        query,
        "_input_components",
        {"att-1": platform_message.File(name="a.txt", base64=base64.b64encode(b"data").decode())},
    )
    imported = await api.import_box_attachments()
    assert [item.id for item in imported] == ["att-1"]
    assert imported[0].path == "/inbox/a.txt"

    exported = await api.export_box_files(["/workspace/outbox/run-1/out.txt"])
    assert [item.name for item in exported] == ["out.txt"]
    assert exported[0].warning is None
    assert app.artifact_service.created_outputs[-1]["run_id"] == run_id

    registered = await api.register_run_output(
        "out.txt", b"hello", mime_type="text/plain", upload_id="upload-1"
    )
    assert registered.name == "out.txt"
    assert registered.id
    assert registered.artifact_id == "artifact-2"
    # Retrying the same upload is idempotent.
    retried = await api.register_run_output(
        "out.txt", b"hello", mime_type="text/plain", upload_id="upload-1"
    )
    assert retried.id == registered.id

    contents = await api.read_run_file(registered.id)
    assert contents and contents[0]["type"] == "text"
    committed = await api.commit_run_files([registered.id])
    assert [item.name for item in committed] == ["out.txt"]
    assert app.artifact_service.committed[-1][1] == ["artifact-2"]

    with pytest.raises(ValueError):
        await api.register_run_output("big.bin", b"x" * (10 * 1024 * 1024 + 1), mime_type="text/plain", upload_id="u2")
    assert app.plugin_connector.calls == []


async def test_box_unavailable_is_an_explicit_error(engine):
    app = _App(engine)  # no box_service
    run_id = _unused_run_id()
    resources = _resources()
    await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)
    with pytest.raises(HostAPIUnavailableError):
        await api.get_box_status()


# ----------------------------------------------------------------------
# Input attachments / knowledge
# ----------------------------------------------------------------------
async def test_input_attachment_reads_and_render(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    _session, query = await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)
    object.__setattr__(
        query,
        "_input_components",
        {"att-1": platform_message.File(name="a.txt", base64=base64.b64encode(b"hello").decode())},
    )

    first = await api.read_input_attachment("att-1")
    assert first.ref == "att-1"
    assert first.data == b"hello"
    assert first.name == "a.txt"

    chunk = await api.read_input_attachment_chunk("att-1", offset=1, length=2)
    assert (chunk.offset, chunk.size, chunk.data) == (1, 5, b"el")
    input_spool.release(query)

    rendered = await api.read_input_attachment_content("att-1", mode="text")
    assert rendered and rendered[0]["type"] == "text"
    assert app.artifact_service.created_inputs[-1]["payload"] == b"hello"

    # The capability flag is enforced, never silently ignored.
    session = await get_session_registry().get(run_id)
    session["authorization"]["available_apis"]["input_attachments"] = False
    with pytest.raises(HostAPIPermissionDenied):
        await api.read_input_attachment("att-1")
    assert app.plugin_connector.calls == []


async def test_knowledge_retrieval_uses_granted_kb_and_context(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    await _register_session(run_id, resources)
    _, api = _api(app, run_id, resources)

    results = await api.retrieve_knowledge("kb-1", "网络安全", top_k=3)
    assert results[0]["content"] == "chunk from KB"
    call = app.rag_mgr.kb.retrieve_calls[-1]
    assert call["query_text"] == "网络安全"
    assert call["settings"]["top_k"] == 3
    assert call["settings"]["bot_uuid"] == "bot-1"

    with pytest.raises(HostAPIPermissionDenied):
        await api.retrieve_knowledge("kb-other", "q")


async def test_build_host_api_binds_runner_context_and_run_id(engine):
    app = _App(engine)
    run_id = _unused_run_id()
    resources = _resources()
    ctx = RunnerContext.model_validate(_payload(run_id, resources))
    api = build_host_api(app, ctx)
    assert api.run_id == run_id
    assert api.get_allowed_models()[0].model_id == "model-1"
    assert api.ctx is ctx
    assert app.plugin_connector.calls == []


async def test_native_agent_runner_end_to_end_uses_in_process_host_api(engine):
    app = _App(engine)
    provider = _ScriptedProvider()
    app.model_mgr.models["model-1"] = _Model("model-1", provider)
    run_id = _unused_run_id()
    resources = _resources()
    await _register_session(run_id, resources)
    payload = _payload(
        run_id,
        resources,
        config={
            "model": "model-1",
            "timeout": 0,
            "knowledge-bases": ["kb-1"],
            "max-tool-iterations": 3,
        },
    )
    payload["delivery"]["supports_streaming"] = False

    frames = [frame async for frame in NativeAgentRunner(app).invoke(payload)]

    types = [frame["type"] for frame in frames]
    assert "tool.call.completed" in types
    assert types[-1] == "run.completed"
    assert len(provider.invoke_calls) == 2
    assert app.tool_mgr.call_calls[-1]["name"] == "kb_search"
    assert app.tool_mgr.call_calls[-1]["source_ref"] == {"source": "host", "source_id": None}
    final = next(frame for frame in reversed(frames) if frame["type"] == "message.completed")
    assert final["data"]["message"]["content"] == "final answer"
    assert app.plugin_connector.calls == []
