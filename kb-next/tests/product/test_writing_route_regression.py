"""T2-7：P2 路由回归样例（真实 22 条目录快照）。

样例覆盖阶段门要求的 8 类：安全环保通知、计算机论文、技术规范、先改后审、
显式单技能、低置信并列、无候选、模型超时。每个样例都检查结果来自目录、
不编造 id，并保留理由、置信度与回退信息。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from langbot.pkg.product.writing_route import ProductWritingRouteService

CATALOG_PATH = Path(__file__).resolve().parent / 'fixtures' / 'route_catalog_p2.json'


def _catalog() -> dict[str, dict]:
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


def _need(
    genre_id: str,
    genre_name: str = '',
    *,
    domains: list[dict] | None = None,
    task_id: str = 'write',
    task_name: str = '写作',
) -> dict:
    return {
        'genre': {'id': genre_id, 'name': genre_name},
        'domains': list(domains or []),
        'task': {'id': task_id, 'name': task_name},
    }


def _run(service, need_brief, **kwargs):
    return asyncio.run(service.route(need_brief, catalog=_catalog(), **kwargs))


def _ids(result: dict) -> list[str]:
    return [item['id'] for item in result['skills']]


def _assert_traceable(result: dict) -> None:
    """结果只能来自当次目录，且每个选择都可解释。"""

    catalog = _catalog()
    for item in result['skills']:
        assert item['id'] in catalog, item
        assert item['name'] == catalog[item['id']]['name']
        assert item['role'] in ('writing', 'domain', 'task')
        assert 0.0 <= float(item['confidence']) <= 1.0
        assert item['source'] in ('rule', 'model', 'fallback', 'user')
        assert str(item['reason']).strip()


def test_p2_catalog_fixture_has_the_current_22_route_packages() -> None:
    catalog = _catalog()
    assert len(catalog) == 22
    assert {'gongwen', 'lunwen', 'guifan', 'ehs-expert', 'computer-expert', 'writing-task'} <= set(catalog)
    assert sum(1 for row in catalog.values() if row['kind'] == 'writing') == 13
    assert sum(1 for row in catalog.values() if row['kind'] == 'domain') == 3
    assert sum(1 for row in catalog.values() if row['kind'] == 'task') == 6
    assert catalog['writing-task']['task'] == 'write'
    assert catalog['revise-task']['task'] == 'revise'
    assert catalog['review-task']['task'] == 'review'
    assert catalog['polish-task']['task'] == 'polish'
    assert catalog['grilling']['primary'] is False
    assert catalog['jiancha']['primary'] is False


def test_sample_01_safety_environment_notice_rule_fast_path() -> None:
    async def no_model(**kwargs):  # pragma: no cover - 快路径不应调用
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        _need(
            'gongwen',
            '通知',
            domains=[{'id': 'ehs-expert', 'name': '安全环保'}],
        ),
        text='写一份冬季安全生产培训通知',
    )
    assert _ids(result) == ['gongwen', 'ehs-expert', 'writing-task']
    assert [item['role'] for item in result['skills']] == ['writing', 'domain', 'task']
    assert all(item['source'] == 'rule' for item in result['skills'])
    assert result['source'] == 'rule'
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'
    assert result['model']['attempts'] == 0
    assert result['missing'] == []
    assert result['conflicts'] == []
    assert result['fallback']['used'] is False
    assert result['needs_clarification'] is False
    # 目录 22 条，其中访谈/质检两个 primary=false 的助手不算任务候选。
    assert result['catalog_size'] == 20
    assert result['catalog_snapshot'].startswith('snap-')
    assert result['tools_needed'] == ['kb_search', 'web_search']
    _assert_traceable(result)


def test_sample_02_computer_paper_rule_selects_writing_domain_task() -> None:
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        _need(
            'lunwen',
            '论文',
            domains=[{'id': 'computer-expert', 'name': '计算机'}],
        ),
        text='写一篇关于知识图谱检索的计算机论文',
    )
    assert _ids(result) == ['lunwen', 'computer-expert', 'writing-task']
    assert [item['role'] for item in result['skills']] == ['writing', 'domain', 'task']
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'
    assert result['missing'] == []
    assert result['fallback']['used'] is False
    _assert_traceable(result)


def test_sample_03_technical_spec_does_not_add_unrequested_domain() -> None:
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('fast path must not call model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        _need('guifan', '技术规范'),
        text='编制一份设备技术规范',
    )
    assert _ids(result) == ['guifan', 'writing-task']
    assert 'domain' not in [item['role'] for item in result['skills']]
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'
    assert result['missing'] == []
    assert result['fallback']['used'] is False
    _assert_traceable(result)


def test_sample_04_revise_then_review_uses_current_task_not_both() -> None:
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('revise/review routing must stay on the rule path')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    revise = _run(
        service,
        _need('gongwen', '通知', task_id='revise', task_name='修改'),
        text='先把这份通知改一改，再审校一遍',
    )
    assert _ids(revise) == ['gongwen', 'revise-task']
    assert 'review-task' not in _ids(revise)
    assert revise['path'] == 'fast_rule'
    assert revise['model']['status'] == 'not_called'

    review = _run(
        service,
        _need('gongwen', '通知', task_id='review', task_name='审校'),
        text='改完了，请审校这份通知',
    )
    assert _ids(review) == ['gongwen', 'review-task']
    assert 'revise-task' not in _ids(review)
    assert review['path'] == 'fast_rule'
    assert review['model']['status'] == 'not_called'
    _assert_traceable(revise)
    _assert_traceable(review)


def test_sample_05_explicit_single_writing_package_is_not_overwritten() -> None:
    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('explicit selection must not call the auto router model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = _run(
        service,
        _need('gongwen', '通知'),
        text='写一份通知',
        explicit=['xiaoshuo'],
    )
    assert _ids(result) == ['xiaoshuo', 'writing-task']
    assert 'gongwen' not in _ids(result)
    assert result['source'] == 'user'
    selected = {item['id']: item for item in result['skills']}
    assert selected['xiaoshuo']['source'] == 'user'
    assert selected['xiaoshuo']['reason'] == '用户指定'
    assert selected['xiaoshuo']['confidence'] == 1.0
    # 只显式指定了一个文体包；自动任务仍按目录补全，不替换用户选择。
    assert selected['writing-task']['source'] == 'rule'
    assert result['missing'] == []
    assert result['conflicts'] == []
    _assert_traceable(result)


def test_sample_06_low_confidence_tie_is_model_selected_and_visible() -> None:
    calls: list[list[dict]] = []

    async def low_confidence_model(*, messages, model_uuid):
        calls.append(messages)
        return json.dumps(
            {
                'skills': [
                    {
                        'id': 'gongwen',
                        'role': 'writing',
                        'reason': '通知需求略强但仍需确认',
                        'confidence': 0.42,
                    }
                ],
                'missing': [],
            },
            ensure_ascii=False,
        )

    service = ProductWritingRouteService(call_model=low_confidence_model, timeout=0.5)
    result = _run(
        service,
        _need('unknown', '未定体裁'),
        text='写一份通知和论文',
        model_uuid='route-regression-model',
    )
    assert len(calls) == 1
    payload = json.loads(calls[0][1]['content'])
    writing_rows = [row for row in payload['candidates'] if row['role'] == 'writing']
    tied = sorted(
        row['id'] for row in writing_rows if float(row['rule_score']) == 1.0
    )
    assert tied == ['gongwen', 'lunwen']
    assert _ids(result) == ['gongwen', 'writing-task']
    selected = next(item for item in result['skills'] if item['id'] == 'gongwen')
    assert selected['source'] == 'model'
    assert selected['confidence'] == 0.42
    assert selected['reason'] == '通知需求略强但仍需确认'
    assert result['source'] == 'model'
    assert result['path'] == 'mixed'
    assert result['model']['status'] == 'ok'
    assert result['model']['uuid'] == 'route-regression-model'
    assert result['confidence'] == 0.42
    assert result['missing'] == []
    assert result['needs_clarification'] is False
    _assert_traceable(result)


def test_sample_07_no_candidate_uses_default_profile_not_invented_skill() -> None:
    catalog = _catalog()

    async def no_model(**kwargs):  # pragma: no cover
        raise AssertionError('no candidate must not call the model')

    service = ProductWritingRouteService(call_model=no_model, timeout=0.2)
    result = asyncio.run(
        service.route(
            _need('gongwen', '通知'),
            text='写一份通知',
            catalog={'ehs-expert': catalog['ehs-expert']},
        )
    )
    assert result['skills'] == []
    assert result['source'] == 'rule'
    assert result['path'] == 'fast_rule'
    assert result['model']['status'] == 'not_called'
    assert result['confidence'] == 0.0
    missing = {(row.get('role'), row.get('kind')) for row in result['missing']}
    assert missing == {('writing', 'no_candidate'), ('task', 'no_candidate')}
    assert result['fallback']['used'] is True
    assert result['fallback']['profile_id'] == 'default'
    assert '默认写作档案' in result['fallback']['reason']
    assert result['fallback']['kind'] != 'skill'
    assert result['catalog_size'] == 1
    _assert_traceable(result)


def test_sample_08_model_timeout_retries_once_then_fallback_is_marked() -> None:
    calls = 0

    async def slow_model(*, messages, model_uuid):
        nonlocal calls
        calls += 1
        await asyncio.sleep(1)
        return '{}'

    service = ProductWritingRouteService(call_model=slow_model, timeout=0.2)
    result = _run(
        service,
        _need('unknown', '未定体裁'),
        text='写一份通知和论文',
        model_uuid='slow-route-model',
    )
    assert calls == 2
    assert _ids(result) == ['gongwen', 'writing-task']
    assert result['source'] == 'fallback'
    assert result['path'] == 'fallback'
    assert result['model']['status'] == 'timeout'
    assert result['model']['attempts'] == 2
    assert len(result['model']['failures']) == 2
    assert all(row['status'] == 'timeout' for row in result['model']['failures'])
    assert '超过' in result['fallback_reason']
    selected = next(item for item in result['skills'] if item['id'] == 'gongwen')
    assert selected['source'] == 'fallback'
    assert selected['confidence'] < 0.5
    assert result['confidence'] < 0.5
    assert result['missing'] == []
    _assert_traceable(result)
