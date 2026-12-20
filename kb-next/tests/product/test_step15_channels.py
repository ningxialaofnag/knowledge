"""第 15 步：渠道入站门禁、单轮询者判定与路由工作流接线。"""

from __future__ import annotations

import fcntl
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from langbot.pkg.api.application.product_operations import operations as product_operations
from langbot.pkg.product.channels import (
    ChannelConflict,
    ChannelInvalid,
    ProductChannelService,
    normalize_platform,
)
from langbot.pkg.product.webchat import ROUTE_WORKFLOW_VERSION, ProductWebChatService


class _Settings:
    def __init__(self, values: dict):
        self._values = values

    async def values(self):
        return dict(self._values)

    async def write(self, values: dict, *, updated_by: str = 'test'):
        self._values.update(values)
        return dict(self._values)


class _WebChat:
    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def ensure_route_workflow(self):
        return 'route-1'


class _BotService:
    def __init__(self, bots: list[dict]):
        self._bots = bots

    async def get_bots(self, context, include_secret: bool = False):
        return [dict(bot) for bot in self._bots]


class _MutableBotService(_BotService):
    def __init__(self, bots: list[dict]):
        super().__init__(bots)
        self.updates: list[tuple[str, dict]] = []

    async def get_bot(self, context, bot_uuid: str, include_secret: bool = False):
        bot = next((item for item in self._bots if item['uuid'] == bot_uuid), None)
        return dict(bot) if bot is not None else None

    async def update_bot(self, context, bot_uuid: str, data: dict):
        self.updates.append((bot_uuid, dict(data)))
        for bot in self._bots:
            if bot['uuid'] == bot_uuid:
                bot.update(data)
                return
        raise AssertionError(f'unknown bot {bot_uuid}')


def _app(values: dict, bots: list[dict] | None = None) -> SimpleNamespace:
    app = SimpleNamespace(
        product_settings=_Settings(values),
        product_web_chat=_WebChat(),
        logger=None,
    )
    if bots is not None:
        app.bot_service = _BotService(bots)
    return app


async def test_gate_denies_empty_allowlist_and_allows_listed_sender(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}),
        data_root=tmp_path,
        legacy_health_url='',
    )
    denied = await service.inbound_gate(
        platform='OpenClawWeixinAdapter', sender_id='u1', chat_type='private', chat_id='u1'
    )
    assert denied['allowed'] is False
    assert denied['code'] == 'not_in_allowlist'
    service._settings()._values['inbound_allowlist_json'] = {'wechat': ['u1']}
    allowed = await service.inbound_gate(
        platform='OpenClawWeixinAdapter', sender_id='u1', chat_type='private', chat_id='u1'
    )
    assert allowed['allowed'] is True
    assert allowed['platform'] == 'wechat'
    logs = await service.inbound_logs(limit=10)
    assert [(item['allowed'], item['code']) for item in logs] == [
        (False, 'not_in_allowlist'),
        (True, 'allowed'),
    ]


async def test_gate_denies_stranger_and_group_by_default(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {'wechat': ['u1']}, 'feature_flags_json': {}}),
        data_root=tmp_path,
        legacy_health_url='',
    )
    stranger = await service.inbound_gate(platform='wechat', sender_id='u2', chat_type='private')
    group = await service.inbound_gate(platform='wechat', sender_id='u1', chat_type='group')
    assert stranger['code'] == 'not_in_allowlist'
    assert group['code'] == 'group_disabled'


async def test_gate_denies_missing_or_unknown_chat_type(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {'wechat': ['u1']}, 'feature_flags_json': {}}),
        data_root=tmp_path,
        legacy_health_url='',
    )
    empty_chat = await service.inbound_gate(platform='wechat', sender_id='u1', chat_type='')
    assert empty_chat['code'] == 'unsupported_chat_type'
    assert (
        await service.inbound_gate(platform='', sender_id='u1', chat_type='private')
    )['code'] == 'unsupported_platform'
    assert (
        await service.inbound_gate(platform='wechat', sender_id='', chat_type='private')
    )['code'] == 'missing_sender'


