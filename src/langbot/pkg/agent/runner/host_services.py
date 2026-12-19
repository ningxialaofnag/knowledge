"""Host-service adapters shared by the native Host API and plugin actions.

The native Agent runner runs inside the Core process and must reach the same
services and authorization rules as the Plugin Runtime action handlers.  This
module holds the parts that can be expressed without an ``ActionResponse`` or
an RPC envelope: model invocation, token counting, run-query construction and
input-attachment reads.  Plugin action handlers keep owning their transport
validation; the native API calls these functions directly.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import dataclasses
import mimetypes
import typing
import uuid

from langbot_plugin.api.entities.builtin.pipeline import query as pipeline_query
from langbot_plugin.api.entities.builtin.provider import message as provider_message
from langbot_plugin.api.entities.builtin.resource import tool as resource_tool

from ...api.application import capabilities
from ...api.context import ExecutionContext, PrincipalContext, PrincipalType
from ...box.runner import input_files
from ...i18n import t
from ...platform.image_urls import refresh_model_images
from ...provider.modelmgr import requester as model_requester
from ...provider.modelmgr.reasoning import model_with_reasoning_level
from ...storage.artifact_reader import read_artifact_content
from . import input_media, input_spool

MAX_TOKEN_HISTORY_MESSAGES = 1024


class HostAPIError(RuntimeError):
    """A Host capability failed for a reason other than authorization."""


class HostAPIUnavailableError(HostAPIError):
    """The Host does not provide the requested capability for this run."""


class HostAPIPermissionDenied(PermissionError):
    """The run's frozen grants do not authorize this Host API call."""


class HostAPIDeadlineExceeded(HostAPIError):
    """The run deadline expired before the Host API call completed."""

    code = 'deadline_exceeded'


def pop_query_llm_usage(query: typing.Any) -> dict[str, typing.Any] | None:
    """Read provider usage stashed on a Query by RuntimeProvider."""
    if query is None or not getattr(query, 'variables', None):
        return None
    usage = query.variables.pop(model_requester.LLM_USAGE_QUERY_VARIABLE, None)
    if usage is None:
        return None
    if isinstance(usage, dict):
        return dict(usage)
    return None


def llm_tool_objects(funcs: typing.Iterable[typing.Any] | None) -> list[resource_tool.LLMTool]:
    """Rebuild LLMTool objects from serialized funcs or keep existing ones."""

    async def _placeholder_func(**kwargs):
        pass

    tools: list[resource_tool.LLMTool] = []
    for func in funcs or []:
        if isinstance(func, resource_tool.LLMTool):
            tools.append(func)
        elif isinstance(func, dict):
            tools.append(resource_tool.LLMTool.model_validate({**func, 'func': _placeholder_func}))
        else:
            tools.append(func)
    return tools


def build_run_query(execution_context: ExecutionContext) -> pipeline_query.Query:
    """Create the minimum Query view required by model providers and tools."""
    query_uuid = str(uuid.uuid4())
    query = pipeline_query.Query.model_construct(
        instance_uuid=execution_context.instance_uuid,
        workspace_uuid=execution_context.workspace_uuid,
        placement_generation=execution_context.placement_generation,
        query_id=-1,
        query_uuid=query_uuid,
        bot_uuid=execution_context.bot_uuid,
        pipeline_uuid=execution_context.pipeline_uuid,
        variables={},
        resp_messages=[],
        resp_message_chain=None,
    )
    object.__setattr__(query, '_execution_context', execution_context)
    return query


def bind_run_query(
    query: typing.Any,
    session: typing.Mapping[str, typing.Any] | None,
    execution_context: ExecutionContext,
) -> typing.Any:
    """Attach the trusted run scope to a Host Query."""
    attached = getattr(query, '_execution_context', None)
    if not isinstance(attached, ExecutionContext):
        object.__setattr__(query, '_execution_context', execution_context)
    elif (
        attached.instance_uuid,
        attached.workspace_uuid,
        attached.placement_generation,
    ) != (
        execution_context.instance_uuid,
        execution_context.workspace_uuid,
        execution_context.placement_generation,
    ):
        raise ValueError('Run Query does not belong to the trusted Workspace')
    if session is not None:
        object.__setattr__(query, '_agent_run_session', session)
    return query


async def load_llm_model(
    ap: typing.Any,
    execution_context: ExecutionContext,
    llm_model_uuid: str,
    *,
    reasoning_level: str | None = None,
    validate_reasoning: bool = True,
):
    """Load one model through Core's Workspace-scoped model manager."""
    model = await capabilities.llm_model(ap, execution_context, llm_model_uuid)
    if reasoning_level is None:
        return model
    if validate_reasoning:
        return model_with_reasoning_level(model, reasoning_level)
    # Token counting preserves the requested input representation without
    # validating whether a generation reasoning level is supported.
    scoped = copy.copy(model)
    scoped.reasoning_config_override = {'level': reasoning_level}
    return scoped


