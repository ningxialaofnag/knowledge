"""W-07 / S-511：换包后旧 profile/plan/evidence/确认卡不得继续冒充新包。"""

from __future__ import annotations

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import TASK_ROLE_SUBSETS, load_profiles
from langbot.pkg.product.writing_prep import (
    ProductWritingPrepError,
    ProductWritingPrepService,
)

ROLES = {
    'gongwen': 'writing',
    'lunwen': 'writing',
    'ehs-expert': 'domain',
    'writing-task': 'task',
    'revise-task': 'task',
    'review-task': 'task',
    'polish-task': 'task',
}
NAMES = {
    'gongwen': '公文写作',
    'lunwen': '论文与研究报告',
    'ehs-expert': '安全环保专家',
    'writing-task': '写作',
    'revise-task': '修改',
    'review-task': '审校',
    'polish-task': '润色',
}
TASKS = {
    'writing-task': 'write',
    'revise-task': 'revise',
    'review-task': 'review',
    'polish-task': 'polish',
}


def _plan_for(ids: list[str]) -> dict:
    skills = []
    for skill_id in ids:
        row = {
            'id': skill_id,
            'role': ROLES.get(skill_id, 'writing'),
            'name': NAMES.get(skill_id, skill_id),
            'revision': 'r1',
            'digest': 'd1',
            'enabled': True,
            'reason': '用户指定',
            'confidence': 1.0,
            'source': 'user',
        }
        task = TASKS.get(skill_id)
        if task:
            row['task'] = [task]
            row['roles'] = list(TASK_ROLE_SUBSETS[task])
        skills.append(row)
    return {
        'route_version': 'route-v2',
        'skills': skills,
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {'used': False, 'role': 'writing', 'kind': 'default_profile', 'reason': ''},
        'tools_needed': [],
        'source': 'user' if ids else 'rule',
        'path': 'manual' if ids else 'fast_rule',
        'confidence': 0.9,
        'catalog_snapshot': 'snap-test',
        'catalog_size': len(ROLES),
        'model': {
            'uuid': '',
            'name': '',
            'elapsed_ms': 0,
            'attempts': 0,
            'status': 'not_called',
            'reason': '',
            'failures': [],
        },
        'fallback_reason': '',
        'route_ms': 1,
    }


class _FakeRoute:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def route(self, need_brief, **kwargs):
        self.calls.append({'need_brief': copy.deepcopy(need_brief), **kwargs})
        explicit = kwargs.get('explicit')
        ids = list(explicit) if explicit else ['gongwen', 'writing-task']
        return _plan_for(ids)


class _Conversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}
        self.appends: list[dict] = []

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
        item = {
            'role': kwargs.get('role'),
            'content': kwargs.get('content'),
            'metadata': kwargs.get('metadata') or {},
        }
        self.messages.setdefault(conversation_uuid, []).append(item)
        self.appends.append({'conversation': conversation_uuid, **kwargs})
        return {'ok': True}

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]


class _Webchat:
    def __init__(self, route=None) -> None:
        self.ap = SimpleNamespace()
        self.router = ProductRouter()
        self.conversations = _Conversations()
        self.skill_preloader = None
        self.route = route

    async def _execution_context(self, *, workspace_uuid=None):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')


def _service(route=None):
    webchat = _Webchat(route)
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    return service, webchat


def _state(
    *,
    ids: list[str],
    body: str = '',
    written: bool = True,
    status: str = 'completed',
    profile_id: str = 'notice',
    with_profile: bool = True,
):
    plan = _plan_for(ids)
    if written:
        plan['frozen'] = True
        plan['frozen_at'] = '2026-12-24 20:30:00'
    state = {
        'prep_id': 'prep-switch',
        'status': status,
        'created_at': '2026-12-24 20:00:00',
        'original_text': '写一份通知',
        'model_uuid': '',
        'skill': ids[0] if ids else '',
        'profile_id': profile_id,
        'requested_skills': list(ids),
        'answer_rounds': 2,
        'min_rounds': 2,
        'max_rounds': 5,
        'confirmed_at': '2026-12-24 20:30:00' if written else '',
        'need_brief': {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'task': {'id': 'write', 'name': '写作'},
        },
        'brief': {'task': '写一份通知', 'doc_type': '通知'},
        'plan': {'title': '通知', 'sections': [{'title': '事项'}]},
        'evidence': {'items': [{'claim': '旧证据', 'quote': '旧证据', 'source': '旧材料'}], 'gaps': []},
        'plan_text': '【方案已备好，确认后写正文】\n结构：1. 事项',
        'route_plan': plan,
        'skills': list(ids),
        'route_version': plan['route_version'],
        'body_written': written,
        'version_no': 1,
        'versions': [],
        'switch_pending': None,
        'last_body': body,
        'case_id': 'case-old' if written else '',
        'outputs': (
            [
                {
                    'key': 'docx',
                    'label': '定稿（Word）',
                    'name': '旧稿.docx',
                    'kind': 'docx',
                    'artifact_id': 'art-old',
                    'path': '/old.docx',
                }
            ]
            if written
            else []
        ),
    }
    if with_profile and profile_id:
        try:
            profiles = load_profiles()
            if profile_id in profiles:
                state['profile'] = profiles[profile_id]
                state['profile_name'] = str(profiles[profile_id].get('name') or profile_id)
        except Exception:  # noqa: BLE001 - 单测不因 profile 目录读取失败丢夹具
            pass
    return state


