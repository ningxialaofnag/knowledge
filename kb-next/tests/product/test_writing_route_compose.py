"""T2-3：组合上限、同源去重、冲突澄清、unbound 与生效集合。"""

from __future__ import annotations

import asyncio
import copy

from langbot.pkg.product.skill_metadata import normalize_skill_metadata
from langbot.pkg.product.skills import ProductSkillService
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
    aliases: list[str] | None = None,
    excludes: list[str] | None = None,
    compatible_with: list[str] | None = None,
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
        'aliases': list(aliases or []),
        'legacy_id': '',
        'excludes': list(excludes or []),
        'compatible_with': list(compatible_with or []),
        'source': 'builtin',
        'primary': True,
        **extra,
    }


def _catalog(**overrides):
    rows = {
        'gongwen': _skill(
            'gongwen',
            'writing',
            name='公文写作',
            triggers=['通知', '公文'],
            task='write,revise,review,polish',
            aliases=['公文'],
            revision='rg',
        ),
        'xiaoshuo': _skill(
            'xiaoshuo',
            'writing',
            name='小说与故事写作',
            triggers=['小说', '故事'],
            task='write,revise,review,polish',
        ),
        'ehs-expert': _skill(
            'ehs-expert',
            'domain',
            name='安全环保专家',
            triggers=['安全环保', '安全'],
            domain='安全,环保',
            task='write,revise,review',
        ),
        'writing-task': _skill('writing-task', 'task', name='写作', triggers=['写一份'], task='write'),
    }
    rows.update(overrides)
    return {key: value for key, value in rows.items() if value is not None}


def _run(service, need_brief, **kwargs):
    return asyncio.run(service.route(need_brief, **kwargs))


def _ids(result):
    return [item['id'] for item in result['skills']]


def _need(genre_id='gongwen', *, task_id='write', domains=None):
    return {
        'genre': {'id': genre_id, 'name': genre_id},
        'domains': list(domains or []),
        'task': {'id': task_id, 'name': task_id},
    }


def _no_model(**kwargs):  # pragma: no cover - T2-3 组合用例都走规则快路径
    raise AssertionError('composition tests must not call model')


class _StaticSkills:
    def __init__(self, catalog):
        self.catalog_data = catalog

    async def catalog(self, *, force=False):
        return copy.deepcopy(self.catalog_data)


def test_options_and_validate_explicit_report_disabled_missing_and_conflicts():
    catalog = _catalog(
        shige=_skill('shige', 'writing', name='诗歌写作', enabled=False, revision='rs'),
    )
    service = ProductWritingRouteService(
        skills=_StaticSkills(catalog), call_model=_no_model, timeout=0.2
    )
    options = asyncio.run(service.options())
    writing = next(row for row in options if row['id'] == 'gongwen')
    assert writing['role'] == 'writing'
    assert writing['summary'] == '公文写作 说明'
    assert writing['triggers'] == ['通知', '公文']
    assert writing['aliases'] == ['公文']
    assert next(row for row in options if row['id'] == 'shige')['enabled'] is False

    missing = asyncio.run(service.validate_explicit(['gongwen', 'ghost']))
    assert any('ghost' in row for row in missing)
    disabled = asyncio.run(service.validate_explicit(['shige']))
    assert any('已停用' in row for row in disabled)
    too_many = asyncio.run(service.validate_explicit(['gongwen', 'xiaoshuo']))
    assert any('最多只能选 1 个文体包' in row for row in too_many)
    assert asyncio.run(
        service.validate_explicit(['gongwen', 'ehs-expert', 'writing-task'])
    ) == []


def test_role_limit_conflict_does_not_hard_combine_two_writing_packages():
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=_catalog(),
        explicit=['gongwen', 'xiaoshuo'],
    )
    assert _ids(result) == ['writing-task']
    assert 'gongwen' not in _ids(result) and 'xiaoshuo' not in _ids(result)
    assert result['needs_clarification'] is True
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'role_limit')
    assert conflict['role'] == 'writing'
    assert conflict['ids'] == ['gongwen', 'xiaoshuo']
    assert conflict['unresolved'] is True
    assert conflict['source'] == 'user'
    assert len(conflict['options']) == 2
    assert conflict['question']
    assert result['fallback']['used'] is False


def test_explicit_wins_over_auto_and_is_marked_user():
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=_catalog(),
        explicit=['xiaoshuo'],
    )
    assert _ids(result) == ['xiaoshuo', 'writing-task']
    assert 'gongwen' not in _ids(result)
    assert result['source'] == 'user'
    selected = {item['id']: item for item in result['skills']}
    assert selected['xiaoshuo']['source'] == 'user'
    assert selected['xiaoshuo']['reason'] == '用户指定'
    assert selected['writing-task']['source'] == 'rule'


