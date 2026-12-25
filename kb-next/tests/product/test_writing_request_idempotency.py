"""W-10 / S-514：写作请求幂等键、锁内去重、并发等待重放、失败可重试与冲突隔离。

覆盖：
- 同会话同 key 的并发重复 run_message：A1 只调用一次、answer_rounds 不翻倍、
  transcript 不翻倍，两次结果一致；到确认卡时不清 route_plan/skills、不回 interviewing；
- 完成后（awaiting_confirm，pending_turn 已清）同键网络重试：重放原结果，状态/对话不变；
- 执行中的重复请求等待首个结果后重放，不重复 begin/推进；
- 失败/异常后同键重试：不缓存失败为成功、保留 pending_turn 回答与附件，重试成功只落一次；
- 同会话同键不同文本/技能/附件明确冲突拒绝且不改状态；
- 同键跨会话隔离、不同键正常推进、旧客户端不传键保持原行为、旧会话缺省兼容；
- HTTP /api/chat/stream 接受可选 client_msg_id 并返回明确冲突 409。
"""

from __future__ import annotations

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest
from quart import Quart

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductChatError, ProductWebChatService
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepError,
)

CONV = 'conv-w10'
CONV_B = 'conv-w10-b'


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _Conversations:
    """与既有写作测试同形态的内存会话库：meta 单键读改写，保留其余键。"""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}

    def add(
        self,
        sid: str,
        state: dict | None = None,
        *,
        pipeline: dict | None = None,
        messages: list[dict] | None = None,
    ) -> dict:
        meta: dict = {}
        if state is not None:
            meta['writing_prep'] = state
        if pipeline is not None:
            meta['writing_pipeline'] = pipeline
        row = {
            'id': sid,
            'uuid': sid,
            'workspace_uuid': 'ws-1',
            'title': '请求幂等测试',
            'kind': 'writing',
            'source': 'web',
            'agent_uuid': 'agent-1',
            'model_uuid': None,
            'material_sid': '',
            'legacy': False,
            'read_only': False,
            'archived': False,
            'meta': meta,
        }
        self.rows[sid] = row
        self.messages[sid] = list(messages or [])
        return row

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
        return list(self.rows.values())

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        item = {
            'role': kwargs.get('role'),
            'content': kwargs.get('content'),
            'attachment_refs': list(kwargs.get('attachment_refs') or []),
            'metadata': kwargs.get('metadata') or {},
        }
        self.messages.setdefault(conversation_uuid, []).append(item)
        return item


class _RouteSkills:
    """最小技能路由替身：按显式选择给出稳定 route_plan（不调模型）。"""

    def __init__(self, plan: dict) -> None:
        self.plan = copy.deepcopy(plan)

    async def validate_explicit(self, skills):
        return []

    async def route(self, need_brief, *, text, model_uuid, explicit, allow_auto=True):
        return copy.deepcopy(self.plan)


