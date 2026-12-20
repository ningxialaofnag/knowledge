"""Host-only Query compatibility views for Runner tool execution."""

from __future__ import annotations

import copy
import hashlib
import typing

from langbot_plugin.api.entities.builtin.pipeline import query as pipeline_query
from langbot_plugin.api.entities.builtin.platform import events as platform_events
from langbot_plugin.api.entities.builtin.platform import message as platform_message
from langbot_plugin.api.entities.builtin.provider import message as provider_message
from langbot_plugin.api.entities.builtin.provider import session as provider_session

from ...api.http.context import ExecutionContext
from .host_models import AgentEventEnvelope

AUTHORIZED_SKILLS_VARIABLE = '_pipeline_bound_skills'


def prepare_execution_query(
    query: pipeline_query.Query,
    event: AgentEventEnvelope,
    authorized_skill_names: list[str],
) -> pipeline_query.Query:
    """Attach Host-owned execution metadata without changing Query identity."""
    variables = query.variables
    if not isinstance(variables, dict):
        variables = {}
        query.variables = variables
    variables[AUTHORIZED_SKILLS_VARIABLE] = list(dict.fromkeys(authorized_skill_names))
    return query


def build_execution_query(
    event: AgentEventEnvelope,
    authorized_skill_names: list[str],
    execution_context: ExecutionContext,
    *,
    entry_query: pipeline_query.Query | None = None,
) -> pipeline_query.Query:
    """Build the minimum Query view required by Host-owned tool loaders."""
    if event.workspace_id and event.workspace_id != execution_context.workspace_uuid:
        raise ValueError('Event Workspace does not match execution context')
    launcher_type, launcher_id, sender_id = _resolve_session_identity(event)
    message_chain = _build_message_chain(event)
    message_event = platform_events.MessageEvent(
        type=event.source_event_type or event.event_type,
        message_chain=message_chain,
        time=float(event.event_time) if event.event_time is not None else None,
    )
    session = provider_session.Session(
        launcher_type=launcher_type,
        launcher_id=launcher_id,
        sender_id=sender_id,
    )

    contents = copy.deepcopy(event.input.contents)
    user_content: str | list[provider_message.ContentElement]
    if contents:
        user_content = contents
    else:
        user_content = event.input.text or ''

    if entry_query is not None:
        entry_query.session = session
        entry_query.user_message = provider_message.Message(role='user', content=user_content)
        entry_query.messages = []
        entry_query.variables[AUTHORIZED_SKILLS_VARIABLE] = list(dict.fromkeys(authorized_skill_names))
        if event.conversation_id:
            entry_query.variables['conversation_id'] = event.conversation_id
        return entry_query

    query = pipeline_query.Query(
        instance_uuid=execution_context.instance_uuid,
        workspace_uuid=execution_context.workspace_uuid,
        placement_generation=execution_context.placement_generation,
        query_uuid=execution_context.query_uuid,
        query_id=_synthetic_query_id(event.event_id),
        launcher_type=launcher_type,
        launcher_id=launcher_id,
        sender_id=sender_id,
        message_event=message_event,
        message_chain=message_chain,
        bot_uuid=event.bot_id,
        pipeline_uuid=None,
        pipeline_config=None,
        session=session,
        messages=[],
        user_message=provider_message.Message(role='user', content=user_content),
        variables={},
        resp_messages=[],
    )
    query.variables[AUTHORIZED_SKILLS_VARIABLE] = list(dict.fromkeys(authorized_skill_names))
    if event.conversation_id:
        query.variables['conversation_id'] = event.conversation_id
    return query


def _resolve_session_identity(
    event: AgentEventEnvelope,
) -> tuple[provider_session.LauncherTypes, str, str]:
    subject_data = event.subject.data if event.subject is not None else {}
    reply_target = event.delivery.reply_target or {}

    launcher_type_value = _first_present(
        reply_target.get('target_type'),
        subject_data.get('launcher_type'),
        event.data.get('launcher_type'),
        reply_target.get('launcher_type'),
    )
    if launcher_type_value == provider_session.LauncherTypes.GROUP.value:
        launcher_type_value = provider_session.LauncherTypes.GROUP.value
    else:
        launcher_type_value = provider_session.LauncherTypes.PERSON.value

    launcher_id = _first_nonempty(
        reply_target.get('target_id'),
        subject_data.get('launcher_id'),
        event.data.get('launcher_id'),
        reply_target.get('launcher_id'),
        event.conversation_id,
        event.subject.subject_id if event.subject is not None else None,
        event.actor.actor_id if event.actor is not None else None,
        event.event_id,
    )
    sender_id = _first_nonempty(
        subject_data.get('sender_id'),
        event.data.get('sender_id'),
        event.actor.actor_id if event.actor is not None else None,
        launcher_id,
    )

    return provider_session.LauncherTypes(launcher_type_value), launcher_id, sender_id


def _build_message_chain(event: AgentEventEnvelope) -> platform_message.MessageChain:
    text = event.input.to_text()
    if not text:
        return platform_message.MessageChain([])
    return platform_message.MessageChain([platform_message.Plain(text=text)])


def _synthetic_query_id(event_id: str) -> int:
    digest = hashlib.sha256(event_id.encode('utf-8')).hexdigest()
    return int(digest[:15], 16) or 1


def _first_nonempty(*values: typing.Any) -> str:
    normalized = _first_present(*values)
    if normalized is not None:
        return normalized
    raise ValueError('Agent event does not contain a usable execution identity')


def _first_present(*values: typing.Any) -> str | None:
    for value in values:
        normalized = _nonempty(value)
        if normalized is not None:
            return normalized
    return None


def _nonempty(value: typing.Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None
