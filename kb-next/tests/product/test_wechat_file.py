from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import socket
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import aiohttp.web
import langbot_plugin.api.definition.abstract.platform.event_logger as abstract_event_logger
import langbot_plugin.api.entities.builtin.platform.message as platform_message
import pytest

from langbot.libs.openclaw_weixin_api import client as weixin_client_module
from langbot.libs.openclaw_weixin_api.client import OpenClawWeixinClient, _redact_secrets
from langbot.libs.openclaw_weixin_api.types import (
    CDNMedia,
    FileItem,
    GetUpdatesResponse,
    ImageItem,
    LoginResult,
    MessageItem,
    QRCodeResponse,
    QRStatusResponse,
    TextItem,
    WeixinMessage,
)
from langbot.pkg.platform.sources import openclaw_weixin as weixin_module
from langbot.pkg.platform.sources.openclaw_weixin import (
    OpenClawWeixinAdapter,
    OpenClawWeixinDeliveryError,
    OpenClawWeixinLegacyBridgeError,
    OpenClawWeixinMessageConverter,
    OpenClawWeixinPollerLockError,
    OpenClawWeixinUnsupportedComponentError,
    _sanitize_error_text,
)

MAX_BYTES = 10 * 1024 * 1024
PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'fake-png-payload'
JPEG_BYTES = b'\xff\xd8\xff\xe0' + b'fake-jpeg-payload'
GIF_BYTES = b'GIF89a' + b'fake-gif-payload'
WEBP_BYTES = b'RIFF' + b'\x10\x00\x00\x00' + b'WEBP' + b'fake-webp-payload'


class FakeEventLogger(abstract_event_logger.AbstractEventLogger):
    def __init__(self):
        self.entries: list[tuple[str, str]] = []

    async def info(self, text, images=None, message_session_id=None, no_throw=True):
        self.entries.append(('info', text))

    async def debug(self, text, images=None, message_session_id=None, no_throw=True):
        self.entries.append(('debug', text))

    async def warning(self, text, images=None, message_session_id=None, no_throw=True):
        self.entries.append(('warning', text))

    async def error(self, text, images=None, message_session_id=None, no_throw=True):
        self.entries.append(('error', text))


class FakeClient:
    def __init__(self, *, downloads=None, updates=None, login_result=None):
        self.downloads = list(downloads or [])
        self.updates = list(updates or [])
        self.login_result = login_result
        self.download_calls = []
        self.fail_download: BaseException | None = None
        self.sent_texts: list[tuple[str, str, str]] = []
        self.sent_files: list[tuple[str, bytes, str, str]] = []
        self.sent_images: list[tuple[str, bytes, str]] = []
        self.login_calls = 0
        self.login_hook = None
        self.get_updates_calls = 0
        self.update_buffers: list[str] = []
        self.closed = False
        self.adapter: OpenClawWeixinAdapter | None = None
        self.block_event: asyncio.Event | None = None
        self.started_event = asyncio.Event()

    async def download_media(self, media):
        self.download_calls.append(media)
        if self.fail_download is not None:
            raise self.fail_download
        if not self.downloads:
            return b''
        return self.downloads.pop(0)

    async def send_text(self, to_user_id, text, context_token=''):
        self.sent_texts.append((to_user_id, text, context_token))

    async def send_file(self, to_user_id, file_bytes, file_name, context_token=''):
        self.sent_files.append((to_user_id, file_bytes, file_name, context_token))

    async def send_image(self, to_user_id, image_bytes, context_token=''):
        self.sent_images.append((to_user_id, image_bytes, context_token))

    async def login(self, on_qrcode=None):
        self.login_calls += 1
        if self.login_hook is not None:
            await self.login_hook()
        if self.login_result is None:
            raise AssertionError('unexpected login call')
        return self.login_result

    async def get_updates(self, get_updates_buf='', timeout=0):
        self.get_updates_calls += 1
        self.update_buffers.append(get_updates_buf)
        if self.block_event is not None:
            self.started_event.set()
            await self.block_event.wait()
        if self.updates:
            return self.updates.pop(0)
        if self.adapter is not None:
            self.adapter._polling = False
        return GetUpdatesResponse(ret=0, errcode=0, msgs=[], get_updates_buf=get_updates_buf)

    async def close(self):
        self.closed = True


