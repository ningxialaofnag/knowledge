"""A1–A8 writing pipeline state.

The pipeline is stored in ``product_conversations.meta_json.writing_pipeline``
so the writing page can restore the eight-role progress and the final
deliverable list after a refresh.  It is presentation state only: the real
gate/workflow data stays in the writing case and workflow execution records.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

PIPELINE_META_KEY = 'writing_pipeline'
PIPELINE_VERSION = 1

# A1–A3 are the pre-writing roles; A4–A8 are the writing roles.
PIPELINE_ROLES: tuple[tuple[str, str, str, str], ...] = (
    ('A1', 'interview', '需求访谈官', '访谈'),
    ('A2', 'plan', '方案架构师', '方案'),
    ('A3', 'evidence', '证据资料官', '证据'),
    ('A4', 'draft', '起草', '起草'),
    ('A5', 'initial', '结构审', '结构审'),
    ('A6', 'detailed', '事实审', '事实审'),
    ('A7', 'revise', '修订润色', '修订'),
    ('A8', 'final', '终审', '终审'),
)
PREP_ROLE_ORDER = ('interview', 'plan', 'evidence')
WRITING_ROLE_ORDER = ('draft', 'initial', 'detailed', 'revise', 'final')
FAST_SKIP_ROLES = ('initial', 'detailed', 'revise')
QUICK_SKIP_ROLES = ('initial', 'detailed', 'revise', 'final')
ALL_ROLE_ORDER = tuple(role for _stage, role, _label, _short in PIPELINE_ROLES)
ROLE_STAGE_IDS = {role: stage for stage, role, _label, _short in PIPELINE_ROLES}
ROLE_LABELS = {role: label for _stage, role, label, _short in PIPELINE_ROLES}
ROLE_SHORTS = {role: short for _stage, role, _label, short in PIPELINE_ROLES}
PIPELINE_STATES = {'pending', 'running', 'waiting', 'completed', 'failed', 'skipped'}
TASK_PIPELINE_ROLES = {
    'write': ('interview', 'plan', 'evidence', 'draft', 'initial', 'detailed', 'revise', 'final'),
    'revise': ('interview', 'plan', 'draft', 'initial', 'detailed', 'revise', 'final'),
    'review': ('interview', 'initial', 'detailed', 'final'),
    'polish': ('interview', 'revise', 'final'),
}

DELIVERABLE_LABELS = {
    'docx': '定稿（Word）',
    'docx_fallback_md': '定稿（Markdown 回退；Word 生成失败）',
    'audit_xlsx': '合规差异核查表（Excel）',
    'audit_xlsx_fallback_csv': '合规差异核查表（CSV 回退；Excel 生成失败）',
    'pending_md': '待人工确认清单（Markdown）',
    'materials_md': '素材索引清单（Markdown）',
    'history_md': '修订历史（Markdown）',
    'notice': '未通过说明（Markdown）',
    'draft': '未通过稿（Markdown）',
    'review_md': '审校意见（Markdown）',
    'revised_docx': '修改稿（Word）',
    'revised_docx_fallback_md': '修改稿（Markdown 回退；Word 生成失败）',
    'polished_docx': '润色稿（Word）',
    'polished_docx_fallback_md': '润色稿（Markdown 回退；Word 生成失败）',
    'diff_md': '改动对照（Markdown）',
    'original_md': '原稿（Markdown）',
    'task_history_md': '审改记录（Markdown）',
    'task_notice_md': '任务未通过说明（Markdown）',
    'draft_md': '当前稿（Markdown）',
}


def _now() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_int_or_none(value: Any) -> int | None:
    if value is None or value == '':
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _new_role(stage: str, role: str, label: str, short: str) -> dict[str, Any]:
    return {
        'id': stage,
        'role': role,
        'label': label,
        'short': short,
        'state': 'pending',
        'round': 0,
        'elapsed_ms': None,
        'error': '',
    }


def new_pipeline() -> dict[str, Any]:
    return {
        'version': PIPELINE_VERSION,
        # S-533：一次流水线运行的标识。旧会话/旧数据没有该字段时按 '' 读取；
        # 新 run 开始后，带其他 run_id 或缺失 run_id 的旧事件不得再改状态。
        'run_id': '',
        'fast': False,
        'quick': False,
        'task': 'write',
        'status': 'idle',
        'round': 0,
        'started_at': '',
        'updated_at': _now(),
        'roles': [_new_role(*item) for item in PIPELINE_ROLES],
        'outputs': [],
        'case_id': '',
    }


def normalize_pipeline(value: Any) -> dict[str, Any]:
    """Return a complete pipeline, tolerating an old or partial snapshot."""

    result = new_pipeline()
    if not isinstance(value, dict):
        return result
    by_role = {item['role']: item for item in result['roles']}
    incoming = value.get('roles')
    if isinstance(incoming, list):
        for item in incoming:
            if not isinstance(item, dict):
                continue
            role = str(item.get('role') or '')
            target = by_role.get(role)
            if target is None:
                continue
            state = str(item.get('state') or 'pending')
            if state not in PIPELINE_STATES:
                state = 'pending'
            target['state'] = state
            target['round'] = max(0, _as_int(item.get('round'), 0))
            target['elapsed_ms'] = _as_int_or_none(item.get('elapsed_ms'))
            target['error'] = str(item.get('error') or '')[:300]
    result['status'] = str(value.get('status') or 'idle')
    result['fast'] = bool(value.get('fast'))
    result['quick'] = bool(value.get('quick'))
    task = str(value.get('task') or 'write')
    result['task'] = task if task in TASK_PIPELINE_ROLES else 'write'
    result['round'] = max(0, _as_int(value.get('round'), 0))
    result['run_id'] = str(value.get('run_id') or '')
    result['started_at'] = str(value.get('started_at') or '')
    result['updated_at'] = str(value.get('updated_at') or _now())
    result['case_id'] = str(value.get('case_id') or '')
    outputs = value.get('outputs')
    if isinstance(outputs, list):
        result['outputs'] = [dict(item) for item in outputs if isinstance(item, dict)]
    return result


def _role(pipeline: dict[str, Any], role: str) -> dict[str, Any] | None:
    for item in pipeline.get('roles') or []:
        if item.get('role') == role:
            return item
    return None


def set_role_state(
    pipeline: dict[str, Any],
    role: str,
    state: str,
    *,
    round_no: int | None = None,
    elapsed_ms: Any = None,
    error: str = '',
) -> bool:
    item = _role(pipeline, role)
    if item is None:
        return False
    if state not in PIPELINE_STATES:
        return False
    item['state'] = state
    if round_no is not None:
        item['round'] = max(0, _as_int(round_no, 0))
    if elapsed_ms is not None:
        item['elapsed_ms'] = _as_int_or_none(elapsed_ms)
    if error:
        item['error'] = str(error)[:300]
    elif state in ('pending', 'running', 'waiting', 'completed'):
        item['error'] = ''
    pipeline['updated_at'] = _now()
    return True


def _reset_roles(pipeline: dict[str, Any], roles: tuple[str, ...]) -> None:
    for role in roles:
        set_role_state(pipeline, role, 'pending', round_no=0)


def _mark_fast_skipped(pipeline: dict[str, Any]) -> None:
    for role in FAST_SKIP_ROLES:
        set_role_state(pipeline, role, 'skipped', round_no=1)


def _mark_quick_skipped(pipeline: dict[str, Any]) -> None:
    for role in QUICK_SKIP_ROLES:
        set_role_state(pipeline, role, 'skipped', round_no=1)


def _mark_task_skipped(pipeline: dict[str, Any]) -> None:
    task = str(pipeline.get('task') or 'write')
    allowed = set(TASK_PIPELINE_ROLES.get(task, TASK_PIPELINE_ROLES['write']))
    for item in pipeline.get('roles') or []:
        if item.get('role') not in allowed:
            set_role_state(pipeline, str(item.get('role') or ''), 'skipped', round_no=1)


def begin_prep(pipeline: Any, *, fresh: bool, run_id: str = '') -> dict[str, Any]:
    """Start (or resume) the interview/scheme/evidence phase."""

    result = new_pipeline() if fresh else normalize_pipeline(pipeline)
    if run_id:
        result['run_id'] = str(run_id)
    result['fast'] = False
    result['quick'] = False
    result['status'] = 'prepping'
    if not result['started_at']:
        result['started_at'] = _now()
    result['round'] = 0
    result['outputs'] = []
    result['case_id'] = ''
    # A later interview answer invalidates the previous scheme/evidence.
    _reset_roles(result, ('plan', 'evidence', *WRITING_ROLE_ORDER))
    set_role_state(result, 'interview', 'running')
    result['updated_at'] = _now()
    return result


def apply_prep_result(pipeline: Any, view: Any) -> dict[str, Any]:
    """Apply the compact prep status after one prep turn completes."""

    result = normalize_pipeline(pipeline)
    status = str((view or {}).get('status') or '') if isinstance(view, dict) else ''
    if isinstance(view, dict):
        task = str(view.get('task_type') or '')
        if task in TASK_PIPELINE_ROLES:
            result['task'] = task
    task = str(result.get('task') or 'write')
    allowed = set(TASK_PIPELINE_ROLES.get(task, TASK_PIPELINE_ROLES['write']))
    if status == 'awaiting_confirm':
        for role in PREP_ROLE_ORDER:
            if role in ('plan', 'evidence') and str((view or {}).get('mode') or '') == 'quick':
                set_role_state(result, role, 'skipped')
            else:
                set_role_state(result, role, 'completed' if role in allowed else 'skipped')
        _mark_task_skipped(result)
        result['status'] = 'awaiting_confirm'
    elif status == 'planning':
        set_role_state(result, 'interview', 'completed')
        set_role_state(result, 'plan', 'running' if 'plan' in allowed else 'skipped')
        set_role_state(result, 'evidence', 'running' if 'evidence' in allowed else 'skipped')
        result['status'] = 'prepping'
    elif status == 'writing':
        for role in PREP_ROLE_ORDER:
            set_role_state(result, role, 'completed' if role in allowed else 'skipped')
        result['status'] = 'writing'
    elif status == 'failed':
        result['status'] = 'failed'
    elif status == 'completed':
        for role in PREP_ROLE_ORDER:
            set_role_state(result, role, 'completed' if role in allowed else 'skipped')
        result['status'] = 'completed'
    else:
        # Any active interview turn is now waiting for the user's answer.
        if _role(result, 'interview') is not None:
            set_role_state(result, 'interview', 'waiting')
        result['status'] = 'prepping'
    result['updated_at'] = _now()
    return result


def begin_writing(
    pipeline: Any,
    *,
    fast: bool = False,
    quick: bool = False,
    task: str = '',
    run_id: str = '',
) -> dict[str, Any]:
    """Reset the execution half of the pipeline before a run."""

    result = normalize_pipeline(pipeline)
    result['run_id'] = str(run_id or '')
    result['fast'] = bool(fast)
    result['quick'] = bool(quick)
    if task in TASK_PIPELINE_ROLES:
        result['task'] = task
    for role in PREP_ROLE_ORDER:
        allowed = set(TASK_PIPELINE_ROLES.get(str(result.get('task') or 'write'), ()))
        set_role_state(result, role, 'completed' if role in allowed else 'skipped')
    _reset_roles(result, WRITING_ROLE_ORDER)
    if quick:
        _mark_quick_skipped(result)
    elif fast:
        _mark_fast_skipped(result)
    else:
        _mark_task_skipped(result)
    result['status'] = 'writing'
    result['round'] = 1
    result['outputs'] = []
    result['case_id'] = ''
    if not result['started_at']:
        result['started_at'] = _now()
    result['updated_at'] = _now()
    return result


def apply_writing_event(pipeline: Any, event: Any) -> tuple[dict[str, Any], bool]:
    """Apply one role_progress event from the writing workflow."""

    result = normalize_pipeline(pipeline)
    if not isinstance(event, dict):
        return result, False
    event_run_id = str(event.get('run_id') or '')
    current_run_id = str(result.get('run_id') or '')
    if current_run_id:
        # 当前 run 已确定：缺 run_id 的旧格式事件、其他 run 的迟到/过期事件
        # 一律拒绝，不得归零轮次、改角色状态或清空输出物。
        if event_run_id != current_run_id:
            return result, False
    elif event_run_id:
        # 旧数据（run_id 为空）第一次收到带 run_id 的事件时向前兼容地采纳它。
        result['run_id'] = event_run_id
    role = str(event.get('role') or '')
    if role not in WRITING_ROLE_ORDER:
        return result, False
    state = str(event.get('state') or '')
    if state == 'started':
        state = 'running'
    if state not in PIPELINE_STATES:
        return result, False
    round_no = _as_int_or_none(event.get('round'))
    if role == 'draft' and state == 'running':
        # A new draft starts a new bounded round.  Clear any stale states and
        # outputs from the previous round before showing the new progress.
        target_round = round_no if round_no and round_no > 0 else max(1, _as_int(result.get('round'), 1))
        result['round'] = target_round
        _reset_roles(result, WRITING_ROLE_ORDER)
        if result.get('quick'):
            _mark_quick_skipped(result)
        elif result.get('fast'):
            _mark_fast_skipped(result)
        else:
            _mark_task_skipped(result)
        result['outputs'] = []
        result['case_id'] = ''
    elif round_no and round_no > _as_int(result.get('round'), 0):
        result['round'] = round_no
    set_role_state(
        result,
        role,
        state,
        round_no=round_no if round_no else None,
        elapsed_ms=event.get('elapsed_ms'),
        error=str(event.get('error') or ''),
    )
    if state == 'running':
        result['status'] = 'writing'
    result['updated_at'] = _now()
    return result, True


def all_roles_completed(pipeline: dict[str, Any]) -> bool:
    roles = pipeline.get('roles') or []
    if not roles:
        return False
    accepted = (
        {'completed', 'skipped'}
        if pipeline.get('fast') or str(pipeline.get('task') or 'write') != 'write'
        else {'completed'}
    )
    return all(item.get('state') in accepted for item in roles)


def apply_run_end(pipeline: Any, status: str, *, run_id: str | None = None) -> dict[str, Any]:
    result = normalize_pipeline(pipeline)
    if run_id:
        current_run_id = str(result.get('run_id') or '')
        if current_run_id and current_run_id != str(run_id):
            return result
        if not current_run_id:
            result['run_id'] = str(run_id)
    status = str(status or '').lower()
    if status in ('failed', 'error', 'cancelled'):
        for item in result.get('roles') or []:
            if item.get('state') == 'running':
                item['state'] = 'failed'
        result['status'] = 'failed'
    elif status == 'completed':
        result['status'] = 'completed' if all_roles_completed(result) else 'ended'
    elif all_roles_completed(result):
        result['status'] = 'completed'
    result['updated_at'] = _now()
    return result


def set_outputs(
    pipeline: Any, outputs: Any, *, case_id: str = '', run_id: str | None = None
) -> dict[str, Any]:
    result = normalize_pipeline(pipeline)
    if run_id:
        current_run_id = str(result.get('run_id') or '')
        if current_run_id and current_run_id != str(run_id):
            return result
        if not current_run_id:
            result['run_id'] = str(run_id)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in outputs or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get('artifact_id') or item.get('path') or item.get('name') or '')
        if not key or key in seen:
            continue
        seen.add(key)
        name = str(item.get('name') or '')
        kind = str(item.get('kind') or '').lower()
        label = str(item.get('label') or DELIVERABLE_LABELS.get(str(item.get('key') or ''), ''))
        rows.append(
            {
                'key': str(item.get('key') or ''),
                'label': label,
                'name': name,
                'kind': kind,
                'artifact_id': str(item.get('artifact_id') or ''),
                'path': str(item.get('path') or ''),
                'size': _as_int_or_none(item.get('size')),
                'sha256': str(item.get('sha256') or ''),
            }
        )
    result['outputs'] = rows
    if case_id:
        result['case_id'] = str(case_id)
    result['updated_at'] = _now()
    return result


def outputs_from_deliverables(deliverables: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not isinstance(deliverables, dict):
        return rows
    for key, item in deliverables.items():
        if not isinstance(item, dict):
            continue
        artifact_id = str(item.get('artifact_id') or '')
        path = str(item.get('path') or '')
        if not artifact_id and not path:
            continue
        name = str(item.get('name') or '')
        kind = str(item.get('kind') or '').lower()
        rows.append(
            {
                'key': str(key or ''),
                'label': DELIVERABLE_LABELS.get(str(key or ''), ''),
                'name': name,
                'kind': kind,
                'artifact_id': artifact_id,
                'path': path,
                'size': item.get('size'),
                'sha256': str(item.get('sha256') or ''),
            }
        )
    return rows


def pipeline_from_prep(prep_state: Any, outputs: Any = None) -> dict[str, Any] | None:
    """Best-effort pipeline for an older conversation with only prep state."""

    if not isinstance(prep_state, dict) or not prep_state:
        return None
    result = new_pipeline()
    result['started_at'] = str(prep_state.get('created_at') or '')
    status = str(prep_state.get('status') or '')
    for role in PREP_ROLE_ORDER:
        set_role_state(result, role, 'completed')
    if status == 'interviewing':
        set_role_state(result, 'interview', 'waiting')
        result['status'] = 'prepping'
    elif status == 'planning':
        set_role_state(result, 'plan', 'running')
        set_role_state(result, 'evidence', 'running')
        result['status'] = 'prepping'
    elif status == 'awaiting_confirm':
        result['status'] = 'awaiting_confirm'
    elif status == 'writing':
        result['status'] = 'writing'
    elif status == 'completed':
        result['status'] = 'completed'
    elif status == 'failed':
        result['status'] = 'failed'
    else:
        result['status'] = 'prepping'
    if outputs:
        result = set_outputs(result, outputs)
    return result


__all__ = [
    'ALL_ROLE_ORDER',
    'DELIVERABLE_LABELS',
    'PIPELINE_META_KEY',
    'PIPELINE_ROLES',
    'PIPELINE_STATES',
    'PREP_ROLE_ORDER',
    'ROLE_LABELS',
    'ROLE_SHORTS',
    'ROLE_STAGE_IDS',
    'WRITING_ROLE_ORDER',
    'all_roles_completed',
    'apply_prep_result',
    'apply_run_end',
    'apply_writing_event',
    'begin_prep',
    'begin_writing',
    'new_pipeline',
    'normalize_pipeline',
    'outputs_from_deliverables',
    'pipeline_from_prep',
    'set_outputs',
    'set_role_state',
]
