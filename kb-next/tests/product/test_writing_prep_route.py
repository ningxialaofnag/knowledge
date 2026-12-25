"""T2-4：确认卡、route_plan 持久化/恢复与确认前调整。"""

from __future__ import annotations

import asyncio
import copy
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepError,
    ProductWritingPrepService,
)
from langbot.pkg.product.writing_route import ProductWritingRouteService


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


class _StaticSkills:
    def __init__(self, catalog):
        self.catalog_data = catalog

    async def catalog(self, *, force=False):
        return copy.deepcopy(self.catalog_data)


def _skill(
    skill_id: str,
    kind: str,
    *,
    name: str = '',
    triggers: list[str] | None = None,
    task: str = '',
    domain: str = '',
    enabled: bool = True,
    revision: str = 'r1',
    **extra,
):
    return {
        'id': skill_id,
        'kind': kind,
        'name': name or skill_id,
        'description': f'{name or skill_id} 说明',
        'triggers': list(triggers or []),
        'task': task,
        'domain': domain,
        'enabled': enabled,
        'revision': revision,
        'aliases': [],
        'legacy_id': '',
        'requires_tools': [],
        **extra,
    }


def _catalog():
    return {
        'gongwen': _skill(
            'gongwen', 'writing', name='公文写作', triggers=['通知', '公文'], task='write,revise,review,polish'
        ),
        'lunwen': _skill('lunwen', 'writing', name='论文与研究报告', triggers=['论文'], task='write'),
        'shige': _skill('shige', 'writing', name='诗歌', triggers=['诗'], task='write', enabled=False),
        'ehs-expert': _skill(
            'ehs-expert', 'domain', name='安全环保专家', triggers=['安全环保'], domain='安全,环保'
        ),
        'writing-task': _skill('writing-task', 'task', name='写作', triggers=['写一篇'], task='write'),
        'revise-task': _skill('revise-task', 'task', name='修改', triggers=['修改'], task='revise'),
    }


def _route_plan():
    return {
        'route_version': 'route-v2',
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
            {
                'id': 'writing-task',
                'role': 'task',
                'name': '写作',
                'revision': 'r1',
                'digest': 'd3',
                'enabled': True,
                'reason': '新写一篇',
                'confidence': 0.9,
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
        'catalog_size': 3,
        'model': {
            'uuid': '',
            'name': '',
            'elapsed_ms': 0,
            'attempts': 0,
            'status': 'not_called',
            'reason': '规则快路径命中',
            'failures': [],
        },
        'fallback_reason': '',
        'route_ms': 1,
    }


class _FakeRoute:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.validated: list[list[str]] = []
        self.problems: list[str] = []
        self.plan = _route_plan()

    async def route(self, need_brief, **kwargs):
        self.calls.append({'need_brief': copy.deepcopy(need_brief), **kwargs})
        return copy.deepcopy(self.plan)

    async def options(self):
        return []

    async def validate_explicit(self, skills):
        self.validated.append(list(skills))
        return list(self.problems)


class _BrokenRoute:
    async def route(self, need_brief, **kwargs):
        raise RuntimeError('catalog unavailable')

    async def options(self):
        raise RuntimeError('catalog unavailable')


def _conversation(webchat, *, state=None):
    row = {
        'uuid': 'conv-route',
        'workspace_uuid': 'ws-1',
        'meta': {'writing_prep': state} if state is not None else {},
        'material_sid': '',
    }
    webchat.conversations.rows['conv-route'] = row
    return row


def _service(route=None):
    webchat = _Webchat(route)
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]

    async def material_block(conversation, materials):
        return ''

    service._material_block = material_block  # type: ignore[method-assign]
    return service, webchat


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


def _collect(service, conversation, text, **kwargs):
    async def run():
        return [item async for item in service.run_message(conversation, text, **kwargs)]

    return asyncio.run(run())


def _install_agent(monkeypatch, service, roles: list[str], *, error: bool = False):
    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        roles.append(role)
        if role == 'interview':
            return _interview_output(
                '',
                {
                    'ready': True,
                    'frontier': [],
                    'task_type': 'write',
                    'need_brief': {
                        'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.92},
                        'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
                        'task': {'id': 'write', 'name': '写作'},
                        'audience': '各下属单位',
                        'format': 'docx',
                    },
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'doc_type': '通知',
                        'audience': '各下属单位',
                    },
                },
            )
        if role == 'plan':
            return json.dumps(
                {
                    'title': '关于开展冬季安全生产培训的通知',
                    'sections': [{'title': '通知缘由', 'goal': '说明目的'}],
                },
                ensure_ascii=False,
            )
        if role == 'evidence':
            if error:
                raise RuntimeError('evidence failed')
            return json.dumps(
                {
                    'items': [
                        {
                            'claim': '培训时间',
                            'quote': '12月22日上午9:00',
                            'source': '用户材料',
                            'locator': '培训安排',
                        }
                    ],
                    'gaps': [],
                },
                ensure_ascii=False,
            )
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)


