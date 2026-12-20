#!/usr/bin/env python3
"""第 6 步 G2 独立验收（真实 boot + 真实 DeepSeek + 真实 kb_search + 账本）。

由验收专员独立编写，不修改任何被测源码。写入只进：
- 独立临时根（默认 ``/tmp/kb-next-step6-e2e-*``，内含 ``data/config.yaml``、SQLite 等）；
- ``docs/evidence/step-6/verify_g2_e2e.json``（本脚本结果）。

被测对象：当前 HEAD 的 kb-next 源码（真实 ``langbot.pkg.core.boot.make_app``）。
流程：Plugin Runtime 禁用（``PLUGIN__ENABLE=false``）下启动真实 LangBot 核心，
在临时库里创建 DeepSeek provider/模型（旧 ``models.json`` 密钥仅在进程内解密，
不打印、不落盘、不进 JSON），用内置 ``builtin:knowledgehub/LocalAgent/default``
Runner 走真实 ``AgentRunOrchestrator`` 完成一次「模型调用 + kb_search 工具调用」对话，
并复核 G2-1/2/3/4/5/6 的可观测事实。

注意：当前 HEAD 的 pyproject 缺 ``markdown`` / ``litellm`` 等依赖，真实 boot 会失败。
本脚本提供 ``--deps-shim DIR``：把缺失依赖装到临时目录后仅经 PYTHONPATH 提供，
用于验证「补上依赖之后」的代码行为；不修改 .venv、pyproject、uv.lock。

用法：
    PYTHONPATH=<可选临时依赖目录> .venv/bin/python docs/evidence/step-6/verify_g2_e2e.py \
        --deps-shim /tmp/g2-minshim
输出：
    docs/evidence/step-6/verify_g2_e2e.json
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT_JSON = Path(__file__).resolve().parent / 'verify_g2_e2e.json'
LEGACY_MODELS = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/models.json')
LEGACY_SECRET = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/.models_secret')
TEST_KB_ROOT = Path('/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-4-kb-root')
OLD_MODELS = Path('/vol2/@appdata/trim.knowledgehub/rag-stack/models')
ONNX_MODEL = OLD_MODELS / 'onnx/bge-small-zh-v1.5.onnx'
EMBED_MODEL_DIR = OLD_MODELS / 'models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master'

STATS: dict = {
    'ppid': os.getpid(),
    'socket_connects': [],
    'forbidden_socket_attempts': [],
    'runner_api_proxy_inits': 0,
    'websocket_connects': 0,
    'ws_controller_inits': 0,
    'connector_run_runner_calls': 0,
    'connector_list_runners_calls': 0,
    'connector_wait_runner_plugin_calls': 0,
    'invoker_calls': [],
    'native_runner_invocations': [],
    'model_calls': [],
    'tool_calls': [],
    'mcp_invoke_calls': 0,
    'mcp_get_tools_calls': 0,
}

SECRET_VALUE: list[str] = ['']


def sanitize(text: object) -> str:
    value = str(text)
    secret = SECRET_VALUE[0]
    if secret:
        value = value.replace(secret, '***')
    return value


def install_guards() -> None:
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def make_guard(kind: str, original):
        def guard(self, address, *args, **kwargs):
            host = address[0] if isinstance(address, tuple) and address else None
            port = address[1] if isinstance(address, tuple) and len(address) > 1 else None
            record = {'kind': kind, 'host': host, 'port': port}
            STATS['socket_connects'].append(record)
            if host in ('127.0.0.1', 'localhost', '::1', '0.0.0.0') and port in (8765, 8766):
                STATS['forbidden_socket_attempts'].append(record)
                raise AssertionError(f'local self-call blocked: {kind} {address!r}')
            return original(self, address, *args, **kwargs)

        return guard

    socket.socket.connect = make_guard('connect', real_connect)
    socket.socket.connect_ex = make_guard('connect_ex', real_connect_ex)

    try:
        from langbot_plugin.api.proxies.runner import RunnerAPIProxy

        original_init = RunnerAPIProxy.__init__

        def counted_init(self, *args, **kwargs):
            STATS['runner_api_proxy_inits'] += 1
            return original_init(self, *args, **kwargs)

        RunnerAPIProxy.__init__ = counted_init
    except Exception as exc:  # noqa: BLE001
        STATS['runner_api_proxy_patch_error'] = f'{type(exc).__name__}: {exc}'

    try:
        import websockets

        original_ws_connect = websockets.connect

        def counted_ws_connect(*args, **kwargs):
            STATS['websocket_connects'] += 1
            return original_ws_connect(*args, **kwargs)

        websockets.connect = counted_ws_connect
    except Exception as exc:  # noqa: BLE001
        STATS['websocket_patch_error'] = f'{type(exc).__name__}: {exc}'

    try:
        from langbot_plugin.runtime.io.controllers.ws.client import WebSocketClientController

        original_ws_init = WebSocketClientController.__init__

        def counted_ws_init(self, *args, **kwargs):
            STATS['ws_controller_inits'] += 1
            return original_ws_init(self, *args, **kwargs)

        WebSocketClientController.__init__ = counted_ws_init
    except Exception as exc:  # noqa: BLE001
        STATS['ws_controller_patch_error'] = f'{type(exc).__name__}: {exc}'

    try:
        from langbot.pkg.plugin.connector import PluginRuntimeConnector

        original_run_runner = PluginRuntimeConnector.run_runner

        async def counted_run_runner(self, *args, **kwargs):
            STATS['connector_run_runner_calls'] += 1
            async for item in original_run_runner(self, *args, **kwargs):
                yield item

        PluginRuntimeConnector.run_runner = counted_run_runner

        original_list = PluginRuntimeConnector.list_runners

        async def counted_list(self, *args, **kwargs):
            STATS['connector_list_runners_calls'] += 1
            return await original_list(self, *args, **kwargs)

        PluginRuntimeConnector.list_runners = counted_list

        original_wait = PluginRuntimeConnector.wait_for_runner_plugin

        async def counted_wait(self, *args, **kwargs):
            STATS['connector_wait_runner_plugin_calls'] += 1
            return await original_wait(self, *args, **kwargs)

        PluginRuntimeConnector.wait_for_runner_plugin = counted_wait
    except Exception as exc:  # noqa: BLE001
        STATS['connector_patch_error'] = f'{type(exc).__name__}: {exc}'

    try:
        from langbot.pkg.agent.runner.invoker import RunnerInvoker

        original_invoke = RunnerInvoker.invoke

        async def counted_invoke(self, descriptor, context, *args, **kwargs):
            entry = {
                'descriptor_id': getattr(descriptor, 'id', None),
                'source': getattr(descriptor, 'source', None),
                'invoker_object_id': id(self),
                'pid': os.getpid(),
                'thread': threading.current_thread().name,
                'stack': [frame.function for frame in inspect.stack()[:10]],
            }
            STATS['invoker_calls'].append(entry)
            async for item in original_invoke(self, descriptor, context, *args, **kwargs):
                yield item

        RunnerInvoker.invoke = counted_invoke
    except Exception as exc:  # noqa: BLE001
        STATS['invoker_patch_error'] = f'{type(exc).__name__}: {exc}'

    try:
        from langbot.pkg.agent.native.runner import NativeAgentRunner

        original_runner_invoke = NativeAgentRunner.invoke

        async def counted_runner_invoke(self, context):
            STATS['native_runner_invocations'].append(
                {
                    'runner_object_id': id(self),
                    'pid': os.getpid(),
                    'thread': threading.current_thread().name,
                    'stack': [frame.function for frame in inspect.stack()[:8]],
                }
            )
            async for item in original_runner_invoke(self, context):
                yield item

        NativeAgentRunner.invoke = counted_runner_invoke
    except Exception as exc:  # noqa: BLE001
        STATS['native_runner_patch_error'] = f'{type(exc).__name__}: {exc}'


async def setup_temp_root(root: Path, keep_kb_root: bool) -> dict:
    for rel in ('data', 'data/labels', 'data/metadata', 'data/logs', 'data/config', 'temp', 'outputs', 'agent-home'):
        (root / rel).mkdir(parents=True, exist_ok=True)
    import importlib.resources as resources

    template = resources.files('langbot.templates').joinpath('config.yaml').read_text(encoding='utf-8')
    (root / 'data' / 'config.yaml').write_text(template, encoding='utf-8')

    kb_root = TEST_KB_ROOT if TEST_KB_ROOT.is_dir() else root / 'kb-root'
    if kb_root == root / 'kb-root':
        for rel in ('data', 'sources/workdocs'):
            (kb_root / rel).mkdir(parents=True, exist_ok=True)
    env = {
        'LANGBOT_DATA_ROOT': str(root / 'data'),
        'KB_PROFILE': 'dev',
        'KB_ROOT': str(kb_root),
        'KB_DATA_DIR': str(kb_root / 'data'),
        'KB_SOURCES_DIR': str(kb_root / 'sources'),
        'KB_OUTPUT_DIR': str(root / 'outputs'),
        'KB_AGENT_HOME': str(root / 'agent-home'),
        'PLUGIN__ENABLE': 'false',
        'BOX__ENABLED': 'false',
        'API__HOST': '127.0.0.1',
        'API__PORT': '18899',
        'SYSTEM__ENABLE_ACCESS_CONTROL': 'false',
    }
    if ONNX_MODEL.exists():
        env['KB_ONNX_MODEL'] = str(ONNX_MODEL)
    if EMBED_MODEL_DIR.exists():
        env['KB_MODEL_PATH'] = str(EMBED_MODEL_DIR)
    for key in list(os.environ):
        if key.startswith(('KB_', 'RAG_')) and key not in env:
            os.environ.pop(key, None)
    os.environ.update(env)
    os.chdir(root)
    return {
        'root': str(root),
        'kb_root': str(kb_root),
        'kb_root_readonly_reused': kb_root == TEST_KB_ROOT,
        'onnx_model': env.get('KB_ONNX_MODEL'),
        'embed_model_dir': env.get('KB_MODEL_PATH'),
        'env': {k: v for k, v in env.items() if 'KEY' not in k and 'SECRET' not in k},
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--deps-shim', default=None, help='extra PYTHONPATH dir holding temp-installed missing deps')
    parser.add_argument('--root', default=None, help='temp root (default: fresh mkdtemp)')
    parser.add_argument('--out', default=str(OUT_JSON))
    parser.add_argument('--box-enabled', action='store_true', help='enable Box for this run (default: off)')
    args = parser.parse_args()
    if args.deps_shim:
        sys.path.insert(0, args.deps_shim)
    if str(REPO / 'src') not in sys.path:
        sys.path.insert(0, str(REPO / 'src'))

    out_path = Path(args.out).resolve()
    root = Path(args.root) if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step6-e2e-', dir='/tmp'))
    if not args.root and root.exists():
        shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True, exist_ok=True)

    result: dict = {
        'meta': {
            'time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'pid': os.getpid(),
            'repo': str(REPO),
            'deps_shim': args.deps_shim,
            'python': sys.version.split()[0],
        },
        'pass': False,
    }
    if not args.deps_shim and not importlib_util_find('markdown'):
        result['note_before_boot'] = 'markdown missing from baseline venv (plain boot expected to fail)'

    try:
        result['root'] = await setup_temp_root(root, keep_kb_root=True)
        if args.box_enabled:
            os.environ['BOX__ENABLED'] = 'true'
        result['box_enabled'] = bool(args.box_enabled)
        install_guards()

        from langbot.pkg.core import boot

        loop = asyncio.get_running_loop()
        started = time.time()
        try:
            ap = await boot.make_app(loop)
        except BaseException as exc:  # noqa: BLE001
            result['boot_ok'] = False
            result['boot_error'] = sanitize(f'{type(exc).__name__}: {exc}')
            result['boot_elapsed_s'] = round(time.time() - started, 2)
            raise
        result['boot_ok'] = True
        result['boot_elapsed_s'] = round(time.time() - started, 2)

        from langbot.pkg.agent.runner.id import BUILTIN_LOCAL_AGENT_RUNNER_ID
        from langbot.pkg.agent.runner.host_models import (
            AgentBinding,
            AgentEventEnvelope,
            BindingScope,
            DeliveryPolicy,
            ResourcePolicy,
            StatePolicy,
        )
        from langbot.pkg.api.context import ExecutionContext
        from langbot.pkg.agent.runner import host_services
        from langbot.pkg.agent.runner.session_registry import get_session_registry
        from langbot.pkg.utils import constants
        from langbot_plugin.api.entities.builtin.provider import session as provider_session
        from langbot_plugin.api.entities.builtin.runner.delivery import DeliveryContext
        from langbot_plugin.api.entities.builtin.runner.event import ActorContext
        from langbot_plugin.api.entities.builtin.runner.input import AgentInput
        from native_probe.deepseek_model import load_legacy_deepseek

        result['plugin_runtime'] = {
            'is_enable_plugin': getattr(ap.plugin_connector, 'is_enable_plugin', None),
            'connector_type': type(ap.plugin_connector).__name__,
        }
        result['runner_registry'] = {
            'has_builtin': (await ap.runner_registry.get(ExecutionContext(
                instance_uuid=constants.instance_id,
                workspace_uuid=(await ap.workspace_service.get_local_execution_binding()).workspace_uuid,
                placement_generation=1,
            ), BUILTIN_LOCAL_AGENT_RUNNER_ID)).source,
        }

        workspace_binding = await ap.workspace_service.get_local_execution_binding()
        workspace_uuid = workspace_binding.workspace_uuid
        ctx = ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=workspace_uuid,
            placement_generation=workspace_binding.placement_generation,
        )
        result['workspace_uuid'] = workspace_uuid

        if not (LEGACY_MODELS.exists() and LEGACY_SECRET.exists()):
            raise RuntimeError('legacy DeepSeek config not available for real model smoke')
        base_url, model_name, api_key = load_legacy_deepseek(str(LEGACY_MODELS), str(LEGACY_SECRET))
        SECRET_VALUE[0] = api_key
        result['model'] = {'name': model_name, 'base_url': base_url, 'key_loaded': bool(api_key)}

        provider_uuid = await ap.provider_service.create_provider(
            ctx,
            {
                'name': 'knowledgehub-deepseek-g2',
                'requester': 'deepseek-chat-completions',
                'base_url': base_url,
                'api_keys': [api_key],
            },
        )
        model_uuid = await ap.llm_model_service.create_llm_model(
            ctx,
            {
                'name': model_name,
                'provider_uuid': provider_uuid,
                'abilities': ['func_call', 'reasoning'],
                'extra_args': {},
            },
            auto_set_to_default_pipeline=False,
        )
        result['model'].update({'provider_uuid': provider_uuid, 'model_uuid': model_uuid})

        # Record pid/thread for the real provider call (proves model call is in this process).
        runtime_model = await ap.model_mgr.get_model_by_uuid(ctx, model_uuid)
        runtime_provider = runtime_model.provider
        original_provider_invoke = runtime_provider.invoke_llm

        async def counted_provider_invoke(*p_args, **p_kwargs):
            entry = {
                'pid': os.getpid(),
                'thread': threading.current_thread().name,
                'stack': [frame.function for frame in inspect.stack()[:10]],
                'model_name': getattr(getattr(runtime_model, 'model_entity', None), 'name', None),
            }
            STATS['model_calls'].append(entry)
            return await original_provider_invoke(*p_args, **p_kwargs)

        runtime_provider.invoke_llm = counted_provider_invoke

        # Record native tool execution in the same process.
        original_execute = ap.tool_mgr.execute_func_call

        async def counted_execute_func_call(*e_args, **e_kwargs):
            name = e_kwargs.get('name') or (e_args[0] if e_args else None)
            parameters = e_kwargs.get('parameters')
            entry = {
                'name': name,
                'parameters': json.loads(json.dumps(parameters, ensure_ascii=False, default=str)) if parameters else {},
                'pid': os.getpid(),
                'thread': threading.current_thread().name,
                'stack': [frame.function for frame in inspect.stack()[:14]],
            }
            try:
                value = await original_execute(*e_args, **e_kwargs)
            except BaseException as exc:
                entry['error'] = sanitize(f'{type(exc).__name__}: {exc}')
                STATS['tool_calls'].append(entry)
                raise
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
            entry['result_preview'] = sanitize(text[:400])
            entry['result_is_error'] = bool(isinstance(text, str) and text.startswith('ERROR:'))
            STATS['tool_calls'].append(entry)
            return value

        ap.tool_mgr.execute_func_call = counted_execute_func_call

        # MCP invocation counters (no MCP servers are configured in this temp root).
        try:
            mcp_loader = ap.tool_mgr.mcp_tool_loader
            original_mcp_invoke = mcp_loader.invoke_tool

            async def counted_mcp_invoke(*m_args, **m_kwargs):
                STATS['mcp_invoke_calls'] += 1
                return await original_mcp_invoke(*m_args, **m_kwargs)

            mcp_loader.invoke_tool = counted_mcp_invoke
            original_mcp_get_tools = mcp_loader.get_tools

            async def counted_mcp_get_tools(*m_args, **m_kwargs):
                STATS['mcp_get_tools_calls'] += 1
                return await original_mcp_get_tools(*m_args, **m_kwargs)

            mcp_loader.get_tools = counted_mcp_get_tools
        except Exception as exc:  # noqa: BLE001
            STATS['mcp_patch_error'] = f'{type(exc).__name__}: {exc}'

        conversation_id = 'g2-conv-e2e'
        event = AgentEventEnvelope(
            event_id='g2-evt-e2e',
            event_type='message.received',
            source='api',
            workspace_id=workspace_uuid,
            conversation_id=conversation_id,
            actor=ActorContext(actor_type='user', actor_id='user-1', actor_name='Tester'),
            input=AgentInput(
                text='请先调用 kb_search 工具检索“网络安全等级保护”，再根据检索到的资料用一两句话回答。',
                contents=[],
                attachments=[],
            ),
            delivery=DeliveryContext(surface='api', automatic_reply=False, supports_streaming=False),
        )
        runner_config = {
            'model': {'primary': model_uuid, 'fallbacks': [], 'reasoning': {}},
            'knowledge-bases': [],
            'box-enabled': bool(args.box_enabled),
            'max-tool-iterations': 5,
            'timeout': 120,
            'tool-execution-mode': 'serial',
            'remove-think': True,
        }
        binding = AgentBinding(
            binding_id='agent_g2test_builtin',
            scope=BindingScope(scope_type='agent', scope_id='g2-agent'),
            event_types=['message.received'],
            runner_id=BUILTIN_LOCAL_AGENT_RUNNER_ID,
            runner_config=runner_config,
            resource_policy=ResourcePolicy(allowed_tool_names=['kb_search'], allow_all_tools=False),
            state_policy=StatePolicy(),
            delivery_policy=DeliveryPolicy(
                enable_streaming=False, enable_reply=False, enable_interactions=False
            ),
            agent_id=None,
            processor_type='agent',
            processor_id=None,
        )

        run_started = time.time()
        items = []
        run_error = None
        try:
            async for item in ap.agent_run_orchestrator.run(
                event, binding, adapter_context={'_execution_context': ctx}
            ):
                items.append(item)
        except BaseException as exc:  # noqa: BLE001
            run_error = sanitize(f'{type(exc).__name__}: {exc}')
            traceback.print_exc()
        result['run'] = {
            'elapsed_s': round(time.time() - run_started, 2),
            'items': len(items),
            'error': run_error,
            'item_types': [type(item).__name__ for item in items],
        }
        texts = []
        for item in items:
            content = getattr(item, 'content', None)
            if isinstance(content, str) and content:
                texts.append(content)
        result['run']['assistant_text'] = sanitize('\n'.join(texts))[:1200]

        # ----- ledger inspection -----
        import sqlalchemy

        async with ap.persistence_mgr.get_db_engine().connect() as conn:
            runs = (await conn.execute(sqlalchemy.text(
                'select run_id, runner_id, status, status_reason, workspace_id, conversation_id '
                'from agent_run order by id'
            ))).all()
            events = (await conn.execute(sqlalchemy.text(
                'select run_id, sequence, type, source from agent_run_event order by sequence'
            ))).all()
            transcripts = (await conn.execute(sqlalchemy.text(
                'select transcript_id, event_id, role, conversation_id, run_id, content from transcript order by id'
            ))).all()
        result['ledger'] = {
            'agent_run': [dict(row._mapping) for row in runs],
            'agent_run_event': [dict(row._mapping) for row in events],
            'transcript': [
                {
                    'transcript_id': row.transcript_id,
                    'event_id': row.event_id,
                    'role': row.role,
                    'conversation_id': row.conversation_id,
                    'run_id': row.run_id,
                    'content': (row.content or '')[:120],
                }
                for row in transcripts
            ],
        }

        # ----- assertions / checks -----
        checks: dict[str, bool] = {}
        checks['boot_ok'] = bool(result['boot_ok'])
        checks['plugin_runtime_disabled'] = result['plugin_runtime']['is_enable_plugin'] is False
        checks['model_call_ok'] = len(STATS['model_calls']) >= 1
        checks['kb_search_called'] = any(call['name'] == 'kb_search' for call in STATS['tool_calls'])
        kb_calls = [call for call in STATS['tool_calls'] if call['name'] == 'kb_search']
        checks['kb_search_returned_hits'] = any('来源：' in (call.get('result_preview') or '') for call in kb_calls)
        checks['no_local_8765_8766'] = not STATS['forbidden_socket_attempts']
        checks['no_runner_api_proxy'] = STATS['runner_api_proxy_inits'] == 0
        checks['no_websocket_connections'] = (
            STATS['websocket_connects'] == 0 and STATS['ws_controller_inits'] == 0
        )
        checks['no_run_runner_rpc'] = STATS['connector_run_runner_calls'] == 0
        checks['no_mcp_tool_calls'] = STATS['mcp_invoke_calls'] == 0
        checks['same_process_tool'] = all(call['pid'] == os.getpid() for call in STATS['tool_calls'])
        checks['same_process_model'] = all(call['pid'] == os.getpid() for call in STATS['model_calls'])
        checks['builtin_invoker_path'] = any(
            call['source'] == 'builtin' and call['descriptor_id'] == BUILTIN_LOCAL_AGENT_RUNNER_ID
            for call in STATS['invoker_calls']
        )
        checks['native_runner_invoked'] = len(STATS['native_runner_invocations']) >= 1
        checks['no_run_error'] = run_error is None
        checks['ledger_agent_run_written'] = len(runs) == 1 and runs[0].status == 'completed'
        checks['ledger_events_written'] = len(events) >= 3
        checks['ledger_transcript_written'] = len(transcripts) == 2 and {
            row.role for row in transcripts
        } == {'user', 'assistant'}
        result['checks'] = checks
        result['stats'] = STATS

        # Same-process evidence summary.
        result['same_process'] = {
            'driver_pid': os.getpid(),
            'model_call_pids': sorted({call['pid'] for call in STATS['model_calls']}),
            'tool_call_pids': sorted({call['pid'] for call in STATS['tool_calls']}),
            'tool_threads': [call['thread'] for call in STATS['tool_calls']],
            'tool_stack_has_host_api': any(
                'call_tool' in call.get('stack', []) or 'execute_func_call' in call.get('stack', [])
                for call in STATS['tool_calls']
            ),
            'model_stack_has_host_api': any(
                'invoke_llm' in call.get('stack', []) for call in STATS['model_calls']
            ),
            'invoker_object_ids': [call['invoker_object_id'] for call in STATS['invoker_calls']],
            'native_runner_object_ids': [
                call['runner_object_id'] for call in STATS['native_runner_invocations']
            ],
        }

        await ap.shutdown()
        result['pass'] = all(checks.values())

    except BaseException as exc:  # noqa: BLE001
        result['fatal'] = sanitize(f'{type(exc).__name__}: {exc}')
        traceback.print_exc()
    finally:
        try:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                json.dumps(result, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8'
            )
        except Exception as exc:  # noqa: BLE001
            print('failed to write result json:', exc, file=sys.stderr)
        print('RESULT_JSON', out_path)
        print('PASS', result.get('pass'))
        if 'checks' in result:
            for key, value in result['checks'].items():
                print(f'CHECK {key} = {value}')
        print('TOOL_TRACE', json.dumps(
            [{'name': c['name'], 'error': c.get('error'), 'preview': (c.get('result_preview') or '')[:120],
              'pid': c['pid']} for c in STATS['tool_calls']],
            ensure_ascii=False,
        ))
        print('RPC_COUNTERS', json.dumps({
            'run_runner': STATS['connector_run_runner_calls'],
            'list_runners': STATS['connector_list_runners_calls'],
            'wait_runner_plugin': STATS['connector_wait_runner_plugin_calls'],
            'runner_api_proxy_inits': STATS['runner_api_proxy_inits'],
            'websocket_connects': STATS['websocket_connects'],
            'ws_controller_inits': STATS['ws_controller_inits'],
            'mcp_invoke_calls': STATS['mcp_invoke_calls'],
            'forbidden_socket_attempts': len(STATS['forbidden_socket_attempts']),
            'socket_connects': STATS['socket_connects'],
        }, ensure_ascii=False))
    return 0 if result.get('pass') else 1


def importlib_util_find(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except Exception:  # noqa: BLE001
        return False


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
