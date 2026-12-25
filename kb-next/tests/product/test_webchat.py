"""第 7 步：Web 对话入口的会话、SSE 映射与不重复写 transcript。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from quart import Quart

from langbot.pkg.product import webchat as webchat_module
from langbot.pkg.product.conversations import ProductConversationError
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductChatError, ProductWebChatService, sse
from langbot.pkg.product.writing import ProductWritingReadinessError


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _Conversations:
    """In-memory stand-in for ProductConversationStore; records every write."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.appends: list[dict[str, Any]] = []

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        conversation_uuid = conversation_uuid or f'conv-{len(self.rows) + 1}'
        if conversation_uuid in self.rows:
            return self.rows[conversation_uuid]
        row = {
            'id': conversation_uuid,
            'uuid': conversation_uuid,
            'workspace_uuid': workspace_uuid,
            'title': kwargs.get('title') or '新对话',
            'kind': kwargs.get('kind') or 'chat',
            'source': kwargs.get('source') or 'web',
            'agent_uuid': kwargs.get('agent_uuid') or 'agent-1',
            'model_uuid': None,
            'material_sid': conversation_uuid,
            'legacy': False,
            'read_only': False,
            'archived': False,
            'created_at': '2026-12-19T00:00:00+00:00',
            'updated_at': '2026-12-19T00:00:00+00:00',
            'meta': None,
        }
        self.rows[conversation_uuid] = row
        self.messages.setdefault(conversation_uuid, [])
        return row

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        row = self.rows.get(conversation_uuid)
        if row and title:
            row['title'] = title

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        row = self.rows.get(conversation_uuid)
        if row is not None and 'meta' in kwargs:
            row['meta'] = kwargs['meta']
        return row

    async def update_meta(self, workspace_uuid, conversation_uuid, updater):
        row = self.rows.get(conversation_uuid)
        if row is None:
            return None
        meta = dict(row.get('meta')) if isinstance(row.get('meta'), dict) else {}
        updated = updater(meta)
        if updated is None:
            return meta
        row['meta'] = updated
        return updated

    async def list(self, workspace_uuid, *, source=None, kind=None, limit=30):
        return list(self.rows.values())[:limit]

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        guard = kwargs.pop('guard', None)
        if guard is not None:
            row = self.rows.get(conversation_uuid)
            meta = row.get('meta') if isinstance(row, dict) else None
            if not isinstance(meta, dict) or not guard(dict(meta)):
                return False
        item = {
            'id': f'm-{len(self.appends) + 1}',
            'seq': len(self.appends) + 1,
            'role': kwargs.get('role'),
            'item_type': 'message',
            'content': kwargs.get('content'),
            'content_json': None,
            'attachments': list(kwargs.get('attachment_refs') or []),
            'run_id': kwargs.get('run_id'),
            'runner_id': kwargs.get('runner_id'),
            'created_at': '2026-12-19T00:00:00+00:00',
        }
        self.appends.append(item)
        self.messages.setdefault(conversation_uuid, []).append(item)
        return True


def _service() -> tuple[ProductWebChatService, _Conversations]:
    conversations = _Conversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service.local_account_uuid = 'acct-1'
    return service, conversations


async def _chat_frames(request, on_result):
    """Emit realistic cumulative snapshots with a visible prefix after a tool turn."""

    for text, frame_type in (
        ('你', 'message.delta'),
        ('你好', 'message.delta'),
        ('你好我查一下。', 'message.delta'),
        ('你好我查一下。答案', 'message.delta'),
    ):
        await on_result(
            {
                'type': frame_type,
                'run_id': 'run-1',
                'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}},
            }
        )
    await on_result(
        {
            'type': 'tool.call.started',
            'run_id': 'run-1',
            'data': {'tool_call_id': 'call-1', 'tool_name': 'kb_search', 'parameters': {'q': '等保'}},
        }
    )
    await on_result(
        {
            'type': 'tool.call.completed',
            'run_id': 'run-1',
            'data': {'tool_call_id': 'call-1', 'tool_name': 'kb_search', 'result': {'hits': 2}},
        }
    )
    # The final message is only the last assistant turn, not the visible prefix.
    await on_result(
        {
            'type': 'message.completed',
            'run_id': 'run-1',
            'data': {'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '我查一下。答案'}]}},
        }
    )
    await on_result(
        {
            'type': 'run.completed',
            'run_id': 'run-1',
            'data': {'finish_reason': 'stop'},
            'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30},
        }
    )
    return {'final_text': '我查一下。答案', 'run_id': 'run-1'}


async def _collect(service: ProductWebChatService, text: str, **kwargs) -> list[dict[str, Any]]:
    return [event async for event in service.stream_events(text, **kwargs)]


def _armed_writing(conversations, sid: str, text: str, *, skill: str = '') -> None:
    """Seed a confirmed-scheme conversation for tests of the execution branch."""

    conversations.rows[sid] = {
        'id': sid,
        'uuid': sid,
        'workspace_uuid': 'ws-1',
        'title': '写作测试',
        'kind': 'writing',
        'source': 'web',
        'agent_uuid': 'agent-1',
        'model_uuid': None,
        'material_sid': sid,
        'legacy': False,
        'read_only': False,
        'archived': False,
        'created_at': '2026-12-19T00:00:00+00:00',
        'updated_at': '2026-12-19T00:00:00+00:00',
        'meta': {
            'writing_prep': {
                'prep_id': 'prep-test',
                'status': 'awaiting_confirm',
                'original_text': text,
                'skill': skill,
                'profile_id': '',
                'model_uuid': '',
                'brief': {'task': text},
                'plan': {'sections': []},
                'evidence': {'items': [], 'gaps': []},
                'plan_text': '方案已备好',
                'answer_rounds': 2,
                'min_rounds': 2,
                'max_rounds': 5,
            }
        },
    }
    conversations.messages.setdefault(sid, [])


async def test_chat_stream_maps_events_and_reuses_the_session():
    service, conversations = _service()
    service.chat_runner = _chat_frames
    conversations.rows['conv-existing'] = {
        'id': 'conv-existing',
        'uuid': 'conv-existing',
        'workspace_uuid': 'ws-1',
        'title': '旧会话',
        'kind': 'chat',
        'source': 'web',
        'agent_uuid': 'agent-1',
        'model_uuid': None,
        'material_sid': 'conv-existing',
        'legacy': False,
        'read_only': False,
        'archived': False,
        'created_at': '2026-12-19T00:00:00+00:00',
        'updated_at': '2026-12-19T00:00:00+00:00',
        'meta': None,
    }
    conversations.messages['conv-existing'] = []

    events = await _collect(service, '公司差旅制度有哪些要求', session_id='conv-existing')
    types = [event['type'] for event in events]

    assert events[0]['type'] == 'session'
    assert events[0]['session_id'] == 'conv-existing'
    assert events[1]['type'] == 'route'
    assert events[1]['kind'] == 'chat'
    assert 'text_delta' in types
    assert any(event['type'] == 'tool_call' and event['name'] == 'kb_search' for event in events)
    assert any(event['type'] == 'tool_result' and event['status'] == 'ok' for event in events)
    assert any(event['type'] == 'usage' and event['total_tokens'] == 30 for event in events)
    assert types[-1] == 'run_end'
    assert events[-1]['status'] == 'completed'
    # Only one run_end, and no duplicate final text after deltas.
    assert types.count('run_end') == 1
    assert ''.join(event['text'] for event in events if event['type'] == 'text_delta') == '你好我查一下。答案'


async def test_stream_never_hangs_on_runner_error():
    service, _ = _service()

    async def broken(request, on_result):
        raise RuntimeError('模拟中断')

    service.chat_runner = broken
    events = await _collect(service, '你好')
    types = [event['type'] for event in events]
    assert 'error' in types
    assert types[-1] == 'run_end'
    assert events[-1]['status'] == 'error'


async def test_runner_cancelled_error_still_terminates_with_run_end():
    service, _ = _service()

    async def cancelled(request, on_result):
        await on_result(
            {
                'type': 'message.delta',
                'run_id': 'run-cancelled',
                'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': '开始'}]}},
            }
        )
        raise asyncio.CancelledError()

    service.chat_runner = cancelled
    events = await _collect(service, '你好')
    types = [event['type'] for event in events]
    assert 'error' in types
    assert types[-1] == 'run_end'
    assert events[-1]['status'] == 'error'


