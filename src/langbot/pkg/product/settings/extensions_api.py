"""产品设置 API：插件与 Skill 已装清单（第 17B 步）。

本步只呈现已装内置/用户 Skill 与插件及其运行状态；本地/Release 安装、
启停和角色挂接的扩展中心在下一步接入，不在设置页藏第二套安装器。
"""

from __future__ import annotations

from quart import jsonify

from ..skills import ProductSkillService

ROUTE_EXTENSION = 'product_extension_settings_routes'


def _skill_rows(catalog: dict) -> list[dict]:
    keys = (
        'id', 'name', 'kind', 'doctype', 'summary', 'triggers', 'tools', 'chars',
        'source', 'legacy_id', 'revision', 'enabled', 'default_enabled', 'package',
    )
    rows = []
    for row in catalog.values():
        item = {key: row.get(key) for key in keys}
        if item['id']:
            rows.append(item)
    rows.sort(key=lambda item: (str(item.get('source') or ''), str(item.get('name') or '')))
    return rows


def _plugin_rows(items: list[dict]) -> list[dict]:
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        manifest = (((item.get('manifest') or {}).get('manifest')) or {})
        metadata = manifest.get('metadata') if isinstance(manifest, dict) else {}
        metadata = metadata if isinstance(metadata, dict) else {}
        author = str(metadata.get('author') or '')
        name = str(metadata.get('name') or '')
        rows.append(
            {
                'id': f'{author}/{name}'.strip('/'),
                'name': name or author or '未命名插件',
                'author': author,
                'version': str(metadata.get('version') or ''),
                'description': str(metadata.get('description') or '')[:300],
                'installed': True,
                'enabled': not bool(item.get('tombstone')),
                'debug': bool(item.get('debug')),
                'tombstone': bool(item.get('tombstone')),
            }
        )
    return rows


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/product/settings/extensions')
    async def product_extensions_get():
        skills: dict = {}
        error = ''
        try:
            service = getattr(ap, 'product_skills', None)
            if service is None:
                webchat = getattr(ap, 'product_web_chat', None)
                service = getattr(webchat, 'skills', None) if webchat is not None else None
            if service is None:
                service = ProductSkillService(ap)
                ap.product_skills = service
            skills = await service.catalog()
        except Exception as exc:  # noqa: BLE001 - Skill 列表失败不阻断插件列表
            error = f'{type(exc).__name__}'
        plugins: list[dict] = []
        runtime_enabled = False
        try:
            connector = getattr(ap, 'plugin_connector', None)
            if connector is not None:
                runtime_enabled = bool(getattr(connector, 'is_enable_plugin', False))
                if runtime_enabled:
                    plugins = _plugin_rows(await connector.list_plugins())
        except Exception as exc:  # noqa: BLE001
            error = error or f'{type(exc).__name__}'
        return jsonify(
            {
                'ok': True,
                'skills': _skill_rows(skills),
                'plugins': plugins,
                'plugin_runtime_enabled': runtime_enabled,
                'note': '本步显示已装清单；安装/升级/启停与角色挂接在扩展中心（第18步）接入。',
                'error': error,
            }
        )


__all__ = ['ROUTE_EXTENSION', 'register_routes']
