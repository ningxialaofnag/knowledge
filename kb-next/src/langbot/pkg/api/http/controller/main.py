from __future__ import annotations

import asyncio
import logging
import os
import re
import typing

import quart
from werkzeug.exceptions import RequestEntityTooLarge

from ....core import app, entities as core_entities
from ...mcp.mount import MCPMount

# 第 12 步：LangBot 的 /api/v1 后台/登录/市场/云路由不再注册。
# 产品路由只由 pkg/product 显式挂载；这里只保留进程健康检查。
MAX_FILE_SIZE = 30 * 1024 * 1024  # 30MB：与产品上传/会话附件上限一致


class BoundedJSONRequest(quart.Request):
    """Parse bounded HTTP JSON bodies outside the shared event loop."""

    def __init__(self, method, scheme, path, *args, max_content_length=None, **kwargs):
        upload_paths = {
            '/api/v1/artifacts',
            '/api/product/settings/extensions/upload',
            '/api/product/settings/extensions/skills/upload',
        }
        if method == 'POST' and path in upload_paths:
            # Allow bounded multipart overhead while the route enforces the 30MB file byte limit.
            max_content_length = MAX_FILE_SIZE + 64 * 1024
        super().__init__(method, scheme, path, *args, max_content_length=max_content_length, **kwargs)
        self.max_content_length = max_content_length

    async def get_json(
        self,
        force: bool = False,
        silent: bool = False,
        cache: bool = True,
    ) -> typing.Any:
        # Keep Quart's cache and error semantics, changing only where the
        # potentially 10 MiB JSON decoder runs. The RouterGroup establishes a
        # trusted Workspace blocking-work scope before calling route handlers.
        if cache and self._cached_json[silent] is not Ellipsis:
            return self._cached_json[silent]
        if not (force or self.is_json):
            return None

        data = await self.get_data(cache=cache, as_text=False)
        try:
            result = await asyncio.to_thread(self.json_module.loads, data)
        except ValueError as error:
            if silent:
                result = None
            else:
                result = self.on_json_loading_failed(error)

        if cache:
            self._cached_json[silent] = result
        return result


class HTTPController:
    ap: app.Application

    quart_app: quart.Quart

    def __init__(self, ap: app.Application) -> None:
        self.ap = ap
        self.quart_app = quart.Quart(__name__)
        self.quart_app.request_class = BoundedJSONRequest

        # Set maximum content length to prevent large file uploads
        self.quart_app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

        # MCP server (mounted at /mcp, see ..mcp.mount). Built lazily in
        # initialize() so the service layer is ready.
        self.mcp_mount: MCPMount | None = None
        self._routes_registered: bool = False

    async def initialize(self) -> None:
        # Register custom error handler for file size limit
        @self.quart_app.errorhandler(RequestEntityTooLarge)
        async def handle_request_entity_too_large(e):
            if quart.request.path == '/api/v1/artifacts':
                from ....i18n import error_text

                return quart.jsonify(
                    {
                        'code': 'artifact_too_large',
                        'msg': error_text('artifact_too_large', 'Artifact exceeds the size limit.'),
                    }
                ), 413
            return quart.jsonify(
                {
                    'code': 400,
                    'msg': '文件大小超过 30MB 上限，请拆分后再上传。',
                }
            ), 400

        await self.register_routes()

        # Build the MCP server and start its session-manager lifespan in the
        # background so the streamable-HTTP transport is ready to serve.
        self.mcp_mount = MCPMount(self.ap)
        await self.mcp_mount.start_session_manager()
        self.ap.logger.info('LangBot MCP server mounted at /mcp (API-key authenticated).')

    async def run(self) -> None:
        if True:

            async def shutdown_trigger_placeholder():
                while True:
                    await asyncio.sleep(1)

            async def exception_handler(*args, **kwargs):
                try:
                    await self._run_task(*args, **kwargs)
                except Exception as e:
                    self.ap.logger.error(f'Failed to start HTTP service: {e}')

            self.ap.task_mgr.create_task(
                exception_handler(
                    host=self.ap.instance_config.data['api'].get('host', '0.0.0.0'),
                    port=self.ap.instance_config.data['api']['port'],
                    shutdown_trigger=shutdown_trigger_placeholder,
                ),
                name='http-api-quart',
                scopes=[core_entities.LifecycleControlScope.APPLICATION],
            )

            # await asyncio.sleep(5)

    async def _run_task(self, host: str, port: int, shutdown_trigger) -> None:
        """Serve the Quart app, fronted by the MCP dispatcher at /mcp.

        Mirrors Quart.run_task() but wraps the ASGI app so MCP requests are
        intercepted before Quart's router. Falls back to plain Quart if the
        MCP mount failed to build for any reason.
        """
        from hypercorn.config import Config as HyperConfig
        from hypercorn.asyncio import serve as hypercorn_serve

        config = HyperConfig()
        config.access_log_format = '%(h)s %(r)s %(s)s %(b)s %(D)s'
        from langbot_plugin.utils.log import HTTPStatusFilter

        config.accesslog = logging.getLogger('hypercorn.access')
        config.accesslog.setLevel(logging.INFO)
        config.accesslog.addFilter(HTTPStatusFilter())
        config.bind = [f'{host}:{port}']
        config.errorlog = logging.getLogger('hypercorn.error')
        config.websocket_max_message_size = MAX_FILE_SIZE

        asgi_app = self.quart_app
        if self.mcp_mount is not None:
            asgi_app = self.mcp_mount.wrap(self.quart_app)

        from langbot_plugin.utils.log import log_scope
        from ....utils import perf

        async def traced_app(scope, receive, send):
            with log_scope():
                if scope['type'] == 'http' and perf.enabled():
                    with perf.span('http.request'):
                        return await asgi_app(scope, receive, send)
                return await asgi_app(scope, receive, send)

        await hypercorn_serve(traced_app, config, shutdown_trigger=shutdown_trigger)

    async def register_routes(self) -> None:
        if self._routes_registered:
            return

        @self.quart_app.route('/healthz')
        async def healthz():
            get_resource_stats = getattr(
                self.ap,
                'get_runtime_resource_stats',
                None,
            )
            payload = {
                'code': 0,
                'msg': 'ok',
                'resources': (get_resource_stats() if callable(get_resource_stats) else {}),
            }
            # 产品入口与最小核心保持同一健康口径（scripts/kbp.sh、网关与第 20 步
            # 的看护都以 /healthz 为入口）；上游字段保留，只追加产品字段。
            try:
                from ....product.version import PRODUCT_VERSION

                payload.update(
                    {
                        'status': 'ok',
                        'service': 'kb-next',
                        'version': PRODUCT_VERSION,
                        'knowledge_ready': bool(getattr(getattr(self.ap, 'kb', None), 'ready', False)),
                    }
                )
            except Exception:  # noqa: BLE001 - 健康口不因字段补充失败而不可用
                pass
            return payload

        self._routes_registered = True
