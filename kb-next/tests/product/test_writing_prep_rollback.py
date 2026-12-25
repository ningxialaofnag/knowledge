"""W-06 / S-534：访谈/方案模型失败回滚本轮并允许同轮重试。

覆盖：
- A 访谈模型异常：不增有效轮次、回答持久化可重试、重启后重试只提交一次；
- B 访谈成功但方案/证据模型异常：不消耗轮次、回答保留、重试只提交一次；
- C 接近 max_rounds 失败不强制收尾/ready，成功后才按原规则进入确认；
- D 正常成功、首条请求与旧会话（无 pending 字段）语义不变。
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.entity.persistence.product import ProductConversation
from langbot.pkg.entity.persistence.transcript import Transcript
from langbot.pkg.product.conversations import ProductConversationStore
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepService,
)

CONV = 'conv-w06'
ANSWER = '各生产单位'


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


async def _env(tmp_path, *, create=True):
    """Open a fresh store/service stack on the same SQLite file.

    ``create=False`` simulates a process restart over persisted data: new
    in-memory locks/state, same database.
    """

    engine = create_async_engine(f'sqlite+aiosqlite:///{tmp_path}/w06.db')
    if create:
        async with engine.begin() as connection:
            await connection.run_sync(ProductConversation.__table__.create)
            await connection.run_sync(Transcript.__table__.create)
    store = ProductConversationStore(SimpleNamespace(persistence_mgr=_Persistence(engine)))
    ap = SimpleNamespace(
        workspace_service=_Workspace(),
        persistence_mgr=store.ap.persistence_mgr,
    )
    webchat = ProductWebChatService(ap, router=ProductRouter(), conversations=store)
    webchat.local_account_uuid = 'acct-1'
    webchat.skill_preloader = None
    webchat.route = None
    prep = ProductWritingPrepService(ap, webchat)
    prep._round_policy = lambda: (1, 3)  # type: ignore[method-assign]

    async def material_block(conversation, materials):
        return ''

    prep._material_block = material_block  # type: ignore[method-assign]
    return store, prep, webchat, engine


def _seed_state(
    *,
    answer_rounds=1,
    min_rounds=1,
    max_rounds=3,
    status='interviewing',
    ready=False,
):
    return {
        'prep_id': 'prep-w06',
        'status': status,
        'created_at': '',
        'original_text': '写一份冬季安全生产培训通知',
        'attachments': [],
        'model_uuid': '',
        'skill': '',
        'requested_skills': [],
        'profile_id': 'default',
        'profile': {'id': 'default', 'name': '默认', 'sections': []},
        'task_type': 'write',
        'answer_rounds': answer_rounds,
        'min_rounds': min_rounds,
        'max_rounds': max_rounds,
        'ready': ready,
        'brief': {'task': '写一份冬季安全生产培训通知', 'audience': '各生产单位'},
        'frontier': ['读者'],
        'dialogue': [{'role': 'assistant', 'text': '这份通知发给谁？'}],
        'timings': {},
        'plan_text': '',
    }


async def _seed(store, state=None):
    meta = {'writing_prep': state} if state is not None else {}
    return await store.ensure('ws-1', CONV, kind='writing', meta=meta)


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


async def _drain(service, conversation, text, **kwargs):
    return [item async for item in service.run_message(conversation, text, **kwargs)]


async def _state(store):
    conv = await store.get('ws-1', CONV)
    return conv['meta']['writing_prep']


def _persisted_answer(state: dict) -> str:
    """Failed-turn answer must survive in prep state (retryable), not transcript only."""

    pending = state.get('pending_turn') if isinstance(state.get('pending_turn'), dict) else {}
    text = str(pending.get('text') or '').strip()
    if text:
        return text
    for row in state.get('dialogue') or []:
        if not isinstance(row, dict) or row.get('role') != 'user':
            continue
        candidate = str(row.get('text') or '').strip()
        if candidate:
            return candidate
    return ''


def _user_rows(rows, text=ANSWER):
    return [row for row in rows if row['role'] == 'user' and row['content'] == text]


def _good_plan() -> str:
    return json.dumps(
        {
            'title': '关于开展冬季安全生产培训的通知',
            'sections': [{'title': '通知缘由', 'goal': '说明目的'}],
        },
        ensure_ascii=False,
    )


async def test_interview_failure_rolls_back_round_persists_answer_and_retry_commits_once(
    tmp_path,
):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=1, max_rounds=3))
    calls = {'interview': 0, 'plan': 0, 'evidence': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls[role] = calls.get(role, 0) + 1
        if role != 'interview':
            raise AssertionError(role)
        if calls['interview'] == 1:
            raise asyncio.TimeoutError('provider timeout')
        return _interview_output(
            'Q2 培训时间定在哪天？',
            {
                'ready': False,
                'frontier': ['培训时间'],
                'brief': {
                    'task': '写一份冬季安全生产培训通知',
                    'audience': ANSWER,
                    'must_include': ['培训时间'],
                },
            },
        )

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)
    before_view = prep.view(_seed_state(answer_rounds=1, max_rounds=3))

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER)

    persisted = await _state(store)
    assert persisted['answer_rounds'] == 1
    assert persisted['status'] == 'interviewing'
    assert not persisted.get('ready')
    assert prep.view(persisted)['round'] == before_view['round']
    assert prep.view(persisted)['plan_ready'] is False
    assert _persisted_answer(persisted) == ANSWER
    assert calls == {'interview': 1, 'plan': 0, 'evidence': 0}
    messages = await store.list_messages('ws-1', CONV)
    assert len(_user_rows(messages)) == 1
    await engine.dispose()

    # Simulate restart: new store/service over the same database file.
    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)
        assert events[-1]['type'] == 'result'
        final = await _state(store2)
        assert final['answer_rounds'] == 2
        assert final['status'] == 'interviewing'
        assert final['brief']['audience'] == ANSWER
        assert not final.get('pending_turn')
        assert calls == {'interview': 2, 'plan': 0, 'evidence': 0}
        dialogue_users = [
            row
            for row in final.get('dialogue') or []
            if isinstance(row, dict)
            and row.get('role') == 'user'
            and row.get('text') == ANSWER
        ]
        assert len(dialogue_users) == 1
        assert any(
            isinstance(row, dict)
            and row.get('role') == 'assistant'
            and 'Q2' in str(row.get('text') or '')
            for row in final.get('dialogue') or []
        )
        messages2 = await store2.list_messages('ws-1', CONV)
        assert len(_user_rows(messages2)) == 1
        assert len([row for row in messages2 if row['role'] == 'assistant' and 'Q2' in row['content']]) == 1
    finally:
        await engine2.dispose()


@pytest.mark.parametrize('failing_role', ['plan', 'evidence'])
async def test_plan_failure_after_interview_rolls_back_round_and_retry_commits_once(
    tmp_path, failing_role
):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=1, max_rounds=3))
    counts = {'interview': 0, 'plan': 0, 'evidence': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        counts[role] = counts.get(role, 0) + 1
        if role == 'interview':
            return _interview_output(
                '需求已清楚，正在整理方案。',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'audience': ANSWER,
                        'must_include': ['培训时间'],
                    },
                },
            )
        if role == failing_role and counts[role] == 1:
            raise asyncio.TimeoutError(f'{role} provider timeout')
        if role == 'plan':
            return _good_plan()
        return '{"items":[],"gaps":[]}'

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER)

    persisted = await _state(store)
    assert persisted['answer_rounds'] == 1
    assert persisted['status'] == 'interviewing'
    assert not persisted.get('ready')
    assert 'plan' not in persisted
    assert prep.view(persisted)['plan_ready'] is False
    assert _persisted_answer(persisted) == ANSWER
    messages = await store.list_messages('ws-1', CONV)
    assert len(_user_rows(messages)) == 1
    assert not any('确认并开始写作' in row['content'] for row in messages)
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)
        assert events[-1]['type'] == 'result'
        final = await _state(store2)
        assert final['answer_rounds'] == 2
        assert final['status'] == 'awaiting_confirm'
        assert final['ready'] is True
        assert final['plan']['title'] == '关于开展冬季安全生产培训的通知'
        assert final['evidence']['items'] == []
        assert '确认并开始写作' in final['plan_text']
        assert final['brief']['audience'] == ANSWER
        assert not final.get('pending_turn')
        dialogue_users = [
            row
            for row in final.get('dialogue') or []
            if isinstance(row, dict) and row.get('role') == 'user' and row.get('text') == ANSWER
        ]
        assert len(dialogue_users) == 1
        messages2 = await store2.list_messages('ws-1', CONV)
        assert len(_user_rows(messages2)) == 1
        assert sum(1 for row in messages2 if row.get('content') == final['plan_text']) == 1
    finally:
        await engine2.dispose()


async def test_near_max_interview_failure_does_not_force_close_before_success(tmp_path):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=2, max_rounds=3))
    counts = {'interview': 0, 'plan': 0, 'evidence': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        counts[role] = counts.get(role, 0) + 1
        if role == 'interview':
            if counts['interview'] == 1:
                raise asyncio.TimeoutError('provider timeout')
            # 成功时仍返回 ready=False；由后端按原规则在 max_rounds 强制收尾。
            return _interview_output(
                '',
                {
                    'ready': False,
                    'frontier': ['培训时间'],
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'audience': ANSWER,
                        'open_questions': ['培训时间'],
                    },
                },
            )
        if role == 'plan':
            return _good_plan()
        return '{"items":[],"gaps":[]}'

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER)

    persisted = await _state(store)
    assert persisted['answer_rounds'] == 2
    assert persisted['status'] == 'interviewing'
    assert not persisted.get('ready')
    assert 'plan' not in persisted
    assert prep.view(persisted)['round'] == 3
    assert prep.view(persisted)['plan_ready'] is False
    assert _persisted_answer(persisted) == ANSWER
    messages = await store.list_messages('ws-1', CONV)
    assert len(_user_rows(messages)) == 1
    assert len([row for row in messages if row['role'] == 'assistant']) == 0
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)
        assert events[-1]['type'] == 'result'
        final = await _state(store2)
        assert final['answer_rounds'] == 3
        assert final['status'] == 'awaiting_confirm'
        assert final['ready'] is True
        assert events[-1]['prep']['plan_ready'] is True
        assert final['plan']['sections']
        assert '确认并开始写作' in final['plan_text']
        assert counts['plan'] == 1 and counts['evidence'] == 1
    finally:
        await engine2.dispose()


async def test_stream_events_emits_rolled_back_prep_view_before_error(tmp_path):
    store, prep, webchat, engine = await _env(tmp_path, create=True)
    webchat.prep = prep
    await _seed(store, _seed_state(answer_rounds=1, max_rounds=3))
    calls = {'plan': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            return _interview_output(
                '需求已清楚，正在整理方案。',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'audience': ANSWER,
                        'must_include': ['培训时间'],
                    },
                },
            )
        if role == 'plan':
            calls['plan'] += 1
            raise asyncio.TimeoutError('plan provider timeout')
        return '{"items":[],"gaps":[]}'

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    try:
        events = [
            item async for item in webchat.stream_events(ANSWER, session_id=CONV)
        ]
    finally:
        await engine.dispose()

    prep_events = [
        item['prep'] for item in events
        if item.get('type') == 'writing_prep' and isinstance(item.get('prep'), dict)
    ]
    assert prep_events
    failed_view = prep_events[-1]
    assert failed_view['status'] == 'interviewing'
    assert failed_view['plan_ready'] is False
    types = [item.get('type') for item in events]
    assert 'error' in types
    assert events[-1]['type'] == 'run_end' and events[-1]['status'] == 'error'
    assert types.index('error') < types.index('run_end')
    assert calls['plan'] == 1


async def test_confirm_with_different_skills_is_rejected_instead_of_ignored(tmp_path):
    store, prep, webchat, engine = await _env(tmp_path, create=True)
    webchat.prep = prep
    state = _seed_state(status='awaiting_confirm', ready=True)
    state['requested_skills'] = ['gongwen']
    await _seed(store, state)
    try:
        events = [
            item async for item in webchat.stream_events(
                '确认并开始写作', session_id=CONV, prep_action='confirm',
                skills=['lunwen'],
            )
        ]
        saved = await _state(store)
    finally:
        await engine.dispose()
    assert saved['status'] == 'awaiting_confirm'
    assert any(
        item.get('type') == 'error' and '技能选择' in str(item.get('message') or '')
        for item in events
    )
    assert events[-1]['type'] == 'run_end' and events[-1]['status'] == 'error'


async def test_near_max_plan_failure_waits_for_success_before_force_close(tmp_path):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=2, max_rounds=3))
    counts = {'interview': 0, 'plan': 0, 'evidence': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        counts[role] = counts.get(role, 0) + 1
        if role == 'interview':
            # 有效轮次将到 max_rounds，后端会按原规则强制 ready 进入方案/证据。
            return _interview_output(
                '',
                {
                    'ready': False,
                    'frontier': ['培训时间'],
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'audience': ANSWER,
                        'open_questions': ['培训时间'],
                    },
                },
            )
        if role == 'plan' and counts['plan'] == 1:
            raise asyncio.TimeoutError('plan provider timeout')
        if role == 'plan':
            return _good_plan()
        return '{"items":[],"gaps":[]}'

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER)

    persisted = await _state(store)
    assert persisted['answer_rounds'] == 2
    assert persisted['status'] == 'interviewing'
    assert not persisted.get('ready')
    assert 'plan' not in persisted
    assert prep.view(persisted)['round'] == 3
    assert prep.view(persisted)['plan_ready'] is False
    assert _persisted_answer(persisted) == ANSWER
    messages = await store.list_messages('ws-1', CONV)
    assert len(_user_rows(messages)) == 1
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)
        assert events[-1]['type'] == 'result'
        final = await _state(store2)
        assert final['answer_rounds'] == 3
        assert final['status'] == 'awaiting_confirm'
        assert final['ready'] is True
        assert final['plan']['title'] == '关于开展冬季安全生产培训的通知'
        assert '确认并开始写作' in final['plan_text']
        messages2 = await store2.list_messages('ws-1', CONV)
        assert len(_user_rows(messages2)) == 1
        assert sum(1 for row in messages2 if row.get('content') == final['plan_text']) == 1
    finally:
        await engine2.dispose()


async def test_initial_request_failure_retry_keeps_normal_round_semantics(tmp_path):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, None)
    counts = {'interview': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'interview'
        counts['interview'] += 1
        if counts['interview'] == 1:
            raise asyncio.TimeoutError('provider timeout')
        return _interview_output(
            '这份通知发给谁？',
            {
                'ready': False,
                'frontier': ['读者'],
                'brief': {'task': '写一份冬季安全生产培训通知', 'audience': ANSWER},
            },
        )

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, '写一份冬季安全生产培训通知')

    persisted = await _state(store)
    assert persisted['answer_rounds'] == 0
    assert persisted['status'] == 'interviewing'
    assert not persisted.get('ready')
    assert _persisted_answer(persisted) == '写一份冬季安全生产培训通知'
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, '写一份冬季安全生产培训通知')
        assert events[-1]['type'] == 'result'
        final = await _state(store2)
        # 正常首条消息成功后的既有语义：answer_rounds 保持 0，展示轮次为 1。
        assert final['answer_rounds'] == 0
        assert final['status'] == 'interviewing'
        assert final['brief']['audience'] == ANSWER
        assert not final.get('pending_turn')
        messages = await store2.list_messages('ws-1', CONV)
        assert len(_user_rows(messages, '写一份冬季安全生产培训通知')) == 1
        dialogue_users = [
            row
            for row in final.get('dialogue') or []
            if isinstance(row, dict)
            and row.get('role') == 'user'
            and row.get('text') == '写一份冬季安全生产培训通知'
        ]
        assert len(dialogue_users) == 1
    finally:
        await engine2.dispose()


async def test_successful_turn_commits_without_pending_and_legacy_session_still_works(tmp_path):
    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    # 旧会话状态故意不带 pending_turn，验证前进兼容。
    legacy = _seed_state(answer_rounds=0, max_rounds=3)
    assert 'pending_turn' not in legacy
    await _seed(store, legacy)

    calls = {'interview': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            return _good_plan()
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        assert role == 'interview'
        calls['interview'] += 1
        if calls['interview'] == 1:
            return _interview_output(
                'Q1 这份通知发给谁？',
                {
                    'ready': False,
                    'frontier': ['读者'],
                    'brief': {'task': '写一份冬季安全生产培训通知', 'audience': '待确认'},
                },
            )
        return _interview_output(
            '',
            {
                'ready': True,
                'frontier': [],
                'brief': {'task': '写一份冬季安全生产培训通知', 'audience': ANSWER},
            },
        )

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)
    first = await _drain(prep, conv, ANSWER)
    assert first[-1]['type'] == 'result'
    state1 = await _state(store)
    assert state1['answer_rounds'] == 1
    assert state1['status'] == 'interviewing'
    assert not state1.get('pending_turn')
    assert state1['brief']['audience'] == '待确认'

    conv = await store.get('ws-1', CONV)
    second = await _drain(prep, conv, '是，按推荐')
    assert second[-1]['type'] == 'result'
    state2 = await _state(store)
    assert state2['answer_rounds'] == 2
    assert state2['status'] == 'awaiting_confirm'
    assert state2['plan']['sections']
    assert state2['brief']['audience'] == ANSWER
    assert not state2.get('pending_turn')

    # 正常成功后下一轮仍然只加 1 轮。
    conv = await store.get('ws-1', CONV)
    await _drain(prep, conv, '再改一下读者')
    state3 = await _state(store)
    assert state3['answer_rounds'] == 3
    assert state3['status'] == 'awaiting_confirm'
    messages = await store.list_messages('ws-1', CONV)
    assert len(_user_rows(messages, '再改一下读者')) == 1
    await engine.dispose()


ATT_A = {
    'id': 'art-a',
    'artifact_id': 'art-a',
    'name': 'a.txt',
    'size': 3,
    'sha256': 'a' * 64,
    'mime_type': 'text/plain',
}
ATT_B = {
    'id': 'art-b',
    'artifact_id': 'art-b',
    'name': 'b.txt',
    'size': 4,
    'sha256': 'b' * 64,
    'mime_type': 'text/plain',
}


async def test_same_text_new_attachments_replaces_pending_and_survives_failure(tmp_path):
    """失败带 A → 同文本带 B 再失败 → 重启后无附件重试复用 B 且只提交一次。"""

    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=1, max_rounds=3))
    calls = {'interview': 0}
    seen: list[list[dict]] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'interview'
        calls['interview'] += 1
        if calls['interview'] <= 2:
            raise asyncio.TimeoutError('provider timeout')
        return _interview_output(
            'Q2 附件里的要求都算数吗？',
            {
                'ready': False,
                'frontier': ['附件要求'],
                'brief': {
                    'task': '写一份冬季安全生产培训通知',
                    'audience': ANSWER,
                    'must_include': ['附件要求'],
                },
            },
        )

    async def spy_interview(conversation, state, user_text, attachments, materials, **kwargs):
        seen.append([dict(row) for row in attachments])
        return await original_interview(
            conversation, state, user_text, attachments, materials, **kwargs
        )

    original_interview = prep._interview_turn
    prep._call_agent = fake_agent  # type: ignore[method-assign]
    prep._interview_turn = spy_interview  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)

    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER, attachments=[ATT_A])

    first = await _state(store)
    assert first['answer_rounds'] == 1
    assert first['pending_turn']['attachments'] == [ATT_A]
    first_rows = _user_rows(await store.list_messages('ws-1', CONV))
    assert len(first_rows) == 1
    assert first_rows[0]['attachments'] == [ATT_A]

    conv = await store.get('ws-1', CONV)
    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER, attachments=[ATT_B])

    second = await _state(store)
    assert second['answer_rounds'] == 1
    assert second['status'] == 'interviewing'
    assert second['pending_turn']['attachments'] == [ATT_B]
    assert second['pending_turn']['transcript_appended'] is True
    second_rows = _user_rows(await store.list_messages('ws-1', CONV))
    assert len(second_rows) == 2
    assert second_rows[0]['attachments'] == [ATT_A]
    assert second_rows[1]['attachments'] == [ATT_B]
    assert seen == [[ATT_A], [ATT_B]]
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        retry_seen: list[list[dict]] = []
        original_interview2 = prep2._interview_turn

        async def spy_interview2(conversation, state, user_text, attachments, materials, **kwargs):
            retry_seen.append([dict(row) for row in attachments])
            return await original_interview2(
                conversation, state, user_text, attachments, materials, **kwargs
            )

        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        prep2._interview_turn = spy_interview2  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)  # 重试时不带附件
        assert events[-1]['type'] == 'result'
        assert retry_seen == [[ATT_B]]
        final = await _state(store2)
        assert final['answer_rounds'] == 2
        assert final['status'] == 'interviewing'
        assert final['brief']['audience'] == ANSWER
        assert not final.get('pending_turn')
        assert calls['interview'] == 3
        messages = await store2.list_messages('ws-1', CONV)
        rows = _user_rows(messages)
        assert len(rows) == 2
        assert rows[0]['attachments'] == [ATT_A]
        assert rows[1]['attachments'] == [ATT_B]
        dialogue_users = [
            row
            for row in final.get('dialogue') or []
            if isinstance(row, dict) and row.get('role') == 'user' and row.get('text') == ANSWER
        ]
        assert len(dialogue_users) == 1
    finally:
        await engine2.dispose()


async def test_same_text_retry_without_new_attachments_reuses_pending_and_no_duplicate_transcript(
    tmp_path,
):
    """同文本无新附件重试（含语义相同附件）沿用 pending，不重复 transcript。"""

    store, prep, _webchat, engine = await _env(tmp_path, create=True)
    await _seed(store, _seed_state(answer_rounds=1, max_rounds=3))
    calls = {'interview': 0}
    seen: list[list[dict]] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'interview'
        calls['interview'] += 1
        if calls['interview'] <= 2:
            raise asyncio.TimeoutError('provider timeout')
        return _interview_output(
            'Q2 附件里的要求都算数吗？',
            {
                'ready': False,
                'frontier': ['附件要求'],
                'brief': {'task': '写一份冬季安全生产培训通知', 'audience': ANSWER},
            },
        )

    original_interview = prep._interview_turn

    async def spy_interview(conversation, state, user_text, attachments, materials, **kwargs):
        seen.append([dict(row) for row in attachments])
        return await original_interview(
            conversation, state, user_text, attachments, materials, **kwargs
        )

    prep._call_agent = fake_agent  # type: ignore[method-assign]
    prep._interview_turn = spy_interview  # type: ignore[method-assign]
    conv = await store.get('ws-1', CONV)
    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER, attachments=[ATT_A])

    # 语义相同的附件重试（多带瞬态字段）仍算同一轮，不重复追加 user transcript。
    same_semantics = {**ATT_A, 'name': 'renamed.txt', 'material_added': False}
    conv = await store.get('ws-1', CONV)
    with pytest.raises(asyncio.TimeoutError):
        await _drain(prep, conv, ANSWER, attachments=[same_semantics])
    second = await _state(store)
    assert second['pending_turn']['attachments'] == [ATT_A]
    rows = _user_rows(await store.list_messages('ws-1', CONV))
    assert len(rows) == 1
    assert rows[0]['attachments'] == [ATT_A]
    assert len(seen) == 2 and seen[1] == [same_semantics]
    await engine.dispose()

    store2, prep2, _webchat2, engine2 = await _env(tmp_path, create=False)
    try:
        retry_seen: list[list[dict]] = []
        original_interview2 = prep2._interview_turn

        async def spy_interview2(conversation, state, user_text, attachments, materials, **kwargs):
            retry_seen.append([dict(row) for row in attachments])
            return await original_interview2(
                conversation, state, user_text, attachments, materials, **kwargs
            )

        prep2._call_agent = fake_agent  # type: ignore[method-assign]
        prep2._interview_turn = spy_interview2  # type: ignore[method-assign]
        conv2 = await store2.get('ws-1', CONV)
        events = await _drain(prep2, conv2, ANSWER)
        assert events[-1]['type'] == 'result'
        assert retry_seen == [[ATT_A]]
        final = await _state(store2)
        assert final['answer_rounds'] == 2
        assert not final.get('pending_turn')
        assert calls['interview'] == 3
        rows = _user_rows(await store2.list_messages('ws-1', CONV))
        assert len(rows) == 1
        assert rows[0]['attachments'] == [ATT_A]
    finally:
        await engine2.dispose()