def make_adapter(config: dict | None = None, client=None):
    event_logger = FakeEventLogger()
    resolved_config = {
        'base_url': 'https://example.invalid',
        'token': 'test-token',
        'account_id': 'acct-test',
    }
    if config:
        resolved_config.update(config)
    adapter = OpenClawWeixinAdapter(resolved_config, event_logger)
    if client is not None:
        adapter.client = client
    return adapter, event_logger


def make_message(*items: MessageItem) -> WeixinMessage:
    return WeixinMessage(
        message_type=WeixinMessage.TYPE_USER,
        from_user_id='user-1',
        item_list=list(items),
    )


def make_media() -> CDNMedia:
    # Values are placeholders; tests never hit the network.
    return CDNMedia(encrypt_query_param='placeholder-param', aes_key='cGxhY2Vob2xkZXI=')


@contextlib.asynccontextmanager
async def legacy_health_server(payload: dict):
    async def handle(_request):
        return aiohttp.web.json_response(payload)

    app = aiohttp.web.Application()
    app.router.add_get('/health', handle)
    runner = aiohttp.web.AppRunner(app)
    await runner.setup()
    site = aiohttp.web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        yield f'http://127.0.0.1:{port}/health'
    finally:
        await runner.cleanup()


def unused_local_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


async def test_text_inbound_converts_to_plain():
    msg = make_message(MessageItem(type=MessageItem.TEXT, text_item=TextItem(text='你好')))

    chain = await OpenClawWeixinMessageConverter.target2yiri(msg)

    assert len(chain) == 1
    assert isinstance(chain[0], platform_message.Plain)
    assert chain[0].text == '你好'


@pytest.mark.parametrize(
    ('image_bytes', 'expected_prefix'),
    [
        (PNG_BYTES, 'data:image/png;base64,'),
        (JPEG_BYTES, 'data:image/jpeg;base64,'),
        (GIF_BYTES, 'data:image/gif;base64,'),
        (WEBP_BYTES, 'data:image/webp;base64,'),
    ],
)
async def test_image_inbound_download_uses_detected_mime(image_bytes, expected_prefix):
    fake = FakeClient(downloads=[image_bytes])
    adapter, _ = make_adapter(client=fake)
    item = MessageItem(
        type=MessageItem.IMAGE,
        image_item=ImageItem(media=make_media(), mid_size=len(image_bytes)),
    )
    msg = make_message(item)

    await adapter._download_media_items(msg)
    chain = await OpenClawWeixinMessageConverter.target2yiri(msg)

    assert len(fake.download_calls) == 1
    assert len(chain) == 1
    component = chain[0]
    assert isinstance(component, platform_message.Image)
    assert component.base64.startswith(expected_prefix)
    assert base64.b64decode(component.base64.split(',', 1)[1]) == image_bytes


async def test_file_inbound_download_success_preserves_name_size_and_bytes():
    file_bytes = b'hello file body'
    fake = FakeClient(downloads=[file_bytes])
    adapter, _ = make_adapter(client=fake)
    item = MessageItem(
        type=MessageItem.FILE,
        file_item=FileItem(
            media=make_media(),
            file_name='notes.txt',
            len=str(len(file_bytes)),
        ),
    )
    msg = make_message(item)

    await adapter._download_media_items(msg)
    chain = await OpenClawWeixinMessageConverter.target2yiri(msg)

    assert len(fake.download_calls) == 1
    assert len(chain) == 1
    component = chain[0]
    assert isinstance(component, platform_message.File)
    assert component.name == 'notes.txt'
    assert component.size == len(file_bytes)
    assert component.base64.startswith('data:text/plain;base64,')
    assert base64.b64decode(component.base64.split(',', 1)[1]) == file_bytes