def _route_plan() -> dict:
    return {
        'route_version': 'route-w10',
        'skills': [
            {
                'id': 'gongwen',
                'role': 'writing',
                'name': '公文写作',
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
                'reason': '用户要写正式通知',
                'confidence': 0.92,
                'source': 'rule',
            },
            {
                'id': 'ehs-expert',
                'role': 'domain',
                'name': '安全环保专家',
                'revision': 'r1',
                'digest': 'd2',
                'enabled': True,
                'reason': '主题涉及安全环保',
                'confidence': 0.86,
                'source': 'rule',
            },
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {'used': False, 'role': 'writing', 'kind': 'default_profile', 'reason': ''},
        'tools_needed': ['kb_search'],
        'source': 'rule',
        'path': 'fast_rule',
        'confidence': 0.86,
        'catalog_snapshot': 'snap-test',
        'catalog_size': 2,
        'model': {
            'uuid': '',
            'name': '',
            'elapsed_ms': 0,
            'attempts': 0,
            'status': 'not_called',
            'reason': '规则快路径命中',
            'failures': [],
        },
    }


def _service(*, with_route: bool = False):
    conversations = _Conversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service.local_account_uuid = 'acct-1'
    service.prep.skill_preloader = None
    service.route = _RouteSkills(_route_plan()) if with_route else None
    service.prep._round_policy = lambda: (1, 3)  # type: ignore[method-assign]

    async def _no_materials(conversation, materials):
        return ''

    service.prep._material_block = _no_materials  # type: ignore[method-assign]
    return service, conversations


def _interviewing_state(**overrides) -> dict:
    state = {
        'prep_id': 'prep-w10',
        'status': 'interviewing',
        'created_at': '2026-12-25 23:00:00',
        'original_text': '写一份冬季安全生产培训通知',
        'attachments': [],
        'model_uuid': '',
        'skill': '',
        'requested_skills': [],
        'profile_id': 'default',
        'profile': {'id': 'default', 'name': '默认', 'sections': []},
        'answer_rounds': 0,
        'min_rounds': 1,
        'max_rounds': 3,
        'ready': False,
        'brief': {'task': '写一份冬季安全生产培训通知'},
        'frontier': ['读者'],
        'dialogue': [{'role': 'assistant', 'text': '这份通知发给谁？'}],
        'timings': {},
        'plan_text': '',
        'route_plan': None,
        'skills': [],
        'route_version': '',
        'version_no': 1,
        'versions': [],
        'body_written': False,
        'switch_pending': None,
    }
    state.update(overrides)
    return state


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


def _install_agent(
    service,
    calls: list[str],
    *,
    ready: bool = False,
    delay: float = 0.0,
    fail_first: bool = False,
    fail_first_plan: bool = False,
) -> None:
    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append(role)
        if role == 'interview':
            if delay:
                await asyncio.sleep(delay)
            if fail_first and sum(1 for item in calls if item == 'interview') == 1:
                raise RuntimeError('模型暂时不可用')
            if ready:
                return _interview_output(
                    '',
                    {
                        'ready': True,
                        'frontier': [],
                        'brief': {'task': '写一份冬季安全生产培训通知', 'audience': '各生产单位'},
                    },
                )
            return _interview_output(
                'Q1 这份通知发给谁？推荐：各生产单位。',
                {
                    'ready': False,
                    'frontier': ['读者'],
                    'brief': {'task': '写一份冬季安全生产培训通知', 'audience': '各生产单位'},
                },
            )
        if role == 'plan':
            if fail_first_plan and sum(1 for item in calls if item == 'plan') == 1:
                raise RuntimeError('方案模型暂时不可用')
            if delay:
                await asyncio.sleep(delay)
            return json.dumps(
                {
                    'title': '关于开展冬季安全生产培训的通知',
                    'sections': [
                        {'title': '通知缘由', 'goal': '说明目的'},
                        {'title': '有关事项', 'goal': '写清安排'},
                    ],
                },
                ensure_ascii=False,
            )
        if role == 'evidence':
            if delay:
                await asyncio.sleep(delay)
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    service.prep._call_agent = fake_agent  # type: ignore[method-assign]


def _prep(conversations, sid: str = CONV) -> dict:
    return conversations.rows[sid]['meta']['writing_prep']


def _pipeline(conversations, sid: str = CONV) -> dict:
    return conversations.rows[sid]['meta']['writing_pipeline']


def _messages(conversations, sid: str = CONV) -> list[dict]:
    return conversations.messages.get(sid, [])


async def _drain(service, text: str, **kwargs) -> list[dict]:
    return [
        item
        async for item in service.prep.run_message({'uuid': CONV}, text, **kwargs)
    ]


async def _collect_stream(service, text: str, **kwargs) -> list[dict]:
    return [event async for event in service.stream_events(text, **kwargs)]


def _result(events: list[dict]) -> dict:
    results = [item for item in events if item.get('type') == 'result']
    assert results, events
    return results[-1]


# --------------------------------------------------------------------------- legacy


async def test_legacy_no_key_keeps_old_duplicate_semantics():
    """旧客户端不传 key：保持既有行为（不被隐式去重，也不报错）。"""

    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, delay=0.03)

    async def one():
        return await _drain(service, '各生产单位')

    first, second = await asyncio.gather(one(), one())
    assert calls.count('interview') == 2
    assert _prep(conversations)['answer_rounds'] == 2
    assert [row['role'] for row in _messages(conversations)] == [
        'user',
        'assistant',
        'user',
        'assistant',
    ]
    assert _result(first)['prep']['status'] == 'interviewing'
    assert _result(second)['prep']['status'] == 'interviewing'


# --------------------------------------------------------------------------- concurrent duplicate