async def test_group_allow_flag_only_opens_configured_senders(tmp_path):
    service = ProductChannelService(
        _app(
            {
                'inbound_allowlist_json': {'wechat': ['u1']},
                'feature_flags_json': {'group_allow': True},
            }
        ),
        data_root=tmp_path,
        legacy_health_url='',
    )
    allowed = await service.inbound_gate(platform='wechat', sender_id='u1', chat_type='group')
    stranger = await service.inbound_gate(platform='wechat', sender_id='u2', chat_type='group')
    assert allowed['allowed'] is True
    assert stranger['code'] == 'not_in_allowlist'


async def test_add_inbound_sender_preserves_other_platforms(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {'qq': ['q1'], 'wechat': ['u1']}}),
        data_root=tmp_path,
        legacy_health_url='',
    )
    values = await service.add_inbound_sender('OpenClawWeixinAdapter', 'u2')
    assert values['inbound_allowlist_json'] == {'qq': ['q1'], 'wechat': ['u1', 'u2']}


def test_platform_aliases():
    assert normalize_platform('OpenClawWeixinAdapter') == 'wechat'
    assert normalize_platform('openclaw-weixin') == 'wechat'
    assert normalize_platform('LarkAdapter') == 'feishu'
    assert normalize_platform('wecom') == 'wecom'
    assert normalize_platform('unknown') == 'unknown'


async def test_poller_conflicts_detects_same_account_enabled_bot(tmp_path):
    service = ProductChannelService(
        _app(
            {'inbound_allowlist_json': {}, 'feature_flags_json': {}},
            bots=[
                {
                    'uuid': 'self',
                    'name': '微信',
                    'adapter': 'openclaw-weixin',
                    'enable': False,
                    'adapter_config': {'token': 't', 'account_id': 'a1'},
                },
                {
                    'uuid': 'other',
                    'name': '同账号',
                    'adapter': 'openclaw-weixin',
                    'enable': True,
                    'adapter_config': {'token': 't2', 'account_id': 'a1'},
                },
                {
                    'uuid': 'different',
                    'name': '别的账号',
                    'adapter': 'openclaw-weixin',
                    'enable': True,
                    'adapter_config': {'token': 't3', 'account_id': 'a2'},
                },
                {
                    'uuid': 'disabled',
                    'name': '停用',
                    'adapter': 'openclaw-weixin',
                    'enable': False,
                    'adapter_config': {'token': 't4', 'account_id': 'a1'},
                },
            ],
        ),
        data_root=tmp_path,
        legacy_health_url='',
    )
    conflicts = await service.poller_conflicts(
        {
            'uuid': 'self',
            'adapter': 'openclaw-weixin',
            'adapter_config': {'token': 't', 'account_id': 'a1'},
        }
    )
    assert [item['kind'] for item in conflicts] == ['product_bot']
    assert conflicts[0]['uuid'] == 'other'


async def test_poller_conflict_requires_account_id(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, bots=[]),
        data_root=tmp_path,
        legacy_health_url='',
    )
    with pytest.raises(ChannelInvalid):
        await service.poller_conflicts(
            {'uuid': 'self', 'adapter': 'openclaw-weixin', 'adapter_config': {'token': 't'}}
        )


def test_route_workflow_v3_has_gate_before_conversation_ensure():
    graph = ProductWebChatService._route_workflow_graph('agent-id', 'writing-id')
    ids = [node['id'] for node in graph['nodes']]
    assert 'gate' in ids
    gate = next(node for node in graph['nodes'] if node['id'] == 'gate')
    assert gate['config']['operation'] == 'product.inbound.gate'
    ensure = next(node for node in graph['nodes'] if node['id'] == 'ensure')
    assert ensure['config']['params']['source'] == '{{ gate.result.platform }}'
    edges = {(edge['from'], edge.get('branch'), edge['to']) for edge in graph['edges']}
    assert ('start', None, 'gate') in edges
    assert ('gate', None, 'gate_branch') in edges
    assert ('gate_branch', 'allowed', 'ensure') in edges
    assert ('gate_branch', 'else', 'reply_denied') in edges
    assert ('start', None, 'ensure') not in edges
    assert ROUTE_WORKFLOW_VERSION == 3


