"""会话资料区接口（旧路径兼容，内部走新的文件与资料服务）。

智能写作页 ``writing.html`` 仍用 ``/api/agent/materials*`` 管理本对话资料（旧路径兼容）；第 14 步已经把
资料索引迁到 ``kb_core.materials``、文件字节迁到 ``ProductFileService``。这里只做
旧路径的薄适配，不再复制旧 ``agent_materials`` 的磁盘格式。
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from quart import jsonify, request

from ..files import ProductFileError, ProductFileService
from .common import json_error

ROUTE_EXTENSION = 'product_user_material_routes'
MAX_MATERIAL_BYTES = 20 * 1024 * 1024


def _sid_from(*, body: dict | None = None, form=None) -> str:
    if isinstance(body, dict) and body.get('sid'):
        return str(body.get('sid')).strip()[:64]
    if form is not None:
        value = form.get('sid')
        if value:
            return str(value).strip()[:64]
    return str(request.args.get('sid') or '').strip()[:64]


def _extract_text(data: bytes, ext: str) -> str:
    from kb_core import config as kb_config
    from kb_core import materials as kb_materials

    base = kb_config.KB_OUTPUT_ROOT
    os.makedirs(base, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix='.kb-material-', suffix=ext, dir=base)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        return kb_materials.extract_text(temp_name, ext) or ''
    finally:
        try:
            os.unlink(temp_name)
        except OSError:
            pass


def _file_service(ap) -> ProductFileService:
    webchat = getattr(ap, 'product_web_chat', None) if ap is not None else None
    if webchat is not None and hasattr(webchat, 'file_service'):
        return webchat.file_service()
    return ProductFileService.from_env()


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    from kb_core import materials as kb_materials

    @app.get('/api/agent/materials')
    async def user_materials_list():
        sid = _sid_from()
        try:
            payload = await asyncio.to_thread(kb_materials.summary, sid or 'anon')
        except Exception as exc:  # noqa: BLE001
            return json_error(f'列资料失败：{str(exc)[:200]}', 500)
        return jsonify({'ok': True, **payload})

    @app.post('/api/agent/materials/text')
    async def user_materials_text():
        body = await request.get_json(silent=True) or {}
        sid = _sid_from(body=body) or 'anon'
        text = str(body.get('text') or '')
        if not text.strip():
            return json_error('内容不能为空')
        if len(text) > 400000:
            return json_error('单份最多 40 万字，请拆分')
        try:
            item = await asyncio.to_thread(kb_materials.add_text, sid, str(body.get('name') or ''), text)
            payload = await asyncio.to_thread(kb_materials.summary, sid)
        except ValueError as exc:
            return json_error(str(exc))
        except Exception as exc:  # noqa: BLE001
            return json_error(f'添加资料失败：{str(exc)[:200]}', 500)
        return jsonify({'ok': True, 'item': item, **payload})

    @app.post('/api/agent/materials/upload')
    async def user_materials_upload():
        try:
            files = await request.files
            form = await request.form
        except Exception as exc:  # noqa: BLE001
            return json_error(f'上传表单无法解析：{str(exc)[:120]}')
        uploads = files.getlist('file') or files.getlist('files')
        if not uploads:
            return json_error('没有收到文件')
        sid = _sid_from(form=form) or 'anon'
        service = _file_service(ap)
        added, failed = [], []
        for upload in uploads[:10]:
            name = ProductFileService._safe_name(str(getattr(upload, 'filename', '') or ''))
            if not name:
                failed.append({'name': '', 'error': '没有文件名'})
                continue
            try:
                data = await asyncio.to_thread(upload.stream.read)
                if not data:
                    raise ValueError('文件是空的')
                if len(data) > MAX_MATERIAL_BYTES:
                    raise ValueError('单份超过 20MB')
                ext = os.path.splitext(name)[1].lower()
                if ext not in kb_materials.ALLOWED_EXT:
                    raise ValueError(f'不支持的文件类型 {ext or "（无扩展名）"}')
                text = await asyncio.to_thread(_extract_text, data, ext)
                if not text.strip():
                    raise ValueError(f'没能从《{name}》里解析出文字（可能是扫描件或加密文件）')
                record = service.put_bytes(
                    name,
                    data,
                    conversation_id=sid,
                    role='input',
                    mime_type=str(getattr(upload, 'mimetype', '') or '') or None,
                )
                item = await asyncio.to_thread(
                    kb_materials.add_file,
                    sid,
                    artifact_id=str(record['artifact_id']),
                    name=name,
                    mime=str(record.get('mime_type') or ''),
                    text=text,
                )
                added.append(item)
            except ValueError as exc:
                failed.append({'name': name, 'error': str(exc)})
            except ProductFileError as exc:
                failed.append({'name': name, 'error': str(exc)[:160]})
            except Exception as exc:  # noqa: BLE001
                failed.append({'name': name, 'error': str(exc)[:160]})
        if not added and failed:
            return jsonify({'ok': False, 'error': failed[0]['error'], 'failed': failed}), 400
        payload = await asyncio.to_thread(kb_materials.summary, sid)
        return jsonify({'ok': True, 'added': added, 'failed': failed, **payload})

    async def _mutate_item(action):
        body = await request.get_json(silent=True) or {}
        sid = _sid_from(body=body)
        iid = str(body.get('id') or '')
        if not sid or not iid:
            return json_error('缺少 sid 或 id')
        if action == 'remove':
            ok = await asyncio.to_thread(kb_materials.remove, sid, iid)
        else:
            ok = await asyncio.to_thread(kb_materials.set_enabled, sid, iid, bool(body.get('enabled', True)))
        payload = await asyncio.to_thread(kb_materials.summary, sid)
        return jsonify({'ok': bool(ok), **payload})

    @app.post('/api/agent/materials/remove')
    async def user_materials_remove():
        return await _mutate_item('remove')

    @app.post('/api/agent/materials/toggle')
    async def user_materials_toggle():
        return await _mutate_item('toggle')

    @app.post('/api/agent/materials/clear')
    async def user_materials_clear():
        body = await request.get_json(silent=True) or {}
        sid = _sid_from(body=body)
        if not sid:
            return json_error('缺少 sid')
        removed = await asyncio.to_thread(kb_materials.clear, sid)
        payload = await asyncio.to_thread(kb_materials.summary, sid)
        return jsonify({'ok': True, 'removed': removed, **payload})

    @app.post('/api/agent/materials/adopt')
    async def user_materials_adopt():
        body = await request.get_json(silent=True) or {}
        source = str(body.get('from') or '').strip()
        target = str(body.get('to') or '').strip()
        if not source or not target:
            return json_error('缺少 from/to')
        try:
            moved = await asyncio.to_thread(kb_materials.move, source, target)
            try:
                _file_service(ap).rebind_conversation(source, target)
            except Exception:  # noqa: BLE001 - 文件槽位改绑失败不影响资料正文
                pass
            payload = await asyncio.to_thread(kb_materials.summary, target)
        except Exception as exc:  # noqa: BLE001
            return json_error(f'搬运资料失败：{str(exc)[:200]}', 500)
        return jsonify({'ok': True, 'moved': moved, **payload})

    @app.get('/api/agent/materials/archive')
    async def user_materials_archive():
        try:
            items = await asyncio.to_thread(kb_materials.archive_list, 200)
        except Exception as exc:  # noqa: BLE001
            return json_error(f'列档案失败：{str(exc)[:200]}', 500)
        return jsonify({'ok': True, 'items': items, 'count': len(items)})

    @app.post('/api/agent/materials/archive/add')
    async def user_materials_archive_add():
        body = await request.get_json(silent=True) or {}
        sid = _sid_from(body=body)
        aid = str(body.get('id') or '')
        if not sid or not aid:
            return json_error('缺少 sid 或档案 id')
        try:
            item = await asyncio.to_thread(kb_materials.archive_restore, sid, aid)
            payload = await asyncio.to_thread(kb_materials.summary, sid)
        except ValueError as exc:
            return json_error(str(exc))
        except Exception as exc:  # noqa: BLE001
            return json_error(f'挂回档案失败：{str(exc)[:200]}', 500)
        return jsonify({'ok': True, 'item': item, **payload})

    @app.post('/api/agent/materials/archive/remove')
    async def user_materials_archive_remove():
        body = await request.get_json(silent=True) or {}
        aid = str(body.get('id') or '')
        if not aid:
            return json_error('缺少档案 id')
        ok = await asyncio.to_thread(kb_materials.archive_remove, aid)
        count = await asyncio.to_thread(kb_materials.archive_count)
        return jsonify({'ok': bool(ok), 'count': count})