async def test_cumulative_snapshot_and_rollback_emit_only_new_text():
    service, _ = _service()

    async def snapshots(request, on_result):
        for text in ('你', '你好', '你', '你好', '我先查一下。', '我先查一下。答案'):
            await on_result(
                {
                    'type': 'message.delta',
                    'run_id': 'run-snap',
                    'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}},
                }
            )
        await on_result(
            {'type': 'run.completed', 'run_id': 'run-snap', 'data': {'finish_reason': 'stop'}}
        )
        return {'final_text': '我先查一下。答案', 'run_id': 'run-snap'}

    service.chat_runner = snapshots
    events = await _collect(service, '公司差旅制度有哪些要求')
    assert ''.join(event['text'] for event in events if event['type'] == 'text_delta') == '你好我先查一下。答案'


async def test_final_message_reconciles_tail_missing_from_deltas():
    service, _ = _service()

    async def final_only_tail(request, on_result):
        await on_result(
            {
                'type': 'message.delta',
                'run_id': 'run-tail',
                'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': '你'}]}},
            }
        )
        await on_result(
            {
                'type': 'message.completed',
                'run_id': 'run-tail',
                'data': {'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '你好！'}]}},
            }
        )
        await on_result({'type': 'run.completed', 'run_id': 'run-tail', 'data': {'finish_reason': 'stop'}})
        return {'final_text': '你好！', 'run_id': 'run-tail'}

    service.chat_runner = final_only_tail
    events = await _collect(service, '你好')
    assert ''.join(event['text'] for event in events if event['type'] == 'text_delta') == '你好！'


async def test_final_newline_after_tool_prefix_is_not_duplicated():
    service, _ = _service()

    async def final_with_newline(request, on_result):
        await on_result(
            {
                'type': 'message.delta',
                'run_id': 'run-newline',
                'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': '我先查一下。\n'}]}},
            }
        )
        await on_result(
            {
                'type': 'message.completed',
                'run_id': 'run-newline',
                'data': {'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': '答案\n'}]}},
            }
        )
        await on_result({'type': 'run.completed', 'run_id': 'run-newline', 'data': {'finish_reason': 'stop'}})
        return {'final_text': '答案\n', 'run_id': 'run-newline'}

    service.chat_runner = final_with_newline
    events = await _collect(service, '查一下')
    assert ''.join(event['text'] for event in events if event['type'] == 'text_delta') == '我先查一下。\n答案\n'


async def test_host_tool_files_become_file_events_before_run_end():
    service, _ = _service()

    async def writes_file(request, on_result):
        await on_result(
            {
                'type': 'message.delta',
                'run_id': 'run-file',
                'data': {'chunk': {'role': 'assistant', 'content': [{'type': 'text', 'text': '已完成'}]}},
            }
        )
        await on_result({'type': 'run.completed', 'run_id': 'run-file', 'data': {'finish_reason': 'stop'}})
        return {
            'final_text': '已完成',
            'run_id': 'run-file',
            'host_tool_files': [
                {
                    'path': '/tmp/out/通知.docx',
                    'name': '通知.docx',
                    'artifact_id': 'art_0123456789abcdef0123456789abcdef',
                }
            ],
        }

    service.chat_runner = writes_file
    events = await _collect(service, '查一下这份通知的格式')
    types = [event['type'] for event in events]
    file_event = next(event for event in events if event['type'] == 'file')
    assert file_event['path'] == '/tmp/out/通知.docx'
    assert file_event['name'] == '通知.docx'
    assert file_event['kind'] == 'docx'
    assert file_event['artifact_id'].startswith('art_')
    assert types.index('file') < types.index('run_end')
    assert types[-1] == 'run_end'


async def test_long_message_is_rejected_before_runner():
    service, _ = _service()
    with pytest.raises(ProductChatError):
        await _collect(service, 'x' * 20_001)


async def test_empty_message_is_rejected():
    service, _ = _service()
    with pytest.raises(ProductChatError):
        await _collect(service, '   ')


async def test_stream_events_forwards_explicit_skill_to_chat_preloader():
    service, _ = _service()
    calls = []

    class _Preloader:
        async def prepare(self, text, **kwargs):
            calls.append(kwargs)
            return {
                'text': 'SKILL-INJECTED',
                'catalog': {'ppt': {'id': 'ppt', 'body': 'x'}},
                'id': 'ppt',
                'name': '演示文稿',
                'reason': 'explicit',
                'score': 99,
            }

    service.skill_preloader = _Preloader()
    service.ap.skill_repository = object()
    captured: dict[str, Any] = {}

    async def runner(request, on_result):
        captured['prompt_extra'] = request['prompt_extra']
        captured['skill_catalog'] = request['skill_catalog']
        return {'final_text': 'ok'}

    service.chat_runner = runner
    await _collect(service, '公司差旅制度有哪些要求', skill='ppt')
    assert calls and calls[0]['explicit'] == 'ppt'
    assert 'SKILL-INJECTED' in captured['prompt_extra']
    assert captured['skill_catalog']['ppt']['id'] == 'ppt'


async def test_stream_events_forwards_explicit_skill_to_writing_runner():
    service, _ = _service()
    captured: dict[str, Any] = {}

    async def fake_writing(request, emit):
        captured.update(request)
        return {'final_text': 'ok'}

    service.writing_runner = fake_writing
    _armed_writing(_, 'conv-confirm', '写一份关于举办培训的通知', skill='ppt')
    await _collect(service, '确认并开始写作', session_id='conv-confirm', prep_action='confirm')
    assert captured.get('skill') == 'ppt'


async def test_confirm_promo_starts_from_confirmed_brief_task():
    service, conversations = _service()
    captured: dict[str, Any] = {}

    async def fake_writing(request, emit):
        captured.update(request)
        return {'final_text': 'ok', 'run_id': 'promo'}

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-promo', '帮我写个企业版总结')
    prep = conversations.rows['conv-promo']['meta']['writing_prep']
    prep['profile_id'] = 'promo'
    prep['brief'] = {'task': '给客户介绍知识中枢企业版：是什么、解决什么问题、能带来什么'}

    await _collect(service, '确认并开始写作', session_id='conv-promo', prep_action='confirm')
    assert captured['text'] == '给客户介绍知识中枢企业版：是什么、解决什么问题、能带来什么'
    assert captured['profile'] == 'promo'


