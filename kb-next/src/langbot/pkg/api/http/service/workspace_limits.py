"""Resolve resource limits at the Workspace service boundary.

第 12 步已清退云端套餐 / 配额；单机产品只读取本地 ``system.limitation``
配置，不再解析任何 entitlement。
"""

from __future__ import annotations


async def workspace_limits(ap, workspace_uuid: str, *, minimum_revision: int = 0) -> dict[str, int]:
    del workspace_uuid, minimum_revision
    return dict(ap.instance_config.data.get('system', {}).get('limitation', {}))


async def _processor_count(service, context, kind: str) -> int:
    rows = await (service.get_pipelines(context) if kind == 'pipeline' else service.get_workflows(context))
    return len(rows)


async def ensure_processor_capacity(ap, context, workspace_uuid: str, kind: str, service) -> None:
    """Raise ``ValueError`` when one more pipeline or workflow exceeds the local quota."""

    limitation = await workspace_limits(ap, workspace_uuid)
    limit = limitation.get('max_pipelines' if kind == 'pipeline' else 'max_workflows', -1)
    if limit >= 0 and await _processor_count(service, context, kind) >= limit:
        raise ValueError(f'Maximum number of {kind}s ({limit}) reached')