async def test_file_inbound_download_failure_is_explicit_unknown_and_sanitized(caplog):
    secret_url = 'https://cdn.example/download?encrypt_query_param=SECRET-URL&token=SECRET-TOKEN'
    fake = FakeClient()
    fake.fail_download = RuntimeError(f'download failed {secret_url} aes_key=SECRET-AESKEY token=SECRET-TOKEN')
    adapter, _ = make_adapter(client=fake)
    item = MessageItem(
        type=MessageItem.FILE,
        file_item=FileItem(media=make_media(), file_name='report.pdf', len='10'),
    )
    msg = make_message(item)

    with caplog.at_level(logging.WARNING, logger='langbot.openclaw-weixin'):
        await adapter._download_media_items(msg)
        chain = await OpenClawWeixinMessageConverter.target2yiri(msg)

    assert len(chain) == 1
    component = chain[0]
    assert isinstance(component, platform_message.Unknown)
    assert '文件下载失败' in component.text
    assert 'report.pdf' in component.text
    for secret in ('SECRET-URL', 'SECRET-TOKEN', 'SECRET-AESKEY', 'cdn.example'):
        assert secret not in component.text
        assert secret not in caplog.text


async def test_file_inbound_over_limit_is_explicit_unknown_without_download():
    fake = FakeClient(downloads=[b'never used'])
    adapter, _ = make_adapter(client=fake)
    item = MessageItem(
        type=MessageItem.FILE,
        file_item=FileItem(
            media=make_media(),
            file_name='report.pdf',
            len=str(MAX_BYTES + 1),
        ),
    )
    msg = make_message(item)

    await adapter._download_media_items(msg)
    chain = await OpenClawWeixinMessageConverter.target2yiri(msg)

    assert fake.download_calls == []
    assert len(chain) == 1
    component = chain[0]
    assert isinstance(component, platform_message.Unknown)
    assert '文件下载失败' in component.text
    assert 'report.pdf' in component.text
    assert '10MB' in component.text


async def test_file_outbound_sends_bytes_via_send_file():
    file_bytes = b'outbound file bytes'
    encoded = base64.b64encode(file_bytes).decode('ascii')
    fake = FakeClient()
    adapter, _ = make_adapter(client=fake)
    adapter._context_tokens['user-1'] = 'ctx-out'
    chain = platform_message.MessageChain(
        [
            platform_message.File(
                name='result.txt',
                size=len(file_bytes),
                base64=f'data:text/plain;base64,{encoded}',
            )
        ]
    )

    await adapter.send_message('friend', 'user-1', chain)

    assert fake.sent_files == [('user-1', file_bytes, 'result.txt', 'ctx-out')]
    assert fake.sent_texts == []


async def test_file_outbound_without_bytes_notifies_user_and_raises():
    fake = FakeClient()
    adapter, _ = make_adapter(client=fake)
    chain = platform_message.MessageChain([platform_message.File(name='empty.txt')])

    with pytest.raises(OpenClawWeixinDeliveryError):
        await adapter.send_message('friend', 'user-1', chain)

    assert fake.sent_files == []
    assert len(fake.sent_texts) == 1
    notice = fake.sent_texts[0][1]
    assert '未能回传' in notice
    assert 'Web 端下载' in notice
    assert 'empty.txt' in notice


async def test_file_outbound_over_limit_notifies_user_and_raises():
    fake = FakeClient()
    adapter, _ = make_adapter(client=fake)
    max_encoded_chars = 4 * ((MAX_BYTES + 2) // 3) + 4
    oversized_base64 = 'A' * (max_encoded_chars + 1)
    chain = platform_message.MessageChain(
        [platform_message.File(name='big.bin', base64=oversized_base64)]
    )

    with pytest.raises(OpenClawWeixinDeliveryError):
        await adapter.send_message('friend', 'user-1', chain)

    assert fake.sent_files == []
    assert len(fake.sent_texts) == 1
    notice = fake.sent_texts[0][1]
    assert '未能回传' in notice
    assert 'Web 端下载' in notice
    assert 'big.bin' in notice


async def test_unsupported_outbound_component_notifies_and_records(caplog):
    fake = FakeClient()
    adapter, event_logger = make_adapter(client=fake)
    chain = platform_message.MessageChain(
        [
            platform_message.Plain(text='hello'),
            platform_message.At(target='123'),
        ]
    )

    with caplog.at_level(logging.WARNING, logger='langbot.openclaw-weixin'):
        with pytest.raises(OpenClawWeixinUnsupportedComponentError):
            await adapter.send_message('friend', 'user-1', chain)

    texts = [text for _, text, _ in fake.sent_texts]
    assert texts[0] == 'hello'
    assert any('不支持' in text and 'At' in text for text in texts[1:])
    assert '不支持' in caplog.text
    assert any('不支持' in text for _, text in event_logger.entries)


async def test_poll_loop_relogin_on_session_expired_and_continues(monkeypatch):
    fake = FakeClient(
        updates=[
            GetUpdatesResponse(errcode=-14),
            GetUpdatesResponse(ret=0, errcode=0, msgs=[], get_updates_buf='next'),
        ],
        login_result=LoginResult(
            token='new-token',
            base_url='https://example.invalid',
            account_id='acct-1',
        ),
    )
    adapter, event_logger = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'old-token', 'account_id': 'acct-1'},
        fake,
    )
    fake.adapter = adapter
    created = []

    def factory(base_url, token):
        created.append((base_url, token))
        return fake

    monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', factory)
    adapter._polling = True

    await asyncio.wait_for(adapter._poll_loop(), timeout=2)

    assert fake.login_calls == 1
    assert fake.get_updates_calls == 3
    assert adapter.config['token'] == 'new-token'
    assert created == [('https://example.invalid', 'new-token')]
    assert any('session expired' in text for _, text in event_logger.entries)


