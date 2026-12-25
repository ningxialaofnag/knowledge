"""产品设置 API：流程与角色（第 17B 步）。

只暴露固定写作流程的 5 个角色和最近运行记录；不提供节点编辑、增删、分支或
触发器。角色写操作复用 ``ProductWritingService.update_role``，骨架校验仍在服务层。
"""

from __future__ import annotations

import json
from pathlib import Path

from quart import jsonify, request

from ..labels import (
    CASE_STATUS_LABELS,
    DELIVERABLE_LABELS,
    FAILURE_STAGE_LABELS,
    PREP_ROLE_LABELS,
    ROLE_GROUP_LABELS,
    ROLE_LABELS,
    RUN_STATUS_LABELS,
    TOOL_LABELS,
)
from ..models import ProductModelService
from ..writing import ROLE_ALLOWED_TOOLS, ROLE_ORDER, ProductWritingError
from ..writing_prep import PREP_ALLOWED_TOOLS, PREP_ROLE_ORDER, ProductWritingPrepError
from .audit import record as audit_record
from .store import ProductSettingsStore

ROUTE_EXTENSION = 'product_workflow_settings_routes'
_ROLE_FIELDS = ('instructions', 'model_uuid', 'tools', 'timeout_seconds')
_ROLE_BODY_KEYS = frozenset(('role', *_ROLE_FIELDS))


def _error(message: str, status: int = 400):
    return jsonify({'ok': False, 'error': message}), status


def _writing(ap):
    writing = getattr(ap, 'product_writing', None)
    if writing is None:
        raise RuntimeError('写作服务尚未就绪')
    return writing


def _recent_cases(root: Path, limit: int = 10) -> list[dict]:
    if not root.is_dir():
        return []
    rows = []
    try:
        files = sorted(root.glob('*.json'), key=lambda item: item.stat().st_mtime, reverse=True)
    except OSError:
        return []
    for path in files[:limit]:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        deliverables = data.get('deliverables') if isinstance(data.get('deliverables'), dict) else {}
        rows.append(
            {
                'case_id': str(data.get('case_id') or path.stem),
                'title': str(data.get('task_text') or '')[:80],
                'status': str(data.get('status') or ''),
                'failure_stage': str(data.get('failure_stage') or ''),
                'created_at': str(data.get('created_at') or ''),
                'deliverables': sorted(deliverables.keys()),
            }
        )
    return rows


async def _payload(ap, writing) -> dict:
    roles = await writing.list_roles()
    prep = getattr(ap, 'product_writing_prep', None)
    prep_roles: list[dict] = []
    prep_error = ''
    if prep is not None:
        try:
            prep_roles = await prep.list_roles()
        except Exception as exc:  # noqa: BLE001 - 写前角色读取失败不阻断流程设置页
            prep_error = f'{type(exc).__name__}: {exc}'[:200]
            prep_roles = []
    workflow_uuid, stored = await writing._stored_workflow()
    executions, total_executions = await _executions(ap, writing, workflow_uuid)
    models = []
    try:
        rows, _default = await ProductModelService(ap).list_models()
        models = [{'uuid': row['uuid'], 'name': row['name']} for row in rows]
    except Exception:  # noqa: BLE001 - 模型服务不阻断角色读取
        models = []
    values: dict = {}
    try:
        store = getattr(ap, 'product_settings', None) or ProductSettingsStore(ap)
        values = await store.values()
    except Exception:  # noqa: BLE001
        values = {}
    return {
        'ok': True,
        'workflow': {
            'uuid': workflow_uuid,
            'name': str(stored.get('name') or ''),
            'locked': True,
            'note': '固定八角色骨架；不提供节点/分支/画布编辑。',
        },
        'roles': roles,
        'prep_roles': prep_roles,
        'prep_roles_error': prep_error,
        'models': models,
        'allowed_tools': sorted(ROLE_ALLOWED_TOOLS),
        'tool_labels': TOOL_LABELS,
        'role_group_labels': ROLE_GROUP_LABELS,
        'role_labels': ROLE_LABELS,
        'prep_role_labels': PREP_ROLE_LABELS,
        'run_status_labels': RUN_STATUS_LABELS,
        'case_status_labels': CASE_STATUS_LABELS,
        'failure_stage_labels': FAILURE_STAGE_LABELS,
        'deliverable_labels': DELIVERABLE_LABELS,
        'prep_allowed_tools': {role: sorted(PREP_ALLOWED_TOOLS.get(role, ())) for role in PREP_ROLE_ORDER},
        'policy': {
            'max_audit_rounds': values.get('max_audit_rounds', 2),
            'run_timeout_seconds': values.get('run_timeout_seconds', 3600),
            'prep_min_rounds': values.get('prep_min_rounds', 1),
            'prep_max_rounds': values.get('prep_max_rounds', 3),
        },
        'recent_runs': {
            'executions': executions,
            'cases': _recent_cases(writing.cases.root),
            'total_executions': total_executions,
        },
        'effects': {
            'instructions': 'next_run',
            'model_uuid': 'next_run',
            'tools': 'next_run',
            'timeout_seconds': 'next_run',
            'max_audit_rounds': 'next_run',
            'run_timeout_seconds': 'next_run',
        },
    }