async def invoke_llm_model(
    ap: typing.Any,
    execution_context: ExecutionContext,
    model: typing.Any,
    messages: typing.Iterable[typing.Any],
    funcs: typing.Iterable[typing.Any] | None,
    extra_args: dict[str, typing.Any] | None,
    query: typing.Any,
    remove_think: bool,
) -> tuple[provider_message.Message, dict[str, typing.Any] | None]:
    """Call a model exactly like the plugin INVOKE_LLM action and read usage."""
    funcs_obj = llm_tool_objects(funcs)
    effective_funcs = funcs_obj if 'func_call' in (model.model_entity.abilities or []) else []
    result = await capabilities.invoke_llm(
        ap,
        execution_context,
        model,
        messages,
        query=query,
        funcs=effective_funcs,
        extra_args=extra_args or {},
        remove_think=bool(remove_think),
    )
    usage = None
    if isinstance(result, tuple):
        result, usage = result
    if usage is None:
        usage = pop_query_llm_usage(query)
    if isinstance(result, dict):
        result = provider_message.Message.model_validate(result)
    return result, usage


async def count_history_suffix(
    messages: list[provider_message.Message], budget: int, count: typing.Callable
) -> dict[str, int | None]:
    """Match the Runner's whole-suffix search without splitting tool results from their call."""
    if any(isinstance(m.content, list) and any(part.type != 'text' for part in m.content) for m in messages):
        raise ValueError('History counting requires text-only messages')
    starts = [i for i, message in enumerate(messages) if message.role != 'tool']
    lo, hi = 0, len(starts)
    selected = len(messages)
    tokens = None
    while budget > 0 and lo < hi:
        mid = (lo + hi) // 2
        start = starts[mid]
        # A requester may mutate its inputs. Each probe must see the original history.
        measured = await count(copy.deepcopy(messages[start:]), [])
        if measured <= budget:
            selected, tokens = start, measured
            hi = mid
        else:
            lo = mid + 1
    return {'history_start': selected, 'tokens': tokens}


async def count_model_tokens(
    ap: typing.Any,
    execution_context: ExecutionContext,
    llm_model: typing.Any,
    messages_obj: list[provider_message.Message],
    funcs_obj: list[resource_tool.LLMTool],
    extra_args: dict[str, typing.Any] | None,
    *,
    query: typing.Any = None,
    suffix: dict[str, int] | None = None,
    history_budget: int | None = None,
) -> dict[str, int | None]:
    """Count model input tokens with the same representation as the plugin action."""
    count_tokens_method = getattr(llm_model.provider.requester, 'count_tokens', None)
    if not callable(count_tokens_method):
        raise HostAPIUnavailableError('LLM provider does not support token counting')

    async def count(items, tools) -> int:
        args = copy.deepcopy(extra_args) if suffix is not None else dict(extra_args or {})
        value = await count_tokens_method(model=llm_model, messages=items, funcs=tools, extra_args=args)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError('LLM provider returned an invalid token count')
        return value

    if history_budget is not None:
        return await count_history_suffix(messages_obj, history_budget, count)

    messages_obj = await refresh_model_images(ap, execution_context, query, messages_obj)
    if suffix is None:
        return {'tokens': await count(messages_obj, funcs_obj)}

    # The previous usage already covers tools. An oversized suffix triggers
    # compaction, so the full count would be discarded in that case.
    suffix_tokens = await count(copy.deepcopy(messages_obj[suffix['start'] :]), [])
    tokens = await count(messages_obj, funcs_obj) if suffix_tokens <= suffix['max_tokens'] else None
    return {'suffix_tokens': suffix_tokens, 'tokens': tokens}


