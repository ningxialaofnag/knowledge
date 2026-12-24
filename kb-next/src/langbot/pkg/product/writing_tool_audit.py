"""T3-4：写作角色使用插件工具的上下文与审计落盘。

两层职责：

- 一个进程内 ContextVar 标记“当前正在运行哪个写作角色”，由写前 A3 调用、
  写作 Workflow 的 run_agent 和并发双审设置/清理；
- 工具调用实际发生时，由 ``ToolManager`` 在插件分支调用
  ``record_plugin_tool_call``，把结果写进 ``kbx_audit_log``（复用现有表）。
"""

from __future__ import annotations

import contextlib
import contextvars
import logging
from typing import Any

logger = logging.getLogger(__name__)

_CONTEXT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    'writing_tool_audit_context', default=None
)


@contextlib.contextmanager
def writing_tool_context(payload: dict[str, Any] | None):
    token = _CONTEXT.set(dict(payload) if payload else None)
    try:
        yield
    finally:
        _CONTEXT.reset(token)


def current_writing_tool_context() -> dict[str, Any] | None:
    value = _CONTEXT.get()
    return dict(value) if isinstance(value, dict) else None


def _scope(execution_context: Any) -> tuple[str, str]:
    workspace = str(getattr(execution_context, 'workspace_uuid', '') or '').strip()
    instance = str(getattr(execution_context, 'instance_uuid', '') or '').strip()
    if not workspace or not instance:
        try:
            from ...utils import constants

            instance = instance or str(constants.instance_id or '')
        except Exception:  # noqa: BLE001 - 测试替身没有 constants 时保持空
            instance = instance or ''
    return workspace, instance


def record_audit(
    ap: Any,
    execution_context: Any,
    *,
    action: str,
    target: str,
    detail: dict[str, Any],
    result: str,
    run_id: str = '',
) -> None:
    """追加一条 kbx 审计；失败只记日志，不阻断写作或工具调用。"""

    workspace, instance = _scope(execution_context)
    if not workspace or not instance:
        return
    try:
        from .skill_install import _default_db_path
        from .skill_meta import SkillMetaStore, SkillScope

        store = SkillMetaStore(_default_db_path(), SkillScope(workspace, instance))
        store.ensure_schema()
        store.record_audit(
            actor='product_writing',
            action=action,
            target=target,
            detail=detail,
            result=result,
            run_id=run_id,
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败不能改变业务结果
        logger.warning('写作工具审计写入失败（%s / %s）：%s', action, target, exc)


def record_plugin_tool_call(
    ap: Any,
    execution_context: Any,
    *,
    tool_name: str,
    plugin_id: str = '',
    outcome: str = 'ok',
    error: str = '',
    duration_ms: int = 0,
) -> None:
    """插件工具调用实际发生后的审计；没有写作上下文时不写。"""

    context = current_writing_tool_context()
    if not context:
        return
    role = str(context.get('role') or '')
    stage = str(context.get('role_stage') or '')
    run_id = str(context.get('run_id') or '')
    detail = {
        'role': role,
        'role_stage': stage,
        'plugin_id': str(plugin_id or ''),
        'case_id': str(context.get('case_id') or ''),
        'conversation_id': str(context.get('conversation_id') or ''),
        'duration_ms': int(duration_ms or 0),
    }
    if error:
        detail['error'] = str(error)[:500]
    record_audit(
        ap,
        execution_context,
        action='writing.tool.call',
        target=str(tool_name or ''),
        detail=detail,
        result=str(outcome or ('error' if error else 'ok')),
        run_id=run_id,
    )


def record_tool_plan(
    ap: Any,
    execution_context: Any,
    role_plans: dict[str, dict[str, Any]],
    *,
    run_id: str = '',
    case_id: str = '',
    conversation_id: str = '',
) -> None:
    """把角色工具的授予与拒绝决策写入审计，便于解释“为什么没有工具”。"""

    for role, plan in (role_plans or {}).items():
        if not isinstance(plan, dict):
            continue
        stage = str(plan.get('stage') or '')
        for row in plan.get('satisfied') or []:
            if not isinstance(row, dict) or row.get('source') != 'plugin':
                continue
            record_audit(
                ap,
                execution_context,
                action='writing.tool.granted',
                target=str(row.get('tool') or ''),
                detail={
                    'role': role,
                    'role_stage': stage,
                    'plugin_id': str(row.get('plugin_id') or ''),
                    'case_id': case_id,
                    'conversation_id': conversation_id,
                },
                result='ok',
                run_id=run_id,
            )
        for row in plan.get('denied') or []:
            if not isinstance(row, dict):
                continue
            record_audit(
                ap,
                execution_context,
                action='writing.tool.denied',
                target=str(row.get('tool') or ''),
                detail={
                    'role': role,
                    'role_stage': stage,
                    'reason': str(row.get('reason') or ''),
                    'message': str(row.get('message') or ''),
                    'fix': str(row.get('fix') or ''),
                    'plugins': row.get('plugins') or [],
                    'case_id': case_id,
                    'conversation_id': conversation_id,
                },
                result='denied',
                run_id=run_id,
            )


__all__ = [
    'current_writing_tool_context',
    'record_audit',
    'record_plugin_tool_call',
    'record_tool_plan',
    'writing_tool_context',
]
