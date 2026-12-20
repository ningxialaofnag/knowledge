"""产品渠道服务：微信（iLink）扫码登录、入站白名单与单轮询者保护。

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
CHANNEL_BOT_NAME = '知识中枢 · 微信'
DEFAULT_LEGACY_HEALTH_URL = 'http://127.0.0.1:8767/health'
INBOUND_LOG_LIMIT = 1000
POLLER_LEASE_DIR = 'channel-locks'

# 手册 11.4/4.9：个人微信 iLink 走长轮询；其余列出的平台保留适配器，但
# 本地部署没有公网回调入口，验收单只能写“未配置/未验证”，不能写“可用”。
PLATFORM_CATALOG: tuple[dict[str, Any], ...] = (
    {
        'id': 'wechat',
        'label': '微信（个人号 iLink）',
        'adapter': 'openclaw-weixin',
        'transport': 'long_poll',
        'public_callback': False,
        'note': '旧 Node 桥停止后才能启用；同一 iLink 账号只允许一个轮询者。',
    },
    {
        'id': 'qq',
        'label': 'QQ',
        'adapter': 'qqofficial',
        'transport': 'webhook',
        'public_callback': True,
        'note': '适配器代码保留；无凭据/公网入口时未配置、未验证。',
    },
    {
        'id': 'wecom',
        'label': '企业微信',
        'adapter': 'wecom',
        'transport': 'webhook',
        'public_callback': True,
        'note': '适配器代码保留；无凭据/公网入口时未配置、未验证。',
    },
    {
        'id': 'dingtalk',
        'label': '钉钉',
        'adapter': 'dingtalk',
        'transport': 'webhook',
        'public_callback': True,
        'note': '适配器代码保留；无凭据/公网入口时未配置、未验证。',
    },
    {
        'id': 'feishu',
        'label': '飞书',
        'adapter': 'lark',
        'transport': 'webhook',
        'public_callback': True,
        'note': '适配器代码保留；无凭据/公网入口时未配置、未验证。',
    },
)

PLATFORM_ALIASES = {
    'wechat': 'wechat',
    'weixin': 'wechat',
    'weixin-adapter': 'wechat',
    'openclaw-weixin': 'wechat',
    'openclawweixinadapter': 'wechat',
    'qq': 'qq',
    'qqofficial': 'qq',
    'qqofficialadapter': 'qq',
    'wecom': 'wecom',
    'wecomadapter': 'wecom',
    'wecombot': 'wecom',
    'dingtalk': 'dingtalk',
    'dingtalkadapter': 'dingtalk',
    'feishu': 'feishu',
    'lark': 'feishu',
    'larkadapter': 'feishu',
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
    for suffix in ('adapter', 'platform'):
        if raw.endswith(suffix) and raw[: -len(suffix)] in PLATFORM_ALIASES:
            return PLATFORM_ALIASES[raw[: -len(suffix)]]
    return raw


def platform_for_adapter(adapter: Any) -> str:
    return normalize_platform(str(adapter or ''))


def _utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _clean_text(value: Any, *, limit: int = 200) -> str:
    return str(value or '').strip()[:limit]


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
        peers = allowlist.get(platform_key)
        if isinstance(peers, str):
            peers = [peers]
        peers = [str(item).strip() for item in (peers or []) if str(item).strip()]
        # 兼容迁移前用户在策略里写了适配器名（openclaw-weixin）的白名单。
        if not peers and platform_key == 'wechat':
            for alias in ('openclaw-weixin', 'weixin', 'wechat'):
                raw = allowlist.get(alias)
                if isinstance(raw, str):
                    raw = [raw]
                if isinstance(raw, list) and raw:
                    peers = [str(item).strip() for item in raw if str(item).strip()]
                    break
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
        values = await store.values()
        allowlist = dict(values.get('inbound_allowlist_json') or {})
        peers = allowlist.get(platform_key)
        if isinstance(peers, str):
            peers = [peers]
        peers = [str(item) for item in (peers or []) if str(item)]
        if sender not in peers:
            peers.append(sender)
        allowlist[platform_key] = peers
        return await store.write({'inbound_allowlist_json': allowlist}, updated_by='channel-login')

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

    async def public_channel(self, bot: dict[str, Any], *, allowlist: dict[str, Any] | None = None) -> dict[str, Any]:
        platform = platform_for_adapter(bot.get('adapter'))
        config = bot.get('adapter_config') if isinstance(bot.get('adapter_config'), dict) else {}
        if allowlist is None:
            try:
                values = await self._settings().values()
                allowlist = values.get('inbound_allowlist_json')
            except Exception:  # noqa: BLE001 - 展示层不因白名单读取失败而不可用
                allowlist = None
            allowlist = allowlist if isinstance(allowlist, dict) else {}
        peers = allowlist.get(platform) or []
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
            'enabled': enabled,
            'status': status,
            'runtime': runtime,
            'account_id': self._account_id(bot),
            'base_url': str(config.get('base_url') or ''),
            'token_set': bool(str(config.get('token') or '').strip()),
            'allowlist_count': len(peers),
            'allowlist': [str(item) for item in peers],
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
        channel_bots = [bot for bot in bots if platform_for_adapter(bot.get('adapter')) in {
            str(item['id']) for item in PLATFORM_CATALOG
        }]
        channels = [await self.public_channel(bot, allowlist=allowlist) for bot in channel_bots]
        adapter_info = {}
        platform_mgr = getattr(self.ap, 'platform_mgr', None)
        if platform_mgr is not None and hasattr(platform_mgr, 'get_available_adapters_info'):
            try:
                adapter_info = {
                    str(item.get('metadata', {}).get('name') or item.get('name') or ''): item
                    for item in platform_mgr.get_available_adapters_info()
                }
            except Exception:  # noqa: BLE001 - 目录展示失败不影响渠道读写
                adapter_info = {}
        configured_adapters = {str(bot.get('adapter') or '') for bot in bots}
        platforms = []
        for item in PLATFORM_CATALOG:
            adapter = item['adapter']
            present = adapter in adapter_info if adapter_info else True
            configured = adapter in configured_adapters
            platforms.append(
                {
                    **item,
                    'available': bool(present),
                    'configured': bool(configured),
                    'verified': False,
                    'verification': '未验证：需要真实凭据与入站消息验收' if configured else '未配置',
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
                    'description': '微信个人号（iLink）渠道；事件进入知识中枢产品路由。',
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
                await self.ap.bot_service.update_bot(
                    await self._context(), bot_uuid, {'enable': True}
                )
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
            await self.ap.bot_service.update_bot(context, bot_uuid, {'enable': bool(enabled)})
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
            platform = platform_for_adapter(current.get('adapter'))
            if platform != WECHAT_PLATFORM and (adapter_config is not None or enabled is not None):
                raise ChannelUnsupported('当前只支持配置文件中的微信渠道；其他平台保留适配器但未配置')
            updates: dict[str, Any] = {}
            if name is not None and str(name).strip():
                updates['name'] = str(name).strip()[:80]
            if adapter_config is not None:
                current_config = (
                    current.get('adapter_config') if isinstance(current.get('adapter_config'), dict) else {}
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
                await self.ap.bot_service.update_bot(context, bot_uuid, updates)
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
            raise ChannelError(f'微信扫码登录启动失败：{exc}') from exc
        except Exception as exc:  # noqa: BLE001 - 扫码服务失败统一转成渠道错误
            raise ChannelError(f'微信扫码登录启动失败：{type(exc).__name__}') from exc
        session_id = str(started.get('session_id') or '').strip()
        qr_data_url = str(started.get('qr_data_url') or '').strip()
        if not session_id or not qr_data_url:
            raise ChannelError('微信扫码登录没有返回二维码，请重试')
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