async def test_run_async_relogin_keeps_single_lock(tmp_path, monkeypatch):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.delenv('KB_LEGACY_CHANNEL_HEALTH_URL', raising=False)
    fake = FakeClient(
        updates=[
            GetUpdatesResponse(errcode=-14),
            GetUpdatesResponse(ret=0, errcode=0, msgs=[], get_updates_buf='next'),
        ],
        login_result=LoginResult(
            token='new-token',
            base_url='https://example.invalid',
            account_id='acct-relogin',
        ),
    )
    adapter, _ = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'old-token', 'account_id': 'acct-relogin'},
        fake,
    )
    fake.adapter = adapter
    observed = {}

    async def login_hook():
        observed['fd_during_login'] = adapter._poll_lock_fd
        observed['lock_path'] = adapter._poll_lock_path()

    fake.login_hook = login_hook
    other, _ = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'other', 'account_id': 'acct-relogin'},
    )
    acquire_calls = []
    original_acquire = OpenClawWeixinAdapter._acquire_poll_lock

    async def counting_acquire(self):
        acquire_calls.append(self._poll_lock_identity())
        return await original_acquire(self)

    monkeypatch.setattr(OpenClawWeixinAdapter, '_acquire_poll_lock', counting_acquire)
    monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', lambda base_url, token: fake)

    await asyncio.wait_for(adapter.run_async(), timeout=2)

    assert fake.login_calls == 1
    assert adapter.config['token'] == 'new-token'
    assert acquire_calls == ['acct-relogin']
    assert isinstance(observed['fd_during_login'], int)
    assert Path(observed['lock_path']).exists()
    assert adapter._poll_lock_fd is None

    await other._acquire_poll_lock()
    assert other._poll_lock_fd is not None
    other._release_poll_lock()


async def test_single_poller_lock_allows_only_one_per_account(tmp_path, monkeypatch):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.delenv('KB_LEGACY_CHANNEL_HEALTH_URL', raising=False)
    fake1 = FakeClient()
    fake1.block_event = asyncio.Event()
    fake2 = FakeClient()
    fake2.adapter = None
    adapter1, _ = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'tok-a', 'account_id': 'acct-shared'},
        fake1,
    )
    adapter2, event_logger2 = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'tok-b', 'account_id': 'acct-shared'},
        fake2,
    )

    def factory(base_url, token):
        return fake1 if token == 'tok-a' else fake2

    monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', factory)
    task1 = asyncio.create_task(adapter1.run_async())
    await asyncio.wait_for(fake1.started_event.wait(), timeout=2)

    with pytest.raises(OpenClawWeixinPollerLockError):
        await adapter2.run_async()

    assert adapter2._poll_task is None
    assert adapter2._poll_lock_fd is None
    assert fake2.get_updates_calls == 0
    assert any('poller' in text for _, text in event_logger2.entries)
    assert len(list((tmp_path / 'channel-locks').glob('*.lock'))) == 1

    await adapter1.kill()
    await asyncio.wait_for(task1, timeout=2)
    assert adapter1._poll_lock_fd is None

    fake2.adapter = adapter2
    await asyncio.wait_for(adapter2.run_async(), timeout=2)
    assert fake2.get_updates_calls >= 1
    assert adapter2._poll_lock_fd is None


