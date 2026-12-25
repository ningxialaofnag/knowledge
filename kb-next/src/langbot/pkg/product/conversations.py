"""Product conversation storage for the Web/chat entry.

The table is product-owned (``product_conversations``) and reuses LangBot's
``transcript`` table for messages.  Agent runs write transcript rows through
``RunJournal``; the Web writing branch writes its own final messages when it is
not an Agent run.
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import logging
import uuid
from typing import Any, Callable, Iterable

import sqlalchemy

from ..entity.persistence.product import ProductConversation
from ..entity.persistence.transcript import Transcript

logger = logging.getLogger(__name__)

KINDS = {'chat', 'writing', 'channel'}
SOURCES = {'web', 'wechat', 'qq', 'wecom', 'dingtalk', 'feishu', 'legacy'}
DEFAULT_TITLE = '新对话'
MAX_TITLE_LENGTH = 80
MAX_LIST_LIMIT = 200
META_STATUS_OK = 'ok'
META_STATUS_EMPTY = 'empty'
META_STATUS_INVALID_JSON = 'invalid_json'
META_STATUS_NOT_OBJECT = 'not_object'
META_STATUS_DAMAGED = frozenset({META_STATUS_INVALID_JSON, META_STATUS_NOT_OBJECT})


class ProductConversationError(ValueError):
    """Invalid conversation request or a missing/read-only conversation."""


class ProductConversationMetaDamagedError(ProductConversationError):
    """Stored ``meta_json`` cannot be used as an object; the raw text is kept."""

    code = 'conversation_meta_damaged'

    def __init__(
        self,
        status: str,
        *,
        workspace_uuid: str = '',
        conversation_uuid: str = '',
    ) -> None:
        self.status = status
        self.workspace_uuid = str(workspace_uuid or '')
        self.conversation_uuid = str(conversation_uuid or '')
        reason = (
            '不是合法 JSON'
            if status == META_STATUS_INVALID_JSON
            else '根节点不是 JSON 对象'
        )
        super().__init__(
            f'会话 meta_json {reason}（status={status}），已拒绝写入并保留原文；'
            '请先从 product_conversations.meta_json 恢复原值'
        )


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _iso(value: datetime.datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc).isoformat()
    return value.astimezone(datetime.timezone.utc).isoformat()


def _epoch(value: datetime.datetime | None) -> int | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return int(value.timestamp())


def _title(value: Any) -> str:
    return str(value or '').strip().replace('\n', ' ').replace('\r', ' ')[:MAX_TITLE_LENGTH]


class ProductConversationStore:
    """Async CRUD over ``product_conversations`` plus message history reads."""

    def __init__(self, ap) -> None:
        self.ap = ap
        # S-533：同一会话的 meta_json 读改写必须走同一把锁。锁按会话UUID
        # 分开，避免一个会话的慢写入阻塞其他会话；不跨进程。
        self._meta_locks: dict[tuple[str, str], asyncio.Lock] = {}
        # S-536：同一会话的同一损坏原文只告警一次，避免列表/详情反复刷屏；
        # 原文变化后会再次告警。值是该次损坏的签名，不保存原文内容。
        self._meta_warned: dict[tuple[str, str, str], str] = {}

    def _meta_lock(self, workspace_uuid: str, conversation_uuid: str) -> asyncio.Lock:
        key = (str(workspace_uuid or ''), str(conversation_uuid or ''))
        lock = self._meta_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._meta_locks[key] = lock
        return lock

    @staticmethod
    def _parse_meta(raw: Any) -> tuple[dict[str, Any] | None, str]:
        """Classify stored ``meta_json`` once for both reads and writes.

        ``ok``/``empty`` keep the historical read contract (``meta`` is a dict
        or ``None``).  ``invalid_json``/``not_object`` are damaged states:
        callers get ``meta=None`` plus an explicit status, and writes refuse to
        replace the original text.
        """

        if raw is None or raw == '':
            return None, META_STATUS_EMPTY
        if not isinstance(raw, str):
            return None, META_STATUS_INVALID_JSON
        try:
            meta = json.loads(raw)
        except json.JSONDecodeError:
            return None, META_STATUS_INVALID_JSON
        if isinstance(meta, dict):
            return meta, META_STATUS_OK
        return None, META_STATUS_NOT_OBJECT

    def _warn_meta_damaged(self, row, status: str, *, operation: str) -> None:
        """Emit one explicit warning per conversation/damage/operation."""

        workspace_uuid = str(getattr(row, 'workspace_uuid', '') or '')
        conversation_uuid = str(getattr(row, 'uuid', '') or '')
        raw = getattr(row, 'meta_json', None)
        digest = (
            hashlib.sha256(raw.encode('utf-8', 'replace')).hexdigest()
            if isinstance(raw, str)
            else ''
        )
        key = (workspace_uuid, conversation_uuid, operation)
        signature = f'{status}:{digest}'
        if self._meta_warned.get(key) == signature:
            return
        self._meta_warned[key] = signature
        detail = (
            '不是合法 JSON'
            if status == META_STATUS_INVALID_JSON
            else '根节点不是 JSON 对象'
        )
        if operation == 'write':
            logger.warning(
                '拒绝写入会话 %s/%s 的 meta_json：%s（status=%s），原文保留在 '
                'product_conversations.meta_json。',
                workspace_uuid,
                conversation_uuid,
                detail,
                status,
            )
        else:
            logger.warning(
                '会话 %s/%s 的 meta_json %s（status=%s）。读取时 meta 返回 None，'
                '不把损坏内容当作对象；原文仍保留在 product_conversations.meta_json，'
                '后续 meta 写入将被拒绝，请先修复/恢复原文。',
                workspace_uuid,
                conversation_uuid,
                detail,
                status,
            )

    def _meta_dict(self, row) -> dict[str, Any]:
        """Return a writable meta dict, refusing damaged stored values."""

        meta, status = self._parse_meta(getattr(row, 'meta_json', None))
        if status in META_STATUS_DAMAGED:
            self._warn_meta_damaged(row, status, operation='write')
            raise ProductConversationMetaDamagedError(
                status,
                workspace_uuid=getattr(row, 'workspace_uuid', ''),
                conversation_uuid=getattr(row, 'uuid', ''),
            )
        return dict(meta or {})

    @staticmethod
    def new_uuid() -> str:
        return str(uuid.uuid4())

    def _serialize(self, row) -> dict[str, Any]:
        meta, meta_status = self._parse_meta(getattr(row, 'meta_json', None))
        workspace_uuid = str(getattr(row, 'workspace_uuid', '') or '')
        conversation_uuid = str(getattr(row, 'uuid', '') or '')
        if meta_status in META_STATUS_DAMAGED:
            self._warn_meta_damaged(row, meta_status, operation='read')
        else:
            # 原文被外部修复后，再次损坏应重新告警。
            self._meta_warned.pop((workspace_uuid, conversation_uuid, 'read'), None)
            self._meta_warned.pop((workspace_uuid, conversation_uuid, 'write'), None)
        channel = row.source
        if meta is not None and meta.get('legacy_channel'):
            channel = str(meta['legacy_channel'])
        return {
            'id': row.uuid,
            'uuid': row.uuid,
            'workspace_uuid': row.workspace_uuid,
            'title': row.title,
            'kind': row.kind,
            'source': row.source,
            # 旧 /api/chat/sessions 用 channel 做渠道标签与 console/probe 隐藏；
            # 新产品新会话的 channel 与 source 相同，旧会话保留原渠道名。
            'channel': channel,
            'agent_uuid': row.agent_uuid,
            'model_uuid': row.model_uuid,
            'material_sid': row.material_sid,
            'legacy': bool(row.legacy),
            'read_only': bool(row.read_only),
            'archived': bool(row.archived),
            # 旧前端按 epoch 秒渲染日期；额外提供 ISO 字段给新页面。
            'created_at': _epoch(row.created_at),
            'updated_at': _epoch(row.updated_at),
            'updated': _epoch(row.updated_at),
            'created_at_iso': _iso(row.created_at),
            'updated_at_iso': _iso(row.updated_at),
            'meta': meta,
            # S-536：损坏/非对象时 meta 为 None，但状态显式可见且原文仍在
            # product_conversations.meta_json 中（可用 get_meta_raw 取回）。
            'meta_status': meta_status,
            'meta_damaged': meta_status in META_STATUS_DAMAGED,
        }

    async def _row(self, workspace_uuid: str, conversation_uuid: str):
        result = await self.ap.persistence_mgr.execute_async(
            sqlalchemy.select(ProductConversation).where(
                ProductConversation.uuid == conversation_uuid,
                ProductConversation.workspace_uuid == workspace_uuid,
            )
        )
        return result.first()

    async def get(self, workspace_uuid: str, conversation_uuid: str) -> dict[str, Any] | None:
        row = await self._row(workspace_uuid, str(conversation_uuid or '').strip())
        return self._serialize(row) if row is not None else None

    async def ensure(
        self,
        workspace_uuid: str,
        conversation_uuid: str | None = None,
        *,
        kind: str = 'chat',
        source: str = 'web',
        title: str = '',
        agent_uuid: str | None = None,
        model_uuid: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Get an existing conversation or create one with a stable id.

        A client-supplied id is accepted only for creation; an existing row is
        returned unchanged so a browser cannot silently re-label a history.
        """

        workspace_uuid = str(workspace_uuid or '').strip()
        if not workspace_uuid:
            raise ProductConversationError('缺少 workspace_uuid')
        kind = str(kind or 'chat').strip()
        if kind not in KINDS:
            raise ProductConversationError(f'不支持会话类型：{kind}')
        source = str(source or 'web').strip()
        if source not in SOURCES:
            raise ProductConversationError(f'不支持会话来源：{source}')
        wanted = str(conversation_uuid or '').strip()
        if wanted:
            row = await self._row(workspace_uuid, wanted)
            if row is not None:
                if row.archived:
                    raise ProductConversationError('会话已归档')
                return self._serialize(row)
        if meta is not None and not isinstance(meta, dict):
            raise ProductConversationError('会话 meta 必须是 JSON 对象')
        new_uuid = wanted or self.new_uuid()
        now = _utcnow()
        values = {
            'uuid': new_uuid,
            'workspace_uuid': workspace_uuid,
            'title': _title(title) or DEFAULT_TITLE,
            'kind': kind,
            'source': source,
            'agent_uuid': agent_uuid,
            'model_uuid': model_uuid,
            'material_sid': new_uuid,
            'legacy': False,
            'read_only': False,
            'archived': False,
            'created_at': now,
            'updated_at': now,
            'meta_json': json.dumps(meta, ensure_ascii=False) if meta else None,
        }
        try:
            await self.ap.persistence_mgr.execute_async(sqlalchemy.insert(ProductConversation).values(**values))
        except sqlalchemy.exc.IntegrityError as exc:
            # Another channel request won the same deterministic uuid race.
            row = await self._row(workspace_uuid, new_uuid)
            if row is None:
                raise ProductConversationError('会话 id 已被其他工作区占用') from exc
            if row.archived:
                raise ProductConversationError('会话已归档')
            return self._serialize(row)
        return self._serialize(await self._row(workspace_uuid, new_uuid))

    async def get_meta_raw(self, workspace_uuid: str, conversation_uuid: str) -> str | None:
        """Return the stored ``meta_json`` text unchanged (for manual recovery).

        This is the recovery/read-only path for damaged values: it never parses
        or rewrites the column, so the original bytes/string stay available
        even while normal reads warn and meta writes are refused.
        """

        workspace_uuid = str(workspace_uuid or '').strip()
        conversation_uuid = str(conversation_uuid or '').strip()
        row = await self._row(workspace_uuid, conversation_uuid)
        if row is None:
            return None
        raw = getattr(row, 'meta_json', None)
        return raw if isinstance(raw, str) else None

    @staticmethod
    def external_uuid(workspace_uuid: str, source: str, external_key: str) -> str:
        """Stable product conversation id for a channel conversation/key."""

        return str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f'knowledgehub-conversation/{workspace_uuid}/{source}/{external_key}',
            )
        )

    async def ensure_external(
        self,
        workspace_uuid: str,
        *,
        source: str,
        external_key: str,
        kind: str = 'chat',
        title: str = '',
        agent_uuid: str | None = None,
    ) -> dict[str, Any]:
        """Create/read a channel conversation keyed by its platform identity."""

        if not str(external_key or '').strip():
            raise ProductConversationError('缺少渠道会话标识')
        return await self.ensure(
            workspace_uuid,
            self.external_uuid(str(workspace_uuid), source, str(external_key)),
            kind=kind,
            source=source,
            title=title,
            agent_uuid=agent_uuid,
            meta={'external_key': str(external_key), 'source': source},
        )

    async def update(
        self,
        workspace_uuid: str,
        conversation_uuid: str,
        *,
        title: str | None = None,
        kind: str | None = None,
        agent_uuid: str | None = None,
        model_uuid: str | None = None,
        archived: bool | None = None,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        async with self._meta_lock(workspace_uuid, conversation_uuid):
            row = await self._row(workspace_uuid, conversation_uuid)
            if row is None:
                raise ProductConversationError('会话不存在')
            if row.read_only:
                raise ProductConversationError('会话为只读，不能修改')
            values: dict[str, Any] = {'updated_at': _utcnow()}
            if title is not None:
                values['title'] = _title(title) or DEFAULT_TITLE
            if kind is not None:
                if kind not in KINDS:
                    raise ProductConversationError(f'不支持会话类型：{kind}')
                values['kind'] = kind
            if agent_uuid is not None:
                values['agent_uuid'] = agent_uuid
            if model_uuid is not None:
                values['model_uuid'] = model_uuid
            if archived is not None:
                values['archived'] = bool(archived)
            if meta is not None:
                # S-536：覆盖前先确认当前原文不是损坏/非对象状态；损坏时
                # 拒绝写入并保留原文，不能把损坏内容当 {} 后重建。
                self._meta_dict(row)
                if not isinstance(meta, dict):
                    raise ProductConversationError('会话 meta 必须是 JSON 对象')
                values['meta_json'] = json.dumps(meta, ensure_ascii=False)
            await self.ap.persistence_mgr.execute_async(
                sqlalchemy.update(ProductConversation)
                .where(
                    ProductConversation.uuid == conversation_uuid,
                    ProductConversation.workspace_uuid == workspace_uuid,
                )
                .values(**values)
            )
            return self._serialize(await self._row(workspace_uuid, conversation_uuid))

    async def update_meta(
        self,
        workspace_uuid: str,
        conversation_uuid: str,
        updater: Callable[[dict[str, Any]], dict[str, Any] | None],
    ) -> dict[str, Any] | None:
        """Single-writer read-modify-write of ``meta_json`` for one conversation.

        The whole read → updater → write sequence runs under the same
        per-conversation ``asyncio.Lock`` used by :meth:`update`.  Callers
        (writing prep, writing pipeline) therefore cannot overwrite each
        other's keys with stale full-meta snapshots.

        ``updater`` receives a dict copy of the current meta and returns the
        new dict, or ``None`` to leave the stored value untouched.  Returns
        the stored meta after the operation, or ``None`` when the conversation
        does not exist.
        """

        workspace_uuid = str(workspace_uuid or '').strip()
        conversation_uuid = str(conversation_uuid or '').strip()
        async with self._meta_lock(workspace_uuid, conversation_uuid):
            row = await self._row(workspace_uuid, conversation_uuid)
            if row is None:
                return None
            if row.read_only:
                raise ProductConversationError('会话为只读，不能修改')
            current = self._meta_dict(row)
            updated = updater(dict(current))
            if updated is None:
                return current
            if not isinstance(updated, dict):
                raise ProductConversationError('会话 meta 必须是 JSON 对象')
            await self.ap.persistence_mgr.execute_async(
                sqlalchemy.update(ProductConversation)
                .where(
                    ProductConversation.uuid == conversation_uuid,
                    ProductConversation.workspace_uuid == workspace_uuid,
                )
                .values(
                    meta_json=json.dumps(updated, ensure_ascii=False),
                    updated_at=_utcnow(),
                )
            )
            return updated

    async def touch(self, workspace_uuid: str, conversation_uuid: str, *, title: str | None = None) -> None:
        row = await self._row(workspace_uuid, conversation_uuid)
        if row is None:
            return
        if row.read_only:
            raise ProductConversationError('会话为只读，不能修改')
        values: dict[str, Any] = {'updated_at': _utcnow()}
        if title:
            values['title'] = _title(title)
        await self.ap.persistence_mgr.execute_async(
            sqlalchemy.update(ProductConversation)
            .where(
                ProductConversation.uuid == conversation_uuid,
                ProductConversation.workspace_uuid == workspace_uuid,
            )
            .values(**values)
        )

    async def list(
        self,
        workspace_uuid: str,
        *,
        source: str | None = None,
        kind: str | None = None,
        limit: int = 30,
        include_archived: bool = False,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit or 30), MAX_LIST_LIMIT))
        statement = sqlalchemy.select(ProductConversation).where(ProductConversation.workspace_uuid == workspace_uuid)
        if not include_archived:
            statement = statement.where(ProductConversation.archived.is_(False))
        if source:
            statement = statement.where(ProductConversation.source == source)
        if kind:
            statement = statement.where(ProductConversation.kind == kind)
        result = await self.ap.persistence_mgr.execute_async(
            statement.order_by(ProductConversation.updated_at.desc()).limit(limit)
        )
        return [self._serialize(row) for row in result.all()]

    async def list_messages(
        self, workspace_uuid: str, conversation_uuid: str, *, limit: int = 200
    ) -> list[dict[str, Any]]:
        """Return transcript items in chronological order (oldest first)."""

        limit = max(1, min(int(limit or 200), 1000))
        result = await self.ap.persistence_mgr.execute_async(
            sqlalchemy.select(Transcript)
            .where(
                Transcript.conversation_id == conversation_uuid,
                Transcript.workspace_id == workspace_uuid,
            )
            .order_by(Transcript.seq.desc(), Transcript.id.desc())
            .limit(limit)
        )
        rows = list(result.all())
        rows.reverse()
        out: list[dict[str, Any]] = []
        for row in rows:
            content_json = None
            if isinstance(row.content_json, str) and row.content_json:
                try:
                    content_json = json.loads(row.content_json)
                except json.JSONDecodeError:
                    content_json = None
            attachment_refs = None
            if isinstance(row.attachment_refs_json, str) and row.attachment_refs_json:
                try:
                    attachment_refs = json.loads(row.attachment_refs_json)
                except json.JSONDecodeError:
                    attachment_refs = None
            full = content_json if isinstance(content_json, dict) else {}
            tool_calls = full.get('tool_calls')
            if tool_calls is None:
                tool_calls = full.get('toolCalls')
            created_iso = _iso(row.created_at)
            created_epoch = _epoch(row.created_at)
            out.append(
                {
                    'id': row.transcript_id,
                    'seq': row.seq,
                    'role': row.role,
                    'item_type': row.item_type,
                    'content': row.content,
                    'content_json': content_json,
                    'attachments': attachment_refs or [],
                    'run_id': row.run_id,
                    'runner_id': row.runner_id,
                    # 旧前端契约：created_at 为 epoch 秒，另给 ISO 字段。
                    'created_at': created_epoch,
                    'created_at_iso': created_iso,
                    'created': created_epoch,
                    'tokens': full.get('tokens'),
                    'tool_calls': tool_calls,
                    'tool_call_id': full.get('tool_call_id') or full.get('toolCallId'),
                }
            )
        return out

    async def append_message(
        self,
        workspace_uuid: str,
        conversation_uuid: str,
        *,
        role: str,
        content: str,
        event_id: str | None = None,
        run_id: str | None = None,
        runner_id: str | None = None,
        attachment_refs: Iterable[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
        guard: Callable[[dict[str, Any]], bool] | None = None,
    ) -> bool:
        """Append a product-written transcript row (writing branch only).

        S-562 第 3 条：可选的 ``guard`` 在同一会话的 meta 锁内读取最新
        ``meta_json``，由调用方判断这条消息是否仍属于当前 run。guard 返回
        falsy 时不追加消息并返回 False。会话 meta 的写入（prep/pipeline 等）
        都走同一把 per-conversation 锁，所以「复核当前 run → 追加消息」与
        抢占当前 run 的 meta 写入互相串行，不再有检查通过后、追加前被新
        run 插入的窗口（与 S-533 相同：同进程单写者口径，不跨进程）。
        不传 guard 时保持原行为，追加成功返回 True。
        """

        from ..agent.runner.transcript_store import TranscriptStore

        async def _append(row) -> None:
            if row is not None and row.read_only:
                raise ProductConversationError('会话为只读，不能写入消息')
            store = TranscriptStore(self.ap.persistence_mgr.get_db_engine())
            await store.append_transcript(
                transcript_id=str(uuid.uuid4()),
                event_id=event_id or str(uuid.uuid4()),
                conversation_id=conversation_uuid,
                role=role,
                workspace_id=workspace_uuid,
                content=content,
                attachment_refs=list(attachment_refs or []) or None,
                item_type='message',
                run_id=run_id,
                runner_id=runner_id,
                metadata=metadata or {},
            )

        if guard is None:
            row = await self._row(workspace_uuid, conversation_uuid)
            await _append(row)
            return True

        workspace_uuid = str(workspace_uuid or '').strip()
        conversation_uuid = str(conversation_uuid or '').strip()
        async with self._meta_lock(workspace_uuid, conversation_uuid):
            row = await self._row(workspace_uuid, conversation_uuid)
            if row is None:
                return False
            if row.read_only:
                raise ProductConversationError('会话为只读，不能写入消息')
            meta, status = self._parse_meta(getattr(row, 'meta_json', None))
            if status in META_STATUS_DAMAGED:
                # 损坏的 meta 无法证明该 run 仍是当前 run：按 stale 处理，不追加。
                return False
            if not guard(dict(meta or {})):
                return False
            await _append(row)
            return True


__all__ = [
    'DEFAULT_TITLE',
    'KINDS',
    'META_STATUS_DAMAGED',
    'META_STATUS_EMPTY',
    'META_STATUS_INVALID_JSON',
    'META_STATUS_NOT_OBJECT',
    'META_STATUS_OK',
    'ProductConversationError',
    'ProductConversationMetaDamagedError',
    'ProductConversationStore',
    'SOURCES',
]