def test_operation_registry_has_inbound_gate():
    names = [operation.operation_id for operation in product_operations()]
    assert 'product.inbound.gate' in names


class _Credential:
    def __init__(self, status: dict):
        self.status = status

    async def weixin_start(self, request_context):
        return {'session_id': 'qr-1', 'qr_data_url': 'data:image/png;base64,AAA', 'expire_at': 1.0}

    async def weixin_status(self, session_id: str, request_context):
        return dict(self.status)

    async def weixin_cancel(self, session_id: str, request_context):
        return {}


async def test_qr_start_returns_qr(tmp_path):
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.credential_setup_service = _Credential({})
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')
    started = await service.start_wechat_qr()
    assert started['session_id'] == 'qr-1'
    assert started['qr_data_url'].startswith('data:image/')


async def test_qr_success_stores_token_but_never_echoes_it(tmp_path, monkeypatch):
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.credential_setup_service = _Credential(
        {
            'status': 'success',
            'token': 'secret-token',
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': 'bot@im.bot',
            'user_id': 'owner@im.wechat',
        }
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')
    calls: list[dict] = []

    async def fake_create_or_update(**kwargs):
        calls.append(kwargs)
        return {
            'ok': True,
            'uuid': 'bot-uuid',
            'created': True,
            'updated': False,
            'allowlist_seeded': True,
            'account_id': 'bot@im.bot',
            'channel': {
                'uuid': 'bot-uuid',
                'platform': 'wechat',
                'enabled': True,
                'account_id': 'bot@im.bot',
            },
        }

    monkeypatch.setattr(service, 'create_or_update_wechat', fake_create_or_update)
    result = await service.poll_wechat_qr('qr-1')
    assert result['status'] == 'success'
    assert result['enabled'] is True
    assert calls[0]['token'] == 'secret-token'
    assert calls[0]['owner_sender_id'] == 'owner@im.wechat'
    assert calls[0]['enable'] is True
    assert 'secret-token' not in json.dumps(result)


async def test_qr_conflict_saves_disabled_token_instead_of_dropping_it(tmp_path, monkeypatch):
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.credential_setup_service = _Credential(
        {
            'status': 'success',
            'token': 'secret-token',
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': 'bot@im.bot',
            'user_id': 'owner@im.wechat',
        }
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')
    calls: list[dict] = []

    async def fake_create_or_update(**kwargs):
        calls.append(kwargs)
        if kwargs['enable']:
            raise ChannelConflict('same account already polling')
        return {
            'ok': True,
            'uuid': 'bot-uuid',
            'created': True,
            'updated': False,
            'allowlist_seeded': True,
            'account_id': 'bot@im.bot',
            'channel': {
                'uuid': 'bot-uuid',
                'platform': 'wechat',
                'enabled': False,
                'account_id': 'bot@im.bot',
            },
        }

    monkeypatch.setattr(service, 'create_or_update_wechat', fake_create_or_update)
    result = await service.poll_wechat_qr('qr-1')
    assert result['status'] == 'saved_disabled'
    assert result['enabled'] is False
    assert [call['enable'] for call in calls] == [True, False]
    assert [call['token'] for call in calls] == ['secret-token', 'secret-token']
    assert 'secret-token' not in json.dumps(result)


def _wechat_bot(uuid: str, account: str, *, enabled: bool) -> dict:
    return {
        'uuid': uuid,
        'name': f'微信 {uuid}',
        'adapter': 'openclaw-weixin',
        'enable': enabled,
        'adapter_config': {
            'token': f'token-{uuid}',
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': account,
        },
        'event_bindings': [
            {
                'id': 'binding-1',
                'event_pattern': 'message.received',
                'target_type': 'workflow',
                'target_uuid': 'route-1',
                'filters': [],
                'priority': 10,
                'enabled': True,
                'description': 'route',
            }
        ],
    }


def test_audit_append_is_thread_safe(tmp_path):
    service = ProductChannelService(
        _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}),
        data_root=tmp_path,
        legacy_health_url='',
    )

    def append(index: int) -> None:
        service._append_audit_sync(
            {
                'time': '2026-12-20T00:00:00+00:00',
                'platform': 'wechat',
                'sender_id': f'u{index}',
                'allowed': True,
                'code': 'allowed',
            }
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(append, range(64)))

    path = tmp_path / 'channels' / 'inbound-audit.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    assert len(rows) == 64
    assert {row['sender_id'] for row in rows} == {f'u{index}' for index in range(64)}