def _conversation(webchat, *, state, pipeline=None):
    meta = {'writing_prep': state}
    if pipeline is not None:
        meta['writing_pipeline'] = pipeline
    row = {
        'uuid': 'conv-switch',
        'workspace_uuid': 'ws-1',
        'kind': 'writing',
        'source': 'web',
        'material_sid': '',
        'meta': meta,
    }
    webchat.conversations.rows['conv-switch'] = row
    webchat.conversations.messages.setdefault('conv-switch', [])
    return row


def _install_model(monkeypatch, service, calls: list[dict], *, error_role: str = ''):
    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        calls.append({'role': role, 'text': text, 'prompt_extra': prompt_extra})
        if role == error_role:
            raise RuntimeError(f'{role} unavailable')
        if role == 'plan':
            context = json.loads(text.split('请基于以下输入完成方案：\n', 1)[1])
            profile_id = str((context.get('profile') or {}).get('id') or '')
            if profile_id == 'default':
                sections = [{'title': '摘要'}, {'title': '研究方法'}, {'title': '结论'}]
            else:
                sections = [{'title': '通知缘由'}, {'title': '有关事项'}]
            return json.dumps(
                {
                    'title': f'新方案-{profile_id}',
                    'sections': sections,
                    'source_profile': profile_id,
                },
                ensure_ascii=False,
            )
        if role == 'evidence':
            context = json.loads(text.split('然后立即输出 JSON：\n', 1)[1])
            return json.dumps(
                {
                    'items': [
                        {
                            'claim': '新证据',
                            'quote': '新证据内容',
                            'source': '用户材料',
                            'scope': context.get('retrieval_scope'),
                        }
                    ],
                    'gaps': [],
                },
                ensure_ascii=False,
            )
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)


@pytest.mark.parametrize('method', ['request_switch', 'adjust_route'])
def test_preconfirm_switch_rebuilds_profile_plan_evidence_and_card(monkeypatch, method):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    conv = _conversation(webchat, state=state)

    switched = asyncio.run(getattr(service, method)(conv, ['lunwen', 'writing-task']))

    assert switched['status'] == 'awaiting_confirm'
    assert switched['profile_id'] == 'default'
    assert switched['profile']['id'] == 'default'
    assert switched['profile_name'] != '通知工作流'
    assert switched['need_brief']['genre']['id'] == 'lunwen'
    assert switched['need_brief']['genre']['name'] == '论文'
    assert switched['brief']['doc_type'] == '论文'
    assert switched['plan']['title'] == '新方案-default'
    assert [row['title'] for row in switched['plan']['sections']] == ['摘要', '研究方法', '结论']
    assert '事项' not in json.dumps(switched['plan'], ensure_ascii=False)
    assert '事项' not in switched['plan_text']
    assert '摘要' in switched['plan_text']
    assert switched['evidence']['items'][0]['claim'] == '新证据'
    assert switched['route_plan']['skills'][0]['id'] == 'lunwen'
    assert switched['skills'] == ['lunwen', 'writing-task']
    assert [call['role'] for call in calls] == ['plan', 'evidence']
    plan_context = json.loads(calls[0]['text'].split('请基于以下输入完成方案：\n', 1)[1])
    assert plan_context['profile']['id'] == 'default'
    assert plan_context['brief']['doc_type'] == '论文'

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['profile_id'] == switched['profile_id'] == 'default'
    assert confirmed['plan'] == switched['plan']
    assert confirmed['evidence'] == switched['evidence']
    assert confirmed['route_plan']['skills'] == switched['route_plan']['skills']
    assert confirmed['skills'] == switched['skills'] == ['lunwen', 'writing-task']
    assert confirmed['route_plan']['frozen'] is True