async def test_concurrent_duplicate_run_message_runs_a1_once_and_replays():
    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, delay=0.05)

    async def one():
        return await _drain(
            service,
            '各生产单位',
            skills=['gongwen', 'ehs-expert'],
            client_msg_id='client-key-1',
        )

    first, second = await asyncio.gather(one(), one())
    assert calls.count('interview') == 1, '并发同键重复请求只能调用一次 A1'
    state = _prep(conversations)
    assert state['answer_rounds'] == 1, 'answer_rounds 不能翻倍'
    assert state['status'] == 'interviewing'
    roles = [row['role'] for row in _messages(conversations)]
    assert roles == ['user', 'assistant'], 'transcript 不能翻倍'
    assert _result(first)['text'] == _result(second)['text']
    assert _result(first)['prep']['status'] == 'interviewing'
    assert _result(second)['prep']['status'] == 'interviewing'


async def test_duplicate_on_first_message_of_empty_conversation_runs_a1_once():
    """初始无 prep 状态（answer_rounds=0）时，同键并发首条消息也只推进一次。"""

    service, conversations = _service()
    conversations.add(CONV)  # 新会话：meta 里还没有 writing_prep
    calls: list[str] = []
    _install_agent(service, calls, delay=0.05)

    async def one():
        return await _drain(service, '各生产单位', client_msg_id='first-msg-key')

    first, second = await asyncio.gather(one(), one())
    assert calls.count('interview') == 1
    state = _prep(conversations)
    assert state['status'] == 'interviewing'
    assert state['answer_rounds'] == 0
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert _result(first)['text'] == _result(second)['text']


async def test_concurrent_duplicate_to_confirm_card_keeps_route_plan_and_skills():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True, delay=0.05)

    async def one():
        return await _drain(
            service,
            '各生产单位',
            skills=['gongwen', 'ehs-expert'],
            client_msg_id='client-key-2',
        )

    first, second = await asyncio.gather(one(), one())
    assert calls.count('interview') == 1
    assert calls.count('plan') == 1
    assert calls.count('evidence') == 1
    state = _prep(conversations)
    assert state['status'] == 'awaiting_confirm'
    assert state['answer_rounds'] == 1
    assert [item['id'] for item in state['route_plan']['skills']] == ['gongwen', 'ehs-expert']
    assert state['skills'] == ['gongwen', 'ehs-expert']
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert _result(first)['prep']['status'] == 'awaiting_confirm'
    assert _result(second)['prep']['status'] == 'awaiting_confirm'
    assert _result(first)['text'] == _result(second)['text']


