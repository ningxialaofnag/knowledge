"""Native in-process Host API for the built-in LocalAgent runner.

``NativeHostAPI`` implements the subset of the Plugin Runtime proxy that
LocalAgent 0.2.22 actually calls.  Every method reaches the Core services
directly: there is no Plugin Runtime handler, no action or runner RPC, and no
proxy construction.  Run-scoped grants are validated against the frozen
``ctx.resources`` snapshot and, when present, the Host run session's
authorization snapshot.

Construction::

    api = NativeHostAPI(ap, ctx, execution_context=execution_context)
    # or, when the run session already exists (production orchestrator):
    api = build_host_api(ap, ctx)

``ctx`` is a ``RunnerContext`` (or a dict accepted by that model).  The
execution context is taken from the explicit argument, or from the run
session's Host Query.  Permission failures raise ``HostAPIPermissionDenied``
(a ``PermissionError``); capabilities the Host does not offer raise
``HostAPIUnavailableError``; other Host failures raise ``HostAPIError``.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import time
import typing
import uuid
from contextlib import aclosing
from functools import partial

from langbot_plugin.api.entities.builtin.provider.message import Message, MessageChunk
from langbot_plugin.api.entities.builtin.runner.box import BoxBinding, BoxFile, BoxSession, BoxStatus
from langbot_plugin.api.entities.builtin.runner.context import RunnerContext
from langbot_plugin.api.entities.builtin.runner.input import InputAttachmentChunk, InputAttachmentData

from langbot.pkg.agent.runner import host_services
from langbot.pkg.agent.runner.event_log_store import EventLogStore
from langbot.pkg.agent.runner.host_services import (
    MAX_TOKEN_HISTORY_MESSAGES,
    HostAPIDeadlineExceeded,
    HostAPIError,
    HostAPIPermissionDenied,
    HostAPIUnavailableError,
)
from langbot.pkg.agent.runner.output_files import (
    authorize_output_delivery,
    commit_run_files,
    outputs_for,
    read_run_file,
    register_run_output,
)
from langbot.pkg.agent.runner.persistent_state_store import get_persistent_state_store
from langbot.pkg.agent.runner.platform_tools import execute_platform_tool, resolve_platform_api_call
from langbot.pkg.agent.runner.run_ledger_store import RunLedgerStore
from langbot.pkg.agent.runner.session_registry import get_session_registry
from langbot.pkg.agent.runner.transcript_store import TranscriptStore
from langbot.pkg.api.context import ExecutionContext, PrincipalContext, PrincipalType, RequestContext, WorkspaceContext
from langbot.pkg.box.runner import RunnerBoxService, exported_message, mark_exported_files
from langbot.pkg.platform.image_urls import refresh_history_items
from langbot.pkg.plugin.agent_run_support import (
    _authorize_target_run,
    _get_run_authorization,
    _resolve_run_conversation,
    _resolve_state_scope,
    _run_scope_filters,
    _validate_agent_run_session,
)

__all__ = [
    "HostAPIError",
    "HostAPIPermissionDenied",
    "HostAPIUnavailableError",
    "HostAPIDeadlineExceeded",
    "NativeHostAPI",
    "build_host_api",
]

DEFAULT_RESOURCE_OPERATIONS: dict[str, frozenset[str]] = {
    "model": frozenset({"invoke", "stream", "rerank", "count_tokens"}),
    "tool": frozenset({"detail", "call"}),
    "knowledge_base": frozenset({"list", "retrieve"}),
}

_UNSET = object()


class NativeHostAPI:
    """Direct, run-scoped Host capabilities for the native LocalAgent runner."""

    def __init__(
        self,
        ap: typing.Any,
        ctx: RunnerContext | dict[str, typing.Any],
        *,
        execution_context: ExecutionContext | None = None,
    ):
        self.ap = ap
        if isinstance(ctx, dict):
            ctx = RunnerContext.model_validate(ctx)
        elif not isinstance(ctx, RunnerContext):
            if hasattr(ctx, "model_dump"):
                ctx = RunnerContext.model_validate(ctx.model_dump())
            else:
                raise TypeError(f"Unsupported runner context type: {type(ctx)!r}")
        self.ctx = ctx
        self.run_id = ctx.run_id
        self._explicit_execution_context = execution_context
        self._resolved_execution_context: ExecutionContext | None = execution_context
        self._session_cache: typing.Any = _UNSET
        self._workspace_proxy: _WorkspaceProxy | None = None

        self._granted_resources = copy.deepcopy(ctx.resources)
        self._allowed_model_ids = frozenset(model.model_id for model in self._granted_resources.models)
        self._allowed_tool_names = frozenset(tool.tool_name for tool in self._granted_resources.tools)
        self._allowed_kb_ids = frozenset(kb.kb_id for kb in self._granted_resources.knowledge_bases)
        self._allowed_model_operations = {
            model.model_id: self._normalize_operations("model", model.operations)
            for model in self._granted_resources.models
        }
        self._allowed_tool_operations = {
            tool.tool_name: self._normalize_operations("tool", tool.operations)
            for tool in self._granted_resources.tools
        }
        self._allowed_kb_operations = {
            kb.kb_id: self._normalize_operations("knowledge_base", kb.operations)
            for kb in self._granted_resources.knowledge_bases
        }

    # ------------------------------------------------------------------
    # Construction / run scope helpers
    # ------------------------------------------------------------------
    @property
    def available_apis(self) -> typing.Any:
        """The ContextAccess available-APIs snapshot (dict or model)."""
        context = getattr(self.ctx, "context", None)
        if isinstance(context, dict):
            return context.get("available_apis")
        return getattr(context, "available_apis", None)

    @property
    def workspace(self) -> "_WorkspaceProxy":
        if self._workspace_proxy is None:
            self._workspace_proxy = _WorkspaceProxy(self)
        return self._workspace_proxy

    @staticmethod
    def _normalize_operations(resource_type: str, operations: list[str] | None) -> frozenset[str]:
        if operations:
            return frozenset(str(operation) for operation in operations)
        return DEFAULT_RESOURCE_OPERATIONS[resource_type]

    async def _session(self) -> dict[str, typing.Any] | None:
        if self._session_cache is _UNSET:
            self._session_cache = await get_session_registry().get(self.run_id)
        if self._session_cache is _UNSET:
            self._session_cache = None
        return self._session_cache

    async def _require_session(
        self,
        api_name: str,
        capability: str | None = None,
        *,
        allow_persistent: bool = False,
    ) -> dict[str, typing.Any]:
        session = await self._session()
        if session is None:
            raise HostAPIUnavailableError(f"Run session {self.run_id} not found or expired")
        validated, error = await _validate_agent_run_session(
            self.run_id,
            session.get("plugin_identity"),
            self.ap,
            api_name,
            api_capability=capability,
            allow_persistent_authorization=allow_persistent,
        )
        if error is not None:
            message = getattr(error, "message", str(error))
            if "not found or expired" in message:
                raise HostAPIUnavailableError(message)
            raise HostAPIPermissionDenied(message)
        return validated or session

    async def _execution_context(self, session: typing.Mapping[str, typing.Any] | None = None) -> ExecutionContext:
        if self._explicit_execution_context is not None:
            return self._explicit_execution_context
        if self._resolved_execution_context is not None:
            return self._resolved_execution_context
        session = session if session is not None else await self._session()
        if session is not None:
            query = session.get("execution_query")
            attached = getattr(query, "_execution_context", None)
            if isinstance(attached, ExecutionContext):
                self._resolved_execution_context = attached
                return attached
        raise HostAPIUnavailableError(
            "NativeHostAPI requires an execution context: pass execution_context=... "
            "or keep the run session with its execution_query"
        )

    async def _run_query(self, session: typing.Mapping[str, typing.Any] | None = None) -> typing.Any:
        session = session if session is not None else await self._session()
        execution_context = await self._execution_context(session)
        query = session.get("execution_query") if session is not None else None
        if query is None:
            query = host_services.build_run_query(execution_context)
        return host_services.bind_run_query(query, session, execution_context)

    def _remaining_deadline_seconds(self) -> float | None:
        deadline_at = getattr(getattr(self.ctx, "runtime", None), "deadline_at", None)
        if deadline_at is None:
            return None
        try:
            return float(deadline_at) - time.time()
        except (TypeError, ValueError):
            return None

    def _bounded_timeout(self, default: float, requested: float | None = None) -> float:
        base_timeout = default if requested is None else requested
        if not isinstance(base_timeout, (int, float)) or base_timeout <= 0:
            base_timeout = default
        remaining = self._remaining_deadline_seconds()
        if remaining is None:
            return float(base_timeout)
        if remaining <= 0:
            raise HostAPIDeadlineExceeded("Agent run deadline has expired")
        return max(min(float(base_timeout), remaining), 0.001)

    async def _run_with_timeout(
        self,
        awaitable: typing.Awaitable[typing.Any],
        *,
        default: float,
        requested: float | None = None,
    ):
        limit = self._bounded_timeout(default, requested)
        try:
            return await asyncio.wait_for(awaitable, timeout=limit)
        except asyncio.TimeoutError as exc:
            raise HostAPIDeadlineExceeded("Host API call timed out") from exc

    async def _validate_resource(self, resource_type: str, resource_id: str, operation: str) -> None:
        if resource_type == "model":
            allowed_ids = self._allowed_model_ids
            allowed_operations = self._allowed_model_operations
            label = "Model"
        elif resource_type == "tool":
            allowed_ids = self._allowed_tool_names
            allowed_operations = self._allowed_tool_operations
            label = "Tool"
        elif resource_type == "knowledge_base":
            allowed_ids = self._allowed_kb_ids
            allowed_operations = self._allowed_kb_operations
            label = "Knowledge base"
        else:
            raise HostAPIError(f"Unknown resource type: {resource_type}")

        if resource_id not in allowed_ids:
            raise HostAPIPermissionDenied(
                f"{label} '{resource_id}' is not authorized. Allowed {resource_type}s: {sorted(allowed_ids)}"
            )
        operations = allowed_operations.get(resource_id) or DEFAULT_RESOURCE_OPERATIONS[resource_type]
        if operation not in operations:
            raise HostAPIPermissionDenied(
                f"{resource_type} '{resource_id}' is not authorized for operation '{operation}'. "
                f"Allowed operations: {sorted(operations)}"
            )

        session = await self._session()
        if session is not None:
            authorization = session.get("authorization") or {}
            if isinstance(authorization.get("authorized_ids"), dict):
                if not get_session_registry().is_resource_allowed(session, resource_type, resource_id, operation):
                    raise HostAPIPermissionDenied(
                        f"{resource_type} {resource_id} is not authorized for operation {operation} "
                        "for this agent run"
                    )

    def _frozen_tool_source(
        self, session: typing.Mapping[str, typing.Any] | None, tool_name: str
    ) -> dict[str, str | None] | None:
        if session is None:
            return None
        from langbot.pkg.plugin.handler import _validate_frozen_tool_source_identity

        source_ref, error = _validate_frozen_tool_source_identity(session, tool_name, self.ap)
        if error is not None:
            raise HostAPIPermissionDenied(getattr(error, "message", str(error)))
        return source_ref

    # ------------------------------------------------------------------
    # Resources
    # ------------------------------------------------------------------
    def get_allowed_models(self) -> list[typing.Any]:
        return copy.deepcopy(self._granted_resources.models)

    def get_allowed_tools(self) -> list[typing.Any]:
        return copy.deepcopy(self._granted_resources.tools)

    def get_allowed_knowledge_bases(self) -> list[typing.Any]:
        return copy.deepcopy(self._granted_resources.knowledge_bases)

    async def get_llm_models(self) -> list[str]:
        return [model.model_id for model in self.get_allowed_models()]

    async def list_tools(self) -> list[dict[str, typing.Any]]:
        return [
            {
                "name": tool.tool_name,
                "description": tool.description,
                "parameters": tool.parameters,
                "type": tool.tool_type,
                "operations": sorted(self._allowed_tool_operations[tool.tool_name]),
            }
            for tool in self.get_allowed_tools()
            if "call" in self._allowed_tool_operations[tool.tool_name]
        ]

    async def list_knowledge_bases(self) -> list[dict[str, typing.Any]]:
        return [
            {"uuid": kb.kb_id, "name": kb.kb_name, "type": kb.kb_type}
            for kb in self.get_allowed_knowledge_bases()
            if "list" in self._allowed_kb_operations[kb.kb_id]
        ]

    # ------------------------------------------------------------------
    # Models
    # ------------------------------------------------------------------
    @staticmethod
    def _message_objects(messages: typing.Iterable[typing.Any]) -> list[Message]:
        return [message if isinstance(message, Message) else Message.model_validate(message) for message in messages]

    async def invoke_llm(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        timeout: float | None = None,
        remove_think: bool | None = None,
        *,
        reasoning_level: str | None = None,
    ) -> Message:
        result = await self.invoke_llm_with_usage(
            llm_model_uuid,
            messages,
            funcs,
            extra_args,
            timeout,
            remove_think,
            reasoning_level=reasoning_level,
        )
        return result["message"]

    async def invoke_llm_with_usage(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        timeout: float | None = None,
        remove_think: bool | None = None,
        *,
        reasoning_level: str | None = None,
    ) -> dict[str, typing.Any]:
        await self._validate_resource("model", llm_model_uuid, "invoke")
        execution_context = await self._execution_context()
        model = await host_services.load_llm_model(
            self.ap,
            execution_context,
            llm_model_uuid,
            reasoning_level=reasoning_level,
        )
        query = await self._run_query()
        message, usage = await self._run_with_timeout(
            host_services.invoke_llm_model(
                self.ap,
                execution_context,
                model,
                self._message_objects(messages),
                funcs,
                extra_args,
                query,
                False if remove_think is None else bool(remove_think),
            ),
            default=120.0,
            requested=timeout,
        )
        return {"message": message, "usage": usage}

    async def invoke_llm_stream(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        remove_think: bool | None = None,
        *,
        reasoning_level: str | None = None,
    ):
        async with aclosing(
            self.invoke_llm_stream_events(
                llm_model_uuid,
                messages,
                funcs,
                extra_args,
                remove_think,
                reasoning_level=reasoning_level,
            )
        ) as owned_stream:
            async for event in owned_stream:
                chunk = event.get("chunk") if isinstance(event, dict) else getattr(event, "chunk", None)
                if chunk is None:
                    continue
                if isinstance(chunk, dict):
                    yield MessageChunk.model_validate(chunk)
                else:
                    yield chunk

    async def invoke_llm_stream_events(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        remove_think: bool | None = None,
        *,
        reasoning_level: str | None = None,
    ):
        await self._validate_resource("model", llm_model_uuid, "stream")
        execution_context = await self._execution_context()
        model = await host_services.load_llm_model(
            self.ap,
            execution_context,
            llm_model_uuid,
            reasoning_level=reasoning_level,
        )
        query = await self._run_query()
        messages_obj = self._message_objects(messages)
        funcs_obj = host_services.llm_tool_objects(funcs)
        effective_funcs = funcs_obj if "func_call" in (model.model_entity.abilities or []) else []
        effective_extra_args = host_services.capabilities.merge_model_extra_args(
            model, extra_args or {}, llm_policy=True
        )
        self._bounded_timeout(120.0)
        async with aclosing(
            model.provider.invoke_llm_stream(
                query=query,
                model=model,
                messages=messages_obj,
                funcs=effective_funcs,
                extra_args=effective_extra_args,
                remove_think=False if remove_think is None else bool(remove_think),
                execution_context=execution_context,
            )
        ) as owned_stream:
            async for chunk in owned_stream:
                if chunk is None:
                    continue
                data = chunk.model_dump(mode="json") if hasattr(chunk, "model_dump") else chunk
                yield {"chunk": data}
        usage = host_services.pop_query_llm_usage(query)
        if usage is not None:
            yield {"usage": usage}

    async def _count_tokens(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None,
        extra_args: dict[str, typing.Any] | None,
        timeout: float | None,
        reasoning_level: str | None,
        *,
        suffix: dict[str, int] | None = None,
        history_budget: int | None = None,
    ) -> dict[str, int | None]:
        await self._validate_resource("model", llm_model_uuid, "count_tokens")
        execution_context = await self._execution_context()
        model = await host_services.load_llm_model(
            self.ap,
            execution_context,
            llm_model_uuid,
            reasoning_level=reasoning_level,
            validate_reasoning=False,
        )
        messages_obj = self._message_objects(messages)
        funcs_obj = host_services.llm_tool_objects(funcs)
        query = await self._run_query()
        return await self._run_with_timeout(
            host_services.count_model_tokens(
                self.ap,
                execution_context,
                model,
                messages_obj,
                funcs_obj,
                extra_args,
                query=query,
                suffix=suffix,
                history_budget=history_budget,
            ),
            default=30.0,
            requested=timeout,
        )

    async def count_tokens(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        timeout: float | None = None,
        *,
        reasoning_level: str | None = None,
    ) -> int:
        result = await self._count_tokens(
            llm_model_uuid, messages, funcs, extra_args, timeout, reasoning_level
        )
        return result["tokens"] or 0

    async def count_tokens_with_suffix(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        funcs: list[typing.Any] | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        timeout: float | None = None,
        *,
        suffix_start: int,
        max_suffix_tokens: int,
        reasoning_level: str | None = None,
    ) -> tuple[int, int | None]:
        if type(suffix_start) is not int or not 0 <= suffix_start <= len(messages):
            raise ValueError("suffix_start must be a valid message boundary")
        if type(max_suffix_tokens) is not int or max_suffix_tokens < 0:
            raise ValueError("max_suffix_tokens must be a nonnegative integer")
        result = await self._count_tokens(
            llm_model_uuid,
            messages,
            funcs,
            extra_args,
            timeout,
            reasoning_level,
            suffix={"start": suffix_start, "max_tokens": max_suffix_tokens},
        )
        return int(result["suffix_tokens"] or 0), result.get("tokens")

    async def find_history_suffix(
        self,
        llm_model_uuid: str,
        messages: list[typing.Any],
        *,
        max_tokens: int,
        reasoning_level: str | None = None,
        timeout: float | None = None,
    ) -> tuple[int, int | None] | None:
        if type(max_tokens) is not int or max_tokens < 0:
            raise ValueError("max_tokens must be a nonnegative integer")
        if len(messages) > MAX_TOKEN_HISTORY_MESSAGES or any(
            isinstance(getattr(message, "content", None), list)
            and any(part.type != "text" for part in message.content)
            for message in messages
        ):
            return None
        result = await self._count_tokens(
            llm_model_uuid,
            messages,
            None,
            None,
            timeout,
            reasoning_level,
            history_budget=max_tokens,
        )
        return int(result["history_start"]), result.get("tokens")

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------
    async def get_tool_detail(self, tool_name: str) -> dict[str, typing.Any]:
        await self._validate_resource("tool", tool_name, "detail")
        session = await self._session()
        if session is not None:
            session = await self._require_session("Tool detail")
        source_ref = self._frozen_tool_source(session, tool_name)
        execution_context = await self._execution_context(session)
        from langbot.pkg.provider.tools.loader import ToolExecutionContext

        kwargs = {"source_ref": source_ref} if source_ref is not None else {}
        try:
            detail = await self.ap.tool_mgr.get_tool_detail(
                ToolExecutionContext(execution_context=execution_context, run_session=session),
                tool_name,
                **kwargs,
            )
        except Exception as exc:
            raise HostAPIError(f"Failed to get tool detail for {tool_name}: {exc}") from exc
        if detail is None:
            raise HostAPIError(f"Tool {tool_name} not found")
        return detail

    async def call_tool(self, tool_name: str, parameters: dict[str, typing.Any]) -> typing.Any:
        await self._validate_resource("tool", tool_name, "call")
        session = await self._session()
        if session is not None:
            session = await self._require_session("Tool call")
        source_ref = self._frozen_tool_source(session, tool_name)
        query = await self._run_query(session)
        execute_kwargs: dict[str, typing.Any] = {
            "name": tool_name,
            "parameters": parameters or {},
            "query": query,
        }
        if source_ref is not None:
            execute_kwargs["source_ref"] = source_ref
        try:
            result = await self.ap.tool_mgr.execute_func_call(**execute_kwargs)
        except (HostAPIPermissionDenied, PermissionError, asyncio.CancelledError):
            raise
        except Exception as exc:
            if _is_deadline_error(exc):
                raise
            if isinstance(exc, (ValueError, FileNotFoundError, NotADirectoryError)):
                raise HostAPIError(f"Failed to execute tool {tool_name}: {exc}") from exc
            # BoxValidationError and loader failures keep the same user-facing shape
            # as the plugin CALL_TOOL action.
            raise HostAPIError(f"Failed to execute tool {tool_name}: {exc}") from exc
        return host_services.capabilities.plain(result)

    async def request_interaction(
        self,
        request: typing.Any,
        *,
        timeout: float = 600,
        on_unsupported: str = "degrade",
        responders: str = "actor",
    ) -> typing.Any:
        session = await self._require_session("Request interaction")
        authorization = session["authorization"]
        if not authorization.get("interactions_enabled") or not authorization.get("interactions_authorized"):
            raise HostAPIPermissionDenied("Runner did not declare interaction capability and permission")
        bot_id = authorization.get("bot_id")
        if not bot_id:
            raise HostAPIError("Interaction requires a platform bot")
        execution_context = await self._execution_context(session)
        bot = await self.ap.platform_mgr.get_bot_by_uuid(execution_context, bot_id)
        if bot is None:
            raise HostAPIError("Interaction bot is not running")
        manager = getattr(getattr(self.ap, "agent_run_orchestrator", None), "interaction_manager", None)
        if manager is None:
            raise HostAPIUnavailableError("Interaction manager is unavailable")
        payload = request.model_dump(mode="json") if hasattr(request, "model_dump") else request
        try:
            return await manager.request_interaction(
                session=session,
                adapter=bot.adapter,
                request_payload=payload,
                timeout=float(timeout),
                on_unsupported=on_unsupported,
                responders=responders,
            )
        except Exception as exc:
            raise HostAPIError(str(exc)) from exc

    # ------------------------------------------------------------------
    # Prompt / history / run ledger
    # ------------------------------------------------------------------
    async def get_prompt(self) -> list[dict[str, typing.Any]]:
        session = await self._require_session("Get prompt", "prompt_get")
        query = await self._run_query(session)
        if query is None:
            raise HostAPIError(f"Query for run_id {self.run_id} not found or expired")
        prompt = getattr(query, "prompt", None)
        messages = getattr(prompt, "messages", []) or []
        from langbot.pkg.pipeline.preproc.prompt_context import PREPROCESSED_SYSTEM_CONTEXT

        system_context = (getattr(query, "variables", None) or {}).get(PREPROCESSED_SYSTEM_CONTEXT, [])
        return [
            message.model_dump(mode="json") if hasattr(message, "model_dump") else message for message in messages
        ] + list(system_context) + list(session.get("prompt_extensions") or [])

    async def history_page(
        self,
        conversation_id: str | None = None,
        before_cursor: str | None = None,
        after_cursor: str | None = None,
        limit: int = 50,
        direction: str = "backward",
        include_attachments: bool = False,
    ) -> dict[str, typing.Any]:
        session = await self._require_session("History page", "history_page")
        conversation_id, scope_error = _resolve_run_conversation(session, conversation_id, "History page")
        if scope_error is not None:
            raise HostAPIPermissionDenied(getattr(scope_error, "message", str(scope_error)))
        if not conversation_id:
            return {"items": [], "next_cursor": None, "prev_cursor": None, "has_more": False}
        before_seq = int(before_cursor) if before_cursor else None
        after_seq = int(after_cursor) if after_cursor else None
        store = TranscriptStore(self.ap.persistence_mgr.get_db_engine())
        try:
            items, next_seq, prev_seq, has_more = await store.page_transcript(
                conversation_id=conversation_id,
                before_seq=before_seq,
                after_seq=after_seq,
                limit=limit,
                direction=direction,
                include_attachments=include_attachments,
                **_run_scope_filters(session),
            )
            scope = _run_scope_filters(session)
            await refresh_history_items(self.ap, scope["workspace_id"], scope["bot_id"], items)
        except Exception as exc:
            raise HostAPIError(f"History page error: {exc}") from exc
        return {
            "items": items,
            "next_cursor": str(next_seq) if next_seq else None,
            "prev_cursor": str(prev_seq) if prev_seq else None,
            "has_more": has_more,
        }

    async def history_search(
        self,
        query: str,
        filters: dict[str, typing.Any] | None = None,
        top_k: int = 10,
    ) -> dict[str, typing.Any]:
        session = await self._require_session("History search", "history_search")
        filters = filters or {}
        conversation_id, scope_error = _resolve_run_conversation(
            session, filters.get("conversation_id"), "History search"
        )
        if scope_error is not None:
            raise HostAPIPermissionDenied(getattr(scope_error, "message", str(scope_error)))
        if not conversation_id:
            return {"items": [], "total_count": 0, "query": query}
        store = TranscriptStore(self.ap.persistence_mgr.get_db_engine())
        safe_filters = {key: value for key, value in filters.items() if key != "conversation_id"}
        try:
            items = await store.search_transcript(
                conversation_id=conversation_id,
                query_text=query,
                filters=safe_filters,
                top_k=top_k,
                **_run_scope_filters(session),
            )
            scope = _run_scope_filters(session)
            await refresh_history_items(self.ap, scope["workspace_id"], scope["bot_id"], items)
        except Exception as exc:
            raise HostAPIError(f"History search error: {exc}") from exc
        return {"items": items, "total_count": len(items), "query": query}

    async def run_get(self, run_id: str | None = None) -> dict[str, typing.Any]:
        session = await self._require_session("Run get", "run_get", allow_persistent=True)
        target_run_id = run_id or self.run_id
        store = RunLedgerStore(self.ap.persistence_mgr.get_db_engine())
        try:
            execution_context = await self._execution_context(session)
            workspace = execution_context.workspace_uuid
            if target_run_id == self.run_id and workspace and session.get("workspace_id") == workspace:
                run = await store.get_run(str(target_run_id), manager=self.ap.persistence_mgr, workspace_uuid=workspace)
            else:
                run = await store.get_run(str(target_run_id))
        except Exception as exc:
            raise HostAPIError(f"Run get error: {exc}") from exc
        if not run:
            raise HostAPIError(f"Run {target_run_id} not found")
        auth_error = _authorize_target_run(session, run)
        if auth_error is not None:
            raise HostAPIPermissionDenied(getattr(auth_error, "message", str(auth_error)))
        return run

    # ------------------------------------------------------------------
    # State and steering
    # ------------------------------------------------------------------
    async def state_get(self, scope: str, key: str) -> dict[str, typing.Any]:
        session = await self._require_session("State get", "state")
        if not scope:
            raise HostAPIError("scope is required")
        if not key:
            raise HostAPIError("key is required")
        _state_context, scope_key, state_error = _resolve_state_scope(session, scope)
        if state_error is not None:
            raise HostAPIError(getattr(state_error, "message", str(state_error)))
        store = get_persistent_state_store(self.ap.persistence_mgr.get_db_engine())
        try:
            value = await store.state_get(scope_key, key)
        except Exception as exc:
            raise HostAPIError(f"State get error: {exc}") from exc
        return {"value": value}

    async def state_set(self, scope: str, key: str, value: typing.Any) -> dict[str, typing.Any]:
        session = await self._require_session("State set", "state")
        if not scope:
            raise HostAPIError("scope is required")
        if not key:
            raise HostAPIError("key is required")
        state_context, scope_key, state_error = _resolve_state_scope(session, scope)
        if state_error is not None:
            raise HostAPIError(getattr(state_error, "message", str(state_error)))
        store = get_persistent_state_store(self.ap.persistence_mgr.get_db_engine())
        runner_id = session.get("runner_id", "")
        binding_identity = (state_context or {}).get("binding_identity", "unknown")
        try:
            success, error = await store.state_set(
                scope_key=scope_key,
                state_key=key,
                value=value,
                runner_id=runner_id,
                binding_identity=binding_identity,
                scope=scope,
                context=state_context,
                logger=self.ap.logger,
            )
        except Exception as exc:
            raise HostAPIError(f"State set error: {exc}") from exc
        if not success:
            raise HostAPIError(error or "Failed to set state")
        return {"success": True}

    async def state_delete(self, scope: str, key: str) -> dict[str, typing.Any]:
        session = await self._require_session("State delete", "state")
        if not scope:
            raise HostAPIError("scope is required")
        if not key:
            raise HostAPIError("key is required")
        _state_context, scope_key, state_error = _resolve_state_scope(session, scope)
        if state_error is not None:
            raise HostAPIError(getattr(state_error, "message", str(state_error)))
        store = get_persistent_state_store(self.ap.persistence_mgr.get_db_engine())
        try:
            deleted = await store.state_delete(scope_key, key)
        except Exception as exc:
            raise HostAPIError(f"State delete error: {exc}") from exc
        return {"success": deleted}

    async def state_list(
        self,
        scope: str,
        prefix: str | None = None,
        limit: int = 100,
    ) -> dict[str, typing.Any]:
        session = await self._require_session("State list", "state")
        if not scope:
            raise HostAPIError("scope is required")
        if not isinstance(limit, int) or limit <= 0:
            limit = 100
        limit = min(limit, 100)
        _state_context, scope_key, state_error = _resolve_state_scope(session, scope)
        if state_error is not None:
            raise HostAPIError(getattr(state_error, "message", str(state_error)))
        store = get_persistent_state_store(self.ap.persistence_mgr.get_db_engine())
        try:
            keys, has_more = await store.state_list(scope_key, prefix, limit)
        except Exception as exc:
            raise HostAPIError(f"State list error: {exc}") from exc
        return {"keys": keys, "has_more": has_more}

    async def steering_pull(
        self,
        mode: str = "all",
        limit: int | None = None,
        claim: bool = False,
    ) -> dict[str, typing.Any]:
        if not isinstance(claim, bool):
            raise HostAPIError("claim must be a boolean")
        if limit is not None:
            try:
                limit = int(limit)
            except (TypeError, ValueError) as exc:
                raise HostAPIError("limit must be an integer") from exc
            if limit <= 0:
                raise HostAPIError("limit must be > 0")
            limit = min(limit, 100)
        session = await self._require_session("Steering pull", "steering_pull")
        session_registry = get_session_registry()
        items = await session_registry.pull_steering(
            self.run_id,
            mode=str(mode or "all"),
            limit=limit,
            claim=claim,
        )
        store = EventLogStore(self.ap.persistence_mgr.get_db_engine())
        if items and claim:
            accepted = []
            for item in items:
                event_id = item.get("event", {}).get("event_id")
                try:
                    owned = await store.claim_steering_delivery(
                        event_id,
                        run_id=self.run_id,
                        delivery_id=item["delivery_id"],
                        lease_expires_at=item["lease_expires_at"],
                    )
                except Exception as exc:
                    raise HostAPIError(f"Steering claim persistence failed: {exc}") from exc
                if owned:
                    accepted.append(item)
                else:
                    await session_registry.ack_steering(self.run_id, [item["delivery_id"]])
            items = accepted
        if items:
            try:
                for item in items:
                    event = item.get("event") if isinstance(item, dict) else None
                    conversation = item.get("conversation") if isinstance(item, dict) else None
                    actor = item.get("actor") if isinstance(item, dict) else None
                    subject = item.get("subject") if isinstance(item, dict) else None
                    if not isinstance(event, dict):
                        continue
                    if not claim:
                        await store.update_steering_status(str(event.get("event_id")), status="injected")
                    await store.append_event(
                        event_id=None,
                        event_type="steering.injected",
                        source="runner",
                        bot_id=conversation.get("bot_id") if isinstance(conversation, dict) else None,
                        workspace_id=conversation.get("workspace_id") if isinstance(conversation, dict) else None,
                        conversation_id=conversation.get("conversation_id") if isinstance(conversation, dict) else None,
                        thread_id=conversation.get("thread_id") if isinstance(conversation, dict) else None,
                        actor_type=actor.get("actor_type") if isinstance(actor, dict) else None,
                        actor_id=actor.get("actor_id") if isinstance(actor, dict) else None,
                        actor_name=actor.get("actor_name") if isinstance(actor, dict) else None,
                        subject_type=subject.get("subject_type") if isinstance(subject, dict) else None,
                        subject_id=subject.get("subject_id") if isinstance(subject, dict) else None,
                        input_summary=f'steering injected from {event.get("event_id")}',
                        run_id=self.run_id,
                        runner_id=session.get("runner_id") if isinstance(session, dict) else None,
                        metadata={
                            "steering": {
                                "status": "claimed" if claim else "injected",
                                "source_event_id": event.get("event_id"),
                                "claimed_by_run_id": item.get("claimed_run_id")
                                if isinstance(item, dict)
                                else self.run_id,
                                "claimed_runner_id": item.get("runner_id") if isinstance(item, dict) else None,
                                "claimed_at": item.get("claimed_at") if isinstance(item, dict) else None,
                                "pull_mode": str(mode or "all"),
                                "delivery_id": item.get("delivery_id") if isinstance(item, dict) else None,
                                "lease_expires_at": item.get("lease_expires_at")
                                if isinstance(item, dict)
                                else None,
                            },
                        },
                    )
            except Exception as exc:
                self.ap.logger.warning(
                    f"Failed to write steering injection audit for run {self.run_id}: {exc}",
                    exc_info=True,
                )
        return {"items": items}

    async def steering_ack(self, delivery_ids: list[str]) -> dict[str, typing.Any]:
        if not isinstance(delivery_ids, list):
            raise HostAPIError("delivery_ids must be a list")
        normalized = [str(item) for item in delivery_ids if item]
        if not normalized:
            return {"acknowledged": [], "unknown": []}
        session = await self._require_session("Steering acknowledge", "steering_ack", allow_persistent=True)
        session_registry = get_session_registry()
        store = EventLogStore(self.ap.persistence_mgr.get_db_engine())
        authorization = _get_run_authorization(session)
        try:
            acknowledged = await store.acknowledge_steering_deliveries(
                normalized,
                run_id=self.run_id,
                conversation_id=authorization.get("conversation_id"),
                workspace_id=authorization.get("workspace_id"),
            )
        except Exception as exc:
            raise HostAPIError(f"Steering acknowledgement persistence failed: {exc}") from exc
        await session_registry.ack_steering(self.run_id, acknowledged)
        unknown = sorted(set(normalized) - set(acknowledged))
        if acknowledged:
            try:
                await store.append_event(
                    event_id=None,
                    event_type="steering.acknowledged",
                    source="runner",
                    bot_id=None,
                    workspace_id=None,
                    conversation_id=None,
                    thread_id=None,
                    actor_type=None,
                    actor_id=None,
                    actor_name=None,
                    subject_type=None,
                    subject_id=None,
                    input_summary=f"acknowledged {len(acknowledged)} steering input(s)",
                    run_id=self.run_id,
                    runner_id=session.get("runner_id") if isinstance(session, dict) else None,
                    metadata={"steering": {"status": "acknowledged", "delivery_ids": acknowledged}},
                )
            except Exception as exc:
                self.ap.logger.warning(
                    f"Failed to write steering acknowledgement audit for run {self.run_id}: {exc}",
                    exc_info=True,
                )
        return {"acknowledged": acknowledged, "unknown": unknown}

    # ------------------------------------------------------------------
    # Knowledge / rerank
    # ------------------------------------------------------------------
    async def retrieve_knowledge(
        self,
        kb_id: str,
        query_text: str,
        top_k: int = 5,
        filters: dict[str, typing.Any] | None = None,
    ) -> list[dict[str, typing.Any]]:
        await self._validate_resource("knowledge_base", kb_id, "retrieve")
        session = await self._session()
        if session is not None:
            session = await self._require_session("Retrieve knowledge")
        execution_context = await self._execution_context(session)
        query = None
        if session is not None:
            query = await self._run_query(session)
        else:
            query = await self._run_query()
        try:
            kb = await self.ap.rag_mgr.get_knowledge_base_by_uuid(execution_context, kb_id)
        except Exception as exc:
            raise HostAPIError(f"Knowledge base {kb_id} lookup failed: {exc}") from exc
        if not kb:
            raise HostAPIError(f"Knowledge base {kb_id} not found")
        try:
            settings: dict[str, typing.Any] = {"top_k": top_k, "filters": filters or {}}
            if query is not None:
                session_obj = getattr(query, "session", None)
                if session_obj is not None:
                    launcher_type = getattr(session_obj.launcher_type, "value", session_obj.launcher_type)
                    settings.update(
                        {
                            "session_name": f"{launcher_type}_{session_obj.launcher_id}",
                            "bot_uuid": query.bot_uuid or "",
                            "sender_id": str(query.sender_id),
                        }
                    )
            from langbot.pkg.telemetry import features as telemetry_features

            telemetry_features.increment(self.ap, "kb", "retrievals", query=query, execution_id=self.run_id)
            from langbot.pkg.pipeline.activity import activity_enabled, notify_activity

            if activity_enabled(query, "knowledge"):
                await notify_activity(
                    self.ap,
                    query,
                    "knowledge",
                    kb.get_name(),
                    source="plugin",
                    source_name=kb.get_knowledge_engine_plugin_id(),
                )
            entries = await kb.retrieve(execution_context, query_text, settings=settings)
            return [entry.model_dump(mode="json") for entry in entries]
        except HostAPIError:
            raise
        except Exception as exc:
            self.ap.logger.warning(
                f"Knowledge base retrieval failed: kb={kb_id} "
                f"engine={kb.get_knowledge_engine_plugin_id()} {type(exc).__name__}: {exc}"
            )
            raise HostAPIError(f"Knowledge base retrieval failed: {type(exc).__name__}: {exc}") from exc

    async def invoke_rerank(
        self,
        rerank_model_uuid: str,
        query: str,
        documents: list[str],
        top_k: int | None = None,
        extra_args: dict[str, typing.Any] | None = None,
        timeout: float = 30.0,
    ) -> list[dict[str, typing.Any]]:
        await self._validate_resource("model", rerank_model_uuid, "rerank")
        execution_context = await self._execution_context()
        try:
            rerank_model = await host_services.capabilities.rerank_model(
                self.ap, execution_context, rerank_model_uuid
            )
        except Exception as exc:
            raise HostAPIError(str(exc)) from exc
        try:
            return await self._run_with_timeout(
                host_services.capabilities.invoke_rerank(
                    execution_context,
                    rerank_model,
                    query,
                    documents,
                    top_k=top_k,
                    extra_args=extra_args or {},
                ),
                default=30.0,
                requested=timeout,
            )
        except HostAPIError:
            raise
        except Exception as exc:
            raise HostAPIError(f"Rerank failed: {type(exc).__name__}: {exc}") from exc

    # ------------------------------------------------------------------
    # Box / files / input attachments
    # ------------------------------------------------------------------
    def _box_runner(self) -> RunnerBoxService:
        box_service = getattr(self.ap, "box_service", None)
        if box_service is None:
            raise HostAPIUnavailableError("Box service is unavailable")
        return RunnerBoxService(box_service)

    async def get_box_status(self) -> BoxStatus:
        session = await self._require_session("Box API", "box")
        execution_context = await self._execution_context(session)
        service = self._box_runner()
        try:
            status = await service.status(execution_context)
        except HostAPIError:
            raise
        except Exception as exc:
            raise HostAPIError(f"Box status failed: {exc}") from exc
        return BoxStatus.model_validate(status)

    async def list_boxes(self) -> list[BoxSession]:
        session = await self._require_session("Box API", "box")
        execution_context = await self._execution_context(session)
        query = await self._run_query(session)
        service = self._box_runner()
        try:
            sessions = await service.sessions(execution_context, query)
        except Exception as exc:
            raise HostAPIError(f"Box list failed: {exc}") from exc
        return [BoxSession.model_validate(item) for item in sessions]

    async def acquire_box(self, reuse_key: str, options: dict[str, typing.Any] | None = None) -> BoxSession:
        session = await self._require_session("Box API", "box")
        execution_context = await self._execution_context(session)
        query = await self._run_query(session)
        service = self._box_runner()
        try:
            result = await service.acquire(
                execution_context,
                {"reuse_key": reuse_key, "options": options or {}},
                query,
            )
        except Exception as exc:
            raise HostAPIError(f"Box acquire failed: {exc}") from exc
        return BoxSession.model_validate(result)

    async def bind_box(self, box_id: str) -> BoxBinding:
        session = await self._require_session("Box API", "box")
        execution_context = await self._execution_context(session)
        query = await self._run_query(session)
        service = self._box_runner()
        try:
            result = await service.bind(execution_context, query, self.run_id, box_id)
        except PermissionError:
            raise
        except Exception as exc:
            raise HostAPIError(f"Box bind failed: {exc}") from exc
        return BoxBinding.model_validate(result)

    async def import_box_attachments(
        self, attachment_ids: list[str] | None = None
    ) -> list[BoxFile]:
        session = await self._require_session("Box API", "box")
        query = await self._run_query(session)
        service = self._box_runner()
        try:
            result = await service.import_attachments(query, attachment_ids)
        except Exception as exc:
            raise HostAPIError(f"Box attachment import failed: {exc}") from exc
        return [BoxFile.model_validate(item) for item in result.get("items", [])]

    async def export_box_files(self, paths: list[str]) -> list[BoxFile]:
        session = await self._require_session("Box API", "box")
        query = await self._run_query(session)
        service = self._box_runner()
        try:
            result = await service.export_files(query, paths)
        except PermissionError:
            raise
        except Exception:
            # BoxExportError already carries the LANGBOT_EXPORT_V1 diagnostics
            # frame expected by LocalAgent's box exporter.
            raise
        return [
            BoxFile.model_validate({**item, "warning": result.get("warning")})
            for item in result.get("items", [])
        ]

    async def read_run_file(
        self,
        file_id: str,
        *,
        mode: str = "auto",
        offset: int = 0,
        max_chars: int = 8192,
        page_start: int = 1,
        page_end: int | None = None,
    ) -> list[dict[str, typing.Any]]:
        session = await self._require_session("Box API")
        self._require_run_file_access(session)
        query = await self._run_query(session)
        outputs_for(query, run_id=self.run_id)
        try:
            result = await read_run_file(
                self.ap,
                query,
                file_id,
                mode=mode,
                offset=offset,
                max_chars=max_chars,
                page_start=page_start,
                page_end=page_end,
            )
        except HostAPIError:
            raise
        except Exception as exc:
            raise HostAPIError(f"Run file read failed: {exc}") from exc
        return result["contents"]

    async def commit_run_files(self, file_ids: list[str]) -> list[BoxFile]:
        session = await self._require_session("Box API")
        self._require_run_file_access(session)
        query = await self._run_query(session)
        outputs_for(query, run_id=self.run_id)
        try:
            result = await commit_run_files(self.ap, query, file_ids)
        except Exception as exc:
            raise HostAPIError(f"Run file commit failed: {exc}") from exc
        return [BoxFile.model_validate(item) for item in result.get("items", [])]

    @staticmethod
    def _require_run_file_access(session: typing.Mapping[str, typing.Any]) -> None:
        allowed = _get_run_authorization(session).get("available_apis", {})
        if not (allowed.get("run_outputs") or allowed.get("box")):
            raise HostAPIPermissionDenied("Run file access not authorized")

    async def register_run_output(
        self,
        filename: str,
        content: bytes,
        *,
        mime_type: str,
        upload_id: str,
    ) -> BoxFile:
        session = await self._require_session("Box API", "run_outputs")
        if not isinstance(content, bytes) or len(content) > 10 * 1024 * 1024:
            raise ValueError("Run output must be bytes within 10 MiB")
        query = await self._run_query(session)
        encoded = base64.b64encode(content).decode("ascii")
        try:
            result = await register_run_output(
                self.ap, query, self.run_id, filename, encoded, mime_type, upload_id
            )
        except Exception:
            raise
        return BoxFile.model_validate(result["file"])

    async def reply_files(self, file_ids: list[str]) -> typing.Any:
        session = await self._require_session("Box API")
        query = await self._run_query(session)
        output_lock = outputs_for(query, run_id=self.run_id).lock
        await output_lock.acquire()
        try:
            files = await exported_message(self.ap, query, file_ids)
            tool_name, parameters, message = resolve_platform_api_call(
                session,
                None,
                "send_message",
                {"message": files.model_dump(mode="json")},
                "event_reply",
            )
            await self._validate_resource("tool", tool_name, "call")
            self._frozen_tool_source(session, tool_name)
            execution_context = await self._execution_context(session)
            result = await execute_platform_tool(
                self.ap,
                execution_context,
                session,
                tool_name,
                parameters,
                message_chain=message,
                before_delivery=partial(authorize_output_delivery, self.ap, query),
            )
            mark_exported_files(query, file_ids)
            return host_services.capabilities.plain(result)
        except (HostAPIPermissionDenied, PermissionError):
            raise
        except Exception as exc:
            raise HostAPIError(f"File reply failed: {exc}") from exc
        finally:
            output_lock.release()

    async def read_input_attachment(self, ref: str) -> InputAttachmentData:
        session = await self._require_session("Input attachment", "input_attachments")
        query = await self._run_query(session)
        result = await host_services.read_input_attachment_for_run(
            self.ap, self.run_id, session, query, {"ref": ref}, render=False
        )
        return InputAttachmentData(
            ref=str(result.get("ref") or ref),
            name=result.get("name"),
            mime_type=result.get("mime_type"),
            data=base64.b64decode(result["content"]),
        )

    async def read_input_attachment_chunk(
        self, ref: str, offset: int = 0, length: int = 4 * 1024 * 1024
    ) -> InputAttachmentChunk:
        session = await self._require_session("Input attachment", "input_attachment_chunks")
        query = await self._run_query(session)
        result = await host_services.read_input_attachment_for_run(
            self.ap,
            self.run_id,
            session,
            query,
            {"ref": ref, "offset": offset, "length": length},
            render=False,
        )
        try:
            chunk = InputAttachmentChunk(
                ref=str(result.get("ref") or ref),
                name=result.get("name"),
                mime_type=result.get("mime_type"),
                size=result["size"],
                offset=result["offset"],
                data=base64.b64decode(result["content"]),
            )
            if (
                chunk.offset != offset
                or chunk.offset + len(chunk.data) > chunk.size
                or (not chunk.data and not chunk.is_last)
            ):
                raise ValueError("inconsistent chunk")
        except (KeyError, TypeError, ValueError) as exc:
            raise HostAPIError("Input attachment returned an invalid chunk") from exc
        return chunk

    async def read_input_attachment_content(
        self,
        ref: str,
        *,
        mode: str = "auto",
        offset: int = 0,
        max_chars: int = 8192,
        page_start: int = 1,
        page_end: int | None = None,
    ) -> list[dict[str, typing.Any]]:
        session = await self._require_session("Input attachment", "input_attachments")
        query = await self._run_query(session)
        result = await host_services.read_input_attachment_for_run(
            self.ap,
            self.run_id,
            session,
            query,
            {
                "ref": ref,
                "mode": mode,
                "offset": offset,
                "max_chars": max_chars,
                "page_start": page_start,
                "page_end": page_end,
            },
            render=True,
        )
        return result["contents"]


class _WorkspaceProxy:
    """Run-granted workspace operations without a plugin installation."""

    def __init__(self, host: NativeHostAPI):
        self._host = host

    async def _request_context(
        self, session: typing.Mapping[str, typing.Any]
    ) -> tuple[RequestContext, frozenset[str]]:
        execution_context = await self._host._execution_context(session)
        authorization = session.get("authorization") or {}
        frozen = [
            item
            for item in authorization.get("workspace_operations") or []
            if isinstance(item, dict) and item.get("id")
        ]
        allowed = frozenset(str(item["id"]) for item in frozen)
        operations = getattr(getattr(self._host.ap, "application_api", None), "_operations", {}) or {}
        permissions: set[str] = set()
        for operation_id in allowed:
            spec = operations.get(operation_id)
            permission = getattr(spec, "permission", None)
            if permission:
                permissions.add(permission)
        context = RequestContext(
            instance_uuid=execution_context.instance_uuid,
            placement_generation=execution_context.placement_generation,
            request_id=str(uuid.uuid4()),
            auth_type="agent_run",
            principal=PrincipalContext(
                PrincipalType.PROCESSOR,
                run_id=self._host.run_id,
                processor_kind=authorization.get("processor_type"),
                processor_uuid=authorization.get("processor_id"),
                trigger_actor=authorization.get("trigger_actor"),
            ),
            workspace=WorkspaceContext(
                execution_context.workspace_uuid, None, None, frozenset(permissions)
            ),
            allowed_operation_ids=allowed,
        )
        return context, allowed

    async def call(
        self,
        operation_id: str,
        _timeout: float | None = None,
        **arguments: typing.Any,
    ) -> dict[str, typing.Any]:
        session = await self._host._require_session("Workspace operation")
        context, allowed = await self._request_context(session)
        if operation_id not in allowed:
            return {
                "ok": False,
                "error": {
                    "code": "permission_denied",
                    "message": "Workspace operation has not been granted for this agent run",
                },
            }
        from langbot.pkg.api.application.granted_operations import call as call_operation

        return await call_operation(
            self._host.ap,
            context,
            operation_id,
            arguments,
            consumer="processor",
            granted=allowed,
        )

    async def call_selected(
        self, operation_id: str, arguments: dict[str, typing.Any]
    ) -> dict[str, typing.Any]:
        return await self.call(operation_id, **dict(arguments or {}))

    async def list(self) -> dict[str, typing.Any]:
        session = await self._host._require_session("Workspace operation")
        context, allowed = await self._request_context(session)
        from langbot.pkg.api.application.granted_operations import domains, list_granted

        operations = list_granted(self._host.ap, context, consumer="processor", granted=allowed)
        return {
            "operations": [operation.as_dict() for operation in operations],
            "domains": domains(operations),
        }


def _is_deadline_error(error: BaseException) -> bool:
    return getattr(error, "code", None) == "deadline_exceeded"


def build_host_api(
    ap: typing.Any,
    ctx: RunnerContext | dict[str, typing.Any],
    *,
    execution_context: ExecutionContext | None = None,
) -> NativeHostAPI:
    """Create the run-scoped Host API used by the built-in Runner."""
    return NativeHostAPI(ap, ctx, execution_context=execution_context)
