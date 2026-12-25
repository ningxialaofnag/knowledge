"""W-05 / S-536：损坏或非对象 meta_json 的告警、原文保留与写入拒绝回归。"""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest
import sqlalchemy
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.entity.persistence.product import ProductConversation
from langbot.pkg.entity.persistence.transcript import Transcript
from langbot.pkg.product.conversations import (
    ProductConversationError,
    ProductConversationMetaDamagedError,
    ProductConversationStore,
)
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing_pipeline import apply_writing_event, begin_writing, new_pipeline
from langbot.pkg.product.writing_prep import ProductWritingPrepService

LOGGER_NAME = 'langbot.pkg.product.conversations'

DAMAGED_META = [
    ('{not valid json', 'invalid_json'),
    ('["keep-list"]', 'not_object'),
    ('"keep-string"', 'not_object'),
    ('123', 'not_object'),
    ('true', 'not_object'),
    ('null', 'not_object'),
]


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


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


async def _store(tmp_path):
    engine = create_async_engine(f'sqlite+aiosqlite:///{tmp_path}/meta-damage.db')
    async with engine.begin() as connection:
        await connection.run_sync(ProductConversation.__table__.create)
        await connection.run_sync(Transcript.__table__.create)
    return ProductConversationStore(SimpleNamespace(persistence_mgr=_Persistence(engine))), engine


async def _set_meta_raw(store, conversation_uuid: str, raw: str) -> None:
    await store.ap.persistence_mgr.execute_async(
        sqlalchemy.update(ProductConversation)
        .where(ProductConversation.uuid == conversation_uuid)
        .values(meta_json=raw)
    )


async def _meta_raw(store, conversation_uuid: str) -> str | None:
    row = await store._row('ws-1', conversation_uuid)
    return row.meta_json


def _service(store) -> ProductWebChatService:
    ap = SimpleNamespace(
        workspace_service=_Workspace(),
        persistence_mgr=store.ap.persistence_mgr,
    )
    service = ProductWebChatService(ap, router=ProductRouter(), conversations=store)
    service.local_account_uuid = 'acct-1'
    return service


def _prep_state() -> dict:
    return {
        'prep_id': 'prep-w05',
        'status': 'awaiting_confirm',
        'original_text': '写一份通知',
        'skill': 'gongwen',
        'requested_skills': ['gongwen'],
        'route_plan': {'title': '通知方案', 'skills': [{'id': 'gongwen', 'role': 'writing'}]},
        'versions': [{'version_no': 1, 'case_id': 'case-w05'}],
        'version_no': 1,
        'body_written': False,
        'outputs': [],
    }


def _warnings(caplog) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno >= logging.WARNING
    ]


@pytest.mark.parametrize(('raw', 'status'), DAMAGED_META)
async def test_damaged_meta_read_warns_and_keeps_raw_recoverable(tmp_path, caplog, raw, status):
    """损坏/非对象 meta_json：读取显式告警、稳定状态标识、原文可取回且不被改写。"""

    store, engine = await _store(tmp_path)
    try:
        await store.ensure('ws-1', 'conv-damaged', kind='writing', title='损坏会话')
        await _set_meta_raw(store, 'conv-damaged', raw)
        caplog.clear()

        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            first = await store.get('ws-1', 'conv-damaged')
            second = await store.get('ws-1', 'conv-damaged')
            listed = await store.list('ws-1')
            ensured = await store.ensure('ws-1', 'conv-damaged')

        assert first['meta'] is None
        assert first['meta_status'] == status
        assert first['meta_damaged'] is True
        assert second['meta_status'] == status and second['meta_damaged'] is True
        assert listed[0]['meta_status'] == status and listed[0]['meta_damaged'] is True
        assert ensured['meta_status'] == status and ensured['meta_damaged'] is True

        warnings = _warnings(caplog)
        assert len(warnings) == 1, '同一次损坏不应因多次读取重复刷屏'
        message = warnings[0].getMessage()
        assert 'meta_json' in message
        assert status in message
        assert 'conv-damaged' in message

        # 原文按字节/字符串留在数据库，可直接取回用于人工恢复。
        assert await _meta_raw(store, 'conv-damaged') == raw
        assert await store.get_meta_raw('ws-1', 'conv-damaged') == raw
        assert await store.get_meta_raw('ws-1', 'missing') is None
    finally:
        await engine.dispose()


