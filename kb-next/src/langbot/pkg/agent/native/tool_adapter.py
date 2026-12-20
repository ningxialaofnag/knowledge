"""Tool execution and Host context hooks for the native agent loop.

Extracted from LocalAgent 0.2.22 ``pkg/agent_core/langbot.py``. Tool results are
reported through loop events, never by pushing into a Plugin Runtime results
queue. Permission failures are recognised without importing the Plugin Runtime
proxy package at runtime.
"""

from __future__ import annotations

import json
import logging
import re
import typing

from langbot_plugin.api.entities.builtin.provider.message import ContentElement, Message

from .config import DEFAULT_MAX_TOOL_RESULT_CHARS
from .context_pipeline import (
    ContextAssembly,
    ContextBudget,
    ContextCompactor,
    ContextFrame,
    ContextTokenCounterRequiredError,
    ContextUsageAnchor,
    usage_total_tokens,
)
from .messages import build_user_message
from .model_calling import (
    ModelCallError,
    ModelSetupError,
    build_tool_call_message,
    build_tool_reference_message,
    extract_tool_result_references,
    is_deadline_exceeded_error,
    serialize_tool_result_content,
    split_tool_content,
)
from .types import (
    AgentLoopHooks,
    ModelTurnResult,
    NonRetryableToolError,
    PreparedToolCall,
    ToolCallRequest,
    ToolExecutionOutcome,
    is_permission_denied_error,
)

logger = logging.getLogger(__name__)

class LangBotToolExecutor:
    """Tool preflight, execution, and model-result adaptation."""

    def __init__(
        self,
        api: typing.Any,
        allowed_tools: set[str],
        max_result_chars: int = DEFAULT_MAX_TOOL_RESULT_CHARS,
        workspace_manager: typing.Any = None,
    ):
        self.api = api
        self.allowed_tools = allowed_tools
        self.max_result_chars = max_result_chars
        self.workspace_manager = workspace_manager
        self.local_tools = {}

    def prepare(self, request: ToolCallRequest) -> PreparedToolCall:
        parameters: dict[str, typing.Any] = {}
        if request.arguments:
            try:
                parsed = json.loads(request.arguments)
                if isinstance(parsed, dict):
                    parameters = parsed
                else:
                    return PreparedToolCall(
                        request=request,
                        parameters={},
                        error=f"Invalid JSON arguments for tool '{request.name}': expected object",
                    )
            except json.JSONDecodeError as e:
                return PreparedToolCall(
                    request=request,
                    parameters={},
                    error=f"Invalid JSON arguments for tool '{request.name}': {e}",
                )

        if request.name not in self.allowed_tools:
            return PreparedToolCall(
                request=request,
                parameters=parameters,
                error=f"Tool '{request.name}' is not authorized. Allowed tools: {list(self.allowed_tools)}",
            )

        return PreparedToolCall(request=request, parameters=parameters)

    async def execute(self, prepared: PreparedToolCall) -> ToolExecutionOutcome:
        if prepared.error is not None:
            return self.finalize(prepared, result=None, error=prepared.error)

        if self.workspace_manager is not None and self.workspace_manager.is_workspace_tool(prepared.request.name):
            try:
                result = await self.workspace_manager.execute(
                    api=self.api,
                    tool_name=prepared.request.name,
                    parameters=prepared.parameters,
                    max_result_chars=self.max_result_chars,
                )
                return self.finalize(prepared, result=result, error=None)
            except Exception as e:
                if is_deadline_exceeded_error(e):
                    raise
                error_msg = f"Workspace tool execution failed: {e}"
                return self.finalize(prepared, result=None, error=error_msg)

        try:
            if prepared.request.name in self.local_tools:
                try:
                    result = await self.local_tools[prepared.request.name](**prepared.parameters)
                    return self.finalize(prepared, result=result, error=None)
                except Exception:
                    raise
            result = await self.api.call_tool(
                tool_name=prepared.request.name,
                parameters=prepared.parameters,
            )
            return self.finalize(prepared, result=result, error=None)
        except NonRetryableToolError:
            raise
        except Exception as e:
            if is_permission_denied_error(e):
                return self.finalize(prepared, result=None, error=str(e))
            if is_deadline_exceeded_error(e):
                raise
            return self.finalize(prepared, result=None, error=f"Tool execution failed: {e}")

    def finalize(
        self,
        prepared: PreparedToolCall,
        *,
        result: typing.Any,
        error: str | None,
    ) -> ToolExecutionOutcome:
        event_result: typing.Any = None
        terminate = error is None and _tool_result_terminates(result)
        model_result = _strip_tool_runtime_hints(result) if error is None else result
        if error is None:
            if isinstance(model_result, str):
                # Tool strings can contain lone surrogates that UTF-8 transports cannot serialize.
                text = re.sub(r"[\ud800-\udfff]", "\ufffd", model_result)
                if text != model_result:
                    model_result = event_result = text
            structured = split_tool_content(model_result)
            if structured is not None:
                text, media = structured
                message = build_tool_call_message(
                    prepared.request.id,
                    prepared.request.name,
                    text,
                    max_result_chars=self.max_result_chars,
                )
                return ToolExecutionOutcome(
                    request=prepared.request,
                    parameters=prepared.parameters,
                    result=result,
                    event_result={"type": "langbot_tool_content", "summary": message.content},
                    message=message,
                    model_only_messages=[Message(role="user", content=media)],
                    terminate=terminate,
                )
            references = extract_tool_result_references(model_result)
            if references["file_refs"]:
                message, event_result = build_tool_reference_message(
                    prepared.request.id,
                    result=model_result,
                    references=references,
                    max_result_chars=self.max_result_chars,
                )
                return ToolExecutionOutcome(
                    request=prepared.request,
                    parameters=prepared.parameters,
                    result=result,
                    event_result=event_result,
                    error=None,
                    message=message,
                    terminate=terminate,
                )

            content = serialize_tool_result_content(model_result, is_error=False)
            if len(content) > self.max_result_chars:
                preview = content[: self.max_result_chars]
                message = build_tool_call_message(
                    prepared.request.id,
                    prepared.request.name,
                    model_result,
                    is_error=False,
                    max_result_chars=self.max_result_chars,
                )
                event_result = {
                    "type": "langbot_tool_result_preview",
                    "truncated": True,
                    "reason": "tool_result_truncated",
                    "original_chars": len(content),
                    "original_bytes": len(content.encode("utf-8")),
                    "kept_preview_chars": len(preview),
                    "preview": preview,
                }
                return ToolExecutionOutcome(
                    request=prepared.request,
                    parameters=prepared.parameters,
                    result=result,
                    event_result=event_result,
                    error=None,
                    message=message,
                    terminate=terminate,
                )

        message = build_tool_call_message(
            prepared.request.id,
            prepared.request.name,
            error if error is not None else model_result,
            is_error=error is not None,
            max_result_chars=self.max_result_chars,
        )
        return ToolExecutionOutcome(
            request=prepared.request,
            parameters=prepared.parameters,
            result=result,
            event_result=event_result,
            error=error,
            message=message,
            terminate=terminate,
        )


