"""Native Local Agent runner running inside the kb-next core process.

Ported from LocalAgent 0.2.22 ``components/runner/default.py``. The plugin
``Runner`` base class and the Plugin Runtime result queue are removed: the
runner is constructed with the core ``ap`` (or an injected host API factory)
and yields protocol dictionaries directly to ``RunnerInvoker``.

Supports:
- Model fallback (primary + fallbacks)
- Streaming and non-streaming
- Tool calling loop with max iterations
- Host-authorized tools and knowledge retrieval
- Protocol v1 RunnerResult output (same frame shapes as LocalAgent)
"""

from __future__ import annotations

import asyncio
import logging
import time
import typing
from contextlib import aclosing
from typing import Any, AsyncGenerator

from langbot_plugin.api.entities.builtin.provider.message import Message
from langbot_plugin.api.entities.builtin.runner import RunnerContext, RunnerResult

from . import perf
from .config import get_run_timeout_seconds
from .loop import AgentLoop
from .model_calling import is_deadline_exceeded_error
from .run_assembly import NO_AUTHORIZED_MODEL_MESSAGE, AgentRunAssembler, NoAuthorizedModelError
from .types import AgentLoopEvent, AgentLoopEventType

logger = logging.getLogger(__name__)

CANCELLED_ERROR = "Run cancellation requested"
CANCELLED_CODE = "cancelled"
TIMEOUT_ERROR = "Agent run timed out"
TIMEOUT_CODE = "runner.timeout"
INTERRUPT_CHECK_INTERVAL_SECONDS = 0.5


class RunCancelledError(Exception):
    """Raised internally when Host marks the run cancelled."""


class RunDeadline:
    """Wall-clock deadline shared by assembly, model calls, and tool calls."""

    def __init__(self, timeout_seconds: float, runtime: Any = None):
        self.timeout_seconds = max(0.001, float(timeout_seconds))
        self._deadline = time.monotonic() + self.timeout_seconds
        self._runtime = runtime
        self._initial_host_deadline = getattr(runtime, "deadline_at", None)

    def remaining(self) -> float:
        extension = 0.0
        current_host_deadline = getattr(self._runtime, "deadline_at", None)
        if self._initial_host_deadline is not None and current_host_deadline is not None:
            extension = float(current_host_deadline) - float(self._initial_host_deadline)
        return max(0.0, self._deadline + extension - time.monotonic())