def test_three_role_effective_set_is_at_most_three():
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=_catalog(),
        explicit=['gongwen', 'ehs-expert', 'writing-task'],
    )
    assert _ids(result) == ['gongwen', 'ehs-expert', 'writing-task']
    assert len(result['skills']) == 3
    assert [item['role'] for item in result['skills']] == ['writing', 'domain', 'task']
    assert all(item['source'] == 'user' for item in result['skills'])
    assert result['source'] == 'user'


def test_same_package_by_id_and_alias_is_deduplicated_once():
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=_catalog(),
        explicit=['gongwen', '公文'],
    )
    assert _ids(result) == ['gongwen', 'writing-task']
    assert _ids(result).count('gongwen') == 1
    assert next(item for item in result['skills'] if item['id'] == 'gongwen')['source'] == 'user'
    assert result['conflicts'] == []
    assert result['needs_clarification'] is False


def test_same_alias_on_two_packages_is_not_used_as_dedupe_identity():
    catalog = _catalog(
        alpha=_skill('alpha', 'writing', name='智能写作甲', aliases=['智能']),
        beta=_skill('beta', 'writing', name='智能写作乙', aliases=['智能']),
    )
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need('alpha'),
        text='写一份材料',
        catalog=catalog,
        explicit=['alpha', 'beta'],
    )
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'role_limit')
    assert sorted(conflict['ids']) == ['alpha', 'beta']
    assert 'alpha' not in _ids(result) and 'beta' not in _ids(result)


def test_ambiguous_alias_is_reported_not_guessed():
    catalog = _catalog(
        alpha=_skill('alpha', 'writing', name='智能写作甲', aliases=['智能']),
        beta=_skill('beta', 'writing', name='智能写作乙', aliases=['智能']),
    )
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need('alpha'),
        text='写一份材料',
        catalog=catalog,
        explicit=['智能'],
    )
    assert result['needs_clarification'] is True
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'ambiguous_explicit')
    assert sorted(conflict['ids']) == ['alpha', 'beta']
    assert 'alpha' not in _ids(result) and 'beta' not in _ids(result)
    assert _ids(result) == ['writing-task']


def test_explicit_unknown_is_missing_and_blocks_that_claimed_role():
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=_catalog(),
        explicit=[{'id': 'ghost-writing', 'role': 'writing'}],
    )
    assert 'ghost-writing' not in _ids(result)
    assert _ids(result) == ['writing-task']
    missing = next(row for row in result['missing'] if row.get('id') == 'ghost-writing')
    assert missing['role'] == 'writing'
    assert missing['source'] == 'user'
    assert missing['kind'] == 'not_installed'
    assert result['needs_clarification'] is False
    assert result['fallback']['used'] is False


def test_disabled_user_package_is_unbound_with_enable_entry_and_not_replaced():
    catalog = _catalog(gongwen=_skill(
        'gongwen',
        'writing',
        name='公文写作',
        triggers=['通知', '公文'],
        task='write,revise,review,polish',
        enabled=False,
    ))
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need(),
        text='写一份通知',
        catalog=catalog,
        explicit=['gongwen'],
    )
    assert _ids(result) == ['writing-task']
    assert 'gongwen' not in _ids(result)
    assert 'xiaoshuo' not in _ids(result)
    row = result['unbound'][0]
    assert row['id'] == 'gongwen'
    assert row['role'] == 'writing'
    assert row['source'] == 'user'
    assert row['enable']['method'] == 'POST'
    assert row['enable']['url'] == '/api/product/settings/extensions/skills/gongwen/toggle'
    assert row['enable']['body'] == {'enabled': True}
    assert result['needs_clarification'] is False
    assert result['fallback']['used'] is False
    assert not any(item.get('role') == 'writing' for item in result['missing'])


def test_disabled_auto_pick_is_unbound_instead_of_silently_using_other_package():
    catalog = _catalog(gongwen=_skill(
        'gongwen',
        'writing',
        name='公文写作',
        triggers=['通知', '公文'],
        task='write,revise,review,polish',
        enabled=False,
    ))
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(service, _need(), text='写一份通知', catalog=catalog)
    assert _ids(result) == ['writing-task']
    assert 'gongwen' not in _ids(result)
    assert 'xiaoshuo' not in _ids(result)
    assert result['unbound'][0]['source'] == 'rule'
    assert result['fallback']['used'] is False


def test_resolved_excludes_conflict_lets_explicit_package_win_and_explains_drop():
    catalog = {
        'alpha': _skill(
            'alpha',
            'writing',
            name='写作甲',
            triggers=['甲'],
            task='write,revise,review,polish',
            excludes=['task-beta'],
        ),
        'task-beta': _skill('task-beta', 'task', name='任务乙', triggers=['任务乙'], task='write'),
    }
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need('alpha'),
        text='写任务乙',
        catalog=catalog,
        explicit=['task-beta'],
    )
    assert _ids(result) == ['task-beta']
    assert 'alpha' not in _ids(result)
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'excludes')
    assert conflict['unresolved'] is False
    assert conflict['kept'] == 'task-beta'
    assert conflict['dropped'] == 'alpha'
    assert conflict['dropped_role'] == 'writing'
    assert result['needs_clarification'] is False
    missing = next(row for row in result['missing'] if row['role'] == 'writing')
    assert missing['kind'] == 'conflict_dropped'
    assert result['fallback']['used'] is False