async def test_promo_writing_uses_fast_pipeline_and_marks_skipped_roles():
    service, conversations = _service()

    async def fake_writing(request, emit):
        for role in ('draft', 'final'):
            await emit(
                {
                    'type': 'role_progress',
                    'role': role,
                    'state': 'started',
                    'round': 1,
                    'label': '起草' if role == 'draft' else '终审',
                    'elapsed_ms': None,
                }
            )
            await emit(
                {
                    'type': 'role_progress',
                    'role': role,
                    'state': 'completed',
                    'round': 1,
                    'label': '起草' if role == 'draft' else '终审',
                    'elapsed_ms': 10,
                }
            )
        return {'final_text': 'ok', 'run_id': 'promo-fast'}

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-fast', '帮我写个企业版总结')
    prep = conversations.rows['conv-fast']['meta']['writing_prep']
    prep['profile_id'] = 'promo'
    prep['brief'] = {'task': '给客户介绍知识中枢企业版'}

    await _collect(service, '确认并开始写作', session_id='conv-fast', prep_action='confirm')
    pipeline = conversations.rows['conv-fast']['meta']['writing_pipeline']
    roles = {item['role']: item['state'] for item in pipeline['roles']}
    assert pipeline['fast'] is True
    assert pipeline['status'] == 'completed'
    assert roles['initial'] == 'skipped'
    assert roles['detailed'] == 'skipped'
    assert roles['revise'] == 'skipped'
    assert roles['draft'] == 'completed'
    assert roles['final'] == 'completed'


async def test_command_does_not_enter_chat_or_writing():
    service, _ = _service()
    called = False

    async def shouldn_be_called(request, on_result):  # pragma: no cover
        nonlocal called
        called = True
        return {}

    service.chat_runner = shouldn_be_called
    events = await _collect(service, '/help')
    types = [event['type'] for event in events]
    assert events[1]['kind'] == 'command'
    assert 'error' in types
    assert types[-1] == 'run_end'
    assert not called


async def test_create_session_accepts_an_explicit_safe_id():
    service, _ = _service()
    session = await service.create_session(session_id='client-conv-1', kind='chat', title='客户指定')
    assert session['uuid'] == 'client-conv-1'
    assert session['title'] == '客户指定'
    with pytest.raises(ProductConversationError):
        await service.create_session(session_id='x' * 256)


async def test_reused_session_and_lists_never_expose_writing_prep():
    service, conversations = _service()
    _armed_writing(conversations, 'sid-prep', '写一份通知')
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    response = await client.post(
        '/api/chat/session',
        json={'session_id': 'sid-prep', 'kind': 'writing'},
    )
    data = await response.get_json()
    assert response.status_code == 200
    assert 'writing_prep' not in (data['session'].get('meta') or {})
    # 过滤只作用于对外载荷，数据库里的访谈状态必须保留。
    assert conversations.rows['sid-prep']['meta']['writing_prep']['prep_id'] == 'prep-test'

    listed = await client.get('/api/chat/sessions')
    body = await listed.get_json()
    assert listed.status_code == 200
    assert body['sessions']
    assert all('writing_prep' not in (item.get('meta') or {})
               for item in body['sessions'])

    history = await client.get('/api/chat/history?session_id=sid-prep')
    hdata = await history.get_json()
    assert history.status_code == 200
    assert 'writing_prep' not in (hdata['session'].get('meta') or {})


async def test_model_override_response_never_exposes_writing_prep():
    service, conversations = _service()
    _armed_writing(conversations, 'sid-model', '写一份通知')

    class _Models:
        async def get_llm_model(self, context, model_uuid):
            return {'uuid': model_uuid}

    service.ap.llm_model_service = _Models()
    session = await service.apply_session_model(
        'ws-1', conversations.rows['sid-model'], 'm2'
    )
    assert session['uuid'] == 'sid-model'
    assert 'writing_prep' not in (session.get('meta') or {})
    assert conversations.rows['sid-model']['meta']['writing_prep']['prep_id'] == 'prep-test'


async def test_writing_branch_emits_role_progress_file_and_writes_once():
    service, conversations = _service()

    async def fake_writing(request, emit):
        await emit({'type': 'role_progress', 'role': 'draft', 'state': 'started', 'label': '起草'})
        await emit({'type': 'role_progress', 'role': 'draft', 'state': 'completed', 'label': '起草'})
        await emit(
            {
                'type': 'file',
                'path': '/tmp/out/通知.docx',
                'name': '通知.docx',
                'kind': 'docx',
            }
        )
        await emit({'type': 'text', 'text': '已生成《通知》。'})
        return {
            'final_text': '已生成《通知》。',
            'run_id': 'write-1',
            'files': [{'path': '/tmp/out/通知.docx', 'name': '通知.docx', 'kind': 'docx'}],
        }

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-confirm', '写一份关于举办培训的通知')
    events = await _collect(service, '确认并开始写作', session_id='conv-confirm', prep_action='confirm')
    types = [event['type'] for event in events]

    assert events[1]['kind'] == 'writing'
    assert types.count('role_progress') == 2
    assert types.count('file') == 1
    assert types.count('text') == 1
    assert types[-1] == 'run_end'
    assert events[-1]['status'] == 'completed'
    assert [item['role'] for item in conversations.messages[events[0]['session_id']]] == ['user', 'assistant']
    assert conversations.messages[events[0]['session_id']][-1]['content'] == '已生成《通知》。'


def test_writing_runner_is_wired_by_default():
    service, _ = _service()
    assert service.writing_runner is not None
    assert service.writing_runner == service.writing.run
    assert service.writing is not None


async def test_writing_branch_reports_not_ready_when_runner_missing():
    service, conversations = _service()
    service.writing_runner = None
    _armed_writing(conversations, 'conv-confirm', '写一份关于举办培训的通知')
    events = await _collect(service, '确认并开始写作', session_id='conv-confirm', prep_action='confirm')
    assert events[1]['kind'] == 'writing'
    assert any(event['type'] == 'error' and event['code'] == 'writing_not_ready' for event in events)
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'error'
    # A failed writing run must not fabricate an assistant message.
    assert [item['role'] for item in conversations.messages[events[0]['session_id']]] == ['user']


async def test_writing_runner_internal_cancel_emits_error_and_run_end():
    service, _ = _service()

    async def cancel_writing(request, emit):
        raise asyncio.CancelledError()

    service.writing_runner = cancel_writing
    _armed_writing(_, 'conv-confirm', '写一份关于举办培训的通知')
    events = await _collect(service, '确认并开始写作', session_id='conv-confirm', prep_action='confirm')
    assert any(event['type'] == 'error' for event in events)
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'error'


async def test_chat_stream_sends_heartbeat_while_waiting(monkeypatch):
    """A 长任务期间没有事件时，响应仍每 10s 发 SSE 注释，避免移动端判空闲断线。"""
    service, _ = _service()

    async def slow_events(*args, **kwargs):
        await asyncio.sleep(0.08)
        yield {'type': 'text', 'text': '完成'}
        yield {
            'type': 'run_end', 'run_id': '', 'status': 'completed',
            'reason': 'stop', 'steps': 0, 'elapsed_ms': 80,
        }

    service.stream_events = slow_events
    monkeypatch.setattr(webchat_module, 'SSE_HEARTBEAT_SECONDS', 0.02)
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    response = await client.post('/api/chat/stream', json={'text': '你好'})
    assert response.status_code == 200
    body = (await response.get_data()).decode('utf-8')
    assert ': keep-alive' in body
    assert body.index(': keep-alive') < body.index('"type":"text"')
    assert '"type":"run_end"' in body