async def test_single_poller_lock_different_accounts_do_not_block(tmp_path, monkeypatch):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.delenv('KB_LEGACY_CHANNEL_HEALTH_URL', raising=False)
    fake_a = FakeClient()
    fake_a.block_event = asyncio.Event()
    fake_b = FakeClient()
    fake_b.block_event = asyncio.Event()
    adapter_a, _ = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'tok-a', 'account_id': 'acct-a'},
        fake_a,
    )
    adapter_b, _ = make_adapter(
        {'base_url': 'https://example.invalid', 'token': 'tok-b', 'account_id': 'acct-b'},
        fake_b,
    )

    def factory(base_url, token):
        return fake_a if token == 'tok-a' else fake_b

    monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', factory)
    task_a = asyncio.create_task(adapter_a.run_async())
    task_b = asyncio.create_task(adapter_b.run_async())
    await asyncio.wait_for(
        asyncio.gather(fake_a.started_event.wait(), fake_b.started_event.wait()),
        timeout=2,
    )

    assert not task_a.done()
    assert not task_b.done()
    assert adapter_a._poll_lock_fd is not None
    assert adapter_b._poll_lock_fd is not None
    lock_names = {
        Path(adapter_a._poll_lock_path()).name,
        Path(adapter_b._poll_lock_path()).name,
    }
    assert len(lock_names) == 2

    await asyncio.gather(adapter_a.kill(), adapter_b.kill())
    await asyncio.wait_for(asyncio.gather(task_a, task_b), timeout=2)
    assert adapter_a._poll_lock_fd is None
    assert adapter_b._poll_lock_fd is None


@pytest.mark.parametrize('use_env', [False, True])
async def test_legacy_bridge_same_account_refuses_start(tmp_path, monkeypatch, use_env):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.delenv('KB_LEGACY_CHANNEL_HEALTH_URL', raising=False)
    async with legacy_health_server({'adapterDetail': {'accountId': 'acct-legacy'}}) as url:
        config = {
            'base_url': 'https://example.invalid',
            'token': 'legacy-token',
            'account_id': 'acct-legacy',
        }
        if use_env:
            monkeypatch.setenv('KB_LEGACY_CHANNEL_HEALTH_URL', url)
        else:
            config['legacy_channel_health_url'] = url
        fake = FakeClient()
        adapter, event_logger = make_adapter(config, fake)
        monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', lambda base_url, token: fake)

        with pytest.raises(OpenClawWeixinLegacyBridgeError):
            await adapter.run_async()

        assert fake.get_updates_calls == 0
        assert adapter._poll_task is None
        assert adapter._poll_lock_fd is None
        assert any('旧 Node 桥' in text and '轮询' in text for _, text in event_logger.entries)


@pytest.mark.parametrize('mode', ['different_account', 'unreachable'])
async def test_legacy_bridge_allows_different_account_or_unreachable(tmp_path, monkeypatch, mode):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path))
    monkeypatch.delenv('KB_LEGACY_CHANNEL_HEALTH_URL', raising=False)

    if mode == 'different_account':
        async with legacy_health_server({'adapterDetail': {'accountId': 'other-account'}}) as url:
            await run_allowed(monkeypatch, url)
    else:
        url = f'http://127.0.0.1:{unused_local_port()}/health'
        await run_allowed(monkeypatch, url)


async def run_allowed(monkeypatch, url: str):
    fake = FakeClient()
    adapter, _ = make_adapter(
        {
            'base_url': 'https://example.invalid',
            'token': 'test-token',
            'account_id': 'acct-legacy',
            'legacy_channel_health_url': url,
        },
        fake,
    )
    fake.adapter = adapter
    monkeypatch.setattr(weixin_module, 'OpenClawWeixinClient', lambda base_url, token: fake)

    await asyncio.wait_for(adapter.run_async(), timeout=2)

    assert fake.get_updates_calls >= 1
    assert adapter._poll_lock_fd is None


