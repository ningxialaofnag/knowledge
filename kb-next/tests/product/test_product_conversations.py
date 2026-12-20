"""第 7 步：产品会话表存储（真实 SQLite + TranscriptStore）。"""

from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest
import sqlalchemy
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.entity.persistence.product import ProductConversation
from langbot.pkg.entity.persistence.transcript import Transcript
from langbot.pkg.product.conversations import ProductConversationError, ProductConversationStore


class _Result:
    def __init__(self, rows, rowcount):
        self._rows = rows
        self.rowcount = rowcount

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _Persistence:
    def __init__(self, engine):
        self.engine = engine

    async def execute_async(self, statement):
        async with self.engine.begin() as connection:
            result = await connection.execute(statement)
            rows = result.fetchall() if result.returns_rows else []
            return _Result(rows, result.rowcount)

    def get_db_engine(self):
        return self.engine


@pytest.fixture()
async def store():
    engine = create_async_engine('sqlite+aiosqlite://')
    async with engine.begin() as connection:
        await connection.run_sync(ProductConversation.__table__.create)
        await connection.run_sync(Transcript.__table__.create)
    yield ProductConversationStore(SimpleNamespace(persistence_mgr=_Persistence(engine)))
    await engine.dispose()


async def test_ensure_creates_defaults_and_reuses(store):
    created = await store.ensure('ws-1', kind='chat', title='测试会话')
    assert created['id'] == created['uuid']
    assert created['material_sid'] == created['uuid']
    assert created['title'] == '测试会话'
    assert created['kind'] == 'chat'
    assert created['source'] == 'web'

    reused = await store.ensure('ws-1', created['uuid'], title='不应覆盖')
    assert reused['title'] == '测试会话'
    assert await store.get('other-workspace', created['uuid']) is None
    assert await store.get('ws-1', 'missing') is None


async def test_channel_conversation_is_idempotent_and_scoped(store):
    first = await store.ensure_external(
        'ws-1', source='wechat', external_key='bot-1:person:chat-1:user-1', kind='channel', title='微信'
    )
    second = await store.ensure_external(
        'ws-1', source='wechat', external_key='bot-1:person:chat-1:user-1', kind='channel', title='微信'
    )
    other = await store.ensure_external(
        'ws-1', source='wechat', external_key='bot-1:person:chat-2:user-1', kind='channel'
    )
    assert first['uuid'] == second['uuid']
    assert first['uuid'] != other['uuid']
    assert first['source'] == 'wechat'
    assert first['kind'] == 'channel'
    assert first['meta'] == {'external_key': 'bot-1:person:chat-1:user-1', 'source': 'wechat'}

    with pytest.raises(ProductConversationError):
        await store.ensure_external('ws-1', source='wechat', external_key='')


async def test_append_list_history_and_title_update(store):
    conversation = await store.ensure('ws-1', kind='chat')
    await store.append_message('ws-1', conversation['uuid'], role='user', content='你好')
    await store.append_message('ws-1', conversation['uuid'], role='assistant', content='你好！')
    messages = await store.list_messages('ws-1', conversation['uuid'])
    assert [(item['role'], item['content']) for item in messages] == [('user', '你好'), ('assistant', '你好！')]
    assert [item['seq'] for item in messages] == sorted(item['seq'] for item in messages)

    await store.touch('ws-1', conversation['uuid'], title='新标题')
    assert (await store.get('ws-1', conversation['uuid']))['title'] == '新标题'
    assert [item['uuid'] for item in await store.list('ws-1')] == [conversation['uuid']]

    await store.update('ws-1', conversation['uuid'], archived=True)
    assert await store.list('ws-1') == []
    assert len(await store.list('ws-1', include_archived=True)) == 1
    with pytest.raises(ProductConversationError):
        await store.ensure('ws-1', conversation['uuid'])


async def test_read_only_conversation_rejects_update(store):
    conversation = await store.ensure('ws-1', kind='chat')
    await store.ap.persistence_mgr.execute_async(
        sqlalchemy.update(ProductConversation)
        .where(ProductConversation.uuid == conversation['uuid'])
        .values(read_only=True)
    )
    with pytest.raises(ProductConversationError):
        await store.update('ws-1', conversation['uuid'], title='不允许')
    with pytest.raises(ProductConversationError):
        await store.touch('ws-1', conversation['uuid'], title='不允许')
    with pytest.raises(ProductConversationError):
        await store.append_message(
            'ws-1', conversation['uuid'], role='user', content='不允许写入'
        )


async def test_session_and_message_keep_old_frontend_timestamp_and_channel_contract(store):
    conversation = await store.ensure('ws-1', kind='chat', meta={'legacy_channel': 'console'})
    assert conversation['channel'] == 'console'
    assert isinstance(conversation['created_at'], int)
    assert isinstance(conversation['updated_at'], int)
    assert conversation['updated'] == conversation['updated_at']
    assert conversation['created_at_iso'].startswith('20')

    plain = await store.ensure('ws-1', kind='chat')
    assert plain['channel'] == 'web'
    await store.append_message('ws-1', plain['uuid'], role='user', content='你好')
    messages = await store.list_messages('ws-1', plain['uuid'])
    assert isinstance(messages[0]['created_at'], int)
    assert messages[0]['created_at'] == messages[0]['created']
    assert messages[0]['created_at_iso'].startswith('20')


async def test_ensure_recovers_from_concurrent_insert_conflict():
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    row = SimpleNamespace(
        uuid='conv-race',
        workspace_uuid='ws-1',
        title='新对话',
        kind='chat',
        source='web',
        agent_uuid=None,
        model_uuid=None,
        material_sid='conv-race',
        legacy=False,
        read_only=False,
        archived=False,
        created_at=now,
        updated_at=now,
        meta_json=None,
    )

    async def execute_async(statement):
        raise sqlalchemy.exc.IntegrityError('insert product_conversations', {}, Exception('unique'))

    store = ProductConversationStore(SimpleNamespace(persistence_mgr=SimpleNamespace(execute_async=execute_async)))
    reads = [None, row]

    async def read_row(workspace_uuid, conversation_uuid):
        return reads.pop(0)

    store._row = read_row
    result = await store.ensure('ws-1', 'conv-race', kind='chat')
    assert result['uuid'] == 'conv-race'


async def test_ensure_reports_cross_workspace_uuid_conflict_as_product_error():
    async def execute_async(statement):
        raise sqlalchemy.exc.IntegrityError('insert product_conversations', {}, Exception('unique'))

    store = ProductConversationStore(SimpleNamespace(persistence_mgr=SimpleNamespace(execute_async=execute_async)))
    reads = [None, None]

    async def read_row(workspace_uuid, conversation_uuid):
        return reads.pop(0)

    store._row = read_row
    with pytest.raises(ProductConversationError):
        await store.ensure('ws-1', 'conv-other-workspace', kind='chat')