class LangBotContextHooks(AgentLoopHooks):
    """LangBot-specific loop hooks for Pi-style per-turn context management."""

    def __init__(
        self,
        compactor: ContextCompactor,
        steering_puller: "LangBotSteeringPuller | None" = None,
        fallback_context: typing.Callable[[str], ContextCompactor] | None = None,
        initial_frame: ContextFrame | None = None,
        store_checkpoint: typing.Callable[[ContextAssembly], typing.Awaitable[None]] | None = None,
    ):
        self.compactor = compactor
        self.initial_frame = initial_frame
        self.store_checkpoint = store_checkpoint
        self._initial: ContextAssembly | None = None
        self.steering_puller = steering_puller
        self.fallback_context = fallback_context
        self._usage_anchor: ContextUsageAnchor | None = None

    def on_fallback(self, model_id: str) -> None:
        self._usage_anchor = None
        if self.fallback_context is not None:
            self.compactor = self.fallback_context(model_id)
        self._initial = None

    async def prepare_model_turn(self, messages: list[Message]) -> list[Message]:
        if self.initial_frame is not None and self._initial is None:
            try:
                self._initial = await self.compactor.compact_frame_async(self.initial_frame, retain_frame=False)
            except ContextTokenCounterRequiredError as exc:
                raise ModelSetupError(str(exc)) from exc
            return self._initial.messages

        usage_anchor = self._usage_anchor
        self._usage_anchor = None
        if usage_anchor and any(
            isinstance(message.content, list)
            and any(item.type.startswith(("image", "file")) for item in message.content)
            for message in messages
        ):
            usage_anchor = None
        self.compactor.usage_anchor = usage_anchor
        assembly = await self.compactor.compact_messages_async(messages, retain_frame=False)
        return assembly.messages

    async def after_model_turn(self, result: ModelTurnResult, messages: list[Message]) -> list[Message]:
        if self._initial is not None:
            if self.store_checkpoint:
                await self.store_checkpoint(self._initial)
            self._initial = None
            self.initial_frame = None
            self.store_checkpoint = None
            self.fallback_context = None
        if self.steering_puller is not None:
            await self.steering_puller.acknowledge()
        if result.tool_calls:
            return messages
        return await self._with_steering(messages, result, 0)

    async def prepare_next_turn(
        self,
        messages: list[Message],
        result: ModelTurnResult,
        tool_results: list[Message],
    ) -> list[Message]:
        # Defer budgeting until the request includes all model-only media.
        return await self._with_steering(messages, result, len(tool_results))

    async def _with_steering(self, messages: list[Message], result: ModelTurnResult, tool_count: int) -> list[Message]:
        follow_up = await self.steering_puller.pull_messages() if self.steering_puller else []
        self._usage_anchor = self._usage_anchor_from_result(result, len(messages) - tool_count)
        return messages + follow_up if follow_up else messages

    async def recover_context_overflow(self, messages: list[Message], error: Exception) -> list[Message] | None:
        is_overflow = error.is_context_overflow if isinstance(error, ModelCallError) else False
        if not is_overflow or not self.compactor.budget.enabled:
            return None

        assembly = await ContextCompactor(
            self._overflow_retry_budget(),
            summarizer=self.compactor.summarizer,
            token_counter=self.compactor.token_counter,
        ).compact_messages_async(messages, retain_frame=False)
        if not assembly.compacted or assembly.tokens_after >= assembly.tokens_before:
            return None
        return assembly.messages

    def _overflow_retry_budget(self) -> ContextBudget:
        budget = self.compactor.budget
        retry_input_tokens = max(1, (budget.input_tokens * 3) // 4)
        return ContextBudget(
            window_tokens=retry_input_tokens,
            reserve_tokens=0,
            keep_recent_tokens=min(budget.keep_recent_tokens, max(1, retry_input_tokens // 2)),
            summary_tokens=min(budget.summary_tokens, max(0, retry_input_tokens // 4)),
            history_fetch_limit=budget.history_fetch_limit,
        )

    def _usage_anchor_from_result(self, result: ModelTurnResult, message_count: int) -> ContextUsageAnchor | None:
        total_tokens = usage_total_tokens(result.usage)
        if total_tokens is None:
            return None
        return ContextUsageAnchor(
            message_count=message_count,
            total_tokens=total_tokens,
            model_id=result.committed_model_id,
        )


class LangBotSteeringPuller:
    """Pull and adapt Host-claimed steering inputs into user messages."""

    def __init__(self, api: typing.Any):
        self.api = api
        self._pending: list[str] = []

    async def acknowledge(self) -> None:
        """Only acknowledge a lease once its model turn succeeded, before dispatching tools."""
        if not self._pending:
            return
        receipt = await self.api.steering_ack(list(self._pending))
        acknowledged = _model_or_mapping_get(receipt, "acknowledged", [])
        if not isinstance(acknowledged, (list, tuple, set)) or set(acknowledged) != set(self._pending):
            raise RuntimeError("Host did not acknowledge all steering inputs")
        self._pending.clear()

    async def pull_messages(self, *, mode: str = "all") -> list[Message]:
        steering_pull = getattr(self.api, "steering_pull", None)
        if not callable(steering_pull):
            return []

        try:
            claim = _steering_claim_supported(self.api)
            response = await steering_pull(mode=mode, claim=True) if claim else await steering_pull(mode=mode)
        except Exception as exc:
            if is_permission_denied_error(exc):
                return []
            logger.debug("Failed to pull steering inputs", exc_info=True)
            return []

        items = _model_or_mapping_get(response, "items", [])
        if not isinstance(items, list):
            return []

        messages: list[Message] = []
        for item in items:
            message = self._message_from_item(item)
            if message is not None:
                messages.append(message)
                delivery_id = _model_or_mapping_get(item, "delivery_id")
                if claim:
                    if not delivery_id:
                        raise RuntimeError("Host returned a steering claim without a delivery ID")
                    self._pending.append(delivery_id)
        return messages

    def _message_from_item(self, item: typing.Any) -> Message | None:
        if not isinstance(item, dict) and not hasattr(item, "input"):
            return None

        input_data = _model_or_mapping_get(item, "input")
        if not isinstance(input_data, dict) and not hasattr(input_data, "text"):
            return None

        text = _model_or_mapping_get(input_data, "text")
        contents = self._content_elements(_model_or_mapping_get(input_data, "contents"))
        attachments = _model_or_mapping_get(input_data, "attachments")
        return build_user_message(
            user_text=text if isinstance(text, str) else "",
            input_contents=contents,
            input_attachments=attachments if isinstance(attachments, list) else [],
        )

    def _content_elements(self, raw_contents: typing.Any) -> list[ContentElement]:
        if not isinstance(raw_contents, list):
            return []

        contents: list[ContentElement] = []
        for raw_content in raw_contents:
            try:
                if isinstance(raw_content, ContentElement):
                    contents.append(raw_content.model_copy(deep=True))
                elif isinstance(raw_content, dict):
                    contents.append(ContentElement.model_validate(raw_content))
            except Exception:
                logger.debug("Ignoring invalid steering content element", exc_info=True)
        return contents


def _model_or_mapping_get(value: typing.Any, key: str, default: typing.Any = None) -> typing.Any:
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def _steering_claim_supported(api: typing.Any) -> bool:
    """Return True when the host API grants steering acknowledgement."""
    for owner in (getattr(api, "ctx", None), api):
        capabilities = getattr(getattr(owner, "context", None), "available_apis", None)
        if capabilities is None:
            capabilities = getattr(owner, "available_apis", None)
        if getattr(capabilities, "steering_ack", False) is True:
            return True
    return False


def _tool_result_terminates(result: typing.Any) -> bool:
    return isinstance(result, dict) and result.get("terminate") is True


def _strip_tool_runtime_hints(result: typing.Any) -> typing.Any:
    if not isinstance(result, dict) or "terminate" not in result:
        return result
    stripped = dict(result)
    stripped.pop("terminate", None)
    return stripped