class RunInterruptChecker:
    """Poll Host run ledger for cooperative cancellation requests."""

    def __init__(
        self,
        api: Any,
        ctx: RunnerContext,
        *,
        interval_seconds: float = INTERRUPT_CHECK_INTERVAL_SECONDS,
    ):
        self.api = api
        self.ctx = ctx
        self.interval_seconds = max(0.1, interval_seconds)
        self._check_generation = 0
        self._cancelled = asyncio.Event()
        self._check_lock = asyncio.Lock()
        self._watch_lock = asyncio.Lock()
        self._watcher: asyncio.Task | None = None
        available_apis = getattr(getattr(ctx, "context", None), "available_apis", None)
        self.available = bool(getattr(available_apis, "run_get", False)) and callable(getattr(api, "run_get", None))

    async def is_cancelled(self, *, force: bool = False, coalesce: bool = False) -> bool:
        if self._cancelled.is_set():
            return True
        if not self.available:
            return False
        # Hot-path checks never wait for a ledger call already in flight.
        if not force:
            return self._cancelled.is_set()
        if coalesce:
            async with self._watch_lock:
                if self._check_lock.locked():
                    # The watcher can await a fresh boundary without issuing another poll.
                    generation = self._check_generation
                    async with self._check_lock:
                        if generation != self._check_generation:
                            return self._cancelled.is_set()
                if self._cancelled.is_set():
                    return True
                with perf.span("agent.cancel_poll", run_id=self.ctx.run_id, operation="watcher"):
                    return await self._poll()
        async with self._check_lock:
            if self._cancelled.is_set():
                return True
            # A fresh boundary must not wait for an older background snapshot.
            with perf.span("agent.cancel_poll", run_id=self.ctx.run_id, operation="boundary"):
                return await self._poll()

    async def _poll(self) -> bool:
        started = perf.start()
        request = asyncio.ensure_future(self.api.run_get(self.ctx.run_id))
        try:
            # wait_for can swallow cancellation when the call completes at
            # the same instant on Python 3.11. Keep task ownership explicit.
            done, _ = await asyncio.wait({request}, timeout=1.0)
            if not done:
                perf.record("agent.cancel_timeout", started, run_id=self.ctx.run_id, outcome="timeout")
                return self._cancelled.is_set()
            run = request.result()
            self._check_generation += 1
            if _run_cancel_requested(run):
                self._cancelled.set()
        except Exception:
            perf.record("agent.cancel_failure", started, run_id=self.ctx.run_id, outcome="error")
            logger.debug("Failed to check AgentRun cancellation state", exc_info=True)
        finally:
            if not request.done():
                request.cancel()
            await asyncio.gather(request, return_exceptions=True)
        return self._cancelled.is_set()

    async def _watch(self):
        while not self._cancelled.is_set():
            await self.is_cancelled(force=True, coalesce=True)
            await asyncio.sleep(self.interval_seconds)

    async def __aenter__(self):
        if self.available:
            self._watcher = asyncio.create_task(self._watch())
        return self

    async def __aexit__(self, *args):
        if self._watcher is not None:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)
            self._watcher = None

    async def wait_for(self, awaitable: Any, *, deadline: RunDeadline | None = None) -> Any:
        """Wait for an awaitable while polling Host cancellation and run timeout."""
        if not self.available and deadline is None:
            return await awaitable

        task = asyncio.ensure_future(awaitable)
        cancellation = asyncio.create_task(self._cancelled.wait())
        temporary_watcher = asyncio.create_task(self._watch()) if self.available and self._watcher is None else None
        try:
            while True:
                if self._cancelled.is_set():
                    raise RunCancelledError(CANCELLED_ERROR)
                if task.done():
                    return task.result()
                remaining = deadline.remaining() if deadline else None
                if remaining is not None and remaining <= 0:
                    raise asyncio.TimeoutError(TIMEOUT_ERROR)
                await asyncio.wait(
                    {task, cancellation},
                    timeout=min(remaining, self.interval_seconds) if remaining is not None else None,
                    return_when=asyncio.FIRST_COMPLETED,
                )
        finally:
            pending = [task, cancellation] + ([temporary_watcher] if temporary_watcher else [])
            for future in pending:
                if not future.done():
                    future.cancel()
            await asyncio.gather(*pending, return_exceptions=True)


def _run_cancel_requested(run: Any) -> bool:
    if run is None:
        return False
    if isinstance(run, dict):
        return run.get("cancel_requested_at") is not None or run.get("status") == "cancelled"
    return getattr(run, "cancel_requested_at", None) is not None or getattr(run, "status", None) == "cancelled"


