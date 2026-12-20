"""写作前 Grill Me 访谈：轮数、确认门、并行准备与状态持久化。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepError,
    ProductWritingPrepService,
    parse_state,
)


class _Conversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: list[dict] = []

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        row = self.rows[conversation_uuid]
        if 'meta' in kwargs:
            row['meta'] = kwargs['meta']
        return row

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        self.messages.append({'conversation': conversation_uuid, **kwargs})
        return {'ok': True}


class _Webchat:
    def __init__(self) -> None:
        self.ap = SimpleNamespace()
        self.router = ProductRouter()
        self.conversations = _Conversations()
        self.skill_preloader = None

    async def _execution_context(self, *, workspace_uuid=None):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')


def _conversation(webchat):
    row = {
        'uuid': 'conv-prep',
        'workspace_uuid': 'ws-1',
        'meta': {},
        'material_sid': '',
    }
    webchat.conversations.rows['conv-prep'] = row
    return row


def _state(payload, *, ready=False, brief=None):
    return json.dumps(
        {'ready': ready, 'frontier': [] if ready else ['问题'], 'brief': brief or {}},
        ensure_ascii=False,
    )


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


def test_parse_state_takes_trailing_block_and_ignores_body_json():
    text = '先问 Q1？\n' + _interview_output(
        'Q1 给谁看？', {'ready': False, 'frontier': ['q1'], 'brief': {'task': 'x'}}
    )
    visible, state = parse_state(text)
    assert visible.endswith('Q1 给谁看？')
    assert '先问 Q1？' in visible
    assert state['ready'] is False
    assert state['brief']['task'] == 'x'
    visible, state = parse_state('一个示例 {"不是":"状态"}')
    assert visible.startswith('一个示例')
    assert state is None


def _service():
    webchat = _Webchat()
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    service._round_policy = lambda: (2, 5)  # type: ignore[method-assign]

    async def material_block(conversation, materials):
        return ''

    service._material_block = material_block  # type: ignore[method-assign]
    return service, webchat


async def _collect(service, conversation, text, **kwargs):
    return [item async for item in service.run_message(conversation, text, **kwargs)]


def test_minimum_two_answer_rounds_before_plan_and_confirmation_gate(monkeypatch):
    service, webchat = _service()
    conv = _conversation(webchat)
    calls: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append(role)
        if role == 'interview':
            n = sum(1 for item in calls if item == 'interview')
            if n == 1:
                return _interview_output(
                    'Q1 这份通知发给谁？推荐：各生产单位。',
                    {
                        'ready': False,
                        'frontier': ['读者'],
                        'brief': {
                            'task': '写一份冬季安全生产培训通知',
                            'audience': '各生产单位',
                            'must_include': ['培训时间', '名单报送'],
                            'evidence_queries': ['培训安排', '名单报送时间'],
                        },
                    },
                )
            # 第 2 次故意提前 ready，验证后端的最少轮数兜底。
            return _interview_output(
                '',
                {'ready': True, 'frontier': [], 'brief': {'task': '写一份冬季安全生产培训通知'}},
            )
        if role == 'plan':
            return json.dumps(
                {
                    'title': '关于开展冬季安全生产培训的通知',
                    'central_message': '按时参加培训并报送名单',
                    'sections': [
                        {'title': '通知缘由', 'goal': '说明目的', 'evidence_needs': ['培训安排']},
                        {'title': '有关事项', 'goal': '写清安排', 'evidence_needs': ['培训时间']},
                    ],
                },
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps(
                {
                    'items': [
                        {
                            'claim': '培训时间',
                            'quote': '2026年12月22日上午9:00',
                            'source': '用户材料',
                            'locator': '培训安排',
                            'confidence': 'high',
                        }
                    ],
                    'gaps': [],
                },
                ensure_ascii=False,
            )
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)

    first = asyncio.run(_collect(service, conv, '写一份冬季安全生产培训通知'))
    assert first[-1]['type'] == 'result'
    assert first[-1]['prep']['status'] == 'interviewing'
    assert first[-1]['prep']['plan_ready'] is False
    assert 'Q1' in first[-1]['text']

    second = asyncio.run(_collect(service, conv, '是，按推荐'))
    assert second[-1]['prep']['status'] == 'interviewing'
    assert second[-1]['prep']['plan_ready'] is False
    assert '再确认一下' in second[-1]['text']
    assert 'plan' not in (conv['meta']['writing_prep'] or {})

    third = asyncio.run(_collect(service, conv, '是，按推荐'))
    assert third[-1]['prep']['status'] == 'awaiting_confirm'
    assert third[-1]['prep']['plan_ready'] is True
    state = conv['meta']['writing_prep']
    assert state['status'] == 'awaiting_confirm'
    assert state['plan']['sections']
    assert state['evidence']['items']
    assert '确认并开始写作' in third[-1]['text']
    assert calls.count('plan') == 1 and calls.count('evidence') == 1

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    with pytest.raises(ProductWritingPrepError):
        asyncio.run(service.confirm(conv))


def test_no_confirm_before_plan():
    service, webchat = _service()
    conv = _conversation(webchat)
    with pytest.raises(ProductWritingPrepError):
        asyncio.run(service.confirm(conv))


def test_plan_and_evidence_run_concurrently(monkeypatch):
    service, webchat = _service()
    conv = _conversation(webchat)
    barrier = asyncio.Barrier(2)
    seen: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {'task': '写一份通知', 'evidence_queries': ['q']},
                },
            )
        if role == 'plan':
            seen.append('plan')
            await asyncio.wait_for(barrier.wait(), 2)
            return '{"title":"t","sections":[{"title":"一"}]}'
        if role == 'evidence':
            seen.append('evidence')
            await asyncio.wait_for(barrier.wait(), 2)
            return '{"items":[{"claim":"c","quote":"q","source":"s"}],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    # 直接跑一轮，answer_rounds=2 可满足最少轮数。
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'p',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '写一份通知',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'default',
            'profile': {'id': 'default', 'name': '默认', 'sections': []},
            'answer_rounds': 1,
            'min_rounds': 2,
            'max_rounds': 5,
            'brief': {'task': '写一份通知'},
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
        }
    }
    events = asyncio.run(_collect(service, conv, '确认'))
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert sorted(seen) == ['evidence', 'plan']


def test_interview_state_repair_keeps_context_and_does_not_use_generic_state(monkeypatch):
    service, webchat = _service()
    conv = _conversation(webchat)
    calls: list[tuple[str, str]] = []
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-repair',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '写一份关于冬季培训的通知',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'default',
            'profile': {'id': 'default', 'name': '默认', 'sections': []},
            'answer_rounds': 1,
            'min_rounds': 2,
            'max_rounds': 3,
            'brief': {'task': '写一份关于冬季培训的通知', 'audience': '各生产单位'},
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
        }
    }

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append((role, prompt_extra))
        if role == 'interview':
            n = sum(1 for item in calls if item[0] == 'interview')
            if n == 1:
                return '需求已问清，最终需求单已发送给用户；状态块已附上。'
            assert '【格式修复】' in prompt_extra
            assert '写一份关于冬季培训的通知' in text
            return '需求已问清。\n【访谈状态】\n' + json.dumps(
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '写一份关于冬季培训的通知',
                        'audience': '各生产单位',
                        'open_questions': [],
                    },
                },
                ensure_ascii=False,
            )
        if role == 'plan':
            return '{"sections":[{"title":"通知缘由","goal":"说明目的"}]}'
        if role == 'evidence':
            return '{"items":[],"gaps":[{"need":"培训时间"}]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = asyncio.run(_collect(service, conv, '是，按推荐'))
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    state = conv['meta']['writing_prep']
    assert state['brief']['task'] == '写一份关于冬季培训的通知'
    assert state['brief']['audience'] == '各生产单位'
    assert '已发送给用户' not in state['plan_text']
    assert any(role == 'interview' for role, _ in calls) and len([1 for role, _ in calls if role == 'interview']) == 2
