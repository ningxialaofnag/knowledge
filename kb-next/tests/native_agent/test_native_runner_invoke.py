"""NativeAgentRunner.invoke: RunnerInvoker-facing protocol frames with a fake host API."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest
from langbot_plugin.api.entities.builtin.provider.message import MessageChunk
from langbot_plugin.api.entities.builtin.runner.box import BoxBinding, BoxFile, BoxSession, BoxStatus
from langbot_plugin.api.entities.builtin.runner.resources import (
    AgentResources,
    ModelResource,
    ToolResource,
)

from langbot.pkg.agent.native import NativeAgentRunner
from langbot.pkg.agent.native.runner import CANCELLED_CODE, TIMEOUT_CODE

from .test_runner import FakeRunnerAPIProxy, make_context


def payload_of(ctx):
    """Serialize a RunnerContext exactly like the Host payload builder does."""
    return ctx.model_dump(mode="json")


@pytest.mark.asyncio
async def test_invoke_yields_protocol_dict_frames_from_payload():
    api = FakeRunnerAPIProxy(models=[ModelResource(model_id="model-1")])

    async def stream(*args, **kwargs):
        yield MessageChunk(role="assistant", content="hello", is_final=False)
        yield MessageChunk(role="assistant", content=" world", is_final=True)

    api.invoke_llm_stream = stream
    ctx = make_context(
        config={"model": {"primary": "model-1", "fallbacks": []}},
        resources=AgentResources(models=[ModelResource(model_id="model-1")]),
    )
    runner = NativeAgentRunner(ap=object(), host_api_factory=lambda ap, ctx: api)

    frames = [frame async for frame in runner.invoke(payload_of(ctx))]

    assert all(isinstance(frame, dict) for frame in frames)
    assert all(frame["run_id"] == ctx.run_id for frame in frames)
    types = [frame["type"] for frame in frames]
    assert "message.delta" in types
    assert types[-2:] == ["message.completed", "run.completed"]
    assert [frame["sequence"] for frame in frames] == list(range(1, len(frames) + 1))
    assert frames[-2]["data"]["message"]["content"] == "hello world"
    assert frames[-1]["data"]["finish_reason"] == "stop"
    assert "run.started" not in types  # LocalAgent 0.2.22 emits no run.started frame


@pytest.mark.asyncio
async def test_invoke_emits_tool_call_frames_from_loop_events():
    api = FakeRunnerAPIProxy(
        models=[ModelResource(model_id="model-1")],
        tools=[ToolResource(tool_name="kb_search")],
    )
    calls = 0

    async def invoke_llm_with_usage(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-search",
                            "type": "function",
                            "function": {"name": "kb_search", "arguments": '{"query": "等级保护"}'},
                        }
                    ],
                },
                "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            }
        return {
            "message": {"role": "assistant", "content": "答案"},
            "usage": {"prompt_tokens": 6, "completion_tokens": 3, "total_tokens": 9},
        }

    api.invoke_llm_with_usage = invoke_llm_with_usage
    api.call_tool = AsyncMock(return_value={"hits": [{"id": "doc-1"}]})
    ctx = make_context(
        config={"model": {"primary": "model-1", "fallbacks": []}},
        resources=AgentResources(
            models=[ModelResource(model_id="model-1")],
            tools=[ToolResource(tool_name="kb_search")],
        ),
        delivery_supports_streaming=False,
    )
    runner = NativeAgentRunner(host_api_factory=lambda ap, ctx: api)

    frames = [frame async for frame in runner.invoke(payload_of(ctx))]
    types = [frame["type"] for frame in frames]

    started_index = types.index("tool.call.started")
    completed_index = types.index("tool.call.completed")
    assert started_index < completed_index
    assert frames[started_index]["data"] == {
        "tool_call_id": "call-search",
        "tool_name": "kb_search",
        "parameters": {"query": "等级保护"},
    }
    assert frames[completed_index]["data"]["tool_name"] == "kb_search"
    assert frames[completed_index]["data"]["result"] == {"hits": [{"id": "doc-1"}]}
    assert frames[completed_index]["data"]["error"] is None
    assert types[-2:] == ["message.completed", "run.completed"]
    api.call_tool.assert_awaited_once_with(tool_name="kb_search", parameters={"query": "等级保护"})
    assert frames[-2]["data"]["message"]["content"] == "答案"
    assert frames[-1]["usage"]["total_tokens"] == 16


@pytest.mark.asyncio
async def test_invoke_backfills_box_file_ids_on_message_completed():
    api = FakeRunnerAPIProxy(
        models=[ModelResource(model_id="model-1")],
        tools=[ToolResource(tool_name="exec")],
    )
    api.get_box_status = AsyncMock(return_value=BoxStatus(enabled=True, available=True))
    api.acquire_box = AsyncMock(return_value=BoxSession(id="box-1", status="ready"))
    api.bind_box = AsyncMock(return_value=BoxBinding(box_id="box-1", outbox="/out/run-1"))
    api.export_box_files = AsyncMock(return_value=[BoxFile(id="file-1", name="a.txt", type="File", size=1)])
    api.import_box_attachments = AsyncMock(return_value=[])
    api.reply_files = AsyncMock()
    turns = 0

    async def invoke_llm_with_usage(*args, **kwargs):
        nonlocal turns
        turns += 1
        if turns == 1:
            return {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-export",
                            "type": "function",
                            "function": {
                                "name": "export_box_files",
                                "arguments": '{"paths": ["/out/run-1/a.txt"]}',
                            },
                        }
                    ],
                }
            }
        return {"message": {"role": "assistant", "content": "已导出"}}

    api.invoke_llm_with_usage = invoke_llm_with_usage
    api.call_tool = AsyncMock(return_value={"output": "ok"})
    ctx = make_context(
        config={
            "model": {"primary": "model-1", "fallbacks": []},
            "box-enabled": True,
            "box-session-id-template": "{run_id}",
        },
        resources=AgentResources(
            models=[ModelResource(model_id="model-1")],
            tools=[ToolResource(tool_name="exec")],
        ),
        delivery_supports_streaming=False,
    )
    ctx.context.available_apis.box = True
    ctx.delivery.automatic_reply = True
    runner = NativeAgentRunner(host_api_factory=lambda ap, ctx: api)

    frames = [frame async for frame in runner.invoke(payload_of(ctx))]
    completed = [frame for frame in frames if frame["type"] == "message.completed"]

    assert completed[-1]["data"]["file_ids"] == ["file-1"]
    assert frames[-1]["type"] == "run.completed"
    api.acquire_box.assert_awaited_once_with("test-run-id")
    api.export_box_files.assert_awaited_once_with(["/out/run-1/a.txt"])


@pytest.mark.asyncio
async def test_invoke_maps_cancellation_to_run_failed_frame():
    api = FakeRunnerAPIProxy(models=[ModelResource(model_id="model-1")])
    api.run_get = AsyncMock(return_value={"run_id": "test-run-id", "status": "cancelled", "cancel_requested_at": 1})
    ctx = make_context(
        config={"model": {"primary": "model-1", "fallbacks": []}},
        resources=AgentResources(models=[ModelResource(model_id="model-1")]),
    )
    ctx.context.available_apis.run_get = True
    runner = NativeAgentRunner(host_api_factory=lambda ap, ctx: api)

    frames = [frame async for frame in runner.invoke(payload_of(ctx))]

    assert [frame["type"] for frame in frames] == ["run.failed"]
    assert frames[0]["data"]["code"] == CANCELLED_CODE


@pytest.mark.asyncio
async def test_invoke_maps_local_timeout_to_run_failed_frame(monkeypatch):
    api = FakeRunnerAPIProxy(models=[ModelResource(model_id="model-1")])

    async def stalled_stream(*args, **kwargs):
        await asyncio.sleep(3600)
        yield MessageChunk(role="assistant", content="too late", is_final=True)

    api.invoke_llm_stream = stalled_stream
    monkeypatch.setattr("langbot.pkg.agent.native.runner.get_run_timeout_seconds", lambda config: 0.01)
    ctx = make_context(
        config={"model": {"primary": "model-1", "fallbacks": []}, "timeout": 1},
        resources=AgentResources(models=[ModelResource(model_id="model-1")]),
    )
    runner = NativeAgentRunner(host_api_factory=lambda ap, ctx: api)

    frames = [frame async for frame in runner.invoke(payload_of(ctx))]

    assert frames[0]["type"] == "run.failed"
    assert frames[0]["data"]["code"] == TIMEOUT_CODE
    assert frames[0]["data"]["retryable"] is True
