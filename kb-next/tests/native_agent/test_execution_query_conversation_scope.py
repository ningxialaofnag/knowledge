"""The Host tool loader reads the product conversation id from the Query."""

from __future__ import annotations

from langbot_plugin.api.entities.builtin.runner.delivery import DeliveryContext
from langbot_plugin.api.entities.builtin.runner.event import ActorContext
from langbot_plugin.api.entities.builtin.runner.input import AgentInput

from langbot.pkg.agent.runner.execution_context import build_execution_query
from langbot.pkg.agent.runner.host_models import AgentEventEnvelope
from langbot.pkg.api.context import ExecutionContext


def test_build_execution_query_carries_conversation_id_for_host_tools():
    context = ExecutionContext(instance_uuid='instance-1', workspace_uuid='ws-1', placement_generation=1)
    event = AgentEventEnvelope(
        event_id='event-1',
        event_type='message.received',
        source='webui',
        workspace_id='ws-1',
        conversation_id='product-conversation-1',
        actor=ActorContext(actor_type='user', actor_id='user-1'),
        input=AgentInput(text='你好'),
        delivery=DeliveryContext(surface='webui'),
    )
    query = build_execution_query(event, [], context)
    assert query.variables['conversation_id'] == 'product-conversation-1'