@pytest.mark.parametrize(
    'action,expected_draft',
    [('rewrite', ''), ('keep', '旧版正文第一段。')],
)
def test_postwrite_switch_only_pending_then_decision_rebuilds_new_contract(
    monkeypatch, action, expected_draft
):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文第一段。')
    conv = _conversation(
        webchat,
        state=old,
        pipeline={'case_id': 'case-old', 'outputs': old['outputs']},
    )
    old_route = copy.deepcopy(old['route_plan'])
    old_plan = copy.deepcopy(old['plan'])

    pending_state = asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    # 写后换包在用户选择前只登记 pending，绝不改当前契约、不调重算模型。
    assert calls == []
    assert pending_state['status'] == 'completed'
    assert pending_state['body_written'] is True
    assert pending_state['profile_id'] == 'notice'
    assert pending_state['plan'] == old_plan
    assert pending_state['route_plan'] == old_route
    assert pending_state['skills'] == ['gongwen', 'writing-task']
    assert pending_state['versions'] == []
    assert pending_state['version_no'] == 1
    assert pending_state['switch_pending']['route_plan']['skills'][0]['id'] == 'lunwen'

    next_state = asyncio.run(service.decide_switch(conv, action))

    assert next_state['status'] == 'awaiting_confirm'
    assert next_state['body_written'] is False
    assert next_state['switch_pending'] is None
    assert next_state['profile_id'] == 'default'
    assert next_state['profile']['id'] == 'default'
    assert next_state['need_brief']['genre']['id'] == 'lunwen'
    assert next_state['need_brief']['genre']['name'] == '论文'
    assert next_state['brief']['doc_type'] == '论文'
    assert next_state['skills'] == ['lunwen', 'writing-task']
    assert next_state['requested_skills'] == ['lunwen', 'writing-task']
    assert next_state['route_plan']['skills'][0]['id'] == 'lunwen'
    assert next_state['plan']['title'] == '新方案-default'
    assert '事项' not in json.dumps(next_state['plan'], ensure_ascii=False)
    assert '事项' not in next_state['plan_text']
    assert '摘要' in next_state['plan_text']
    assert next_state['evidence']['items'][0]['claim'] == '新证据'
    assert next_state['base_draft'] == expected_draft
    assert next_state['version_no'] == 2
    assert [call['role'] for call in calls] == ['plan', 'evidence']

    # 归档旧版仍保留旧契约，不能被新 profile/plan 覆盖。
    assert len(next_state['versions']) == 1
    archived = next_state['versions'][0]
    assert archived['route_plan'] == old_route
    assert archived['plan'] == old_plan
    assert archived['skills'] == ['gongwen', 'writing-task']
    assert archived['body'] == '旧版正文第一段。'
    assert archived['archived_reason'] == f'switch_{action}'

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['profile_id'] == 'default'
    assert confirmed['plan'] == next_state['plan']
    assert confirmed['evidence'] == next_state['evidence']
    assert confirmed['route_plan']['skills'] == next_state['route_plan']['skills']
    assert confirmed['versions'][0]['route_plan']['skills'][0]['id'] == 'gongwen'


def test_postwrite_rebuild_failure_keeps_old_version_pending_and_body_then_retries(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls, error_role='evidence')
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文第一段。')
    conv = _conversation(
        webchat,
        state=old,
        pipeline={'case_id': 'case-old', 'outputs': old['outputs']},
    )
    asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))
    before = copy.deepcopy(conv['meta']['writing_prep'])

    with pytest.raises(ProductWritingPrepError, match='重算'):
        asyncio.run(service.decide_switch(conv, 'rewrite'))

    after = conv['meta']['writing_prep']
    assert after['status'] == 'completed'
    assert after['body_written'] is True
    assert after['last_body'] == '旧版正文第一段。'
    assert after['profile_id'] == before['profile_id'] == 'notice'
    assert after['plan'] == before['plan']
    assert after['route_plan'] == before['route_plan']
    assert after['versions'] == []
    assert after['version_no'] == 1
    assert after['switch_pending'] == before['switch_pending']

    _install_model(monkeypatch, service, calls)
    retried = asyncio.run(service.decide_switch(conv, 'rewrite'))

    assert retried['status'] == 'awaiting_confirm'
    assert retried['profile_id'] == 'default'
    assert retried['plan']['title'] == '新方案-default'
    assert retried['versions'][0]['route_plan']['skills'][0]['id'] == 'gongwen'
    assert len(retried['versions']) == 1
    assert retried['version_no'] == 2