class NativeAgentRunner:
    """Built-in Runner for the product's primary Agent.

    ``invoke`` is the RunnerInvoker-facing entry point: it accepts a
    ``RunnerContextPayload`` (or a validated ``RunnerContext``) and yields raw
    protocol dictionaries. ``run`` keeps the LocalAgent ``RunnerResult`` stream
    for direct in-process callers and migrated LocalAgent tests.
    """

    def __init__(
        self,
        ap: Any = None,
        host_api_factory: typing.Callable[[Any, RunnerContext], Any] | None = None,
        *,
        host_api: Any = None,
    ):
        self.ap = ap
        self._host_api_factory = host_api_factory
        self._host_api_instance = host_api

    @staticmethod
    def _coerce_context(context: Any) -> RunnerContext:
        if isinstance(context, RunnerContext):
            return context
        if isinstance(context, dict):
            return RunnerContext.model_validate(context)
        if hasattr(context, "run_id") and hasattr(context, "config"):
            return context
        raise TypeError(f"Unsupported runner context type: {type(context)!r}")

    def _bind_api(self, ctx: RunnerContext, api: Any) -> None:
        try:
            if getattr(ctx, "_api", None) is None:
                ctx._api = api
        except Exception:
            logger.debug("Runner context does not accept an API binding", exc_info=True)

    def get_run_api(self, ctx: RunnerContext) -> Any:
        """Return the run-scoped Host API, building it on first use.

        Tests and integrations may inject ``host_api_factory`` or override this
        method directly. In production the factory is ``host_api.build_host_api``.
        """
        api = getattr(ctx, "_api", None)
        if api is not None:
            return api
        if self._host_api_instance is not None:
            api = self._host_api_instance
        elif self._host_api_factory is not None and not callable(self._host_api_factory):
            # An already-built host API instance may be passed in place of a factory.
            api = self._host_api_factory
        else:
            factory = self._host_api_factory
            if factory is None:
                from .host_api import build_host_api

                factory = build_host_api
            api = factory(self.ap, ctx)
        self._bind_api(ctx, api)
        return api

    async def invoke(self, context: Any) -> AsyncGenerator[dict[str, Any], None]:
        """Invoke the native runner and yield protocol-v1 result dictionaries."""
        ctx = self._coerce_context(context)
        api = self.get_run_api(ctx)
        self._bind_api(ctx, api)
        sequence = 0
        async with aclosing(self.run(ctx)) as stream:
            async for result in stream:
                result_sequence = getattr(result, "sequence", None)
                if isinstance(result_sequence, int) and result_sequence > 0:
                    sequence = result_sequence
                else:
                    sequence += 1
                frame = result.model_dump(mode="json")
                frame["sequence"] = sequence
                runtime = getattr(ctx, "runtime", None)
                if getattr(runtime, "idle_timeout", None) is not None:
                    frame["renewed_deadline_at"] = getattr(runtime, "deadline_at", None)
                yield frame

    async def run(self, ctx: RunnerContext) -> AsyncGenerator[RunnerResult, None]:
        ctx = self._coerce_context(ctx)
        api = self.get_run_api(ctx)
        self._bind_api(ctx, api)
        config = ctx.config if isinstance(ctx.config, dict) else {}
        timeout_seconds = get_run_timeout_seconds(config)
        deadline = RunDeadline(timeout_seconds, ctx.runtime) if timeout_seconds is not None else None
        loop = None

        async with RunInterruptChecker(api, ctx) as checker:
            try:
                if await checker.is_cancelled(force=True):
                    raise RunCancelledError(CANCELLED_ERROR)

                assembler = AgentRunAssembler(api, ctx)
                with perf.span("agent.assemble", run_id=ctx.run_id):
                    loop = await checker.wait_for(assembler.assemble(), deadline=deadline)
                if await checker.is_cancelled(force=True):
                    raise RunCancelledError(CANCELLED_ERROR)

                results = self._run_loop_stream(ctx.run_id, loop, checker)
                async with aclosing(_iterate_with_run_controls(results, checker, deadline)) as stream:
                    async for result in stream:
                        if assembler.box.binding is not None and result.type == "message.completed":
                            result.data["file_ids"] = assembler.box.file_ids
                        yield result
                        if _is_terminal_result(result):
                            return
            except NoAuthorizedModelError as exc:
                yield RunnerResult.run_failed(
                    ctx.run_id, error=str(exc) or NO_AUTHORIZED_MODEL_MESSAGE, code="runner.no_model"
                )
            except RunCancelledError:
                yield _cancelled_result(ctx.run_id, usage=loop.current_usage() if loop else None)
            except asyncio.TimeoutError:
                yield _timeout_result(ctx.run_id, usage=loop.current_usage() if loop else None)
            except Exception as exc:
                usage = loop.current_usage() if loop else None
                if is_deadline_exceeded_error(exc):
                    yield _timeout_result(ctx.run_id, usage=usage)
                    return
                message = "Agent run failed" if loop else "Agent run assembly failed"
                logger.exception(message)
                yield RunnerResult.run_failed(
                    ctx.run_id, error=str(exc) or message, code="runner.error", retryable=False, usage=usage
                )

    async def _run_loop_stream(
        self, run_id: str, loop: AgentLoop, interrupt_checker: RunInterruptChecker
    ) -> AsyncGenerator[RunnerResult, None]:
        """Translate loop events to the Host protocol and check cancellation before delivery."""
        final_message: Message | None = None
        async with aclosing(loop.run()) as owned_stream:
            async for event in owned_stream:
                if await interrupt_checker.is_cancelled():
                    raise RunCancelledError(CANCELLED_ERROR)

                result = self._loop_event_to_result(run_id, event, streaming=loop.streaming)
                if result is not None:
                    yield result
                    if result.type == "run.failed":
                        return
                    if await interrupt_checker.is_cancelled():
                        raise RunCancelledError(CANCELLED_ERROR)

                if (
                    event.type == AgentLoopEventType.MESSAGE_END
                    and event.message is not None
                    and event.message.role == "assistant"
                    and not event.message.tool_calls
                ):
                    final_message = event.message

                if event.type == AgentLoopEventType.AGENT_END:
                    if await interrupt_checker.is_cancelled(force=True):
                        raise RunCancelledError(CANCELLED_ERROR)
                    if final_message is not None:
                        yield RunnerResult.message_completed(run_id, final_message)
                    yield RunnerResult.run_completed(run_id, finish_reason="stop", usage=loop.current_usage())

    def _loop_event_to_result(
        self,
        run_id: str,
        event: AgentLoopEvent,
        *,
        streaming: bool,
    ) -> RunnerResult | None:
        if event.type == AgentLoopEventType.MESSAGE_UPDATE and streaming and event.chunk is not None:
            return RunnerResult.message_delta(run_id, event.chunk)

        if event.type == AgentLoopEventType.TOOL_EXECUTION_START and event.tool_call_id and event.tool_name:
            return RunnerResult.tool_call_started(
                run_id,
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                parameters=event.parameters,
            )

        if event.type == AgentLoopEventType.TOOL_EXECUTION_END and event.tool_call_id and event.tool_name:
            return RunnerResult.tool_call_completed(
                run_id,
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                result=_tool_event_result_payload(event.result),
                error=event.error,
            )

        if event.type == AgentLoopEventType.RUN_FAILED:
            return RunnerResult.run_failed(
                run_id,
                error=event.error or "Agent loop failed",
                code=event.code or "runner.error",
                retryable=event.retryable,
                usage=event.usage,
            )

        return None


