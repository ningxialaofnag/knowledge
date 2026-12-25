"""W-09 / S-513：writing 状态租约、启动/请求对账恢复、finish 幂等可重试、取消/放弃。

覆盖：
- 确认即持久化 run_id/started_at/lease_seconds/lease_until，运行中租约 = 既有运行超时 + 缓冲；
  本次 run_id 贯通 prep 状态、pipeline 与 finish；正常完成只落一次；
- 租约内不误回收、并发检查仍拒绝；超时后由启动对账 / 下一次读取/请求恢复为确认卡，
  不丢已确认正文与旧版本，pipeline 同步回确认态并轮换 run_id；
- 旧会话无 lease/run_id 的 writing 也能按 confirmed_at + 时长恢复，不会永久锁死；
- finish 同 run 重复幂等、迟到旧 run 不覆盖新 run、持久化失败后可重试；
- 显式取消/放弃释放 writing 回到可继续确认卡，幂等且可重试，取消后旧 run 不再写回；
- 启动 initialize 与 HTTP /api/chat/prep/cancel 入口。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from quart import Quart

from langbot.pkg.product import writing_prep as wp
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductChatError, ProductWebChatService
from langbot.pkg.product.writing_prep import ProductWritingPrepError

CONV = 'conv-w09'
OLD_BODY = '上一版真正正文。'


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _Conversations:
    """与既有写作测试同形态的内存会话库：meta 单键读改写，保留其余键。"""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}
        self.list_calls: list[int] = []

    def add(self, sid: str, state: dict, *, pipeline: dict | None = None, messages=None) -> dict:
        meta = {'writing_prep': state}
        if pipeline is not None:
            meta['writing_pipeline'] = pipeline
        row = {
            'id': sid,
            'uuid': sid,
            'workspace_uuid': 'ws-1',
            'title': '写作租约测试',
            'kind': 'writing',
            'source': 'web',
            'agent_uuid': 'agent-1',
            'model_uuid': None,
            'material_sid': sid,
            'legacy': False,
            'read_only': False,
            'archived': False,
            'meta': meta,
        }
        self.rows[sid] = row
        self.messages[sid] = list(messages or [])
        return row

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        conversation_uuid = conversation_uuid or f'conv-{len(self.rows) + 1}'
        if conversation_uuid in self.rows:
            return self.rows[conversation_uuid]
        return self.add(conversation_uuid, _state())

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        row = self.rows.get(conversation_uuid)
        if row and title:
            row['title'] = title

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        row = self.rows.get(conversation_uuid)
        if row is not None and 'meta' in kwargs:
            row['meta'] = kwargs['meta']
        return row

    async def update_meta(self, workspace_uuid, conversation_uuid, updater):
        row = self.rows.get(conversation_uuid)
        if row is None:
            return None
        meta = dict(row.get('meta')) if isinstance(row.get('meta'), dict) else {}
        updated = updater(meta)
        if updated is None:
            return meta
        row['meta'] = updated
        return updated

    async def list(self, workspace_uuid, **kwargs):
        self.list_calls.append(int(kwargs.get('limit') or 30))
        return list(self.rows.values())

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        item = {
            'role': kwargs.get('role'),
            'content': kwargs.get('content'),
            'metadata': kwargs.get('metadata') or {},
        }
        self.messages.setdefault(conversation_uuid, []).append(item)
        return item


def _service():
    conversations = _Conversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service.local_account_uuid = 'acct-1'
    service.prep.skill_preloader = None
    service.route = None

    async def _no_materials(conversation, materials):
        return ''

    service.prep._material_block = _no_materials
    return service, conversations


def _state(
    *,
    status: str = 'awaiting_confirm',
    body_written: bool = False,
    last_body: str = '',
    case_id: str = '',
    outputs=None,
    versions=None,
    version_no: int = 1,
    confirmed_at: str = '',
    include_body_flag: bool = True,
):
    state = {
        'prep_id': 'prep-w09',
        'status': status,
        'created_at': '2026-12-25 20:00:00',
        'original_text': '写一份冬季安全生产培训通知',
        'attachments': [],
        'model_uuid': '',
        'skill': '',
        'requested_skills': [],
        'profile_id': '',
        'answer_rounds': 2,
        'min_rounds': 2,
        'max_rounds': 5,
        'brief': {'task': '写一份冬季安全生产培训通知'},
        'plan': {'title': '冬季安全生产培训通知', 'sections': [{'title': '培训安排'}]},
        'evidence': {'items': [], 'gaps': []},
        'plan_text': '【方案已备好，确认后写正文】',
        'task_type': 'write',
        'route_plan': {'skills': [], 'frozen': False},
        'skills': [],
        'route_version': '',
        'version_no': version_no,
        'versions': list(versions or []),
        'last_body': last_body,
        'case_id': case_id,
        'outputs': list(outputs or []),
        'confirmed_at': confirmed_at,
        'finished_at': '',
        'switch_pending': None,
    }
    if include_body_flag:
        state['body_written'] = body_written
    return state


def _old_version(body: str = OLD_BODY) -> dict:
    return {
        'version': 1,
        'created_at': '2026-12-25 19:00:00',
        'archived_at': '2026-12-25 20:00:00',
        'archived_reason': 'switch_rewrite',
        'status': 'completed',
        'body': body,
        'case_id': 'case-old',
        'outputs': [{'name': '旧稿.docx', 'artifact_id': 'art-old', 'kind': 'docx'}],
        'route_plan': {'skills': []},
        'skills': ['gongwen'],
    }


def _prep(conversations, sid: str = CONV) -> dict:
    return conversations.rows[sid]['meta']['writing_prep']


def _pipeline(conversations, sid: str = CONV) -> dict:
    return conversations.rows[sid]['meta']['writing_pipeline']


async def _collect(service, text: str, **kwargs) -> list[dict]:
    return [event async for event in service.stream_events(text, **kwargs)]


def _good_runner(text: str = '成稿正文。', case_id: str = 'case-w09'):
    async def runner(request, emit):
        await emit({'type': 'text', 'text': text})
        return {
            'final_text': text,
            'case_id': case_id,
            'outcome': 'completed',
            'deliverables': {
                'docx': {
                    'name': '冬季安全生产培训通知.docx',
                    'kind': 'docx',
                    'artifact_id': 'art-w09',
                }
            },
        }

    return runner


def _seed_old_version_state(conversations):
    conversations.add(
        CONV,
        _state(
            body_written=True,
            last_body=OLD_BODY,
            case_id='case-old',
            outputs=[{'name': '旧稿.docx', 'artifact_id': 'art-old', 'kind': 'docx'}],
            versions=[_old_version()],
            version_no=2,
        ),
        messages=[{'role': 'assistant', 'content': OLD_BODY}],
    )


def _expire(conversations, sid: str = CONV) -> None:
    state = _prep(conversations, sid)
    state['started_at'] = '2026-01-01 00:00:00'
    state['lease_until'] = '2026-01-01 00:05:00'


# --------------------------------------------------------------------------- A


async def test_confirm_persists_lease_and_run_id_before_running():
    service, conversations = _service()
    conversations.add(CONV, _state())
    state = await service.prep.confirm({'uuid': CONV})
    assert state['status'] == 'writing'
    assert state.get('run_id'), '确认后必须持久化本次 run_id'
    assert state.get('started_at') == state.get('confirmed_at')
    assert state.get('lease_seconds') == wp.writing_lease_seconds()
    assert state.get('lease_until')
    # 租约来自既有运行超时 + 清理缓冲，不是写死的 5 分钟锁。
    assert state['lease_seconds'] >= wp.run_timeout_seconds()
    persisted = _prep(conversations)
    assert persisted.get('run_id') == state['run_id']
    assert persisted.get('lease_until') == state['lease_until']
    # 状态已带 run_id 后，不带 run_id 的 finish 不能冒充当前 run 推进状态。
    no_run = await service.prep.finish(
        CONV, status='completed', body='没有 run_id 的 finish。', pipeline={}
    )
    assert no_run['status'] == 'writing'
    assert _prep(conversations)['status'] == 'writing'


async def test_normal_completion_writes_once_and_same_run_finish_is_idempotent():
    service, conversations = _service()
    conversations.add(CONV, _state())
    seen: dict[str, dict] = {}

    async def runner(request, emit):
        row = conversations.rows[CONV]
        seen['prep'] = dict(row['meta']['writing_prep'])
        seen['pipeline'] = dict(row['meta'].get('writing_pipeline') or {})
        await emit({'type': 'text', 'text': '成稿正文。'})
        return {
            'final_text': '成稿正文。',
            'case_id': 'case-w09',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': '定稿.docx', 'kind': 'docx', 'artifact_id': 'art-w09'}
            },
        }

    service.writing_runner = runner
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'completed'
    # 运行中的 prep 状态与 pipeline 必须共享同一个本次 run_id 且带租约。
    assert seen['prep']['status'] == 'writing'
    assert seen['prep'].get('run_id')
    assert seen['prep'].get('lease_until')
    assert seen['pipeline'].get('run_id') == seen['prep']['run_id']

    state = _prep(conversations)
    assert state['status'] == 'completed'
    assert state['last_body'] == '成稿正文。'
    assert state['body_written'] is True
    assert state.get('lease_until') in (None, '')
    assert state.get('lease_seconds') in (None, '')
    finished_at = state['finished_at']
    assistant = [m for m in conversations.messages[CONV] if m['role'] == 'assistant']
    assert len(assistant) == 1

    # 同一 run 重复 finish：不重复推进、不覆盖已写正文、不重写 finished_at。
    again = await service.prep.finish(
        CONV,
        status='completed',
        body='重复正文',
        pipeline={'outputs': [{'name': '重复.docx', 'artifact_id': 'art-dup'}]},
        run_id=state['run_id'],
    )
    assert again['status'] == 'completed'
    assert again['last_body'] == '成稿正文。'
    assert again['finished_at'] == finished_at
    assert again['outputs'][0]['artifact_id'] == 'art-w09'
    assert len([m for m in conversations.messages[CONV] if m['role'] == 'assistant']) == 1


# --------------------------------------------------------------------------- B


async def test_active_lease_is_not_reclaimed_and_writing_still_blocks():
    service, conversations = _service()
    conversations.add(CONV, _state())
    state = await service.prep.confirm({'uuid': CONV})
    run_id = state['run_id']

    # 租约仍有效：对账不得回收，后续请求/接口仍被 writing 拦住。
    kept = await service.prep.reconcile_expired(CONV)
    assert kept['status'] == 'writing'
    assert kept['run_id'] == run_id
    with pytest.raises(ProductWritingPrepError):
        await service.prep.confirm({'uuid': CONV})
    with pytest.raises(ProductWritingPrepError):
        await service.prep.adjust_route({'uuid': CONV}, [])
    with pytest.raises(ProductWritingPrepError):
        await service.prep.request_switch({'uuid': CONV}, [])
    with pytest.raises(ProductChatError):
        await _collect(service, '帮我写一份通知', session_id=CONV)

    # 批量启动对账也不碰有效租约。
    recovered = await service.prep.reconcile_expired_writes()
    assert recovered == 0
    assert _prep(conversations)['status'] == 'writing'
    assert _prep(conversations)['run_id'] == run_id


async def test_expired_lease_reconcile_restores_confirm_card_and_keeps_versions():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    state = await service.prep.confirm({'uuid': CONV})
    run_id = state['run_id']
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': run_id,
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }
    _expire(conversations)

    recovered = await service.prep.reconcile_expired(CONV)
    assert recovered['status'] == 'awaiting_confirm'
    assert recovered['body_written'] is True
    assert recovered['last_body'] == OLD_BODY
    assert recovered['case_id'] == 'case-old'
    assert recovered['outputs'][0]['artifact_id'] == 'art-old'
    assert recovered['versions'] == [_old_version()]
    assert recovered['version_no'] == 2
    assert recovered['route_plan']['frozen'] is False
    assert recovered.get('lease_until') in (None, '')
    assert recovered.get('lease_seconds') in (None, '')
    assert recovered.get('notice') == wp.WRITING_RECOVER_NOTICE
    pipeline = _pipeline(conversations)
    assert pipeline['status'] == 'awaiting_confirm'
    assert pipeline['run_id'] != run_id, '恢复后 pipeline run_id 必须轮换，拒绝旧 run 事件'
    assert '【方案已备好' not in recovered['last_body']

    # 迟到旧 run 的 finish 不得覆盖已恢复的确认卡。
    late = await service.prep.finish(
        CONV, status='completed', body='崩溃后迟到正文。', pipeline={}, run_id=run_id
    )
    assert late['status'] == 'awaiting_confirm'
    assert late['last_body'] == OLD_BODY

    # 再次确认可重试，版本不重复归档，正常完成后只落一次新正文。
    service.writing_runner = _good_runner('重试后的新正文。')
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'completed'
    state = _prep(conversations)
    assert state['status'] == 'completed'
    assert state['last_body'] == '重试后的新正文。'
    assert state['versions'] == [_old_version()]
    assert state['version_no'] == 2
    assert len([m for m in conversations.messages[CONV] if m['role'] == 'assistant']) == 2


async def test_legacy_writing_without_lease_recovers_only_after_timeout():
    service, conversations = _service()
    # 旧会话没有 run_id/started_at/lease_until，但 confirmed_at 已远超默认租约。
    old = _state(status='writing', confirmed_at='2026-01-01 00:00:00')
    conversations.add(CONV, old)
    recovered = await service.prep.reconcile_expired(CONV)
    assert recovered['status'] == 'awaiting_confirm'
    assert recovered['body_written'] is False
    assert recovered.get('notice') == wp.WRITING_RECOVER_NOTICE

    # 刚确认的旧格式 writing 仍在默认租约内，不能误回收。
    fresh_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conversations.add('conv-fresh', _state(status='writing', confirmed_at=fresh_time))
    kept = await service.prep.reconcile_expired('conv-fresh')
    assert kept['status'] == 'writing'

    # 连 confirmed_at 都没有的旧 writing 不能让会话永久锁死。
    conversations.add('conv-timeless', _state(status='writing'))
    released = await service.prep.reconcile_expired('conv-timeless')
    assert released['status'] == 'awaiting_confirm'


async def test_history_and_stream_next_request_recover_expired_writing():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    await service.prep.confirm({'uuid': CONV})
    _expire(conversations)

    # 下一次读取（打开会话/刷新）即可恢复，无需手工改库。
    payload = await service.history(CONV)
    assert payload['prep']['status'] == 'awaiting_confirm'
    assert payload['prep']['body_written'] is True
    assert payload['prep']['notice'] == wp.WRITING_RECOVER_NOTICE
    assert _prep(conversations)['last_body'] == OLD_BODY
    assert _prep(conversations)['versions'] == [_old_version()]

    # 恢复后用户可直接重新确认并完成。
    service.writing_runner = _good_runner('恢复后正文。')
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'completed'
    assert _prep(conversations)['last_body'] == '恢复后正文。'


async def test_expired_writing_recovers_on_direct_next_request_before_guard():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    await service.prep.confirm({'uuid': CONV})
    _expire(conversations)
    service.writing_runner = _good_runner('下一次请求恢复后的正文。')

    # 不先读 history：下一次写请求本身先对账，不能直接报“正在写作中”。
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'completed'
    final = _prep(conversations)
    assert final['status'] == 'completed'
    assert final['last_body'] == '下一次请求恢复后的正文。'
    assert final['versions'] == [_old_version()]


async def test_expired_writing_reconciles_before_adjust_and_switch_guards():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    await service.prep.confirm({'uuid': CONV})
    _expire(conversations)
    with pytest.raises(ProductWritingPrepError) as adjust_exc:
        await service.prep.adjust_route({'uuid': CONV}, [])
    assert '路由服务尚未初始化' in str(adjust_exc.value)
    assert _prep(conversations)['status'] == 'awaiting_confirm'

    await service.prep.confirm({'uuid': CONV})
    _expire(conversations)
    with pytest.raises(ProductWritingPrepError) as switch_exc:
        await service.prep.request_switch({'uuid': CONV}, [])
    assert '路由服务尚未初始化' in str(switch_exc.value)
    assert _prep(conversations)['status'] == 'awaiting_confirm'


async def test_initialize_runs_startup_reconcile_for_expired_writes():
    service, conversations = _service()
    conversations.add('conv-expired', _state(status='writing'))
    expired = _prep(conversations, 'conv-expired')
    expired['confirmed_at'] = '2026-01-01 00:00:00'
    conversations.add('conv-active', _state(status='writing'))
    active = _prep(conversations, 'conv-active')
    active['confirmed_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    async def _noop(*args, **kwargs):
        return None

    service.skills.ensure_seeded = _noop
    service.naming.load = _noop
    service.ensure_local_owner = _noop
    service.ensure_default_chat_agent = _noop
    service.writing.ensure_workflow = _noop
    service.ensure_route_workflow = _noop
    await service.initialize()

    assert _prep(conversations, 'conv-expired')['status'] == 'awaiting_confirm'
    assert _prep(conversations, 'conv-active')['status'] == 'writing'


# --------------------------------------------------------------------------- C


async def test_finish_persist_failure_keeps_writing_and_can_retry():
    service, conversations = _service()
    conversations.add(CONV, _state())
    service.writing_runner = _good_runner('成稿正文。')

    original_persist = service.prep._persist
    failures = {'left': 1}

    async def flaky_persist(conversation_uuid, state):
        if state.get('status') in ('completed', 'failed') and failures['left'] > 0:
            failures['left'] -= 1
            raise RuntimeError('模拟 finish 持久化失败')
        return await original_persist(conversation_uuid, state)

    service.prep._persist = flaky_persist
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    state = _prep(conversations)
    # finish 持久化失败后状态仍是 writing（带本次租约），不是 completed。
    assert state['status'] == 'writing'
    assert state.get('run_id')
    assert state.get('lease_until')
    run_id = state['run_id']

    # 持久化恢复后，同一 run 重试 finish 成功且只落一次结果。
    retried = await service.prep.finish(
        CONV,
        status='completed',
        body='成稿正文。',
        pipeline=conversations.rows[CONV]['meta'].get('writing_pipeline') or {},
        run_id=run_id,
    )
    assert retried['status'] == 'completed'
    assert retried['last_body'] == '成稿正文。'
    assert retried['body_written'] is True
    assert retried.get('lease_until') in (None, '')


async def test_old_run_finish_cannot_overwrite_new_run_or_downgrade_completed():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    first = await service.prep.confirm({'uuid': CONV})
    old_run = first['run_id']
    _expire(conversations)
    await service.prep.reconcile_expired(CONV)
    second = await service.prep.confirm({'uuid': CONV})
    new_run = second['run_id']
    assert new_run and new_run != old_run

    # 旧 run 迟到完成：不能改新 run 的状态/正文/输出。
    late = await service.prep.finish(
        CONV,
        status='completed',
        body='旧 run 的正文。',
        pipeline={'case_id': 'case-old-run', 'outputs': [{'name': '旧run.docx', 'artifact_id': 'art-x'}]},
        run_id=old_run,
    )
    assert late['status'] == 'writing'
    assert late['run_id'] == new_run
    assert late['last_body'] == OLD_BODY

    done = await service.prep.finish(
        CONV,
        status='completed',
        body='新 run 正文。',
        pipeline={'outputs': [{'name': '新稿.docx', 'artifact_id': 'art-new'}]},
        run_id=new_run,
    )
    assert done['status'] == 'completed'
    assert done['last_body'] == '新 run 正文。'
    # 迟到旧 run 失败/完成都不能降级已完成或清空 outputs。
    stale = await service.prep.finish(
        CONV, status='failed', error='late', body='', pipeline={}, run_id=old_run
    )
    assert stale['status'] == 'completed'
    assert stale['last_body'] == '新 run 正文。'
    assert stale['outputs'][0]['artifact_id'] == 'art-new'


# --------------------------------------------------------------------------- D


async def test_cancel_releases_writing_is_idempotent_and_allows_retry():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    state = await service.prep.confirm({'uuid': CONV})
    run_id = state['run_id']
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': run_id,
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }

    cancelled = await service.prep.cancel({'uuid': CONV})
    assert cancelled['status'] == 'awaiting_confirm'
    assert cancelled['body_written'] is True
    assert cancelled['last_body'] == OLD_BODY
    assert cancelled['case_id'] == 'case-old'
    assert cancelled['versions'] == [_old_version()]
    assert cancelled['version_no'] == 2
    assert cancelled['route_plan']['frozen'] is False
    assert cancelled.get('lease_until') in (None, '')
    assert cancelled.get('lease_seconds') in (None, '')
    assert cancelled.get('cancelled_run_id') == run_id
    assert cancelled.get('notice') == wp.WRITING_CANCELLED_NOTICE
    assert _pipeline(conversations)['status'] == 'awaiting_confirm'
    assert _pipeline(conversations)['run_id'] != run_id
    cancelled_at = cancelled['cancelled_at']

    # 对已释放/已结束状态再次取消：幂等，不再改状态或时间。
    again = await service.prep.cancel({'uuid': CONV})
    assert again['status'] == 'awaiting_confirm'
    assert again['cancelled_at'] == cancelled_at
    assert again['last_body'] == OLD_BODY

    # 被取消的 run 迟到 finish 不写回。
    late = await service.prep.finish(
        CONV, status='completed', body='取消后迟到正文。', pipeline={}, run_id=run_id
    )
    assert late['status'] == 'awaiting_confirm'
    assert late['last_body'] == OLD_BODY

    # 随后可重新确认，正常完成只落一次，版本不重复。
    service.writing_runner = _good_runner('取消后重试正文。')
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'completed'
    state = _prep(conversations)
    assert state['status'] == 'completed'
    assert state['last_body'] == '取消后重试正文。'
    assert state['versions'] == [_old_version()]
    assert state['version_no'] == 2

    # 已完成状态上再取消：幂等不变。
    after = await service.prep.cancel({'uuid': CONV})
    assert after['status'] == 'completed'
    assert after['last_body'] == '取消后重试正文。'


async def test_cancel_aborts_active_run_without_late_writeback():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    started = asyncio.Event()

    async def slow_runner(request, emit):
        started.set()
        await asyncio.sleep(30)
        return {
            'final_text': '迟到正文不应落库。',
            'case_id': 'case-late',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': '迟到.docx', 'kind': 'docx', 'artifact_id': 'art-late'}
            },
        }

    service.writing_runner = slow_runner

    async def run_stream():
        return await _collect(
            service, '确认并开始写作', session_id=CONV, prep_action='confirm'
        )

    task = asyncio.create_task(run_stream())
    await asyncio.wait_for(started.wait(), 3)
    cancelled = await service.cancel_writing(CONV)
    assert cancelled['status'] == 'awaiting_confirm'
    events = await asyncio.wait_for(task, 5)
    assert any(
        event.get('type') == 'run_end' and event.get('status') == 'cancelled'
        for event in events
    )
    state = _prep(conversations)
    assert state['status'] == 'awaiting_confirm'
    assert state['last_body'] == OLD_BODY
    assert '迟到正文不应落库' not in str(state.get('last_body') or '')
    assert all(
        '迟到正文不应落库' not in str(m.get('content') or '')
        for m in conversations.messages[CONV]
    )
    assert service._active_writing.get(CONV) is None

    # 取消后重新确认可正常完成，且只写入一次正文。
    service.writing_runner = _good_runner('取消后重试正文。')
    retry = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert retry[-1]['status'] == 'completed'
    assert _prep(conversations)['last_body'] == '取消后重试正文。'


async def test_stale_run_result_after_new_confirm_cannot_overwrite_or_archive():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    release_a = asyncio.Event()
    started_a = asyncio.Event()

    async def slow_runner_a(request, emit):
        started_a.set()
        await release_a.wait()
        await emit({'type': 'text', 'text': '旧 run 迟到正文。'})
        return {
            'final_text': '旧 run 迟到正文。',
            'case_id': 'case-late-a',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': '旧run.docx', 'kind': 'docx', 'artifact_id': 'art-late-a'}
            },
        }

    service.writing_runner = slow_runner_a

    async def consume_a():
        return await _collect(
            service, '确认并开始写作', session_id=CONV, prep_action='confirm'
        )

    a_task = asyncio.create_task(consume_a())
    await asyncio.wait_for(started_a.wait(), 3)
    a_run_id = _prep(conversations)['run_id']

    # 模拟 A 崩溃后超时恢复，再确认启动 B；A 的实际任务稍后才返回。
    _expire(conversations)
    recovered = await service.prep.reconcile_expired(CONV)
    assert recovered['status'] == 'awaiting_confirm'

    started_b = asyncio.Event()
    release_b = asyncio.Event()

    async def runner_b(request, emit):
        started_b.set()
        await release_b.wait()
        await emit({'type': 'text', 'text': '新 run 正文。'})
        return {
            'final_text': '新 run 正文。',
            'case_id': 'case-b',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': '新稿.docx', 'kind': 'docx', 'artifact_id': 'art-b'}
            },
        }

    service.writing_runner = runner_b

    async def consume_b():
        return await _collect(
            service, '确认并开始写作', session_id=CONV, prep_action='confirm'
        )

    b_task = asyncio.create_task(consume_b())
    await asyncio.wait_for(started_b.wait(), 3)
    b_state = _prep(conversations)
    b_run_id = b_state['run_id']
    assert b_run_id != a_run_id
    assert b_state['status'] == 'writing'

    # 放行 A：结果到达时当前已是 B，A 不得写正文/输出/归档/改状态。
    release_a.set()
    a_events = await asyncio.wait_for(a_task, 5)
    assert any(
        event.get('type') == 'run_end' and event.get('status') == 'cancelled'
        for event in a_events
    )
    state = _prep(conversations)
    assert state['status'] == 'writing'
    assert state['run_id'] == b_run_id
    assert state['last_body'] == OLD_BODY
    assert state['versions'] == [_old_version()]
    assert _pipeline(conversations)['run_id'] == b_run_id
    assert _pipeline(conversations)['status'] == 'writing'
    assert all(
        '旧 run 迟到正文' not in str(m.get('content') or '')
        for m in conversations.messages[CONV]
    )

    release_b.set()
    b_events = await asyncio.wait_for(b_task, 5)
    assert b_events[-1]['type'] == 'run_end'
    assert b_events[-1]['status'] == 'completed'
    final = _prep(conversations)
    assert final['status'] == 'completed'
    assert final['last_body'] == '新 run 正文。'
    assert final['outputs'][0]['artifact_id'] == 'art-b'
    assert final['versions'] == [_old_version()]
    assert final['version_no'] == 2


async def test_reconcile_retries_pipeline_sync_after_failure_and_keeps_foreign_pipeline():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    state = await service.prep.confirm({'uuid': CONV})
    run_a = state['run_id']
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': run_a,
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }
    _expire(conversations)

    original_update = service._update_pipeline
    failed = {'done': False}

    async def flaky_update(*args, **kwargs):
        if not failed['done']:
            failed['done'] = True
            raise RuntimeError('模拟 pipeline 同步失败')
        return await original_update(*args, **kwargs)

    service._update_pipeline = flaky_update
    recovered = await service.prep.reconcile_expired(CONV)
    assert recovered['status'] == 'awaiting_confirm'
    assert recovered['recovered_run_id'] == run_a
    # 首次 pipeline 同步失败：state 已恢复，pipeline 仍停在旧 run。
    assert _pipeline(conversations)['run_id'] == run_a
    assert _pipeline(conversations)['status'] == 'writing'
    recovered_at = recovered['recovered_at']

    # 下一次请求/读取必须重试 pipeline 对账（即使 prep 已不是 writing）。
    retried = await service.prep.reconcile_expired(CONV)
    assert retried['status'] == 'awaiting_confirm'
    assert retried['recovered_at'] == recovered_at
    pipeline = _pipeline(conversations)
    assert pipeline['status'] == 'awaiting_confirm'
    assert pipeline['run_id'] != run_a
    rotated = pipeline['run_id']

    # 轮换后的 run_id 拒绝旧 run 事件；旧 run 不能再把 pipeline 写回 writing。
    ignored = await service._update_pipeline(
        CONV, lambda p: {**p, 'status': 'writing'}, run_id=run_a
    )
    assert ignored['status'] == 'awaiting_confirm'
    assert ignored['run_id'] == rotated

    # 再对账保持幂等，不重复改写已同步的 pipeline。
    again = await service.prep.reconcile_expired(CONV)
    assert again['status'] == 'awaiting_confirm'
    assert _pipeline(conversations)['run_id'] == rotated

    # 当前 pipeline 已属于另一个新 run 时，重试对账不得覆盖它。
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': 'run-other',
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }
    await service.prep.reconcile_expired(CONV)
    assert _pipeline(conversations)['run_id'] == 'run-other'
    assert _pipeline(conversations)['status'] == 'writing'


async def test_cancel_retries_pipeline_sync_after_failure_and_keeps_foreign_pipeline():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    state = await service.prep.confirm({'uuid': CONV})
    run_a = state['run_id']
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': run_a,
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }

    original_update = service._update_pipeline
    failed = {'done': False}

    async def flaky_update(*args, **kwargs):
        if not failed['done']:
            failed['done'] = True
            raise RuntimeError('模拟 cancel 的 pipeline 同步失败')
        return await original_update(*args, **kwargs)

    service._update_pipeline = flaky_update
    cancelled = await service.prep.cancel({'uuid': CONV})
    assert cancelled['status'] == 'awaiting_confirm'
    assert cancelled['cancelled_run_id'] == run_a
    assert cancelled['last_body'] == OLD_BODY
    # 首次同步失败：pipeline 仍是旧 run 的 writing。
    assert _pipeline(conversations)['run_id'] == run_a
    assert _pipeline(conversations)['status'] == 'writing'
    cancelled_at = cancelled['cancelled_at']

    # 下一次读取（history）重试对账：pipeline 回确认态并轮换 run_id，prep 不被重写。
    payload = await service.history(CONV)
    assert payload['prep']['status'] == 'awaiting_confirm'
    pipeline = _pipeline(conversations)
    assert pipeline['status'] == 'awaiting_confirm'
    assert pipeline['run_id'] != run_a
    rotated = pipeline['run_id']
    assert _prep(conversations)['cancelled_at'] == cancelled_at
    assert _prep(conversations)['last_body'] == OLD_BODY

    # 旧 run 事件被拒绝。
    ignored = await service._update_pipeline(
        CONV, lambda p: {**p, 'status': 'writing'}, run_id=run_a
    )
    assert ignored['status'] == 'awaiting_confirm'
    assert ignored['run_id'] == rotated

    # 当前 pipeline 属于另一个新 run 时，取消后的重试对账也不得覆盖它。
    conversations.rows[CONV]['meta']['writing_pipeline'] = {
        'run_id': 'run-other',
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }
    await service.history(CONV)
    assert _pipeline(conversations)['run_id'] == 'run-other'
    assert _pipeline(conversations)['status'] == 'writing'


async def test_cancel_http_route_releases_writing_and_is_idempotent():
    service, conversations = _service()
    _seed_old_version_state(conversations)
    state = await service.prep.confirm({'uuid': CONV})
    assert state['status'] == 'writing'

    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    missing = await client.post('/api/chat/prep/cancel', json={})
    assert missing.status_code == 400

    response = await client.post('/api/chat/prep/cancel', json={'session_id': CONV})
    data = await response.get_json()
    assert response.status_code == 200
    assert data['ok'] is True
    assert data['prep']['status'] == 'awaiting_confirm'
    assert data['prep']['notice'] == wp.WRITING_CANCELLED_NOTICE
    assert data['prep']['body_written'] is True
    assert _prep(conversations)['last_body'] == OLD_BODY
    assert _prep(conversations)['status'] == 'awaiting_confirm'

    # 已结束/已释放状态幂等返回 200 与不变的状态。
    repeat = await client.post('/api/chat/prep/cancel', json={'session_id': CONV})
    again = await repeat.get_json()
    assert repeat.status_code == 200
    assert again['prep']['status'] == 'awaiting_confirm'
    assert again['prep']['body_written'] is True
    assert again['prep']['notice'] == wp.WRITING_CANCELLED_NOTICE
    assert _prep(conversations)['last_body'] == OLD_BODY


async def test_view_exposes_lease_and_cancel_affordance_for_old_and_new_state():
    old = wp.ProductWritingPrepService.view(_state(status='writing'))
    assert old['status'] == 'writing'
    assert old.get('run_id') == ''
    assert old.get('can_cancel') is True

    new = wp.ProductWritingPrepService.view(
        _state(status='writing')
        | {
            'run_id': 'run-1',
            'started_at': '2026-12-25 22:00:00',
            'lease_until': '2026-12-25 23:05:00',
            'notice': '提示',
        }
    )
    assert new['run_id'] == 'run-1'
    assert new['lease_until'] == '2026-12-25 23:05:00'
    assert new['notice'] == '提示'
    assert new['can_cancel'] is True

    done = wp.ProductWritingPrepService.view(_state(status='completed'))
    assert done['can_cancel'] is False


def test_lease_seconds_follows_configured_run_timeout(monkeypatch):
    # 租约来自既有运行超时 + 缓冲，不是固定 5 分钟。
    assert wp.WRITING_LEASE_GRACE_SECONDS >= 60
    monkeypatch.setattr(wp, 'run_timeout_seconds', lambda: 7200)
    assert wp.writing_lease_seconds() == 7200 + wp.WRITING_LEASE_GRACE_SECONDS
    monkeypatch.setattr(wp, 'run_timeout_seconds', lambda: 60)
    assert wp.writing_lease_seconds() == 60 + wp.WRITING_LEASE_GRACE_SECONDS


def _lease_after(value: dict) -> datetime:
    return datetime.strptime(value['lease_until'], '%Y-%m-%d %H:%M:%S')


async def test_new_confirm_leases_fresh_run_time_basis():
    service, conversations = _service()
    conversations.add(CONV, _state())
    before = datetime.now()
    state = await service.prep.confirm({'uuid': CONV})
    after = datetime.now()
    lease = int(state['lease_seconds'])
    assert lease == wp.writing_lease_seconds()
    assert _lease_after(state) >= before + timedelta(seconds=lease - 1)
    assert _lease_after(state) <= after + timedelta(seconds=lease + 1)