async def test_damaged_meta_warns_again_after_raw_changes(tmp_path, caplog):
    store, engine = await _store(tmp_path)
    try:
        await store.ensure('ws-1', 'conv-changed', kind='writing')
        await _set_meta_raw(store, 'conv-changed', '{broken-one')
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            await store.get('ws-1', 'conv-changed')
            await store.get('ws-1', 'conv-changed')
            await _set_meta_raw(store, 'conv-changed', '["broken-two"]')
            await store.get('ws-1', 'conv-changed')
        assert len(_warnings(caplog)) == 2
    finally:
        await engine.dispose()


@pytest.mark.parametrize(('raw', 'status'), DAMAGED_META)
async def test_damaged_meta_write_paths_refuse_and_preserve_raw(tmp_path, raw, status):
    """损坏原值在统一 store 写边界被拒绝；只改标题/模型/时间戳仍可工作。"""

    store, engine = await _store(tmp_path)
    try:
        await store.ensure('ws-1', 'conv-write', kind='writing')
        await _set_meta_raw(store, 'conv-write', raw)
        updater_called: list[dict] = []

        def updater(meta):
            updater_called.append(dict(meta))
            meta['should_not_be_written'] = True
            return meta

        with pytest.raises(ProductConversationMetaDamagedError) as exc:
            await store.update_meta('ws-1', 'conv-write', updater)
        assert exc.value.code == 'conversation_meta_damaged'
        assert exc.value.status == status
        assert updater_called == [], '损坏原值不得以 {} 交给 updater 后写回'
        assert await _meta_raw(store, 'conv-write') == raw

        with pytest.raises(ProductConversationMetaDamagedError):
            await store.update('ws-1', 'conv-write', meta={'rebuilt': True})
        assert await _meta_raw(store, 'conv-write') == raw

        # 不改 meta 的普通更新不受影响，且不会顺手清洗原文。
        updated = await store.update(
            'ws-1', 'conv-write', title='只改标题', model_uuid='model-2'
        )
        assert updated['title'] == '只改标题'
        assert updated['model_uuid'] == 'model-2'
        assert updated['meta'] is None
        assert updated['meta_status'] == status
        assert updated['meta_damaged'] is True
        await store.touch('ws-1', 'conv-write', title='再次改标题')
        assert await _meta_raw(store, 'conv-write') == raw
        assert (await store.get('ws-1', 'conv-write'))['title'] == '再次改标题'
        assert await store.get_meta_raw('ws-1', 'conv-write') == raw
    finally:
        await engine.dispose()