async def test_chat_stream_retrieval_accepts_string_false_and_rejects_garbage():
    service, _ = _service()
    seen: dict[str, Any] = {}

    async def fake_events(*args, **kwargs):
        seen.update(kwargs)
        yield {
            'type': 'run_end', 'run_id': '', 'status': 'completed',
            'reason': '', 'steps': 0, 'elapsed_ms': 0,
        }

    service.stream_events = fake_events
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    response = await client.post(
        '/api/chat/stream', json={'text': '你好', 'retrieval': 'false'}
    )
    assert response.status_code == 200
    await response.get_data()
    assert seen.get('retrieval') is False

    bad = await client.post(
        '/api/chat/stream', json={'text': '你好', 'retrieval': 'maybe'}
    )
    assert bad.status_code == 400


async def test_http_routes_register_and_stream():
    service, _ = _service()
    service.chat_runner = _chat_frames
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    response = await client.post('/api/chat/session', json={'kind': 'chat', 'title': '测试'})
    data = await response.get_json()
    assert response.status_code == 200
    assert data['session']['id']

    stream_response = await client.post('/api/chat/stream', json={'text': '你好'})
    assert stream_response.status_code == 200
    body = (await stream_response.get_data()).decode('utf-8')
    assert 'data: ' in body
    assert '"type":"text_delta"' in body
    assert '"type":"run_end"' in body

    too_long = await client.post('/api/chat/stream', json={'text': 'x' * 20_001})
    assert too_long.status_code == 400


async def test_default_chat_runner_passes_conversation_prompt_and_artifacts():
    calls = []

    class _AgentService:
        async def debug_agent(self, context, agent_uuid, payload, *, on_result=None, prompt_extra=''):
            calls.append(
                {
                    'context': context,
                    'agent_uuid': agent_uuid,
                    'payload': payload,
                    'on_result': on_result,
                    'prompt_extra': prompt_extra,
                }
            )
            return {'final_text': 'ok'}

    service, conversations = _service()
    service.ap.agent_service = _AgentService()
    conversation = await conversations.ensure('ws-1', kind='chat', title='测试')
    context = SimpleNamespace(workspace_uuid='ws-1')

    async def on_result(frame):
        return None

    result = await service._default_chat_runner(
        {
            'context': context,
            'agent_uuid': 'agent-1',
            'text': '你好',
            'conversation': conversation,
            'attachments': [{'artifact_id': 'art-1'}],
            'prompt_extra': '技能正文',
        },
        on_result,
    )
    assert result == {'final_text': 'ok'}
    assert calls[0]['agent_uuid'] == 'agent-1'
    assert calls[0]['payload']['conversation_id'] == conversation['uuid']
    assert calls[0]['payload']['artifact_ids'] == ['art-1']
    assert calls[0]['payload']['mock'] == {'unsupported_apis': ['send_message']}
    assert calls[0]['prompt_extra'] == '技能正文'
    assert calls[0]['on_result'] is on_result


def test_sse_is_valid_json_lines():
    line = sse({'type': 'text_delta', 'text': '你好', 'ts': 1})
    assert line.startswith('data: ')
    assert line.endswith('\n\n')
    import json

    assert json.loads(line[6:].strip())['text'] == '你好'


async def test_writing_branch_reads_session_materials():
    from kb_core import materials as kb_materials

    service, conversations = _service()
    sid = 'conv-writing-materials'
    conversations.rows[sid] = {
        'id': sid,
        'uuid': sid,
        'workspace_uuid': 'ws-1',
        'title': '写作资料测试',
        'kind': 'writing',
        'source': 'web',
        'agent_uuid': 'agent-1',
        'model_uuid': None,
        'material_sid': sid,
        'legacy': False,
        'read_only': False,
        'archived': False,
        'created_at': '2026-12-19T00:00:00+00:00',
        'updated_at': '2026-12-19T00:00:00+00:00',
        'meta': None,
    }
    conversations.messages[sid] = []
    kb_materials.add_text(sid, '会议纪要', '会话资料区里的独有素材：下周二开会。', archive=False)
    captured: dict[str, Any] = {}

    async def fake_writing(request, emit):
        captured.update(request)
        await emit({'type': 'text', 'text': '已生成。'})
        return {'final_text': '已生成。', 'run_id': 'write-mat'}

    service.writing_runner = fake_writing
    _armed_writing(conversations, sid, '写一份关于培训的通知')
    # 保留上面准备好的资料，不覆盖已写入的 meta；_armed_writing 只设写作准备状态。
    events = await _collect(service, '确认并开始写作', session_id=sid, prep_action='confirm')
    assert events[1]['kind'] == 'writing'
    assert any(
        '会话资料区里的独有素材' in str(item.get('text') or '')
        for item in captured.get('materials') or []
    )
    kb_materials.clear(sid)


async def test_writing_request_enters_interview_and_does_not_start_writer():
    service, _ = _service()
    writer_called = False

    async def fake_writing(request, emit):  # pragma: no cover - 不应被调用
        nonlocal writer_called
        writer_called = True
        return {'final_text': 'x'}

    async def fake_prep(conversation, text, **kwargs):
        yield {'type': 'progress', 'text': '需求访谈官正在整理本轮问题…'}
        yield {
            'type': 'result',
            'text': 'Q1 这份通知发给谁？推荐：各生产单位。',
            'prep': {'status': 'interviewing', 'round': 1, 'min_rounds': 2, 'max_rounds': 5, 'plan_ready': False},
        }

    service.writing_runner = fake_writing
    service.prep.run_message = fake_prep  # type: ignore[method-assign]
    events = await _collect(service, '写一份关于举办培训的通知')
    types = [event['type'] for event in events]
    assert events[1]['kind'] == 'writing'
    assert 'progress' in types
    assert any(event['type'] == 'writing_prep' and event['prep']['status'] == 'interviewing' for event in events)
    assert types[-1] == 'run_end' and events[-1]['status'] == 'completed'
    assert not writer_called


async def test_chat_stream_forwards_route_plan_event():
    service, _ = _service()
    plan = {
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'reason': '通知', 'confidence': 0.9}
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
    }

    async def fake_prep(conversation, text, **kwargs):
        yield {'type': 'route_plan', 'route_plan': plan}
        yield {'type': 'writing_prep', 'prep': {'status': 'planning', 'route_plan': plan}}
        yield {
            'type': 'result',
            'text': '方案已备好',
            'prep': {'status': 'awaiting_confirm', 'plan_ready': True, 'route_plan': plan},
        }

    service.prep.run_message = fake_prep  # type: ignore[method-assign]
    events = await _collect(service, '写一份通知')
    route_events = [event for event in events if event['type'] == 'route_plan']
    assert len(route_events) == 1
    assert route_events[0]['route_plan']['skills'][0]['id'] == 'gongwen'
    assert events[-1]['status'] == 'completed'


