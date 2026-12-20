"""Product-level operations available to the route Workflow and the Web entry."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ...product.conversations import ProductConversationError
from ..authz import Permission
from .contracts import Input, Operation


class IntentClassifyInput(Input):
    text: str = Field(default='', max_length=100_000)
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class ConversationEnsureInput(Input):
    source: str = Field(default='web', max_length=32)
    external_key: str = Field(default='', max_length=500)
    kind: str = 'chat'
    title: str = Field(default='', max_length=80)
    agent_uuid: str | None = None


class InboundGateInput(Input):
    platform: str = Field(default='', max_length=80)
    sender_id: str = Field(default='', max_length=500)
    chat_type: str = Field(default='', max_length=32)
    chat_id: str = Field(default='', max_length=500)


async def intent_classify(ap, context, payload: IntentClassifyInput) -> dict[str, Any]:
    router = getattr(ap, 'product_router', None)
    if router is None:
        raise ValueError('产品路由尚未初始化')
    return router.classify(payload.text, payload.attachments)


async def conversation_ensure(ap, context, payload: ConversationEnsureInput) -> dict[str, Any]:
    store = getattr(ap, 'product_conversations', None)
    if store is None:
        raise ValueError('产品会话存储尚未初始化')
    try:
        return await store.ensure_external(
            context.workspace_uuid,
            source=payload.source,
            external_key=payload.external_key,
            kind=payload.kind,
            title=payload.title,
            agent_uuid=payload.agent_uuid,
        )
    except ProductConversationError as exc:
        raise ValueError(str(exc)) from exc


async def inbound_gate(ap, context, payload: InboundGateInput) -> dict[str, Any]:
    """Product allowlist gate; must run before the conversation/model branch."""

    service = getattr(ap, 'product_channels', None)
    if service is None:
        raise ValueError('产品渠道服务尚未初始化')
    return await service.inbound_gate(
        platform=payload.platform,
        sender_id=payload.sender_id,
        chat_type=payload.chat_type,
        chat_id=payload.chat_id,
    )


def operations() -> list[Operation]:
    from .writing_operations import operations as writing_operations

    return [
        Operation(
            'product.intent.classify',
            Permission.RUNTIME_OPERATE,
            intent_classify,
            IntentClassifyInput,
            dict[str, Any],
        ),
        Operation(
            'product.conversation.ensure',
            Permission.RUNTIME_OPERATE,
            conversation_ensure,
            ConversationEnsureInput,
            dict[str, Any],
            side_effect=True,
        ),
        Operation(
            'product.inbound.gate',
            Permission.RUNTIME_OPERATE,
            inbound_gate,
            InboundGateInput,
            dict[str, Any],
            side_effect=True,
        ),
        *writing_operations(),
    ]
