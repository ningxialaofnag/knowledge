"""T3-6：写作开始前的缺包/缺工具/缺权限检查与可操作提示。

本模块只做确定性汇总，不改主链路：

- 技能包在运行前被删除/停用时，按快照的 ``missing`` 给出安装/启用入口；
- 写作角色声明了 ``requires_tools`` 但角色没有该工具、插件未安装/未启用/
  权限待确认/未授权/运行时不可达时，汇总拒绝原因并给出设置入口；
- 只有非阻断项（例如旧版本不可用后已按当前版本继续）不拦本次写作；
- 真正的缺能力必须在调用模型前停下，不能“看起来在写”。
"""

from __future__ import annotations

from typing import Any

from .writing_tools import ROLE_STAGE_LABELS

SETTINGS_EXT_URL = '/?page=settings#agent_ext'
SETTINGS_FLOW_URL = '/?page=settings#agent_flow'

_PLUGIN_REASONS = frozenset(
    {
        'plugin_not_installed',
        'plugin_disabled',
        'permission_pending',
        'not_authorized',
        'ambiguous_plugin',
        'plugin_runtime_unavailable',
        'role_blocked',
    }
)
_HOST_REASONS = frozenset({'host_not_selected', 'host_role_blocked'})


def _action(label: str, url: str) -> dict[str, str]:
    return {'label': label, 'url': url, 'target': '_parent'}


def _skill_action(kind: str) -> dict[str, str]:
    if kind == 'disabled':
        return _action('去启用技能', SETTINGS_EXT_URL)
    return _action('去安装技能', SETTINGS_EXT_URL)


def skill_issues(rows: Any) -> list[dict[str, Any]]:
    """把技能快照的 ``missing`` 行转成面向用户的提示与入口。"""

    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        skill_id = str(row.get('id') or '').strip()
        kind = str(row.get('kind') or '').strip()
        if not skill_id:
            continue
        key = (skill_id, kind)
        if key in seen:
            continue
        seen.add(key)
        role = str(row.get('role') or '').strip()
        if kind == 'revision_unavailable':
            message = (
                f'技能包「{skill_id}」的计划版本已不可用，'
                '本次已按目录中的当前版本继续。'
            )
            blocking = False
            action = None
            fix = ''
        elif kind == 'disabled':
            message = f'技能包「{skill_id}」已停用，本次不会注入。'
            blocking = True
            action = _skill_action(kind)
            fix = '到 系统设置 → 插件与技能 启用该技能后重试。'
        elif kind == 'missing':
            message = f'技能包「{skill_id}」已不在当前目录（未安装、被移除或不再是可用包）。'
            blocking = True
            action = _skill_action(kind)
            fix = '到 系统设置 → 插件与技能 安装该技能后重试。'
        else:
            message = f'技能包「{skill_id}」当前不可用：{row.get("reason") or kind or "未知原因"}'
            blocking = True
            action = _action('去插件与技能', SETTINGS_EXT_URL)
            fix = '到 系统设置 → 插件与技能 检查该技能后重试。'
        out.append(
            {
                'kind': 'skill',
                'blocking': blocking,
                'skill_id': skill_id,
                'role': role,
                'code': kind or 'skill_unavailable',
                'message': message,
                'fix': fix,
                'action': action,
            }
        )
    return out


def _tool_action(reason: str) -> dict[str, str]:
    if reason in _HOST_REASONS:
        return _action('去流程与角色', SETTINGS_FLOW_URL)
    return _action('去插件与技能', SETTINGS_EXT_URL)


def tool_issues(snapshot: Any) -> list[dict[str, Any]]:
    """把运行前工具快照中的拒绝项转成面向用户的提示与入口。"""

    if not isinstance(snapshot, dict):
        return []
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    rows = []
    for row in snapshot.get('denied') or []:
        if isinstance(row, dict):
            rows.append(row)
    for role, plan in (snapshot.get('roles') or {}).items():
        if not isinstance(plan, dict):
            continue
        stage = str(plan.get('stage') or '').strip()
        for row in plan.get('denied') or []:
            if isinstance(row, dict):
                rows.append(
                    {
                        **row,
                        'role': row.get('role') or role,
                        'stage': row.get('stage') or stage,
                    }
                )
    for row in rows:
        tool = str(row.get('tool') or '').strip()
        reason = str(row.get('reason') or '').strip() or 'tool_unavailable'
        stage = str(row.get('stage') or '').strip()
        if not tool:
            continue
        key = (stage, tool, reason)
        if key in seen:
            continue
        seen.add(key)
        label = ROLE_STAGE_LABELS.get(stage, stage)
        base_message = str(row.get('message') or f'工具「{tool}」当前不可用。').strip()
        if stage:
            message = f'{stage}（{label}）：{base_message}'
        else:
            message = base_message
        out.append(
            {
                'kind': 'tool',
                'blocking': True,
                'tool': tool,
                'stage': stage,
                'role': str(row.get('role') or ''),
                'code': reason,
                'message': message,
                'fix': str(row.get('fix') or '到系统设置检查写作工具后重试。'),
                'action': _tool_action(reason),
            }
        )
    error = str(snapshot.get('error') or '').strip()
    if error:
        out.append(
            {
                'kind': 'tool',
                'blocking': True,
                'tool': '',
                'stage': '',
                'role': '',
                'code': 'tool_preparation_error',
                'message': f'无法确认本次写作所需工具：{error}',
                'fix': '到 系统设置 → 插件与技能 检查插件运行时后重试。',
                'action': _action('去插件与技能', SETTINGS_EXT_URL),
            }
        )
    return out


def build_readiness(
    *,
    tool_snapshot: Any = None,
    skill_missing: Any = None,
) -> dict[str, Any]:
    """汇总技能与工具问题；``blocking`` 为真时调用方必须在模型运行前停下。"""

    issues = [*skill_issues(skill_missing), *tool_issues(tool_snapshot)]
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for issue in issues:
        key = (
            str(issue.get('kind') or ''),
            str(issue.get('skill_id') or ''),
            str(issue.get('tool') or ''),
            str(issue.get('code') or ''),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(issue)
    blocking = [row for row in deduped if row.get('blocking')]
    warnings = [row for row in deduped if not row.get('blocking')]
    summary = ''
    if blocking:
        details = '；'.join(str(row.get('message') or '') for row in blocking[:3])
        if len(blocking) > 3:
            details += f'；另有 {len(blocking) - 3} 项'
        summary = f'本轮写作有 {len(blocking)} 项能力未就绪：{details}。请按提示处理后再开始。'
    title = '还不能开始写作' if blocking else ('需要留意' if warnings else '')
    return {
        'ok': not blocking,
        'blocking': bool(blocking),
        'status': 'blocking' if blocking else ('warning' if warnings else 'ready'),
        'title': title,
        'summary': summary,
        'issues': deduped,
        'blocking_count': len(blocking),
        'warning_count': len(warnings),
    }


__all__ = [
    'SETTINGS_EXT_URL',
    'SETTINGS_FLOW_URL',
    'build_readiness',
    'skill_issues',
    'tool_issues',
]