async def test_history_restores_route_plan_for_refresh():
    service, conversations = _service()
    _armed_writing(conversations, 'sid-history-route', '写一份通知')
    state = conversations.rows['sid-history-route']['meta']['writing_prep']
    plan = {
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'reason': '通知', 'confidence': 0.9}
        ],
        'source': 'rule',
    }
    state['route_plan'] = plan
    state['skills'] = ['gongwen']
    state['route_version'] = 'route-v2'
    history = await service.history('sid-history-route')
    assert 'writing_prep' not in (history['session'].get('meta') or {})
    assert history['prep']['route_plan'] == plan
    assert history['prep']['skills'] == ['gongwen']
    assert history['prep']['route_version'] == 'route-v2'


async def test_prep_route_api_adjusts_before_confirm_and_lists_options(monkeypatch):
    service, conversations = _service()
    _armed_writing(conversations, 'sid-route', '写一份通知')
    state = conversations.rows['sid-route']['meta']['writing_prep']
    state['need_brief'] = {
        'genre': {'id': 'gongwen', 'name': '通知'},
        'domains': [],
        'task': {'id': 'write', 'name': '写作'},
    }
    state['route_plan'] = {
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'reason': '通知', 'confidence': 0.9},
            {'id': 'writing-task', 'role': 'task', 'name': '写作', 'reason': '新写', 'confidence': 0.9},
        ]
    }
    calls: list[dict] = []

    class _Route:
        async def route(self, need_brief, **kwargs):
            calls.append({'need_brief': need_brief, **kwargs})
            return {
                'route_version': 'route-v2',
                'skills': [
                    {
                        'id': 'gongwen',
                        'role': 'writing',
                        'name': '公文写作',
                        'reason': '用户指定',
                        'confidence': 1.0,
                        'source': 'user',
                    }
                ],
                'source': 'user',
                'path': 'manual',
                'missing': [],
                'unbound': [],
                'conflicts': [],
                'needs_clarification': False,
                'fallback': {'used': False, 'reason': ''},
            }

        async def options(self):
            return [
                {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'enabled': True},
                {'id': 'shige', 'role': 'writing', 'name': '诗歌', 'enabled': False},
            ]

    service.route = _Route()
    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            return '{"title":"新方案","sections":[{"title":"通知缘由"}]}'
        if role == 'evidence':
            return '{"items":[],"gaps":[]}'
        raise AssertionError(role)

    monkeypatch.setattr(service.prep, '_call_agent', fake_agent)
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    options = await client.get('/api/chat/prep/route/options?session_id=sid-route')
    odata = await options.get_json()
    assert options.status_code == 200
    assert odata['options'][1]['enabled'] is False

    adjusted = await client.post(
        '/api/chat/prep/route',
        json={'session_id': 'sid-route', 'skills': ['gongwen']},
    )
    data = await adjusted.get_json()
    assert adjusted.status_code == 200
    assert data['prep']['route_plan']['source'] == 'user'
    assert data['prep']['skills'] == ['gongwen']
    assert calls[0]['allow_auto'] is False
    assert calls[0]['explicit'] == ['gongwen']
    assert conversations.rows['sid-route']['meta']['writing_prep']['route_plan']['path'] == 'manual'

    bad = await client.post(
        '/api/chat/prep/route',
        json={'session_id': 'sid-route', 'skills': 'gongwen'},
    )
    assert bad.status_code == 400
    missing = await client.post('/api/chat/prep/route', json={'skills': ['gongwen']})
    assert missing.status_code == 400


async def test_chat_stream_endpoint_accepts_skills_and_maps_legacy_skill():
    service, _ = _service()
    seen: list[dict[str, Any]] = []

    async def fake_events(*args, **kwargs):
        seen.append(dict(kwargs))
        yield {
            'type': 'run_end', 'run_id': '', 'status': 'completed',
            'reason': '', 'steps': 0, 'elapsed_ms': 0,
        }

    class _Route:
        def __init__(self):
            self.checked: list[list[str]] = []
            self.problems: list[str] = []

        async def validate_explicit(self, skills):
            self.checked.append(list(skills))
            return list(self.problems)

    service.stream_events = fake_events
    route = _Route()
    service.route = route
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()

    both = await client.post(
        '/api/chat/stream',
        json={'text': '写一份通知', 'skills': ['gongwen', 'writing-task'], 'skill': 'lunwen'},
    )
    assert both.status_code == 200
    await both.get_data()
    assert seen[-1]['skills'] == ['gongwen', 'writing-task']
    assert seen[-1]['skill'] == 'lunwen'
    assert route.checked == [['gongwen', 'writing-task']]

    legacy = await client.post('/api/chat/stream', json={'text': '写一份通知', 'skill': 'ppt'})
    assert legacy.status_code == 200
    await legacy.get_data()
    assert seen[-1]['skills'] is None
    assert seen[-1]['skill'] == 'ppt'
    assert route.checked == [['gongwen', 'writing-task']]

    defaulted = await client.post('/api/chat/stream', json={'text': '你好'})
    assert defaulted.status_code == 200
    await defaulted.get_data()
    assert seen[-1]['skills'] is None
    assert seen[-1]['skill'] == ''

    auto = await client.post(
        '/api/chat/stream', json={'text': '写一份通知', 'skills': [], 'skill': 'ppt'}
    )
    assert auto.status_code == 200
    await auto.get_data()
    assert seen[-1]['skills'] == []

    route.problems = ['用户指定的「ghost」不在当次可用于路由的绑定目录中']
    bad = await client.post('/api/chat/stream', json={'text': '写一份通知', 'skills': ['ghost']})
    assert bad.status_code == 400
    bad_data = await bad.get_json()
    assert 'ghost' in bad_data['error']
    assert len(seen) == 4

    wrong_type = await client.post('/api/chat/stream', json={'text': '写一份通知', 'skills': 'gongwen'})
    assert wrong_type.status_code == 400


async def test_stream_events_forwards_skills_to_prep_and_empty_means_auto():
    service, _ = _service()

    class _Route:
        async def validate_explicit(self, skills):
            return []

    service.route = _Route()
    captured: list[dict[str, Any]] = []

    async def fake_prep(conversation, text, **kwargs):
        captured.append(dict(kwargs))
        yield {
            'type': 'result',
            'text': '方案已备好',
            'prep': {
                'status': 'awaiting_confirm',
                'plan_ready': True,
                'requested_skills': kwargs.get('skills') or [],
            },
        }

    service.prep.run_message = fake_prep  # type: ignore[method-assign]
    await _collect(service, '写一份通知', skill='lunwen', skills=['gongwen', 'writing-task'])
    assert captured[-1]['skills'] == ['gongwen', 'writing-task']
    assert captured[-1]['skill'] == 'lunwen'

    await _collect(service, '写一份通知', skill='ppt')
    assert captured[-1]['skills'] is None
    assert captured[-1]['skill'] == 'ppt'

    await _collect(service, '写一份通知', skill='ppt', skills=[])
    assert captured[-1]['skills'] == []


