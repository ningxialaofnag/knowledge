"""Model invocation adapter used by the native agent loop.

Extracted from LocalAgent 0.2.22 ``pkg/agent_core/langbot.py``. All model access
still goes through the injected host API object; no Plugin Runtime RPC proxy is
constructed here.
"""

from __future__ import annotations

import logging
import re
import typing

from langbot_plugin.api.entities.builtin.provider.message import Message, MessageChunk
from langbot_plugin.api.entities.builtin.resource.tool import LLMTool

from .model_calling import StreamingModelCaller, invoke_with_fallback_result
from .types import ModelTurnEvent, ModelTurnResult, ToolCallRequest

THINK_BLOCK_RE = re.compile(r"<think\b[^>]*>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
logger = logging.getLogger(__name__)


def _strip_thinking_blocks(content: str) -> str:
    return THINK_BLOCK_RE.sub("", content).lstrip()


def build_assistant_message(content: str, tool_calls: list[ToolCallRequest]) -> Message:
    """Build an assistant message that preserves provider tool call IDs."""
    return Message(
        role="assistant",
        content=_strip_thinking_blocks(content) if tool_calls else content,
        tool_calls=[tool_call.to_tool_call() for tool_call in tool_calls] if tool_calls else None,
    )


def _context_message_for_tool_follow_up(message: Message, tool_calls: list[ToolCallRequest]) -> Message:
    if not tool_calls or not isinstance(message.content, str):
        return message

    copied = message.model_copy(deep=True)
    copied.content = _strip_thinking_blocks(message.content)
    return copied


def _prefix_chunk_content(chunk: MessageChunk, prefix: str) -> MessageChunk:
    if not prefix:
        return chunk

    copied = chunk.model_copy(deep=True)
    if isinstance(copied.content, str):
        copied.content = prefix + copied.content
    elif isinstance(copied.content, list):
        for content in copied.content:
            if content.type == "text" and isinstance(content.text, str):
                content.text = prefix + content.text
                break
    return copied


class LangBotModelAdapter:
    """Model invocation adapter that keeps all model access behind Host APIs."""

    def __init__(
        self, api: typing.Any, *, remove_think: bool = False, reasoning_levels: dict[str, str] | None = None
    ):
        self.api = api
        self.remove_think = remove_think
        self.reasoning_levels = dict(reasoning_levels or {})

    async def stream_turn(
        self,
        *,
        model_ids: list[str],
        messages: list[Message],
        tools: list[LLMTool],
        visible_prefix: str = "",
    ) -> typing.AsyncGenerator[ModelTurnEvent, None]:
        caller = StreamingModelCaller(
            api=self.api,
            model_ids=model_ids,
            messages=messages,
            tools=tools,
            remove_think=self.remove_think,
            reasoning_levels=self.reasoning_levels,
        )

        from contextlib import aclosing

        last_display = None
        async with aclosing(caller.stream()) as stream:
            async for chunk, _is_delta in stream:
                display = (chunk.content, (chunk.provider_specific_fields or {}).get("reasoning_content"))
                # A whitespace-only stop remains eligible for fallback. Do not
                # publish a delta from a candidate that has no visible answer.
                if (
                    last_display is None
                    and isinstance(chunk.content, str)
                    and not chunk.content.strip()
                    and not display[1]
                ):
                    continue
                if display != last_display and (chunk.content or display[1]):
                    last_display = display
                    yield ModelTurnEvent.message_delta(_prefix_chunk_content(chunk, visible_prefix))

        tool_calls = [ToolCallRequest.from_raw(tool_call) for tool_call in caller.get_tool_calls()]
        content = caller.get_accumulated_content()
        message = build_assistant_message(content, tool_calls)
        message.provider_specific_fields = caller.get_provider_specific_fields()
        yield ModelTurnEvent.message_end(
            ModelTurnResult(
                message=message,
                tool_calls=tool_calls,
                committed_model_id=caller.get_committed_model_id(),
                visible_content=content,
                usage=caller.get_usage(),
            )
        )

    async def invoke_turn(
        self,
        *,
        model_ids: list[str],
        messages: list[Message],
        tools: list[LLMTool],
    ) -> ModelTurnResult:
        call_result, committed_model_id = await invoke_with_fallback_result(
            api=self.api,
            model_ids=model_ids,
            messages=messages,
            tools=tools,
            remove_think=self.remove_think,
            reasoning_levels=self.reasoning_levels,
        )
        response = call_result.message
        tool_calls = [ToolCallRequest.from_raw(tool_call) for tool_call in response.tool_calls or []]
        return ModelTurnResult(
            message=_context_message_for_tool_follow_up(response, tool_calls),
            tool_calls=tool_calls,
            committed_model_id=committed_model_id,
            visible_content=response.content if isinstance(response.content, str) else "",
            usage=call_result.usage,
        )

    async def invoke_committed_turn(
        self,
        *,
        committed_model_id: str,
        messages: list[Message],
        tools: list[LLMTool],
    ) -> ModelTurnResult:
        # A singleton keeps the committed model pinned while reusing role normalization.
        return await self.invoke_turn(model_ids=[committed_model_id], messages=messages, tools=tools)

