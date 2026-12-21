"""公开插件 Webhook 入口（/plugins/webhooks/...）。

对齐上游 LangBot v4.12.3 的 ``plugin_webhooks`` 路由组：插件声明 Webhook
组件后，外部系统按 ``/plugins/webhooks/<installation_uuid>/<webhook_name>``
调用，核心按安装归属解析到插件运行时并转发。产品壳保留这组原生入口，
不新增自建转发层。
"""

from __future__ import annotations

import base64
import binascii
import time
import traceback

import quart
from langbot_plugin.entities.io.errors import ActionCallTimeoutError

from ..plugin.webhook_ingress import (
    UNRESOLVED_INSTALLATION,
    WEBHOOK_ERROR_RESPONSES,
    WEBHOOK_NAME_PATTERN,
    WebhookAdmission,
    WebhookRateLimitError,
    safe_response_headers,
)
from ..utils import bounded_executor
from .channels_webhook import _http_status, _internal_error_response, _request_id

ROUTE_EXTENSION = 'langbot_plugin_webhook_routes'
MAX_WEBHOOK_BODY_BYTES = 1024 * 1024

_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']
# 浏览器会话与逐跳信息不进入插件代码。
_DROPPED_REQUEST_HEADERS = frozenset({'cookie', 'connection', 'keep-alive', 'transfer-encoding', 'upgrade'})


def _error(code: str):
    status, message = WEBHOOK_ERROR_RESPONSES.get(code, WEBHOOK_ERROR_RESPONSES['webhook_handler_failed'])
    return quart.jsonify({'error': message}), status


async def _read_body() -> bytes | None:
    request = quart.request
    if request.content_length is not None and request.content_length > MAX_WEBHOOK_BODY_BYTES:
        return None
    body = bytearray()
    async for chunk in request.body:
        body += chunk
        if len(body) > MAX_WEBHOOK_BODY_BYTES:
            return None
    return bytes(body)


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    admission = WebhookAdmission()
    rejections_logged: dict[tuple[str, str], float] = {}

    def log_rejected(installation: str, webhook_name: str, status: int, reason: str) -> None:
        now = time.monotonic()
        key = (installation, reason)
        if now - rejections_logged.get(key, -60.0) < 60:
            return
        if len(rejections_logged) > 1024:
            rejections_logged.clear()
        rejections_logged[key] = now
        logger = getattr(ap, 'logger', None)
        if logger is not None:
            logger.warning(
                f'Plugin webhook rejected installation={installation} webhook={webhook_name[:128]} '
                f'method={quart.request.method} status={status} reason={reason}'
            )

    async def dispatch(installation_uuid: str, webhook_name: str, sub_path: str):
        if WEBHOOK_NAME_PATTERN.fullmatch(webhook_name) is None:
            return _error('webhook_not_found')
        connector = getattr(ap, 'plugin_connector', None)
        if connector is None:
            return _error('plugin_runtime_unavailable')
        resolved = connector.resolve_public_webhook(installation_uuid)
        if resolved is None:
            log_rejected(UNRESOLVED_INSTALLATION, webhook_name, 404, 'unknown_installation')
            return _error('webhook_not_found')
        normalized, known = resolved

        try:
            with admission.admit(normalized if known else UNRESOLVED_INSTALLATION):
                body = await _read_body()
                if body is None:
                    log_rejected(normalized, webhook_name, 413, 'body_too_large')
                    return quart.jsonify({'error': 'Request body too large'}), 413
                request = quart.request
                payload = {
                    'method': request.method.upper(),
                    'path': sub_path,
                    'query': dict(request.args.items(multi=True)),
                    'headers': {
                        key.lower(): value
                        for key, value in request.headers.items()
                        if key.lower() not in _DROPPED_REQUEST_HEADERS
                    },
                    'body_base64': base64.b64encode(body).decode('ascii'),
                    'remote_addr': request.remote_addr,
                }
                result = await connector.handle_public_webhook(normalized, webhook_name, payload)
        except WebhookRateLimitError:
            log_rejected(normalized, webhook_name, 429, 'rate_limited')
            response = quart.jsonify({'error': 'Too many webhook requests'})
            response.headers['Retry-After'] = '1'
            return response, 429
        except bounded_executor.BlockingWorkCapacityError as exc:
            return _http_status(429, 'blocking_work_capacity_exceeded', str(exc))
        except (ActionCallTimeoutError, TimeoutError):
            return _error('webhook_timeout')
        except Exception:  # noqa: BLE001 - 公开入口不泄露内部异常
            request_id = _request_id()
            logger = getattr(ap, 'logger', None)
            if logger is not None:
                logger.error(
                    f'Plugin webhook dispatch error request_id={request_id} installation={normalized} '
                    f'webhook={webhook_name}: {traceback.format_exc()}'
                )
            return _internal_error_response()

        if result is None:
            log_rejected(normalized, webhook_name, 404, 'unknown_installation')
            return _error('webhook_not_found')
        if result.get('error'):
            return _error(str(result['error']))
        return _plugin_response(result.get('response') or {})

    def _plugin_response(wire: dict):
        try:
            status = int(wire.get('status', 200))
            body = base64.b64decode(wire.get('body_base64') or '', validate=True)
            headers = safe_response_headers(wire.get('headers') or {})
        except (TypeError, ValueError, AttributeError, binascii.Error):
            return _error('webhook_handler_failed')
        if not 200 <= status <= 599 or len(body) > MAX_WEBHOOK_BODY_BYTES:
            return _error('webhook_handler_failed')
        return quart.Response(body, status=status, headers=headers)

    @app.route('/plugins/webhooks/<installation_uuid>/<webhook_name>', methods=_METHODS)
    async def handle_plugin_webhook(installation_uuid: str, webhook_name: str):
        return await dispatch(installation_uuid, webhook_name, '')

    @app.route(
        '/plugins/webhooks/<installation_uuid>/<webhook_name>/<path:sub_path>',
        methods=_METHODS,
    )
    async def handle_plugin_webhook_with_path(installation_uuid: str, webhook_name: str, sub_path: str):
        return await dispatch(installation_uuid, webhook_name, '/' + sub_path)


__all__ = ['ROUTE_EXTENSION', 'MAX_WEBHOOK_BODY_BYTES', 'register_routes']
