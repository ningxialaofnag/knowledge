"""T3-4：写作角色的插件工具授权、角色收敛与运行前快照。

本模块只做确定性计算，不执行工具、不改写作骨架：

- 写作授权来自产品设置 ``writing_tool_grants_json``（{插件 id: [工具名, ...]}），
  与对话助手挂在 Agent config 里的 ``allowed_tools`` 完全分开；
- 只有 A3/A4/A5/A6/A7 可按角色开放插件工具，A1/A2/A8 一律不开放；
- 工具必须由本次 ``route_plan`` 中选中技能包声明（``requires_tools``），
  且插件已安装、已启用、权限已确认、写作已授权、运行时实际存在；
- 基础只读集来自角色当前配置，插件工具只是并集追加，不替换、不降级；
- 未声明的工具不授权；缺工具保留拒绝原因与可操作提示，交 T3-6 统一呈现。
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)

ROLE_STAGE = {
    'interview': 'A1',
    'plan': 'A2',
    'evidence': 'A3',
    'draft': 'A4',
    'initial': 'A5',
    'detailed': 'A6',
    'revise': 'A7',
    'final': 'A8',
}
STAGE_ROLE = {stage: role for role, stage in ROLE_STAGE.items()}
PLUGIN_ROLE_STAGES = frozenset({'A3', 'A4', 'A5', 'A6', 'A7'})
BLOCKED_ROLE_STAGES = frozenset({'A1', 'A2', 'A8'})
ROLE_STAGE_LABELS = {
    'A1': '需求访谈官',
    'A2': '方案架构师',
    'A3': '证据资料官',
    'A4': '起草',
    'A5': '结构审',
    'A6': '事实审',
    'A7': '修订',
    'A8': '终审',
}


def text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = str(item or '').strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def normalize_grants(value: Any) -> dict[str, list[str]]:
    """归一写作授权；保存时按插件记录工具名，不接受空插件 id 或空工具。"""

    if not isinstance(value, dict):
        return {}
    out: dict[str, list[str]] = {}
    for plugin_id, tools in value.items():
        pid = str(plugin_id or '').strip()
        if not pid or '/' not in pid:
            continue
        cleaned = text_list(tools)
        if cleaned:
            out[pid] = sorted(set(cleaned))
    return out


def _catalog_record(catalog: Any, wanted: Any) -> dict[str, Any] | None:
    if not isinstance(catalog, dict):
        return None
    key = str(wanted or '').strip()
    if not key:
        return None
    for name, record in catalog.items():
        if not isinstance(record, dict):
            continue
        values = {
            str(name).lower(),
            str(record.get('id') or '').lower(),
            str(record.get('name') or '').lower(),
            str(record.get('legacy_id') or '').lower(),
        }
        values.update(str(alias).lower() for alias in record.get('aliases') or [])
        if key.lower() in values:
            return record
    return None


def role_required_tools(
    route_plan: Any,
    stage: str,
    catalog: dict[str, Any] | None = None,
) -> list[str]:
    """读取已确认路由中该角色需要声明的工具。

    新计划逐包携带 ``requires_tools`` 与角色列表；老计划没有逐包字段时，
    退回聚合的 ``tools_needed``，保持向后兼容。``catalog`` 只用于补读
    旧计划中缺失的声明，不改变技能包选择。
    """

    plan = route_plan if isinstance(route_plan, dict) else {}
    skills = [row for row in plan.get('skills') or [] if isinstance(row, dict)]
    if not skills:
        return text_list(plan.get('tools_needed'))
    per_skill = any('requires_tools' in row for row in skills)
    out: list[str] = []
    seen: set[str] = set()
    for row in skills:
        tools = text_list(row.get('requires_tools'))
        roles = text_list(row.get('roles'))
        if 'requires_tools' not in row and catalog is not None:
            record = _catalog_record(catalog, row.get('id'))
            if record:
                tools = text_list(record.get('requires_tools'))
                if not roles:
                    roles = text_list(record.get('roles'))
        if not tools:
            continue
        if roles and stage not in roles:
            continue
        for tool in tools:
            if tool not in seen:
                seen.add(tool)
                out.append(tool)
    if not per_skill and not out:
        return text_list(plan.get('tools_needed'))
    return out


def _plugin_index(plugins: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for plugin_id in sorted(plugins):
        state = plugins.get(plugin_id) or {}
        for tool in text_list(state.get('tools')):
            index.setdefault(tool, []).append(plugin_id)
    return index


def _deny(
    tool: str,
    reason: str,
    message: str,
    fix: str,
    **extra: Any,
) -> dict[str, Any]:
    row = {'tool': tool, 'reason': reason, 'message': message, 'fix': fix}
    row.update(extra)
    return row


def role_tool_plan(
    role: str,
    base_tools: Any,
    route_plan: Any,
    plugin_snapshot: Any,
    *,
    stage: str | None = None,
    host_tool_names: Any = (),
    role_host_allowed: Any = None,
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """计算一个角色本次可用的工具集合与拒绝原因（纯函数，便于回归）。"""

    role = str(role or '')
    stage = str(stage or ROLE_STAGE.get(role) or '')
    snapshot = plugin_snapshot if isinstance(plugin_snapshot, dict) else {}
    grants = normalize_grants(snapshot.get('grants'))
    plugins = {
        str(plugin_id): dict(state)
        for plugin_id, state in (snapshot.get('plugins') or {}).items()
        if isinstance(state, dict)
    }
    runtime = snapshot.get('runtime') if isinstance(snapshot.get('runtime'), dict) else {}
    base = text_list(base_tools)
    host_names = set(text_list(host_tool_names))
    allowed_host = (
        set(text_list(role_host_allowed))
        if role_host_allowed is not None
        else set(base)
    )
    required = role_required_tools(route_plan, stage, catalog)
    index = _plugin_index(plugins)
    plugin_allowed: list[str] = []
    satisfied: list[dict[str, Any]] = []
    denied: list[dict[str, Any]] = []
    plugin_meta: dict[str, dict[str, Any]] = {}

    for tool in required:
        if tool in base:
            satisfied.append({'tool': tool, 'source': 'base'})
            continue
        if tool in host_names:
            if tool in allowed_host:
                denied.append(
                    _deny(
                        tool,
                        'host_not_selected',
                        f'角色 {stage} 本次基础工具里没有内置工具「{tool}」',
                        '到系统设置→智能写作→角色工具中启用该只读工具后重试',
                    )
                )
            else:
                denied.append(
                    _deny(
                        tool,
                        'host_role_blocked',
                        f'内置工具「{tool}」不在角色 {stage} 的只读白名单里',
                        '写作角色只能使用内置只读工具，不能越权调用写文件或改动知识库',
                    )
                )
            continue
        if stage not in PLUGIN_ROLE_STAGES:
            denied.append(
                _deny(
                    tool,
                    'role_blocked',
                    f'{stage}（{ROLE_STAGE_LABELS.get(stage, stage)}）不开放插件工具',
                    'A1/A2/A8 只使用内置只读工具；插件工具仅 A3–A7 可按写作授权使用',
                )
            )
            continue
        candidates = list(index.get(tool) or [])
        grant_candidates = [
            plugin_id for plugin_id in sorted(grants) if tool in grants.get(plugin_id, [])
        ]
        eligible: list[str] = []
        reasons: dict[str, str] = {}
        for plugin_id in candidates:
            state = plugins.get(plugin_id) or {}
            if not state.get('installed', True):
                reasons[plugin_id] = 'plugin_not_installed'
            elif not state.get('enabled'):
                reasons[plugin_id] = 'plugin_disabled'
            elif state.get('permission_pending'):
                reasons[plugin_id] = 'permission_pending'
            elif plugin_id not in grants or tool not in grants.get(plugin_id, []):
                reasons[plugin_id] = 'not_authorized'
            else:
                eligible.append(plugin_id)
        if len(eligible) == 1:
            plugin_id = eligible[0]
            plugin_allowed.append(tool)
            satisfied.append({'tool': tool, 'source': 'plugin', 'plugin_id': plugin_id})
            state = plugins.get(plugin_id) or {}
            plugin_meta[plugin_id] = {
                'tools': text_list(state.get('tools')),
                'version': str(state.get('version') or ''),
                'digest': str(state.get('digest') or ''),
            }
            continue
        if len(eligible) > 1:
            denied.append(
                _deny(
                    tool,
                    'ambiguous_plugin',
                    f'多个已授权插件的工具都叫「{tool}」，无法唯一确定实现',
                    f'到扩展中心只保留一个提供该工具的插件的写作授权：{eligible}',
                    plugins=eligible,
                )
            )
            continue
        if candidates:
            # 同一工具由多个插件提供时，给出最主要的阻塞原因与全部候选。
            priority = ('plugin_disabled', 'permission_pending', 'not_authorized', 'plugin_not_installed')
            chosen = ''
            for reason in priority:
                if reason in reasons.values():
                    chosen = reason
                    break
            chosen = chosen or next(iter(reasons.values()), 'not_installed')
            message, fix = _plugin_reason_text(chosen, tool, sorted(reasons))
            denied.append(
                _deny(tool, chosen, message, fix, plugins=sorted(reasons))
            )
            continue
        if grant_candidates:
            denied.append(
                _deny(
                    tool,
                    'plugin_not_installed',
                    f'工具「{tool}」的插件没有安装或运行时不可见：{grant_candidates}',
                    '到扩展中心确认插件已安装并启用；运行时未连接时稍后重试',
                    plugins=grant_candidates,
                )
            )
            continue
        if 'connected' in runtime and not runtime.get('connected'):
            denied.append(
                _deny(
                    tool,
                    'plugin_runtime_unavailable',
                    f'插件运行时未连接，无法确认工具「{tool}」',
                    '到扩展中心确认插件运行时已连接后重试',
                )
            )
        else:
            denied.append(
                _deny(
                    tool,
                    'plugin_not_installed',
                    f'没有找到提供工具「{tool}」的已安装插件',
                    '到扩展中心安装并启用声明该工具的插件，再开启写作授权',
                )
            )

    allowed = text_list([*base, *plugin_allowed])
    return {
        'role': role,
        'stage': stage,
        'label': ROLE_STAGE_LABELS.get(stage, stage),
        'blocked': stage in BLOCKED_ROLE_STAGES,
        'base': base,
        'required': required,
        'plugin': text_list(plugin_allowed),
        'allowed': allowed,
        'satisfied': satisfied,
        'denied': denied,
        'plugins': plugin_meta,
    }


def _plugin_reason_text(reason: str, tool: str, plugins: list[str]) -> tuple[str, str]:
    joined = '、'.join(plugins) or '未知插件'
    if reason == 'plugin_disabled':
        return (
            f'工具「{tool}」所属插件未启用：{joined}',
            '到扩展中心启用该插件后重试',
        )
    if reason == 'permission_pending':
        return (
            f'工具「{tool}」所属插件权限尚未确认：{joined}',
            '到扩展中心确认插件声明的权限后再开启写作授权',
        )
    if reason == 'not_authorized':
        return (
            f'插件 {joined} 还没有授权给写作角色使用工具「{tool}」',
            '到扩展中心→插件与技能→写作授权开启（与对话助手挂接分开）',
        )
    if reason == 'plugin_not_installed':
        return (
            f'工具「{tool}」所属插件尚未安装：{joined}',
            '到扩展中心安装该插件后重试',
        )
    return (f'工具「{tool}」当前不可用：{joined}', '到扩展中心检查插件状态')


async def plugin_runtime_snapshot(ap: Any) -> dict[str, Any]:
    """读取当前写作授权与插件运行态；失败时不授予任何插件工具。"""

    grants: dict[str, list[str]] = {}
    try:
        from .settings.store import ProductSettingsStore

        store = getattr(ap, 'product_settings', None)
        if store is None:
            store = ProductSettingsStore(ap)
        values = await store.values()
        grants = normalize_grants(values.get('writing_tool_grants_json'))
    except Exception as exc:  # noqa: BLE001 - 设置读取失败按未授权处理
        logger.warning('读取写作工具授权失败：%s', exc)

    plugins: dict[str, dict[str, Any]] = {}
    runtime: dict[str, Any] = {'enabled': False, 'connected': False}
    try:
        from ..api.application.plugin_permissions import permission_status
        from .extensions import ExtensionCenter
    except Exception as exc:  # noqa: BLE001 - 测试替身或缺依赖时不开放插件
        logger.warning('加载插件扩展中心失败：%s', exc)
        return {'grants': grants, 'plugins': plugins, 'runtime': runtime}
    try:
        center = getattr(ap, 'product_extensions', None)
        if center is None:
            center = ExtensionCenter(ap)
            ap.product_extensions = center
        runtime = dict(center._runtime())
        rows = await center.plugins()
        for row in rows:
            if not isinstance(row, dict):
                continue
            plugin_id = str(row.get('id') or '')
            if not plugin_id:
                continue
            enabled = bool(row.get('enabled')) and not bool(row.get('tombstone'))
            pending = not enabled or bool(row.get('permission_pending'))
            if enabled and not pending:
                try:
                    author, _, name = plugin_id.partition('/')
                    setting = await center._setting(author, name)
                    if setting is not None:
                        pending = bool(permission_status(ap, setting).get('pending_confirmation'))
                except Exception as exc:  # noqa: BLE001 - 无法确认时视为待确认
                    logger.warning('读取插件权限状态失败（%s）：%s', plugin_id, exc)
                    pending = True
            tools = sorted(set(text_list(row.get('tools'))))
            version = str(row.get('version') or '')
            digest = hashlib.sha256(f'{version}\n{chr(10).join(tools)}'.encode()).hexdigest()[:16]
            plugins[plugin_id] = {
                'installed': True,
                'enabled': enabled,
                'permission_pending': pending,
                'tools': tools,
                'version': version,
                'digest': f'sha256:{digest}',
            }
    except Exception as exc:  # noqa: BLE001 - 运行态读取失败按不可用处理
        logger.warning('读取插件运行态失败：%s', exc)
    return {'grants': grants, 'plugins': plugins, 'runtime': runtime}


def required_tools_for_roles(
    route_plan: Any,
    roles: list[str],
    catalog: dict[str, Any] | None = None,
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for role in roles:
        for tool in role_required_tools(route_plan, ROLE_STAGE.get(role, ''), catalog):
            if tool not in seen:
                seen.add(tool)
                out.append(tool)
    return out


def build_tool_snapshot(
    role_plans: dict[str, dict[str, Any]],
    route_plan: Any,
    plugin_snapshot: Any,
    skill_rows: Any = None,
    *,
    conversation_id: str = '',
) -> dict[str, Any]:
    """生成可写入 case 与 prep 的运行前工具快照。"""

    snapshot = plugin_snapshot if isinstance(plugin_snapshot, dict) else {}
    skills = []
    for row in skill_rows or []:
        if not isinstance(row, dict):
            continue
        skills.append(
            {
                'id': str(row.get('id') or ''),
                'role': str(row.get('role') or ''),
                'revision': str(row.get('revision') or ''),
                'digest': str(row.get('digest') or ''),
                'roles': text_list(row.get('roles')),
                'requires_tools': text_list(row.get('requires_tools')),
            }
        )
    denied = []
    for role, plan in role_plans.items():
        for row in (plan or {}).get('denied') or []:
            denied.append({**row, 'role': role, 'stage': (plan or {}).get('stage') or ''})
    return {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'conversation_id': conversation_id,
        'policy': {
            'plugin_stages': sorted(PLUGIN_ROLE_STAGES),
            'blocked_stages': sorted(BLOCKED_ROLE_STAGES),
        },
        'roles': role_plans,
        'plugin_grants': normalize_grants(snapshot.get('grants')),
        'plugins': {
            str(key): {
                'installed': bool((value or {}).get('installed', True)),
                'enabled': bool((value or {}).get('enabled')),
                'permission_pending': bool((value or {}).get('permission_pending')),
                'tools': text_list((value or {}).get('tools')),
                'version': str((value or {}).get('version') or ''),
                'digest': str((value or {}).get('digest') or ''),
            }
            for key, value in (snapshot.get('plugins') or {}).items()
            if isinstance(value, dict)
        },
        'runtime': dict(snapshot.get('runtime') or {}),
        'skills': skills,
        'route_tools_needed': text_list(
            (route_plan or {}).get('tools_needed') if isinstance(route_plan, dict) else None
        ),
        'denied': denied,
    }


__all__ = [
    'BLOCKED_ROLE_STAGES',
    'PLUGIN_ROLE_STAGES',
    'ROLE_STAGE',
    'ROLE_STAGE_LABELS',
    'STAGE_ROLE',
    'build_tool_snapshot',
    'normalize_grants',
    'plugin_runtime_snapshot',
    'required_tools_for_roles',
    'role_required_tools',
    'role_tool_plan',
    'text_list',
]
