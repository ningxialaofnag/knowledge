"""产品设置 API：扩展中心（第 18 步）。

GET 返回内置/静态目录、已装插件与 Skill、运行时状态；写操作只支持：
- 安装静态目录条目（Release 或仓库源码，经许可证/兼容性/权限校验）
- 上传本地 .lbpkg / Skill .zip
- 插件启停与卸载、Skill 卸载
- 读取许可证与第三方清单（关于页）

只接受公网 HTTPS 技能包链接；下载、校验、许可与脚本分支、自动安装开关、
改造预览、失败回滚和审计统一由 ``SkillInstaller`` 处理，不提供市场 API、
市场页面或服务端上传。
"""

from __future__ import annotations

from quart import Response, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from ..extensions import ExtensionCenter, ExtensionError
from ..skill_install import SkillInstallError, get_installer
from ..skill_naming import SkillNamingError, get_naming_service
from ..skill_search import SkillSearchError, search_skill_candidates

ROUTE_EXTENSION = 'product_extension_settings_routes'
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024


def _error(exc: ExtensionError):
    code = exc.code
    if code in {'extension_runtime_disabled', 'extension_runtime_unavailable'}:
        status = 503
    elif code in {'extension_not_found', 'extension_license_document_missing'}:
        status = 404
    else:
        status = 400
    return jsonify({'ok': False, 'error': str(exc)[:400], 'code': code}), status


def _install_error(exc: SkillInstallError):
    if exc.code == 'not_found':
        status = 404
    elif exc.code in {'network_unavailable'}:
        status = 502
    elif exc.code in {'already_installed', 'revision_conflict'}:
        status = 409
    else:
        status = 400
    return jsonify(exc.as_dict()), status


def _center(ap) -> ExtensionCenter:
    center = getattr(ap, 'product_extensions', None)
    if center is None:
        center = ExtensionCenter(ap)
        ap.product_extensions = center
    return center


def _naming_error(exc: SkillNamingError):
    if exc.code == 'skill_not_found':
        status = 404
    elif exc.code in {'display_name_conflict', 'alias_conflict', 'revision_conflict'}:
        status = 409
    else:
        status = 400
    return jsonify(exc.as_dict()), status


def _search_error(exc: SkillSearchError):
    status = 502 if exc.code == 'network_unavailable' else 400
    return jsonify(exc.as_dict()), status