def _manual_state():
    return {
        'prep_id': 'prep-route',
        'status': 'awaiting_confirm',
        'original_text': '写一份安全环保通知',
        'model_uuid': '',
        'skill': '',
        'need_brief': {
            'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.92},
            'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
            'task': {'id': 'write', 'name': '写作'},
        },
        'brief': {'task': '写一份安全环保通知', 'doc_type': '通知'},
        'plan': {'title': '通知', 'sections': [{'title': '事项'}]},
        'evidence': {'items': [], 'gaps': []},
        'route_plan': _route_plan(),
        'skills': ['gongwen', 'ehs-expert', 'writing-task'],
        'route_version': 'route-v2',
        'answer_rounds': 1,
        'min_rounds': 1,
        'max_rounds': 3,
    }


def test_a1_routes_once_and_route_plan_survives_refresh_and_confirm(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知')
    events = _collect(service, conv, '是，按推荐')
    assert roles == ['interview', 'interview', 'plan', 'evidence']
    assert [event['type'] for event in events].count('route_plan') == 1
    assert fake_route.calls[0]['allow_auto'] is True
    assert fake_route.calls[0]['need_brief']['genre']['id'] == 'gongwen'
    assert fake_route.calls[0]['explicit'] is None

    state = conv['meta']['writing_prep']
    assert state['status'] == 'awaiting_confirm'
    assert state['skills'] == ['gongwen', 'ehs-expert', 'writing-task']
    assert state['route_version'] == 'route-v2'
    assert state['route_plan']['skills'][0]['reason'] == '用户要写正式通知'
    assert state['route_plan']['skills'][0]['confidence'] == 0.92
    view = events[-1]['prep']
    assert view['route_plan']['skills'][2]['id'] == 'writing-task'
    assert view['route_plan']['tools_needed'] == ['kb_search']
    assert state['requested_skills'] == []
    assert view['requested_skills'] == []

    # 刷新/新实例只从落库状态读，不重新调用路由。
    reloaded = ProductWritingPrepService(SimpleNamespace(), webchat)
    restored = reloaded.view(reloaded.get_state(conv))
    assert restored['route_plan'] == state['route_plan']
    assert restored['skills'] == state['skills']
    assert restored['requested_skills'] == []

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert confirmed['route_plan']['frozen'] is True
    assert confirmed['route_plan']['frozen_at']
    assert len(fake_route.calls) == 1
    with pytest.raises(ProductWritingPrepError):
        asyncio.run(service.adjust_route(conv, ['gongwen', 'writing-task']))


def test_manual_adjust_can_add_remove_replace_and_rejects_bad_choices(monkeypatch):
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('确认前调整不得重新调用模型')

    route = ProductWritingRouteService(
        skills=_StaticSkills(_catalog()), call_model=no_model, timeout=0.2
    )
    service, webchat = _service(route)
    conv = _conversation(webchat, state=_manual_state())

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            return json.dumps(
                {'title': '论文新方案', 'sections': [{'title': '摘要'}]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        raise AssertionError(role)

    # 技能路由仍不调模型；换包后的方案/证据重算由 A2/A3 角色负责。
    monkeypatch.setattr(service, '_call_agent', fake_agent)
    removed = asyncio.run(service.adjust_route(conv, ['gongwen', 'writing-task']))
    assert [item['id'] for item in removed['route_plan']['skills']] == ['gongwen', 'writing-task']
    assert removed['route_plan']['source'] == 'user'
    assert removed['route_plan']['path'] == 'manual'
    assert removed['route_plan']['model']['status'] == 'not_called'
    assert removed['route_plan']['edited_by_user'] is True
    assert removed['skills'] == ['gongwen', 'writing-task']
    assert removed['requested_skills'] == ['gongwen', 'writing-task']
    assert removed['skill'] == 'gongwen'

    added = asyncio.run(service.adjust_route(conv, ['gongwen', 'ehs-expert', 'writing-task']))
    assert [item['id'] for item in added['route_plan']['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]

    replaced = asyncio.run(service.adjust_route(conv, ['lunwen', 'writing-task']))
    assert [item['id'] for item in replaced['route_plan']['skills']] == ['lunwen', 'writing-task']
    assert replaced['requested_skills'] == ['lunwen', 'writing-task']
    assert replaced['skill'] == 'lunwen'

    before = copy.deepcopy(conv['meta']['writing_prep'])
    for bad in (
        ['gongwen', 'no-such-skill', 'writing-task'],
        ['shige', 'writing-task'],
        ['gongwen', 'lunwen', 'writing-task'],
    ):
        with pytest.raises(ProductWritingPrepError):
            asyncio.run(service.adjust_route(conv, bad))
        assert conv['meta']['writing_prep']['route_plan'] == before['route_plan']
        assert conv['meta']['writing_prep']['skills'] == before['skills']

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['route_plan']['frozen'] is True
    with pytest.raises(ProductWritingPrepError):
        asyncio.run(service.adjust_route(conv, ['gongwen', 'writing-task']))


def test_route_failure_keeps_old_flow_and_explains_fallback(monkeypatch):
    service, webchat = _service(_BrokenRoute())
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知')
    events = _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']
    assert state['status'] == 'awaiting_confirm'
    assert state['route_plan']['path'] == 'error'
    assert state['route_plan']['skills'] == []
    assert state['route_plan']['fallback']['used'] is True
    assert '默认写作档案' in state['route_plan']['fallback']['reason']
    assert state['route_plan']['error'] == 'catalog unavailable'
    assert any(event['type'] == 'route_plan' for event in events)
    assert roles == ['interview', 'interview', 'plan', 'evidence']


def test_old_prep_state_without_route_plan_keeps_old_view(monkeypatch):
    service, webchat = _service(_FakeRoute())
    state = _manual_state()
    state.pop('route_plan')
    state.pop('skills')
    state.pop('route_version')
    conv = _conversation(webchat, state=state)
    view = service.view(state)
    assert view['route_plan'] is None
    assert view['skills'] == []
    assert view['route_version'] == ''
    # 旧会话仍可确认，不自动补路由，也不因新字段缺失失败。
    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert 'route_plan' not in confirmed


def test_p2_real_route_result_flows_through_prep_confirm_and_freezes(monkeypatch):
    """T2-7 整合：真实路由服务 → A1 后落库 → 刷新视图 → 确认冻结，全程不调模型。"""

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('integration sample must stay on the rule path')

    route = ProductWritingRouteService(
        skills=_StaticSkills(_catalog()), call_model=no_model, timeout=0.2
    )
    service, webchat = _service(route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知')
    events = _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']
    plan = state['route_plan']
    assert events[-1]['prep']['route_plan'] == plan
    assert state['status'] == 'awaiting_confirm'
    assert [item['id'] for item in plan['skills']] == ['gongwen', 'ehs-expert', 'writing-task']
    assert plan['source'] == 'rule'
    assert plan['path'] == 'fast_rule'
    assert plan['model']['status'] == 'not_called'
    assert plan['model']['attempts'] == 0
    assert plan['catalog_size'] == 6
    assert state['skills'] == ['gongwen', 'ehs-expert', 'writing-task']
    assert state['route_version'] == 'route-v2'
    assert all(item['reason'] for item in plan['skills'])
    assert all(0 < float(item['confidence']) <= 1.0 for item in plan['skills'])

    # 只从落库状态恢复，不再跑一次路由。
    reloaded = ProductWritingPrepService(SimpleNamespace(), webchat)
    restored = reloaded.view(reloaded.get_state(conv))
    assert restored['route_plan'] == plan
    assert restored['skills'] == state['skills']

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    assert confirmed['route_plan']['frozen'] is True
    assert confirmed['route_plan']['frozen_at']
    assert [item['id'] for item in confirmed['route_plan']['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]


def test_manual_skills_priority_persist_and_legacy_skill(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(
        service,
        conv,
        '写一份冬季安全生产培训通知',
        skill='lunwen',
        skills=['gongwen', 'writing-task', 'gongwen'],
    )
    events = _collect(
        service,
        conv,
        '是，按推荐',
        skill='lunwen',
        skills=['gongwen', 'writing-task'],
    )
    state = conv['meta']['writing_prep']
    assert fake_route.validated[-1] == ['gongwen', 'writing-task']
    assert fake_route.calls[0]['explicit'] == ['gongwen', 'writing-task']
    assert state['requested_skills'] == ['gongwen', 'writing-task']
    assert state['skill'] == 'gongwen'
    assert events[-1]['prep']['requested_skills'] == ['gongwen', 'writing-task']

    # 旧 skill 仍走兼容路径：不跑新校验，映射成单个手选。
    legacy_plan = _route_plan()
    legacy_plan['skills'][0] = {
        **legacy_plan['skills'][0],
        'id': 'ppt',
        'name': '汇报材料（PPT）',
        'source': 'user',
    }
    legacy_route = _FakeRoute()
    legacy_route.plan = legacy_plan
    legacy_service, legacy_webchat = _service(legacy_route)
    legacy_conv = _conversation(legacy_webchat)
    legacy_roles: list[str] = []
    _install_agent(monkeypatch, legacy_service, legacy_roles)
    _collect(legacy_service, legacy_conv, '做一份汇报', skill='ppt')
    _collect(legacy_service, legacy_conv, '是，按推荐', skill='ppt')
    legacy_state = legacy_conv['meta']['writing_prep']
    assert legacy_route.validated == []
    assert legacy_route.calls[0]['explicit'] == ['ppt']
    assert legacy_state['requested_skills'] == ['ppt']
    assert legacy_state['skill'] == 'ppt'


def test_invalid_manual_skills_give_clear_error_without_mutating_state():
    fake_route = _FakeRoute()
    fake_route.problems = ['用户指定的「no-such-skill」不在当次可用于路由的绑定目录中']
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)

    with pytest.raises(ProductWritingPrepError, match='no-such-skill'):
        _collect(service, conv, '写一份通知', skills=['no-such-skill'])
    assert conv['meta'] == {}
    assert fake_route.calls == []

    state = _manual_state()
    state['requested_skills'] = ['gongwen', 'writing-task']
    conv2 = _conversation(webchat, state=state)
    before = copy.deepcopy(conv2['meta'])
    with pytest.raises(ProductWritingPrepError, match='no-such-skill'):
        _collect(service, conv2, '改一下需求', skills=['no-such-skill'])
    assert conv2['meta'] == before
    assert fake_route.calls == []


def test_empty_skills_list_means_auto_and_clears_previous_manual(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    state = _manual_state()
    state['requested_skills'] = ['gongwen', 'writing-task']
    state['skill'] = 'gongwen'
    conv = _conversation(webchat, state=state)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '还是自动选吧', skills=[])
    state = conv['meta']['writing_prep']
    assert fake_route.validated == []
    assert fake_route.calls[0]['explicit'] is None
    assert state['requested_skills'] == []


def test_omitted_skills_keeps_previous_manual_selection(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    state = _manual_state()
    state['requested_skills'] = ['gongwen', 'writing-task']
    state['skill'] = 'gongwen'
    conv = _conversation(webchat, state=state)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '培训时间改为12月23日')

    state = conv['meta']['writing_prep']
    assert fake_route.calls[-1]['explicit'] == ['gongwen', 'writing-task']
    assert state['requested_skills'] == ['gongwen', 'writing-task']
    assert state['skill'] == 'gongwen'


def test_legacy_single_skill_still_means_one_manual_selection(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    state = _manual_state()
    state['requested_skills'] = ['gongwen', 'writing-task']
    state['skill'] = 'gongwen'
    conv = _conversation(webchat, state=state)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '改用论文包', skill='lunwen')

    state = conv['meta']['writing_prep']
    assert fake_route.calls[-1]['explicit'] == ['lunwen']
    assert state['requested_skills'] == ['lunwen']


def test_failed_turn_keeps_previous_route_and_manual_selection(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    state = _manual_state()
    state['requested_skills'] = ['gongwen', 'writing-task']
    state['skill'] = 'gongwen'
    conv = _conversation(webchat, state=state)
    before_plan = copy.deepcopy(state['route_plan'])

    async def fail_interview(role, **kwargs):
        raise RuntimeError('provider timeout')

    monkeypatch.setattr(service, '_call_agent', fail_interview)
    with pytest.raises(RuntimeError, match='provider timeout'):
        _collect(service, conv, '培训时间改为12月23日')

    saved = conv['meta']['writing_prep']
    assert saved['requested_skills'] == ['gongwen', 'writing-task']
    assert saved['skills'] == ['gongwen', 'ehs-expert', 'writing-task']
    assert saved['skill'] == 'gongwen'
    assert saved['route_plan'] == before_plan
    assert saved['route_version'] == 'route-v2'


# W-51 / S-565：首轮显式技能（论文）与文本关键词（通知）冲突时，档案须按路线家族对齐，
# 不能把旧公文通知档案带进确认卡（confirm 的 route/profile 同源校验会拒绝）。
def _lunwen_plan() -> dict:
    plan = _route_plan()
    plan['skills'][0].update(
        {
            'id': 'lunwen',
            'name': '论文与研究报告',
            'reason': '用户显式选择论文技能包',
            'source': 'user',
        }
    )
    return plan


def test_first_round_explicit_lunwen_skill_aligns_profile_before_confirm(monkeypatch):
    fake_route = _FakeRoute()
    fake_route.plan = _lunwen_plan()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知，按论文技能包来写', skill='lunwen')
    events = _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']

    assert roles == ['interview', 'interview', 'plan', 'evidence']
    assert state['status'] == 'awaiting_confirm'
    assert state['route_plan']['skills'][0]['id'] == 'lunwen'
    assert state['profile_id'] == 'default'
    assert state['profile']['id'] == 'default'
    assert state['need_brief']['genre']['id'] == 'lunwen'
    assert state['need_brief']['genre']['name'] == '论文'
    assert state['brief']['doc_type'] == '论文'
    assert events[-1]['prep']['need_brief']['genre']['id'] == 'lunwen'

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'


def test_first_round_explicit_gongwen_skill_keeps_matching_notice_profile(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知', skill='gongwen')
    _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']
    assert state['profile_id'] == 'notice'
    assert state['need_brief']['genre']['id'] == 'gongwen'
    assert state['brief']['doc_type'] == '通知'


def test_first_round_without_explicit_skill_keeps_text_selected_profile(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)

    _collect(service, conv, '写一份冬季安全生产培训通知')
    _collect(service, conv, '是，按推荐')
    state = conv['meta']['writing_prep']
    assert state['profile_id'] == 'notice'
    assert state['need_brief']['genre']['id'] == 'gongwen'
    assert state['brief']['doc_type'] == '通知'


def test_route_profile_alignment_keeps_polish_profile():
    service, _webchat = _service(_FakeRoute())
    state = {
        'profile_id': 'polish',
        'profile': {'id': 'polish', 'name': '润色'},
        'original_text': '润色这份通知',
        'need_brief': {'genre': {'id': '', 'name': '修改稿'}},
        'brief': {'doc_type': '修改稿'},
    }
    out = service._apply_route_profile(state, _lunwen_plan())
    assert out is state
    assert out['profile_id'] == 'polish'


def test_first_round_plan_materials_snapshot_persisted_not_exposed(monkeypatch):
    fake_route = _FakeRoute()
    service, webchat = _service(fake_route)
    conv = _conversation(webchat)
    roles: list[str] = []
    _install_agent(monkeypatch, service, roles)
    materials = [{'title': '会议纪要', 'source': '用户', 'text': '内部安排：周一下午三点开会'}]

    _collect(service, conv, '写一份冬季安全生产培训通知', materials=materials)
    _collect(service, conv, '是，按推荐', materials=materials)
    state = conv['meta']['writing_prep']

    assert state['status'] == 'awaiting_confirm'
    assert state['plan_materials'] == [
        {'title': '会议纪要', 'source': '用户', 'text': '内部安排：周一下午三点开会'}
    ]
    assert 'plan_materials' not in service.view(state)


def test_plan_material_snapshot_bounds_match_material_text():
    from langbot.pkg.product.writing_prep import (
        _material_text_from_list,
        _snapshot_plan_materials,
    )

    materials = [
        {'title': '长材料', 'source': '用户', 'text': 'x' * 2500},
        {'name': '第二份', 'content': '  正文二  '},
        'bad-row',
        {},
    ] + [{'title': f'额外{i}', 'text': 'y'} for i in range(20)]
    snapshot = _snapshot_plan_materials(materials)

    assert len(snapshot) == 12
    assert snapshot[0]['text'] == 'x' * 2000
    assert snapshot[1] == {'title': '第二份', 'source': '', 'text': '正文二'}
    assert snapshot[2] == {} and snapshot[3] == {}
    assert _material_text_from_list(snapshot) == _material_text_from_list(materials)
