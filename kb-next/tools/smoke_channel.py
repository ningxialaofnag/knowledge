#!/usr/bin/env python3
"""第 15 步渠道冒烟：微信 iLink 扫码登录、白名单门禁、单轮询者与模拟收发。

默认使用临时数据根和合成的 iLink token，不连接真实微信、不打印密钥。真实个人
微信账号的切换验证需要另约窗口（旧 Node 桥正在轮询同一账号时不得双跑）；
新版本只走扫码登录，不读取、不迁移旧桥 token.json。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import aiohttp
import aiohttp.web
import langbot_plugin.api.definition.abstract.platform.event_logger as abstract_event_logger
import langbot_plugin.api.entities.builtin.platform.message as platform_message

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
REAL_LEGACY = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
COPY_FILES = ('models.json', '.models_secret', 'system.json')
SMOKE_TOKEN = 'smoke-ilink-token-not-real'
SMOKE_ACCOUNT = 'smoke-bot@im.bot'
SMOKE_OWNER = 'smoke-owner@im.wechat'
PNG_BYTES = b'\x89PNG\r\n\x1a\n' + b'smoke-png'
FILE_BYTES = b'channel smoke file'


class RecordingLogger(abstract_event_logger.AbstractEventLogger):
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


class RecordingClient:
    def __init__(self):
        self.sent_texts: list[tuple[str, str, str]] = []
        self.sent_files: list[tuple[str, bytes, str, str]] = []

    async def send_text(self, to_user_id, text, context_token=''):
        self.sent_texts.append((to_user_id, text, context_token))

    async def send_file(self, to_user_id, file_bytes, file_name, context_token=''):
        self.sent_files.append((to_user_id, file_bytes, file_name, context_token))


class FakeCredentialSetup:
    """Four-step simulated iLink QR login; tokens stay inside the fake service."""

    def __init__(self):
        self.sessions: dict[str, dict] = {}
        self.tokens: list[str] = []
        self.counter = 0

    async def weixin_start(self, request_context):
        self.counter += 1
        session_id = f'smoke-qr-{self.counter}'
        token = f'{SMOKE_TOKEN}-{self.counter}'
        self.tokens.append(token)
        self.sessions[session_id] = {
            'polls': 0,
            'token': token,
            'expire_at': time.time() + 180,
        }
        return {
            'session_id': session_id,
            'qr_data_url': 'data:image/png;base64,c21va2UtcXItY29kZQ==',
            'expire_at': time.time() + 180,
        }

    async def weixin_status(self, session_id: str, request_context):
        session = self.sessions.get(session_id)
        if session is None:
            raise RuntimeError('Session not found')
        session['polls'] += 1
        if session['polls'] == 1:
            return {
                'status': 'waiting',
                'qr_data_url': 'data:image/png;base64,c21va2UtcXItY29kZQ==',
                'expire_at': session['expire_at'],
            }
        return {
            'status': 'success',
            'token': session['token'],
            'base_url': 'https://ilinkai.weixin.qq.com',
            'account_id': SMOKE_ACCOUNT,
            'user_id': SMOKE_OWNER,
        }

    async def weixin_cancel(self, session_id: str, request_context):
        self.sessions.pop(session_id, None)
        return {}


def _prepare_legacy(root: Path) -> None:
    config = root / 'data' / 'config'
    config.mkdir(parents=True, exist_ok=True)
    for rel in ('sources', 'outputs', 'agent-home'):
        (root / rel).mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        source = REAL_LEGACY / 'data' / 'config' / name
        if not source.is_file():
            raise RuntimeError(f'缺少真实旧配置 {source}')
        shutil.copy2(source, config / name)


def _env(legacy: Path, product: Path, legacy_health_url: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            'LANGBOT_DATA_ROOT': str(product),
            'KB_ROOT': str(legacy),
            'KB_DATA_DIR': str(legacy / 'data'),
            'KB_SOURCES_DIR': str(legacy / 'sources'),
            'KB_OUTPUT_DIR': str(legacy / 'outputs'),
            'KB_AGENT_HOME': str(legacy / 'agent-home'),
            'KB_MATERIALS_DIR': str(product / 'materials'),
            'PLUGIN__ENABLE': 'false',
            'BOX__ENABLED': 'false',
            'API__HOST': '127.0.0.1',
            'API__PORT': '18899',
            'SYSTEM__ENABLE_ACCESS_CONTROL': 'false',
            'KB_LEGACY_CHANNEL_HEALTH_URL': legacy_health_url,
        }
    )
    return env


def _run_script(script: str, args: list[str], env: dict[str, str]) -> dict:
    import subprocess

    completed = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / script), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f'{script} 退出 {completed.returncode}: {completed.stderr[-2000:]}')
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'{script} 输出不是 JSON: {completed.stdout[-1000:]}') from exc


async def _legacy_bridge(account_id: str):
    """A fake old Node bridge health endpoint (loopback only)."""

    async def health(_request):
        return aiohttp.web.json_response(
            {
                'ok': True,
                'service': 'kb-channel',
                'pid': 424242,
                'adapter': 'wechat',
                'channel': 'wechat',
                'base': 'http://127.0.0.1:8765',
                'adapterDetail': {
                    'loggedIn': True,
                    'accountId': account_id,
                    'sessionOk': True,
                },
            }
        )

    app = aiohttp.web.Application()
    app.router.add_get('/health', health)
    runner = aiohttp.web.AppRunner(app)
    await runner.setup()
    site = aiohttp.web.TCPSite(runner, '127.0.0.1', 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # noqa: SLF001 - test-only ephemeral port
    return runner, f'http://127.0.0.1:{port}/health'


async def _adapter_checks() -> dict[str, bool]:
    from langbot.libs.openclaw_weixin_api.types import (
        CDNMedia,
        FileItem,
        ImageItem,
        MessageItem,
        TextItem,
        WeixinMessage,
    )
    from langbot.pkg.platform.sources.openclaw_weixin import (
        OpenClawWeixinAdapter,
        OpenClawWeixinMessageConverter,
    )

    message = WeixinMessage(
        item_list=[
            MessageItem(type=MessageItem.TEXT, text_item=TextItem(text='你好')),
            MessageItem(
                type=MessageItem.IMAGE,
                image_item=ImageItem(
                    media=CDNMedia(encrypt_query_param='q', aes_key='k'),
                    _downloaded_bytes=PNG_BYTES,
                ),
            ),
            MessageItem(
                type=MessageItem.FILE,
                file_item=FileItem(
                    file_name='smoke.txt',
                    len=str(len(FILE_BYTES)),
                    media=CDNMedia(encrypt_query_param='q', aes_key='k'),
                    _downloaded_bytes=FILE_BYTES,
                ),
            ),
        ]
    )
    chain = await OpenClawWeixinMessageConverter.target2yiri(message)
    plain = next((part for part in chain if isinstance(part, platform_message.Plain)), None)
    image = next((part for part in chain if isinstance(part, platform_message.Image)), None)
    file_part = next((part for part in chain if isinstance(part, platform_message.File)), None)
    inbound = {
        'text': bool(plain and plain.text == '你好'),
        'image': bool(image and str(image.base64).startswith('data:image/png;base64,')),
        'file': bool(
            file_part and file_part.name == 'smoke.txt' and file_part.size == len(FILE_BYTES)
        ),
    }

    adapter = OpenClawWeixinAdapter(
        {'base_url': 'https://example.invalid', 'token': 'smoke', 'account_id': 'smoke'},
        RecordingLogger(),
    )
    client = RecordingClient()
    adapter.client = client
    encoded = base64.b64encode(FILE_BYTES).decode('ascii')
    await adapter.send_message(
        'friend',
        SMOKE_OWNER,
        platform_message.MessageChain(
            [
                platform_message.Plain(text='附件'),
                platform_message.File(
                    name='smoke.txt',
                    size=len(FILE_BYTES),
                    base64=f'data:text/plain;base64,{encoded}',
                ),
            ]
        ),
    )
    outbound = {
        'text': bool(client.sent_texts and client.sent_texts[0][1] == '附件'),
        'file': bool(
            client.sent_files
            and client.sent_files[0][1] == FILE_BYTES
            and client.sent_files[0][2] == 'smoke.txt'
        ),
    }
    return {**{f'inbound_{key}': value for key, value in inbound.items()},
            **{f'outbound_{key}': value for key, value in outbound.items()}}


async def run(base: Path) -> dict:
    legacy = base / 'legacy'
    product = base / 'product'
    product.mkdir(parents=True, exist_ok=True)
    _prepare_legacy(legacy)
    fake_runner, legacy_health_url = await _legacy_bridge(SMOKE_ACCOUNT)
    env = _env(legacy, product, legacy_health_url)
    os.environ.update(env)
    result: dict = {'live': False, 'adapter': 'wechat', 'checks': {}}
    checks = result['checks']
    ap = None
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        credential = FakeCredentialSetup()
        ap.credential_setup_service = credential
        client = ap.http_ctrl.quart_app.test_client()
        service = ap.product_channels
        context = await service._context()

        removed_legacy = await client.post(
            '/api/product/settings/channels/wechat/import-legacy',
            json={'legacy_root': str(legacy)},
        )
        checks['legacy_import_route_removed'] = removed_legacy.status_code == 404

        qr_start = await client.post('/api/product/settings/channels/wechat/qr')
        qr_start_body = await qr_start.get_json()
        qr_session = str(qr_start_body.get('session_id') or '')
        checks['qr_started'] = bool(
            qr_start.status_code == 201
            and qr_session
            and str(qr_start_body.get('qr_data_url') or '').startswith('data:image/')
        )
        qr_wait = await client.get(f'/api/product/settings/channels/wechat/qr/{qr_session}')
        qr_wait_body = await qr_wait.get_json()
        checks['qr_waiting'] = bool(
            qr_wait.status_code == 200 and qr_wait_body.get('status') == 'waiting'
        )
        qr_success = await client.get(f'/api/product/settings/channels/wechat/qr/{qr_session}')
        qr_success_body = await qr_success.get_json()
        qr_channel = qr_success_body.get('channel') or {}
        qr_uuid = str(qr_channel.get('uuid') or '')
        checks['qr_saved_disabled_while_legacy_runs'] = bool(
            qr_success.status_code == 200
            and qr_success_body.get('status') == 'saved_disabled'
            and qr_success_body.get('enabled') is False
            and qr_channel.get('enabled') is False
        )
        checks['qr_bot_created'] = bool(qr_uuid and qr_success_body.get('bot_created'))
        checks['qr_token_not_echoed'] = SMOKE_TOKEN not in json.dumps(
            [qr_start_body, qr_wait_body, qr_success_body], ensure_ascii=False
        )

        listed = await client.get('/api/product/settings/channels')
        listed_body = await listed.get_json()
        channels = listed_body.get('channels') or []
        channel = next((item for item in channels if item.get('uuid') == qr_uuid), {})
        checks['channel_listed'] = bool(
            listed.status_code == 200
            and channel.get('uuid') == qr_uuid
            and channel.get('token_set') is True
            and channel.get('enabled') is False
        )
        checks['qr_owner_allowlist_seeded'] = SMOKE_OWNER in (channel.get('allowlist') or [])
        checks['channel_token_not_echoed'] = SMOKE_TOKEN not in json.dumps(listed_body, ensure_ascii=False)
        checks['channel_binding_to_route'] = bool(
            channel.get('event_bindings')
            and channel['event_bindings'][0].get('target_type') == 'workflow'
        )

        route_uuid = await ap.product_web_chat.ensure_route_workflow()
        route = await ap.workflow_service.get_workflow(await service._context(), route_uuid)
        graph = (route or {}).get('graph') or {}
        node_ids = {node.get('id') for node in graph.get('nodes') or []}
        gate_node = next((node for node in graph.get('nodes') or [] if node.get('id') == 'gate'), {})
        checks['route_has_gate'] = bool(
            'gate' in node_ids and 'ensure' in node_ids and 'reply_denied' in node_ids
        )
        checks['route_gate_uses_product_gate'] = bool(
            (gate_node.get('config') or {}).get('operation') == 'product.inbound.gate'
        )
        checks['route_marker_v3'] = 'route=v3' in str((route or {}).get('description') or '')
        checks['route_binding_matches'] = bool(
            channel.get('event_bindings')
            and channel['event_bindings'][0].get('target_uuid') == route_uuid
        )

        # v2 路由自动升级到 v3（消费已有内置图，不重建外部入口）。
        await ap.workflow_service.update_workflow(
            await service._context(),
            route_uuid,
            {'description': str((route or {}).get('description') or '').replace('route=v3', 'route=v2')},
        )
        ap.product_web_chat.route_workflow_uuid = None
        upgraded_uuid = await ap.product_web_chat.ensure_route_workflow()
        upgraded = await ap.workflow_service.get_workflow(await service._context(), upgraded_uuid)
        upgraded_nodes = {node.get('id') for node in ((upgraded or {}).get('graph') or {}).get('nodes') or []}
        checks['route_v2_upgraded'] = bool(
            upgraded_uuid == route_uuid
            and 'gate' in upgraded_nodes
            and 'route=v3' in str((upgraded or {}).get('description') or '')
        )

        allowed = await service.inbound_gate(
            platform='OpenClawWeixinAdapter',
            sender_id=SMOKE_OWNER,
            chat_type='private',
            chat_id=SMOKE_OWNER,
        )
        denied = await service.inbound_gate(
            platform='OpenClawWeixinAdapter',
            sender_id='stranger@im.wechat',
            chat_type='private',
        )
        group = await service.inbound_gate(
            platform='OpenClawWeixinAdapter',
            sender_id=SMOKE_OWNER,
            chat_type='group',
        )
        checks['allowlist_allows_owner'] = bool(allowed.get('allowed') and allowed.get('code') == 'allowed')
        checks['allowlist_denies_stranger'] = bool(
            denied.get('allowed') is False and denied.get('code') == 'not_in_allowlist'
        )
        checks['group_denied_by_default'] = bool(
            group.get('allowed') is False and group.get('code') == 'group_disabled'
        )

        # 经完整路由 Workflow 的未授权路径：必须在 ensure/model 之前停下，只回提示。
        from langbot.pkg.workflow.entities import MessageContext
        from langbot.pkg.workflow.runtime import WorkflowRuntime

        execution = await ap.product_web_chat._execution_context()
        runtime = WorkflowRuntime(execution)
        model_calls: list[str] = []
        original_run = ap.agent_run_orchestrator.run

        async def _forbidden_model(*args, **kwargs):
            model_calls.append('agent_run')
            raise AssertionError('未授权消息不应进入 Agent/模型')

        ap.agent_run_orchestrator.run = _forbidden_model
        conversations_before = len(
            await ap.product_conversations.list(execution.workspace_uuid)
        )
        try:
            await ap.workflow_service.execute_workflow(
                execution,
                route_uuid,
                trigger_type='message',
                trigger_data={'message_chain': [{'type': 'Plain', 'text': '你好'}]},
                message_context=MessageContext(
                    message_id='smoke-deny',
                    message_content='你好',
                    sender_id='stranger@im.wechat',
                    platform='OpenClawWeixinAdapter',
                    conversation_id='stranger@im.wechat',
                    is_group=False,
                ),
                session_id='person_stranger',
                user_id='stranger@im.wechat',
                runtime=runtime,
            )
        finally:
            ap.agent_run_orchestrator.run = original_run
        replies = [str(chain) for chain in runtime.replies]
        conversations_after = len(
            await ap.product_conversations.list(execution.workspace_uuid)
        )
        checks['workflow_denied_reply'] = any('未授权' in item for item in replies)
        checks['workflow_denied_before_model'] = not model_calls
        checks['workflow_denied_no_conversation'] = conversations_before == conversations_after

        legacy_status = await service.legacy_bridge_status()
        checks['legacy_bridge_detected'] = bool(
            legacy_status.get('reachable')
            and legacy_status.get('account_id') == SMOKE_ACCOUNT
        )
        enable_response = await client.put(
            f'/api/product/settings/channels/{qr_uuid}',
            json={'enabled': True},
        )
        enable_body = await enable_response.get_json()
        checks['enable_blocked_by_legacy_bridge'] = bool(
            enable_response.status_code == 409 and enable_body.get('error') == 'poller_conflict'
        )
        still = await ap.bot_service.get_bot(context, qr_uuid, include_secret=True)
        checks['bot_still_disabled'] = bool(still and still.get('enable') is False)

        # 用户确认不再使用旧智能体：停掉旧桥后重新扫码，新版本直接启用。
        await fake_runner.cleanup()
        fake_runner = None
        await asyncio.sleep(0.2)
        qr2_start = await client.post('/api/product/settings/channels/wechat/qr')
        qr2_start_body = await qr2_start.get_json()
        qr2_session = str(qr2_start_body.get('session_id') or '')
        await client.get(f'/api/product/settings/channels/wechat/qr/{qr2_session}')
        qr2_success = await client.get(f'/api/product/settings/channels/wechat/qr/{qr2_session}')
        qr2_body = await qr2_success.get_json()
        qr2_channel = qr2_body.get('channel') or {}
        checks['qr_happy_path_enabled'] = bool(
            qr2_success.status_code == 200
            and qr2_body.get('status') == 'success'
            and qr2_body.get('enabled') is True
            and str(qr2_channel.get('uuid') or '') == qr_uuid
            and SMOKE_TOKEN not in json.dumps(qr2_start_body, ensure_ascii=False)
            and SMOKE_TOKEN not in json.dumps(qr2_body, ensure_ascii=False)
        )
        after_second = await client.get('/api/product/settings/channels')
        after_second_body = await after_second.get_json()
        wechat_bots = [
            item for item in (after_second_body.get('channels') or []) if item.get('platform') == 'wechat'
        ]
        checks['qr_single_wechat_bot'] = len(wechat_bots) == 1

        adapter_checks = await _adapter_checks()
        checks.update(adapter_checks)

        result['channel_uuid'] = qr_uuid
        result['route_uuid'] = route_uuid
        result['support_matrix'] = [
            {
                'platform': item.get('id'),
                'adapter': item.get('adapter'),
                'available': item.get('available'),
                'configured': item.get('configured'),
                'verified': item.get('verified'),
                'note': item.get('note'),
            }
            for item in (listed_body.get('platforms') or [])
        ]
        result['pass'] = all(checks.values())
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass
        if fake_runner is not None:
            await fake_runner.cleanup()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--adapter', default='wechat', choices=['wechat'])
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out', default='')
    args = parser.parse_args()
    original_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr
    try:
        with tempfile.TemporaryDirectory(prefix='kb-next-step15-') as tmp:
            result = asyncio.run(run(Path(tmp)))
            result['adapter'] = args.adapter
    finally:
        sys.stdout = original_stdout
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('OK' if result['pass'] else 'FAIL')
        for name, value in result['checks'].items():
            if not value:
                print(f'  FAIL: {name}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
