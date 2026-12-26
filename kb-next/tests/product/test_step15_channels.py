"""第 15 步：渠道入站门禁、单轮询者判定与路由工作流接线。"""

from __future__ import annotations

import fcntl
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from langbot.pkg.api.application.product_operations import operations as product_operations
from langbot.pkg.product.channels import (
    CHANNEL_BOT_NAME,
    PLATFORM_CATALOG,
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

    async def update(self, key: str, updater, *, updated_by: str = 'test'):
        self._values[key] = updater(self._values.get(key))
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


class _CreateBotService(_MutableBotService):
    def __init__(self, bots: list[dict], *, fail_enable: bool = False):
        super().__init__(bots)
        self.created: list[dict] = []
        self.fail_enable = fail_enable

    async def create_bot(self, context, data: dict):
        bot = {'uuid': f'bot-{len(self._bots) + 1}', **dict(data)}
        self._bots.append(bot)
        self.created.append(dict(data))
        return bot['uuid']

    async def update_bot(self, context, bot_uuid: str, data: dict):
        if self.fail_enable and data.get('enable') is True:
            self.updates.append((bot_uuid, dict(data)))
            raise RuntimeError('adapter import failed')
        await super().update_bot(context, bot_uuid, data)


class _InfoPlatformMgr:
    def __init__(self, infos: dict[str, dict]):
        self.infos = infos

    def get_available_adapters_info(self):
        return list(self.infos.values())

    def _get_adapter_class(self, name: str):
        if name not in self.infos:
            raise KeyError(name)
        return object


_QQ_INFO = {
    'name': 'qqofficial-omni',
    'spec': {
        'config': [
            {'name': '__system.outbound_ips', 'type': 'array[string]', 'required': False},
            {'name': 'one-click-bind', 'type': 'qr-code-login', 'required': False},
            {
                'name': 'enable-markdown-rendering',
                'label': {'zh_Hans': '启用 Markdown 渲染'},
                'type': 'boolean',
                'required': True,
                'default': False,
            },
            {'name': 'appid', 'label': {'zh_Hans': '应用 ID'}, 'type': 'string', 'required': True, 'default': ''},
            {'name': 'secret', 'label': {'zh_Hans': '密钥'}, 'type': 'string', 'required': True, 'default': ''},
            {'name': 'enable-webhook', 'type': 'boolean', 'required': True, 'default': False},
            {
                'name': 'webhook_url',
                'type': 'webhook-url',
                'required': False,
                'show_if': {'field': 'enable-webhook', 'operator': 'eq', 'value': True},
            },
        ]
    },
}

_DINGTALK_INFO = {
    'name': 'dingtalk-omni',
    'spec': {
        'config': [
            {'name': 'one-click-create', 'type': 'qr-code-login', 'required': False},
            {'name': 'client_id', 'label': {'zh_Hans': '客户端ID'}, 'type': 'string', 'required': True, 'default': ''},
            {
                'name': 'client_secret',
                'label': {'zh_Hans': '客户端密钥'},
                'type': 'string',
                'required': True,
                'default': '',
            },
            {'name': 'markdown_card', 'type': 'boolean', 'required': False, 'default': True},
        ]
    },
}

_TELEGRAM_INFO = {
    'name': 'telegram-omni',
    'metadata': {
        'name': 'telegram-omni',
        'label': {'zh_Hans': '电报', 'en_US': 'Telegram'},
        'description': {'zh_Hans': '电报 Bot 适配器，支持事件驱动编排'},
    },
    'spec': {
        'config': [
            {'name': 'token', 'label': {'zh_Hans': '令牌'}, 'type': 'string', 'required': True, 'default': ''},
        ]
    },
}

_LINE_INFO = {
    'name': 'line-omni',
    'metadata': {'name': 'line-omni', 'label': {'zh_Hans': 'LINE', 'en_US': 'LINE'}},
    'spec': {
        'config': [
            {
                'name': 'channel_secret',
                'label': {'zh_Hans': '频道密钥'},
                'type': 'string',
                'required': True,
                'default': '',
            },
            {'name': 'webhook_url', 'type': 'webhook-url', 'required': False},
        ]
    },
}

_SLACK_INFO = {
    'name': 'slack',
    'metadata': {'name': 'slack', 'label': {'zh_Hans': 'Slack', 'en_US': 'Slack'}},
    'spec': {
        'config': [
            {'name': 'quick_setup', 'type': 'qr-code-login', 'required': False},
            {'name': 'socket_mode', 'label': {'zh_Hans': '长连接模式'}, 'type': 'boolean', 'default': False},
            {'name': 'app_token', 'label': {'zh_Hans': 'App-Level Token'}, 'type': 'string', 'default': ''},
            {'name': 'bot_token', 'label': {'zh_Hans': '机器人令牌'}, 'type': 'string', 'required': True},
            {'name': 'signing_secret', 'label': {'zh_Hans': '密钥'}, 'type': 'string', 'default': ''},
        ]
    },
}


def _app(values: dict, bots: list[dict] | None = None, platform_mgr=None) -> SimpleNamespace:
    app = SimpleNamespace(
        product_settings=_Settings(values),
        product_web_chat=_WebChat(),
        logger=None,
    )
    if bots is not None:
        app.bot_service = _BotService(bots)
    if platform_mgr is not None:
        app.platform_mgr = platform_mgr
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


def test_wechat_channel_is_labeled_as_bot_not_chat_record_sync():
    item = next(row for row in PLATFORM_CATALOG if row['id'] == 'wechat')
    assert '机器人' in item['label']
    assert '不读聊天记录' in item['label']
    assert '不会读取或同步个人微信聊天记录' in item['note']
    assert '机器人' in CHANNEL_BOT_NAME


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


def _native_qq_bot(*, enabled: bool = False) -> dict:
    return {
        'uuid': 'bot-qq',
        'name': 'QQ 渠道',
        'adapter': 'qqofficial-omni',
        'enable': enabled,
        'adapter_config': {
            'appid': 'app-1',
            'secret': 'top-secret',
            'enable-markdown-rendering': False,
            'enable-webhook': False,
            'enable-stream-reply': False,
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


async def test_native_channel_catalog_exposes_schema_and_masks_secrets(tmp_path):
    infos = _InfoPlatformMgr({'qqofficial-omni': _QQ_INFO, 'dingtalk-omni': _DINGTALK_INFO})
    app = _app(
        {'inbound_allowlist_json': {}, 'feature_flags_json': {}},
        bots=[_native_qq_bot()],
        platform_mgr=infos,
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    data = await service.list_channels()
    qq = next(item for item in data['platforms'] if item['id'] == 'qq')
    assert qq['adapter'] == 'qqofficial-omni'
    assert qq['available'] is True
    assert qq['configured'] is True
    names = [field['name'] for field in qq['schema']]
    assert 'webhook_url' not in names
    assert '__system.outbound_ips' not in names
    secret = next(field for field in qq['schema'] if field['name'] == 'secret')
    assert secret['secret'] is True
    assert secret['label'] == '密钥'
    payload = json.dumps(data, ensure_ascii=False)
    assert 'top-secret' not in payload
    channel = next(item for item in data['channels'] if item['uuid'] == 'bot-qq')
    assert channel['config_public']['appid'] == 'app-1'
    assert channel['config_secrets_set']['secret'] is True
    assert channel['transport_label'] == '长连接'
    wecom = next(item for item in data['platforms'] if item['id'] == 'wecom')
    wecombot = next(item for item in data['platforms'] if item['id'] == 'wecombot')
    assert wecom['adapter'] == 'wecom-omni'
    assert wecom['public_callback'] is True
    assert wecombot['adapter'] == 'wecombot-omni'
    assert wecombot['public_callback'] is False
    assert wecombot['platform_key'] == 'wecombot'


async def test_native_channel_catalog_includes_adapter_outside_old_allowlist(tmp_path):
    infos = _InfoPlatformMgr({'telegram-omni': _TELEGRAM_INFO, 'line-omni': _LINE_INFO})
    app = _app(
        {'inbound_allowlist_json': {}, 'feature_flags_json': {}},
        bots=[],
        platform_mgr=infos,
    )
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    data = await service.list_channels()
    platforms = {item['adapter']: item for item in data['platforms']}
    telegram = platforms['telegram-omni']
    assert telegram['id'] == 'telegram-omni'
    assert telegram['label'] == '电报（telegram-omni）'
    assert telegram['transport'] == 'native'
    assert telegram['available'] is True
    assert [field['name'] for field in telegram['schema']] == ['token']
    line = platforms['line-omni']
    assert line['id'] == 'line-omni'
    assert line['public_callback'] is True
    assert line['transport'] == 'webhook'
    assert 'webhook_url' not in [field['name'] for field in line['schema']]
    # 既有的产品目录仍然保留，全量展开不会丢掉原有渠道。
    assert 'wechat' in {item['id'] for item in data['platforms']}


async def test_create_channel_outside_old_allowlist_uses_native_adapter(tmp_path):
    infos = _InfoPlatformMgr({'telegram-omni': _TELEGRAM_INFO})
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, platform_mgr=infos)
    bots: list[dict] = []
    app.bot_service = _CreateBotService(bots)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    result = await service.create_or_update_channel(
        platform='telegram-omni',
        adapter_config={'token': 'tg-token'},
        enable=False,
    )
    assert result['created'] is True
    assert bots[0]['adapter'] == 'telegram-omni'
    assert bots[0]['adapter_config']['token'] == 'tg-token'
    assert result['channel']['platform'] == 'telegram-omni'


async def test_create_native_channel_uses_bot_table_and_route_binding(tmp_path):
    infos = _InfoPlatformMgr({'dingtalk-omni': _DINGTALK_INFO})
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, platform_mgr=infos)
    bots: list[dict] = []
    app.bot_service = _CreateBotService(bots)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    result = await service.create_or_update_channel(
        platform='dingtalk',
        adapter_config={'client_id': 'cid', 'client_secret': 'csecret'},
        enable=False,
    )
    assert result['created'] is True
    assert len(bots) == 1
    bot = bots[0]
    assert bot['adapter'] == 'dingtalk-omni'
    assert bot['adapter_config']['client_id'] == 'cid'
    assert bot['adapter_config']['markdown_card'] is True
    assert bot['enable'] is False
    assert bot['event_bindings'][0]['target_uuid'] == 'route-1'
    assert 'csecret' not in json.dumps(result, ensure_ascii=False)


async def test_update_native_channel_keeps_secret_and_validates_required(tmp_path):
    infos = _InfoPlatformMgr({'qqofficial-omni': _QQ_INFO, 'dingtalk-omni': _DINGTALK_INFO})
    bot = _native_qq_bot()
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, platform_mgr=infos)
    app.bot_service = _CreateBotService([bot])
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    channel = await service.update_channel('bot-qq', adapter_config={'appid': 'new-app'})
    assert bot['adapter_config']['appid'] == 'new-app'
    assert bot['adapter_config']['secret'] == 'top-secret'
    assert 'top-secret' not in json.dumps(channel, ensure_ascii=False)

    with pytest.raises(ChannelInvalid):
        await service.create_or_update_channel(
            platform='dingtalk', adapter_config={'client_id': 'only-id'}
        )
    assert len(app.bot_service.created) == 0


async def test_enable_failure_rolls_back_to_disabled(tmp_path):
    infos = _InfoPlatformMgr({'qqofficial-omni': _QQ_INFO})
    bot = _native_qq_bot()
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, platform_mgr=infos)
    app.bot_service = _CreateBotService([bot], fail_enable=True)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    with pytest.raises(ChannelInvalid):
        await service.enable_bot('bot-qq', True)
    assert bot['enable'] is False
    assert [data for _uuid, data in app.bot_service.updates] == [
        {'enable': True},
        {'enable': False},
    ]


