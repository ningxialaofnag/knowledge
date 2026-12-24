"""T4-4：质量抽查修复（S-494/S-495/S-503）的回归用例。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from langbot.pkg.product.writing import (
    ProductWritingService,
    WritingCaseStore,
    extract_pasted_draft,
    split_pasted_draft,
)

ROOT = Path(__file__).resolve().parents[2]

ORIGINAL = (
    '一、总体要求\n\n'
    '2026年要完成50%的整改任务。\n\n'
    '二、主要措施\n\n'
    '加强检查。'
)
PASTED = (
    '请修改下面这份通知原稿，先出修改方案，再按方案修订。\n'
    '修改要求：只改语言，事实、数字、日期保持不变。\n\n'
    '原稿如下：\n'
    + ORIGINAL
)


def _service(tmp_path) -> ProductWritingService:
    return ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )


def _plan(task: str = 'revise') -> dict:
    return {
        'route_version': 'test',
        'skills': [
            {
                'id': 'gongwen',
                'role': 'writing',
                'name': '公文写作',
                'revision': 'r1',
                'digest': 'd1',
            },
            {
                'id': f'{task}-task',
                'role': 'task',
                'name': task,
                'task': [task],
                'revision': 'r1',
                'digest': 'd1',
                'roles': ['A1', 'A2', 'A4', 'A7', 'A8'],
                'deliverable': '修改稿',
            },
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'catalog_snapshot': 'snap-test',
        'catalog_size': 2,
        'model': {},
    }


def test_pasted_draft_is_split_before_instruction_text() -> None:
    request, draft = split_pasted_draft(PASTED)
    assert request.startswith('请修改下面这份通知原稿')
    assert '原稿如下' not in request
    assert draft == ORIGINAL
    assert extract_pasted_draft('普通一段文字') == '普通一段文字'
    assert extract_pasted_draft('原稿如下：\n```\n' + ORIGINAL + '\n```') == ORIGINAL


def test_direct_paste_revision_keeps_clean_original_and_filters_unchanged_changes(
    tmp_path,
) -> None:
    service = _service(tmp_path)
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': PASTED,
                'profile': 'default',
                'materials': [],
                'retrieval': False,
                'prep': {
                    'task_type': 'revise',
                    'route_plan': _plan('revise'),
                    'base_draft': PASTED,
                },
            }
        )
    )
    case = service.cases.get(prepared['case_id'])
    assert case['original_draft'] == ORIGINAL
    assert '原稿如下' not in case['original_draft']

    revised = ORIGINAL.replace('加强检查。', '加强检查，确保闭环。')
    collected = asyncio.run(
        service.collect_revision(
            {
                'case_id': prepared['case_id'],
                'round': 1,
                'task': 'revise',
                'text': json.dumps(
                    {
                        'revised': revised,
                        'changes': [
                            {
                                'before': '一、总体要求',
                                'after': '一、总体要求',
                                'why': '保持不变',
                            },
                            {
                                'before': '加强检查。',
                                'after': '加强检查。（标题未改）',
                                'why': '未改动说明',
                            },
                            {
                                'before': '加强检查。',
                                'after': '加强检查，确保闭环。',
                                'why': '补上闭环表述',
                            },
                        ],
                    },
                    ensure_ascii=False,
                ),
            }
        )
    )
    assert collected['applied'] is True
    assert len(collected['changes']) == 1
    assert collected['changes'][0]['before'] == '加强检查。'
    assert '保持不变' not in collected['changes_text']
    assert '补上闭环表述' in collected['changes_text']


def test_need_brief_genre_backfills_new_genre_and_pending_header(tmp_path) -> None:
    service = _service(tmp_path)
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一篇计算机方向的学术论文',
                'profile': 'default',
                'materials': [],
                'retrieval': False,
                'prep': {
                    'task_type': 'write',
                    'route_plan': {
                        **_plan('writing'),
                        'skills': [
                            {
                                'id': 'lunwen',
                                'role': 'writing',
                                'name': '论文与研究报告',
                                'revision': 'r1',
                                'digest': 'd1',
                            },
                            {
                                'id': 'writing-task',
                                'role': 'task',
                                'name': '写作',
                                'task': ['write'],
                                'revision': 'r1',
                                'digest': 'd1',
                                'roles': [
                                    'A1',
                                    'A2',
                                    'A3',
                                    'A4',
                                    'A5',
                                    'A6',
                                    'A7',
                                    'A8',
                                ],
                            },
                        ],
                    },
                    'need_brief': {
                        'genre': {
                            'id': 'lunwen',
                            'name': '学术论文',
                            'confidence': 0.95,
                        },
                        'domains': [],
                        'task': {'id': 'write', 'name': '写作'},
                    },
                },
            }
        )
    )
    case = service.cases.get(prepared['case_id'])
    assert case['spec']['genre'] == '学术论文'

    from kb_core.writing.pack import _pending_md

    pending_path = _pending_md(
        case['spec'],
        {'unsupported': [], 'gate_failed': [], 'gate_warns': []},
        {'rows': [], 'score': 100},
        {},
        [],
        str(tmp_path),
    )
    pending = Path(pending_path).read_text(encoding='utf-8')
    assert '体裁：学术论文' in pending
    assert '体裁：其他' not in pending


def test_review_prompts_separate_identifier_numbers_from_metric_values() -> None:
    detailed = (
        ROOT / 'builtin' / 'prompts' / 'review_detailed.md'
    ).read_text(encoding='utf-8')
    final = (ROOT / 'builtin' / 'prompts' / 'review_final.md').read_text(
        encoding='utf-8'
    )
    assert 'arXiv 编号' in detailed and '不是可比较的数值指标' in detailed
    assert '真实的数值前后不一致仍必须指出' in detailed
    assert 'arXiv 编号' in final and '要继续核对' in final
    assert '两个不同值' in final
