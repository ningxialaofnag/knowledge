"""T2-1：A1 need_brief 固化、旧 brief 兼容与刷新恢复。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepService,
    _normalize_brief,
    _normalize_need_brief,
    _seed_task_type,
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
    row = {'uuid': 'conv-need', 'workspace_uuid': 'ws-1', 'meta': {}, 'material_sid': ''}
    webchat.conversations.rows['conv-need'] = row
    return row


def _service():
    webchat = _Webchat()
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]

    async def material_block(conversation, materials):
        return ''

    service._material_block = material_block  # type: ignore[method-assign]
    return service, webchat


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


def _collect(service, conversation, text):
    async def run():
        return [item async for item in service.run_message(conversation, text)]

    return asyncio.run(run())


def test_a1_need_brief_is_persisted_and_restored_after_refresh(monkeypatch):
    service, webchat = _service()
    conv = _conversation(webchat)
    seen = {'interview': '', 'calls': 0}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            seen['interview'] = text
            seen['calls'] += 1
            ready = seen['calls'] >= 2
            domains = [{'id': 'anquan-huanbao', 'name': '安全环保'}] if not ready else []
            return _interview_output(
                'Q1 这份通知发给谁？推荐：各下属单位。' if not ready else '',
                {
                    'ready': ready,
                    'frontier': [] if ready else ['读者'],
                    'task_type': 'write',
                    'need_brief': {
                        'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.92},
                        # 续答时 A1 可能回空 domains；已有领域必须保留，不能被“按推荐”清掉。
                        'domains': domains,
                        'task': {'id': 'write', 'name': '写作'},
                        'audience': '各下属单位',
                        'format': 'docx',
                        'constraints': ['12月30日前反馈', '引用安全生产法'],
                    },
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'doc_type': '通知',
                        'audience': '各下属单位',
                        'must_include': ['培训时间', '名单报送'],
                    },
                },
            )
        if role == 'plan':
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
            return json.dumps({'items': [], 'gaps': []})
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    first = _collect(service, conv, '写一份冬季安全生产培训通知')
    assert first[-1]['prep']['status'] == 'interviewing'
    assert first[-1]['prep']['need_brief']['genre']['name'] == '通知'
    events = _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert '【当前需求单】' in seen['interview']
    assert state['task_type'] == 'write'
    assert state['need_brief'] == {
        'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.92},
        'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
        'task': {'id': 'write', 'name': '写作'},
        'audience': '各下属单位',
        'format': 'docx',
        'constraints': ['12月30日前反馈', '引用安全生产法'],
    }
    assert events[-1]['prep']['need_brief'] == state['need_brief']
    assert events[-1]['prep']['task_type'] == 'write'

    # 刷新：新服务实例只从持久化的会话 meta 恢复，不再调用 A1。
    refreshed = ProductWritingPrepService(SimpleNamespace(), webchat)
    restored = refreshed.get_state(conv)
    assert refreshed.view(restored)['need_brief'] == state['need_brief']
    assert refreshed.view(restored)['task_type'] == 'write'
    confirmed = asyncio.run(refreshed.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert confirmed['need_brief']['genre']['name'] == '通知'


def test_a1_task_type_overrides_entry_seed_and_bad_values_do_not_crash(monkeypatch):
    service, webchat = _service()
    conv = _conversation(webchat)
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-old',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '把这份总结改成对外介绍',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'summary',
            'profile': {
                'id': 'summary',
                'name': '总结/汇报材料工作流',
                'doc': '总结',
                'sections': ['工作概况'],
            },
            'answer_rounds': 1,
            'min_rounds': 1,
            'max_rounds': 3,
            'brief': {'task': '把这份总结改成对外介绍', 'doc_type': '总结'},
            'task_type': 'write',
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
        }
    }

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    'task_type': 'polish',
                    'need_brief': {
                        'genre': {'id': 'Bad ID!', 'name': '通知', 'confidence': '高'},
                        'domains': {'bad': 1},
                        'audience': ['不是字符串'],
                        'format': {'x': 1},
                        'constraints': {'x': 1},
                    },
                    'brief': {
                        'task': '把这份总结改成对外介绍',
                        'doc_type': '通知',
                        'audience': '各生产单位',
                        'must_include': ['各生产单位'],
                    },
                },
            )
        if role == 'plan':
            return '{"title":"t","sections":[{"title":"一"}]}'
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = _collect(service, conv, '按推荐')
    state = conv['meta']['writing_prep']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    # A1 的最终任务类型优先；坏字段被忽略，不把列表/对象原样落库。
    assert state['task_type'] == 'polish'
    assert state['need_brief']['task'] == {'id': 'polish', 'name': '润色'}
    assert state['need_brief']['genre']['id'] == 'gongwen'
    assert state['need_brief']['domains'] == []
    assert state['need_brief']['audience'] == '各生产单位'
    assert state['need_brief']['format'] == 'docx'
    assert isinstance(state['need_brief']['constraints'], list)
    assert state['need_brief']['constraints']


def test_old_brief_and_old_session_flow_without_new_fields(monkeypatch):
    # 旧 brief 的所有原字段不变，缺 need_brief 时旧流程继续使用 brief。
    old = {
        'task': '写一份关于冬季培训的通知',
        'doc_type': '通知',
        'audience': '各生产单位',
        'must_include': ['培训时间'],
        'must_avoid': ['编造标准号'],
        'open_questions': ['假期起止'],
    }
    normalized = _normalize_brief(old, {'tone': '庄重'})
    assert normalized['task'] == old['task']
    assert normalized['audience'] == old['audience']
    assert normalized['must_include'] == ['培训时间']
    assert normalized['must_avoid'] == ['编造标准号']
    assert normalized['tone'] == '庄重'
    assert 'need_brief' not in normalized
    seed = _normalize_need_brief(
        None,
        profile={'id': 'notice', 'doc': '通知'},
        brief=old,
        task_type='write',
    )
    assert seed['genre']['id'] == 'gongwen'
    assert seed['genre']['name'] == '通知'
    assert seed['genre']['confidence'] >= 0
    assert seed['audience'] == '各生产单位'
    assert '培训时间' in seed['constraints']

    service, webchat = _service()
    conv = _conversation(webchat)
    conv['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-legacy',
            'status': 'interviewing',
            'created_at': '',
            'original_text': '写一份关于冬季培训的通知',
            'attachments': [],
            'model_uuid': '',
            'skill': '',
            'profile_id': 'notice',
            'profile': {
                'id': 'notice',
                'name': '通知工作流',
                'doc': '通知',
                'sections': ['通知缘由', '有关事项'],
            },
            'answer_rounds': 0,
            'min_rounds': 1,
            'max_rounds': 3,
            'brief': dict(old),
            'frontier': [],
            'dialogue': [],
            'timings': {},
            'plan_text': '',
        }
    }
    seen = {'plan': ''}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    # 故意不带 need_brief / task_type，模拟旧 A1 输出。
                    'brief': {
                        'task': '写一份关于冬季培训的通知',
                        'doc_type': '通知',
                        'audience': '各生产单位',
                        'must_include': ['培训时间'],
                    },
                },
            )
        if role == 'plan':
            seen['plan'] = text
            return '{"title":"培训通知","sections":[{"title":"通知缘由"}]}'
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    events = _collect(service, conv, '是，就按推荐')
    state = conv['meta']['writing_prep']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'
    assert state['task_type'] == 'write'
    assert state['need_brief']['genre']['name'] == '通知'
    assert state['brief']['task'] == '写一份关于冬季培训的通知'
    assert state['brief']['must_include'] == ['培训时间']
    assert '培训时间' in seen['plan']


def test_domain_id_only_uses_chinese_display_name():
    result = _normalize_need_brief(
        {'domains': ['ehs-expert', {'id': 'computer-expert'}]},
        profile={'id': 'notice', 'doc': '通知'},
        task_type='write',
    )
    assert result['domains'] == [
        {'id': 'ehs-expert', 'name': '安全环保'},
        {'id': 'computer-expert', 'name': '计算机'},
    ]


def test_four_task_types_are_canonicalized():
    assert _seed_task_type({'id': 'review'}, '') == 'review'
    assert _seed_task_type({'id': 'polish'}, '修改') == 'revise'
    assert _seed_task_type({'id': 'notice'}, '起草') == 'write'
    for raw in ('write', '起草', '写一份'):
        assert _normalize_need_brief(
            {'task': {'id': raw}}, profile={'id': 'notice', 'doc': '通知'}, task_type=''
        )['task']['id'] == 'write'
    for raw, expected in (
        ('revise', 'revise'),
        ('修改', 'revise'),
        ('review', 'review'),
        ('审查', 'review'),
        ('审校', 'review'),
        ('polish', 'polish'),
        ('润色', 'polish'),
        ('校对', 'polish'),
    ):
        result = _normalize_need_brief(
            {'task': {'id': raw}}, profile={'id': 'notice', 'doc': '通知'}, task_type=''
        )
        assert result['task'] == {'id': expected, 'name': result['task']['name']}
