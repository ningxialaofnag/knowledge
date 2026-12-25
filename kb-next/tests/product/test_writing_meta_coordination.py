"""W-04 / S-533：会话 meta 单写者与 writing_pipeline run_id 回归。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.entity.persistence.product import ProductConversation
from langbot.pkg.entity.persistence.transcript import Transcript
from langbot.pkg.product.conversations import ProductConversationStore
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import ProductWritingReadinessError
from langbot.pkg.product.writing_pipeline import (
    apply_run_end,
    apply_writing_event,
    begin_prep,
    begin_writing,
    new_pipeline,
    normalize_pipeline,
    set_outputs,
)
from langbot.pkg.product.writing_prep import ProductWritingPrepService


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


class _DelayedPersistence:
    """Real SQLite persistence that yields after SELECT to expose read/write races."""

    def __init__(self, engine, *, delay_select: float = 0.0) -> None:
        self.engine = engine
        self.delay_select = delay_select

    async def execute_async(self, statement):
        async with self.engine.begin() as connection:
            result = await connection.execute(statement)
            rows = result.fetchall() if result.returns_rows else []
            rowcount = result.rowcount
        if self.delay_select and getattr(statement, 'is_select', False):
            await asyncio.sleep(self.delay_select)
        return _Result(rows, rowcount)

    def get_db_engine(self):
        return self.engine


async def _store(tmp_path, *, delay_select: float = 0.0):
    engine = create_async_engine(f'sqlite+aiosqlite:///{tmp_path}/meta.db')
    async with engine.begin() as connection:
        await connection.run_sync(ProductConversation.__table__.create)
        await connection.run_sync(Transcript.__table__.create)
    persistence = _DelayedPersistence(engine, delay_select=delay_select)
    return ProductConversationStore(SimpleNamespace(persistence_mgr=persistence)), engine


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
        'prep_id': 'prep-1',
        'status': 'awaiting_confirm',
        'original_text': '写一份通知',
        'skill': 'gongwen',
        'requested_skills': ['gongwen', 'ehs-expert'],
        'profile_id': 'gongwen',
        'task_type': 'write',
        'route_version': 'v1',
        'route_plan': {
            'title': '通知方案',
            'skills': [
                {'id': 'gongwen', 'role': 'writing'},
                {'id': 'ehs-expert', 'role': 'domain'},
            ],
            'sections': [{'title': '正文'}],
            'frozen': False,
        },
        'skills': ['gongwen', 'ehs-expert'],
        'versions': [{'version_no': 1, 'case_id': 'case-1'}],
        'version_no': 1,
        'body_written': False,
        'outputs': [],
    }


async def test_prep_and_pipeline_updates_do_not_lose_each_other_fields(tmp_path):
    """prep 保存状态与 pipeline 增量并发交错，route/skills/versions/其他 meta 都要留下。"""

    store, engine = await _store(tmp_path, delay_select=0.05)
    try:
        service = _service(store)
        prep = ProductWritingPrepService(SimpleNamespace(), service)
        await store.ensure(
            'ws-1',
            'conv-race',
            kind='writing',
            meta={
                'writing_prep': _prep_state(),
                'writing_pipeline': begin_writing(new_pipeline(), run_id='run-1'),
                'custom_keep': {'owner': 'unchanged'},
            },
        )
        next_state = _prep_state()
        next_state.update(
            {
                'status': 'writing',
                'body_written': True,
                'version_no': 2,
                'versions': [
                    {'version_no': 1, 'case_id': 'case-1'},
                    {'version_no': 2, 'case_id': 'case-2'},
                ],
            }
        )

        async def save_prep():
            await prep._persist('conv-race', next_state)

        async def save_pipeline():
            await service._update_pipeline(
                'conv-race',
                lambda cur: apply_writing_event(
                    cur,
                    {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-1'},
                )[0],
            )

        await asyncio.gather(save_prep(), save_pipeline())
        conversation = await store.get('ws-1', 'conv-race')
        meta = conversation['meta']
        state = meta['writing_prep']
        assert state['status'] == 'writing'
        assert state['body_written'] is True
        assert state['route_plan']['skills'][0]['id'] == 'gongwen'
        assert state['requested_skills'] == ['gongwen', 'ehs-expert']
        assert state['skills'] == ['gongwen', 'ehs-expert']
        assert [item['case_id'] for item in state['versions']] == ['case-1', 'case-2']
        pipeline = meta['writing_pipeline']
        states = {item['role']: item['state'] for item in pipeline['roles']}
        assert states['draft'] == 'running'
        assert meta['custom_keep'] == {'owner': 'unchanged'}
    finally:
        await engine.dispose()


async def test_single_writer_meta_updates_are_serialized_per_conversation(tmp_path):
    """同一会话的 meta 回调串行执行；不同会话互不阻塞。"""

    store, engine = await _store(tmp_path, delay_select=0.02)
    try:
        await store.ensure('ws-1', 'conv-a', kind='chat')
        await store.ensure('ws-1', 'conv-b', kind='chat')
        order: list[str] = []

        async def writer(label: str):
            def mutator(meta):
                order.append(f'enter-{label}')
                meta.setdefault('seen', []).append(label)
                return meta

            await store.update_meta('ws-1', 'conv-a', mutator)
            order.append(f'exit-{label}')

        await asyncio.gather(writer('one'), writer('two'))
        assert order in (
            ['enter-one', 'exit-one', 'enter-two', 'exit-two'],
            ['enter-two', 'exit-two', 'enter-one', 'exit-one'],
        )
        meta = (await store.get('ws-1', 'conv-a'))['meta']
        assert sorted(meta['seen']) == ['one', 'two']

        await store.update_meta('ws-1', 'conv-b', lambda meta: {**meta, 'b': 1})
        assert (await store.get('ws-1', 'conv-b'))['meta']['b'] == 1
    finally:
        await engine.dispose()


class _SingleWriterSpy:
    """Wraps the real store and fails if a production path still writes full meta."""

    def __init__(self, inner: ProductConversationStore) -> None:
        self.inner = inner
        self.update_meta_calls: list[str] = []
        self.full_meta_updates: list[str] = []

    async def get(self, *args, **kwargs):
        return await self.inner.get(*args, **kwargs)

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        if 'meta' in kwargs:
            self.full_meta_updates.append(str(conversation_uuid))
            raise AssertionError('不得绕过统一 meta 入口整份覆盖 meta_json')
        return await self.inner.update(workspace_uuid, conversation_uuid, **kwargs)

    async def update_meta(self, workspace_uuid, conversation_uuid, updater):
        self.update_meta_calls.append(str(conversation_uuid))
        return await self.inner.update_meta(workspace_uuid, conversation_uuid, updater)

    def __getattr__(self, name):
        return getattr(self.inner, name)


async def test_prep_and_pipeline_meta_writes_go_through_store_single_writer(tmp_path):
    store, engine = await _store(tmp_path)
    try:
        spy = _SingleWriterSpy(store)
        service = _service(spy)
        prep = ProductWritingPrepService(SimpleNamespace(), service)
        await store.ensure('ws-1', 'conv-single', kind='writing', meta={})

        state = _prep_state()
        state['prep_id'] = 'prep-written'
        await prep._persist('conv-single', state)
        await service._persist_pipeline(
            'conv-single', begin_writing(new_pipeline(), run_id='run-single')
        )
        await service._update_pipeline(
            'conv-single',
            lambda cur: apply_writing_event(
                cur,
                {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-single'},
            )[0],
        )

        assert spy.full_meta_updates == []
        assert len(spy.update_meta_calls) == 3
        meta = (await store.get('ws-1', 'conv-single'))['meta']
        assert meta['writing_prep']['prep_id'] == 'prep-written'
        assert meta['writing_pipeline']['run_id'] == 'run-single'
        assert {item['role']: item['state'] for item in meta['writing_pipeline']['roles']}[
            'draft'
        ] == 'running'
    finally:
        await engine.dispose()


def test_pipeline_run_id_rejects_stale_events_and_keeps_current_merge():
    pipeline = begin_writing(new_pipeline(), task='write', run_id='run-new')
    assert pipeline['run_id'] == 'run-new'

    stale, changed = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-old'}
    )
    assert changed is False
    assert {item['role']: item['state'] for item in stale['roles']}['draft'] == 'pending'
    assert stale['round'] == pipeline['round']
    assert stale['run_id'] == 'run-new'

    missing, changed = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1}
    )
    assert changed is False
    assert {item['role']: item['state'] for item in missing['roles']}['draft'] == 'pending'

    current, changed = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-new'}
    )
    assert changed is True
    assert {item['role']: item['state'] for item in current['roles']}['draft'] == 'running'


def test_pipeline_completion_and_outputs_are_scoped_to_the_current_run():
    pipeline = begin_writing(new_pipeline(), task='write', run_id='run-new')
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1, 'run_id': 'run-new'}
    )
    stale_end = apply_run_end(pipeline, 'completed', run_id='run-old')
    assert stale_end['status'] == 'writing'
    stale_outputs = set_outputs(
        pipeline,
        [{'key': 'docx', 'name': '旧.docx', 'kind': 'docx', 'artifact_id': 'old-art'}],
        case_id='old-case',
        run_id='run-old',
    )
    assert stale_outputs['outputs'] == []
    assert stale_outputs['case_id'] == ''

    ended = apply_run_end(pipeline, 'completed', run_id='run-new')
    assert ended['status'] == 'ended'
    outputs = set_outputs(
        ended,
        [{'key': 'docx', 'name': '新.docx', 'kind': 'docx', 'artifact_id': 'new-art'}],
        case_id='new-case',
        run_id='run-new',
    )
    assert [item['artifact_id'] for item in outputs['outputs']] == ['new-art']
    assert outputs['case_id'] == 'new-case'


def test_legacy_pipeline_without_run_id_reads_and_upgrades_on_next_run():
    legacy = new_pipeline()
    legacy.pop('run_id')
    legacy['status'] = 'writing'
    normalized = normalize_pipeline(legacy)
    assert normalized['run_id'] == ''

    # 旧数据没有 run_id：旧格式（无 run_id）事件仍可继续合并，读取不失败。
    continued, changed = apply_writing_event(
        normalized, {'role': 'draft', 'state': 'started', 'round': 1}
    )
    assert changed is True
    assert {item['role']: item['state'] for item in continued['roles']}['draft'] == 'running'

    # 新 run 开始后写入 run_id；旧格式事件（无 run_id）不再能改当前状态。
    upgraded = begin_writing(continued, task='write', run_id='run-upgraded')
    assert upgraded['run_id'] == 'run-upgraded'
    rejected, changed = apply_writing_event(
        upgraded, {'role': 'initial', 'state': 'started', 'round': 1}
    )
    assert changed is False
    assert {item['role']: item['state'] for item in rejected['roles']}['initial'] == 'pending'
    accepted, changed = apply_writing_event(
        upgraded,
        {'role': 'initial', 'state': 'started', 'round': 1, 'run_id': 'run-upgraded'},
    )
    assert changed is True
    assert {item['role']: item['state'] for item in accepted['roles']}['initial'] == 'running'


def test_begin_prep_accepts_run_scope_for_pipeline_progress():
    """prep 阶段同样以一次流水线运行标识串起来，旧 prep 进度不能落到新一轮。"""

    pipeline = begin_prep(new_pipeline(), fresh=True, run_id='prep-run')
    assert pipeline['run_id'] == 'prep-run'
    stale = begin_prep(pipeline, fresh=True, run_id='prep-new')
    assert stale['run_id'] == 'prep-new'


def _readiness_writing_state(text: str = '写一份通知') -> dict:
    state = _prep_state()
    state.update(
        {
            'brief': {'task': text},
            'plan': {'sections': []},
            'evidence': {'items': [], 'gaps': []},
            'plan_text': '方案已备好',
            'answer_rounds': 2,
            'min_rounds': 2,
            'max_rounds': 5,
            'profile_id': '',
            'model_uuid': '',
        }
    )
    return state


_READINESS = {
    'blocking': True,
    'title': '还不能开始写作',
    'summary': '缺写作工具',
    'issues': [
        {
            'kind': 'tool',
            'tool': 'demo_search',
            'message': '插件未启用',
            'fix': '去启用插件',
        }
    ],
}


def _pipeline_of(meta: dict) -> dict:
    return meta['writing_pipeline']


async def test_readiness_backfill_still_reopens_its_own_run(tmp_path):
    """正常 readiness 失败回填仍把本次 run 的 pipeline 退回 awaiting_confirm。"""

    store, engine = await _store(tmp_path)
    try:
        service = _service(store)
        await store.ensure(
            'ws-1',
            'conv-readiness-normal',
            kind='writing',
            meta={'writing_prep': _readiness_writing_state()},
        )

        async def runner(request, emit):
            raise ProductWritingReadinessError('缺写作工具', _READINESS)

        service.writing_runner = runner
        events = [
            event
            async for event in service.stream_events(
                '确认并开始写作',
                session_id='conv-readiness-normal',
                prep_action='confirm',
            )
        ]
        pipeline_events = [
            event['pipeline']
            for event in events
            if event.get('type') == 'pipeline' and isinstance(event.get('pipeline'), dict)
        ]
        run_id = pipeline_events[0]['run_id']
        assert run_id
        assert pipeline_events[-1]['run_id'] == run_id
        assert pipeline_events[-1]['status'] == 'awaiting_confirm'

        conversation = await store.get('ws-1', 'conv-readiness-normal')
        meta = conversation['meta']
        pipeline = _pipeline_of(meta)
        assert pipeline['run_id'] == run_id
        assert pipeline['status'] == 'awaiting_confirm'
        assert meta['writing_prep']['status'] == 'awaiting_confirm'
        assert '_confirm_retry' not in meta['writing_prep']
        assert any(event.get('type') == 'writing_prep' for event in events)
    finally:
        await engine.dispose()


async def test_readiness_backfill_cannot_overwrite_pipeline_of_newer_run(tmp_path):
    """旧 run 在 readiness 回填窗口内不能把新 run B 的 pipeline 改回 awaiting_confirm。"""

    store, engine = await _store(tmp_path)
    try:
        service = _service(store)
        await store.ensure(
            'ws-1',
            'conv-readiness-race',
            kind='writing',
            meta={'writing_prep': _readiness_writing_state()},
        )

        async def runner_a(request, emit):
            raise ProductWritingReadinessError('缺写作工具', _READINESS)

        service.writing_runner = runner_a
        a_reopened = asyncio.Event()
        release_a = asyncio.Event()
        original_reopen = service.prep.reopen_after_readiness

        async def delayed_reopen(conversation_uuid, *, error=''):
            # 先让 A 的 readiness 回填把 prep 退回 awaiting_confirm，再停住，
            # 留出新 run B 可以确认并 begin_writing 的真实窗口。
            state = await original_reopen(conversation_uuid, error=error)
            a_reopened.set()
            await release_a.wait()
            return state

        service.prep.reopen_after_readiness = delayed_reopen
        a_events: list[dict] = []

        async def consume_a():
            async for event in service.stream_events(
                '确认并开始写作',
                session_id='conv-readiness-race',
                prep_action='confirm',
            ):
                a_events.append(event)

        b_started = asyncio.Event()
        release_b = asyncio.Event()

        async def runner_b(request, emit):
            b_started.set()
            await release_b.wait()
            await emit({'type': 'text', 'text': 'B 成稿'})
            return {'final_text': 'B 成稿', 'run_id': 'b-result', 'outcome': 'completed'}

        a_task = asyncio.create_task(consume_a())
        b_events: list[dict] = []
        b_task = None
        try:
            await asyncio.wait_for(a_reopened.wait(), timeout=5)
            service.writing_runner = runner_b

            async def consume_b():
                async for event in service.stream_events(
                    '确认并开始写作',
                    session_id='conv-readiness-race',
                    prep_action='confirm',
                ):
                    b_events.append(event)

            b_task = asyncio.create_task(consume_b())
            await asyncio.wait_for(b_started.wait(), timeout=5)
            before_a_update = _pipeline_of(
                (await store.get('ws-1', 'conv-readiness-race'))['meta']
            )
            b_run_id = before_a_update['run_id']
            assert b_run_id
            assert before_a_update['status'] == 'writing'
            assert b_run_id != _first_pipeline_run_id(a_events)

            # 放行 A 的 readiness 回填收尾；它不能覆盖 B 的 pipeline。
            release_a.set()
            await asyncio.wait_for(a_task, timeout=5)
            after_a_update = _pipeline_of(
                (await store.get('ws-1', 'conv-readiness-race'))['meta']
            )
            assert after_a_update['run_id'] == b_run_id
            assert after_a_update['status'] == 'writing'
            assert [role['state'] for role in after_a_update['roles']] == [
                role['state'] for role in before_a_update['roles']
            ]
            errors_a = [event for event in a_events if event.get('type') == 'error']
            assert errors_a and errors_a[-1]['code'] == 'writing_readiness'

            # B 仍能正常完成，结果留在 B 自己名下。
            release_b.set()
            await asyncio.wait_for(b_task, timeout=5)
            final = _pipeline_of((await store.get('ws-1', 'conv-readiness-race'))['meta'])
            assert final['run_id'] == b_run_id
            assert final['status'] == 'ended'
            assert b_events and b_events[-1]['type'] == 'run_end'
            assert b_events[-1]['status'] == 'completed'
            prep_state = (await store.get('ws-1', 'conv-readiness-race'))['meta'][
                'writing_prep'
            ]
            assert prep_state['status'] == 'completed'
        finally:
            release_a.set()
            release_b.set()
            for task in (a_task, b_task):
                if task is None:
                    continue
                if not task.done():
                    task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
    finally:
        await engine.dispose()


def _first_pipeline_run_id(events: list[dict]) -> str:
    for event in events:
        if event.get('type') == 'pipeline' and isinstance(event.get('pipeline'), dict):
            return str(event['pipeline'].get('run_id') or '')
    return ''