async def read_input_attachment_for_run(
    ap: typing.Any,
    run_id: str,
    session: typing.Mapping[str, typing.Any],
    query: typing.Any,
    data: dict[str, typing.Any],
    *,
    render: bool,
) -> dict[str, typing.Any]:
    """Read one run-authorized input attachment, materializing Artifacts on render.

    Mirrors the plugin READ_INPUT_ATTACHMENT/READ_INPUT_ATTACHMENT_CONTENT
    handler. That handler is installed as a closure over the RPC connection, so
    the shared body lives here for the in-process native Host API.
    """
    ref = data.get('ref')
    if not isinstance(ref, str) or not ref:
        raise HostAPIError('ref is required')

    lock = getattr(query, '_input_attachment_lock', None)
    if lock is None:
        lock = asyncio.Lock()
        object.__setattr__(query, '_input_attachment_lock', lock)
    chunked = not render and data.get('offset') is not None
    if chunked:
        offset, length = data['offset'], data.get('length') or input_spool.MAX_CHUNK_BYTES
        if type(offset) is not int or offset < 0 or type(length) is not int or length < 1:
            raise HostAPIError('offset and length must be non-negative and positive integers')
        if ref not in getattr(query, '_input_artifact_ids', frozenset()):
            component = input_files(query).get(ref)
            if component is None:
                raise HostAPIError(f'Unknown input attachment reference: {ref}')
            try:
                spooled, payload = await input_spool.spool_for(query).read(
                    ref,
                    component,
                    getattr(query, 'adapter', None),
                    offset,
                    min(length, input_spool.MAX_CHUNK_BYTES),
                )
            except input_spool.SpoolError as exc:
                raise HostAPIError(f'Input attachment {ref} cannot be read: {exc}') from exc
            return {
                'ref': ref,
                'name': getattr(component, 'name', None) or None,
                'mime_type': spooled.mime_type,
                'size': spooled.size,
                'content': base64.b64encode(payload).decode('ascii'),
                'offset': offset,
            }

    async with lock:
        if getattr(query, '_run_files_closing', False):
            raise HostAPIError('The current execution context has expired')
        already_read = getattr(query, '_input_attachment_read_bytes', 0)
        remaining = input_media.MAX_RUN_READ_BYTES - already_read
        materialized = getattr(query, '_input_materialized_refs', set())
        charge_source = not render or ref not in materialized
        if charge_source and remaining <= 0:
            raise HostAPIError('Input attachment read budget for this run is exhausted')
        returned_bytes = getattr(query, '_input_content_read_bytes', 0)
        if render and returned_bytes >= input_media.MAX_RUN_READ_BYTES:
            raise HostAPIError(t('Input attachment content budget for this run is exhausted'))
        limit = min(input_media.MAX_ATTACHMENT_BYTES, remaining) if charge_source else input_media.MAX_ATTACHMENT_BYTES
        uploaded_ids = getattr(query, '_input_artifact_ids', frozenset())
        cached = getattr(query, '_input_artifact_refs', {})
        run_context = getattr(query, '_execution_context', None)
        if run_context is not None:
            run_context = dataclasses.replace(
                run_context, trigger_principal=PrincipalContext(PrincipalType.PROCESSOR, run_id=run_id)
            )
        if ref in uploaded_ids:
            result = await ap.artifact_service.read_bound_run_input(run_context, ref, max_bytes=limit)
            payload, metadata = result['content'], result['metadata']
        elif ref in cached:
            result = await ap.artifact_service.read_run_input(run_context, cached[ref], max_bytes=limit)
            payload, metadata = result['content'], result['metadata']
        else:
            component = input_files(query).get(ref)
            if component is None:
                raise HostAPIError(f'Unknown input attachment reference: {ref}')
            resolved = await input_media.read_component_bytes(
                component,
                max_bytes=limit,
                adapter=getattr(query, 'adapter', None),
            )
            if resolved is None:
                raise HostAPIError(
                    f'Input attachment {ref} cannot be read: no payload is available or it exceeds the size limit'
                )
            payload, mime_type = resolved
            name = getattr(component, 'name', None) or None
            metadata = {'ref': ref, 'name': name, 'mime_type': mime_type, 'size': len(payload)}
            if render:
                name = (name or ref).replace('\\', '/').rsplit('/', 1)[-1]
                mime_type = mime_type.split(';', 1)[0].strip()
                if mime_type == 'application/octet-stream':
                    mime_type = mimetypes.guess_type(name)[0] or mime_type
                metadata = await ap.artifact_service.create_run_input(run_context, name, payload, mime_type)
                cached[ref] = metadata['id']
                object.__setattr__(query, '_input_artifact_refs', cached)
        if charge_source:
            object.__setattr__(query, '_input_attachment_read_bytes', already_read + len(payload))
        if render:
            materialized.add(ref)
            object.__setattr__(query, '_input_materialized_refs', materialized)
            contents = await read_artifact_content(
                payload,
                {**metadata, 'ref': ref},
                **{
                    key: data[key]
                    for key in ('mode', 'offset', 'max_chars', 'page_start', 'page_end')
                    if key in data
                },
            )
            # Text continuation pays for returned content, not the entire cached source again.
            output_size = sum(len(item['text'].encode('utf-8')) for item in contents if item['type'] == 'text')
            if any(item['type'] != 'text' for item in contents):
                output_size += len(payload)
            if output_size > input_media.MAX_RUN_READ_BYTES - returned_bytes:
                raise HostAPIError(t('Input attachment content budget for this run is exhausted'))
            object.__setattr__(query, '_input_content_read_bytes', returned_bytes + output_size)
            return {'contents': contents}
        result = {
            'ref': ref,
            'name': metadata['name'],
            'mime_type': metadata['mime_type'],
            'size': len(payload),
            'content': base64.b64encode(payload).decode('ascii'),
        }
        if chunked:
            # Artifacts are at most 10 MiB: the whole payload is one chunk.
            if data.get('offset'):
                raise HostAPIError('Attachment offset is past the end of the file')
            result['offset'] = 0
        return result


__all__ = [
    'HostAPIError',
    'HostAPIUnavailableError',
    'HostAPIPermissionDenied',
    'HostAPIDeadlineExceeded',
    'MAX_TOKEN_HISTORY_MESSAGES',
    'pop_query_llm_usage',
    'llm_tool_objects',
    'build_run_query',
    'bind_run_query',
    'load_llm_model',
    'invoke_llm_model',
    'count_history_suffix',
    'count_model_tokens',
    'read_input_attachment_for_run',
]
