#!/usr/bin/env python3
"""T4-4 质量抽查与指标：读真实用例，核对路由/事实/审校/修改/格式并汇总指标。

不改产品数据、不调模型；只读既有证据。S-494 的规范书头部用当前
prepare_case 对 T4-1 规范书 prep 做一次离线重放，验证真实代码路径。
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import docx

ROOT = Path(__file__).resolve().parents[5]
KB_NEXT = ROOT / 'kb-next'
sys.path.insert(0, str(KB_NEXT / 'src'))

from kb_core.writing.pack import _pending_md  # noqa: E402
from langbot.pkg.product.writing import (  # noqa: E402
    ProductWritingService,
    WritingCaseStore,
)

HERE = Path(__file__).resolve().parent

SAMPLES = [
    {
        'key': 'ehs_notice',
        'label': '安全环保通知（起草）',
        'task': 'write',
        'dir': ROOT / 'docs/evidence/kb2/P4/T4-1/runs/ehs_notice',
        'material': '2026年冬季安全生产培训安排.md',
        'material_family': '2026年冬季安全生产培训安排.md',
        'expected': ['gongwen', 'ehs-expert', 'writing-task'],
    },
    {
        'key': 'computer_paper',
        'label': '计算机论文（起草，T4-4 复验）',
        'task': 'write',
        'dir': ROOT / 'docs/evidence/kb2/P4/T4-4/runs/computer_paper',
        'material': 'RAG-材料.md',
        'material_family': 'RAG-材料.md',
        'expected': ['lunwen', 'computer-expert', 'writing-task'],
    },
    {
        'key': 'tech_spec',
        'label': '技术规范（起草）',
        'task': 'write',
        'dir': ROOT / 'docs/evidence/kb2/P4/T4-1/runs/tech_spec',
        'material': '实时数据接入传输技术规范书-节选.md',
        'material_family': '实时数据接入传输技术规范书-节选.md',
        'expected': ['guifan', 'computer-expert', 'writing-task'],
    },
    {
        'key': 'revise',
        'label': '通知修改（T4-4 复验）',
        'task': 'revise',
        'dir': ROOT / 'docs/evidence/kb2/P4/T4-4/runs/revise',
        'material': '关于开展2026年冬季安全生产培训的通知-原稿.md',
        'material_family': '2026年冬季安全生产培训安排.md',
        'expected': ['gongwen', 'ehs-expert', 'revise-task'],
    },
    {
        'key': 'polish',
        'label': '论文润色',
        'task': 'polish',
        'dir': ROOT / 'docs/evidence/kb2/P4/T4-2/runs/polish',
        'material': 'T4-1 论文成稿',
        'material_family': 'RAG-材料.md',
        'expected': ['lunwen', 'computer-expert', 'polish-task'],
    },
]


def _load(path: Path) -> tuple[dict, dict]:
    case = json.loads((path / 'case.json').read_text(encoding='utf-8'))
    summary = json.loads((path / 'summary.json').read_text(encoding='utf-8'))
    return case, summary


def _issues(case: dict, stage: str) -> list[dict]:
    return list(
        (((case.get('reviews') or {}).get(stage) or {}).get('1') or {}).get(
            'issues'
        )
        or []
    )


def _docx_check(path: Path) -> dict:
    if not path.is_file():
        return {'ok': False, 'error': '文件缺失'}
    try:
        document = docx.Document(str(path))
        paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        return {
            'ok': len(paragraphs) >= 5,
            'paragraphs': len(paragraphs),
            'first': paragraphs[0][:80] if paragraphs else '',
        }
    except Exception as exc:  # noqa: BLE001
        return {'ok': False, 'error': f'{type(exc).__name__}: {exc}'[:200]}


def _docx_file(path: Path) -> Path | None:
    files = sorted(path.glob('artifact-*.docx'))
    return files[0] if files else None


def _sample(spec: dict) -> dict:
    path = spec['dir']
    case, summary = _load(path)
    prep = case.get('prep') if isinstance(case.get('prep'), dict) else {}
    route_plan = prep.get('route_plan') if isinstance(prep.get('route_plan'), dict) else {}
    route = summary.get('route') or {}
    skills = route.get('skills') or []
    ids = [str(row.get('id') or '') for row in skills]
    initial = _issues(case, 'initial')
    detailed = _issues(case, 'detailed')
    final = ((case.get('finals') or {}).get('1') or {})
    revisions = [
        row
        for row in (case.get('revisions') or {}).values()
        if isinstance(row, dict)
    ]
    changes = [item for row in revisions for item in (row.get('changes') or [])]
    docx_path = _docx_file(path)
    pending_path = path / 'artifact-待人工确认疑点清单.md'
    pending_text = (
        pending_path.read_text(encoding='utf-8') if pending_path.is_file() else ''
    )
    original = str(case.get('original_draft') or '')
    diff_text = ''
    if path.joinpath('artifact-修改对照.md').is_file():
        diff_text = path.joinpath('artifact-修改对照.md').read_text(encoding='utf-8')
    row = {
        'key': spec['key'],
        'label': spec['label'],
        'task': spec['task'],
        'material': spec['material'],
        'material_family': spec['material_family'],
        'session_id': summary.get('session_id') or '',
        'case_id': case.get('case_id') or '',
        'route_ids': ids,
        'route_expected': spec['expected'],
        'route_hit': ids == spec['expected'],
        'route_path': route.get('path') or '',
        'route_confidences': [
            row.get('confidence') for row in skills if isinstance(row, dict)
        ],
        'needs_clarification': bool(route_plan.get('needs_clarification')),
        'route_missing': list(route_plan.get('missing') or []),
        'low_confidence_inquiry': bool(route_plan.get('needs_clarification'))
        or bool(route_plan.get('missing'))
        or any(
            isinstance(item, dict) and item.get('unresolved')
            for item in (route_plan.get('conflicts') or [])
        ),
        'prep_elapsed_s': summary.get('prep_elapsed_s'),
        'confirm_elapsed_s': summary.get('confirm_elapsed_s'),
        'total_elapsed_s': summary.get('total_elapsed_s'),
        'a5_issues': len(initial),
        'a5_high': sum(
            1 for i in initial if i.get('severity') in ('high', 'blocker')
        ),
        'a6_issues': len(detailed),
        'a6_high': sum(
            1 for i in detailed if i.get('severity') in ('high', 'blocker')
        ),
        'a8_all_pass': bool(final.get('all_pass')),
        'a8_fails': list(final.get('fails') or []),
        'a8_warns': list(final.get('warns') or []),
        'evidence_items': len(((prep.get('evidence') or {}).get('items') or [])),
        'evidence_gaps': len(((prep.get('evidence') or {}).get('gaps') or [])),
        'changes_count': len(changes),
        'has_effective_changes': any(row.get('applied') for row in revisions)
        and bool(changes),
        'deliverables': sorted((case.get('deliverables') or {}).keys()),
        'docx': _docx_check(docx_path) if docx_path else {'ok': False},
        'pending_genre': next(
            (
                line.split('体裁：', 1)[1]
                for line in pending_text.splitlines()
                if '体裁：' in line
            ),
            '',
        ),
        'task_original_chars': len(original),
        'task_final_chars': len(str((case.get('draft') or {}).get('text') or '')),
    }
    if spec['task'] == 'revise':
        row['original_clean'] = (
            '请修改下面这份通知原稿' not in original
            and '原稿如下' not in original
            and original.startswith('关于开展2026年冬季安全生产培训的通知')
        )
        row['diff_task_line_clean'] = (
            '- 任务：' in diff_text
            and '请修改下面这份通知原稿' in diff_text
            and '原稿如下' not in diff_text.split('## 改动清单', 1)[0]
        )
    if spec['key'] == 'computer_paper':
        row['a6_arxiv_conflict'] = any(
            ('2005.11401' in json.dumps(item, ensure_ascii=False))
            and ('2020' in json.dumps(item, ensure_ascii=False))
            for item in detailed
        )
        row['audit_rows'] = len(((case.get('audit') or {}).get('rows') or []))
    return row


async def _spec_header_recheck() -> dict:
    case, _summary = _load(ROOT / 'docs/evidence/kb2/P4/T4-1/runs/tech_spec')
    with tempfile.TemporaryDirectory() as tmp:
        service = ProductWritingService(
            SimpleNamespace(),
            SimpleNamespace(),
            cases=WritingCaseStore(Path(tmp) / 'cases'),
        )
        prepared = await service.prepare_case(
            {
                'text': case['task_text'],
                'profile': case.get('profile_id') or 'default',
                'materials': [],
                'retrieval': False,
                'prep': case['prep'],
            }
        )
        current = service.cases.get(prepared['case_id'])
        path = _pending_md(
            current['spec'],
            {'unsupported': [], 'gate_failed': [], 'gate_warns': []},
            {'rows': [], 'score': 100},
            {},
            [],
            tmp,
        )
        header = Path(path).read_text(encoding='utf-8')
    legacy = (
        ROOT / 'docs/evidence/kb2/P4/T4-1/runs/tech_spec/artifact-待人工确认疑点清单.md'
    ).read_text(encoding='utf-8')
    return {
        'legacy_header': next(
            (line for line in legacy.splitlines() if '体裁：' in line), ''
        ),
        'rechecked_header': next(
            (line for line in header.splitlines() if '体裁：' in line), ''
        ),
        'current_spec_genre': current['spec'].get('genre'),
        'current_need_genre': (
            ((current.get('prep') or {}).get('need_brief') or {}).get('genre') or {}
        ),
    }


def _s495_recheck() -> dict:
    before, _ = _load(ROOT / 'docs/evidence/kb2/P4/T4-1/runs/computer_paper')
    after, _ = _load(ROOT / 'docs/evidence/kb2/P4/T4-4/runs/computer_paper')
    before_rows = [
        row
        for row in ((before.get('audit') or {}).get('rows') or [])
        if '2005' in json.dumps(row, ensure_ascii=False)
    ]
    after_rows = [
        row
        for row in ((after.get('audit') or {}).get('rows') or [])
        if '2005' in json.dumps(row, ensure_ascii=False)
    ]
    after_issues = _issues(after, 'detailed')
    return {
        'legacy_conflict_rows': len(before_rows),
        'legacy_example': before_rows[0] if before_rows else {},
        'recheck_conflict_rows': len(after_rows),
        'recheck_a6_arxiv_mentions': sum(
            1
            for item in after_issues
            if 'arXiv' in json.dumps(item, ensure_ascii=False)
            or '2005.11401' in json.dumps(item, ensure_ascii=False)
        ),
        'recheck_audit_rows': len(((after.get('audit') or {}).get('rows') or [])),
        'recheck_a8_all_pass': bool(
            (((after.get('finals') or {}).get('1') or {})).get('all_pass')
        ),
    }


def main() -> int:
    samples = [_sample(spec) for spec in SAMPLES]
    revise = next(row for row in samples if row['key'] == 'revise')
    metrics = {
        'sample_count': len(samples),
        'input_documents': len({row['material'] for row in samples}),
        'distinct_source_materials': len(
            {row['material_family'] for row in samples}
        ),
        'route_hit_rate': round(
            sum(1 for row in samples if row['route_hit']) / len(samples), 4
        ),
        'changed_sample_rate_before_delivery': round(
            sum(1 for row in samples if row['has_effective_changes'])
            / len(samples),
            4,
        ),
        'user_post_delivery_edit_rate': None,
        'user_post_delivery_edit_note': (
            '样本均为测试会话，没有真实用户交付后改动记录；不编造，'
            '按交付前 A7/修改/润色实际改动样本率记录。'
        ),
        'low_confidence_inquiry_rate': round(
            sum(1 for row in samples if row['low_confidence_inquiry'])
            / len(samples),
            4,
        ),
        'low_confidence_rule': (
            '路由 needs_clarification=true、关键角色 missing 或有未解决冲突时计为低置信问询'
        ),
        'a8_pass_rate': round(
            sum(1 for row in samples if row['a8_all_pass']) / len(samples), 4
        ),
        'avg_confirm_elapsed_s': round(
            sum(float(row['confirm_elapsed_s'] or 0) for row in samples)
            / len(samples),
            2,
        ),
        'elapsed_note': '耗时统一取确认→成稿；不含写前访谈，写前耗时见各例 summary。',
        'format_ok': all(row['docx'].get('ok') for row in samples),
    }
    result = {
        'samples': samples,
        'metrics': metrics,
        'defects': {
            's494_header': {
                'paper_pending_genre': next(
                    row['pending_genre']
                    for row in samples
                    if row['key'] == 'computer_paper'
                ),
                'spec_recheck': asyncio.run(_spec_header_recheck()),
            },
            's495_identifier_numbers': _s495_recheck(),
            's503_pasted_revision': {
                'original_clean': revise.get('original_clean'),
                'changes_count': revise.get('changes_count'),
                'diff_task_line_clean': revise.get('diff_task_line_clean'),
                'a8_all_pass': revise.get('a8_all_pass'),
            },
        },
    }
    defects = result['defects']
    checks = {
        'route_hit_100': metrics['route_hit_rate'] == 1.0,
        'low_confidence_inquiry_recorded': (
            metrics['low_confidence_inquiry_rate'] == 0.0
        ),
        'a8_pass_100': metrics['a8_pass_rate'] == 1.0,
        'format_ok': metrics['format_ok'],
        's494_paper_header': defects['s494_header']['paper_pending_genre']
        == '学术论文',
        's494_spec_header': '体裁：技术规范书'
        in defects['s494_header']['spec_recheck']['rechecked_header'],
        's495_no_arxiv_conflict': defects['s495_identifier_numbers'][
            'recheck_conflict_rows'
        ]
        == 0,
        's495_no_a6_arxiv_flag': defects['s495_identifier_numbers'][
            'recheck_a6_arxiv_mentions'
        ]
        == 0,
        's503_original_clean': bool(
            defects['s503_pasted_revision']['original_clean']
        ),
        's503_changes_only_real': defects['s503_pasted_revision'][
            'changes_count'
        ]
        == 2,
        's503_diff_task_line_clean': bool(
            defects['s503_pasted_revision']['diff_task_line_clean']
        ),
        's503_a8_pass': bool(defects['s503_pasted_revision']['a8_all_pass']),
    }
    result['checks'] = checks
    result['ok'] = all(checks.values())
    (HERE / 'quality.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    lines = [
        '# T4-4 质量抽查表',
        '',
        '| 样本 | 路由 | A5/A6 问题（高） | A8 | 改动条目 | 格式 | 确认→成稿 |',
        '|---|---|---|---:|---:|---|---:|---:|',
    ]
    for row in samples:
        lines.append(
            '| {label} | {route} | {a5}/{a6}（{h}） | {a8} | {chg} | {fmt} | {sec}s |'.format(
                label=row['label'],
                route='命中' if row['route_hit'] else '未命中',
                a5=row['a5_issues'],
                a6=row['a6_issues'],
                h=row['a5_high'] + row['a6_high'],
                a8='pass' if row['a8_all_pass'] else 'fail',
                chg=row['changes_count'],
                fmt='docx 可打开'
                if row['docx'].get('ok')
                else '异常',
                sec=row['confirm_elapsed_s'],
            )
        )
    lines.extend(
        [
            '',
            '## 指标口径与结果',
            '',
            f"- 样本：{metrics['sample_count']} 个真实任务、{metrics['input_documents']} 个输入文档，来自 {metrics['distinct_source_materials']} 份原始材料。",
            f"- 路由命中率：**{metrics['route_hit_rate'] * 100:.0f}%**。",
            f"- 交付前被改样本率：**{metrics['changed_sample_rate_before_delivery'] * 100:.0f}%**；交付后人工改率无真实用户数据，记 N/A。",
            f"- 低置信问询率：**{metrics['low_confidence_inquiry_rate'] * 100:.0f}%**。",
            f"- A8 通过率：**{metrics['a8_pass_rate'] * 100:.0f}%**。",
            f"- 平均确认→成稿耗时：**{metrics['avg_confirm_elapsed_s']} 秒**。",
            '',
            '## 缺陷闭环',
            '',
            f"- S-494：论文交付物头部体裁 **{result['defects']['s494_header']['paper_pending_genre']}**；规范书离线重放头部 **{result['defects']['s494_header']['spec_recheck']['rechecked_header']}**（T4-1 原为 {result['defects']['s494_header']['spec_recheck']['legacy_header']}）。",
            f"- S-495：T4-1 论文数字冲突行 **{result['defects']['s495_identifier_numbers']['legacy_conflict_rows']}** 条；T4-4 复验 **{result['defects']['s495_identifier_numbers']['recheck_conflict_rows']}** 条，A6 未再提 arXiv。",
            f"- S-503：直接贴稿修改原稿干净 **{result['defects']['s503_pasted_revision']['original_clean']}**；改动条目 {result['defects']['s503_pasted_revision']['changes_count']} 条；对照任务行干净 **{result['defects']['s503_pasted_revision']['diff_task_line_clean']}**；A8 **{result['defects']['s503_pasted_revision']['a8_all_pass']}**。",
            '',
        ]
    )
    (HERE / 'quality.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({'metrics': metrics, 'checks': checks, 'ok': result['ok']}, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
