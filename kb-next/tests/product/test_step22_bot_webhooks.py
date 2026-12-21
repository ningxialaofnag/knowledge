"""LangBot 原生通信回调入口与回调 URL 对接。"""

from __future__ import annotations

from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.channels import ProductChannelService
from langbot.pkg.product.channels_webhook import register_routes
from langbot.pkg.utils.bounded_executor import current_blocking_work_scope


class _WebhookAdapter:
    def __init__(self):
        self.calls: list[tuple] = []

    async def handle_unified_webhook(self, bot_uuid, path, request):
        self.calls.append(
            (
                bot_uuid,
                path,
                request.path,
                current_blocking_work_scope(),
            )
        )
        return {'ok': True, 'bot_uuid': bot_uuid, 'path': path}


class _Runtime:
    def __init__(self, adapter, *, enable=True):
        self.adapter = adapter
        self.enable = enable
        self.workspace_uuid = 'ws-1'
        self.placement_generation = 7


class _PlatformMgr:
    def __init__(self, runtime=None):
        self.runtime = runtime

    async def resolve_public_bot(self, bot_uuid):
        if self.runtime is None:
            return None
        return self.runtime


class _WorkspaceService:
    def __init__(self):
        self.bindings: list[tuple[str, int]] = []

    async def get_execution_binding(self, workspace_uuid, *, expected_generation):
        self.bindings.append((workspace_uuid, expected_generation))
        return SimpleNamespace(workspace_uuid=workspace_uuid, placement_generation=expected_generation)


def _route_app(runtime=None):
    adapter = getattr(runtime, 'adapter', None)
    if runtime is not None and adapter is None:
        adapter = _WebhookAdapter()
        runtime.adapter = adapter
    platform_mgr = _PlatformMgr(runtime)
    workspace_service = _WorkspaceService()
    ap = SimpleNamespace(
        platform_mgr=platform_mgr,
        workspace_service=workspace_service,
        persistence_mgr=SimpleNamespace(),
        logger=None,
    )
    app = Quart(__name__)
    register_routes(app, ap)
    return app, platform_mgr, workspace_service, adapter


async def test_webhook_route_dispatches_to_native_adapter_and_sets_scope():
    adapter = _WebhookAdapter()
    runtime = _Runtime(adapter)
    app, platform_mgr, workspace_service, _ = _route_app(runtime)
    client = app.test_client()

    response = await client.post('/bots/bot-1/sync', json={'hello': 'world'})
    assert response.status_code == 200
    assert await response.get_json() == {'ok': True, 'bot_uuid': 'bot-1', 'path': 'sync'}
    assert adapter.calls == [('bot-1', 'sync', '/bots/bot-1/sync', 'ws-1')]
    assert workspace_service.bindings == [('ws-1', 7)]
    assert platform_mgr.runtime is runtime


async def test_webhook_route_uses_empty_path_for_root_callback():
    adapter = _WebhookAdapter()
    app, _, _, _ = _route_app(_Runtime(adapter))
    response = await app.test_client().get('/bots/bot-1')
    assert response.status_code == 200
    assert adapter.calls[0][1] == ''
    assert adapter.calls[0][2] == '/bots/bot-1'


async def test_webhook_route_rejects_missing_disabled_and_unsupported_bots():
    app, _, _, _ = _route_app(None)
    assert (await app.test_client().post('/bots/bot-1')).status_code == 404

    adapter = _WebhookAdapter()
    app, _, _, _ = _route_app(_Runtime(adapter, enable=False))
    assert (await app.test_client().post('/bots/bot-1')).status_code == 403

    class _Unsupported:
        pass

    app, _, _, _ = _route_app(_Runtime(_Unsupported()))
    response = await app.test_client().post('/bots/bot-1')
    assert response.status_code == 501
    assert (await response.get_json())['error'] == 'Adapter does not support unified webhook'


def test_onebot_reverse_ws_route_is_registered():
    app, _, _, _ = _route_app(_Runtime(_WebhookAdapter()))
    rules = {str(rule) for rule in app.url_map.iter_rules()}
    assert '/bots/<bot_uuid>/onebot/v11/ws' in rules


class _InfoPlatformMgr:
    def __init__(self, infos):
        self.infos = infos

    def get_available_adapters_info(self):
        return list(self.infos.values())


def _channel_app(infos, *, api=None):
    ap = SimpleNamespace(
        platform_mgr=_InfoPlatformMgr(infos),
        instance_config=SimpleNamespace(data={'api': api or {}}),
        logger=None,
    )
    return ap


async def test_callback_urls_follow_native_manifest_and_webhook_prefix():
    infos = {
        'wecom-omni': {
            'name': 'wecom-omni',
            'spec': {'config': [{'name': 'webhook_url', 'type': 'webhook-url'}]},
        },
        'onebot-v11': {
            'name': 'onebot-v11',
            'spec': {'config': [{'name': '__system.onebot_ws_url', 'type': 'string'}]},
        },
        'telegram-omni': {
            'name': 'telegram-omni',
            'spec': {'config': [{'name': 'token', 'type': 'string'}]},
        },
    }
    service = ProductChannelService(
        _channel_app(infos, api={'port': 8765, 'webhook_prefix': 'https://kb.example.test/'}),
        legacy_health_url='',
    )
    assert service.callback_urls('bot-1', 'wecom-omni') == {
        'webhook': {
            'path': '/bots/bot-1',
            'url': 'https://kb.example.test/bots/bot-1',
            'extra_url': '',
        }
    }
    assert service.callback_urls('bot-1', 'onebot-v11') == {
        'websocket': {
            'path': '/bots/bot-1/onebot/v11/ws',
            'url': 'wss://kb.example.test/bots/bot-1/onebot/v11/ws',
            'extra_url': '',
        }
    }
    assert service.callback_urls('bot-1', 'telegram-omni') == {}


async def test_callback_urls_include_extra_prefix():
    infos = {
        'wecom-omni': {
            'name': 'wecom-omni',
            'spec': {'config': [{'name': 'webhook_url', 'type': 'webhook-url'}]},
        },
    }
    service = ProductChannelService(
        _channel_app(
            infos,
            api={
                'port': 8765,
                'webhook_prefix': 'http://192.168.1.18:8765',
                'extra_webhook_prefix': 'https://kb.example.test',
            },
        ),
        legacy_health_url='',
    )
    urls = service.callback_urls('bot-1', 'wecom-omni')['webhook']
    assert urls['url'] == 'http://192.168.1.18:8765/bots/bot-1'
    assert urls['extra_url'] == 'https://kb.example.test/bots/bot-1'


async def test_channel_secrets_are_masked_and_not_public():
    infos = {
        'http_bot': {
            'name': 'http_bot',
            'spec': {
                'config': [
                    {'name': 'inbound_secret', 'type': 'string', 'required': True},
                    {'name': 'callback_url', 'type': 'string', 'required': True},
                ]
            },
        },
        'line-omni': {
            'name': 'line-omni',
            'spec': {'config': [{'name': 'channel_access_token', 'type': 'string', 'required': True}]},
        },
    }
    service = ProductChannelService(_channel_app(infos), legacy_health_url='')
    public, secrets_set = service._public_config(
        'http_bot',
        {'inbound_secret': 'very-secret', 'callback_url': 'https://example.test/callback'},
    )
    assert 'inbound_secret' not in public
    assert public == {'callback_url': 'https://example.test/callback'}
    assert secrets_set == {'inbound_secret': True}
    assert service._public_config('line-omni', {'channel_access_token': 'token'})[0] == {}