async def test_qr_conflict_disables_existing_enabled_bot(tmp_path, monkeypatch):
    bots = [_wechat_bot('bot-1', 'acct-1', enabled=True)]
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.bot_service = _MutableBotService(bots)
    app.credential_setup_service = _Credential(
        {
            'status': 'success',
            'token': 'new-token',
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': 'acct-1',
            'user_id': 'owner@im.wechat',
        }
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    async def legacy_running():
        return {
            'checked': True,
            'reachable': True,
            'account_id': 'acct-1',
            'pid': 424242,
            'logged_in': True,
        }

    monkeypatch.setattr(service, 'legacy_bridge_status', legacy_running)
    result = await service.poll_wechat_qr('qr-1')

    assert result['status'] == 'saved_disabled'
    assert result['enabled'] is False
    assert result['channel']['enabled'] is False
    assert result['bot_created'] is False
    assert bots[0]['enable'] is False
    assert bots[0]['adapter_config']['token'] == 'new-token'
    assert any(
        bot_uuid == 'bot-1' and data.get('enable') is False
        for bot_uuid, data in app.bot_service.updates
    )


async def test_update_channel_rejects_conflict_for_enabled_config_change(tmp_path):
    bots = [
        _wechat_bot('bot-a', 'acct-1', enabled=True),
        _wechat_bot('bot-b', 'acct-2', enabled=True),
    ]
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.bot_service = _MutableBotService(bots)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    with pytest.raises(ChannelConflict):
        await service.update_channel('bot-a', adapter_config={'account_id': 'acct-2'})

    assert app.bot_service.updates == []
    assert bots[0]['adapter_config']['account_id'] == 'acct-1'


async def test_enabled_channel_updates_while_its_own_poller_lock_is_held(tmp_path):
    bots = [_wechat_bot('bot-a', 'acct-1', enabled=True)]
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.bot_service = _MutableBotService(bots)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')
    lock_path = service._poller_lock_path('acct-1')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open('a+')
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        channel = await service.update_channel(
            'bot-a',
            name='改名',
            adapter_config={'token': 'new-token'},
        )
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()

    assert channel['name'] == '改名'
    assert channel['enabled'] is True
    assert bots[0]['adapter_config']['token'] == 'new-token'


async def test_qr_rescan_of_enabled_bot_ignores_its_own_poller_lock(tmp_path):
    bots = [_wechat_bot('bot-a', 'acct-1', enabled=True)]
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}})
    app.bot_service = _MutableBotService(bots)
    app.credential_setup_service = _Credential(
        {
            'status': 'success',
            'token': 'new-token',
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': 'acct-1',
            'user_id': 'owner@im.wechat',
        }
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')
    lock_path = service._poller_lock_path('acct-1')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open('a+')
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        result = await service.poll_wechat_qr('qr-1')
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()

    assert result['status'] == 'success'
    assert result['enabled'] is True
    assert bots[0]['enable'] is True
    assert bots[0]['adapter_config']['token'] == 'new-token'
