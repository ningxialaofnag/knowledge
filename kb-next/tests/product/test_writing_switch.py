"""T2-6：写前直接改、写后先确认、旧版本与 route_plan 留痕。"""

from __future__ import annotations

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing import _brief
from langbot.pkg.product.writing_prep import ProductWritingPrepError, ProductWritingPrepService

ROLES = {
    'gongwen': 'writing',
    'lunwen': 'writing',
    'ehs-expert': 'domain',
    'writing-task': 'task',
    'revise-task': 'task',
}
NAMES = {
    'gongwen': '公文写作',
    'lunwen': '论文与研究报告',
    'ehs-expert': '安全环保专家',
    'writing-task': '写作',
    'revise-task': '修改',
}


def _plan_for(ids: list[str]) -> dict:
    skills = []
    for skill_id in ids:
        skills.append(
            {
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
        )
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

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            return json.dumps(
                {'title': '论文新方案', 'sections': [{'title': '摘要'}]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    service._call_agent = fake_agent  # type: ignore[method-assign]
    return service, webchat


def _state(*, ids: list[str], body: str = '', written: bool = True, status: str = 'completed'):
    plan = _plan_for(ids)
    if written:
        plan['frozen'] = True
        plan['frozen_at'] = '2026-12-24 20:30:00'
    return {
        'prep_id': 'prep-switch',
        'status': status,
        'created_at': '2026-12-24 20:00:00',
        'original_text': '写一份通知',
        'model_uuid': '',
        'skill': ids[0] if ids else '',
        'profile_id': 'notice',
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
        'evidence': {'items': [], 'gaps': []},
        'route_plan': plan,
        'skills': list(ids),
        'route_version': plan['route_version'],
        'body_written': written,
        'version_no': 1,
        'versions': [],
        'switch_pending': None,
        'last_body': body,
        'case_id': 'case-old' if written else '',
        'outputs': [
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
        else [],
    }


def _conversation(webchat, *, state, pipeline=None):
    meta = {'writing_prep': state}
    if pipeline is not None:
        meta['writing_pipeline'] = pipeline
    row = {
        'uuid': 'conv-switch',
        'workspace_uuid': 'ws-1',
        'meta': meta,
        'material_sid': '',
    }
    webchat.conversations.rows['conv-switch'] = row
    webchat.conversations.messages.setdefault('conv-switch', [])
    return row


def test_prewrite_switch_applies_directly_and_does_not_add_version():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    conv = _conversation(webchat, state=state)

    switched = asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    assert switched['status'] == 'awaiting_confirm'
    assert switched['skills'] == ['lunwen', 'writing-task']
    assert switched['requested_skills'] == ['lunwen', 'writing-task']
    assert switched['route_plan']['skills'][0]['id'] == 'lunwen'
    assert switched['versions'] == []
    assert switched['version_no'] == 1
    assert switched['switch_pending'] is None
    assert route.calls[-1]['explicit'] == ['lunwen', 'writing-task']
    assert route.calls[-1]['allow_auto'] is False


def test_postwrite_switch_requires_confirmation_and_survives_refresh():
    route = _FakeRoute()
    service, webchat = _service(route)
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文。')
    assert old['route_plan']['frozen'] is True
    conv = _conversation(webchat, state=old)

    state = asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    assert state['status'] == 'completed'
    assert state['skills'] == ['gongwen', 'writing-task']
    assert state['requested_skills'] == ['gongwen', 'writing-task']
    assert state['route_plan']['skills'][0]['id'] == 'gongwen'
    assert state['versions'] == []
    assert state['version_no'] == 1
    pending = state['switch_pending']
    assert pending['requested_skills'] == ['lunwen', 'writing-task']
    assert pending['route_plan']['skills'][0]['id'] == 'lunwen'
    assert route.calls[-1]['explicit'] == ['lunwen', 'writing-task']

    # 刷新/新服务实例只从落库状态恢复待确认切换，不改当前路线。
    reloaded = ProductWritingPrepService(SimpleNamespace(), webchat)
    view = reloaded.view(reloaded.get_state(conv))
    assert view['switch']['status'] == 'pending'
    assert view['switch']['from_version'] == 1
    assert view['switch']['to_skill_names'] == ['论文与研究报告', '写作']
    assert view['body_written'] is True
    assert view['skills'] == ['gongwen', 'writing-task']

    # 用户又选回原选择：悬起的切换被撤销，不再问。
    reverted = asyncio.run(service.request_switch(conv, ['gongwen', 'writing-task']))
    assert reverted['switch_pending'] is None
    assert reverted['route_plan']['skills'][0]['id'] == 'gongwen'


def test_rewrite_archives_old_version_and_route_then_returns_to_confirm():
    route = _FakeRoute()
    service, webchat = _service(route)
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文第一段。')
    conv = _conversation(
        webchat,
        state=old,
        pipeline={
            'case_id': 'case-old',
            'outputs': old['outputs'],
        },
    )
    pending_state = asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))
    old_route = copy.deepcopy(pending_state['route_plan'])

    next_state = asyncio.run(service.decide_switch(conv, 'rewrite'))

    assert next_state['status'] == 'awaiting_confirm'
    assert next_state['ready'] is True
    assert next_state['body_written'] is False
    assert next_state['switch_pending'] is None
    assert next_state['base_draft'] == ''
    assert next_state['skills'] == ['lunwen', 'writing-task']
    assert next_state['requested_skills'] == ['lunwen', 'writing-task']
    assert next_state['route_plan']['skills'][0]['id'] == 'lunwen'
    assert next_state['version_no'] == 2
    assert next_state['prep_id'] != old['prep_id']
    assert next_state['case_id'] == ''
    assert next_state['outputs'] == []
    assert len(next_state['versions']) == 1
    archived = next_state['versions'][0]
    assert archived['version'] == 1
    assert archived['archived_reason'] == 'switch_rewrite'
    assert archived['status'] == 'completed'
    assert archived['body'] == '旧版正文第一段。'
    assert archived['case_id'] == 'case-old'
    assert archived['outputs'][0]['artifact_id'] == 'art-old'
    assert archived['route_plan'] == old_route
    assert archived['route_plan']['skills'][0]['id'] == 'gongwen'
    assert archived['skills'] == ['gongwen', 'writing-task']

    view = service.view(next_state)
    assert view['body_written'] is False
    assert view['version_no'] == 2
    assert view['versions'][0]['route_plan']['skills'][0]['id'] == 'gongwen'
    assert view['versions'][0]['body_excerpt'] == '旧版正文第一段。'
    assert view['versions'][0]['outputs'][0]['artifact_id'] == 'art-old'

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert confirmed['route_plan']['frozen'] is True
    assert confirmed['versions'][0]['body'] == '旧版正文第一段。'


def test_keep_archives_old_version_and_keeps_written_body_as_base_draft():
    route = _FakeRoute()
    service, webchat = _service(route)
    old = _state(ids=['gongwen', 'writing-task'], body='已经写好的正文。')
    conv = _conversation(webchat, state=old)
    asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    next_state = asyncio.run(service.decide_switch(conv, 'keep'))

    assert next_state['status'] == 'awaiting_confirm'
    assert next_state['body_written'] is False
    assert next_state['base_draft'] == '已经写好的正文。'
    assert next_state['base_draft_version'] == 1
    assert next_state['skills'] == ['lunwen', 'writing-task']
    assert next_state['route_plan']['skills'][0]['id'] == 'lunwen'
    assert next_state['version_no'] == 2
    assert next_state['versions'][0]['body'] == '已经写好的正文。'
    assert next_state['versions'][0]['archived_reason'] == 'switch_keep'


def test_cancel_switch_restores_original_selection():
    route = _FakeRoute()
    service, webchat = _service(route)
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文。')
    conv = _conversation(webchat, state=old)
    asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    state = asyncio.run(service.decide_switch(conv, 'cancel'))

    assert state['switch_pending'] is None
    assert state['status'] == 'completed'
    assert state['body_written'] is True
    assert state['skills'] == ['gongwen', 'writing-task']
    assert state['requested_skills'] == ['gongwen', 'writing-task']
    assert state['route_plan']['skills'][0]['id'] == 'gongwen'
    assert state['versions'] == []
    assert state['version_no'] == 1


def test_guard_blocks_silent_postwrite_switch_and_pending_bypass():
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文。')
    code, message = ProductWritingPrepService.switch_guard(old, ['lunwen', 'writing-task'])
    assert code == 'switch_required'
    assert '换技能' in message
    assert ProductWritingPrepService.switch_guard(old, ['gongwen', 'writing-task']) == ('', '')
    assert ProductWritingPrepService.switch_guard(
        old, ['writing-task', 'gongwen']
    ) == ('', '')
    assert ProductWritingPrepService.switch_guard(
        old, ['gongwen', 'writing-task', 'ehs-expert']
    )[0] == 'switch_required'
    assert ProductWritingPrepService.switch_guard(old, [])[0] == 'switch_required'

    pending = copy.deepcopy(old)
    pending['switch_pending'] = {'id': 'x', 'route_plan': _plan_for(['lunwen', 'writing-task'])}
    code, message = ProductWritingPrepService.switch_guard(
        pending, ['gongwen', 'writing-task']
    )
    assert code == 'switch_pending'
    assert '还未确认' in message

    future = _state(ids=['gongwen', 'writing-task'], written=False, status='awaiting_confirm')
    assert ProductWritingPrepService.switch_guard(future, []) == ('', '')


def test_keep_base_draft_enters_writer_brief():
    out = _brief(
        {'task_text': '写一份通知'},
        {'id': 'notice', 'name': '通知', 'sections': ['事项']},
        [],
        prep={
            'brief': {'task': '写一份通知'},
            'plan': {'title': '通知', 'sections': []},
            'evidence': {'items': [], 'gaps': []},
            'base_draft': '已经写好的第一段。',
        },
    )
    assert '【用户选择保留的已写内容（继续修改，不从头重写）】' in out
    assert '已经写好的第一段。' in out
    assert '不要从零重写' in out


def test_finish_records_written_body_and_uses_pipeline_for_version_data():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _state(ids=['gongwen', 'writing-task'], written=False, status='writing')
    state['confirmed_at'] = '2026-12-24 21:00:00'
    state['last_body'] = ''
    state['case_id'] = ''
    state['outputs'] = []
    _conversation(webchat, state=state)

    finished = asyncio.run(
        service.finish(
            'conv-switch',
            status='completed',
            body='新版正文。',
            pipeline={
                'case_id': 'case-new',
                'outputs': [{'name': '新版.docx', 'artifact_id': 'art-new'}],
            },
        )
    )

    assert finished['body_written'] is True
    assert finished['last_body'] == '新版正文。'
    assert finished['case_id'] == 'case-new'
    assert finished['outputs'][0]['artifact_id'] == 'art-new'
    view = service.view(finished)
    assert view['body_written'] is True
    assert view['version_no'] == 1
    assert view['switch'] is None


class _CaseStore:
    def __init__(self, cases):
        self.cases = cases

    def get(self, case_id):
        return self.cases[case_id]


def test_failed_task_keeps_previous_body_instead_of_delivery_summary():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _state(ids=['gongwen', 'review-task'], body='真正的旧稿正文。', status='writing')
    state['confirmed_at'] = '2026-12-24 21:00:00'
    state['task_type'] = 'review'
    state['case_id'] = ''
    state['outputs'] = []
    _conversation(webchat, state=state)

    finished = asyncio.run(
        service.finish(
            'conv-switch',
            status='failed',
            body='本轮没有通过，附未通过说明。',
            pipeline={},
        )
    )

    assert finished['last_body'] == '真正的旧稿正文。'
    assert finished['body_written'] is True


def test_version_body_uses_writing_case_draft_not_delivery_summary():
    route = _FakeRoute()
    service, webchat = _service(route)
    webchat.writing = SimpleNamespace(
        cases=_CaseStore({'case-old': {'draft': {'text': '真正的旧稿正文，不是交付摘要。'}}})
    )
    old = _state(ids=['gongwen', 'writing-task'], body='')
    conv = _conversation(
        webchat,
        state=old,
        pipeline={'case_id': 'case-old', 'outputs': old['outputs']},
    )
    webchat.conversations.messages['conv-switch'] = [
        {'role': 'assistant', 'content': '已通过终审并完成交付，附定稿。'}
    ]
    asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    next_state = asyncio.run(service.decide_switch(conv, 'keep'))

    assert next_state['base_draft'] == '真正的旧稿正文，不是交付摘要。'
    assert next_state['versions'][0]['body'] == '真正的旧稿正文，不是交付摘要。'
    assert '已通过终审' not in next_state['versions'][0]['body']


def test_decide_switch_resets_pipeline_outputs_and_current_case():
    route = _FakeRoute()
    service, webchat = _service(route)
    old = _state(ids=['gongwen', 'writing-task'], body='旧版正文。')
    pipeline = {
        'status': 'completed',
        'case_id': 'case-old',
        'outputs': old['outputs'],
        'run_id': 'run-old',
    }
    conv = _conversation(webchat, state=old, pipeline=pipeline)
    asyncio.run(service.request_switch(conv, ['lunwen', 'writing-task']))

    next_state = asyncio.run(service.decide_switch(conv, 'rewrite'))
    saved_pipeline = conv['meta']['writing_pipeline']

    assert saved_pipeline['status'] == 'awaiting_confirm'
    assert saved_pipeline['outputs'] == []
    assert saved_pipeline['case_id'] == ''
    assert saved_pipeline['task'] == next_state['task_type']
    roles = {item['role']: item['state'] for item in saved_pipeline['roles']}
    for role in ('draft', 'initial', 'detailed', 'revise', 'final'):
        assert roles[role] == 'pending'
    # 旧输出只保留在版本归档里，当前 state/pipeline 都不再指向旧 case。
    assert next_state['case_id'] == ''
    assert next_state['outputs'] == []
    assert next_state['versions'][0]['outputs'][0]['artifact_id'] == 'art-old'


def _review_plan() -> dict:
    plan = _plan_for(['gongwen', 'revise-task'])
    plan['skills'][1].update({
        'id': 'review-task',
        'role': 'task',
        'task': 'review',
        'roles': ['A1', 'A5', 'A6', 'A8'],
    })
    return plan


def _pending_review_state() -> dict:
    state = _state(ids=['gongwen', 'writing-task'], body='写后真正的旧稿正文。')
    state['original_text'] = '写一份关于冬季培训的通知'
    state['switch_pending'] = {
        'id': 'switch-review',
        'asked_at': '2026-12-25 10:00:00',
        'from_version': 1,
        'requested_skills': ['gongwen', 'review-task'],
        'route_plan': _review_plan(),
    }
    return state


def test_rewrite_to_review_refuses_request_sentence_as_new_draft():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _pending_review_state()
    conv = _conversation(webchat, state=state)

    with pytest.raises(ProductWritingPrepError, match='原稿'):
        asyncio.run(service.decide_switch(conv, 'rewrite'))

    saved = conv['meta']['writing_prep']
    assert saved['status'] == 'completed'
    assert saved['case_id'] == 'case-old'
    assert saved['switch_pending']['requested_skills'] == ['gongwen', 'review-task']


def test_keep_to_review_carries_real_old_body_not_first_request():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _pending_review_state()
    conv = _conversation(webchat, state=state)

    next_state = asyncio.run(service.decide_switch(conv, 'keep'))

    assert next_state['task_type'] == 'review'
    assert next_state['base_draft'] == '写后真正的旧稿正文。'
    assert next_state['base_draft'] != state['original_text']
    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['task_type'] == 'review'
    assert confirmed['base_draft'] == '写后真正的旧稿正文。'
    assert '写一份关于冬季培训的通知' not in confirmed['base_draft']


def test_legacy_rewrite_review_state_cannot_fall_back_to_request_sentence():
    route = _FakeRoute()
    service, webchat = _service(route)
    state = _state(ids=['gongwen', 'writing-task'], body='旧稿正文。')
    state.update({
        'status': 'awaiting_confirm',
        'ready': True,
        'body_written': False,
        'switch_action': 'rewrite',
        'base_draft': '',
        'original_text': '写一份关于冬季培训的通知',
        'route_plan': _review_plan(),
        'skills': ['gongwen', 'review-task'],
        'requested_skills': ['gongwen', 'review-task'],
        'task_type': 'review',
    })
    conv = _conversation(webchat, state=state)

    with pytest.raises(ProductWritingPrepError, match='原稿'):
        asyncio.run(service.confirm(conv))
    assert conv['meta']['writing_prep']['status'] == 'awaiting_confirm'
