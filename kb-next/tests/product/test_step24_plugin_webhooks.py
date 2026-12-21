"""插件 Webhook 公开入口与安装归属解析。"""

from __future__ import annotations

import base64
from types import SimpleNamespace

from quart import Quart

from langbot.pkg.product.plugin_webhooks import register_routes


class _Connector:
    def __init__(self, resolved=('installation-1', True), result=None):
        self.resolved = resolved
        self.result = result if result is not None else {
            'response': {
                'status': 200,
                'body_base64': base64.b64encode(b'plugin-ok').decode('ascii'),
                'headers': {'content-type': 'text/plain'},
            }
        }
        self.calls: list[tuple] = []

    def resolve_public_webhook(self, installation_uuid):
        return self.resolved

    async def handle_public_webhook(self, normalized, webhook_name, payload):
        self.calls.append((normalized, webhook_name, payload))
        return self.result


def _app(connector):
    ap = SimpleNamespace(plugin_connector=connector, logger=None)
    app = Quart(__name__)
    register_routes(app, ap)
    return app


async def test_plugin_webhook_dispatches_payload_and_returns_plugin_response():
    connector = _Connector()
    app = _app(connector)
    response = await app.test_client().post(
        '/plugins/webhooks/installation-1/demo-hook/events?x=1',
        data=b'{"hello":"world"}',
        headers={
            'Content-Type': 'application/json',
            'Cookie': 'session=secret',
            'X-Webhook-Signature': 'signed',
        },
    )
    assert response.status_code == 200
    assert await response.get_data() == b'plugin-ok'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['Content-Security-Policy'].startswith('sandbox;')

    normalized, webhook_name, payload = connector.calls[0]
    assert normalized == 'installation-1'
    assert webhook_name == 'demo-hook'
    assert payload['method'] == 'POST'
    assert payload['path'] == '/events'
    assert payload['query'] == {'x': '1'}
    assert payload['headers']['x-webhook-signature'] == 'signed'
    assert 'cookie' not in payload['headers']
    assert base64.b64decode(payload['body_base64']) == b'{"hello":"world"}'


async def test_plugin_webhook_unknown_name_and_installation_return_404():
    connector = _Connector()
    app = _app(connector)
    client = app.test_client()
    assert (await client.post('/plugins/webhooks/installation-1/bad name')).status_code == 404

    connector.resolved = None
    response = await client.post('/plugins/webhooks/unknown/demo-hook')
    assert response.status_code == 404
    assert connector.calls == []


async def test_plugin_webhook_maps_plugin_errors_without_leaking():
    connector = _Connector(result={'error': 'plugin_disabled'})
    app = _app(connector)
    response = await app.test_client().post('/plugins/webhooks/installation-1/demo-hook')
    assert response.status_code == 403
    assert await response.get_json() == {'error': 'Plugin is disabled'}
