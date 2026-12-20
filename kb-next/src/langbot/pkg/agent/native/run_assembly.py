"""Run-scoped capability assembly for the local-agent runner."""

from __future__ import annotations

import typing
from typing import Any

from langbot_plugin.api.entities.builtin.resource.tool import LLMTool
from langbot_plugin.api.entities.builtin.runner import RunnerContext

from .box import SANDBOX_TOOLS, LocalAgentBox
from .config import (
    get_max_tool_iterations,
    get_max_tool_result_chars,
    get_remove_think,
    get_tool_execution_mode,
    model_reasoning_levels,
    parse_model_config,
)
from .context_pipeline import (
    ContextAssembler,
    ContextBudget,
    ContextCompactor,
    HostContextTokenCounter,
    LLMContextSummarizer,
)
from .loop import AgentLoop
from .model_adapter import LangBotModelAdapter
from .model_calling import build_llm_tools
from .tool_adapter import LangBotContextHooks, LangBotSteeringPuller, LangBotToolExecutor
from .workspace_tools import WorkspaceToolsManager

NO_AUTHORIZED_MODEL_MESSAGE = (
    "No available model for local-agent: the configured model is missing, deleted or temporarily "
    "unavailable. Check the model selection in this pipeline's Agent settings."
)


class NoAuthorizedModelError(Exception):
    """Raised when no configured model is available for this run."""


_READER_DESCRIPTIONS = {
    "langbot_read_input_attachment": (
        "Read a current input attachment by ref. Auto returns bounded text or a structured image; "
        "PDF defaults to text. Use native for PDF visual content with a supporting model. Text offsets "
        "are Unicode characters; use next_offset to continue. At most ten PDF pages per call. "
        "Page rendering is unavailable."
    ),
    "langbot_read_run_file": (
        "Read a file ID returned by this run's sandbox export. Auto returns bounded text or a structured image; "
        "PDF defaults to text. Use native for PDF visual content with a supporting model. Text offsets "
        "are Unicode characters; use next_offset to continue. At most ten PDF pages per call. "
        "Page rendering is unavailable."
    ),
}