async def _executions(ap, writing, workflow_uuid: str) -> tuple[list[dict], int]:
    context = await writing._request_context()
    try:
        page = await ap.workflow_service.get_executions(context, workflow_uuid, limit=10)
    except Exception:  # noqa: BLE001 - 运行记录失败不阻断角色配置
        page = {'executions': [], 'total': 0}
    executions = []
    for row in page.get('executions') or []:
        executions.append(
            {
                'uuid': str(row.get('uuid') or ''),
                'status': str(row.get('status') or ''),
                'error': str(row.get('error') or '')[:300],
                'started_at': str(row.get('started_at') or ''),
                'finished_at': str(row.get('finished_at') or ''),
                'duration_ms': row.get('duration_ms'),
            }
        )
    return executions, int(page.get('total') or 0)


async def _recent_runs_payload(ap, writing) -> dict:
    workflow_uuid, _stored = await writing._stored_workflow()
    executions, total_executions = await _executions(ap, writing, workflow_uuid)
    return {
        'ok': True,
        'recent_runs': {
            'executions': executions,
            'cases': _recent_cases(writing.cases.root),
            'total_executions': total_executions,
        },
    }


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/product/settings/workflow')
    async def product_workflow_get():
        try:
            return jsonify(await _payload(ap, _writing(ap)))
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('写作流程设置读取失败')
            return _error(f'写作流程设置读取失败：{type(exc).__name__}', 503)

    @app.get('/api/product/settings/runs')
    async def product_settings_runs_get():
        try:
            return jsonify(await _recent_runs_payload(ap, _writing(ap)))
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('运行记录读取失败')
            return _error(f'运行记录读取失败：{type(exc).__name__}', 503)

    async def _update(body: dict) -> dict:
        writing = _writing(ap)
        unknown = sorted(set(body) - _ROLE_BODY_KEYS)
        if unknown:
            raise ValueError(f'未知字段：{unknown[:3]}')
        role = str(body.get('role') or '').strip()
        if role not in ROLE_ORDER:
            raise ValueError('未知写作角色')
        fields = [name for name in _ROLE_FIELDS if name in body]
        if not fields:
            raise ValueError('没有可保存的字段')
        tools = body.get('tools')
        if tools is not None and not isinstance(tools, list):
            raise ValueError('tools 必须是数组')
        timeout = body.get('timeout_seconds')
        if timeout is not None:
            try:
                timeout = int(timeout)
            except (TypeError, ValueError):
                raise ValueError('timeout_seconds 必须是整数') from None
        updated = await writing.update_role(
            role,
            instructions=body.get('instructions'),
            model_uuid=body.get('model_uuid'),
            tools=tools,
            timeout_seconds=timeout,
        )
        try:
            audit_record(ap, action='workflow.role.update', object_id=role, fields=fields)
        except Exception:  # noqa: BLE001 - 审计失败不阻断保存
            pass
        return updated

    async def _put():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return _error('请求体必须是 JSON 对象')
        try:
            await _update(body)
            return jsonify(await _payload(ap, _writing(ap)))
        except ProductWritingError as exc:
            return _error(str(exc)[:300])
        except ValueError as exc:
            return _error(str(exc)[:300])
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('写作角色设置保存失败')
            return _error(f'写作角色设置保存失败：{type(exc).__name__}', 500)

    app.add_url_rule('/api/product/settings/workflow', view_func=_put, methods=['PUT', 'POST'])

    @app.put('/api/product/settings/workflow/roles/<role>')
    async def product_workflow_role_put(role: str):
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return _error('请求体必须是 JSON 对象')
        payload = dict(body)
        payload['role'] = role
        try:
            await _update(payload)
            return jsonify(await _payload(ap, _writing(ap)))
        except (ProductWritingError, ValueError) as exc:
            return _error(str(exc)[:300])
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('写作角色设置保存失败')
            return _error(f'写作角色设置保存失败：{type(exc).__name__}', 500)

    @app.put('/api/product/settings/workflow/prep/<role>')
    async def product_workflow_prep_role_put(role: str):
        prep = getattr(ap, 'product_writing_prep', None)
        if prep is None:
            return _error('写前角色服务尚未就绪', 503)
        if role not in PREP_ROLE_ORDER:
            return _error('未知写前角色')
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return _error('请求体必须是 JSON 对象')
        allowed = {'role', 'instructions', 'model_uuid', 'tools', 'timeout_seconds'}
        unknown = sorted(set(body) - allowed)
        if unknown:
            return _error(f'未知字段：{unknown[:3]}')
        fields = [name for name in ('instructions', 'model_uuid', 'tools', 'timeout_seconds') if name in body]
        if not fields:
            return _error('没有可保存的字段')
        tools = body.get('tools')
        if tools is not None and not isinstance(tools, list):
            return _error('tools 必须是数组')
        timeout = body.get('timeout_seconds')
        if timeout is not None:
            try:
                timeout = int(timeout)
            except (TypeError, ValueError):
                return _error('timeout_seconds 必须是整数')
        try:
            await prep.update_role(
                role,
                instructions=body.get('instructions'),
                model_uuid=body.get('model_uuid'),
                tools=tools,
                timeout_seconds=timeout,
            )
        except ProductWritingPrepError as exc:
            return _error(str(exc)[:300])
        except ValueError as exc:
            return _error(str(exc)[:300])
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('写前角色设置保存失败')
            return _error(f'写前角色设置保存失败：{type(exc).__name__}', 500)
        try:
            audit_record(ap, action='workflow.prep_role.update', object_id=role, fields=fields)
        except Exception:  # noqa: BLE001 - 审计失败不阻断保存
            pass
        return jsonify(await _payload(ap, _writing(ap)))


__all__ = ['ROUTE_EXTENSION', 'register_routes']