async def test_retry_after_awaiting_confirm_returns_original_result_without_reset():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    kwargs = {
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'client-key-3',
    }
    first = await _drain(service, '各生产单位', **kwargs)
    assert _prep(conversations)['status'] == 'awaiting_confirm'
    state_before = copy.deepcopy(_prep(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    again = await _drain(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    assert calls.count('plan') == 1
    assert calls.count('evidence') == 1
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    assert _result(again)['text'] == _result(first)['text']
    assert _result(again)['prep']['status'] == 'awaiting_confirm'
    assert _result(again)['prep']['route_plan'] == state_before['route_plan']
    assert _result(again)['prep']['skills'] == ['gongwen', 'ehs-expert']


async def test_late_retry_returns_original_text_without_rewinding_later_state():
    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=False)
    first = await _drain(service, '各生产单位', client_msg_id='client-key-4')
    second = await _drain(service, '综合办公室', client_msg_id='client-key-5')
    assert calls.count('interview') == 2
    state_before = copy.deepcopy(_prep(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    late = await _drain(service, '各生产单位', client_msg_id='client-key-4')
    assert calls.count('interview') == 2
    assert _result(late)['text'] == _result(first)['text']
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    assert _result(second)['prep']['round'] == _result(first)['prep']['round'] + 1


async def test_processed_records_survive_new_writing_cycle():
    """上一轮 completed 后开始新写作周期，旧键重试仍能重放而不是变成新一轮。"""

    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    first = await _drain(service, '各生产单位', client_msg_id='cycle-key-1')
    assert _prep(conversations)['status'] == 'awaiting_confirm'
    _prep(conversations)['status'] = 'completed'

    await _drain(service, '综合办公室', client_msg_id='cycle-key-2')
    assert calls.count('interview') == 2
    state = _prep(conversations)
    assert state['original_text'] == '综合办公室'
    assert state['status'] == 'interviewing'
    state_before = copy.deepcopy(state)
    messages_before = copy.deepcopy(_messages(conversations))

    late = await _drain(service, '各生产单位', client_msg_id='cycle-key-1')
    assert calls.count('interview') == 2, '旧键重放不能在新周期再跑一次 A1'
    assert _result(late)['text'] == _result(first)['text']
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before


# --------------------------------------------------------------------------- failure retry


async def test_retry_after_failure_same_key_runs_again_and_keeps_pending_answer():
    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, fail_first=True)
    attachments = [{'artifact_id': 'art-w10', 'name': '名单.xlsx'}]
    kwargs = {'attachments': attachments, 'client_msg_id': 'client-key-fail'}

    with pytest.raises(RuntimeError):
        await _drain(service, '各生产单位', **kwargs)
    state = _prep(conversations)
    assert calls.count('interview') == 1
    assert state['answer_rounds'] == 0, '失败轮不能推进有效轮次'
    pending = state.get('pending_turn') or {}
    assert pending.get('text') == '各生产单位'
    assert pending.get('attachments') == attachments
    assert pending.get('transcript_appended') is True
    assert [row['role'] for row in _messages(conversations)] == ['user']
    assert _messages(conversations)[0]['attachment_refs'] == attachments
    assert state.get('processed_messages') in (None, {}), '失败不能被记成已成功处理'

    retry = await _drain(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2, '失败后同键重试必须真的重跑'
    state = _prep(conversations)
    assert state['answer_rounds'] == 1
    assert 'pending_turn' not in state
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert _messages(conversations)[0]['attachment_refs'] == attachments
    assert _result(retry)['prep']['status'] == 'interviewing'
    state_done = copy.deepcopy(state)
    messages_done = copy.deepcopy(_messages(conversations))

    replay = await _drain(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2, '成功后的同键重试不再调用 A1'
    assert _prep(conversations) == state_done
    assert _messages(conversations) == messages_done
    assert _result(replay)['text'] == _result(retry)['text']


async def test_retry_after_plan_failure_same_key_runs_again_and_keeps_pending():
    """A1 成功但方案失败：本轮回滚保留回答/附件，同键重试成功只提交一次。"""

    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True, fail_first_plan=True)
    attachments = [{'artifact_id': 'art-plan-fail', 'name': '口径.docx'}]
    kwargs = {
        'skills': ['gongwen', 'ehs-expert'],
        'attachments': attachments,
        'client_msg_id': 'plan-fail-key',
    }

    with pytest.raises(RuntimeError):
        await _drain(service, '各生产单位', **kwargs)
    state = _prep(conversations)
    assert state['status'] == 'interviewing'
    assert state['answer_rounds'] == 0
    assert state.get('processed_messages') in (None, {})
    pending = state.get('pending_turn') or {}
    assert pending.get('text') == '各生产单位'
    assert pending.get('attachments') == attachments
    assert [row['role'] for row in _messages(conversations)] == ['user']

    retry = await _drain(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2, '方案失败后同键重试按 W-06 重新走本轮'
    assert calls.count('plan') == 2
    state = _prep(conversations)
    assert state['status'] == 'awaiting_confirm'
    assert state['answer_rounds'] == 1
    assert 'pending_turn' not in state
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert _messages(conversations)[0]['attachment_refs'] == attachments
    assert _result(retry)['prep']['status'] == 'awaiting_confirm'
    state_done = copy.deepcopy(state)
    messages_done = copy.deepcopy(_messages(conversations))

    replay = await _drain(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2
    assert _prep(conversations) == state_done
    assert _messages(conversations) == messages_done
    assert _result(replay)['text'] == _result(retry)['text']


# --------------------------------------------------------------------------- conflict / isolation


async def test_same_key_with_different_payload_is_rejected_without_mutation():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    first = await _drain(
        service,
        '各生产单位',
        skills=['gongwen', 'ehs-expert'],
        client_msg_id='client-key-conflict',
    )
    assert _result(first)['prep']['status'] == 'awaiting_confirm'
    state_before = copy.deepcopy(_prep(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    with pytest.raises(ProductWritingPrepError) as exc:
        await _drain(
            service,
            '综合办公室',
            skills=['gongwen', 'ehs-expert'],
            client_msg_id='client-key-conflict',
        )
    assert '幂等键' in str(exc.value) or 'client_msg_id' in str(exc.value)
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    assert calls.count('interview') == 1

    with pytest.raises(ProductWritingPrepError):
        await _drain(
            service,
            '各生产单位',
            skills=['gongwen'],
            client_msg_id='client-key-conflict',
        )
    with pytest.raises(ProductWritingPrepError):
        await _drain(
            service,
            '各生产单位',
            skills=['gongwen', 'ehs-expert'],
            attachments=[{'artifact_id': 'art-other'}],
            client_msg_id='client-key-conflict',
        )
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    assert calls.count('interview') == 1


async def test_same_key_is_scoped_per_conversation_and_different_keys_advance():
    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    conversations.add(CONV_B, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls)

    first = await _drain(service, '各生产单位', client_msg_id='shared-key')
    other = [
        item
        async for item in service.prep.run_message(
            {'uuid': CONV_B}, '各生产单位', client_msg_id='shared-key'
        )
    ]
    assert calls.count('interview') == 2, '同键在不同会话互不冲突，各自执行一次'
    assert _prep(conversations)['answer_rounds'] == 1
    assert _prep(conversations, CONV_B)['answer_rounds'] == 1
    assert len(_messages(conversations)) == 2
    assert len(_messages(conversations, CONV_B)) == 2
    assert _result(first)['text'] == _result(other)['text']

    replay = await _drain(service, '各生产单位', client_msg_id='shared-key')
    assert calls.count('interview') == 2
    assert _result(replay)['text'] == _result(first)['text']

    advanced = await _drain(service, '综合办公室', client_msg_id='another-key')
    assert calls.count('interview') == 3, '不同键正常推进'
    assert _prep(conversations)['answer_rounds'] == 2
    assert len(_messages(conversations)) == 4
    assert _result(advanced)['prep']['round'] == _result(first)['prep']['round'] + 1


async def test_processed_messages_are_bounded_and_not_exposed_in_view():
    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    for index in range(25):
        await _drain(
            service,
            f'第{index}轮意见',
            client_msg_id=f'key-{index}',
        )
    state = _prep(conversations)
    assert len(state['processed_messages']) == 20
    assert 'processed_messages' not in service.prep.view(state)
    assert list(state['processed_messages'])[-1] == 'key-24'
    assert calls.count('interview') == 25
    assert calls.count('plan') == 25


# --------------------------------------------------------------------------- stream / pipeline


async def test_stream_events_duplicate_does_not_touch_pipeline_or_state():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    kwargs = {
        'session_id': CONV,
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'stream-key-1',
    }
    first = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    assert _prep(conversations)['status'] == 'awaiting_confirm'
    assert _pipeline(conversations)['status'] == 'awaiting_confirm'
    state_before = copy.deepcopy(_prep(conversations))
    pipeline_before = copy.deepcopy(_pipeline(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    again = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    assert calls.count('plan') == 1
    assert calls.count('evidence') == 1
    assert _prep(conversations) == state_before
    assert _pipeline(conversations) == pipeline_before
    assert _messages(conversations) == messages_before
    first_text = [ev['text'] for ev in first if ev.get('type') == 'text']
    again_text = [ev['text'] for ev in again if ev.get('type') == 'text']
    assert again_text == first_text
    assert any(ev.get('type') == 'run_end' and ev.get('status') == 'completed' for ev in again)


async def test_stream_events_waits_for_inflight_duplicate_and_replays_same_result():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True, delay=0.05)
    kwargs = {
        'session_id': CONV,
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'stream-key-2',
    }

    async def one():
        return await _collect_stream(service, '各生产单位', **kwargs)

    first, second = await asyncio.gather(one(), one())
    assert calls.count('interview') == 1
    assert calls.count('plan') == 1
    assert calls.count('evidence') == 1
    state = _prep(conversations)
    assert state['status'] == 'awaiting_confirm'
    assert state['answer_rounds'] == 1
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert _pipeline(conversations)['status'] == 'awaiting_confirm'
    first_text = [ev['text'] for ev in first if ev.get('type') == 'text']
    second_text = [ev['text'] for ev in second if ev.get('type') == 'text']
    assert first_text and second_text == first_text
    for events in (first, second):
        ends = [ev for ev in events if ev.get('type') == 'run_end']
        assert ends and ends[-1]['status'] == 'completed'


async def test_stream_events_conflicting_payload_is_rejected_without_mutation():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    kwargs = {
        'session_id': CONV,
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'stream-key-3',
    }
    await _collect_stream(service, '各生产单位', **kwargs)
    state_before = copy.deepcopy(_prep(conversations))
    pipeline_before = copy.deepcopy(_pipeline(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    with pytest.raises(ProductChatError) as exc:
        await _collect_stream(service, '综合办公室', **kwargs)
    assert '幂等键' in str(exc.value) or 'client_msg_id' in str(exc.value)
    assert _prep(conversations) == state_before
    assert _pipeline(conversations) == pipeline_before
    assert _messages(conversations) == messages_before
    assert calls.count('interview') == 1


async def test_stream_events_failure_is_not_cached_and_same_key_retry_succeeds():
    """流入口失败不写成功记录：保留 W-06 pending，同键重试成功后才可重放。"""

    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=False, fail_first=True)
    kwargs = {
        'session_id': CONV,
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'stream-key-fail',
    }

    first = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    assert any(ev.get('type') == 'error' for ev in first)
    state = _prep(conversations)
    assert state['status'] == 'interviewing'
    assert state['answer_rounds'] == 0
    assert (state.get('pending_turn') or {}).get('text') == '各生产单位'
    assert state.get('processed_messages') in (None, {})
    assert [row['role'] for row in _messages(conversations)] == ['user']

    retry = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2, '失败没有被缓存成成功，同键重试会真的重跑'
    state = _prep(conversations)
    assert state['status'] == 'interviewing'
    assert state['answer_rounds'] == 1
    assert 'pending_turn' not in state
    assert [row['role'] for row in _messages(conversations)] == ['user', 'assistant']
    assert any(ev.get('type') == 'text' for ev in retry)
    state_done = copy.deepcopy(state)
    messages_done = copy.deepcopy(_messages(conversations))

    replay = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 2
    assert _prep(conversations) == state_done
    assert _messages(conversations) == messages_done
    assert any(ev.get('type') == 'text' for ev in replay)


async def test_late_retry_after_state_completed_still_replays_instead_of_chat():
    """状态已推进到 completed（非 active）时，旧键重试也不能落进普通聊天分支。"""

    service, conversations = _service()
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=False)
    kwargs = {'session_id': CONV, 'client_msg_id': 'late-state-key'}
    first = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    state = _prep(conversations)
    state['status'] = 'completed'
    state_before = copy.deepcopy(state)
    messages_before = copy.deepcopy(_messages(conversations))

    replay = await _collect_stream(service, '各生产单位', **kwargs)
    assert calls.count('interview') == 1
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    first_text = [ev['text'] for ev in first if ev.get('type') == 'text']
    replay_text = [ev['text'] for ev in replay if ev.get('type') == 'text']
    assert replay_text == first_text
    assert any(ev.get('type') == 'run_end' and ev.get('status') == 'completed' for ev in replay)


# --------------------------------------------------------------------------- HTTP


async def test_http_stream_idempotency_contract_and_conflict():
    service, conversations = _service(with_route=True)
    conversations.add(CONV, _interviewing_state())
    calls: list[str] = []
    _install_agent(service, calls, ready=True)
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()
    payload = {
        'session_id': CONV,
        'text': '各生产单位',
        'skills': ['gongwen', 'ehs-expert'],
        'client_msg_id': 'http-key-1',
    }

    first = await client.post('/api/chat/stream', json=payload)
    first_body = (await first.get_data()).decode('utf-8')
    assert first.status_code == 200
    assert '"type":"text"' in first_body
    assert '"status":"completed"' in first_body
    assert calls.count('interview') == 1
    assert _prep(conversations)['status'] == 'awaiting_confirm'
    state_before = copy.deepcopy(_prep(conversations))
    messages_before = copy.deepcopy(_messages(conversations))

    again = await client.post('/api/chat/stream', json=payload)
    again_body = (await again.get_data()).decode('utf-8')
    assert again.status_code == 200
    assert '"type":"text"' in again_body
    assert '"status":"completed"' in again_body
    assert calls.count('interview') == 1
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before

    conflict = await client.post(
        '/api/chat/stream', json={**payload, 'text': '综合办公室'}
    )
    conflict_data = await conflict.get_json()
    assert conflict.status_code == 409
    assert conflict_data['ok'] is False
    assert '幂等键' in conflict_data['error'] or 'client_msg_id' in conflict_data['error']
    assert _prep(conversations) == state_before
    assert _messages(conversations) == messages_before
    assert calls.count('interview') == 1

    invalid = await client.post(
        '/api/chat/stream', json={**payload, 'client_msg_id': 123}
    )
    assert invalid.status_code == 400
    too_long = await client.post(
        '/api/chat/stream', json={**payload, 'client_msg_id': 'x' * 129}
    )
    assert too_long.status_code == 400
