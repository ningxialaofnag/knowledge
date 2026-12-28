"""写作前 Grill Me 访谈：轮数、确认门、并行准备与状态持久化。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing_prep import (
    DEFAULT_MAX_ROUNDS,
    DEFAULT_MIN_ROUNDS,
    STATE_SENTINEL,
    ProductWritingPrepError,
    ProductWritingPrepService,
    _render_plan_text,
    is_accept_text,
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


def test_default_round_policy_is_zero_to_three_and_accept_texts():
    # S-720：默认不强制提问，能直接写的请求 0 轮进入成文。
    assert DEFAULT_MIN_ROUNDS == 0
    assert DEFAULT_MAX_ROUNDS == 3
    for text in ('是', '是，就按推荐', '就按推荐', '都按推荐', '可以，按你推荐的来', '确认理解'):
        assert is_accept_text(text), text
    for text in ('推荐什么？', '不要按推荐', '是，但先改标题'):
        assert not is_accept_text(text), text


def test_compact_confirmation_card_keeps_only_decisions_and_actions():
    brief = {
        'task': '面向外部客户介绍产品：能解决什么问题、带来什么价值、怎么接入、如何开始。' * 4,
        'doc_type': '对外介绍型总结/汇报材料（沿用总结五节骨架）',
        'audience': '潜在企业客户、合作伙伴与现场听众',
        'purpose': '让客户在最短时间内理解产品价值并愿意进一步接触和试用。',
        'must_include': [
            '知识中枢企业版的定位与适用对象',
            '可核对的能力与价值',
            '接入方式与前置条件',
            '开始使用的下一步',
        ],
        'must_avoid': ['内部存在的问题', '下一年度内部打算'],
        'open_questions': ['是否需要提供联系人和预约方式'],
    }
    plan = {
        'title': '知识中枢企业版：为企业解决什么问题、带来什么价值',
        'central_message': '这一句不应出现在确认卡里',
        'sections': [
            {'title': '工作概况', 'goal': '一大段章节目标不应出现在确认卡里'},
            {'title': '主要做法', 'goal': '一大段章节目标不应出现在确认卡里'},
            {'title': '成效与数据', 'goal': '一大段章节目标不应出现在确认卡里'},
            {'title': '存在问题', 'goal': '一大段章节目标不应出现在确认卡里'},
            {'title': '下一年度打算', 'goal': '一大段章节目标不应出现在确认卡里'},
        ],
    }
    evidence = {'items': [{'claim': 'c', 'quote': 'q'}] * 6, 'gaps': [{'need': 'n'}] * 5}
    card = _render_plan_text(brief, plan, evidence)
    assert len(card) <= 600, len(card)
    assert '写什么：' in card and '结构：' in card
    assert '确认并开始写作' in card
    assert '一大段章节目标' not in card
    assert '这一句不应出现' not in card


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


def test_one_answer_round_then_plan_when_default_policy(monkeypatch):
    service, webchat = _service()
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    interview_calls: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            interview_calls.append(text)
            if len(interview_calls) == 1:
                return _interview_output(
                    'Q1 给谁看？建议：企业客户。\nQ2 要多长？建议：1200～1600 字。',
                    {
                        'ready': False,
                        'frontier': ['读者', '篇幅'],
                        'brief': {
                            'task': '写一份产品对外介绍',
                            'evidence_queries': ['产品能力'],
                        },
                    },
                )
            assert '【用户已整体接受上一轮推荐】' in text
            return _interview_output(
                '需求已清楚，正在整理方案。',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '写一份产品对外介绍',
                        'audience': '企业客户',
                        'length': '1200～1600 字',
                        'open_questions': [],
                    },
                },
            )
        if role == 'plan':
            return json.dumps(
                {
                    'title': '产品对外介绍',
                    'sections': [
                        {'title': '是什么', 'goal': '说明定位'},
                        {'title': '解决什么问题', 'goal': '说明客户痛点'},
                        {'title': '能带来什么', 'goal': '说明价值'},
                        {'title': '怎么做到', 'goal': '说明做法'},
                        {'title': '怎么开始', 'goal': '说明下一步'},
                    ],
                },
                ensure_ascii=False,
            )
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    first = asyncio.run(_collect(service, conv, '写一份产品对外介绍'))
    assert first[-1]['prep']['status'] == 'interviewing'
    assert first[-1]['prep']['round'] == 1
    second = asyncio.run(_collect(service, conv, '是，就按推荐'))
    assert second[-1]['prep']['status'] == 'awaiting_confirm'
    assert second[-1]['prep']['plan_ready'] is True
    state = conv['meta']['writing_prep']
    assert state['answer_rounds'] == 1
    assert state['brief']['audience'] == '企业客户'
    assert len(state['plan_text']) <= 600, len(state['plan_text'])
    assert '确认并开始写作' in state['plan_text']


def test_blocking_question_can_still_ask_more_than_one_round(monkeypatch):
    service, webchat = _service()
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    calls = 0

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        nonlocal calls
        if role == 'interview':
            calls += 1
            if calls == 1:
                return _interview_output(
                    'Q1 培训时间是否已定？建议：尚未确定就先写“另行通知”。',
                    {
                        'ready': False,
                        'frontier': ['培训时间'],
                        'brief': {'task': '写一份正式培训通知'},
                    },
                )
            if calls == 2:
                return _interview_output(
                    '培训时间对成稿是阻断项。请确认具体日期；未定就回“按推荐”。',
                    {
                        'ready': False,
                        'frontier': ['培训时间'],
                        'brief': {'task': '写一份正式培训通知', 'open_questions': ['培训时间']},
                    },
                )
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '写一份正式培训通知',
                        'open_questions': ['培训时间另行通知'],
                    },
                },
            )
        if role == 'plan':
            return '{"title":"培训通知","sections":[{"title":"通知缘由"}]}'
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    first = asyncio.run(_collect(service, conv, '写一份正式培训通知'))
    assert first[-1]['prep']['status'] == 'interviewing'
    second = asyncio.run(_collect(service, conv, '时间还没定'))
    assert second[-1]['prep']['status'] == 'interviewing'
    assert 'plan' not in (conv['meta']['writing_prep'] or {})
    third = asyncio.run(_collect(service, conv, '时间另行通知'))
    assert third[-1]['prep']['status'] == 'awaiting_confirm'


def test_no_confirm_before_plan():
    service, webchat = _service()
    conv = _conversation(webchat)
    with pytest.raises(ProductWritingPrepError):
        asyncio.run(service.confirm(conv))


def test_interview_direction_change_to_intro_switches_profile(monkeypatch):
    service, webchat = _service()
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-intro',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '帮我写个知识中枢企业版的总结，主要讲帮企业解决什么问题、实现哪些功能',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'summary',
            'profile': {
                'id': 'summary',
                'name': '总结/汇报材料工作流',
                'doc': '总结',
                'sections': ['工作概况', '主要做法', '成效与数据', '存在问题', '下一年度打算'],
            },
            'answer_rounds': 0,
            'min_rounds': 1,
            'max_rounds': 3,
            'brief': {'task': '帮我写个企业版总结'},
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
        }
    }
    seen = {'interview': '', 'plan': ''}
    promo_sections = ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始']

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            seen['interview'] = text
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    'brief': {
                        'task': '给用户做个知识中枢企业版介绍，一两千字',
                        'doc_type': '对外介绍',
                        'audience': '外部客户或潜在用户',
                        'length': '1200～1600 字',
                    },
                },
            )
        if role == 'plan':
            seen['plan'] = text
            return json.dumps(
                {'title': '知识中枢企业版：在 LangBot 上补上组织与权限',
                 'must_include': ['五节骨架', '联系人与署名单位留占位待补'],
                 'sections': [
                     {'title': name,
                      'key_points': ['部署方式待确认'] if name == '解决什么问题' else ['按客户视角写']}
                     for name in promo_sections
                 ]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = asyncio.run(_collect(service, conv, '给用户做个介绍，一两千字，不要内部问题和下一年度'))

    state = conv['meta']['writing_prep']
    assert state['profile_id'] == 'promo'
    assert state['profile']['sections'] == promo_sections
    assert '对外介绍工作流' in seen['interview']
    assert '对外介绍' in seen['plan']
    assert state['plan']['must_include'] == ['五节骨架']
    assert state['plan']['sections'][1]['key_points'] == []
    assert any('待确认' in item for item in state['plan']['must_avoid'])
    assert 'LangBot' not in state['plan']['title']
    assert '在现有平台上' in state['plan']['title']
    assert all(name in seen['plan'] for name in promo_sections)
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert '工作概况' not in events[-1]['text']
    assert '存在问题' not in events[-1]['text']


def test_direction_switch_to_intro_closes_without_another_question(monkeypatch):
    """用户改口成对外介绍时不能再问一轮：模型返回 ready=false 也只出方案卡。"""

    service, webchat = _service()
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-intro-close',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '帮我写个知识中枢企业版的总结',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'summary',
            'profile': {
                'id': 'summary',
                'name': '总结/汇报材料工作流',
                'doc': '总结',
                'sections': ['工作概况', '主要做法', '成效与数据', '存在问题', '下一年度打算'],
            },
            'answer_rounds': 1,
            'min_rounds': 1,
            'max_rounds': 3,
            'brief': {'task': '帮我写个企业版总结'},
            'frontier': ['Q1 是否按对内汇报口径？'],
            'dialogue': [{'role': 'assistant', 'text': 'Q1 是否按对内汇报口径？'}],
            'timings': {},
            'plan_text': '',
        }
    }
    prompt_seen = {'interview': ''}
    promo_sections = ['是什么', '解决什么问题', '能带来什么', '怎么做到', '怎么开始']

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            prompt_seen['interview'] = text
            return _interview_output(
                'Q1 企业版是否已经上线？Q2 是否沿用产品介绍口径？',
                {
                    'ready': False,
                    'frontier': ['Q1 企业版是否已经上线？', 'Q2 是否沿用产品介绍口径？'],
                    'brief': {
                        'task': '给用户做个知识中枢企业版介绍，一两千字',
                        'doc_type': '对外介绍',
                        'audience': '外部客户或潜在用户',
                        'length': '1200～1600 字',
                    },
                },
            )
        if role == 'plan':
            return json.dumps(
                {'title': '知识中枢企业版介绍',
                 'sections': [{'title': name, 'key_points': ['按客户视角写']}
                              for name in promo_sections]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = asyncio.run(
        _collect(service, conv, '给用户做个介绍，一两千字，不要写存在的问题和下一年度打算')
    )

    state = conv['meta']['writing_prep']
    assert state['profile_id'] == 'promo'
    assert state['answer_rounds'] == 2
    assert state['ready'] is True
    assert state['frontier'] == []
    assert '本轮直接按“对外介绍”收尾' in prompt_seen['interview']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert 'Q1 企业版是否已经上线' not in events[-1]['text']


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


def _quick_interview_output(**overrides):
    state = {
        'ready': True,
        'mode': 'quick',
        'frontier': [],
        'task_type': 'write',
        'need_brief': {
            'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
            'audience': '全体员工',
            'format': 'docx',
            'constraints': [],
        },
        'brief': {
            'task': '写一份明天上午九点开会的会议通知',
            'doc_type': '通知',
            'audience': '全体员工',
            'must_include': ['明天上午九点开会'],
        },
    }
    state.update(overrides)
    return _interview_output('', state)


def test_first_turn_quick_mode_skips_plan_and_evidence_calls(monkeypatch):
    """S-720：模型判断能直接写（首轮 ready + mode=quick），不调方案/证据官。"""
    service, webchat = _service()
    service._round_policy = lambda: (0, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    calls: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append(role)
        assert role == 'interview', f'轻量通道不应调用 {role}'
        return _quick_interview_output()

    monkeypatch.setattr(service, '_call_agent', fake_agent)

    events = asyncio.run(_collect(service, conv, '写一份明天上午九点开会的会议通知'))
    assert events[-1]['type'] == 'result'
    assert calls == ['interview']
    view = events[-1]['prep']
    assert view['status'] == 'awaiting_confirm'
    assert view['mode'] == 'quick'
    assert '确认并开始写作' in events[-1]['text']
    assert '不会生成定稿' not in events[-1]['text']
    state = conv['meta']['writing_prep']
    assert state['plan']['quick'] is True
    assert state['evidence'].get('skipped') is True


def test_quick_mode_is_not_used_after_interview_asked_questions(monkeypatch):
    """S-720：问过用户一轮后不再走轻量通道，方案/证据照常准备。"""
    service, webchat = _service()
    service._round_policy = lambda: (0, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    calls: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append(role)
        if role == 'interview':
            n = calls.count('interview')
            if n == 1:
                return _interview_output(
                    'Q1 这份通知发给谁？建议：全体员工。',
                    {
                        'ready': False,
                        'mode': 'standard',
                        'frontier': ['读者'],
                        'brief': {'task': '写个通知'},
                    },
                )
            return _quick_interview_output(brief={
                'task': '写一份明天上午九点开会的会议通知',
                'doc_type': '通知',
                'audience': '全体员工',
                'must_include': ['明天上午九点开会'],
            })
        if role == 'plan':
            return json.dumps({'title': '会议通知', 'sections': [{'title': '通知事项'}]}, ensure_ascii=False)
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)

    # 过短的模糊请求（<12 字）允许先问；S-724 的强制轻量化只对明确请求生效。
    first = asyncio.run(_collect(service, conv, '写个通知'))
    assert first[-1]['prep']['status'] == 'interviewing'
    second = asyncio.run(_collect(service, conv, '是，按推荐'))
    assert second[-1]['prep']['status'] == 'awaiting_confirm'
    assert second[-1]['prep']['mode'] == 'standard'
    assert calls.count('plan') == 1 and calls.count('evidence') == 1


def test_actionable_first_request_overrides_model_questions_to_quick(monkeypatch):
    """S-724：明确请求模型仍追问时，后端强制忽略追问直接轻量成文。"""
    service, webchat = _service()
    service._round_policy = lambda: (0, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)
    calls: list[str] = []

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append(role)
        assert role == 'interview', f'明确请求不应调用 {role}'
        return _interview_output(
            'Q1 会议地点在哪里？建议：公司会议室。',
            {
                'ready': False,
                'mode': 'standard',
                'frontier': ['会议地点'],
                'task_type': 'write',
                'need_brief': {
                    'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
                    'domains': [],
                    'task': {'id': 'write', 'name': '写作'},
                    'audience': '全体员工',
                    'format': 'docx',
                    'constraints': [],
                },
                'brief': {
                    'task': '写一份明天上午9点开全体会议的会议通知',
                    'doc_type': '通知',
                    'audience': '全体员工',
                    'open_questions': ['会议地点待确认'],
                },
            },
        )

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = asyncio.run(
        _collect(
            service, conv,
            '写一份明天上午9点开全体会议的会议通知，发给全体员工，约300字。',
        )
    )
    assert calls == ['interview']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert events[-1]['prep']['mode'] == 'quick'
    assert 'Q1' not in str(events[-1].get('text') or '')
    state = conv['meta']['writing_prep']
    assert state['frontier'] == []
    assert state['ready'] is True


def test_short_vague_request_can_still_ask_questions(monkeypatch):
    service, webchat = _service()
    service._round_policy = lambda: (0, 3)  # type: ignore[method-assign]
    conv = _conversation(webchat)

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'interview'
        return _interview_output(
            'Q1 你想写什么主题？',
            {
                'ready': False,
                'mode': 'standard',
                'frontier': ['主题'],
                'task_type': 'write',
                'brief': {'task': '帮我写一下'},
            },
        )

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = asyncio.run(_collect(service, conv, '帮我写一下'))
    assert events[-1]['prep']['status'] == 'interviewing'
    assert 'Q1' in str(events[-1].get('text') or '')