@pytest.mark.parametrize('writer_kind', ['prep_persist', 'persist_pipeline', 'update_pipeline'])
async def test_production_state_writers_refuse_damaged_meta(tmp_path, writer_kind):
    """prep / pipeline 的实际写入路径遇到损坏 meta 时拒绝写回，原文仍在。"""

    store, engine = await _store(tmp_path)
    try:
        service = _service(store)
        prep = ProductWritingPrepService(SimpleNamespace(), service)
        await store.ensure('ws-1', 'conv-state', kind='writing')
        raw = '["route-plan","versions"]'
        await _set_meta_raw(store, 'conv-state', raw)

        if writer_kind == 'prep_persist':
            async def write():
                await prep._persist('conv-state', _prep_state())
        elif writer_kind == 'persist_pipeline':
            async def write():
                await service._persist_pipeline(
                    'conv-state', begin_writing(new_pipeline(), run_id='run-w05')
                )
        else:
            async def write():
                await service._update_pipeline(
                    'conv-state',
                    lambda cur: apply_writing_event(
                        cur,
                        {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-legacy'},
                    )[0],
                )

        with pytest.raises(ProductConversationMetaDamagedError):
            await write()
        assert await _meta_raw(store, 'conv-state') == raw
        assert await store.get_meta_raw('ws-1', 'conv-state') == raw
    finally:
        await engine.dispose()


async def test_valid_meta_empty_and_legacy_dict_keep_working(tmp_path, caplog):
    """合法 dict 旧数据、NULL 与空串继续正常读写和前进，不误报。"""

    store, engine = await _store(tmp_path)
    try:
        # 新会话：meta_json 为 NULL。
        created = await store.ensure('ws-1', 'conv-null', kind='chat', title='NULL 会话')
        assert created['meta'] is None
        assert created['meta_status'] == 'empty'
        assert created['meta_damaged'] is False
        assert await store.get_meta_raw('ws-1', 'conv-null') is None

        # 空串按空状态处理，不视为损坏。
        await _set_meta_raw(store, 'conv-null', '')
        empty = await store.get('ws-1', 'conv-null')
        assert empty['meta'] is None
        assert empty['meta_status'] == 'empty'
        assert empty['meta_damaged'] is False
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            await store.get('ws-1', 'conv-null')
            await store.list('ws-1')
        assert _warnings(caplog) == []

        # 合法旧 dict（legacy_channel + writing_prep + 其他历史键）完整保留。
        legacy_meta = {
            'legacy_channel': 'console',
            'legacy_user_id': 'user-old',
            'legacy_kb_cursor': 7,
            'legacy_summaries': [{'text': '旧摘要'}],
            'writing_prep': _prep_state(),
            'custom_keep': {'owner': 'unchanged'},
        }
        await store.ensure('ws-1', 'conv-legacy', kind='writing', title='旧会话')
        await _set_meta_raw(store, 'conv-legacy', json.dumps(legacy_meta, ensure_ascii=False))
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            legacy = await store.get('ws-1', 'conv-legacy')
        assert legacy['meta'] == legacy_meta
        assert legacy['meta_status'] == 'ok'
        assert legacy['meta_damaged'] is False
        assert legacy['channel'] == 'console'
        assert _warnings(caplog) == []

        # 旧数据仍可经统一单写者入口前进，不丢其他历史键。
        written = await store.update_meta(
            'ws-1',
            'conv-legacy',
            lambda meta: {**meta, 'writing_pipeline': begin_writing(new_pipeline(), run_id='run-ok')},
        )
        assert written is not None
        reread = await store.get('ws-1', 'conv-legacy')
        assert reread['meta']['writing_prep'] == _prep_state()
        assert reread['meta']['custom_keep'] == {'owner': 'unchanged'}
        assert reread['meta']['legacy_summaries'] == [{'text': '旧摘要'}]
        assert reread['meta']['writing_pipeline']['run_id'] == 'run-ok'
        assert reread['meta_status'] == 'ok'

        # 合法的整份 meta 更新 API 仍可用。
        replaced = await store.update('ws-1', 'conv-legacy', meta={'legacy_channel': 'console', 'new': 1})
        assert replaced['meta'] == {'legacy_channel': 'console', 'new': 1}
    finally:
        await engine.dispose()


async def test_ensure_rejects_non_object_meta_when_creating(tmp_path):
    store, engine = await _store(tmp_path)
    try:
        with pytest.raises(ProductConversationError):
            await store.ensure('ws-1', 'conv-bad-create', meta=['not-an-object'])
        assert await store.get('ws-1', 'conv-bad-create') is None
        with pytest.raises(ProductConversationError):
            await store.ensure('ws-1', 'conv-bad-create-2', meta='not-an-object')
    finally:
        await engine.dispose()


async def test_webchat_session_payload_exposes_damage_status(tmp_path):
    """公开会话载荷保留显式损坏标识，不把 meta 当对象继续展示/写回。"""

    store, engine = await _store(tmp_path)
    try:
        service = _service(store)
        await store.ensure('ws-1', 'conv-api', kind='writing', title='损坏 API 会话')
        await _set_meta_raw(store, 'conv-api', '["route-plan"]')

        history = await service.history('conv-api')
        session = history['session']
        assert session['meta'] is None
        assert session['meta_status'] == 'not_object'
        assert session['meta_damaged'] is True
        assert history['prep'] is None and history['pipeline'] is None

        listed = await service.list_sessions()
        assert listed[0]['meta_status'] == 'not_object'
        assert listed[0]['meta_damaged'] is True
        assert await store.get_meta_raw('ws-1', 'conv-api') == '["route-plan"]'
    finally:
        await engine.dispose()