def test_preconfirm_rebuild_failure_keeps_old_state_and_can_retry(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls, error_role='plan')
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    before = copy.deepcopy(state)
    conv = _conversation(webchat, state=state)

    with pytest.raises(ProductWritingPrepError, match='重算'):
        asyncio.run(service.adjust_route(conv, ['lunwen', 'writing-task']))

    current = conv['meta']['writing_prep']
    assert current['profile_id'] == 'notice'
    assert current['plan'] == before['plan']
    assert current['evidence'] == before['evidence']
    assert current['route_plan'] == before['route_plan']
    assert current['skills'] == ['gongwen', 'writing-task']
    assert current['status'] == 'awaiting_confirm'

    _install_model(monkeypatch, service, calls)
    switched = asyncio.run(service.adjust_route(conv, ['lunwen', 'writing-task']))

    assert switched['profile_id'] == 'default'
    assert switched['route_plan']['skills'][0]['id'] == 'lunwen'
    assert switched['plan']['title'] == '新方案-default'
    assert '事项' not in switched['plan_text']


def test_domain_only_skill_change_recomputes_plan_and_evidence(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    conv = _conversation(webchat, state=state)

    changed = asyncio.run(
        service.adjust_route(conv, ['gongwen', 'ehs-expert', 'writing-task'])
    )

    assert [call['role'] for call in calls] == ['plan', 'evidence']
    assert changed['profile_id'] == 'notice'
    assert changed['need_brief']['genre'] == {'id': 'gongwen', 'name': '通知'}
    assert changed['brief']['doc_type'] == '通知'
    assert changed['skills'] == ['gongwen', 'ehs-expert', 'writing-task']
    assert changed['plan']['title'] != '通知'
    assert changed['evidence']['items'][0]['claim'] == '新证据'
    assert '旧证据' not in json.dumps(changed['evidence'], ensure_ascii=False)


def test_unchanged_gongwen_selection_does_not_recompute(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    conv = _conversation(webchat, state=state)

    same = asyncio.run(service.adjust_route(conv, ['gongwen', 'writing-task']))

    assert calls == []
    assert same['profile_id'] == 'notice'
    assert same['plan'] == state['plan']
    assert same['evidence'] == state['evidence']
    assert same['route_plan']['skills'][0]['id'] == 'gongwen'


def test_preconfirm_task_switch_uses_deterministic_plan_without_model(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    conv = _conversation(webchat, state=state)

    changed = asyncio.run(service.adjust_route(conv, ['gongwen', 'review-task']))

    assert calls == []
    assert changed['task_type'] == 'review'
    assert changed['plan']['title'] == '审校意见'
    assert changed['plan']['sections'] == []
    assert '事项' not in changed['plan_text']
    assert '确认并开始审校' in changed['plan_text']
    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['task_type'] == 'review'
    assert confirmed['plan'] == changed['plan']


def test_legacy_state_without_route_plan_still_confirms_without_recompute(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    state.pop('route_plan')
    state.pop('skills')
    state.pop('route_version')
    conv = _conversation(webchat, state=state)

    confirmed = asyncio.run(service.confirm(conv))

    assert confirmed['status'] == 'writing'
    assert confirmed['profile_id'] == 'notice'
    assert confirmed['plan'] == state['plan']
    assert calls == []
    assert 'frozen' not in confirmed.get('route_plan', {}) if confirmed.get('route_plan') else True


def test_confirm_rejects_legacy_profile_route_mismatch_and_adjust_repairs_it(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['lunwen', 'writing-task'], written=False, status='awaiting_confirm')
    # 模拟修复前已落库的坏状态：路线已是论文，profile/方案仍是通知。
    state['profile_id'] = 'notice'
    state['profile'] = load_profiles()['notice']
    state['plan'] = {'title': '通知', 'sections': [{'title': '事项'}]}
    state['plan_text'] = '结构：1. 事项'
    conv = _conversation(webchat, state=state)

    with pytest.raises(ProductWritingPrepError, match='不一致'):
        asyncio.run(service.confirm(conv))
    assert conv['meta']['writing_prep']['status'] == 'awaiting_confirm'
    assert calls == []

    repaired = asyncio.run(service.adjust_route(conv, ['lunwen', 'writing-task']))

    assert repaired['profile_id'] == 'default'
    assert repaired['brief']['doc_type'] == '论文'
    assert repaired['need_brief']['genre']['id'] == 'lunwen'
    assert '事项' not in json.dumps(repaired['plan'], ensure_ascii=False)
    assert [call['role'] for call in calls] == ['plan', 'evidence']
    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert confirmed['profile_id'] == 'default'


class _WConversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}
        self.appends: list[dict] = []

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        row = self.rows.get(conversation_uuid)
        if row and title:
            row['title'] = title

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

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        item = {
            'role': kwargs.get('role'),
            'content': kwargs.get('content'),
            'metadata': kwargs.get('metadata') or {},
        }
        self.messages.setdefault(conversation_uuid, []).append(item)
        self.appends.append({'conversation': conversation_uuid, **kwargs})
        return item


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


def test_webchat_confirm_payload_uses_the_same_new_contract(monkeypatch):
    route = _FakeRoute()
    conversations = _WConversations()
    webchat = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    webchat.local_account_uuid = 'acct-1'
    webchat.route = route
    prep = ProductWritingPrepService(SimpleNamespace(), webchat)
    webchat.prep = prep
    calls: list[dict] = []
    _install_model(monkeypatch, prep, calls)

    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    sid = 'conv-webchat-switch'
    webchat.conversations.rows[sid] = {
        'id': sid,
        'uuid': sid,
        'workspace_uuid': 'ws-1',
        'title': '写作测试',
        'kind': 'writing',
        'source': 'web',
        'material_sid': sid,
        'meta': {'writing_prep': state},
    }
    webchat.conversations.messages[sid] = []
    switched = asyncio.run(prep.adjust_route({'uuid': sid}, ['lunwen', 'writing-task']))
    assert switched['profile_id'] == 'default'
    captured: dict[str, object] = {}

    async def fake_writing(request, emit):
        captured['profile'] = request.get('profile')
        captured['prep'] = copy.deepcopy(request.get('prep') or {})
        captured['skill'] = request.get('skill')
        await emit({'type': 'text', 'text': '论文正文。'})
        return {'final_text': '论文正文。', 'run_id': 'run-new', 'case_id': 'case-new'}

    webchat.writing_runner = fake_writing

    async def run_events():
        return [
            event
            async for event in webchat.stream_events(
                '确认并开始写作', session_id=sid, prep_action='confirm'
            )
        ]

    events = asyncio.run(run_events())
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'completed'
    payload = captured['prep']
    assert captured['profile'] == 'default'
    assert captured['skill'] == 'lunwen'
    assert payload['profile_id'] == 'default'
    assert payload['brief']['doc_type'] == '论文'
    assert payload['plan'] == switched['plan']
    assert payload['evidence'] == switched['evidence']
    assert payload['skills'] == switched['skills'] == ['lunwen', 'writing-task']
    assert '事项' not in json.dumps(payload['plan'], ensure_ascii=False)
    persisted = webchat.conversations.rows[sid]['meta']['writing_prep']
    assert persisted['profile_id'] == payload['profile_id']
    assert persisted['plan'] == payload['plan']
    assert persisted['evidence'] == payload['evidence']
    assert persisted['route_plan']['frozen'] is True
    assert payload['route_plan'] == persisted['route_plan']
    assert payload['route_plan']['skills'] == switched['route_plan']['skills']


# W-52 / S-564：换包重算要复用本轮已用的临时 materials（有上限快照），旧 state 无字段按空。
@pytest.mark.parametrize('method', ['request_switch', 'adjust_route'])
def test_preconfirm_rebuild_reuses_temporary_materials_snapshot(monkeypatch, method):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    state['plan_materials'] = [
        {'title': '会议要求', 'source': '参会人', 'text': '临时材料正文：周一下午三点开会。'}
    ]
    conv = _conversation(webchat, state=state)

    switched = asyncio.run(getattr(service, method)(conv, ['lunwen', 'writing-task']))

    assert switched['route_plan']['skills'][0]['id'] == 'lunwen'
    assert switched['plan_materials'] == state['plan_materials']
    assert [call['role'] for call in calls] == ['plan', 'evidence']
    plan_context = json.loads(calls[0]['text'].split('请基于以下输入完成方案：\n', 1)[1])
    assert '临时材料正文：周一下午三点开会。' in plan_context['user_materials']
    evidence_context = json.loads(calls[1]['text'].split('然后立即输出 JSON：\n', 1)[1])
    assert '临时材料正文：周一下午三点开会。' in evidence_context['user_materials']


def test_preconfirm_rebuild_without_materials_snapshot_keeps_empty_materials(monkeypatch):
    route = _FakeRoute()
    service, webchat = _service(route)
    calls: list[dict] = []
    _install_model(monkeypatch, service, calls)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    assert 'plan_materials' not in state
    conv = _conversation(webchat, state=state)

    switched = asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    assert switched['route_plan']['skills'][0]['id'] == 'lunwen'
    plan_context = json.loads(calls[0]['text'].split('请基于以下输入完成方案：\n', 1)[1])
    assert plan_context['user_materials'] == ''
