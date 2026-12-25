#!/usr/bin/env python3
"""T3-3 可复现证据：四种任务角色子集、任务路径与交付物类型。

只在临时目录写 case / 文档，不接触生产数据；输出 JSON 到 stdout。
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace


TMP = tempfile.TemporaryDirectory(prefix='t33-demo-')
os.environ['LANGBOT_DATA_ROOT'] = str(Path(TMP.name) / 'data')
os.environ['KB_OUTPUT_DIR'] = str(Path(TMP.name) / 'output')

from langbot.pkg.product.writing import (  # noqa: E402
    TASK_ROLE_SUBSETS,
    ProductWritingService,
    WritingCaseStore,
    build_task_writing_graph,
    build_writing_graph,
    validate_task_writing_skeleton,
    validate_writing_skeleton,
)

ORIGINAL = (
    '一、总体要求\n\n'
    '2026年要完成50%的整改任务。\n\n'
    '二、主要措施\n\n'
    '加强检查。'
)


def plan(task: str) -> dict:
    return {
        'route_version': 'route-v2',
        'skills': [
            {
                'id': f'{task}-task',
                'role': 'task',
                'name': task,
                'task': [task],
                'roles': list(TASK_ROLE_SUBSETS[task]),
                'deliverable': '审校意见' if task == 'review' else f'{task}交付',
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
            }
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'catalog_snapshot': 'snap-demo',
        'catalog_size': 4,
        'model': {},
    }


def issues() -> str:
    return json.dumps(
        {
            'issues': [
                {
                    'loc': '一、总体要求',
                    'problem': '数字缺依据',
                    'severity': 'high',
                    'fix': '补依据',
                }
            ]
        },
        ensure_ascii=False,
    )


def final_pass() -> str:
    return json.dumps(
        {'items': [{'name': '复签', 'verdict': 'pass', 'note': 'ok'}], 'verdict': 'pass'},
        ensure_ascii=False,
    )


async def prepare(service: ProductWritingService, task: str) -> str:
    prepared = await service.prepare_case(
        {
            'text': f'{task}这份稿子',
            'profile': 'default',
            'materials': [],
            'retrieval': False,
            'prep': {
                'task_type': task,
                'route_plan': plan(task),
                'base_draft': ORIGINAL,
            },
        }
    )
    return str(prepared['case_id'])


async def main() -> dict:
    base = build_writing_graph()
    validate_writing_skeleton(base)
    base_before = json.dumps(base, sort_keys=True, ensure_ascii=False)
    graphs: dict[str, dict] = {}
    for task in ('revise', 'review', 'polish'):
        graph = build_task_writing_graph(task, base_graph=base)
        validate_task_writing_skeleton(graph, task)
        graphs[task] = {
            'nodes': [node['id'] for node in graph['nodes']],
            'agents': sorted(
                str(node['config']['role'])
                for node in graph['nodes']
                if node['type'] == 'agent'
            ),
            'role_subset': list(TASK_ROLE_SUBSETS[task]),
            'auto_revise': bool(
                graph['nodes'][next(
                    index for index, node in enumerate(graph['nodes']) if node['id'] == 'gate_final'
                )]['config']['params'].get('allow_revise')
            ),
        }
    base_unchanged = json.dumps(base, sort_keys=True, ensure_ascii=False) == base_before

    service = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(Path(TMP.name) / 'cases'),
    )

    review_id = await prepare(service, 'review')
    review_gate = []
    for stage in ('initial', 'detailed'):
        result = await service.gate_review_case(
            {
                'case_id': review_id,
                'stage': stage,
                'round': 1,
                'text': issues(),
                'draft': ORIGINAL,
                'task': 'review',
            }
        )
        review_gate.append(bool(result['pass']))
    review_final = await service.gate_final_case(
        {
            'case_id': review_id,
            'round': 1,
            'items': final_pass(),
            'draft': ORIGINAL,
            'ignore_reviews': True,
            'task': 'review',
            'allow_revise': False,
        }
    )
    review_pack = await service.pack_task_case({'case_id': review_id, 'task': 'review'}, success=True)
    review_case = service.cases.get(review_id)
    review_file = Path(review_pack['deliverables']['review_md']['path']).read_text(encoding='utf-8')

    revise_id = await prepare(service, 'revise')
    await service.capture_task_draft(
        {'case_id': revise_id, 'text': ORIGINAL.replace('加强检查。', '加强检查和整改闭环。')}
    )
    revised = ORIGINAL.replace('加强检查。', '加强检查，确保闭环。')
    revise_collect = await service.collect_revision(
        {
            'case_id': revise_id,
            'round': 1,
            'task': 'revise',
            'text': json.dumps(
                {
                    'revised': revised,
                    'changes': [{'before': '加强检查。', 'after': '加强检查，确保闭环。', 'why': '补闭环'}],
                },
                ensure_ascii=False,
            ),
        }
    )
    revise_final = await service.gate_final_case(
        {
            'case_id': revise_id,
            'round': 1,
            'items': final_pass(),
            'draft': revised,
            'ignore_reviews': True,
            'task': 'revise',
            'allow_revise': False,
        }
    )
    revise_pack = await service.pack_task_case({'case_id': revise_id, 'task': 'revise'}, success=True)
    revise_diff = Path(revise_pack['deliverables']['diff_md']['path']).read_text(encoding='utf-8')

    polish_id = await prepare(service, 'polish')
    bad = ORIGINAL.replace('2026年', '2027年').replace('50%', '60%')
    polish_bad_collect = await service.collect_revision(
        {
            'case_id': polish_id,
            'round': 1,
            'task': 'polish',
            'text': json.dumps({'revised': bad, 'changes': []}, ensure_ascii=False),
        }
    )
    polish_bad_final = await service.gate_final_case(
        {
            'case_id': polish_id,
            'round': 1,
            'items': final_pass(),
            'draft': bad,
            'ignore_reviews': True,
            'task': 'polish',
            'allow_revise': False,
        }
    )
    good = ORIGINAL.replace('加强检查。', '加强检查，确保整改闭环。')
    polish_good_collect = await service.collect_revision(
        {
            'case_id': polish_id,
            'round': 1,
            'task': 'polish',
            'text': json.dumps(
                {
                    'revised': good,
                    'changes': [{'before': '加强检查。', 'after': '加强检查，确保整改闭环。', 'why': '衔接清楚'}],
                },
                ensure_ascii=False,
            ),
        }
    )
    polish_good_final = await service.gate_final_case(
        {
            'case_id': polish_id,
            'round': 1,
            'items': final_pass(),
            'draft': good,
            'ignore_reviews': True,
            'task': 'polish',
            'allow_revise': False,
        }
    )
    polish_pack = await service.pack_task_case({'case_id': polish_id, 'task': 'polish'}, success=True)

    result = {
        'write_skeleton_unchanged': base_unchanged,
        'write_roles': list(TASK_ROLE_SUBSETS['write']),
        'task_graphs': graphs,
        'review': {
            'a5_a6_pass_on_high_issues': review_gate,
            'a8_signs_opinion': bool(review_final['all_pass']),
            'deliverables': sorted(review_pack['deliverables']),
            'original_unchanged': review_case['draft']['text'] == ORIGINAL,
            'opinion_has_a5_a6_a8': all(
                item in review_file for item in ('A5 结构审', 'A6 事实审', 'A8 终审')
            ),
            'not_marked_as_final': '不作为定稿' in review_file,
        },
        'revise': {
            'collect_applied': bool(revise_collect['applied']),
            'a8_pass': bool(revise_final['all_pass']),
            'deliverables': sorted(revise_pack['deliverables']),
            'original_preserved': service.cases.get(revise_id)['original_draft'] == ORIGINAL,
            'diff_has_changes': '改前' in revise_diff and '确保闭环' in revise_diff,
        },
        'polish': {
            'fact_change_collected': bool(polish_bad_collect['applied']),
            'fact_change_rejected_by_a8': not bool(polish_bad_final['all_pass']),
            'valid_collect_applied': bool(polish_good_collect['applied']),
            'valid_a8_pass': bool(polish_good_final['all_pass']),
            'deliverables': sorted(polish_pack['deliverables']),
        },
    }
    result['checks'] = {
        'write_skeleton_unchanged': base_unchanged,
        'review_opinion_only': set(review_pack['deliverables']) == {'review_md'}
        and 'docx' not in review_pack['deliverables'],
        'review_a5_a6_pass': all(review_gate),
        'revise_keeps_original': service.cases.get(revise_id)['original_draft'] == ORIGINAL,
        'polish_blocks_fact_change': not bool(polish_bad_final['all_pass']),
    }
    result['checks']['all'] = all(result['checks'].values())
    return result


print(json.dumps(asyncio.run(main()), ensure_ascii=False, indent=1))
