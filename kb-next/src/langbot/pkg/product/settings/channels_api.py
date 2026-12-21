"""产品设置 API：渠道（第 15 步）。

页面在 17A 接入；这里先提供可复用的渠道配置、扫码登录、启停、状态与
审计日志。所有响应都不回显 token；新微信登录只走扫码，不读取旧桥登录态；
启停前由产品服务检查同一 iLink 账号的单轮询者。
"""

from __future__ import annotations

from quart import jsonify, request

from ...api.http.service.bot_errors import BotApplyError
from ...platform.credential_setup import CredentialSetupError
from ..channels import (
    WECHAT_PLATFORM,
    ChannelConflict,
    ChannelError,
    ChannelInvalid,
    ChannelNotFound,
    ChannelUnsupported,
    normalize_platform,
)
from .audit import record as audit_record

ROUTE_EXTENSION = 'product_channel_settings_routes'


def _audit(ap, action: str, object_id: str = '', fields=()) -> None:
    try:
        audit_record(ap, action=action, object_id=object_id, fields=fields)
    except Exception:  # noqa: BLE001 - 审计失败不阻断保存
        pass


def _service(ap):
    service = getattr(ap, 'product_channels', None)
    if service is None:
        from ..channels import ProductChannelService

        service = ProductChannelService(ap)
        ap.product_channels = service
    return service