def _reader_parameters(ref_field: str) -> dict[str, typing.Any]:
    properties: dict[str, typing.Any] = {
        ref_field: {"type": "string"},
        "mode": {"type": "string", "enum": ["auto", "text", "native", "pages"], "default": "auto"},
        "offset": {"type": "integer", "minimum": 0, "default": 0},
        "max_chars": {"type": "integer", "minimum": 1, "maximum": 16384, "default": 8192},
        "page_start": {"type": "integer", "minimum": 1, "default": 1},
        "page_end": {"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}], "default": None},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": [ref_field],
    }


def _reader_arguments(ref_field: str, arguments: dict[str, typing.Any]) -> dict[str, typing.Any]:
    return {
        ref_field: arguments[ref_field],
        "mode": arguments.get("mode", "auto"),
        "offset": arguments.get("offset", 0),
        "max_chars": arguments.get("max_chars", 8192),
        "page_start": arguments.get("page_start", 1),
        "page_end": arguments.get("page_end"),
    }


class _RunReaderTools:
    """Same-process equivalent of the SDK run-scoped reader tools.

    Only the two reader tools used by the runner are exposed, and they call the
    native host API directly instead of constructing a Plugin Runtime proxy.
    """

    def __init__(self, api: Any, ctx: RunnerContext):
        self.api = api
        self.ctx = ctx

    def reader_specs(self, *, box_enabled: bool) -> list[dict[str, typing.Any]]:
        capabilities = getattr(getattr(self.ctx, "context", None), "available_apis", None)
        specs: list[dict[str, typing.Any]] = []
        if getattr(capabilities, "input_attachments", False) and self.ctx.input.attachments:
            specs.append(
                {
                    "name": "langbot_read_input_attachment",
                    "description": _READER_DESCRIPTIONS["langbot_read_input_attachment"],
                    "inputSchema": _reader_parameters("ref"),
                }
            )
        if getattr(capabilities, "box", False) and box_enabled:
            specs.append(
                {
                    "name": "langbot_read_run_file",
                    "description": _READER_DESCRIPTIONS["langbot_read_run_file"],
                    "inputSchema": _reader_parameters("file_id"),
                }
            )
        return specs

    async def call_tool(self, name: str, arguments: dict[str, typing.Any]) -> typing.Any:
        if name == "langbot_read_input_attachment":
            return await self.api.read_input_attachment_content(**_reader_arguments("ref", arguments))
        if name == "langbot_read_run_file":
            return await self.api.read_run_file(**_reader_arguments("file_id", arguments))
        raise ValueError(f"Unknown LangBot external tool: {name}")


class AgentRunAssembler:
    """Build one executable loop from the resources granted to this run."""

    def __init__(self, api: Any, ctx: RunnerContext):
        self.api = api
        self.ctx = ctx
        self.box = LocalAgentBox(ctx, api)

    async def assemble(self) -> AgentLoop:
        model_ids = self._resolve_model_ids()
        if not model_ids:
            raise NoAuthorizedModelError(NO_AUTHORIZED_MODEL_MESSAGE)

        allowed_tools = {tool.tool_name for tool in self.api.get_allowed_tools()}
        box = self.box if self.box.needed(allowed_tools) else None
        if box is None:
            allowed_tools -= SANDBOX_TOOLS
        elif self.ctx.input.attachments:
            await box.prepare()
        input_tools = _RunReaderTools(self.api, self.ctx)
        readers = input_tools.reader_specs(box_enabled=bool(self.ctx.config.get("box-enabled", True)))
        allowed_tools.difference_update(tool["name"] for tool in readers)

        max_tool_iterations = get_max_tool_iterations(self.ctx.config)
        max_tool_result_chars = get_max_tool_result_chars(self.ctx.config)
        tool_execution_mode = get_tool_execution_mode(self.ctx.config)
        remove_think = get_remove_think(self.ctx.config)
        workspace_manager = await WorkspaceToolsManager.discover(self.api, self.ctx)
        workspace_manager.resolve_conflicts(allowed_tools)

        tools = await self._build_tools(allowed_tools)
        tools.extend(workspace_manager.tools)
        all_allowed_tools = allowed_tools | workspace_manager._tool_names
        local_tools = {}

        def reader(name):
            async def read(**arguments):
                return await input_tools.call_tool(name, arguments)

            return read

        for spec in readers:
            read = reader(spec["name"])
            tools.append(
                LLMTool(
                    name=spec["name"],
                    human_desc=spec["description"],
                    description=spec["description"],
                    parameters=spec["inputSchema"],
                    func=read,
                )
            )
            all_allowed_tools.add(spec["name"])
            local_tools[spec["name"]] = read

        tool_executor = LangBotToolExecutor(
            box or self.api,
            all_allowed_tools,
            max_result_chars=max_tool_result_chars,
            workspace_manager=workspace_manager,
        )
        tool_executor.local_tools.update(local_tools)
        if box:
            box.install_tool(tools, tool_executor)

        # Resolve only attempted models, after all request-level tool schemas are known.
        levels = model_reasoning_levels(self.ctx.config)
        contexts = self.ctx.runtime.metadata.get("model_contexts") or {}

        def model_context(model_id: str) -> ContextCompactor:
            hints = contexts.get(model_id, {})
            level = levels.get(model_id, "provider_default")
            funcs = [] if hints.get("supports_tools") is False else tools
            return ContextCompactor(
                ContextBudget.from_context(self.ctx, hints),
                summarizer=LLMContextSummarizer(self.api, model_id, remove_think=remove_think, reasoning_level=level),
                token_counter=HostContextTokenCounter(self.api, model_id, funcs, reasoning_level=level),
            )

        primary = model_context(model_ids[0])
        source = ContextAssembler(
            self.api,
            self.ctx,
            budget=primary.budget,
            workspace_manager=workspace_manager,
        )
        initial_frame = await source.load_frame()

        return AgentLoop(
            model_ids=model_ids,
            model_adapter=LangBotModelAdapter(self.api, remove_think=remove_think, reasoning_levels=levels),
            # The model hook budgets the original frame on the first attempt and on fallback.
            messages=[],
            tools=tools,
            tool_executor=tool_executor,
            hooks=LangBotContextHooks(
                primary,
                steering_puller=LangBotSteeringPuller(self.api),
                fallback_context=model_context,
                initial_frame=initial_frame,
                store_checkpoint=source.store_checkpoint,
            ),
            streaming=self._streaming_supported(),
            max_tool_iterations=max_tool_iterations,
            tool_execution_mode=tool_execution_mode,
        )

    def _resolve_model_ids(self) -> list[str]:
        allowed_model_ids = {model.model_id for model in self.api.get_allowed_models()}
        return parse_model_config(self.ctx.config.get("model"), allowed_model_ids)

    def _streaming_supported(self) -> bool:
        metadata = getattr(self.ctx.runtime, "metadata", {}) or {}
        if not isinstance(metadata, dict):
            runtime_supported = True
        else:
            runtime_supported = bool(metadata.get("streaming_supported", True))
        delivery = getattr(self.ctx, "delivery", None)
        delivery_supported = bool(getattr(delivery, "supports_streaming", False))
        return runtime_supported and delivery_supported

    async def _build_tools(self, allowed_tools: set[str]) -> list[LLMTool]:
        resources = getattr(self.ctx, "resources", None)
        tool_resources = getattr(resources, "tools", None) if resources else None
        return await build_llm_tools(self.api, allowed_tools, tool_resources)


__all__ = ["AgentRunAssembler", "NoAuthorizedModelError"]
