#!/usr/bin/env python3
"""第 6 步 G2-4 工具回归独立验收：代表性 Host 工具经原生 HostAPI 调用。

覆盖 ``kb_search``、``doc_read``、``doc_write``、``doc_check``、``std_check``。
链路：真实 boot 的 core（或轻量替身 ap）→ ``NativeHostAPI.call_tool`` →
真实 ``ToolManager.execute_func_call``（source_ref=host）→ 真实 ``HostToolLoader``
→ 真实 ``kb_core`` 注册表。所有写入在独立临时根；不写 rag-stack/data。

用法：
    .venv/bin/python docs/evidence/step-6/verify_g2_tools.py --deps-shim /tmp/g2-minshim
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
OUT_JSON = Path(__file__).resolve().parent / 'verify_g2_tools.json'
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify_g2_e2e as e2e  # noqa: E402

TOOLS = ['kb_search', 'doc_read', 'doc_write', 'doc_check', 'std_check']

AVAILABLE_APIS = {
    'box': False,
    'run_outputs': True,
    'input_attachments': False,
    'input_attachment_chunks': False,
    'prompt_get': False,
    'history_page': False,
    'history_search': False,
    'event_get': False,
    'event_page': False,
    'state': False,
    'steering_pull': False,
    'steering_ack': False,
    'run_get': False,
    'run_list': False,
    'run_events_page': False,
    'interactions': False,
}


def _resources() -> dict:
    return {
        'models': [],
        'tools': [
            {
                'tool_name': name,
                'tool_type': 'host',
                'operations': ['detail', 'call'],
                'description': name,
                'parameters': {'type': 'object', 'properties': {}},
                'source': 'host',
                'source_id': None,
            }
            for name in TOOLS
        ],
        'knowledge_bases': [],
        'skills': [],
        'storage': {'plugin_storage': False, 'workspace_storage': False},
        'platform_capabilities': {},
        'workspace_operations': [],
    }


def _payload(run_id: str, workspace_uuid: str, resources: dict) -> dict:
    return {
        'run_id': run_id,
        'trigger': {'type': 'message.received', 'source': 'api'},
        'conversation': {
            'conversation_id': 'conv-tools',
            'bot_id': 'bot-tools',
            'workspace_id': workspace_uuid,
            'launcher_type': 'person',
            'launcher_id': 'user-1',
            'sender_id': 'user-1',
        },
        'event': {'event_id': f'evt-{run_id}', 'event_type': 'message.received', 'source': 'api', 'data': {}},
        'actor': {'actor_type': 'user', 'actor_id': 'user-1', 'actor_name': 'Tester'},
        'subject': None,
        'input': {'text': '', 'contents': [], 'attachments': []},
        'delivery': {'surface': 'api', 'automatic_reply': False, 'supports_streaming': False},
        'resources': resources,
        'context': {'conversation_id': 'conv-tools', 'available_apis': dict(AVAILABLE_APIS)},
        'state': {},
        'runtime': {
            'langbot_version': 'test',
            'trace_id': None,
            'deadline_at': None,
            'metadata': {'workspace_id': workspace_uuid, 'bot_id': 'bot-tools', 'streaming_supported': False},
        },
        'config': {},
        'adapter': {'extra': {}},
        'metadata': {},
        'variables': {},
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--deps-shim', default=None)
    parser.add_argument('--root', default=None)
    parser.add_argument('--out', default=str(OUT_JSON))
    args = parser.parse_args()
    out_path = Path(args.out).resolve()
    if args.deps_shim:
        sys.path.insert(0, args.deps_shim)

    root = Path(args.root) if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step6-tools-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)

    result: dict = {
        'meta': {
            'time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'pid': os.getpid(),
            'repo': str(REPO),
            'deps_shim': args.deps_shim,
        },
        'tools': {},
        'pass': False,
    }
    try:
        result['root'] = await e2e.setup_temp_root(root, keep_kb_root=True)
        e2e.install_guards()

        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_ok'] = True
        result['plugin_enabled'] = getattr(ap.plugin_connector, 'is_enable_plugin', None)

        from langbot.pkg.agent.native.host_api import NativeHostAPI
        from langbot.pkg.agent.runner import host_services
        from langbot.pkg.agent.runner.id import BUILTIN_LOCAL_AGENT_RUNNER_ID
        from langbot.pkg.agent.runner.session_registry import get_session_registry
        from langbot.pkg.api.context import ExecutionContext
        from langbot.pkg.utils import constants
        from langbot_plugin.api.entities.builtin.provider import session as provider_session
        from langbot_plugin.api.entities.builtin.runner.context import RunnerContext

        workspace_binding = await ap.workspace_service.get_local_execution_binding()
        workspace_uuid = workspace_binding.workspace_uuid
        ctx = ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=workspace_uuid,
            placement_generation=workspace_binding.placement_generation,
        )
        resources = _resources()
        run_id = 'g2-tools-run-1'
        payload = _payload(run_id, workspace_uuid, resources)

        registry = get_session_registry()
        query = host_services.build_run_query(ctx)
        query.session = provider_session.Session(
            launcher_type=provider_session.LauncherTypes.PERSON,
            launcher_id='user-1',
            sender_id='user-1',
            bot_uuid='bot-tools',
        )
        query.sender_id = 'user-1'
        await registry.register(
            run_id=run_id,
            runner_id=BUILTIN_LOCAL_AGENT_RUNNER_ID,
            query_id=None,
            plugin_identity='knowledgehub/LocalAgent',
            resources=resources,
            conversation_id='conv-tools',
            bot_id='bot-tools',
            workspace_id=workspace_uuid,
            thread_id=None,
            available_apis=dict(AVAILABLE_APIS),
            state_policy={'enable_state': False, 'state_scopes': []},
            state_context={
                'scope_keys': {},
                'binding_identity': 'binding-tools',
                'bot_id': 'bot-tools',
                'workspace_id': workspace_uuid,
                'conversation_id': 'conv-tools',
                'thread_id': None,
                'actor_type': 'user',
                'actor_id': 'user-1',
                'subject_type': None,
                'subject_id': None,
            },
            execution_query=query,
            platform_context={'bot_id': 'bot-tools', 'delivery': {'reply_target': {}}},
            processor_type='agent',
            processor_id=None,
        )

        api = NativeHostAPI(ap, RunnerContext.model_validate(payload), execution_context=ctx)

        async def call(name: str, parameters: dict) -> dict:
            started = time.time()
            try:
                detail = await api.get_tool_detail(name)
                value = await api.call_tool(name, parameters)
            except BaseException as exc:  # noqa: BLE001
                return {
                    'ok': False,
                    'error': f'{type(exc).__name__}: {exc}',
                    'elapsed_s': round(time.time() - started, 2),
                }
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
            return {
                'ok': not text.startswith('ERROR:'),
                'is_error_prefix': text.startswith('ERROR:'),
                'detail_name': detail.get('name'),
                'content_preview': text[:600],
                'content_len': len(text),
                'elapsed_s': round(time.time() - started, 2),
            }

        # kb_search
        kb = await call('kb_search', {'query': '网络安全等级保护', 'top_k': 3, 'max_chars': 200})
        result['tools']['kb_search'] = kb

        # doc_write
        doc = await call(
            'doc_write',
            {
                'title': 'G2 验收测试文档',
                'author': '验收专员',
                'date_text': '2026年12月19日',
                'sections': [
                    {
                        'heading': '一、测试说明',
                        'level': 1,
                        'paragraphs': [
                            '这是知识中枢第 6 步 G2 验收用的测试文档。',
                            '网络安全等级保护要求落实定级、备案、建设整改、等级测评和监督检查。',
                        ],
                    }
                ],
                'cover': True,
                'toc': True,
            },
        )
        result['tools']['doc_write'] = doc
        match = re.search(r'(/[^\s"\'<>|`\n\r\t]+\.docx)', doc.get('content_preview', ''))
        doc_path = match.group(1) if match else None
        if doc_path is None:
            # fall back to the newest docx under the temp outputs root
            candidates = sorted((root / 'outputs').glob('*.docx'), key=lambda p: p.stat().st_mtime)
            doc_path = str(candidates[-1]) if candidates else None
        result['tools']['doc_write']['path'] = doc_path

        # doc_read
        if doc_path:
            result['tools']['doc_read'] = await call('doc_read', {'path': doc_path, 'max_chars': 2000})
        else:
            result['tools']['doc_read'] = {'ok': False, 'error': 'no docx produced by doc_write'}

        # doc_check
        if doc_path:
            result['tools']['doc_check'] = await call(
                'doc_check', {'path': doc_path, 'verify_citations': False, 'verify_standards': False}
            )
        else:
            result['tools']['doc_check'] = {'ok': False, 'error': 'no docx produced by doc_write'}

        # std_check (external network; only the single standard code is verified)
        result['tools']['std_check'] = await call('std_check', {'code': 'GB/T 22239-2019'})

        # output file registration side effect (doc_write writes under KB_OUTPUT_DIR)
        result['outputs'] = sorted(str(p) for p in (root / 'outputs').rglob('*') if p.is_file())

        result['checks'] = {
            'boot_ok': True,
            'plugin_runtime_disabled': result['plugin_enabled'] is False,
            **{f'{name}_ok': bool(result['tools'][name]['ok']) for name in TOOLS},
            'doc_read_contains_title': 'G2 验收测试文档'
            in result['tools']['doc_read'].get('content_preview', ''),
            'kb_search_has_source': '来源：' in result['tools']['kb_search'].get('content_preview', ''),
            'no_8765_8766': not e2e.STATS['forbidden_socket_attempts'],
        }
        result['socket_connects'] = e2e.STATS['socket_connects']
        result['pass'] = all(result['checks'].values())
        await ap.shutdown()
    except BaseException as exc:  # noqa: BLE001
        result['fatal'] = f'{type(exc).__name__}: {exc}'
        traceback.print_exc()
    finally:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        print('PASS', result.get('pass'))
    return 0 if result.get('pass') else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