async def _read_upload(*, kind: str) -> tuple[bytes, str]:
    if (request.content_length or 0) > MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD:
        raise ExtensionError('上传文件过大', 'extension_upload_too_large')
    try:
        files = await request.files
    except RequestEntityTooLarge:
        raise ExtensionError('上传文件过大', 'extension_upload_too_large') from None
    upload = files.get('file')
    if upload is None:
        raise ExtensionError('缺少文件字段 file', 'extension_upload_missing')
    data = upload.read()
    if not data:
        raise ExtensionError('上传文件为空', 'extension_upload_empty')
    if len(data) > MAX_UPLOAD_BYTES:
        raise ExtensionError('上传文件过大', 'extension_upload_too_large')
    filename = str(getattr(upload, 'filename', '') or ('upload.zip' if kind == 'skill' else 'upload.lbpkg'))
    return data, filename


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/product/settings/extensions')
    async def product_extensions_get():
        try:
            payload = await _center(ap).snapshot()
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('扩展中心读取失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'扩展中心读取失败：{type(exc).__name__}',
                    'code': 'extension_read_failed',
                }
            ), 503
        return jsonify(payload)

    @app.post('/api/product/settings/extensions/install')
    async def product_extensions_install():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({'ok': False, 'error': '请求体必须是 JSON 对象', 'code': 'extension_request_invalid'}), 400
        entry_id = str(body.get('id') or '').strip()
        if not entry_id:
            return jsonify({'ok': False, 'error': '缺少扩展 id', 'code': 'extension_request_invalid'}), 400
        try:
            row = await _center(ap).install_entry(entry_id)
            return jsonify({'ok': True, 'plugin': row})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('扩展安装失败')
            return jsonify(
                {'ok': False, 'error': f'扩展安装失败：{type(exc).__name__}', 'code': 'extension_install_failed'}
            ), 500

    @app.post('/api/product/settings/extensions/upload')
    async def product_extensions_upload():
        try:
            data, filename = await _read_upload(kind='plugin')
            row = await _center(ap).install_upload(data, filename)
            return jsonify({'ok': True, 'plugin': row})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('扩展上传安装失败')
            return jsonify(
                {'ok': False, 'error': f'扩展上传安装失败：{type(exc).__name__}', 'code': 'extension_install_failed'}
            ), 500

    @app.post('/api/product/settings/extensions/plugins/<path:plugin_id>/toggle')
    async def product_extensions_toggle(plugin_id: str):
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('enabled'), bool):
            return jsonify({'ok': False, 'error': 'enabled 必须是布尔值', 'code': 'extension_request_invalid'}), 400
        try:
            row = await _center(ap).set_plugin_enabled(plugin_id, body['enabled'])
            return jsonify({'ok': True, 'plugin': row})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('扩展启停失败')
            return jsonify(
                {'ok': False, 'error': f'扩展启停失败：{type(exc).__name__}', 'code': 'extension_toggle_failed'}
            ), 500

    @app.post('/api/product/settings/extensions/plugins/<path:plugin_id>/attach')
    async def product_extensions_attach(plugin_id: str):
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('enabled'), bool):
            return jsonify(
                {'ok': False, 'error': 'enabled 必须是布尔值', 'code': 'extension_request_invalid'}
            ), 400
        role = str(body.get('role') or 'chat')
        if role not in {'chat', 'writing'}:
            return jsonify(
                {
                    'ok': False,
                    'error': '插件工具只能挂接对话助手或授权给写作角色（A3–A7）',
                    'code': 'extension_attach_role_unsupported',
                }
            ), 400
        try:
            center = _center(ap)
            if role == 'chat':
                result = await center.attach_to_chat(plugin_id, body['enabled'])
            else:
                result = await center.set_writing_authorization(plugin_id, body['enabled'])
            return jsonify({'ok': True, **result})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('插件挂接失败')
            return jsonify(
                {'ok': False, 'error': f'插件挂接失败：{type(exc).__name__}', 'code': 'extension_attach_failed'}
            ), 500

    @app.delete('/api/product/settings/extensions/plugins/<path:plugin_id>')
    async def product_extensions_delete(plugin_id: str):
        try:
            return jsonify({'ok': True, **await _center(ap).uninstall_plugin(plugin_id)})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('扩展卸载失败')
            return jsonify(
                {'ok': False, 'error': f'扩展卸载失败：{type(exc).__name__}', 'code': 'extension_uninstall_failed'}
            ), 500

    @app.post('/api/product/settings/extensions/skills/upload')
    async def product_extensions_skill_upload():
        try:
            data, filename = await _read_upload(kind='skill')
            result = await _center(ap).install_skill_zip(data, filename)
            return jsonify({'ok': True, **result})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能安装失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能安装失败：{type(exc).__name__}',
                    'code': 'extension_skill_install_failed',
                }
            ), 500

    @app.post('/api/product/settings/extensions/skills/install-url')
    async def product_extensions_skill_install_url():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('url'), str):
            return jsonify(
                {
                    'ok': False,
                    'error': '请求体必须是 JSON 对象，并提供字符串字段 url',
                    'code': 'invalid_url',
                }
            ), 400
        confirm_local_use = body.get('confirm_local_use', False)
        if not isinstance(confirm_local_use, bool):
            return jsonify(
                {
                    'ok': False,
                    'error': 'confirm_local_use 必须是布尔值',
                    'code': 'invalid_request',
                }
            ), 400
        try:
            installer = get_installer(ap)
            if confirm_local_use:
                result = await installer.install_url(
                    body['url'], actor='local-service', confirm_local_use=True
                )
            else:
                result = await installer.install_url(body['url'], actor='local-service')
            return jsonify(result)
        except SkillInstallError as exc:
            return _install_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能链接安装失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能链接安装失败：{type(exc).__name__}',
                    'code': 'skill_install_failed',
                }
            ), 500

    @app.get('/api/product/settings/extensions/skills/settings')
    async def product_extensions_skill_settings_get():
        try:
            settings = await get_installer(ap).get_settings()
            return jsonify({'ok': True, 'settings': settings})
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能设置读取失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能设置读取失败：{type(exc).__name__}',
                    'code': 'skill_settings_read_failed',
                }
            ), 503

    @app.post('/api/product/settings/extensions/skills/settings')
    async def product_extensions_skill_settings_write():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(
                {'ok': False, 'error': '请求体必须是 JSON 对象', 'code': 'invalid_request'}
            ), 400
        updates: dict[str, bool] = {}
        for field in ('auto_install', 'ask_name'):
            if field not in body:
                continue
            if not isinstance(body[field], bool):
                return jsonify(
                    {
                        'ok': False,
                        'error': f'{field} 必须是布尔值',
                        'code': 'invalid_request',
                    }
                ), 400
            updates[field] = body[field]
        if not updates:
            return jsonify(
                {
                    'ok': False,
                    'error': '至少提供 auto_install 或 ask_name 中的一个布尔值',
                    'code': 'invalid_request',
                }
            ), 400
        try:
            settings = await get_installer(ap).write_settings(
                actor='local-service', **updates
            )
            return jsonify({'ok': True, 'settings': settings})
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能设置写入失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能设置写入失败：{type(exc).__name__}',
                    'code': 'skill_settings_write_failed',
                }
            ), 500

    @app.post('/api/product/settings/extensions/skills/transform')
    async def product_extensions_skill_transform():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('url'), str):
            return jsonify(
                {
                    'ok': False,
                    'error': '请求体必须是 JSON 对象，并提供字符串字段 url',
                    'code': 'invalid_url',
                }
            ), 400
        try:
            return jsonify(
                await get_installer(ap).preview_transform_url(
                    body['url'], actor='local-service'
                )
            )
        except SkillInstallError as exc:
            return _install_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能改造预览失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能改造预览失败：{type(exc).__name__}',
                    'code': 'skill_transform_failed',
                }
            ), 500

    @app.post(
        '/api/product/settings/extensions/skills/transforms/<transform_id>/install'
    )
    async def product_extensions_skill_transform_install(transform_id: str):
        body = await request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify(
                {'ok': False, 'error': '请求体必须是 JSON 对象', 'code': 'invalid_request'}
            ), 400
        confirm_local_use = body.get('confirm_local_use', False)
        if not isinstance(confirm_local_use, bool):
            return jsonify(
                {
                    'ok': False,
                    'error': 'confirm_local_use 必须是布尔值',
                    'code': 'invalid_request',
                }
            ), 400
        try:
            return jsonify(
                await get_installer(ap).install_transform(
                    transform_id,
                    actor='local-service',
                    confirm_local_use=confirm_local_use,
                )
            )
        except SkillInstallError as exc:
            return _install_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('改造后的技能安装失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'改造后的技能安装失败：{type(exc).__name__}',
                    'code': 'skill_transform_install_failed',
                }
            ), 500

    @app.get('/api/product/settings/extensions/skills/<skill_name>/naming')
    async def product_extensions_skill_naming(skill_name: str):
        try:
            suggestion = await get_naming_service(ap).suggest(skill_name)
            return jsonify({'ok': True, 'naming': suggestion})
        except SkillNamingError as exc:
            return _naming_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能命名建议读取失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能命名建议读取失败：{type(exc).__name__}',
                    'code': 'skill_naming_read_failed',
                }
            ), 500

    @app.post('/api/product/settings/extensions/skills/<skill_name>/rename')
    async def product_extensions_skill_rename(skill_name: str):
        body = await request.get_json(silent=True)
        if body is None:
            body = {}
        if not isinstance(body, dict):
            return jsonify(
                {'ok': False, 'error': '请求体必须是 JSON 对象', 'code': 'invalid_request'}
            ), 400
        display_name = body.get('display_name')
        accept_suggestion = body.get('accept_suggestion') is True
        if display_name is not None and not isinstance(display_name, str):
            return jsonify(
                {
                    'ok': False,
                    'error': 'display_name 必须是字符串',
                    'code': 'invalid_request',
                }
            ), 400
        if not str(display_name or '').strip() and not accept_suggestion:
            return jsonify(
                {
                    'ok': False,
                    'error': '提供 display_name，或设置 accept_suggestion=true 采纳建议名',
                    'code': 'invalid_request',
                }
            ), 400
        try:
            result = await get_naming_service(ap).rename(
                skill_name,
                str(display_name).strip() if display_name else None,
                actor='local-service',
            )
            return jsonify(result)
        except SkillNamingError as exc:
            return _naming_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能改名失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能改名失败：{type(exc).__name__}',
                    'code': 'skill_rename_failed',
                }
            ), 500

    @app.post('/api/product/settings/extensions/skills/<skill_name>/toggle')
    async def product_extensions_skill_toggle(skill_name: str):
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('enabled'), bool):
            return jsonify(
                {'ok': False, 'error': 'enabled 必须是布尔值', 'code': 'invalid_request'}
            ), 400
        try:
            return jsonify(
                await get_naming_service(ap).set_enabled(
                    skill_name, body['enabled'], actor='local-service'
                )
            )
        except SkillNamingError as exc:
            return _naming_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能启停失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能启停失败：{type(exc).__name__}',
                    'code': 'skill_toggle_failed',
                }
            ), 500

    @app.post('/api/product/settings/extensions/skills/search-candidates')
    async def product_extensions_skill_search_candidates():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict) or not isinstance(body.get('query'), str):
            return jsonify(
                {
                    'ok': False,
                    'error': '请求体必须是 JSON 对象，并提供字符串字段 query',
                    'code': 'invalid_query',
                }
            ), 400
        try:
            return jsonify(
                await search_skill_candidates(
                    body['query'],
                    top_k=body.get('top_k', 8) if isinstance(body.get('top_k', 8), int) else 8,
                )
            )
        except SkillSearchError as exc:
            return _search_error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能候选检索失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能候选检索失败：{type(exc).__name__}',
                    'code': 'skill_search_failed',
                }
            ), 500

    @app.delete('/api/product/settings/extensions/skills/<path:skill_name>')
    async def product_extensions_skill_delete(skill_name: str):
        try:
            return jsonify({'ok': True, **await _center(ap).uninstall_skill(skill_name)})
        except ExtensionError as exc:
            return _error(exc)
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('技能卸载失败')
            return jsonify(
                {
                    'ok': False,
                    'error': f'技能卸载失败：{type(exc).__name__}',
                    'code': 'extension_skill_uninstall_failed',
                }
            ), 500

    @app.get('/api/product/settings/extensions/licenses')
    async def product_extensions_licenses():
        center = _center(ap)
        return jsonify({'ok': True, 'files': center.license_documents()})

    @app.get('/api/product/settings/extensions/licenses/<path:name>')
    async def product_extensions_license_text(name: str):
        try:
            text = _center(ap).license_text(name)
        except ExtensionError as exc:
            return _error(exc)
        return Response(text, mimetype='text/plain; charset=utf-8')


__all__ = ['ROUTE_EXTENSION', 'register_routes']
