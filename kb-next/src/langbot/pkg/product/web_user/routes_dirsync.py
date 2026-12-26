"""用户壳文档管理 · NAS 目录来源接口。

业务逻辑在 ``kb_core.knowledge.dirsync``；复制文件、收件箱交接、解析与入库
仍由旧仓库目录同步工人和既有入库守护完成，本模块只做参数校验、线程切换与序列化。
"""
from __future__ import annotations

import asyncio

from quart import jsonify, request

from .common import has_rule, json_error

ROUTE_EXTENSION = 'product_user_dirsync_routes'


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    def core():
        from kb_core.knowledge import dirsync

        return dirsync

    def progress_flag() -> bool:
        value = (request.args.get('progress') or '1').strip().lower()
        return value not in ('0', 'false', 'no', 'off')

    if not has_rule(app, '/api/dirsync'):
        @app.get('/api/dirsync')
        async def user_dirsync_list():
            dirsync = core()
            try:
                data = await _run(dirsync.status, progress_flag())
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取目录来源失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/dirsync/status'):
        @app.get('/api/dirsync/status')
        async def user_dirsync_status():
            dirsync = core()
            try:
                data = await _run(dirsync.status, progress_flag())
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取目录来源失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/dirsync/browse'):
        @app.get('/api/dirsync/browse')
        async def user_dirsync_browse():
            dirsync = core()
            path = (request.args.get('path') or '').strip()
            try:
                data = await _run(dirsync.browse, path)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'目录浏览失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/dirsync/add', 'POST'):
        @app.post('/api/dirsync/add')
        async def user_dirsync_add():
            dirsync = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            try:
                src = await _run(
                    dirsync.add_source,
                    str(body.get('path') or ''),
                    label=str(body.get('label') or ''),
                    recursive=body.get('recursive', True),
                    recheck_min=body.get('recheck_min', 60),
                    auto_ingest=body.get('auto_ingest', True),
                    keep_original=body.get('keep_original', True),
                    enabled=body.get('enabled', True),
                )
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'添加目录来源失败：{str(exc)[:160]}', 500)
            data = await _run(dirsync.status, progress_flag())
            return jsonify({'ok': True, 'source': src, **data})

    if not has_rule(app, '/api/dirsync/estimate'):
        @app.get('/api/dirsync/estimate')
        async def user_dirsync_estimate():
            dirsync = core()
            path = (request.args.get('path') or '').strip()
            recursive = (request.args.get('recursive') or '1') not in ('0', 'false', 'no')
            try:
                data = await _run(dirsync.estimate, path, recursive)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'估算资料目录失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    def workdir_core():
        from kb_core.knowledge import workdir

        return workdir

    if not has_rule(app, '/api/workdir'):
        @app.get('/api/workdir')
        async def user_workdir_status():
            try:
                data = await _run(workdir_core().status)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取工作目录失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/workdir/browse'):
        @app.get('/api/workdir/browse')
        async def user_workdir_browse():
            dirsync = core()
            path = (request.args.get('path') or '').strip()
            try:
                data = await _run(dirsync.browse, path)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'目录浏览失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/workdir/set', 'POST'):
        @app.post('/api/workdir/set')
        async def user_workdir_set():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            try:
                data = await _run(workdir_core().set_primary, str(body.get('path') or ''))
            except ValueError as exc:
                return json_error(str(exc))
            except RuntimeError as exc:
                return json_error(str(exc), 500)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'更换工作目录失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/dirsync/update', 'POST'):
        @app.post('/api/dirsync/update')
        async def user_dirsync_update():
            dirsync = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            patch = {
                key: body[key]
                for key in ('label', 'recursive', 'recheck_min', 'auto_ingest',
                            'keep_original', 'enabled')
                if key in body
            }
            try:
                src = await _run(dirsync.update_source, str(body.get('id') or ''), **patch)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'更新目录来源失败：{str(exc)[:160]}', 500)
            data = await _run(dirsync.status, progress_flag())
            return jsonify({'ok': True, 'source': src, **data})

    if not has_rule(app, '/api/dirsync/remove', 'POST'):
        @app.post('/api/dirsync/remove')
        async def user_dirsync_remove():
            dirsync = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            try:
                await _run(dirsync.remove_source, str(body.get('id') or ''))
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'移除目录来源失败：{str(exc)[:160]}', 500)
            data = await _run(dirsync.status, progress_flag())
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/dirsync/scan', 'POST'):
        @app.post('/api/dirsync/scan')
        async def user_dirsync_scan():
            dirsync = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            sid = str(body.get('id') or '').strip()
            ids = [sid] if sid else None
            try:
                data = await _run(dirsync.start_scan, ids=ids)
            except ValueError as exc:
                return json_error(str(exc))
            except RuntimeError as exc:
                return json_error(str(exc), 500)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'启动目录同步失败：{str(exc)[:160]}', 500)
            return jsonify(data)
