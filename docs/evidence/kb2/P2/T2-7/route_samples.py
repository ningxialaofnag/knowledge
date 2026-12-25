#!/usr/bin/env python3
"""T2-7：运行 8 类路由回归样例并保存可复查 JSON（只读本地目录，不写数据）。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
FIXTURE = ROOT / 'kb-next' / 'tests' / 'product' / 'fixtures' / 'route_catalog_p2.json'
OUT = Path(__file__).resolve().parent / 'samples.json'
sys.path.insert(0, str(ROOT / 'kb-next' / 'src'))

from langbot.pkg.product.writing_route import ProductWritingRouteService  # noqa: E402


def _need(
    genre_id: str,
    genre_name: str,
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


def _ids(result: dict) -> list[str]:
    return [item['id'] for item in result['skills']]


def _summary(result: dict) -> dict:
    return {
        'route_version': result.get('route_version'),
        'tools_needed': result.get('tools_needed'),
        'skills': _ids(result),
        'skill_details': result['skills'],
        'roles': [item['role'] for item in result['skills']],
        'sources': [item['source'] for item in result['skills']],
        'confidence': result['confidence'],
        'source': result['source'],
        'path': result['path'],
        'model': result['model'],
        'missing': result['missing'],
        'unbound': result['unbound'],
        'conflicts': result['conflicts'],
        'fallback': result['fallback'],
        'needs_clarification': result['needs_clarification'],
        'fallback_reason': result['fallback_reason'],
        'route_ms': result['route_ms'],
        'catalog_snapshot': result['catalog_snapshot'],
        'catalog_size': result['catalog_size'],
    }


async def _run_all() -> dict:
    catalog = json.loads(FIXTURE.read_text(encoding='utf-8'))

    async def no_model(**kwargs):  # pragma: no cover - 规则样例不得调用模型
        raise AssertionError('this sample must stay on the rule path')

    model_calls: list[list[dict]] = []

    async def low_confidence_model(*, messages, model_uuid):
        model_calls.append(messages)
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

    timeout_calls = 0

    async def slow_model(*, messages, model_uuid):
        nonlocal timeout_calls
        timeout_calls += 1
        await asyncio.sleep(1)
        return '{}'

    def service_for(mode: str, timeout: float = 0.2):
        if mode == 'low_confidence':
            return ProductWritingRouteService(call_model=low_confidence_model, timeout=0.5)
        if mode == 'timeout':
            return ProductWritingRouteService(call_model=slow_model, timeout=0.2)
        return ProductWritingRouteService(call_model=no_model, timeout=timeout)

    samples: dict[str, dict] = {}

    async def run_one(key: str, category: str, need: dict, text: str, **kwargs) -> dict:
        mode = kwargs.pop('mode', 'rule')
        sample_catalog = kwargs.pop('catalog', catalog)
        result = await service_for(mode).route(
            need, text=text, catalog=sample_catalog, **kwargs
        )
        samples[key] = {
            'category': category,
            'input': {
                'need_brief': need,
                'text': text,
                'explicit': kwargs.get('explicit'),
                'model_mode': mode,
            },
            'result': _summary(result),
        }
        return result

    async def rule_case(key, category, need, text, *, ids, source='rule', path='fast_rule', **kwargs):
        result = await run_one(key, category, need, text, **kwargs)
        sample = samples[key]
        sample['expected'] = {'skills': ids, 'source': source, 'path': path}
        sample['checks'] = {
            'ids': _ids(result) == ids,
            'source': result['source'] == source,
            'path': result['path'] == path,
            'model_not_called': result['model']['status'] == 'not_called',
            'all_ids_in_catalog': all(item['id'] in catalog for item in result['skills']),
        }

    await rule_case(
        'safety_environment_notice',
        '安全环保通知',
        _need('gongwen', '通知', domains=[{'id': 'ehs-expert', 'name': '安全环保'}]),
        '写一份冬季安全生产培训通知',
        ids=['gongwen', 'ehs-expert', 'writing-task'],
    )
    await rule_case(
        'computer_paper',
        '计算机论文',
        _need('lunwen', '论文', domains=[{'id': 'computer-expert', 'name': '计算机'}]),
        '写一篇关于知识图谱检索的计算机论文',
        ids=['lunwen', 'computer-expert', 'writing-task'],
    )
    await rule_case(
        'technical_spec',
        '技术规范',
        _need('guifan', '技术规范'),
        '编制一份设备技术规范',
        ids=['guifan', 'writing-task'],
    )

    # 先改后审：当前回合只选当前任务；第二回合改选审校，不把修改与审校硬拼。
    first = await run_one(
        'revise_then_review',
        '先改后审',
        _need('gongwen', '通知', task_id='revise', task_name='修改'),
        '先把这份通知改一改，再审校一遍',
    )
    second_need = _need('gongwen', '通知', task_id='review', task_name='审校')
    second = await service_for('rule').route(
        second_need, text='改完了，请审校这份通知', catalog=catalog
    )
    samples['revise_then_review']['steps'] = [
        {
            'input': {
                'need_brief': _need('gongwen', '通知', task_id='revise', task_name='修改'),
                'text': '先把这份通知改一改，再审校一遍',
            },
            'result': _summary(first),
        },
        {
            'input': {
                'need_brief': second_need,
                'text': '改完了，请审校这份通知',
            },
            'result': _summary(second),
        },
    ]
    samples['revise_then_review']['expected'] = {
        'first_skills': ['gongwen', 'revise-task'],
        'second_skills': ['gongwen', 'review-task'],
    }
    samples['revise_then_review']['checks'] = {
        'first_ids': _ids(first) == ['gongwen', 'revise-task'],
        'first_is_not_review': 'review-task' not in _ids(first),
        'second_ids': _ids(second) == ['gongwen', 'review-task'],
        'second_is_not_revise': 'revise-task' not in _ids(second),
        'both_fast_rule': first['path'] == second['path'] == 'fast_rule',
        'model_not_called': first['model']['status'] == second['model']['status'] == 'not_called',
    }

    explicit = await run_one(
        'explicit_single_skill',
        '显式单技能',
        _need('gongwen', '通知'),
        '写一份通知',
        explicit=['xiaoshuo'],
    )
    samples['explicit_single_skill']['expected'] = {
        'skills': ['xiaoshuo', 'writing-task'],
        'source': 'user',
    }
    samples['explicit_single_skill']['checks'] = {
        'ids': _ids(explicit) == ['xiaoshuo', 'writing-task'],
        'explicit_preserved': next(
            item for item in explicit['skills'] if item['id'] == 'xiaoshuo'
        )['source'] == 'user',
        'auto_not_overwritten': 'gongwen' not in _ids(explicit),
        'source': explicit['source'] == 'user',
        'no_conflicts': explicit['conflicts'] == [],
    }

    low = await run_one(
        'low_confidence_tie',
        '低置信并列',
        _need('unknown', '未定体裁'),
        '写一份通知和论文',
        model_uuid='route-regression-model',
        mode='low_confidence',
    )
    payload = json.loads(model_calls[0][1]['content'])
    tied = sorted(
        row['id']
        for row in payload['candidates']
        if row['role'] == 'writing' and float(row['rule_score']) == 1.0
    )
    gongwen = next(item for item in low['skills'] if item['id'] == 'gongwen')
    samples['low_confidence_tie']['model_payload_tie'] = tied
    samples['low_confidence_tie']['expected'] = {
        'skills': ['gongwen', 'writing-task'],
        'source': 'model',
        'path': 'mixed',
        'gongwen_confidence': 0.42,
    }
    samples['low_confidence_tie']['checks'] = {
        'tie_candidates': tied == ['gongwen', 'lunwen'],
        'ids': _ids(low) == ['gongwen', 'writing-task'],
        'source': low['source'] == 'model',
        'path': low['path'] == 'mixed',
        'confidence_visible': gongwen['confidence'] == low['confidence'] == 0.42,
        'model_ok': low['model']['status'] == 'ok',
        'model_called_once': low['model']['attempts'] == 1,
    }

    no_candidate = await run_one(
        'no_candidate',
        '无候选',
        _need('gongwen', '通知'),
        '写一份通知',
        catalog={'ehs-expert': catalog['ehs-expert']},
    )
    samples['no_candidate']['expected'] = {
        'skills': [],
        'fallback_used': True,
        'missing': ['writing:no_candidate', 'task:no_candidate'],
    }
    samples['no_candidate']['checks'] = {
        'no_skills': no_candidate['skills'] == [],
        'fallback_used': no_candidate['fallback']['used'] is True,
        'default_profile': no_candidate['fallback']['profile_id'] == 'default',
        'missing': sorted(
            f"{row.get('role')}:{row.get('kind')}" for row in no_candidate['missing']
        ) == ['task:no_candidate', 'writing:no_candidate'],
        'model_not_called': no_candidate['model']['status'] == 'not_called',
    }

    timeout = await run_one(
        'model_timeout',
        '模型超时',
        _need('unknown', '未定体裁'),
        '写一份通知和论文',
        model_uuid='slow-route-model',
        mode='timeout',
    )
    samples['model_timeout']['expected'] = {
        'skills': ['gongwen', 'writing-task'],
        'source': 'fallback',
        'path': 'fallback',
        'model_status': 'timeout',
        'attempts': 2,
        'confidence_below': 0.5,
    }
    samples['model_timeout']['checks'] = {
        'ids': _ids(timeout) == ['gongwen', 'writing-task'],
        'source': timeout['source'] == 'fallback',
        'path': timeout['path'] == 'fallback',
        'timeout': timeout['model']['status'] == 'timeout',
        'attempts': timeout['model']['attempts'] == 2,
        'low_confidence': timeout['confidence'] < 0.5,
        'reason': '超过' in timeout['fallback_reason'],
    }

    for sample in samples.values():
        sample['pass'] = all(sample['checks'].values())
    return {
        'generated_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'catalog': {
            'source': '生产只读快照（docs/evidence/kb2/P2/T2-7/capture_catalog.py）',
            'size': len(catalog),
            'fixture': str(FIXTURE.relative_to(ROOT)),
            'sha256': hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        },
        'samples': samples,
        'pass': all(sample['pass'] for sample in samples.values()),
    }


def main() -> int:
    result = asyncio.run(_run_all())
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
