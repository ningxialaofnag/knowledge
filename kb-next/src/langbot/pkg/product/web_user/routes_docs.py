"""用户壳文档管理接口：文件浏览/整理、上传、查重、下架恢复、重建索引。

业务逻辑在 ``kb_core.knowledge``；本模块只做参数校验、线程切换和序列化。
解析、OCR、向量入库与知识编译仍由既有维护 worker 执行，本模块不启动进程。
"""
from __future__ import annotations

import asyncio
import json
import os

from quart import jsonify, request

from .common import has_rule, json_error

ROUTE_EXTENSION = 'product_user_docs_routes'


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    def core():
        from kb_core import config
        from kb_core.knowledge import docadmin, docindex, docupload, fileops

        return config, docadmin, docindex, docupload, fileops

    if not has_rule(app, '/api/fs/list'):
        @app.get('/api/fs/list')
        async def user_fs_list():
            _config, _docadmin, _docindex, docupload, fileops = core()
            path = (request.args.get('path') or '').strip()
            q = (request.args.get('q') or '').strip()
            status = (request.args.get('status') or '').strip()
            try:
                limit = int(request.args.get('limit') or 200)
                offset = int(request.args.get('offset') or 0)
            except (TypeError, ValueError):
                return json_error('limit/offset 必须是整数')
            try:
                data = await _run(
                    fileops.list_dir, path, q, status,
                    limit=limit, offset=offset,
                )
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'列目录失败：{str(exc)[:160]}', 500)
            try:
                where = docupload.upload_where(str(data.get('path') or ''))
            except Exception:  # noqa: BLE001
                where = None
            return jsonify({'ok': True, **data, 'where': where})

    if not has_rule(app, '/api/fs/tree'):
        @app.get('/api/fs/tree')
        async def user_fs_tree():
            _config, _docadmin, docindex, _docupload, _fileops = core()
            try:
                data = await _run(docindex.tree)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取目录树失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/fs/all'):
        @app.get('/api/fs/all')
        async def user_fs_all():
            from kb_core.knowledge import doclist

            path = (request.args.get('dir') or '').strip()
            q = (request.args.get('q') or '').strip()
            status = (request.args.get('status') or '').strip()
            sort = (request.args.get('sort') or 'time').strip()
            try:
                limit = int(request.args.get('limit') or 200)
                offset = int(request.args.get('offset') or 0)
            except (TypeError, ValueError):
                return json_error('limit/offset 必须是整数')
            try:
                data = await _run(
                    doclist.list_files, path, q, status, sort,
                    limit=limit, offset=offset,
                )
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取文章清单失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/fs/queue'):
        @app.get('/api/fs/queue')
        async def user_fs_queue():
            _config, _docadmin, _docindex, docupload, _fileops = core()
            return jsonify({
                'ok': True,
                'pending': await _run(docupload.pending_count),
                'ingesting': False,
                'direct': True,
                'note': '上传直接写入文档库；解析与入库由后台维护任务继续处理',
            })

    if not has_rule(app, '/api/fs/upload', 'POST'):
        @app.post('/api/fs/upload')
        async def user_fs_upload():
            _config, _docadmin, _docindex, docupload, fileops = core()
            try:
                files = await request.files
                form = await request.form
            except Exception as exc:  # noqa: BLE001
                return json_error(f'上传表单无法解析：{str(exc)[:120]}')
            uploads = files.getlist('files') or files.getlist('file')
            uploads = [item for item in uploads if item and getattr(item, 'filename', '')]
            if not uploads:
                return json_error('没有文件')
            base = str(form.get('dir') or '').strip()
            try:
                raw_paths = json.loads(form.get('paths') or '[]')
            except Exception:  # noqa: BLE001
                raw_paths = []
            if not isinstance(raw_paths, list):
                raw_paths = []
            saved: list[dict] = []
            rejected: list[dict] = []
            for index, upload in enumerate(uploads[:400]):
                raw = (raw_paths[index] if index < len(raw_paths)
                       and isinstance(raw_paths[index], str) else upload.filename)
                try:
                    item = await _run(
                        docupload.save_upload_stream,
                        str(upload.filename or ''),
                        upload.stream,
                        folder=base,
                        rel_path=str(raw or ''),
                    )
                    saved.append(item)
                except ValueError as exc:
                    rejected.append({'path': str(raw or upload.filename), 'error': str(exc)[:160]})
                except Exception:  # noqa: BLE001
                    rejected.append({'path': str(raw or upload.filename), 'error': '保存失败'})
            if saved:
                await _run(fileops.invalidate)
                await _run(docupload.trigger_compile, 'upload')
            try:
                where = docupload.upload_where(base)
            except Exception:  # noqa: BLE001
                where = None
            if not saved:
                return jsonify({
                    'ok': False,
                    'error': (rejected[0]['error'] if rejected else '没有文件通过校验'),
                    'rejected': rejected,
                    'where': where,
                }), 400
            return jsonify({
                'ok': True,
                'saved': saved,
                'rejected': rejected,
                'where': where,
                'note': '已写入文档库，等待后台解析入库',
            })

    if not has_rule(app, '/api/fs/mkdir', 'POST'):
        @app.post('/api/fs/mkdir')
        async def user_fs_mkdir():
            _config, _docadmin, _docindex, _docupload, fileops = core()
            body = await request.get_json(silent=True) or {}
            try:
                result = await _run(fileops.mkdir, body.get('path'))
            except ValueError as exc:
                return json_error(str(exc))
            return jsonify({'ok': True, **result})

    if not has_rule(app, '/api/fs/rmdir', 'POST'):
        @app.post('/api/fs/rmdir')
        async def user_fs_rmdir():
            from kb_core.knowledge import doclist

            body = await request.get_json(silent=True) or {}
            try:
                result = await _run(doclist.remove_empty_dir, body.get('path'))
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'删除目录失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **result})

    if not has_rule(app, '/api/fs/rename', 'POST'):
        @app.post('/api/fs/rename')
        async def user_fs_rename():
            _config, docadmin, _docindex, _docupload, fileops = core()
            body = await request.get_json(silent=True) or {}
            try:
                result = await _run(fileops.rename, body.get('path'), body.get('name'))
                sync = await _run(
                    docadmin.sync_after_change,
                    result['old'], result['new'], bool(result.get('is_dir')),
                )
            except ValueError as exc:
                return json_error(str(exc))
            return jsonify({'ok': True, **result, 'sync': sync})

    if not has_rule(app, '/api/fs/move', 'POST'):
        @app.post('/api/fs/move')
        async def user_fs_move():
            _config, docadmin, _docindex, _docupload, fileops = core()
            body = await request.get_json(silent=True) or {}
            paths = body.get('paths')
            if not isinstance(paths, list):
                paths = [body.get('path')] if body.get('path') else []
            try:
                result = await _run(fileops.move, paths, body.get('to') or '')
            except ValueError as exc:
                return json_error(str(exc))
            synced = []
            for item in result.get('moved') or []:
                try:
                    is_dir = os.path.isdir(fileops.abs_of(item['new']))
                except OSError:
                    is_dir = False
                try:
                    synced.append(await _run(
                        docadmin.sync_after_change, item['old'], item['new'], is_dir))
                except Exception:  # noqa: BLE001
                    synced.append({'retag': None, 'graph': 0, 'error': '同步索引失败'})
            return jsonify({'ok': True, **result, 'sync': synced})

    if not has_rule(app, '/api/fs/dupes'):
        @app.get('/api/fs/dupes')
        async def user_fs_dupes():
            _config, _docadmin, docindex, _docupload, _fileops = core()
            refresh = (request.args.get('refresh') or '').lower() in ('1', 'true', 'yes')
            deep = (request.args.get('deep') or '1').lower() not in ('0', 'false')
            scope = (request.args.get('path') or '').strip()
            try:
                data = await _run(
                    docindex.find_dupes, max_groups=400,
                    refresh=refresh, scope=scope, deep=deep,
                )
            except Exception as exc:  # noqa: BLE001
                return json_error(f'查重失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/docs/delete', 'POST'):
        @app.post('/api/docs/delete')
        async def user_docs_delete():
            _config, docadmin, _docindex, _docupload, _fileops = core()
            body = await request.get_json(silent=True) or {}
            paths = body.get('paths')
            if not isinstance(paths, list):
                paths = [body.get('path')] if body.get('path') else []
            try:
                data = await _run(
                    docadmin.delete_paths, paths,
                    bool(body.get('delete_files')),
                )
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'删除失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/docs/unlisted'):
        @app.get('/api/docs/unlisted')
        async def user_docs_unlisted():
            _config, docadmin, _docindex, _docupload, _fileops = core()
            try:
                rows = await _run(docadmin.unlisted_rows)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取下架清单失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, 'total': len(rows), 'rows': rows})

    if not has_rule(app, '/api/docs/restore', 'POST'):
        @app.post('/api/docs/restore')
        async def user_docs_restore():
            _config, docadmin, _docindex, _docupload, _fileops = core()
            body = await request.get_json(silent=True) or {}
            paths = body.get('paths')
            if not isinstance(paths, list):
                paths = [body.get('path')] if body.get('path') else []
            try:
                result = await _run(docadmin.restore_paths, paths)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'恢复失败：{str(exc)[:160]}', 500)
            return jsonify({
                'ok': True,
                'restored': result.get('removed') or [],
                'left': result.get('total') or 0,
                'note': '文件仍在盘上的会在下一轮入库重新收录',
            })

    if not has_rule(app, '/api/docs/reindex', 'POST'):
        @app.post('/api/docs/reindex')
        async def user_docs_reindex():
            _config, docadmin, _docindex, _docupload, _fileops = core()
            body = await request.get_json(silent=True) or {}
            paths = body.get('paths')
            if not isinstance(paths, list):
                paths = [body.get('path')] if body.get('path') else []
            try:
                data = await _run(docadmin.reindex_paths, paths, body.get('limit', 100))
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'重建索引失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/reprocess', 'POST'):
        @app.post('/api/reprocess')
        async def user_docs_reprocess():
            _config, docadmin, _docindex, _docupload, _fileops = core()
            body = await request.get_json(silent=True) or {}
            rel = str(body.get('path') or '').strip()
            try:
                data = await _run(docadmin.reprocess_path, rel)
            except ValueError as exc:
                message = str(exc)
                return json_error(message, 404 if '不存在' in message else 400)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'提交重处理失败：{str(exc)[:160]}', 500)
            return jsonify(data)
