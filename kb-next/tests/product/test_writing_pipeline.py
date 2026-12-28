"""第 22 步 22F：A1–A8 流水线状态与输出物清单。"""

from __future__ import annotations

from langbot.pkg.product.writing_pipeline import (
    ALL_ROLE_ORDER,
    PIPELINE_ROLES,
    apply_prep_result,
    apply_run_end,
    apply_writing_event,
    begin_prep,
    begin_writing,
    new_pipeline,
    outputs_from_deliverables,
    pipeline_from_prep,
    set_outputs,
)


def _states(pipeline):
    return {item['role']: item['state'] for item in pipeline['roles']}


def test_pipeline_has_eight_ordered_roles():
    pipeline = new_pipeline()
    assert [item['id'] for item in pipeline['roles']] == [f'A{index}' for index in range(1, 9)]
    assert tuple(item['role'] for item in pipeline['roles']) == ALL_ROLE_ORDER
    assert [item['label'] for item in pipeline['roles']] == [
        '需求访谈官',
        '方案架构师',
        '证据资料官',
        '起草',
        '结构审',
        '事实审',
        '修订润色',
        '终审',
    ]
    assert pipeline['status'] == 'idle'
    assert all(item['state'] == 'pending' for item in pipeline['roles'])


def test_prep_progress_and_confirmation_states():
    pipeline = begin_prep(None, fresh=True)
    assert pipeline['status'] == 'prepping'
    assert _states(pipeline)['interview'] == 'running'
    waiting = apply_prep_result(pipeline, {'status': 'interviewing'})
    assert _states(waiting)['interview'] == 'waiting'
    ready = apply_prep_result(waiting, {'status': 'awaiting_confirm'})
    assert ready['status'] == 'awaiting_confirm'
    for role in ('interview', 'plan', 'evidence'):
        assert _states(ready)[role] == 'completed'
    for role in ('draft', 'initial', 'detailed', 'revise', 'final'):
        assert _states(ready)[role] == 'pending'


def test_writing_events_keep_parallel_reviews_and_reset_second_round():
    pipeline = begin_writing(
        apply_prep_result(begin_prep(None, fresh=True), {'status': 'awaiting_confirm'})
    )
    pipeline, changed = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1}
    )
    assert changed and pipeline['round'] == 1
    assert _states(pipeline)['draft'] == 'running'
    pipeline, _ = apply_writing_event(pipeline, {'role': 'draft', 'state': 'completed', 'round': 1})
    pipeline, _ = apply_writing_event(pipeline, {'role': 'initial', 'state': 'started', 'round': 1})
    pipeline, _ = apply_writing_event(pipeline, {'role': 'detailed', 'state': 'started', 'round': 1})
    assert _states(pipeline)['initial'] == 'running'
    assert _states(pipeline)['detailed'] == 'running'
    pipeline, _ = apply_writing_event(pipeline, {'role': 'initial', 'state': 'completed', 'round': 1})
    assert _states(pipeline)['detailed'] == 'running'
    assert _states(pipeline)['revise'] == 'pending'

    pipeline = set_outputs(
        pipeline,
        [{'key': 'docx', 'name': '通知.docx', 'kind': 'docx', 'artifact_id': 'art-1'}],
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 2}
    )
    assert pipeline['round'] == 2
    assert _states(pipeline)['draft'] == 'running'
    assert _states(pipeline)['initial'] == 'pending'
    assert pipeline['outputs'] == []


def test_run_end_only_reports_all_complete_when_every_role_completed():
    pipeline = begin_writing(
        apply_prep_result(begin_prep(None, fresh=True), {'status': 'awaiting_confirm'})
    )
    for role in ('draft', 'initial', 'detailed', 'revise', 'final'):
        pipeline, _ = apply_writing_event(pipeline, {'role': role, 'state': 'completed'})
    finished = apply_run_end(pipeline, 'completed')
    assert finished['status'] == 'completed'

    partial = new_pipeline()
    partial, _ = apply_writing_event(partial, {'role': 'draft', 'state': 'running'})
    ended = apply_run_end(partial, 'completed')
    assert ended['status'] == 'ended'
    failed = apply_run_end(partial, 'error')
    assert failed['status'] == 'failed'
    # A completed role skeleton can still end in a failed review (for example
    # the workflow's pack_fail branch).  The pipeline must not claim success.
    review_failed = apply_run_end(finished, 'failed')
    assert review_failed['status'] == 'failed'