async def test_writing_pipeline_persists_roles_and_outputs_for_history():
    service, conversations = _service()
    roles = ('draft', 'initial', 'detailed', 'revise', 'final')

    async def fake_writing(request, emit):
        for role in roles:
            await emit({'type': 'role_progress', 'role': role, 'state': 'started', 'label': role})
            await emit({'type': 'role_progress', 'role': role, 'state': 'completed', 'label': role})
        await emit({'type': 'text', 'text': '已生成。'})
        return {
            'final_text': '已生成。',
            'run_id': 'run-22f',
            'case_id': 'case-22f',
            'deliverables': {
                'docx': {
                    'name': '通知_定稿.docx',
                    'kind': 'docx',
                    'artifact_id': 'art-docx',
                    'path': '/tmp/通知_定稿.docx',
                    'size': 10,
                },
                'audit_xlsx': {
                    'name': '合规差异核查表.xlsx',
                    'kind': 'xlsx',
                    'artifact_id': 'art-xlsx',
                },
            },
        }

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-22f', '写一份通知')
    events = await _collect(
        service, '确认并开始写作', session_id='conv-22f', prep_action='confirm'
    )
    pipeline_events = [event for event in events if event['type'] == 'pipeline']
    assert pipeline_events
    latest = pipeline_events[-1]['pipeline']
    assert latest['status'] == 'completed'
    assert [item['state'] for item in latest['roles']] == ['completed'] * 8
    assert [item['artifact_id'] for item in latest['outputs']] == ['art-docx', 'art-xlsx']
    assert latest['outputs'][0]['label'] == '定稿（Word）'

    meta = conversations.rows['conv-22f']['meta']
    assert meta['writing_pipeline']['status'] == 'completed'
    assert meta['writing_pipeline']['outputs'][0]['artifact_id'] == 'art-docx'

    history = await service.history('conv-22f')
    assert history['pipeline']['status'] == 'completed'
    assert history['outputs'][1]['label'] == '合规差异核查表（Excel）'
    assert history['session']['id'] == 'conv-22f'


async def test_history_does_not_turn_old_files_into_current_after_switch_reset():
    service, conversations = _service()
    row = await conversations.ensure('ws-1', 'conv-switch-history', kind='writing', title='换包会话')
    state = {
        'prep_id': 'prep-switch',
        'status': 'awaiting_confirm',
        'version_no': 2,
        'body_written': False,
        'case_id': '',
        'outputs': [],
        'versions': [{'version': 1, 'outputs': [{'artifact_id': 'art-old', 'name': '旧稿.docx'}]}],
    }
    row['meta'] = {
        'writing_prep': state,
        'writing_pipeline': {
            'status': 'awaiting_confirm', 'case_id': '', 'outputs': [], 'task': 'write',
        },
    }

    async def reconcile(_session_id):
        return None

    service.prep = SimpleNamespace(
        reconcile_expired=reconcile,
        get_state=lambda conversation: conversation['meta']['writing_prep'],
        view=lambda value: dict(value or {}),
    )

    async def stale_legacy_outputs(_conversation_id):
        return [{
            'key': '', 'label': '', 'name': '旧稿.docx', 'kind': 'docx',
            'artifact_id': 'art-old', 'path': '/old.docx',
        }]

    service._legacy_outputs = stale_legacy_outputs  # type: ignore[method-assign]
    history = await service.history('conv-switch-history')

    assert history['outputs'] == []
    assert history['pipeline']['outputs'] == []
    assert history['prep']['version_no'] == 2


async def test_concurrent_writing_sse_rejects_stale_run_progress():
    """W-04：并发写作流属于不同 run；旧 run 的进度和交付物不能改当前 run。

    同一 run 内的多个角色进度仍由 _update_pipeline 的顺序读改写合并；但两个
    并发 SSE 启动的是两次 run，后者成为当前 run 后，前者迟到的 started /
    completed / 完成回写都必须被拒绝（run_id 不匹配）。
    """
    service, conversations = _service()
    _armed_writing(conversations, 'conv-46', '并发写作')
    gate = {'n': 0, 'ready': asyncio.Event()}

    async def fake_writing(request, emit):
        gate['n'] += 1
        if gate['n'] >= 2:
            gate['ready'].set()
        await asyncio.wait_for(gate['ready'].wait(), 2)
        own = request['text']
        role = 'draft' if own == 'A' else 'initial'
        await emit({'type': 'role_progress', 'role': role, 'state': 'started', 'label': role})
        await asyncio.sleep(0.08)
        await emit({'type': 'role_progress', 'role': role, 'state': 'completed', 'label': role})
        return {
            'final_text': f'完成 {own}',
            'run_id': own,
            'case_id': f'case-{own}',
            'outcome': 'completed',
            'deliverables': {
                'docx': {
                    'name': f'{own}.docx',
                    'kind': 'docx',
                    'artifact_id': f'art-{own}',
                }
            },
        }

    service.writing_runner = fake_writing
    execution = await service._execution_context()
    conversation = conversations.rows['conv-46']

    async def collect(stream):
        return [event async for event in stream]

    results = await asyncio.gather(
        collect(service._stream_writing(execution, conversation, 'A', [])),
        collect(service._stream_writing(execution, conversation, 'B', [])),
    )
    # W-53 / S-562：后被启动的 B 是当前 run，完成事件归 B；旧流 A 只收到
    # cancelled/superseded，不声明完成、不追加迟到助手消息。
    assert any(e['type'] == 'run_end' and e['status'] == 'completed' for e in results[1])
    assert any(
        e['type'] == 'run_end'
        and e['status'] == 'cancelled'
        and e.get('reason') == 'superseded'
        for e in results[0]
    )
    assert not any(e['type'] == 'run_end' and e['status'] == 'completed' for e in results[0])
    assistant_messages = [
        item for item in conversations.messages['conv-46'] if item['role'] == 'assistant'
    ]
    assert [item['content'] for item in assistant_messages] == ['完成 B']
    b_run_id = next(
        event['pipeline']['run_id']
        for event in results[1]
        if event['type'] == 'pipeline' and event['pipeline'].get('run_id')
    )
    pipeline = conversations.rows['conv-46']['meta']['writing_pipeline']
    states = {item['role']: item['state'] for item in pipeline['roles']}
    # B 启动后成为当前 run：B 的 initial 落库，A 的 draft 迟到事件被拒绝。
    assert pipeline['run_id'] == b_run_id
    assert states['draft'] == 'pending', states
    assert states['initial'] == 'completed', states
    # 只有 B 的 initial 落库，没有跑满全部角色，因此共享 pipeline 不能宣称 completed。
    assert pipeline['status'] == 'ended'
    assert pipeline['case_id'] == 'case-B'
    assert [item['artifact_id'] for item in pipeline['outputs']] == ['art-B']


async def test_writing_prep_stream_persists_pipeline_progress():
    service, conversations = _service()

    async def fake_prep(conversation, text, **kwargs):
        yield {
            'type': 'role_progress',
            'role': 'interview',
            'label': '需求访谈官',
            'state': 'started',
        }
        yield {
            'type': 'role_progress',
            'role': 'interview',
            'label': '需求访谈官',
            'state': 'waiting',
        }
        yield {
            'type': 'result',
            'text': 'Q1 这份通知发给谁？',
            'prep': {
                'status': 'interviewing',
                'round': 1,
                'min_rounds': 2,
                'max_rounds': 5,
                'plan_ready': False,
            },
        }

    service.prep.run_message = fake_prep  # type: ignore[method-assign]
    events = await _collect(service, '写一份关于举办培训的通知')
    pipeline_events = [event for event in events if event['type'] == 'pipeline']
    assert pipeline_events
    latest = pipeline_events[-1]['pipeline']
    assert latest['status'] == 'prepping'
    assert {item['role']: item['state'] for item in latest['roles']}['interview'] == 'waiting'
    assert any(
        event['type'] == 'role_progress' and event['state'] == 'waiting' for event in events
    )
    session_id = events[0]['session_id']
    meta = conversations.rows[session_id]['meta']
    assert meta['writing_pipeline']['roles'][0]['state'] == 'waiting'


