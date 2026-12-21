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
        self.slack_starts: list[dict] = []

    async def _context(self):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def create_or_update_channel(self, **kwargs):
        self.saved.append(kwargs)
        return {'uuid': 'bot-1', 'enabled': bool(kwargs.get('enable'))}

    async def start_slack_setup(self, **kwargs):
        self.slack_starts.append(kwargs)
        return {'session_id': 's-slack', 'bot_uuid': 'bot-slack', 'created': True}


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


class _SlackSetup:
    def __init__(self):
        self.status_payload: dict = {'status': 'waiting'}
        self.finished: list[tuple] = []
        self.owned_calls: list[str] = []
        self.discarded: list[str] = []
        self.fail_finish = False

    def owned(self, context, session_id):
        self.owned_calls.append(session_id)

    def discard(self, session_id):
        self.discarded.append(session_id)

    def status(self, context, session_id):
        return dict(self.status_payload)

    async def finish(self, session_id, code, error=None):
        from langbot.pkg.api.http.service.slack_setup import SlackSetupError

        if self.fail_finish:
            raise SlackSetupError('session_not_found')
        self.finished.append((session_id, code, error))


def _slack_app(monkeypatch, slack):
    app, service, _setup = _app(monkeypatch)
    monkeypatch.setattr(channels_api, 'get_slack_setup', lambda _ap: slack)
    return app, service, slack


def test_native_setup_kind_mapping():
    assert ProductChannelService._setup_kind('lark') == 'lark'
    assert ProductChannelService._setup_kind('lark-omni') == 'lark'
    assert ProductChannelService._setup_kind('dingtalk-omni') == 'dingtalk'
    assert ProductChannelService._setup_kind('wecombot') == 'wecombot'
    assert ProductChannelService._setup_kind('qqofficial-omni') == 'qqofficial'
    assert ProductChannelService._setup_kind('zalo-omni') == 'zalo'
    assert ProductChannelService._setup_kind('slack') == 'slack'
    assert ProductChannelService._setup_kind('slack-omni') == 'slack'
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


async def test_slack_setup_start_forwards_config_tokens_without_echoing_them(monkeypatch):
    app, service, slack = _slack_app(monkeypatch, _SlackSetup())
    response = await app.test_client().post(
        '/api/product/settings/channels/setup/slack/start',
        json={
            'adapter': 'slack-omni',
            'name': '知识中枢',
            'access_token': 'xoxe-access',
            'refresh_token': 'xoxe-refresh',
            'socket_mode': True,
            'redirect_url': 'https://kb.example.test/api/v1/platform/adapters/slack/setup/callback',
        },
    )
    assert response.status_code == 201
    payload = await response.get_json()
    assert payload['session_id'] == 's-slack'
    assert 'xoxe-access' not in json.dumps(payload)
    assert 'xoxe-refresh' not in json.dumps(payload)
    assert service.slack_starts == [
        {
            'adapter': 'slack-omni',
            'name': '知识中枢',
            'access_token': 'xoxe-access',
            'refresh_token': 'xoxe-refresh',
            'webhook_url': '',
            'socket_mode': True,
            'redirect_url': 'https://kb.example.test/api/v1/platform/adapters/slack/setup/callback',
        }
    ]


async def test_slack_setup_status_saves_native_credentials_and_stays_disabled(monkeypatch):
    app, service, slack = _slack_app(monkeypatch, _SlackSetup())
    slack.status_payload = {
        'status': 'success',
        'config': {
            'bot_token': 'xoxb-native',
            'signing_secret': 'native-signing',
            'socket_mode': True,
        },
    }
    response = await app.test_client().get(
        '/api/product/settings/channels/setup/slack/s-1?adapter=slack&name=Slack&enable=1'
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['status'] == 'success'
    assert 'xoxb-native' not in json.dumps(payload)
    assert 'native-signing' not in json.dumps(payload)
    assert service.saved == [
        {
            'platform': 'slack',
            'adapter_config': {
                'bot_token': 'xoxb-native',
                'signing_secret': 'native-signing',
                'socket_mode': True,
            },
            'name': 'Slack',
            'enable': False,
        }
    ]
    assert '尚未启用' in payload['message']


async def test_slack_setup_waiting_returns_authorize_url_without_secret_material(monkeypatch):
    app, _service, slack = _slack_app(monkeypatch, _SlackSetup())
    slack.status_payload = {
        'status': 'waiting',
        'authorize_url': 'https://slack.com/oauth/v2/authorize?client_id=x',
        'credentials': {'client_secret': 'must-not-leak'},
        'config': {'bot_token': 'must-not-leak'},
    }
    response = await app.test_client().get(
        '/api/product/settings/channels/setup/slack/s-1?adapter=slack&enable=0'
    )
    assert response.status_code == 200
    payload = await response.get_json()
    assert payload['authorize_url'].startswith('https://slack.com/oauth/v2/authorize')
    assert 'must-not-leak' not in json.dumps(payload)


async def test_slack_setup_callback_finishes_or_returns_failure(monkeypatch):
    app, _service, slack = _slack_app(monkeypatch, _SlackSetup())
    client = app.test_client()
    response = await client.get('/api/v1/platform/adapters/slack/setup/callback?state=s-1&code=c-1')
    assert response.status_code == 200
    assert 'Slack 授权完成' in await response.get_data(as_text=True)
    assert slack.finished == [('s-1', 'c-1', None)]

    slack.fail_finish = True
    response = await client.get('/api/v1/platform/adapters/slack/setup/callback?state=s-1&code=c-1')
    assert response.status_code == 400
    assert 'Slack 授权失败' in await response.get_data(as_text=True)


async def test_slack_setup_cancel_checks_owner_and_discards(monkeypatch):
    app, _service, slack = _slack_app(monkeypatch, _SlackSetup())
    response = await app.test_client().post('/api/product/settings/channels/setup/slack/s-1/cancel')
    assert response.status_code == 200
    assert slack.owned_calls == ['s-1']
    assert slack.discarded == ['s-1']
