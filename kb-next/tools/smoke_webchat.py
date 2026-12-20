#!/usr/bin/env python3
"""第 7 步固定冒烟：真实 LangBot boot + 真实产品会话表/transcript + 假模型替身。

这不是模型能力测试（模型接入归第 13 步）。它验证本步真正交付的东西：
路由、默认对话助手、产品会话表、`/api/chat/session|sessions|history|stream`、
chat 分支 SSE、writing 分支 SSE 映射，以及 transcript 不重复写。

写作运行器用替身只覆盖第 7 步的 SSE 映射；真实默认写作 Workflow 归第 8 步。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
for path in (SRC, ROOT / 'tools'):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)

from smoke_native_agent import prepare_root  # noqa: E402


async def fake_chat(request, on_result):
    context = request['context']
    conversation = request['conversation']
    ap = request['ap']
    await ap.product_conversations.append_message(
        context.workspace_uuid,
        conversation['uuid'],
        role='user',
        content=request['text'],
    )
    await on_result(
        {
            'type': 'message.delta',
            'run_id': 'fake-chat-run',
            'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': '已检索'}]}},
        }
    )
    await on_result(
        {
            'type': 'message.delta',
            'run_id': 'fake-chat-run',
            'data': {
                'chunk': {
                    'role': 'assistant',
                    'content': [{'type': 'text', 'text': '已检索并回答。'}],
                }
            },
        }
    )
    await on_result(
        {
            'type': 'message.completed',
            'run_id': 'fake-chat-run',
            'data': {'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '已检索并回答。'}]}},
        }
    )
    await on_result(
        {
            'type': 'tool.call.started',
            'run_id': 'fake-chat-run',
            'data': {'tool_call_id': 'call-1', 'tool_name': 'kb_search', 'parameters': {'q': '差旅'}},
        }
    )
    await on_result(
        {
            'type': 'tool.call.completed',
            'run_id': 'fake-chat-run',
            'data': {'tool_call_id': 'call-1', 'tool_name': 'kb_search', 'result': {'hits': 1}},
        }
    )
    await on_result(
        {
            'type': 'run.completed',
            'run_id': 'fake-chat-run',
            'data': {'finish_reason': 'stop'},
            'usage': {'prompt_tokens': 1, 'completion_tokens': 2, 'total_tokens': 3},
        }
    )
    await ap.product_conversations.append_message(
        context.workspace_uuid,
        conversation['uuid'],
        role='assistant',
        content='已检索并回答。',
    )
    return {'final_text': '已检索并回答。', 'run_id': 'fake-chat-run'}


def sse_text(body: str, event_type: str = 'text_delta') -> str:
    parts: list[str] = []
    for line in body.splitlines():
        if not line.startswith('data: '):
            continue
        try:
            event = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        if event.get('type') == event_type:
            parts.append(str(event.get('text') or ''))
    return ''.join(parts)


async def fake_writing(request, emit):
    await emit({'type': 'role_progress', 'role': 'draft', 'state': 'started', 'label': '起草'})
    await emit({'type': 'role_progress', 'role': 'draft', 'state': 'completed', 'label': '起草'})
    await emit(
        {
            'type': 'file',
            'path': '/tmp/kb-next-step7-output/通知.docx',
            'name': '通知.docx',
            'kind': 'docx',
        }
    )
    await emit({'type': 'text', 'text': '已生成《通知》。'})
    return {
        'final_text': '已生成《通知》。',
        'run_id': 'fake-write-run',
        'files': [{'path': '/tmp/kb-next-step7-output/通知.docx', 'name': '通知.docx', 'kind': 'docx'}],
    }


async def run(args, say):
    result = {
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'pid': os.getpid(),
        'pass': False,
        'checks': {},
    }
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step7-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)
    result['root'] = str(root)
    previous_cwd = os.getcwd()
    ap = None
    started = time.time()
    try:
        result['root_info'] = prepare_root(root, no_plugin_runtime=True)
        os.chdir(root)
        from langbot.pkg.core import boot

        loop = asyncio.get_running_loop()
        ap = await boot.make_app(loop)
        result['boot_ok'] = True
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        say(f'BOOT ok in {result["boot_elapsed_s"]}s root={root}')

        service = ap.product_web_chat
        result['router_kind_qa'] = service.router.classify('公司差旅制度有哪些要求')['kind']
        result['router_kind_writing'] = service.router.classify('写一份关于举办培训的通知')['kind']
        result['default_agent_uuid'] = await service.ensure_default_chat_agent()
        result['writing_workflow_uuid'] = await service.writing.ensure_workflow()
        result['route_workflow_uuid'] = await service.ensure_route_workflow()
        request_context = await service._request_context()
        route_workflow = await ap.workflow_service.get_workflow(
            request_context, result['route_workflow_uuid']
        )
        route_nodes = {
            node.get('id'): node for node in (route_workflow or {}).get('graph', {}).get('nodes', [])
        }
        result['route_workflow_chat_binding'] = (
            (route_nodes.get('chat') or {}).get('config', {}).get('conversation_id')
        )
        result['route_workflow_writing_target'] = (
            (route_nodes.get('writing') or {}).get('config', {}).get('target_uuid')
        )
        result['route_workflow_writing_conversation_binding'] = (
            (route_nodes.get('writing') or {}).get('config', {}).get('conversation_id')
        )
        from langbot.pkg.product.webchat import ROUTE_WORKFLOW_MARKER

        result['route_workflow_marker'] = ROUTE_WORKFLOW_MARKER in str(
            (route_workflow or {}).get('description') or ''
        )
        classify = await ap.application_api.execute(
            'product.intent.classify', request_context, {'text': '写一份关于举办培训的通知'}
        )
        result['product_operation_kind'] = classify.get('kind')
        channel_one = await ap.application_api.execute(
            'product.conversation.ensure',
            request_context,
            {
                'source': 'wechat',
                'external_key': 'bot-1:person:chat-1:user-1',
                'kind': 'channel',
                'title': '渠道会话',
                'agent_uuid': result['default_agent_uuid'],
            },
        )
        channel_two = await ap.application_api.execute(
            'product.conversation.ensure',
            request_context,
            {
                'source': 'wechat',
                'external_key': 'bot-1:person:chat-1:user-1',
                'kind': 'channel',
                'title': '渠道会话',
                'agent_uuid': result['default_agent_uuid'],
            },
        )
        result['channel_conversation'] = {
            'uuid': channel_one.get('uuid'),
            'source': channel_one.get('source'),
            'kind': channel_one.get('kind'),
            'idempotent': channel_one.get('uuid') == channel_two.get('uuid'),
        }

        # The fake runners own only their run's protocol frames.  Chat transcript
        # rows are written by the fake to emulate RunJournal; writing rows are
        # written by ProductWebChatService itself.
        async def chat_runner(request, on_result):
            request['ap'] = ap
            return await fake_chat(request, on_result)

        service.chat_runner = chat_runner
        service.writing_runner = fake_writing
        client = ap.http_ctrl.quart_app.test_client()

        created = await client.post('/api/chat/session', json={'kind': 'chat', 'title': '第7步冒烟-对话'})
        created_data = await created.get_json()
        chat_session = created_data['session']['uuid']
        result['chat_session'] = chat_session
        result['session_status'] = created.status_code

        first = await client.post(
            '/api/chat/stream', json={'text': '公司差旅制度有哪些要求', 'session_id': chat_session}
        )
        first_body = (await first.get_data()).decode('utf-8')
        result['chat_stream_status'] = first.status_code
        result['chat_has_text_delta'] = '"type":"text_delta"' in first_body
        result['chat_has_run_end'] = '"type":"run_end"' in first_body
        result['chat_joined_text'] = sse_text(first_body)

        second = await client.post(
            '/api/chat/stream',
            json={'text': '那报销标准呢', 'session_id': chat_session},
        )
        second_body = (await second.get_data()).decode('utf-8')
        result['chat_second_status'] = second.status_code
        result['chat_second_has_text_delta'] = '"type":"text_delta"' in second_body

        history = await client.get(f'/api/chat/history?session_id={chat_session}')
        history_data = await history.get_json()
        result['chat_history'] = [
            {'role': item['role'], 'content': item['content']} for item in history_data.get('messages', [])
        ]
        result['chat_transcript_roles'] = [item['role'] for item in history_data.get('messages', [])]

        writing = await client.post('/api/chat/stream', json={'text': '写一份关于举办培训的通知'})
        writing_body = (await writing.get_data()).decode('utf-8')
        result['writing_stream_status'] = writing.status_code
        result['writing_has_role_progress'] = '"type":"role_progress"' in writing_body
        result['writing_has_file'] = '"type":"file"' in writing_body
        result['writing_has_text'] = '"type":"text"' in writing_body
        result['writing_has_run_end'] = '"type":"run_end"' in writing_body
        # The session event carries the new conversation id.
        writing_session = ''
        for line in writing_body.splitlines():
            if not line.startswith('data: '):
                continue
            try:
                event = json.loads(line[6:])
            except json.JSONDecodeError:
                continue
            if event.get('type') == 'session':
                writing_session = str(event.get('session_id') or '')
                break
        result['writing_session'] = writing_session
        if writing_session:
            writing_history = await client.get(f'/api/chat/history?session_id={writing_session}')
            writing_data = await writing_history.get_json()
            result['writing_transcript'] = [
                {'role': item['role'], 'content': item['content']} for item in writing_data.get('messages', [])
            ]
        sessions = await client.get('/api/chat/sessions?limit=20')
        result['sessions_status'] = sessions.status_code
        result['sessions_count'] = len((await sessions.get_json()).get('sessions', []))

        checks = {
            'boot_ok': bool(result.get('boot_ok')),
            'router_qa_chat': result.get('router_kind_qa') == 'chat',
            'router_task_writing': result.get('router_kind_writing') == 'writing',
            'default_agent_created': bool(result.get('default_agent_uuid')),
            'route_workflow_created': bool(result.get('route_workflow_uuid')),
            'route_workflow_binds_product_conversation': result.get('route_workflow_chat_binding')
            == '{{ ensure.result.uuid }}',
            'route_workflow_writing_targets_default_workflow': result.get('route_workflow_writing_target')
            == result.get('writing_workflow_uuid'),
            'route_workflow_writing_binds_product_conversation': result.get(
                'route_workflow_writing_conversation_binding'
            )
            == '{{ ensure.result.uuid }}',
            'route_workflow_marker': result.get('route_workflow_marker') is True,
            'product_operation_classify': result.get('product_operation_kind') == 'writing',
            'channel_ensure_idempotent': result.get('channel_conversation', {}).get('idempotent') is True,
            'channel_ensure_source_kind': result.get('channel_conversation', {}).get('source') == 'wechat'
            and result.get('channel_conversation', {}).get('kind') == 'channel',
            'session_api_ok': result.get('session_status') == 200,
            'chat_stream_ok': result.get('chat_stream_status') == 200,
            'chat_has_text_delta': result.get('chat_has_text_delta') is True,
            'chat_has_run_end': result.get('chat_has_run_end') is True,
            'chat_joined_text_not_duplicated': result.get('chat_joined_text') == '已检索并回答。',
            'chat_second_ok': result.get('chat_second_status') == 200,
            'chat_second_has_text_delta': result.get('chat_second_has_text_delta') is True,
            'chat_transcript_four_messages': result.get('chat_transcript_roles')
            == ['user', 'assistant', 'user', 'assistant'],
            'writing_stream_ok': result.get('writing_stream_status') == 200,
            'writing_has_role_progress': result.get('writing_has_role_progress') is True,
            'writing_has_file': result.get('writing_has_file') is True,
            'writing_has_text': result.get('writing_has_text') is True,
            'writing_has_run_end': result.get('writing_has_run_end') is True,
            'writing_session_created': bool(result.get('writing_session')),
            'writing_transcript_exactly_user_assistant': [
                item['role'] for item in result.get('writing_transcript', [])
            ]
            == ['user', 'assistant'],
            'sessions_api_ok': result.get('sessions_status') == 200,
            'sessions_count_ge_2': int(result.get('sessions_count') or 0) >= 2,
        }
        result['checks'] = checks
        result['pass'] = all(checks.values())
        return result
    except BaseException as exc:  # noqa: BLE001
        import traceback

        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = traceback.format_exc()[-4000:]
        return result
    finally:
        os.chdir(previous_cwd)
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass
        if not args.keep_root:
            shutil.rmtree(root, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--keep-root', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()

    async def runner():
        return await run(args, lambda message: print(message, flush=True))

    result = asyncio.run(runner())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result.get('pass') else 1)


if __name__ == '__main__':
    main()