def test_fast_pipeline_skips_review_and_revision_roles():
    pipeline = begin_writing(new_pipeline(), fast=True)
    assert pipeline['fast'] is True
    states = _states(pipeline)
    assert states['initial'] == 'skipped'
    assert states['detailed'] == 'skipped'
    assert states['revise'] == 'skipped'
    assert states['draft'] == 'pending' and states['final'] == 'pending'

    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'started', 'round': 1}
    )
    # 起草开始会清空上一轮，但快速通道跳过的角色必须保持 skipped。
    assert _states(pipeline)['initial'] == 'skipped'
    assert _states(pipeline)['detailed'] == 'skipped'
    assert _states(pipeline)['revise'] == 'skipped'
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'completed', 'round': 1}
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'final', 'state': 'started', 'round': 1}
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'final', 'state': 'completed', 'round': 1}
    )
    finished = apply_run_end(pipeline, 'completed')
    assert finished['status'] == 'completed'
    assert finished['fast'] is True


def test_fast_pipeline_can_unskip_revise_for_the_single_repair_round():
    pipeline = begin_writing(new_pipeline(), fast=True)
    assert _states(pipeline)['revise'] == 'skipped'
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'draft', 'state': 'completed', 'round': 1}
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'final', 'state': 'completed', 'round': 1}
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'revise', 'state': 'started', 'round': 2}
    )
    assert _states(pipeline)['revise'] == 'running'
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'revise', 'state': 'completed', 'round': 2}
    )
    pipeline, _ = apply_writing_event(
        pipeline, {'role': 'final', 'state': 'completed', 'round': 2}
    )
    finished = apply_run_end(pipeline, 'completed')
    assert finished['status'] == 'completed'
    assert _states(finished)['revise'] == 'completed'


def test_deliverable_outputs_have_labels_and_are_deduplicated():
    rows = outputs_from_deliverables(
        {
            'docx': {
                'name': '通知_定稿.docx',
                'kind': 'docx',
                'artifact_id': 'art-1',
                'path': '/tmp/通知_定稿.docx',
                'size': 1024,
            },
            'audit_xlsx': {
                'name': '合规差异核查表.xlsx',
                'kind': 'xlsx',
                'artifact_id': 'art-2',
            },
            'history_md': {'path': '/tmp/修订历史.md', 'name': '修订历史.md', 'kind': 'md'},
        }
    )
    assert [row['artifact_id'] for row in rows] == ['art-1', 'art-2', '']
    assert rows[0]['label'] == '定稿（Word）'
    pipeline = set_outputs(new_pipeline(), rows + [rows[0]])
    assert len(pipeline['outputs']) == 3
    assert pipeline['outputs'][1]['label'] == '合规差异核查表（Excel）'
    assert pipeline['outputs'][2]['label'] == '修订历史（Markdown）'


def test_legacy_prep_state_can_rebuild_a_pipeline():
    pipeline = pipeline_from_prep(
        {'status': 'awaiting_confirm', 'created_at': '2026-12-21 09:00:00'}
    )
    assert pipeline is not None
    assert pipeline['status'] == 'awaiting_confirm'
    assert _states(pipeline)['interview'] == 'completed'
    assert _states(pipeline)['final'] == 'pending'
    assert pipeline_from_prep(None) is None


def test_role_catalog_contains_eight_entries():
    assert len(PIPELINE_ROLES) == 8


def test_quick_pipeline_skips_all_review_roles_and_prep_plan_evidence():
    pipeline = begin_writing(new_pipeline(), fast=True, quick=True)
    states = _states(pipeline)
    assert pipeline['quick'] is True
    for role in ('initial', 'detailed', 'revise', 'final'):
        assert states[role] == 'skipped', role
    prepped = apply_prep_result(
        new_pipeline(),
        {'status': 'awaiting_confirm', 'task_type': 'write', 'mode': 'quick'},
    )
    prep_states = _states(prepped)
    assert prep_states['interview'] == 'completed'
    assert prep_states['plan'] == 'skipped' and prep_states['evidence'] == 'skipped'