def _error(exc: Exception):
    if isinstance(exc, CredentialSetupError):
        status = int(getattr(exc, 'status_code', 502) or 502)
        status = status if 400 <= status <= 599 else 502
        return (
            jsonify(
                {
                    'ok': False,
                    'error': 'wechat_qr_error',
                    'message': str(exc)[:300],
                }
            ),
            status,
        )
    if isinstance(exc, ChannelNotFound):
        return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 404
    if isinstance(exc, ChannelUnsupported):
        return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 400
    if isinstance(exc, ChannelConflict):
        return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 409
    if isinstance(exc, BotApplyError):
        return (
            jsonify(
                {
                    'ok': False,
                    'error': 'channel_apply_failed',
                    'message': '渠道已保存但运行时加载失败：' + str(exc)[:240],
                }
            ),
            400,
        )
    if isinstance(exc, (ChannelInvalid, ChannelError, ValueError)):
        return jsonify({'ok': False, 'error': getattr(exc, 'code', 'invalid_request'), 'message': str(exc)[:300]}), 400
    return None


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    async def _body() -> dict:
        body = await request.get_json(silent=True)
        return body if isinstance(body, dict) else {}

    @app.get('/api/product/settings/channels')
    async def product_channels_get():
        try:
            payload = await _service(ap).list_channels()
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('渠道列表读取失败')
            return jsonify({'ok': False, 'error': 'channels_unavailable', 'message': '渠道服务暂不可用'}), 503
        return jsonify({'ok': True, **payload})

    @app.get('/api/product/settings/channels/status')
    async def product_channels_status():
        return await product_channels_get()

    @app.get('/api/product/settings/channels/inbound')
    async def product_channels_inbound():
        try:
            limit = int(request.args.get('limit', 50))
        except (TypeError, ValueError):
            limit = 50
        try:
            service = _service(ap)
            values = await service._settings().values()
            return jsonify(
                {
                    'ok': True,
                    'inbound_allowlist': values.get('inbound_allowlist_json') or {},
                    'logs': await service.inbound_logs(limit=limit),
                    'legacy_bridge': await service.legacy_bridge_status(),
                }
            )
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'inbound_log_unavailable', 'message': '入站日志暂不可用'}), 503

    @app.post('/api/product/settings/channels')
    async def product_channels_post():
        body = await _body()
        platform = str(body.get('platform') or 'wechat').strip()
        credentials = body.get('credentials') if isinstance(body.get('credentials'), dict) else {}
        if not credentials:
            credentials = body.get('adapter_config') if isinstance(body.get('adapter_config'), dict) else body
        credentials = {
            key: value
            for key, value in credentials.items()
            if key not in ('platform', 'name', 'enable', 'owner_sender_id', 'sender_id')
        }
        owner = str(
            body.get('owner_sender_id')
            or body.get('sender_id')
            or credentials.get('user_id')
            or ''
        ).strip()
        try:
            service = _service(ap)
            if normalize_platform(platform) == WECHAT_PLATFORM:
                channel = await service.create_or_update_wechat(
                    token=str(credentials.get('token') or '').strip(),
                    base_url=str(credentials.get('base_url') or credentials.get('baseUrl') or '').strip(),
                    account_id=str(credentials.get('account_id') or credentials.get('accountId') or '').strip(),
                    owner_sender_id=owner,
                    name=str(body.get('name') or '').strip(),
                    enable=bool(body.get('enable', False)),
                )
            else:
                channel = await service.create_or_update_channel(
                    platform=platform,
                    adapter_config=credentials,
                    owner_sender_id=owner,
                    name=str(body.get('name') or '').strip(),
                    enable=bool(body.get('enable', False)),
                )
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('渠道创建失败')
            return jsonify({'ok': False, 'error': 'channel_create_failed', 'message': '渠道创建失败'}), 500
        _audit(ap, 'channel.create', str(channel.get('uuid') or ''), ['platform', 'owner_sender_id', 'enable'])
        return jsonify({'ok': True, **channel}), 201

    @app.post('/api/product/settings/channels/wechat/qr')
    async def product_channel_wechat_qr_start():
        try:
            payload = await _service(ap).start_wechat_qr()
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('微信扫码登录启动失败')
            return jsonify({'ok': False, 'error': 'wechat_qr_start_failed', 'message': '微信扫码登录启动失败'}), 503
        return jsonify(payload), 201

    @app.get('/api/product/settings/channels/wechat/qr/<session_id>')
    async def product_channel_wechat_qr_status(session_id: str):
        try:
            payload = await _service(ap).poll_wechat_qr(session_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('微信扫码状态查询失败')
            return jsonify({'ok': False, 'error': 'wechat_qr_status_failed', 'message': '微信扫码状态查询失败'}), 503
        return jsonify(payload)

    @app.post('/api/product/settings/channels/wechat/qr/<session_id>/cancel')
    async def product_channel_wechat_qr_cancel(session_id: str):
        try:
            payload = await _service(ap).cancel_wechat_qr(session_id)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'wechat_qr_cancel_failed', 'message': '取消扫码登录失败'}), 503
        return jsonify(payload)

    @app.get('/api/product/settings/channels/<bot_uuid>/status')
    async def product_channel_status(bot_uuid: str):
        try:
            service = _service(ap)
            context = await service._context()
            bot = await ap.bot_service.get_bot(context, bot_uuid, include_secret=True)
            if bot is None:
                raise ChannelNotFound('渠道 Bot 不存在')
            return jsonify({'ok': True, 'channel': await service.public_channel(bot)})
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'channel_status_unavailable', 'message': '渠道状态暂不可用'}), 503

    @app.put('/api/product/settings/channels/<bot_uuid>')
    async def product_channel_put(bot_uuid: str):
        body = await _body()
        adapter_config = (
            body.get('credentials') if isinstance(body.get('credentials'), dict) else body.get('adapter_config')
        )
        if not isinstance(adapter_config, dict):
            adapter_config = None
        try:
            channel = await _service(ap).update_channel(
                bot_uuid,
                name=str(body.get('name')).strip() if body.get('name') is not None else None,
                adapter_config=adapter_config,
                enabled=bool(body.get('enabled')) if 'enabled' in body else None,
            )
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('渠道配置保存失败')
            return jsonify({'ok': False, 'error': 'channel_update_failed', 'message': '渠道配置保存失败'}), 500
        _audit(ap, 'channel.update', bot_uuid, ['name', 'adapter_config', 'enabled'])
        return jsonify({'ok': True, 'channel': channel})

    async def _set_enabled(bot_uuid: str, enabled: bool):
        try:
            channel = await _service(ap).enable_bot(bot_uuid, enabled)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('渠道启停失败')
            return jsonify({'ok': False, 'error': 'channel_toggle_failed', 'message': '渠道启停失败'}), 500
        _audit(ap, 'channel.enable' if enabled else 'channel.disable', bot_uuid, ['enabled'])
        return jsonify({'ok': True, 'channel': channel})

    @app.post('/api/product/settings/channels/<bot_uuid>/enable')
    async def product_channel_enable(bot_uuid: str):
        return await _set_enabled(bot_uuid, True)

    @app.post('/api/product/settings/channels/<bot_uuid>/disable')
    async def product_channel_disable(bot_uuid: str):
        return await _set_enabled(bot_uuid, False)