async def test_login_result_carries_owner_user_id(monkeypatch):
    client = OpenClawWeixinClient('https://example.invalid', '')

    async def fetch_qrcode(*args, **kwargs):
        return QRCodeResponse(qrcode='qr-1', qrcode_img_content='img')

    async def fetch_qr_image(url):
        return 'data:image/png;base64,AAA'

    async def poll_status(qrcode):
        return QRStatusResponse(
            status='confirmed',
            bot_token='bot-token',
            ilink_bot_id='bot@im.bot',
            baseurl='https://ilinkai.weixin.qq.com',
            ilink_user_id='owner@im.wechat',
        )

    monkeypatch.setattr(client, 'fetch_qrcode', fetch_qrcode)
    monkeypatch.setattr(client, '_fetch_qr_image_base64', fetch_qr_image)
    monkeypatch.setattr(client, 'poll_qrcode_status', poll_status)

    result = await client.login(max_retries=1, poll_timeout_ms=1000)

    assert result.token == 'bot-token'
    assert result.account_id == 'bot@im.bot'
    assert result.user_id == 'owner@im.wechat'


class _FakeResponse:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakeSession:
    def get(self, *args, **kwargs):
        return _FakeResponse()


async def test_qr_status_debug_log_does_not_expose_bot_token(monkeypatch, caplog):
    client = OpenClawWeixinClient('https://example.invalid', '')

    async def fake_get_session():
        return _FakeSession()

    async def fake_response_json(_response):
        return {
            'status': 'confirmed',
            'bot_token': 'super-secret-bot-token',
            'ilink_bot_id': 'bot@im.bot',
            'ilink_user_id': 'owner@im.wechat',
        }

    monkeypatch.setattr(client, '_get_session', fake_get_session)
    monkeypatch.setattr(weixin_client_module, '_response_json', fake_response_json)
    with caplog.at_level(logging.DEBUG, logger='openclaw-weixin-sdk'):
        status = await client.poll_qrcode_status('qr-1')

    assert status.bot_token == 'super-secret-bot-token'
    assert 'super-secret-bot-token' not in caplog.text
    assert 'status=confirmed' in caplog.text


@pytest.mark.parametrize(('allowed', 'expected_downloads'), [(False, 0), (True, 1)])
async def test_media_download_is_gated_before_conversion(monkeypatch, allowed, expected_downloads):
    adapter, logger = make_adapter()

    class _ProductChannels:
        async def precheck_inbound(self, **kwargs):
            assert kwargs == {
                'platform': 'openclaw-weixin',
                'sender_id': 'user-1',
                'chat_type': 'private',
            }
            return {'allowed': allowed}

    logger.ap = SimpleNamespace(product_channels=_ProductChannels())
    calls: list[WeixinMessage] = []

    async def fake_download(msg):
        calls.append(msg)

    monkeypatch.setattr(adapter, '_download_media_items', fake_download)
    message = make_message(
        MessageItem(type=MessageItem.IMAGE, image_item=ImageItem(media=make_media()))
    )
    await adapter._handle_inbound_message(message)

    assert len(calls) == expected_downloads


def test_secret_redaction_handles_json_and_query():
    assert 'abc123' not in _redact_secrets('{"bot_token": "abc123"}')
    assert 'abc123' not in _redact_secrets('token=abc123&x=1')
    assert 'abc123' not in _sanitize_error_text('{"bot_token": "abc123"}')


async def test_file_inbound_is_saved_to_readable_inbox(tmp_path, monkeypatch):
    monkeypatch.setenv('KB_AGENT_IM_INBOX', str(tmp_path))
    file_bytes = b'inbox readable word product'
    fake = FakeClient(downloads=[file_bytes])
    adapter, _ = make_adapter(client=fake)
    item = MessageItem(
        type=MessageItem.FILE,
        file_item=FileItem(media=make_media(), file_name='整改手册.docx', len=str(len(file_bytes))),
    )
    msg = make_message(item)

    await adapter._download_media_items(msg)

    saved = list(tmp_path.iterdir())
    assert len(saved) == 1
    assert saved[0].name.endswith('-整改手册.docx')
    assert saved[0].read_bytes() == file_bytes
