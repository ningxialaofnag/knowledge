"""用户壳文档管理 · 对话助手资料文件夹接口。

只读附加来源保存在旧 ``docroots`` 共用的 ``知识库位置.txt`` 里（第一行主目录，
其余行只读来源）。本模块不复制文件、不触发解析；后台入库工人按既有节奏扫描。
"""
from __future__ import annotations

import asyncio

from quart import jsonify, request

from .common import has_rule, json_error

ROUTE_EXTENSION = 'product_user_agentroots_routes'


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    def core():
        from kb_core.knowledge import agentroots

        return agentroots

    if not has_rule(app, '/api/agentroots'):
        @app.get('/api/agentroots')
        async def user_agentroots_list():
            agentroots = core()
            try:
                data = await _run(agentroots.status)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取对话助手资料文件夹失败：{str(exc)[:160]}', 500)
            return jsonify(data)

    if not has_rule(app, '/api/agentroots/browse'):
        @app.get('/api/agentroots/browse')
        async def user_agentroots_browse():
            from kb_core.knowledge import dirsync

            path = (request.args.get('path') or '').strip()
            try:
                data = await _run(dirsync.browse, path)
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'目录浏览失败：{str(exc)[:160]}', 500)
            return jsonify({'ok': True, **data})

    if not has_rule(app, '/api/agentroots/add', 'POST'):
        @app.post('/api/agentroots/add')
        async def user_agentroots_add():
            agentroots = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            try:
                await _run(agentroots.add, str(body.get('path') or ''))
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'添加对话助手资料文件夹失败：{str(exc)[:160]}', 500)
            data = await _run(agentroots.status)
            return jsonify(data)

    if not has_rule(app, '/api/agentroots/remove', 'POST'):
        @app.post('/api/agentroots/remove')
        async def user_agentroots_remove():
            agentroots = core()
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error('请求体必须是 JSON 对象')
            try:
                await _run(agentroots.remove, str(body.get('path') or ''))
            except ValueError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f'移除对话助手资料文件夹失败：{str(exc)[:160]}', 500)
            data = await _run(agentroots.status)
            return jsonify(data)