def _tool_event_result_payload(result: Any) -> dict[str, Any] | None:
    if result is None or isinstance(result, dict):
        return result
    return {"value": result}


async def _iterate_with_run_controls(
    results: AsyncGenerator[RunnerResult, None],
    interrupt_checker: RunInterruptChecker,
    deadline: RunDeadline | None,
) -> AsyncGenerator[RunnerResult, None]:
    iterator = results.__aiter__()
    try:
        while True:
            try:
                yield await interrupt_checker.wait_for(iterator.__anext__(), deadline=deadline)
            except StopAsyncIteration:
                return
    except BaseException:
        await iterator.aclose()
        raise


def _cancelled_result(run_id: str, usage: dict[str, Any] | None = None) -> RunnerResult:
    return RunnerResult.run_failed(
        run_id,
        error=CANCELLED_ERROR,
        code=CANCELLED_CODE,
        retryable=False,
        usage=usage,
    )


def _timeout_result(run_id: str, usage: dict[str, Any] | None = None) -> RunnerResult:
    return RunnerResult.run_failed(
        run_id,
        error=TIMEOUT_ERROR,
        code=TIMEOUT_CODE,
        retryable=True,
        usage=usage,
    )


def _is_terminal_result(result: RunnerResult) -> bool:
    result_type = getattr(result.type, "value", result.type)
    return result_type in {"run.failed", "run.completed"}


__all__ = [
    "CANCELLED_CODE",
    "CANCELLED_ERROR",
    "NativeAgentRunner",
    "RunCancelledError",
    "RunDeadline",
    "RunInterruptChecker",
    "TIMEOUT_CODE",
    "TIMEOUT_ERROR",
]