async def test_slack_setup_creates_disabled_placeholder_and_reuses_it(tmp_path, monkeypatch):
    class _SlackSetup:
        def __init__(self):
            self.calls: list[dict] = []

        async def start(self, context, **kwargs):
            self.calls.append(kwargs)
            return {'session_id': f's-{len(self.calls)}'}

    slack = _SlackSetup()
    monkeypatch.setattr(
        'langbot.pkg.api.http.service.slack_setup.get_slack_setup',
        lambda _ap: slack,
    )
    infos = _InfoPlatformMgr({'slack': _SLACK_INFO})
    app = _app({'inbound_allowlist_json': {}, 'feature_flags_json': {}}, platform_mgr=infos)
    bots: list[dict] = []
    app.bot_service = _CreateBotService(bots)
    service = ProductChannelService(app, data_root=tmp_path, legacy_health_url='')

    result = await service.start_slack_setup(
        adapter='slack',
        name='法务',
        access_token='xoxe-access',
        refresh_token='xoxe-refresh',  # test placeholder
    )
    assert result == {'session_id': 's-1', 'bot_uuid': 'bot-1', 'created': True}
    assert len(bots) == 1
    assert bots[0]['adapter'] == 'slack'
    assert bots[0]['enable'] is False
    assert bots[0]['adapter_config'] == {}
    assert bots[0]['event_bindings'][0]['target_uuid'] == 'route-1'
    assert slack.calls[0]['bot_uuid'] == 'bot-1'
    assert slack.calls[0]['webhook_url'] == 'http://127.0.0.1:8765/bots/bot-1'
    assert slack.calls[0]['access_token'] == 'xoxe-access'
    assert slack.calls[0]['refresh_token'] == 'xoxe-refresh'

    second = await service.start_slack_setup(
        adapter='slack',
        name='法务',
        access_token='xoxe-access-2',  # test placeholder
        refresh_token='xoxe-refresh-2',  # test placeholder
        socket_mode=True,
        redirect_url='http://localhost:8765/api/v1/platform/adapters/slack/setup/callback',
    )
    assert second == {'session_id': 's-2', 'bot_uuid': 'bot-1', 'created': False}
    assert len(bots) == 1
    assert slack.calls[1]['redirect_url'] == (
        'http://localhost:8765/api/v1/platform/adapters/slack/setup/callback'
    )
    assert slack.calls[1]['socket_mode'] is True

    with pytest.raises(ChannelInvalid):
        await service.start_slack_setup(
            adapter='slack',
            access_token='',
            refresh_token='x',
        )
    assert len(bots) == 1