def test_excludes_between_two_user_packages_needs_clarification_and_combines_neither():
    catalog = {
        'alpha': _skill(
            'alpha',
            'writing',
            name='写作甲',
            triggers=['甲'],
            task='write,revise,review,polish',
            excludes=['domain-x'],
        ),
        'domain-x': _skill('domain-x', 'domain', name='领域甲', domain='甲', task='write'),
    }
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        _need('alpha'),
        text='写甲',
        catalog=catalog,
        explicit=['alpha', 'domain-x'],
    )
    assert 'alpha' not in _ids(result)
    assert 'domain-x' not in _ids(result)
    assert result['needs_clarification'] is True
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'excludes')
    assert conflict['unresolved'] is True
    assert conflict['source'] == 'user'
    assert conflict['kept'] == '' and conflict['dropped'] == ''
    assert result['fallback']['used'] is False


def test_excludes_survives_frontmatter_normalization_catalog_and_route():
    def record(meta):
        normalized = normalize_skill_metadata(
            {
                **meta,
                'description': f'{meta["name"]} 说明',
            },
            default_source='user',
        )
        return ProductSkillService._skill_record(
            {**normalized, 'instructions': f'# {meta["name"]}', 'revision': 'r1'},
            [], {}, [],
        )

    catalog = {
        'alpha': record({'name': 'alpha', 'kind': 'writing', 'task': 'write',
                         'excludes': 'domain-x'}),
        'domain-x': record({'name': 'domain-x', 'kind': 'domain', 'task': 'write'}),
    }
    assert catalog['alpha']['excludes'] == ['domain-x']
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service, _need(), text='写一份通知', catalog=catalog,
        explicit=['alpha', 'domain-x'],
    )
    assert _ids(result) == []
    assert result['needs_clarification'] is True
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'excludes')
    assert conflict['unresolved'] is True


def test_compatible_with_mismatch_is_not_hard_combined():
    catalog = {
        'alpha': _skill(
            'alpha',
            'writing',
            name='写作甲',
            triggers=['甲'],
            task='write,revise,review,polish',
            compatible_with=['task-ok'],
        ),
        'task-other': _skill('task-other', 'task', name='任务乙', task='write'),
    }
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(service, _need('alpha'), text='写', catalog=catalog)
    assert 'alpha' in _ids(result)
    assert 'task-other' not in _ids(result)
    conflict = next(row for row in result['conflicts'] if row['kind'] == 'compatible_with')
    assert conflict['unresolved'] is False
    assert conflict['kept'] == 'alpha'
    assert conflict['dropped'] == 'task-other'


def test_compatible_with_accepts_one_declared_side_for_domain_and_task():
    catalog = {
        'gongwen': _skill(
            'gongwen', 'writing', name='公文写作', triggers=['通知'], task='write,revise'
        ),
        'ehs-expert': _skill(
            'ehs-expert',
            'domain',
            name='安全环保专家',
            triggers=['安全环保'],
            domain='安全,环保',
            compatible_with=['gongwen'],
        ),
        'writing-task': _skill(
            'writing-task',
            'task',
            name='写作',
            triggers=['写一份'],
            task='write',
            compatible_with=['gongwen', 'ehs-expert'],
        ),
    }
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(
        service,
        {
            'genre': {'id': 'gongwen', 'name': '通知'},
            'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
            'task': {'id': 'write', 'name': '写作'},
        },
        text='写一份安全环保通知',
        catalog=catalog,
    )
    assert _ids(result) == ['gongwen', 'ehs-expert', 'writing-task']
    assert result['missing'] == []
    assert not any(row['kind'] == 'compatible_with' for row in result['conflicts'])


def test_no_writing_candidate_reports_missing_and_uses_generic_fallback():
    catalog = {'writing-task': _skill('writing-task', 'task', name='写作', task='write')}
    service = ProductWritingRouteService(call_model=_no_model, timeout=0.2)
    result = _run(service, _need(), text='写一份通知', catalog=catalog)
    assert _ids(result) == ['writing-task']
    missing = next(row for row in result['missing'] if row['role'] == 'writing')
    assert missing['kind'] == 'no_candidate'
    assert result['fallback']['used'] is True
    assert result['fallback']['role'] == 'writing'
    assert result['fallback']['kind'] == 'default_profile'
    assert result['fallback']['profile_id'] == 'default'
    assert result['unbound'] == []
    assert result['conflicts'] == []