async def test_writing_pipeline_marks_review_failure_instead_of_completed():
    service, conversations = _service()

    async def fake_writing(request, emit):
        for role in ('draft', 'initial', 'detailed', 'revise', 'final'):
            await emit({'type': 'role_progress', 'role': role, 'state': 'completed', 'label': role})
        await emit({'type': 'text', 'text': '终审未通过。'})
        return {
            'final_text': '终审未通过。',
            'run_id': 'run-failed',
            'case_id': 'case-failed',
            'outcome': 'failed',
            'deliverables': {
                'notice': {
                    'name': '未通过说明.md',
                    'kind': 'md',
                    'artifact_id': 'art-notice',
                }
            },
        }

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-failed', '写一份通知')
    events = await _collect(
        service, '确认并开始写作', session_id='conv-failed', prep_action='confirm'
    )
    latest = [event for event in events if event['type'] == 'pipeline'][-1]['pipeline']
    assert latest['status'] == 'failed'
    assert [item['state'] for item in latest['roles']] == ['completed'] * 8
    assert latest['outputs'][0]['label'] == '未通过说明（Markdown）'
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'failed'


async def test_writing_run_end_reports_error_outcome():
    service, conversations = _service()

    async def fake_writing(request, emit):
        await emit({'type': 'text', 'text': '运行出错。'})
        return {
            'final_text': '运行出错。',
            'run_id': 'run-error',
            'outcome': 'error',
        }

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-error', '写一份通知')
    events = await _collect(
        service, '确认并开始写作', session_id='conv-error', prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'error'


async def test_writing_readiness_failure_reopens_confirm_without_marking_written():
    service, conversations = _service()
    readiness = {
        'blocking': True,
        'title': '还不能开始写作',
        'summary': '缺写作工具',
        'issues': [
            {
                'kind': 'tool',
                'tool': 'demo_search',
                'message': '插件未启用',
                'fix': '去启用插件',
                'action': {
                    'label': '去插件与技能',
                    'url': '/?page=settings#agent_ext',
                    'target': '_parent',
                },
            }
        ],
    }

    async def fake_writing(request, emit):
        raise ProductWritingReadinessError('缺写作工具', readiness)

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-readiness', '写一份通知')
    events = await _collect(
        service, '确认并开始写作', session_id='conv-readiness', prep_action='confirm'
    )
    errors = [event for event in events if event['type'] == 'error']
    assert errors[-1]['code'] == 'writing_readiness'
    assert errors[-1]['readiness'] == readiness
    final_prep = [event for event in events if event['type'] == 'writing_prep'][-1]['prep']
    assert final_prep['status'] == 'awaiting_confirm'
    assert final_prep['plan_ready'] is True
    state = conversations.rows['conv-readiness']['meta']['writing_prep']
    assert state['status'] == 'awaiting_confirm'
    assert state['body_written'] is False
    assert '_confirm_retry' not in state
    latest = [event for event in events if event['type'] == 'pipeline'][-1]['pipeline']
    assert latest['status'] == 'awaiting_confirm'
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'error'


async def test_history_restores_need_brief_and_task_type_for_refresh():
    service, conversations = _service()
    _armed_writing(conversations, 'sid-need', '写一份通知')
    state = conversations.rows['sid-need']['meta']['writing_prep']
    state['task_type'] = 'revise'
    state['need_brief'] = {
        'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
        'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
        'task': {'id': 'revise', 'name': '修改'},
        'audience': '各生产单位',
        'format': 'docx',
        'constraints': ['引用安全生产法'],
    }
    history = await service.history('sid-need')
    assert history['prep']['task_type'] == 'revise'
    assert history['prep']['need_brief'] == state['need_brief']
    # 公开会话仍不暴露整份 writing_prep。
    assert 'writing_prep' not in (history['session'].get('meta') or {})


async def test_writing_confirm_emits_final_prep_before_run_end_and_remembers_body():
    service, conversations = _service()

    async def fake_writing(request, emit):
        await emit({'type': 'text', 'text': '成稿正文。'})
        return {'final_text': '成稿正文。', 'run_id': 'write-final', 'case_id': 'case-final'}

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-final-prep', '写一份通知')
    events = await _collect(
        service, '确认并开始写作', session_id='conv-final-prep', prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert events[-2]['type'] == 'writing_prep'
    final_prep = events[-2]['prep']
    assert final_prep['status'] == 'completed'
    assert final_prep['body_written'] is True
    assert final_prep['version_no'] == 1
    meta = conversations.rows['conv-final-prep']['meta']
    assert meta['writing_prep']['last_body'] == '成稿正文。'
    assert meta['writing_prep']['case_id'] == 'case-final'


async def test_stream_blocks_postwrite_skill_switch_until_confirmed():
    service, conversations = _service()
    sid = 'conv-switch-guard'
    _armed_writing(conversations, sid, '写一份通知')
    conversations.rows[sid]['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-guard',
            'status': 'completed',
            'confirmed_at': '2026-12-24 20:30:00',
            'body_written': True,
            'original_text': '写一份通知',
            'route_plan': {'route_version': 'route-v2', 'skills': []},
            'skills': ['gongwen', 'writing-task'],
            'requested_skills': ['gongwen', 'writing-task'],
            'version_no': 1,
            'versions': [],
            'switch_pending': None,
        }
    }
    with pytest.raises(ProductChatError, match='换技能'):
        await _collect(
            service,
            '再写一份通知',
            session_id=sid,
            skill='lunwen',
        )


async def test_chat_stream_returns_409_for_postwrite_skill_switch():
    service, conversations = _service()
    sid = 'conv-switch-http'
    _armed_writing(conversations, sid, '写一份通知')
    conversations.rows[sid]['meta'] = {
        'writing_prep': {
            'prep_id': 'prep-guard-http',
            'status': 'completed',
            'confirmed_at': '2026-12-24 20:30:00',
            'body_written': True,
            'original_text': '写一份通知',
            'route_plan': {'route_version': 'route-v2', 'skills': []},
            'skills': ['gongwen', 'writing-task'],
            'requested_skills': ['gongwen', 'writing-task'],
            'version_no': 1,
            'versions': [],
            'switch_pending': None,
        }
    }
    app = Quart(__name__)
    service.register_routes(app)
    client = app.test_client()
    response = await client.post(
        '/api/chat/stream',
        json={'session_id': sid, 'text': '再写一份通知', 'skill': 'lunwen'},
    )
    data = await response.get_json()
    assert response.status_code == 409
    assert data['code'] == 'switch_required'
    assert '换技能' in data['error']


async def test_confirm_passes_kept_draft_to_writing_runner():
    service, conversations = _service()
    captured: dict[str, Any] = {}

    async def fake_writing(request, emit):
        captured.update(request.get('prep') or {})
        await emit({'type': 'text', 'text': '新版正文。'})
        return {'final_text': '新版正文。', 'run_id': 'write-keep', 'case_id': 'case-keep'}

    service.writing_runner = fake_writing
    _armed_writing(conversations, 'conv-keep', '写一份通知')
    state = conversations.rows['conv-keep']['meta']['writing_prep']
    state['base_draft'] = '用户要求保留的已写内容。'
    state['base_draft_version'] = 1
    events = await _collect(
        service, '保留已写继续', session_id='conv-keep', prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert captured['base_draft'] == '用户要求保留的已写内容。'


async def test_confirm_finish_is_bound_to_own_confirmed_run_not_first_pipeline_event(monkeypatch):
    """W-53 / S-562：旧确认流不能把当前新 run 的 pipeline 事件当成自己的 run_id。"""

    service, conversations = _service()
    _armed_writing(conversations, 'conv-run-owner', '写一份通知')

    async def fake_stream(execution, conversation, text, attachments, **kwargs):
        # 模拟 prep.confirm 已落库旧 run X，但尚未开始就被新 run Y 取代。
        meta = conversations.rows['conv-run-owner']['meta']
        state = meta['writing_prep']
        old_run = str(state.get('run_id') or '')
        new_run = 'run-new-owner'
        state['run_id'] = new_run
        state['status'] = 'writing'
        state['body_written'] = True
        state['last_body'] = '新 run 的正文，旧流不得覆盖。'
        meta['writing_pipeline'] = {
            'run_id': new_run,
            'status': 'writing',
            'roles': [],
            'outputs': [],
            'case_id': '',
        }
        assert old_run and old_run != new_run
        yield {'type': 'pipeline', 'pipeline': dict(meta['writing_pipeline'])}

    monkeypatch.setattr(service, '_stream_writing', fake_stream)

    events = await _collect(
        service, '确认并开始写作', session_id='conv-run-owner', prep_action='confirm'
    )

    state = conversations.rows['conv-run-owner']['meta']['writing_prep']
    assert state['run_id'] == 'run-new-owner'
    assert state['status'] == 'writing'
    assert state['last_body'] == '新 run 的正文，旧流不得覆盖。'
    pipeline = conversations.rows['conv-run-owner']['meta']['writing_pipeline']
    assert pipeline['run_id'] == 'run-new-owner'
    assert pipeline['status'] == 'writing'
    assert not any(
        event.get('type') == 'writing_prep'
        and str((event.get('prep') or {}).get('status') or '') == 'awaiting_confirm'
        for event in events
    )


async def test_stale_direct_writing_result_does_not_append_late_assistant_message():
    """W-53 / S-562：直接写作旧流迟到的结果不能追加助手消息或改写当前 pipeline。"""

    service, conversations = _service()
    _armed_writing(conversations, 'conv-late-direct', '直接写作')
    proceed = asyncio.Event()

    async def fake_writing(request, emit):
        own = request['text']
        if own == 'A':
            await asyncio.wait_for(proceed.wait(), 2)
        else:
            proceed.set()
            await asyncio.sleep(0.05)
        await emit({'type': 'role_progress', 'role': 'draft', 'label': 'draft', 'state': 'completed'})
        return {
            'final_text': f'完成 {own}',
            'run_id': own,
            'case_id': f'case-{own}',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': f'{own}.docx', 'kind': 'docx', 'artifact_id': f'art-{own}'}
            },
        }

    service.writing_runner = fake_writing
    execution = await service._execution_context()
    conversation = conversations.rows['conv-late-direct']

    async def collect(stream):
        return [event async for event in stream]

    results = await asyncio.gather(
        collect(service._stream_writing(execution, conversation, 'A', [])),
        collect(service._stream_writing(execution, conversation, 'B', [])),
    )

    messages = conversations.messages['conv-late-direct']
    assistant_messages = [m for m in messages if m['role'] == 'assistant']
    assert [m['content'] for m in assistant_messages] == ['完成 B']
    assert any(
        event.get('type') == 'run_end' and event.get('status') == 'cancelled'
        for event in results[0]
    )
    pipeline = conversations.rows['conv-late-direct']['meta']['writing_pipeline']
    assert [item['artifact_id'] for item in pipeline['outputs']] == ['art-B']
    assert pipeline['run_id'] != ''


async def test_result_append_guard_rejects_late_assistant_message_after_run_takeover():
    """W-53 / S-562 第 3 条：复核通过→追加前新 run 抢占时，会话层 guard 拒绝迟到消息。"""

    service, conversations = _service()
    sid = 'conv-guard-race'
    _armed_writing(conversations, sid, '写一份通知')
    meta = conversations.rows[sid]['meta']
    meta['writing_prep'].update({'status': 'writing', 'run_id': 'run-old'})
    meta['writing_pipeline'] = {
        'run_id': 'run-old',
        'status': 'writing',
        'roles': [],
        'outputs': [],
        'case_id': '',
    }

    original_append = conversations.append_message
    raced = {'n': 0}

    async def racing_append(workspace_uuid, conversation_uuid, **kwargs):
        # 模拟 _result_run_is_current 通过之后、append 真正落库之前，新 run 接管。
        if kwargs.get('role') == 'assistant' and not raced['n']:
            raced['n'] += 1
            row = conversations.rows[conversation_uuid]
            row['meta']['writing_prep'].update(
                {
                    'run_id': 'run-new',
                    'status': 'writing',
                    'last_body': '新 run 正文。',
                }
            )
            row['meta']['writing_pipeline'] = {
                'run_id': 'run-new',
                'status': 'writing',
                'roles': [],
                'outputs': [],
                'case_id': '',
            }
        return await original_append(workspace_uuid, conversation_uuid, **kwargs)

    conversations.append_message = racing_append

    async def fake_writing(request, emit):
        await emit({'type': 'text', 'text': '旧 run 正文。'})
        return {
            'final_text': '旧 run 正文。',
            'run_id': 'run-old',
            'case_id': 'case-old',
            'outcome': 'completed',
            'deliverables': {
                'docx': {'name': 'old.docx', 'kind': 'docx', 'artifact_id': 'art-old'}
            },
        }

    service.writing_runner = fake_writing
    execution = await service._execution_context()
    conversation = conversations.rows[sid]
    events = [
        event
        async for event in service._stream_writing(
            execution,
            conversation,
            '写一份通知',
            [],
            prep=dict(meta['writing_prep']),
            append_user=False,
            run_id='run-old',
        )
    ]
    assert raced['n'] == 1
    assert not any(m['role'] == 'assistant' for m in conversations.messages[sid])
    assert not any(
        event.get('type') == 'run_end'
        and event.get('status') == 'completed'
        and event.get('run_id') == 'run-old'
        for event in events
    )
    assert any(
        event.get('type') == 'run_end'
        and event.get('status') == 'cancelled'
        and event.get('reason') == 'superseded'
        for event in events
    )
    fresh_meta = conversations.rows[sid]['meta']
    assert fresh_meta['writing_prep']['run_id'] == 'run-new'
    assert fresh_meta['writing_prep']['last_body'] == '新 run 正文。'
    assert fresh_meta['writing_pipeline']['run_id'] == 'run-new'
