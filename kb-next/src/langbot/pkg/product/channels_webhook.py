"""LangBot 原生通信回调入口（/bots/<bot_uuid>）。

产品壳不挂载上游 /api/v1 后台路由，但通信适配器依赖的公开回调入口必须保留：
GET/POST /bots/<bot_uuid>[/<path>] 交给适配器的 ``handle_unified_webhook``，
OneBot v11 反向 WebSocket 走 /bots/<bot_uuid>/onebot/v11/ws。

本模块直接对齐上游 LangBot v4.12.3
``pkg/api/http/controller/groups/webhooks.py`` 的调度、租户作用域与错误处理，
不新增协议、端口或自建转发层。
"""

from __future__ import annotations

import traceback
import uuid

import quart
import quart_cors

from ..i18n import error_text
from ..utils import bounded_executor

ROUTE_EXTENSION = 'langbot_bot_webhook_routes'


def _request_id() -> str:
    request_id = getattr(quart.g, 'request_id', None)
    if request_id:
        return str(request_id)
    candidate = str(quart.request.headers.get('X-Request-Id') or '').strip()
    if not candidate or len(candidate) > 128 or any(ord(char) < 32 for char in candidate):
        candidate = str(uuid.uuid4())
    quart.g.request_id = candidate
    return candidate


def _http_status(status: int, code: int | str, message: str):
    return (
        quart.jsonify(
            {
                'code': code,
                'msg': error_text(code, message),
            }
        ),
        status,
    )


def _internal_error_response():
    request_id = _request_id()
    response = quart.jsonify(
        {
            'code': 'internal_error',
            'msg': 'Internal server error',
            'request_id': request_id,
        }
    )
    response.headers['X-Request-Id'] = request_id
    return response, 500


def register_routes(app, ap) -> None:
    """Mount the upstream bot webhook routes on the product HTTP app."""

    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    async def dispatch_webhook(bot_uuid: str, path: str):
        try:
            setup = getattr(ap, 'slack_setup_service', None)
            if setup is not None and not path and quart.request.method == 'POST':
                challenge = await setup.challenge(bot_uuid, quart.request)
                if challenge is not None:
                    return quart.jsonify(challenge)

            # 公网入口不接受 X-Workspace-Id；按不透明 bot UUID 解析到已绑定的
            # 运行时资源，工作区与 placement 由运行时上下文决定。
            runtime_bot = await ap.platform_mgr.resolve_public_bot(bot_uuid)
            if not runtime_bot:
                return quart.jsonify({'error': 'Bot not found'}), 404
            if not runtime_bot.enable:
                return quart.jsonify({'error': 'Bot is disabled'}), 403
            if not hasattr(runtime_bot.adapter, 'handle_unified_webhook'):
                return quart.jsonify({'error': 'Adapter does not support unified webhook'}), 501

            async def dispatch():
                await ap.workspace_service.get_execution_binding(
                    runtime_bot.workspace_uuid,
                    expected_generation=runtime_bot.placement_generation,
                )
                return await runtime_bot.adapter.handle_unified_webhook(
                    bot_uuid=bot_uuid,
                    path=path,
                    request=quart.request,
                )

            with bounded_executor.blocking_work_scope(runtime_bot.workspace_uuid):
                persistence_mgr = ap.persistence_mgr
                cloud_runtime = getattr(getattr(persistence_mgr, 'mode', None), 'value', None) == 'cloud_runtime'
                if cloud_runtime:
                    tenant_scope = getattr(persistence_mgr, 'tenant_scope', None)
                    if not callable(tenant_scope):
                        raise RuntimeError('Cloud webhook dispatch requires an explicit tenant scope')
                    async with tenant_scope(runtime_bot.workspace_uuid):
                        response = await dispatch()
                else:
                    response = await dispatch()
            return response

        except bounded_executor.BlockingWorkCapacityError as exc:
            return _http_status(429, 'blocking_work_capacity_exceeded', str(exc))
        except Exception:  # noqa: BLE001 - 与上游一致，公开入口不泄露内部异常
            request_id = _request_id()
            logger = getattr(ap, 'logger', None)
            if logger is not None:
                logger.error(
                    f'Webhook dispatch error request_id={request_id} bot={bot_uuid}: {traceback.format_exc()}'
                )
            return _internal_error_response()

    @app.websocket('/bots/<bot_uuid>/onebot/v11/ws')
    @quart_cors.cors_exempt
    async def onebot_websocket(bot_uuid: str):
        # 协议客户端通常不带 Origin；Bearer 令牌保护这个公开入口。
        from ..platform.adapters.aiocqhttp.adapter import AiocqhttpAdapter

        runtime = await ap.platform_mgr.resolve_public_bot(bot_uuid)
        if runtime is None or not runtime.enable or not isinstance(runtime.adapter, AiocqhttpAdapter):
            quart.abort(404)
        adapter = runtime.adapter
        socket = quart.websocket._get_current_object()
        if adapter.config['connection_mode'] != 'reverse_ws':
            quart.abort(409)
        if not adapter.authenticate(socket.headers):
            quart.abort(401)
        if socket.headers.get('X-Client-Role', '').lower() != 'universal':
            quart.abort(400)
        self_id = socket.headers.get('X-Self-ID', '')
        expected = str(adapter.config.get('self_id', '') or '')
        if not self_id or (expected and self_id != expected):
            quart.abort(400)
        if adapter.bot.connection is not None:
            quart.abort(409)
        await socket.accept()
        try:
            await adapter.serve_connection(socket.send, socket.receive, socket.close, self_id)
        except Exception:  # noqa: BLE001 - 连接结束按 WebSocket 语义关闭
            await socket.close(1011)

    @app.route('/bots/<bot_uuid>', methods=['GET', 'POST'])
    async def handle_webhook(bot_uuid: str):
        return await dispatch_webhook(bot_uuid, '')

    @app.route('/bots/<bot_uuid>/<path:path>', methods=['GET', 'POST'])
    async def handle_webhook_with_path(bot_uuid: str, path: str):
        return await dispatch_webhook(bot_uuid, path)


__all__ = ['ROUTE_EXTENSION', 'register_routes']
