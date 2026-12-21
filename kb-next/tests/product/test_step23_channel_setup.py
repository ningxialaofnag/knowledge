"""渠道平台原生一键创建/绑定流程的产品对接。"""

from __future__ import annotations

import json
from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.channels import ProductChannelService
from langbot.pkg.product.settings import channels_api
from langbot.pkg.product.settings.channels_api import register_routes


class _ChannelService:
    def __init__(self):
        self.saved: list[dict] = []

    async def _context(self):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def create_or_update_channel(self, **kwargs):
        self.saved.append(kwargs)
        return {'uuid': 'bot-1', 'enabled': bool(kwargs.get('enable'))}


class _SetupService:
    def __init__(self):
        self.cancelled: list[str] = []
        self.status_payload: dict = {'status': 'success', 'app_id': 'app-1', 'app_secret': 'super-secret'}

    async def lark_start(self, request_context):
        return {'session_id': 's-1', 'qr_url': 'https://example.test/lark-login', 'expire_at': 123.0}

    async def lark_status(self, session_id, request_context):
        return dict(self.status_payload)

    async def lark_cancel(self, session_id, request_context):
        self.cancelled.append(session_id)
        return {}


def _app(monkeypatch):
    service = _ChannelService()
    setup = _SetupService()
    ap = SimpleNamespace(product_channels=service, logger=None)
    monkeypatch.setattr(channels_api, 'get_credential_setup', lambda _ap: setup)
    app = Quart(__name__)
    register_routes(app, ap)
    return app, service, setup


def test_native_setup_kind_mapping():
    assert ProductChannelService._setup_kind('lark') == 'lark'
    assert ProductChannelService._setup_kind('lark-omni') == 'lark'
    assert ProductChannelService._setup_kind('dingtalk-omni') == 'dingtalk'
    assert ProductChannelService._setup_kind('wecombot') == 'wecombot'
    assert ProductChannelService._setup_kind('qqofficial-omni') == 'qqofficial'
    assert ProductChannelService._setup_kind('zalo-omni') == 'zalo'
    assert ProductChannelService._setup_kind('telegram-omni') == ''


async def test_setup_start_returns_scannable_qr_without_credentials(monkeypatch):
    app, _service, _setup = _app(monkeypatch)
    response = await app.test_client().post('/api/product/settings/channels/setup/lark/start')
    assert response.status_code == 201
    payload = await response.get_json()
    assert payload['session_id'] == 's-1'
    assert payload['qr_data_url'].startswith('data:image/png;base64,')
    assert 'app_secret' not in json.dumps(payload)


async def test_setup_status_saves_credentials_server_side_and_hides_them(monkeypatch):
    app, service, _setup = _app(monkeypatch)
    response = await app.test_client().get(
        '/api/product/settings/channels/setup/lark/s-1?adapter=lark-omni&name=%E9%A3%9E%E4%B9%A6&enable=1'
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['status'] == 'success'
    assert payload['channel'] == {'uuid': 'bot-1', 'enabled': True}
    assert 'app_secret' not in json.dumps(payload)
    assert service.saved == [
        {
            'platform': 'lark-omni',
            'adapter_config': {'app_id': 'app-1', 'app_secret': 'super-secret'},
            'name': '飞书',
            'enable': True,
        }
    ]


async def test_setup_status_waiting_does_not_expose_secrets(monkeypatch):
    app, service, setup = _app(monkeypatch)
    setup.status_payload = {'status': 'waiting', 'secret': 'should-not-leak', 'token': 'should-not-leak'}
    response = await app.test_client().get(
        '/api/product/settings/channels/setup/lark/s-1?adapter=lark-omni&name=x&enable=0'
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['status'] == 'waiting'
    assert 'secret' not in json.dumps(payload)
    assert 'token' not in json.dumps(payload)
    assert service.saved == []


async def test_setup_rejects_mismatched_adapter_and_cancel_delegates(monkeypatch):
    app, _service, setup = _app(monkeypatch)
    client = app.test_client()
    response = await client.get('/api/product/settings/channels/setup/lark/s-1?adapter=dingtalk-omni')
    assert response.status_code == 400
    response = await client.post('/api/product/settings/channels/setup/lark/s-1/cancel')
    assert response.status_code == 200
    assert setup.cancelled == ['s-1']
