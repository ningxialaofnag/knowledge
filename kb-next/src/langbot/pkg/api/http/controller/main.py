from __future__ import annotations

import asyncio
import importlib
import logging
import os
import re
import typing

import quart
from werkzeug.exceptions import RequestEntityTooLarge

from ....core import app, entities as core_entities
from ....utils import importutil
from ...mcp.mount import MCPMount

# A-07：恢复 LangBot 原生 /api/v1 控制面；RAG 由知识中枢 kb_core 承担。
# 产品路由仍由 pkg/product 显式挂载；这里只注册核心/管理端 API。
MAX_FILE_SIZE = 30 * 1024 * 1024  # 30MB：与产品上传/会话附件上限一致


def _env_mb(*names: str, default: int) -> int:
    for name in names:
        raw = (os.environ.get(name) or '').strip()
        if raw:
            try:
                value = int(float(raw))
                if value > 0:
                    return value
            except ValueError:
                pass
    return default


# 新壳文档管理上传（/api/fs/upload）与 kb_core 单文件上限（默认 1024MB）对齐；
# 请求总量沿用旧站总上限口径（默认 4096MB），不再被 30MB 全局闸门拦住（B-21）。
FS_UPLOAD_TOTAL_MB = _env_mb('KB_MAX_UPLOAD_MB', 'RAG_MAX_UPLOAD_MB', default=4096)


def upload_route_limit(path: str, method: str) -> int | None:
    if str(method).upper() != 'POST':
        return None
    if path == '/api/fs/upload':
        return FS_UPLOAD_TOTAL_MB * 1024 * 1024 + 1024 * 1024
    if path in {
        '/api/v1/artifacts',
        '/api/product/settings/extensions/upload',
        '/api/product/settings/extensions/skills/upload',
    }:
        # Allow bounded multipart overhead while the route enforces the 30MB file byte limit.
        return MAX_FILE_SIZE + 64 * 1024
    return None


class BoundedJSONRequest(quart.Request):
    """Parse bounded HTTP JSON bodies outside the shared event loop."""

    def __init__(self, method, scheme, path, *args, max_content_length=None, **kwargs):
        route_limit = upload_route_limit(path, method)
        if route_limit is not None:
            max_content_length = route_limit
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
            if quart.request.path == '/api/fs/upload':
                return quart.jsonify(
                    {
                        'code': 400,
                        'msg': '文件上传总量超过 %dMB 上限，请拆分后再上传。' % FS_UPLOAD_TOTAL_MB,
                    }
                ), 400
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

        await self._register_controller_groups()

        @self.quart_app.route('/api/v1')
        @self.quart_app.route('/api/v1/')
        async def api_v1_root():
            return {'code': 0, 'msg': 'ok', 'data': {'version': 'v1'}}

        @self.quart_app.route('/llms.txt')
        async def llms_txt():
            from .llms_txt import render_for_app

            response = quart.Response(render_for_app(self.ap), mimetype='text/plain')
            response.headers['Cache-Control'] = 'no-cache'
            response.headers['Access-Control-Allow-Origin'] = '*'
            return response

        self._routes_registered = True

    async def _register_controller_groups(self) -> None:
        """Register the native LangBot /api/v1 route groups.

        The product shell registers its own routes on the same Quart app, so
        only the upstream control-plane groups (plus the self-contained
        operation trace routes) are mounted here. The old upstream WebUI
        routes are intentionally not registered: this fork serves its own
        product shell and keeps the LangBot API surface available.
        """

        from . import group as controller_group
        from . import groups as controller_groups
        from .groups import knowledge as groups_knowledge
        from .groups import pipelines as groups_pipelines
        from .groups import platform as groups_platform
        from .groups import provider as groups_provider
        from .groups import resources as groups_resources
        from .groups import workflows as groups_workflows

        importutil.import_modules_in_pkg(controller_groups)
        importutil.import_modules_in_pkg(groups_knowledge)
        importutil.import_modules_in_pkg(groups_provider)
        importutil.import_modules_in_pkg(groups_platform)
        importutil.import_modules_in_pkg(groups_pipelines)
        importutil.import_modules_in_pkg(groups_resources)
        importutil.import_modules_in_pkg(groups_workflows)
        importlib.import_module('langbot.pkg.operation_trace.routes')

        for group in controller_group.preregistered_groups:
            group_instance = group(self.ap, self.quart_app)
            await group_instance.initialize()
