"""T2-2：技能路由候选、规则快路径、受限模型选择与失败回退。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from langbot.pkg.product.writing_route import ProductWritingRouteService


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
        **extra,
    }


def _base_catalog():
    return {
        'gongwen': _skill(
            'gongwen', 'writing', name='公文写作', triggers=['通知', '公文'],
            task='write,revise,review,polish', revision='rg',
        ),
        'lunwen': _skill(
            'lunwen', 'writing', name='论文与研究报告', triggers=['论文', '研究报告'],
            task='write,revise,review,polish',
        ),
        'ehs-expert': _skill(
            'ehs-expert', 'domain', name='安全环保专家', triggers=['安全环保', '安全'],
            domain='安全,环保', task='write,revise,review',
        ),
        'writing-task': _skill('writing-task', 'task', name='写作', triggers=['写一篇'], task='write'),
        'revise-task': _skill('revise-task', 'task', name='修改', task='revise'),
        'review-task': _skill('review-task', 'task', name='审校', task='review'),
        'polish-task': _skill('polish-task', 'task', name='润色', task='polish'),
    }


def _ambiguous_catalog():
    return {
        'alpha': _skill('alpha', 'writing', name='智能写作甲', triggers=['智能']),
        'beta': _skill('beta', 'writing', name='智能写作乙', triggers=['智能']),
        'task-a': _skill('task-a', 'task', name='写作甲', task='write'),
        'task-b': _skill('task-b', 'task', name='写作乙', task='write'),
    }


def _run(service, need_brief, **kwargs):
    return asyncio.run(service.route(need_brief, **kwargs))


def _ids(result):
    return [item['id'] for item in result['skills']]


def test_rule_fast_path_selects_known_writing_and_task_without_model():
    async def no_model(**kwargs):  # pragma: no cover - 快路径不应调用
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份冬季安全生产培训通知',
        catalog=_base_catalog(),
    )
    assert _ids(result) == ['gongwen', 'writing-task']
    assert result['source'] == 'rule'
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'
    assert result['model']['attempts'] == 0
    assert result['model']['elapsed_ms'] == 0
    assert result['route_ms'] >= 0
    assert result['missing'] == []
    assert result['catalog_snapshot'].startswith('snap-')
    assert {item['id']: item['source'] for item in result['skills']} == {
        'gongwen': 'rule',
        'writing-task': 'rule',
    }


def test_non_primary_task_helpers_are_not_task_candidates():
    catalog = _base_catalog()
    catalog['grilling'] = _skill(
        'grilling', 'task', name='写作需求访谈', task='write', primary=False, triggers=['需求访谈']
    )

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份通知',
        catalog=catalog,
    )
    assert _ids(result) == ['gongwen', 'writing-task']
    assert 'grilling' not in _ids(result)
    assert result['source'] == 'rule'


def test_rule_fast_path_selects_requested_domain_without_model():
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份冬季安全生产培训通知',
        catalog=_base_catalog(),
    )
    assert _ids(result) == ['gongwen', 'ehs-expert', 'writing-task']
    assert result['source'] == 'rule'
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'


def test_model_success_selects_only_from_candidates_and_records_timing():
    calls: list[list[dict]] = []

    async def fake_model(*, messages, model_uuid):
        calls.append(messages)
        return json.dumps(
            {
                'skills': [
                    {'id': 'beta', 'role': 'writing', 'reason': '更贴近智能文体', 'confidence': 0.81},
                    {'id': 'task-b', 'role': 'task', 'reason': '按写作任务', 'confidence': 0.84},
                ],
                'missing': [],
            },
            ensure_ascii=False,
        )

    service = ProductWritingRouteService(call_model=fake_model, timeout=0.5)
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        model_uuid='test-model',
        catalog=_ambiguous_catalog(),
    )
    assert len(calls) == 1
    assert _ids(result) == ['beta', 'task-b']
    assert result['source'] == 'model'
    assert result['path'] == 'model'
    assert result['model']['status'] == 'ok'
    assert result['model']['attempts'] == 1
    assert result['model']['uuid'] == 'test-model'
    assert result['model']['elapsed_ms'] >= 0
    assert result['skills'][0]['reason'] == '更贴近智能文体'
    assert result['skills'][1]['confidence'] == 0.84
    assert all(item['id'] in _ambiguous_catalog() for item in result['skills'])
    prompt = json.dumps(calls[0], ensure_ascii=False)
    assert 'alpha' in prompt and 'beta' in prompt and '候选' in prompt


def test_model_timeout_retries_once_then_falls_back_to_rule():
    calls = 0

    async def slow_model(*, messages, model_uuid):
        nonlocal calls
        calls += 1
        await asyncio.sleep(1)
        return '{}'

    service = ProductWritingRouteService(call_model=slow_model, timeout=0.02)
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        model_uuid='slow-model',
        catalog=_ambiguous_catalog(),
    )
    assert calls == 2
    assert result['source'] == 'fallback'
    assert result['path'] == 'fallback'
    assert result['model']['status'] == 'timeout'
    assert result['model']['attempts'] == 2
    assert len(result['model']['failures']) == 2
    assert result['fallback_reason']
    assert _ids(result) == ['alpha', 'task-a']
    assert all(item['id'] in _ambiguous_catalog() for item in result['skills'])
    assert all(item['source'] == 'fallback' for item in result['skills'])


def test_bad_json_retries_once_then_falls_back_without_inventing_ids():
    calls = 0

    async def bad_json(*, messages, model_uuid):
        nonlocal calls
        calls += 1
        return '这是解释文字，不是 JSON'

    service = ProductWritingRouteService(call_model=bad_json, timeout=0.5)
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        catalog=_ambiguous_catalog(),
    )
    assert calls == 2
    assert result['model']['status'] == 'bad_json'
    assert result['model']['attempts'] == 2
    assert result['source'] == 'fallback'
    assert _ids(result) == ['alpha', 'task-a']
    assert all(item['id'] in _ambiguous_catalog() for item in result['skills'])


def test_unknown_id_is_rejected_then_second_attempt_can_succeed():
    calls = 0

    async def first_unknown(*, messages, model_uuid):
        nonlocal calls
        calls += 1
        if calls == 1:
            return json.dumps(
                {'skills': [{'id': 'invented', 'role': 'writing'}, {'id': 'task-b', 'role': 'task'}]}
            )
        return json.dumps(
            {
                'skills': [
                    {'id': 'beta', 'role': 'writing', 'reason': '第二次改选', 'confidence': 0.8},
                    {'id': 'task-b', 'role': 'task'},
                ]
            }
        )

    service = ProductWritingRouteService(call_model=first_unknown, timeout=0.5)
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        catalog=_ambiguous_catalog(),
    )
    assert calls == 2
    assert result['model']['status'] == 'ok'
    assert result['model']['attempts'] == 2
    assert result['model']['failures'][0]['status'] == 'unknown_id'
    assert _ids(result) == ['beta', 'task-b']
    assert result['source'] == 'model'


def test_unknown_id_twice_falls_back_and_never_emits_fabricated_id():
    calls = 0

    async def always_unknown(*, messages, model_uuid):
        nonlocal calls
        calls += 1
        return json.dumps(
            {'skills': [{'id': 'ghost', 'role': 'writing'}, {'id': 'task-a', 'role': 'task'}]}
        )

    service = ProductWritingRouteService(call_model=always_unknown, timeout=0.5)
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        catalog=_ambiguous_catalog(),
    )
    assert calls == 2
    assert result['source'] == 'fallback'
    assert result['model']['status'] == 'unknown_id'
    assert result['model']['attempts'] == 2
    assert _ids(result) == ['alpha', 'task-a']
    assert 'ghost' not in _ids(result)
    assert all(item['id'] in _ambiguous_catalog() for item in result['skills'])


def test_default_model_call_resolves_default_model_and_records_name(monkeypatch):
    from langbot.pkg.api.application import capabilities

    calls: list[dict] = []

    async def fake_llm_model(ap, context, model_uuid):
        assert model_uuid == 'default-model'
        return SimpleNamespace(model_entity=SimpleNamespace(uuid='default-model', name='默认写作模型'))

    async def fake_invoke(ap, context, model, messages, **kwargs):
        calls.append({'model': model, 'messages': messages, 'kwargs': kwargs})
        return SimpleNamespace(
            content=json.dumps(
                {
                    'skills': [
                        {'id': 'beta', 'role': 'writing'},
                        {'id': 'task-b', 'role': 'task'},
                    ]
                }
            )
        )

    class _ModelService:
        async def get_default_model(self, context):
            return 'default-model'

    monkeypatch.setattr(capabilities, 'llm_model', fake_llm_model)
    monkeypatch.setattr(capabilities, 'invoke_llm', fake_invoke)

    async def context_factory():
        return SimpleNamespace(workspace_uuid='ws-1')

    service = ProductWritingRouteService(
        SimpleNamespace(llm_model_service=_ModelService()),
        request_context=context_factory,
        timeout=0.5,
    )
    result = _run(
        service,
        {
            'genre': {'id': '', 'name': '智能'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份智能材料',
        catalog=_ambiguous_catalog(),
    )
    assert len(calls) == 1
    assert calls[0]['kwargs']['remove_think'] is True
    assert calls[0]['kwargs']['extra_args']['temperature'] == 0.0
    assert result['source'] == 'model'
    assert result['model']['uuid'] == 'default-model'
    assert result['model']['name'] == '默认写作模型'
    assert result['model']['status'] == 'ok'


def test_rule_and_kbx_cover_are_read_via_naming_then_catalog():
    class _Skills:
        def __init__(self):
            self.calls: list[bool] = []

        async def catalog(self, *, force=False):
            self.calls.append(force)
            return _base_catalog()

    class _Naming:
        def __init__(self):
            self.loads = 0

        async def load(self):
            self.loads += 1

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('fast path must not call model')

    skills = _Skills()
    naming = _Naming()
    service = ProductWritingRouteService(skills=skills, naming=naming, call_model=no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'lunwen', 'name': '论文'},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一篇论文',
    )
    assert naming.loads == 1
    assert skills.calls == [True]
    assert _ids(result) == ['lunwen', 'writing-task']
    assert result['path'] == 'fast_rule'


def test_manual_adjust_uses_only_explicit_and_never_calls_model():
    class _Skills:
        async def catalog(self, *, force=False):
            return _base_catalog()

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('确认前手动调整不得调用模型')

    service = ProductWritingRouteService(skills=_Skills(), call_model=no_model, timeout=0.2)
    need = {
        'genre': {'id': 'gongwen', 'name': '通知'},
        'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
        'task': {'id': 'write', 'name': '写作'},
    }
    result = _run(
        service,
        need,
        text='写一份通知',
        explicit=['lunwen', 'writing-task'],
        allow_auto=False,
    )
    assert _ids(result) == ['lunwen', 'writing-task']
    assert result['source'] == 'user'
    assert result['path'] == 'manual'
    assert result['model']['status'] == 'not_called'
    assert '未调用模型' in result['model']['reason']

    empty = _run(service, need, text='写一份通知', explicit=[], allow_auto=False)
    assert empty['skills'] == []
    assert empty['source'] == 'manual'
    assert empty['path'] == 'manual'
    assert empty['fallback']['used'] is True
    assert {row['role'] for row in empty['missing']} >= {'writing', 'task'}


def test_route_plan_records_required_tools_once_per_package():
    class _Skills:
        async def catalog(self, *, force=False):
            catalog = _base_catalog()
            catalog['gongwen']['requires_tools'] = ['kb_search', 'web_search']
            catalog['ehs-expert']['requires_tools'] = ['kb_search']
            return catalog

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('规则快路径不得调用模型')

    service = ProductWritingRouteService(skills=_Skills(), call_model=no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份安全环保通知',
    )
    assert result['tools_needed'] == ['kb_search', 'web_search']
    by_id = {row['id']: row for row in result['skills']}
    assert by_id['gongwen']['requires_tools'] == ['kb_search', 'web_search']
    assert by_id['ehs-expert']['requires_tools'] == ['kb_search']


def test_options_lists_candidates_without_calling_model():
    class _Skills:
        async def catalog(self, *, force=False):
            catalog = _base_catalog()
            catalog['gongwen']['enabled'] = False
            catalog['grilling'] = _skill('grilling', 'task', name='访谈', primary=False, task='write')
            return catalog

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('读取候选不得调用模型')

    service = ProductWritingRouteService(skills=_Skills(), call_model=no_model, timeout=0.2)
    rows = asyncio.run(service.options())
    by_id = {row['id']: row for row in rows}
    assert by_id['gongwen']['enabled'] is False
    assert by_id['gongwen']['role'] == 'writing'
    assert 'grilling' not in by_id
    assert {row['role'] for row in rows} == {'writing', 'domain', 'task'}
