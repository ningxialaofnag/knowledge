"""产品渠道服务：全部 LangBot 原生适配器的配置/启停/列表，微信（iLink）扫码登录、
入站白名单与单轮询者保护。

唯一真值是 LangBot 的 ``bots`` 表与产品设置 ``inbound_allowlist_json``：
本模块不保存第二份渠道配置，也不回显 token。新版本微信登录一律走扫码；
不读取、不迁移旧 Node 桥的登录态。旧桥只保留“是否仍在轮询”的健康探测，
用于切换时阻止同一账号双轮询。
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

import httpx
from yarl import URL

from ..utils import paths

logger = logging.getLogger('langbot.product.channels')

WECHAT_ADAPTER = 'openclaw-weixin'
WECHAT_PLATFORM = 'wechat'
CHANNEL_BOT_NAME = '知识中枢 · 微信机器人'
DEFAULT_LEGACY_HEALTH_URL = 'http://127.0.0.1:8767/health'
INBOUND_LOG_LIMIT = 1000
POLLER_LEASE_DIR = 'channel-locks'

# 渠道目录指向 LangBot 原生适配器清单（metadata.name）。连接方式取自清单：
# 微信 iLink 长轮询；QQ 默认 WebSocket（可选 Webhook）；钉钉 Stream 长连接；
# 飞书默认 WebSocket（可选 Webhook）；企业微信自建应用只支持 Webhook，
# 企业微信智能机器人默认 WebSocket。没有公网回调入口时，Webhook 类通道
# 只允许保存配置，必须如实标注“需要公网回调，未接入”。
PLATFORM_CATALOG: tuple[dict[str, Any], ...] = (
    {
        'id': 'wechat',
        'label': '微信机器人（iLink，不读聊天记录）',
        'adapter': 'openclaw-weixin',
        'transport': 'long_poll',
        'public_callback': False,
        'note': (
            '只用于机器人收发消息，不会读取或同步个人微信聊天记录；'
            '旧 Node 桥停止后才能启用，同一 iLink 账号只允许一个轮询者。'
        ),
    },
    {
        'id': 'qq',
        'label': 'QQ',
        'adapter': 'qqofficial-omni',
        'transport': 'websocket',
        'public_callback': False,
        'note': '使用 QQ 官方 API 适配器，默认 WebSocket 长连接；需 QQ 开放平台应用与凭据。',
    },
    {
        'id': 'wecom',
        'label': '企业微信（自建应用）',
        'adapter': 'wecom-omni',
        'transport': 'webhook',
        'public_callback': True,
        'note': (
            '自建应用只支持 Webhook 回调；已接入原生 /bots/<uuid> 回调入口，'
            '外部平台需能访问配置的回调前缀。'
        ),
    },
    {
        'id': 'wecombot',
        'label': '企业微信（智能机器人）',
        'adapter': 'wecombot-omni',
        'transport': 'websocket',
        'public_callback': False,
        'note': '使用企业微信智能机器人适配器，默认 WebSocket 长连接；需企业微信机器人凭据。',
    },
    {
        'id': 'dingtalk',
        'label': '钉钉',
        'adapter': 'dingtalk-omni',
        'transport': 'stream',
        'public_callback': False,
        'note': '使用钉钉 Stream 长连接；需钉钉开放平台应用与凭据。',
    },
    {
        'id': 'feishu',
        'label': '飞书',
        'adapter': 'lark-omni',
        'transport': 'websocket',
        'public_callback': False,
        'note': '使用飞书适配器，默认 WebSocket 长连接；需飞书开放平台应用与凭据。',
    },
)

# 运行平台键的归一表。左边既可能是适配器清单 ID（telegram-omni），
# 也可能是适配器类名（TelegramAdapter，见 botmgr 的 MessageContext）或历史别名。
# 键必须是唯一真值：白名单/owner_sender_id/入站 gate 都只经过 normalize_platform()。
# 6 个老渠道保留产品短键；其余渠道用适配器清单 ID 作为平台键。
PLATFORM_ALIASES = {
    'wechat': 'wechat',
    'weixin': 'wechat',
    'weixin-adapter': 'wechat',
    'openclaw-weixin': 'wechat',
    'openclawweixinadapter': 'wechat',
    'qq': 'qq',
    'qqofficial': 'qq',
    'qqofficialadapter': 'qq',
    'qqofficial-omni': 'qq',
    'wecom': 'wecom',
    'wecomadapter': 'wecom',
    'wecom-omni': 'wecom',
    # 企业微信智能机器人与自建应用是两个入站来源，白名单/目录键必须隔离。
    'wecombot': 'wecombot',
    'wecombotadapter': 'wecombot',
    'wecombot-omni': 'wecombot',
    'wecomcs': 'wecomcs-omni',
    'wecomcsadapter': 'wecomcs-omni',
    'wecomcs-omni': 'wecomcs-omni',
    'dingtalk': 'dingtalk',
    'dingtalkadapter': 'dingtalk',
    'dingtalk-omni': 'dingtalk',
    'feishu': 'feishu',
    'lark': 'feishu',
    'larkadapter': 'feishu',
    'lark-omni': 'feishu',
    'telegram': 'telegram-omni',
    'telegramadapter': 'telegram-omni',
    'telegram-omni': 'telegram-omni',
    'discord': 'discord-omni',
    'discordadapter': 'discord-omni',
    'discord-omni': 'discord-omni',
    'slack': 'slack-omni',
    'slackadapter': 'slack-omni',
    'slack-omni': 'slack-omni',
    'line': 'line-omni',
    'lineadapter': 'line-omni',
    'line-omni': 'line-omni',
    'kook': 'kook-omni',
    'kookadapter': 'kook-omni',
    'kook-omni': 'kook-omni',
    'whatsapp': 'whatsapp-omni',
    'whatsappadapter': 'whatsapp-omni',
    'whatsapp-omni': 'whatsapp-omni',
    'zalo': 'zalo-omni',
    'zaloadapter': 'zalo-omni',
    'zalo-omni': 'zalo-omni',
    'aiocqhttp': 'onebot-v11',
    'aiocqhttpadapter': 'onebot-v11',
    'onebot-v11': 'onebot-v11',
    'http_bot': 'http_bot',
    'httpbotadapter': 'http_bot',
    'http-bot-omni': 'http_bot',
    'websocket': 'websocket',
    'websocketadapter': 'websocket',
    'web_page_bot': 'web_page_bot',
    'webpagebotadapter': 'web_page_bot',
    'officialaccount': 'officialaccount-omni',
    'officialaccountadapter': 'officialaccount-omni',
    'officialaccount-omni': 'officialaccount-omni',
    'matrix': 'matrix',
    'matrixadapter': 'matrix',
    'mattermost': 'mattermost',
    'mattermostadapter': 'mattermost',
    'satori': 'satori',
    'satoriadapter': 'satori',
    'wechatpad': 'wechatpad',
    'wechatpadadapter': 'wechatpad',
    'gewechat': 'gewechat',
    'gewechatadapter': 'gewechat',
    'nakuru': 'nakuru',
    'nakuruadapter': 'nakuru',
    'qq-botpy': 'qq-botpy',
    'qqbotpy': 'qq-botpy',
    'officialadapter': 'qq-botpy',
}

TRANSPORT_LABELS = {
    'long_poll': '长轮询',
    'websocket': '长连接',
    'stream': '事件流',
    'webhook': '回调',
    'auto': '自动/可选',
    'native': '原生连接',
    'embed': '页面嵌入',
}

# 适配器清单里带 qr-code-login 虚拟字段的平台，使用 LangBot 原生
# CredentialSetupService 的授权流程；键是适配器 ID，值是流程名。
SETUP_KIND_BY_ADAPTER = {
    'lark': 'lark',
    'lark-omni': 'lark',
    'dingtalk': 'dingtalk',
    'dingtalk-omni': 'dingtalk',
    'wecombot': 'wecombot',
    'wecombot-omni': 'wecombot',
    'qqofficial': 'qqofficial',
    'qqofficial-omni': 'qqofficial',
    'zalo-omni': 'zalo',
    'slack': 'slack',
    'slack-omni': 'slack',
}

# 清单字段类型里这些是页面辅助项，不落 adapter_config。
VIRTUAL_FIELD_TYPES = {'qr-code-login', 'webhook-url', 'embed-code'}
SECRET_FIELD_NAMES = {
    'secret', 'app_secret', 'appsecret', 'client_secret', 'token', 'encodingaeskey',
    'contacts_secret', 'channel_secret', 'inbound_secret', 'outbound_secret',
    'signing_secret', 'turnstile_secret_key', 'verify_token',
    'access-token', 'access_token', 'app_token', 'bot_token', 'channel_access_token',
    'admin_key',
    'verification-token', 'verification_token', 'encrypt-key', 'encrypt_key',
    'api_key', 'apikey', 'password',
}

PRIVATE_CHAT_TYPES = {'private', 'person', 'friend', 'direct'}
GROUP_CHAT_TYPES = {'group', 'groups', 'room'}


class ChannelError(ValueError):
    code = 'channel_error'


class ChannelNotFound(ChannelError):
    code = 'channel_not_found'


class ChannelConflict(ChannelError):
    code = 'poller_conflict'


class ChannelUnsupported(ChannelError):
    code = 'unsupported_platform'


class ChannelInvalid(ChannelError):
    code = 'invalid_channel'


def normalize_platform(value: Any) -> str:
    """Map adapter class names and aliases onto the product platform key."""

    raw = str(value or '').strip().lower()
    if raw in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[raw]
    # 发布前后缀（此前 canonical_adapter_name 处理的 -eba 等）也统一落到同一键。
    for suffix in ('adapter', 'platform', '-eba', '-omni'):
        if raw.endswith(suffix) and raw[: -len(suffix)] in PLATFORM_ALIASES:
            return PLATFORM_ALIASES[raw[: -len(suffix)]]
    return raw


def allowlist_peers(allowlist: Any, platform_key: str) -> list[str]:
    """读取某平台白名单；新键为空时回退同平台的历史别名（B-27 展示与门禁同口径）。"""
    if not isinstance(allowlist, dict) or not platform_key:
        return []
    raw = allowlist.get(platform_key)
    if isinstance(raw, str):
        raw = [raw]
    peers = [str(item).strip() for item in (raw or []) if str(item).strip()] if isinstance(raw, list) else []
    if peers:
        return peers
    for alias, canon in PLATFORM_ALIASES.items():
        if canon != platform_key or alias == platform_key:
            continue
        raw = allowlist.get(alias)
        if isinstance(raw, str):
            raw = [raw]
        if isinstance(raw, list) and raw:
            peers = [str(item).strip() for item in raw if str(item).strip()]
            if peers:
                return peers
    return []


def platform_for_adapter(adapter: Any) -> str:
    return normalize_platform(str(adapter or ''))


def _utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _clean_text(value: Any, *, limit: int = 200) -> str:
    return str(value or '').strip()[:limit]


def _i18n_text(value: Any) -> str:
    """取清单里的中文标签，缺省退回英文/第一个可用值。"""

    if isinstance(value, dict):
        for key in ('zh_Hans', 'zh_Hant', 'en_US'):
            if value.get(key):
                return str(value[key]).replace('LangBot', '知识中枢')
        for item in value.values():
            if item:
                return str(item).replace('LangBot', '知识中枢')
        return ''
    return str(value or '').replace('LangBot', '知识中枢')


def _is_secret_field(name: Any) -> bool:
    return str(name or '').strip().lower() in SECRET_FIELD_NAMES


def _show_if_matches(show_if: Any, config: dict[str, Any]) -> bool:
    if not isinstance(show_if, dict):
        return True
    field = str(show_if.get('field') or '')
    if not field:
        return True
    expected = show_if.get('value')
    actual = config.get(field)
    operator = str(show_if.get('operator') or 'eq')
    if operator == 'eq':
        return actual == expected
    if operator in ('neq', 'ne'):
        return actual != expected
    if operator == 'in':
        return actual in (expected or [])
    if operator == 'not_in':
        return actual not in (expected or [])
    return True


class ProductChannelService:
    """Product-facing channel operations over LangBot's bot table."""

    def __init__(
        self,
        ap,
        *,
        data_root: Path | str | None = None,
        legacy_health_url: str | None = None,
    ) -> None:
        self.ap = ap
        self._data_root = Path(data_root).expanduser() if data_root is not None else None
        if legacy_health_url is None:
            legacy_health_url = os.environ.get('KB_LEGACY_CHANNEL_HEALTH_URL')
            if legacy_health_url is None:
                legacy_health_url = DEFAULT_LEGACY_HEALTH_URL
        self._legacy_health_url = str(legacy_health_url or '').strip()
        self._mutate_lock = asyncio.Lock()
        self._audit_lock = threading.Lock()
        self._import_error_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ basic
    @property
    def data_root(self) -> Path:
        return self._data_root or Path(paths.get_data_root())

    def _settings(self):
        from .settings.store import ProductSettingsStore

        store = getattr(self.ap, 'product_settings', None)
        if store is None:
            store = ProductSettingsStore(self.ap)
            self.ap.product_settings = store
        return store

    async def _context(self):
        webchat = getattr(self.ap, 'product_web_chat', None)
        if webchat is None:
            raise ChannelError('产品对话服务尚未就绪')
        return await webchat._request_context()

    def _audit_path(self) -> Path:
        return self.data_root / 'channels' / 'inbound-audit.jsonl'

    def _append_audit_sync(self, record: dict[str, Any]) -> None:
        path = self._audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._audit_lock:
            existing: list[str] = []
            if path.is_file():
                try:
                    existing = path.read_text(encoding='utf-8').splitlines()
                except (OSError, UnicodeDecodeError):
                    existing = []
            existing.append(json.dumps(record, ensure_ascii=False, sort_keys=True))
            if len(existing) > INBOUND_LOG_LIMIT:
                existing = existing[-INBOUND_LOG_LIMIT:]
            # 并发入站经 asyncio.to_thread 进来；用锁串行化，临时名再加 pid/线程，
            # 避免多个写者共用同一个 .tmp 导致覆盖或 replace 失败。
            temporary = path.with_name(
                f'{path.name}.{os.getpid()}.{threading.get_ident()}.tmp'
            )
            try:
                temporary.write_text('\n'.join(existing) + '\n', encoding='utf-8')
                temporary.replace(path)
            finally:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass

    async def record_inbound(self, record: dict[str, Any]) -> None:
        payload = {
            'time': _utcnow(),
            'platform': normalize_platform(record.get('platform')),
            'sender_id': _clean_text(record.get('sender_id'), limit=500),
            'chat_type': _clean_text(record.get('chat_type'), limit=32),
            'chat_id': _clean_text(record.get('chat_id'), limit=500),
            'allowed': bool(record.get('allowed')),
            'code': _clean_text(record.get('code'), limit=80),
            'reason': _clean_text(record.get('reason'), limit=300),
        }
        try:
            await asyncio.to_thread(self._append_audit_sync, payload)
        except Exception as exc:  # noqa: BLE001 - 审计失败不能改变放行决定
            logger.warning('记录入站渠道审计失败：%s', type(exc).__name__)

    async def inbound_logs(self, *, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, min(INBOUND_LOG_LIMIT, int(limit or 50)))

        def _read() -> list[dict[str, Any]]:
            path = self._audit_path()
            if not path.is_file():
                return []
            rows: list[dict[str, Any]] = []
            try:
                lines = path.read_text(encoding='utf-8').splitlines()
            except (OSError, UnicodeDecodeError):
                return []
            for line in lines[-limit:]:
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    rows.append(item)
            return rows

        return await asyncio.to_thread(_read)

    # ------------------------------------------------------------------ gate
    async def precheck_inbound(
        self,
        *,
        platform: Any,
        sender_id: Any,
        chat_type: Any,
    ) -> dict[str, Any]:
        """Cheap precheck for the adapter (e.g. skip media download).

        This does not write an audit row; the route Workflow's
        ``product.inbound.gate`` remains the authoritative gate and audit.
        """

        try:
            values = await self._settings().values()
        except Exception as exc:  # noqa: BLE001 - 预检失败按拒绝处理，正式门禁仍会记录
            logger.warning('读取产品入站白名单失败（预检）：%s', type(exc).__name__)
            return {'allowed': False, 'code': 'gate_unavailable', 'reason': '入站白名单暂不可用'}
        return self.gate_decision(
            values,
            platform=platform,
            sender_id=sender_id,
            chat_type=chat_type,
        )

    @staticmethod
    def gate_decision(
        values: dict[str, Any],
        *,
        platform: Any,
        sender_id: Any,
        chat_type: Any,
    ) -> dict[str, Any]:
        """Pure allow/deny decision from product settings.

        Empty allowlist means deny; group chats stay closed unless the
        ``group_allow`` feature flag is explicitly true.
        """

        platform_key = normalize_platform(platform)
        sender = str(sender_id or '').strip()
        chat = str(chat_type or '').strip().lower()
        if not platform_key:
            return {'allowed': False, 'code': 'unsupported_platform', 'reason': '无法识别消息来源平台'}
        if not sender:
            return {'allowed': False, 'code': 'missing_sender', 'reason': '入站消息缺少发送者标识'}
        if chat in GROUP_CHAT_TYPES:
            flags = values.get('feature_flags_json') if isinstance(values.get('feature_flags_json'), dict) else {}
            if not flags.get('group_allow', False):
                return {'allowed': False, 'code': 'group_disabled', 'reason': '群聊默认不开放'}
        elif chat not in PRIVATE_CHAT_TYPES:
            return {
                'allowed': False,
                'code': 'unsupported_chat_type',
                'reason': f'不支持的会话类型：{chat or "空"}',
            }
        allowlist = values.get('inbound_allowlist_json')
        allowlist = allowlist if isinstance(allowlist, dict) else {}
        # 兼容迁移前用户在策略里写了适配器名/类名或老键的白名单。
        # 同一个平台键下的别名互相兜底；新写入永远使用 platform_key。
        peers = allowlist_peers(allowlist, platform_key)
        if sender in peers:
            return {'allowed': True, 'code': 'allowed', 'reason': '命中入站白名单'}
        return {'allowed': False, 'code': 'not_in_allowlist', 'reason': '发送者不在入站白名单'}

    async def inbound_gate(
        self,
        *,
        platform: Any,
        sender_id: Any,
        chat_type: Any,
        chat_id: Any = '',
    ) -> dict[str, Any]:
        try:
            values = await self._settings().values()
        except Exception as exc:  # noqa: BLE001 - 配置不可用时必须 fail-closed
            logger.warning('读取产品入站白名单失败：%s', type(exc).__name__)
            decision = {'allowed': False, 'code': 'gate_unavailable', 'reason': '入站白名单暂不可用'}
        else:
            decision = self.gate_decision(
                values,
                platform=platform,
                sender_id=sender_id,
                chat_type=chat_type,
            )
        result = {
            **decision,
            'platform': normalize_platform(platform),
            'sender_id': str(sender_id or ''),
        }
        await self.record_inbound(
            {
                'platform': platform,
                'sender_id': sender_id,
                'chat_type': chat_type,
                'chat_id': chat_id,
                **decision,
            }
        )
        return result

    async def add_inbound_sender(self, platform: str, sender_id: str) -> dict[str, Any]:
        platform_key = normalize_platform(platform)
        sender = str(sender_id or '').strip()
        if not platform_key or not sender:
            raise ChannelInvalid('平台和发送者标识不能为空')
        store = self._settings()

        def _add(current):
            allowlist = dict(current or {})
            peers = allowlist.get(platform_key)
            if isinstance(peers, str):
                peers = [peers]
            peers = [str(item) for item in (peers or []) if str(item)]
            if sender not in peers:
                peers.append(sender)
            allowlist[platform_key] = peers
            return allowlist

        # A-45：读改写在同一把写锁里完成，两个平台同时加人不会互相覆盖。
        return await store.update(
            'inbound_allowlist_json', _add, updated_by='channel-login'
        )

    # ------------------------------------------------------------------ bots
    async def _bots(self, *, include_secret: bool = True) -> list[dict[str, Any]]:
        context = await self._context()
        return await self.ap.bot_service.get_bots(context, include_secret=include_secret)

    @staticmethod
    def _account_id(bot: dict[str, Any]) -> str:
        config = bot.get('adapter_config') if isinstance(bot.get('adapter_config'), dict) else {}
        return str(config.get('account_id') or '').strip()

    @staticmethod
    def _binding_for(route_uuid: str) -> dict[str, Any]:
        return {
            'id': str(uuid.uuid4()),
            'event_pattern': 'message.received',
            'target_type': 'workflow',
            'target_uuid': route_uuid,
            'filters': [],
            'priority': 10,
            'enabled': True,
            'description': '知识中枢渠道：白名单门禁 → 产品意图路由',
        }

    async def _runtime_status(self, context, bot_uuid: str) -> dict[str, Any]:
        runtime = None
        platform_mgr = getattr(self.ap, 'platform_mgr', None)
        if platform_mgr is not None:
            try:
                runtime = await platform_mgr.get_bot_by_uuid(context, bot_uuid)
            except Exception:  # noqa: BLE001 - 状态查询失败不能阻断设置页
                runtime = None
        if runtime is None:
            return {'running': False, 'polling': False, 'account_id': ''}
        task = getattr(runtime, 'task_wrapper', None)
        inner_task = getattr(task, 'task', None)
        running = bool(inner_task is not None and not inner_task.done())
        adapter = getattr(runtime, 'adapter', None)
        return {
            'running': running,
            'polling': bool(getattr(adapter, '_polling', False)),
            'account_id': str(getattr(adapter, 'bot_account_id', '') or ''),
            'adapter': type(adapter).__name__ if adapter is not None else '',
        }

    # ------------------------------------------------------------------ 原生适配器清单
    def _adapter_infos(self) -> dict[str, dict[str, Any]]:
        platform_mgr = getattr(self.ap, 'platform_mgr', None)
        if platform_mgr is None or not hasattr(platform_mgr, 'get_available_adapters_info'):
            return {}
        try:
            rows = platform_mgr.get_available_adapters_info()
        except Exception:  # noqa: BLE001 - 目录展示失败不影响渠道读写
            return {}
        result: dict[str, dict[str, Any]] = {}
        for item in rows or []:
            name = str(item.get('name') or (item.get('metadata') or {}).get('name') or '')
            if name:
                result[name] = item
        return result

    @staticmethod
    def _schema_from_info(info: dict[str, Any] | None) -> list[dict[str, Any]]:
        """把原生 manifest 的 spec.config 转成可渲染、可保存的字段表。"""

        if not info:
            return []
        fields: list[dict[str, Any]] = []
        for raw in (info.get('spec') or {}).get('config') or []:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get('name') or '').strip()
            if not name or name.startswith('__'):
                continue
            field_type = str(raw.get('type') or 'string').strip()
            if field_type in VIRTUAL_FIELD_TYPES:
                continue
            options = []
            for option in raw.get('options') or []:
                if isinstance(option, dict):
                    options.append(
                        {
                            'value': str(option.get('name') if option.get('name') is not None else ''),
                            'label': _i18n_text(option.get('label')) or str(option.get('name') or ''),
                        }
                    )
            default = raw.get('default')
            fields.append(
                {
                    'name': name,
                    'label': _i18n_text(raw.get('label')) or name,
                    'description': _i18n_text(raw.get('description')),
                    'type': field_type,
                    'required': bool(raw.get('required')),
                    'default': default if default not in ('', None) else '',
                    'options': options,
                    'show_if': raw.get('show_if') if isinstance(raw.get('show_if'), dict) else None,
                    'secret': _is_secret_field(name),
                }
            )
        return fields

    @staticmethod
    def _transport_from_info(adapter: str, info: dict[str, Any] | None) -> tuple[str, bool, str]:
        """Use the adapter's own manifest fields to describe how it receives events.

        This is only the product-page hint; the adapter itself keeps LangBot's
        native connection logic.  Webhook-only adapters need a public callback
        entry, while the ones with a long-connection switch can work without one.
        """

        fields = [
            item
            for item in ((info or {}).get('spec') or {}).get('config') or []
            if isinstance(item, dict)
        ]
        names = {str(item.get('name') or '') for item in fields}
        if 'enable-webhook' in names:
            return 'websocket', False, '默认使用长连接；启用 Webhook 模式时走原生 /bots/<uuid> 回调'
        if 'socket_mode' in names:
            return 'auto', False, '默认 Webhook，走原生 /bots/<uuid> 回调；可选用长连接模式'
        if 'connection_mode' in names:
            return 'auto', False, '连接方式按适配器清单选择；Webhook/反向 WS 走原生公开入口'
        if 'webhook_url' in names:
            return 'webhook', True, '走原生 /bots/<uuid> 回调入口，外部平台需能访问回调前缀'
        if adapter == 'web_page_bot':
            return 'embed', False, '页面组件嵌入方式'
        return 'native', False, ''

    @staticmethod
    def _setup_kind(adapter: str) -> str:
        """平台原生一键创建/绑定流程；没有则返回空。"""

        return SETUP_KIND_BY_ADAPTER.get(str(adapter or '').strip(), '')

    def _platform_catalog(self, infos: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Return the complete native adapter catalog exposed by LangBot.

        ``PLATFORM_CATALOG`` keeps the product's hand-written entries (and their
        Chinese names/notes) for the platforms we already knew.  Everything else
        reported by LangBot's own ``get_available_adapters_info()`` is appended
        from its manifest, so a newly shipped or plugin adapter is not silently
        dropped by a product-side whitelist.  The internal ``websocket`` adapter
        is excluded by LangBot itself and stays excluded here.
        """

        infos = self._adapter_infos() if infos is None else infos
        items = [dict(item) for item in PLATFORM_CATALOG]
        seen_adapters = {str(item['adapter']) for item in items}
        seen_ids = {str(item['id']) for item in items}
        for adapter, info in infos.items():
            adapter = str(adapter or '').strip()
            if not adapter or adapter in seen_adapters or adapter == 'websocket':
                continue
            # LangBot's adapter list is flat (label/description at the top
            # level); older test fixtures and some plugin manifests nest them
            # under metadata.  Support both without changing the upstream shape.
            metadata = info.get('metadata') if isinstance(info.get('metadata'), dict) else info
            label = _i18n_text(metadata.get('label')) or adapter
            description = _i18n_text(metadata.get('description'))
            transport, public_callback, transport_note = self._transport_from_info(adapter, info)
            note = '；'.join(item for item in (description, transport_note) if item)
            item_id = adapter.lower()
            if item_id in seen_ids:
                item_id = f'legacy-{item_id}'
            while item_id in seen_ids:
                item_id = f'{item_id}-2'
            items.append(
                {
                    'id': item_id,
                    'label': f'{label}（{adapter}）',
                    'adapter': adapter,
                    'transport': transport,
                    'public_callback': public_callback,
                    'note': note,
                }
            )
            seen_adapters.add(adapter)
            seen_ids.add(item_id)
        return items

    def _catalog_item(self, adapter: Any) -> dict[str, Any] | None:
        raw = str(adapter or '').strip()
        items = self._platform_catalog()
        for item in items:
            if item['adapter'] == raw:
                return item
        key = normalize_platform(raw)
        for item in items:
            if item['id'] == key:
                return item
        return None

    def _adapter_import_error(self, adapter: str) -> str:
        if adapter in self._import_error_cache:
            return self._import_error_cache[adapter]
        platform_mgr = getattr(self.ap, 'platform_mgr', None)
        getter = getattr(platform_mgr, '_get_adapter_class', None)
        if not callable(getter):
            return ''
        try:
            getter(adapter)
        except Exception as exc:  # noqa: BLE001 - 缺依赖/清单错误都如实展示
            error = f'{type(exc).__name__}: {str(exc)[:200]}'
        else:
            error = ''
        self._import_error_cache[adapter] = error
        return error

    @staticmethod
    def _coerce_field(field: dict[str, Any], value: Any) -> Any:
        field_type = str(field.get('type') or 'string')
        if field_type == 'boolean':
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in ('1', 'true', 'yes', 'on')
        if field_type in ('integer', 'int'):
            try:
                return int(value)
            except (TypeError, ValueError) as exc:
                raise ChannelInvalid(f'「{field.get("label") or field.get("name")}」必须是整数') from exc
        if field_type in ('number', 'float'):
            try:
                return float(value)
            except (TypeError, ValueError) as exc:
                raise ChannelInvalid(f'「{field.get("label") or field.get("name")}」必须是数字') from exc
        if field_type == 'select':
            text = str(value if value is not None else '').strip()
            options = {str(option.get('value')) for option in field.get('options') or []}
            if options and text not in options:
                raise ChannelInvalid(f'「{field.get("label") or field.get("name")}」不是可选项')
            return text
        if field_type.startswith('array'):
            if isinstance(value, list):
                return [str(item).strip() for item in value if str(item).strip()]
            return [item.strip() for item in str(value or '').split(',') if item.strip()]
        return str(value if value is not None else '').strip()

    def _validated_adapter_config(
        self,
        adapter: str,
        config: dict[str, Any],
        current: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        info = self._adapter_infos().get(adapter)
        schema = self._schema_from_info(info)
        if not schema:
            merged = {key: value for key, value in config.items() if value not in (None, '')}
            if not merged and not current:
                raise ChannelInvalid('渠道配置不能为空')
            return {**(current or {}), **merged}
        by_name = {field['name']: field for field in schema}
        unknown = sorted(set(config) - set(by_name))
        if unknown:
            raise ChannelInvalid('未知配置项：' + '、'.join(unknown[:3]))
        merged = dict(current or {}) if current is not None else {}
        for name, field in by_name.items():
            if name in config:
                value = config[name]
                # 密钥留空 = 保留旧值，绝不把已有密钥清空或回显。
                if field['secret'] and (value is None or str(value).strip() == ''):
                    continue
                merged[name] = self._coerce_field(field, value)
            elif name in merged:
                continue
            elif field.get('default') not in (None, ''):
                merged[name] = field['default']
        for name, field in by_name.items():
            if not field.get('required'):
                continue
            if not _show_if_matches(field.get('show_if'), merged):
                continue
            value = merged.get(name)
            if (
                value is None
                or (isinstance(value, str) and not value.strip())
                or (isinstance(value, list) and not value)
            ):
                raise ChannelInvalid(f'缺少必填项：{field.get("label") or name}')
        return merged

    def _public_config(self, adapter: str, config: dict[str, Any]) -> tuple[dict[str, Any], dict[str, bool]]:
        info = self._adapter_infos().get(adapter)
        schema = self._schema_from_info(info)
        secret_names = {field['name'] for field in schema if field['secret']}
        secret_names.update(key for key in config if _is_secret_field(key))
        public = {key: value for key, value in config.items() if key not in secret_names}
        secrets_set = {key: bool(str(config.get(key) or '').strip()) for key in sorted(secret_names)}
        return public, secrets_set

    async def public_channel(self, bot: dict[str, Any], *, allowlist: dict[str, Any] | None = None) -> dict[str, Any]:
        adapter = str(bot.get('adapter') or '')
        platform = platform_for_adapter(adapter)
        config = bot.get('adapter_config') if isinstance(bot.get('adapter_config'), dict) else {}
        item = self._catalog_item(adapter)
        public_config, secrets_set = self._public_config(adapter, config)
        if allowlist is None:
            try:
                values = await self._settings().values()
                allowlist = values.get('inbound_allowlist_json')
            except Exception:  # noqa: BLE001 - 展示层不因白名单读取失败而不可用
                allowlist = None
            allowlist = allowlist if isinstance(allowlist, dict) else {}
        peers = allowlist_peers(allowlist, platform)
        context = await self._context()
        runtime = await self._runtime_status(context, str(bot.get('uuid') or ''))
        enabled = bool(bot.get('enable'))
        if enabled and runtime.get('running'):
            status = 'running'
        elif enabled:
            status = 'enabled_not_running'
        else:
            status = 'disabled'
        return {
            'uuid': str(bot.get('uuid') or ''),
            'name': str(bot.get('name') or ''),
            'description': str(bot.get('description') or ''),
            'adapter': str(bot.get('adapter') or ''),
            'platform': platform,
            'platform_key': platform,
            'platform_label': str((item or {}).get('label') or platform),
            'transport': str((item or {}).get('transport') or ''),
            'transport_label': TRANSPORT_LABELS.get(str((item or {}).get('transport') or ''), ''),
            'requires_public_callback': bool((item or {}).get('public_callback')),
            'platform_note': str((item or {}).get('note') or ''),
            'setup_kind': self._setup_kind(adapter),
            'enabled': enabled,
            'status': status,
            'runtime': runtime,
            'account_id': self._account_id(bot),
            'base_url': str(config.get('base_url') or ''),
            'token_set': bool(str(config.get('token') or '').strip()),
            'config_public': public_config,
            'config_secrets_set': secrets_set,
            'allowlist_count': len(peers),
            'allowlist': [str(item) for item in peers],
            'callback_urls': self.callback_urls(str(bot.get('uuid') or ''), adapter),
            'event_bindings': [
                {
                    'id': str(item.get('id') or ''),
                    'target_type': str(item.get('target_type') or ''),
                    'target_uuid': str(item.get('target_uuid') or ''),
                    'enabled': bool(item.get('enabled', True)),
                }
                for item in (bot.get('event_bindings') or [])
                if isinstance(item, dict)
            ],
        }

    async def legacy_bridge_status(self) -> dict[str, Any]:
        url = self._legacy_health_url
        if not url:
            return {'checked': False, 'reachable': False, 'reason': 'disabled'}
        try:
            parsed = URL(url)
        except Exception as exc:  # noqa: BLE001 - 配置错误按旧桥不可达处理
            return {'checked': True, 'reachable': False, 'reason': type(exc).__name__}
        host = parsed.host or ''
        if host and not (host in {'127.0.0.1', 'localhost', '::1'} or host.startswith('127.')):
            # 生产健康口只在本机回环；避免把配置误指向外部地址。
            return {'checked': False, 'reachable': False, 'reason': 'non_local_url'}
        try:
            async with httpx.AsyncClient(timeout=2.0, trust_env=False) as client:
                response = await client.get(url)
                payload = response.json() if response.status_code == 200 else {}
        except Exception as exc:  # noqa: BLE001 - 旧桥未运行是正常状态
            logger.debug('旧 Node 渠道健康口不可达：%s', type(exc).__name__)
            return {'checked': True, 'reachable': False, 'reason': type(exc).__name__}
        if not isinstance(payload, dict):
            return {'checked': True, 'reachable': False, 'reason': 'invalid_health_payload'}
        detail = payload.get('adapterDetail') if isinstance(payload.get('adapterDetail'), dict) else {}
        return {
            'checked': True,
            'reachable': True,
            'ok': bool(payload.get('ok')),
            'pid': payload.get('pid'),
            'adapter': str(payload.get('adapter') or ''),
            'account_id': str(detail.get('accountId') or ''),
            'logged_in': bool(detail.get('loggedIn')),
            'uplink': str(payload.get('base') or ''),
        }

    @staticmethod
    def _webhook_prefixes(ap) -> tuple[str, str]:
        api = {}
        instance_config = getattr(ap, 'instance_config', None)
        data = getattr(instance_config, 'data', None)
        if isinstance(data, dict) and isinstance(data.get('api'), dict):
            api = data['api']
        port = api.get('port', 8765)
        prefix = str(api.get('webhook_prefix') or f'http://127.0.0.1:{port}').strip().rstrip('/')
        extra = str(api.get('extra_webhook_prefix') or '').strip().rstrip('/')
        return prefix, extra

    @staticmethod
    def _websocket_prefix(prefix: str) -> str:
        if prefix.startswith('https://'):
            return 'wss://' + prefix[len('https://') :]
        if prefix.startswith('http://'):
            return 'ws://' + prefix[len('http://') :]
        return prefix

    def callback_urls(self, bot_uuid: str, adapter: str) -> dict[str, Any]:
        """Expose the native callback/WS URL generated by LangBot for a bot.

        URL generation mirrors ``BotService.get_runtime_bot_info``: the base
        comes from ``api.webhook_prefix`` (or ``extra_webhook_prefix``), the
        path comes from the adapter's manifest.  The product only renders the
        URL; the adapter and the public dispatcher keep LangBot's native logic.
        """

        uuid_text = str(bot_uuid or '').strip()
        if not uuid_text:
            return {}
        adapter = str(adapter or '').strip()
        info = self._adapter_infos().get(adapter) or {}
        fields = [
            item
            for item in ((info.get('spec') or {}).get('config') or [])
            if isinstance(item, dict)
        ]
        has_webhook = any(str(item.get('type') or '') == 'webhook-url' for item in fields)
        has_onebot = any(str(item.get('name') or '') == '__system.onebot_ws_url' for item in fields)
        prefix, extra = self._webhook_prefixes(self.ap)
        path = f'/bots/{uuid_text}'
        result: dict[str, Any] = {}
        if has_webhook:
            result['webhook'] = {
                'path': path,
                'url': f'{prefix}{path}' if prefix else path,
                'extra_url': f'{extra}{path}' if extra else '',
            }
        if has_onebot:
            ws_path = f'{path}/onebot/v11/ws'
            ws_prefix = self._websocket_prefix(prefix)
            ws_extra = self._websocket_prefix(extra) if extra else ''
            result['websocket'] = {
                'path': ws_path,
                'url': f'{ws_prefix}{ws_path}' if ws_prefix else ws_path,
                'extra_url': f'{ws_extra}{ws_path}' if ws_extra else '',
            }
        return result

    async def poller_conflicts(self, bot: dict[str, Any]) -> list[dict[str, Any]]:
        """Other enabled pollers for the same iLink account (DB or old Node bridge)."""

        conflicts: list[dict[str, Any]] = []
        if platform_for_adapter(bot.get('adapter')) != WECHAT_PLATFORM:
            return conflicts
        account = self._account_id(bot)
        if not account:
            raise ChannelInvalid('微信 Bot 缺少 account_id，无法保证单轮询者')
        context = await self._context()
        for other in await self.ap.bot_service.get_bots(context, include_secret=True):
            if str(other.get('uuid') or '') == str(bot.get('uuid') or ''):
                continue
            if platform_for_adapter(other.get('adapter')) != WECHAT_PLATFORM:
                continue
            if not bool(other.get('enable')):
                continue
            if self._account_id(other) == account:
                conflicts.append(
                    {
                        'kind': 'product_bot',
                        'uuid': str(other.get('uuid') or ''),
                        'name': str(other.get('name') or ''),
                        'account_id': account,
                    }
                )
        legacy = await self.legacy_bridge_status()
        if legacy.get('reachable') and legacy.get('account_id') == account:
            conflicts.append(
                {
                    'kind': 'legacy_node_bridge',
                    'pid': legacy.get('pid'),
                    'account_id': account,
                    'logged_in': bool(legacy.get('logged_in')),
                }
            )
        return conflicts

    async def _ensure_no_poller_conflict(
        self,
        bot: dict[str, Any],
        *,
        check_lock: bool = True,
    ) -> None:
        conflicts = await self.poller_conflicts(bot)
        if conflicts:
            kinds = ','.join(str(item.get('kind')) for item in conflicts)
            raise ChannelConflict(
                f'同一 iLink 账号已有轮询者（{kinds}）；先停止旧 Node 桥或停用同账号 Bot，再启用新通道'
            )
        if not check_lock:
            # 目标 Bot 已启用且账号未变时，适配器自己正持有这把 flock；
            # 此时跨进程 flock 探测会误报“已有轮询者”，不能当作自冲突。
            return
        # 另一个新进程/实例可能刚拿到同一账号的文件锁；提前探测并给出同一种错误。
        lock_file = self._poller_lock_path(self._account_id(bot))
        try:
            import fcntl

            lock_file.parent.mkdir(parents=True, exist_ok=True)
            handle = lock_file.open('a+')
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ChannelConflict('同一 iLink 账号已有轮询者（文件锁），不能重复启动') from exc
            finally:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
                handle.close()
        except ChannelConflict:
            raise
        except Exception as exc:  # noqa: BLE001 - 锁探测失败不阻断只是提示
            logger.warning('轮询者文件锁探测失败：%s', type(exc).__name__)

    def _poller_lock_path(self, account_id: str) -> Path:
        """Must mirror the adapter's flock path so the API preflight sees its lock."""
        account = str(account_id or '').strip()
        safe = re.sub(r'[^A-Za-z0-9_.-]', '_', account)
        if safe != account:
            digest = hashlib.sha256(account.encode('utf-8')).hexdigest()[:16]
            safe = f'{(safe or "account")[:40]}-{digest}'
        return self.data_root / POLLER_LEASE_DIR / f'openclaw-weixin-{safe}.lock'

    async def list_channels(self) -> dict[str, Any]:
        settings = self._settings()
        values = await settings.values()
        allowlist = values.get('inbound_allowlist_json')
        allowlist = allowlist if isinstance(allowlist, dict) else {}
        bots = await self._bots(include_secret=True)
        adapter_info = self._adapter_infos()
        catalog = self._platform_catalog(adapter_info)
        catalog_adapters = {str(item['adapter']) for item in catalog}
        channel_bots = [bot for bot in bots if str(bot.get('adapter') or '') in catalog_adapters]
        channels = [await self.public_channel(bot, allowlist=allowlist) for bot in channel_bots]
        configured_adapters = {str(bot.get('adapter') or '') for bot in bots}
        channel_by_adapter = {str(bot.get('adapter') or ''): channel for bot, channel in zip(channel_bots, channels)}
        platforms = []
        for item in catalog:
            adapter = item['adapter']
            info = adapter_info.get(adapter)
            present = bool(info) if adapter_info else True
            configured = adapter in configured_adapters
            dependency_error = self._adapter_import_error(adapter) if present else ''
            available = bool(present and not dependency_error)
            channel = channel_by_adapter.get(adapter)
            running = bool((channel or {}).get('runtime', {}).get('running'))
            if not present:
                verification = '适配器未找到'
            elif dependency_error:
                verification = '缺少运行依赖，安装后才能启用'
            elif configured and running:
                verification = '已启用运行；待真实入站消息验证'
            elif configured:
                verification = '已配置未运行'
            elif item.get('public_callback'):
                verification = '已接入原生回调入口；平台能访问回调地址后即可入站'
            else:
                verification = '未配置'
            platforms.append(
                {
                    **item,
                    'transport_label': TRANSPORT_LABELS.get(str(item.get('transport') or ''), ''),
                    'platform_key': normalize_platform(adapter),
                    'setup_kind': self._setup_kind(adapter) if available else '',
                    'available': available,
                    'present': bool(present),
                    'dependency_error': dependency_error,
                    'configured': bool(configured),
                    'enabled': bool((channel or {}).get('enabled')),
                    'running': running,
                    'channel_uuid': str((channel or {}).get('uuid') or ''),
                    'config_public': dict((channel or {}).get('config_public') or {}),
                    'config_secrets_set': dict((channel or {}).get('config_secrets_set') or {}),
                    'callback_urls': dict((channel or {}).get('callback_urls') or {}),
                    'schema': self._schema_from_info(info),
                    'verified': False,
                    'verification': verification,
                }
            )
        legacy = await self.legacy_bridge_status()
        pollers = [
            {
                'uuid': channel['uuid'],
                'account_id': channel['account_id'],
                'enabled': channel['enabled'],
                'running': channel['runtime'].get('running'),
            }
            for channel in channels
            if channel['platform'] == WECHAT_PLATFORM and channel['enabled']
        ]
        return {
            'channels': channels,
            'platforms': platforms,
            'inbound_allowlist': allowlist,
            'inbound_logs': await self.inbound_logs(limit=50),
            'legacy_bridge': legacy,
            'pollers': pollers,
        }

    # ------------------------------------------------------------------ writes
    async def _find_by_account(self, account_id: str) -> dict[str, Any] | None:
        for bot in await self._bots(include_secret=True):
            if platform_for_adapter(bot.get('adapter')) != WECHAT_PLATFORM:
                continue
            if self._account_id(bot) == account_id:
                return bot
        return None

    async def _new_bindings(self) -> list[dict[str, Any]]:
        webchat = getattr(self.ap, 'product_web_chat', None)
        if webchat is None:
            raise ChannelError('产品对话服务尚未就绪')
        route_uuid = await webchat.ensure_route_workflow()
        return [self._binding_for(route_uuid)]

    def _desired_adapter_config(self, current: dict[str, Any] | None, credentials: dict[str, Any]) -> dict[str, Any]:
        config = dict(current or {})
        if 'token' in credentials:
            config['token'] = str(credentials.get('token') or '').strip()
        if 'base_url' in credentials:
            config['base_url'] = str(credentials.get('base_url') or '').strip()
        if 'account_id' in credentials:
            config['account_id'] = str(credentials.get('account_id') or '').strip()
        config.setdefault('poll_timeout', 35)
        if self._legacy_health_url:
            config.setdefault('legacy_channel_health_url', self._legacy_health_url)
        if not config.get('token'):
            raise ChannelInvalid('微信 token 不能为空')
        if not config.get('base_url'):
            config['base_url'] = 'https://ilinkai.weixin.qq.com'
        if not config.get('account_id'):
            raise ChannelInvalid('微信 Bot 缺少 account_id，无法保证单轮询者')
        return config

    async def create_or_update_wechat(
        self,
        *,
        token: str,
        base_url: str = '',
        account_id: str = '',
        owner_sender_id: str = '',
        name: str = '',
        enable: bool = False,
    ) -> dict[str, Any]:
        credentials = {
            'token': token,
            'base_url': base_url,
            'account_id': account_id,
        }
        async with self._mutate_lock:
            created = False
            updated = False
            existing = await self._find_by_account(str(account_id or '').strip()) if account_id else None
            was_enabled = bool(existing.get('enable')) if existing else False
            bindings = await self._new_bindings()
            if existing is None:
                config = self._desired_adapter_config(None, credentials)
                bot_data = {
                    'name': name or CHANNEL_BOT_NAME,
                    'description': '微信机器人（iLink）：只用于机器人收发消息，不会读取或同步个人微信聊天记录。',
                    'adapter': WECHAT_ADAPTER,
                    'adapter_config': config,
                    'enable': False,
                    'event_bindings': bindings,
                }
                if enable:
                    await self._ensure_no_poller_conflict(
                        {'uuid': '', 'adapter': WECHAT_ADAPTER, 'adapter_config': config}
                    )
                context = await self._context()
                bot_uuid = await self.ap.bot_service.create_bot(context, bot_data)
                created = True
            else:
                bot_uuid = str(existing.get('uuid') or '')
                current_config = (
                    existing.get('adapter_config') if isinstance(existing.get('adapter_config'), dict) else {}
                )
                config = self._desired_adapter_config(current_config, credentials)
                account_changed = self._account_id(existing) != self._account_id(
                    {'adapter_config': config}
                )
                if enable:
                    await self._ensure_no_poller_conflict(
                        {**existing, 'adapter_config': config},
                        check_lock=not bool(existing.get('enable')) or account_changed,
                    )
                updates: dict[str, Any] = {}
                if config != current_config:
                    updates['adapter_config'] = config
                existing_bindings = (
                    existing.get('event_bindings') if isinstance(existing.get('event_bindings'), list) else []
                )
                managed = [
                    item
                    for item in existing_bindings
                    if str(item.get('target_type') or '') == 'workflow'
                    and str(item.get('target_uuid') or '') == bindings[0]['target_uuid']
                ]
                if not managed or len(existing_bindings) != 1:
                    updates['event_bindings'] = bindings
                if not enable and existing.get('enable'):
                    # 扫码冲突时调用 enable=False：必须真正停用已启用的同账号 Bot，
                    # 否则响应说“已保存为停用”，实际仍在轮询。
                    updates['enable'] = False
                if updates:
                    context = await self._context()
                    await self.ap.bot_service.update_bot(context, bot_uuid, updates)
                    updated = True

            seeded = False
            store = self._settings()
            values = await store.values()
            allowlist = values.get('inbound_allowlist_json')
            allowlist = allowlist if isinstance(allowlist, dict) else {}
            # 只在首次建立渠道（白名单里还没有 wechat 键）时把登录账号本人加入，
            # 不覆盖用户后来手工配置的白名单（包括故意清空）。
            if owner_sender_id and 'wechat' not in allowlist:
                await self.add_inbound_sender('wechat', owner_sender_id)
                seeded = True

            # 先写白名单再启用，避免启动瞬间的入站被空名单拒绝；同时让新 Bot
            # 在旧桥/同账号检查通过后才真正开始长轮询。
            if enable and not was_enabled:
                await self._apply_enable(bot_uuid, True, False)
                updated = True

            bot = await self.ap.bot_service.get_bot(
                await self._context(), bot_uuid, include_secret=True
            )
            return {
                'ok': True,
                'uuid': bot_uuid,
                'created': created,
                'updated': updated,
                'allowlist_seeded': seeded,
                'account_id': self._account_id(bot or {}),
                'channel': await self.public_channel(bot or {}) if bot else None,
            }

    async def start_slack_setup(
        self,
        *,
        adapter: str,
        name: str = '',
        access_token: str = '',
        refresh_token: str = '',
        webhook_url: str = '',
        socket_mode: bool = False,
        redirect_url: str = '',
    ) -> dict[str, Any]:
        """Start LangBot's native Slack quick setup for a product-managed bot.

        The native flow requires an existing bot UUID. The product normally has
        no Slack bot before the user opens this flow, so it creates the disabled
        bot first and reuses it afterwards. After OAuth completes the native
        service returns ``bot_token``/``signing_secret``; the normal product
        status route saves them into that bot. No credential is returned here.
        """

        from ..api.http.service.slack_setup import SlackSetupError, get_slack_setup

        adapter = str(adapter or '').strip()
        if adapter not in ('slack', 'slack-omni'):
            raise ChannelUnsupported('Slack 快速配置只支持 Slack 适配器')
        infos = self._adapter_infos()
        if infos and adapter not in infos:
            raise ChannelUnsupported(f'找不到适配器清单：{adapter}')
        dependency_error = self._adapter_import_error(adapter)
        if dependency_error:
            raise ChannelUnsupported(f'缺少运行依赖：{dependency_error}')
        access = str(access_token or '').strip()
        refresh = str(refresh_token or '').strip()
        if not access or not refresh:
            raise ChannelInvalid('Slack 快速配置需要填写配置 Access Token 和 Refresh Token')
        if not isinstance(socket_mode, bool):
            raise ChannelInvalid('Slack 连接方式无效')
        app_name = str(name or '').strip()[:35] or '知识中枢'

        context = await self._context()
        created_bot = ''
        async with self._mutate_lock:
            bots = await self._bots(include_secret=True)
            existing = next(
                (bot for bot in bots if str(bot.get('adapter') or '') == adapter),
                None,
            )
            if existing is not None:
                bot_uuid = str(existing.get('uuid') or '')
            else:
                item = self._catalog_item(adapter)
                bindings = await self._new_bindings()
                bot_uuid = await self.ap.bot_service.create_bot(
                    context,
                    {
                        'name': str(name or '').strip()[:80]
                        or f'{(item or {}).get("label") or adapter} · 知识中枢',
                        'description': 'Slack 渠道；授权完成后由快速配置写入原生凭据。',
                        'adapter': adapter,
                        'adapter_config': {},
                        'enable': False,
                        'event_bindings': bindings,
                    },
                )
                created_bot = bot_uuid

        prefix, _ = self._webhook_prefixes(self.ap)
        if socket_mode:
            if not redirect_url:
                redirect_url = f'{prefix}/api/v1/platform/adapters/slack/setup/callback'
        elif not webhook_url:
            webhook_url = f'{prefix}/bots/{bot_uuid}'
        try:
            started = await get_slack_setup(self.ap).start(
                context,
                bot_uuid=bot_uuid,
                access_token=access,
                refresh_token=refresh,
                webhook_url=str(webhook_url or '').strip(),
                name=app_name,
                socket_mode=socket_mode,
                redirect_url=str(redirect_url or '').strip(),
            )
        except SlackSetupError as exc:
            if created_bot:
                try:
                    await self.ap.bot_service.delete_bot(context, created_bot)
                except Exception:  # noqa: BLE001 - 启动失败先清理占位，不覆盖原始错误
                    pass
            messages = {
                'invalid_webhook_url': (
                    'Slack Webhook 回调地址必须是公网 HTTPS 地址；'
                    '请先把系统设置中的 Webhook 回调前缀配置为公网 HTTPS'
                ),
                'invalid_redirect_url': (
                    'Slack 长连接授权返回地址必须是 HTTPS，或 http://localhost 地址，'
                    '并以 /api/v1/platform/adapters/slack/setup/callback 结尾'
                ),
                'invalid_input': 'Slack 配置信息不完整或格式不正确',
                'slack_bot_not_found': '找不到用于 Slack 快速配置的机器人',
                'setup_already_active': '这个 Slack 机器人已有一个快速配置会话，请先完成或取消',
                'too_many_sessions': '快速配置会话过多，请稍后再试',
            }
            raise ChannelInvalid(messages.get(str(exc), f'Slack 快速配置失败：{exc}')) from exc
        return {
            'session_id': str(started.get('session_id') or ''),
            'bot_uuid': bot_uuid,
            'created': bool(created_bot),
        }

    async def _apply_enable(self, bot_uuid: str, enabled: bool, previous: bool) -> None:
        """启用/停用 Bot；启用失败时回退为停用，避免“库里已启用、运行没起来”。"""

        context = await self._context()
        try:
            await self.ap.bot_service.update_bot(context, bot_uuid, {'enable': bool(enabled)})
        except Exception as exc:  # noqa: BLE001 - 适配器加载失败要如实报给设置页
            if enabled and not previous:
                try:
                    await self.ap.bot_service.update_bot(context, bot_uuid, {'enable': False})
                except Exception:  # noqa: BLE001 - 回退失败不覆盖原始错误
                    pass
            action = '启用' if enabled else '停用'
            raise ChannelInvalid(f'{action}失败：{str(exc)[:240]}') from exc

    async def create_or_update_channel(
        self,
        *,
        platform: str,
        adapter_config: dict[str, Any] | None = None,
        name: str = '',
        enable: bool = False,
        owner_sender_id: str = '',
    ) -> dict[str, Any]:
        """用 LangBot 原生清单/适配器创建或更新非微信渠道。"""

        raw = str(platform or '').strip()
        items = self._platform_catalog()
        item = next((entry for entry in items if entry['id'] == raw), None)
        if item is None:
            item = next((entry for entry in items if entry['adapter'] == raw), None)
        if item is None:
            item = self._catalog_item(raw)
        if item is None:
            raise ChannelUnsupported('不支持这个渠道平台')
        adapter = str(item['adapter'])
        if adapter == WECHAT_ADAPTER:
            raise ChannelInvalid('微信渠道请使用微信扫码或微信专用参数')
        infos = self._adapter_infos()
        info = infos.get(adapter)
        if infos and not info:
            raise ChannelUnsupported(f'找不到适配器清单：{adapter}')
        dependency_error = self._adapter_import_error(adapter) if info else ''
        if dependency_error:
            raise ChannelUnsupported(f'缺少运行依赖：{dependency_error}')
        incoming = adapter_config if isinstance(adapter_config, dict) else {}
        async with self._mutate_lock:
            created = False
            updated = False
            bots = await self._bots(include_secret=True)
            existing = next(
                (bot for bot in bots if str(bot.get('adapter') or '') == adapter),
                None,
            )
            was_enabled = bool(existing.get('enable')) if existing else False
            bindings = await self._new_bindings()
            if existing is None:
                config = self._validated_adapter_config(adapter, incoming, None)
                bot_data = {
                    'name': str(name).strip()[:80] or f'{item["label"]} · 知识中枢',
                    'description': f'{item["label"]}渠道；事件进入知识中枢产品路由。',
                    'adapter': adapter,
                    'adapter_config': config,
                    'enable': False,
                    'event_bindings': bindings,
                }
                bot_uuid = await self.ap.bot_service.create_bot(await self._context(), bot_data)
                created = True
            else:
                bot_uuid = str(existing.get('uuid') or '')
                current_config = (
                    existing.get('adapter_config')
                    if isinstance(existing.get('adapter_config'), dict)
                    else {}
                )
                config = self._validated_adapter_config(adapter, incoming, current_config)
                updates: dict[str, Any] = {}
                if config != current_config:
                    updates['adapter_config'] = config
                if str(name).strip():
                    updates['name'] = str(name).strip()[:80]
                existing_bindings = (
                    existing.get('event_bindings')
                    if isinstance(existing.get('event_bindings'), list)
                    else []
                )
                managed = [
                    binding
                    for binding in existing_bindings
                    if str(binding.get('target_type') or '') == 'workflow'
                    and str(binding.get('target_uuid') or '') == bindings[0]['target_uuid']
                ]
                if not managed or len(existing_bindings) != 1:
                    updates['event_bindings'] = bindings
                if updates:
                    try:
                        await self.ap.bot_service.update_bot(
                            await self._context(), bot_uuid, updates
                        )
                    except Exception as exc:  # noqa: BLE001
                        rollback: dict[str, Any] = {}
                        if 'adapter_config' in updates:
                            rollback['adapter_config'] = current_config
                        if rollback:
                            try:
                                await self.ap.bot_service.update_bot(
                                    await self._context(), bot_uuid, rollback
                                )
                            except Exception:  # noqa: BLE001
                                pass
                        raise ChannelInvalid(f'保存失败：{str(exc)[:240]}') from exc
                    updated = True
            seeded = False
            store = self._settings()
            values = await store.values()
            allowlist = values.get('inbound_allowlist_json')
            allowlist = allowlist if isinstance(allowlist, dict) else {}
            platform_key = normalize_platform(adapter)
            if owner_sender_id and platform_key not in allowlist:
                await self.add_inbound_sender(platform_key, owner_sender_id)
                seeded = True
            if enable and not was_enabled:
                await self._apply_enable(bot_uuid, True, False)
                updated = True
            elif not enable and was_enabled:
                await self._apply_enable(bot_uuid, False, True)
                updated = True
            bot = await self.ap.bot_service.get_bot(
                await self._context(), bot_uuid, include_secret=True
            )
            return {
                'ok': True,
                'uuid': bot_uuid,
                'created': created,
                'updated': updated,
                'allowlist_seeded': seeded,
                'account_id': '',
                'channel': await self.public_channel(bot or {}) if bot else None,
            }

    async def enable_bot(self, bot_uuid: str, enabled: bool) -> dict[str, Any]:
        context = await self._context()
        bot = await self.ap.bot_service.get_bot(context, bot_uuid, include_secret=True)
        if bot is None:
            raise ChannelNotFound('渠道 Bot 不存在')
        async with self._mutate_lock:
            if enabled:
                await self._ensure_no_poller_conflict(
                    bot,
                    check_lock=not bool(bot.get('enable')),
                )
            await self._apply_enable(bot_uuid, bool(enabled), bool(bot.get('enable')))
        fresh = await self.ap.bot_service.get_bot(context, bot_uuid, include_secret=True)
        return await self.public_channel(fresh or bot)

    async def update_channel(
        self,
        bot_uuid: str,
        *,
        name: str | None = None,
        adapter_config: dict[str, Any] | None = None,
        enabled: bool | None = None,
    ) -> dict[str, Any]:
        context = await self._context()
        async with self._mutate_lock:
            current = await self.ap.bot_service.get_bot(context, bot_uuid, include_secret=True)
            if current is None:
                raise ChannelNotFound('渠道 Bot 不存在')
            adapter = str(current.get('adapter') or '')
            updates: dict[str, Any] = {}
            if name is not None and str(name).strip():
                updates['name'] = str(name).strip()[:80]
            if adapter == WECHAT_ADAPTER:
                if adapter_config is not None:
                    current_config = (
                        current.get('adapter_config')
                        if isinstance(current.get('adapter_config'), dict)
                        else {}
                    )
                    merged = set(adapter_config) & {'token', 'base_url', 'account_id', 'poll_timeout'}
                    if not merged:
                        raise ChannelInvalid('adapter_config 至少要包含 token/base_url/account_id/poll_timeout')
                    config = self._desired_adapter_config(current_config, adapter_config)
                    account_changed = current_config.get('account_id', '') != config.get('account_id', '')
                    if config != current_config:
                        updates['adapter_config'] = config
                else:
                    account_changed = False
            else:
                item = self._catalog_item(adapter)
                if item is None:
                    raise ChannelUnsupported('不支持这个渠道平台')
                infos = self._adapter_infos()
                info = infos.get(adapter)
                if infos and not info:
                    raise ChannelUnsupported(f'找不到适配器清单：{adapter}')
                if enabled and self._adapter_import_error(adapter):
                    raise ChannelUnsupported('缺少运行依赖：' + self._adapter_import_error(adapter))
                account_changed = False
                if adapter_config is not None:
                    current_config = (
                        current.get('adapter_config')
                        if isinstance(current.get('adapter_config'), dict)
                        else {}
                    )
                    config = self._validated_adapter_config(adapter, adapter_config, current_config)
                    if config != current_config:
                        updates['adapter_config'] = config
            final_enable = bool(current.get('enable')) if enabled is None else bool(enabled)
            if final_enable:
                target = {**current, **updates, 'enable': True}
                await self._ensure_no_poller_conflict(
                    target,
                    check_lock=not bool(current.get('enable')) or account_changed,
                )
            if enabled is not None and final_enable != bool(current.get('enable')):
                updates['enable'] = final_enable
            if updates:
                try:
                    await self.ap.bot_service.update_bot(context, bot_uuid, updates)
                except Exception as exc:  # noqa: BLE001 - 运行失败回滚配置与启停
                    rollback: dict[str, Any] = {}
                    if 'adapter_config' in updates:
                        rollback['adapter_config'] = current.get('adapter_config') or {}
                    if 'enable' in updates:
                        rollback['enable'] = bool(current.get('enable'))
                    if rollback:
                        try:
                            await self.ap.bot_service.update_bot(context, bot_uuid, rollback)
                        except Exception:  # noqa: BLE001
                            pass
                    raise ChannelInvalid(f'保存失败：{str(exc)[:240]}') from exc
        fresh = await self.ap.bot_service.get_bot(context, bot_uuid, include_secret=True)
        return await self.public_channel(fresh or current)

    # ------------------------------------------------------------------ QR login
    async def start_wechat_qr(self) -> dict[str, Any]:
        """Start an iLink QR login; the token is only ever held server-side."""

        from ..platform.credential_setup import CredentialSetupError, get_credential_setup

        service = get_credential_setup(self.ap)
        context = await self._context()
        try:
            started = await service.weixin_start(request_context=context)
        except CredentialSetupError as exc:
            raise ChannelError(f'微信机器人登录启动失败：{exc}') from exc
        except Exception as exc:  # noqa: BLE001 - 扫码服务失败统一转成渠道错误
            raise ChannelError(f'微信机器人登录启动失败：{type(exc).__name__}') from exc
        session_id = str(started.get('session_id') or '').strip()
        qr_data_url = str(started.get('qr_data_url') or '').strip()
        if not session_id or not qr_data_url:
            raise ChannelError('微信机器人登录没有返回二维码，请重试')
        return {
            'ok': True,
            'session_id': session_id,
            'qr_data_url': qr_data_url,
            'expire_at': started.get('expire_at'),
        }

    async def poll_wechat_qr(self, session_id: str, *, enable: bool = True) -> dict[str, Any]:
        """Poll a QR login and, once confirmed, save/enable the WeChat bot.

        The upstream status payload contains the bot token. It is consumed here
        and never copied into the product response.
        """

        from ..platform.credential_setup import CredentialSetupError, get_credential_setup

        service = get_credential_setup(self.ap)
        context = await self._context()
        try:
            status = await service.weixin_status(session_id=session_id, request_context=context)
        except CredentialSetupError:
            raise
        except Exception as exc:  # noqa: BLE001 - 状态查询失败按渠道错误返回
            raise ChannelError(f'微信扫码状态查询失败：{type(exc).__name__}') from exc
        state = str(status.get('status') or '')
        if state != 'success':
            payload: dict[str, Any] = {
                'ok': True,
                'status': state,
                'qr_data_url': status.get('qr_data_url'),
                'expire_at': status.get('expire_at'),
            }
            if status.get('error'):
                payload['error'] = str(status.get('error'))
            return payload

        token = str(status.get('token') or '').strip()
        base_url = str(status.get('base_url') or '').strip()
        account_id = str(status.get('account_id') or '').strip()
        owner = str(status.get('user_id') or '').strip()
        if not token or not account_id:
            return {
                'ok': False,
                'status': 'error',
                'error': '登录已确认，但微信没有返回账号令牌，请重新扫码',
            }

        try:
            result = await self.create_or_update_wechat(
                token=token,
                base_url=base_url,
                account_id=account_id,
                owner_sender_id=owner,
                enable=enable,
            )
        except ChannelConflict as exc:
            # 扫码本身已经成功，不能因为旧 Node 桥还开着就把新登录态丢掉：
            # 先停用保存（token 已持久化），待旧桥停掉后再启用。
            if not enable:
                raise
            result = await self.create_or_update_wechat(
                token=token,
                base_url=base_url,
                account_id=account_id,
                owner_sender_id=owner,
                enable=False,
            )
            channel = result.get('channel') or {}
            return {
                'ok': True,
                'status': 'saved_disabled',
                'message': str(exc),
                'conflict': str(exc),
                'bot_created': bool(result.get('created')),
                'updated': bool(result.get('updated')),
                'enabled': False,
                'channel': channel,
            }
        channel = result.get('channel') or {}
        return {
            'ok': True,
            'status': 'success',
            'bot_created': bool(result.get('created')),
            'updated': bool(result.get('updated')),
            'enabled': bool(channel.get('enabled')),
            'channel': channel,
        }

    async def cancel_wechat_qr(self, session_id: str) -> dict[str, Any]:
        from ..platform.credential_setup import get_credential_setup

        service = get_credential_setup(self.ap)
        context = await self._context()
        await service.weixin_cancel(session_id=session_id, request_context=context)
        return {'ok': True, 'status': 'cancelled'}


__all__ = [
    'ChannelConflict',
    'ChannelError',
    'ChannelInvalid',
    'ChannelNotFound',
    'ChannelUnsupported',
    'PLATFORM_CATALOG',
    'ProductChannelService',
    'WECHAT_ADAPTER',
    'WECHAT_PLATFORM',
    'normalize_platform',
    'platform_for_adapter',
]
