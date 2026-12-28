"""W-08 / S-512：成稿前失败不置 body_written，版本只取明确正文。

覆盖：
- A 确认后普通异常/`writing_not_ready` 在产出前失败：回 awaiting_confirm、
  body_written=False、route_plan 解冻、可重试，重试成功只交付一次；
- B 失败后新请求/旧会话归档：不把确认卡 assistant 文本存为版本正文，
  真正已有的旧版本正文、version_no、versions 不丢；
- C finish 只在非空正文/有效交付物/有效 case draft 时置 body_written，
  纯空白不算；非 write 任务失败保留上一版正文；
- D has_written_body 与 finish 同口径，旧会话（无 body_written 字段）兼容；
- E _body_for_version 只取 last_body 与有效 case draft，不取 assistant 对话；
- F finish 重复/迟到失败不把已完成正文倒退；旧版 bug 失败态不再被当成已写。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepService,
)

CONV = 'conv-w08'
CONFIRM_CARD = (
    '【方案已备好，确认后写正文】\n方案标题：冬季安全生产培训通知\n'
    '点下方「确认并开始写作」开始；要改直接回复。'
)


class _Workspace:
    async def get_local_execution_binding(self):
        return SimpleNamespace(workspace_uuid='ws-1', placement_generation=1)


class _Conversations:
    """与 test_webchat 同形态的内存会话库：只读改写 meta，保留其余键。"""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: dict[str, list[dict]] = {}

    def add(self, sid: str, state: dict, *, pipeline: dict | None = None, messages=None) -> dict:
        meta = {'writing_prep': state}
        if pipeline is not None:
            meta['writing_pipeline'] = pipeline
        row = {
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
            'meta': meta,
        }
        self.rows[sid] = row
        self.messages[sid] = list(messages or [])
        return row

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        conversation_uuid = conversation_uuid or f'conv-{len(self.rows) + 1}'
        if conversation_uuid in self.rows:
            return self.rows[conversation_uuid]
        return self.add(conversation_uuid, _state())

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

    async def list_messages(self, workspace_uuid, conversation_uuid, *, limit=200):
        return list(self.messages.get(conversation_uuid, []))[-limit:]

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        item = {
            'role': kwargs.get('role'),
            'content': kwargs.get('content'),
            'metadata': kwargs.get('metadata') or {},
        }
        self.messages.setdefault(conversation_uuid, []).append(item)
        return item


def _service():
    conversations = _Conversations()
    service = ProductWebChatService(
        SimpleNamespace(workspace_service=_Workspace()),
        router=ProductRouter(),
        conversations=conversations,
    )
    service.local_account_uuid = 'acct-1'
    # 单测不触碰真实技能目录/模型；路由置空走确定性兜底。
    service.prep.skill_preloader = None
    service.route = None

    async def _no_materials(conversation, materials):
        return ''

    service.prep._material_block = _no_materials
    return service, conversations


def _state(
    *,
    text: str = '写一份冬季安全生产培训通知',
    status: str = 'awaiting_confirm',
    body_written: bool = False,
    last_body: str = '',
    case_id: str = '',
    outputs=None,
    versions=None,
    version_no: int = 1,
    confirmed_at: str = '',
    route_plan=None,
    include_body_flag: bool = True,
):
    state = {
        'prep_id': 'prep-w08',
        'status': status,
        'created_at': '2026-12-25 20:00:00',
        'original_text': text,
        'attachments': [],
        'model_uuid': '',
        'skill': '',
        'requested_skills': [],
        'profile_id': '',
        'answer_rounds': 2,
        'min_rounds': 2,
        'max_rounds': 5,
        'brief': {'task': text},
        'plan': {'title': '冬季安全生产培训通知', 'sections': [{'title': '培训安排'}]},
        'evidence': {'items': [], 'gaps': []},
        'plan_text': CONFIRM_CARD,
        'task_type': 'write',
        'route_plan': route_plan
        if route_plan is not None
        else {'skills': [], 'frozen': False},
        'skills': [],
        'route_version': '',
        'version_no': version_no,
        'versions': list(versions or []),
        'last_body': last_body,
        'case_id': case_id,
        'outputs': list(outputs or []),
        'confirmed_at': confirmed_at,
        'finished_at': '',
        'switch_pending': None,
    }
    if include_body_flag:
        state['body_written'] = body_written
    return state


def _meta(conversations, sid: str) -> dict:
    return conversations.rows[sid]['meta']


def _prep(conversations, sid: str) -> dict:
    return _meta(conversations, sid)['writing_prep']


async def _collect(service, text: str, **kwargs) -> list[dict]:
    return [event async for event in service.stream_events(text, **kwargs)]


def _good_runner(text: str = '成稿正文。', case_id: str = 'case-w08'):
    async def runner(request, emit):
        await emit({'type': 'text', 'text': text})
        return {
            'final_text': text,
            'run_id': 'run-w08',
            'case_id': case_id,
            'outcome': 'completed',
            'deliverables': {
                'docx': {
                    'name': '冬季安全生产培训通知.docx',
                    'kind': 'docx',
                    'artifact_id': 'art-w08',
                }
            },
        }

    return runner


class _CaseStore:
    def __init__(self, cases):
        self.cases = cases

    def get(self, case_id):
        return self.cases[case_id]


# --------------------------------------------------------------------------- A


async def test_confirm_exception_before_content_reopens_and_retry_succeeds():
    service, conversations = _service()
    conversations.add(CONV, _state())
    calls = 0

    async def broken(request, emit):
        nonlocal calls
        calls += 1
        raise RuntimeError('模型在成稿前失败')

    service.writing_runner = broken
    for _ in range(2):
        events = await _collect(
            service, '确认并开始写作', session_id=CONV, prep_action='confirm'
        )
        assert events[-1]['type'] == 'run_end'
        assert events[-1]['status'] == 'error'
        errors = [event for event in events if event['type'] == 'error']
        assert errors and errors[-1]['code'] == 'exception'
        state = _prep(conversations, CONV)
        assert state['status'] == 'awaiting_confirm'
        assert state['body_written'] is False
        assert ProductWritingPrepService.has_written_body(state) is False
        assert state['confirmed_at'] == ''
        assert state['finished_at'] == ''
        assert state['last_body'] == ''
        assert state['case_id'] == ''
        assert state['route_plan']['frozen'] is False
        assert 'frozen_at' not in state['route_plan']
        assert '_confirm_retry' not in state
        # 本次 run 的 pipeline 同步回确认态，不能停在 failed 挡住重试。
        assert _meta(conversations, CONV)['writing_pipeline']['status'] == 'awaiting_confirm'
        # 确认卡/失败都不生成 assistant 成稿消息。
        assert [m['role'] for m in conversations.messages[CONV]] == ['user'] * (calls)
    assert calls == 2

    service.writing_runner = _good_runner()
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'completed'
    state = _prep(conversations, CONV)
    assert state['status'] == 'completed'
    assert state['body_written'] is True
    assert state['last_body'] == '成稿正文。'
    assert state['versions'] == []
    assert state['version_no'] == 1
    assert ProductWritingPrepService.has_written_body(state) is True

    # finish 重复/迟到失败不得把已完成正文退回去。
    late = await service.prep.finish(
        CONV, status='failed', error='late duplicate', body='', pipeline={}
    )
    assert late is not None
    assert late['status'] == 'completed'
    assert late['body_written'] is True
    assert late['last_body'] == '成稿正文。'


async def test_writing_not_ready_before_content_reopens_without_stale_pipeline():
    service, conversations = _service()
    stale_pipeline = {
        'run_id': 'old-run',
        'status': 'completed',
        'case_id': 'case-old',
        'outputs': [{'name': '旧稿.docx', 'artifact_id': 'art-old', 'kind': 'docx'}],
        'roles': [],
    }
    state = _state()
    state['versions'] = [{'version': 1, 'body': '旧版正文。', 'case_id': 'case-old'}]
    state['version_no'] = 2
    conversations.add(
        CONV,
        state,
        pipeline=stale_pipeline,
        messages=[{'role': 'assistant', 'content': CONFIRM_CARD}],
    )
    service.writing_runner = None
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    errors = [event for event in events if event['type'] == 'error']
    assert errors and errors[-1]['code'] == 'writing_not_ready'
    state = _prep(conversations, CONV)
    assert state['status'] == 'awaiting_confirm'
    assert state['body_written'] is False
    assert ProductWritingPrepService.has_written_body(state) is False
    # 不能把旧 pipeline 的 case_id/outputs 挪用到本轮；旧版本历史原样保留。
    assert state['last_body'] == ''
    assert state['case_id'] == ''
    assert state['outputs'] == []
    assert state['version_no'] == 2
    assert state['versions'][0]['body'] == '旧版正文。'
    assert '【方案已备好' not in state['last_body']
    assert all('【方案已备好' not in str(row.get('body') or '') for row in state['versions'])


# --------------------------------------------------------------------------- B


async def test_failed_confirm_keeps_old_version_and_new_request_never_archives_confirm_card():
    service, conversations = _service()
    old_version = {
        'version': 1,
        'created_at': '2026-12-25 19:00:00',
        'archived_at': '2026-12-25 20:00:00',
        'archived_reason': 'switch_rewrite',
        'status': 'completed',
        'body': '真正的旧版正文。',
        'case_id': 'case-old',
        'outputs': [{'name': '旧稿.docx', 'artifact_id': 'art-old', 'kind': 'docx'}],
        'route_plan': {'skills': []},
        'skills': ['gongwen'],
    }
    state = _state(
        versions=[old_version],
        version_no=2,
        route_plan={
            'skills': [{'id': 'lunwen', 'role': 'writing', 'name': '论文与研究报告'}],
            'frozen': False,
        },
    )
    state['skills'] = ['lunwen']
    state['requested_skills'] = ['lunwen']
    conversations.add(
        CONV,
        state,
        messages=[
            {'role': 'assistant', 'content': CONFIRM_CARD},
            {'role': 'user', 'content': '确认并开始写作'},
        ],
    )

    async def broken(request, emit):
        raise RuntimeError('成稿前失败')

    service.writing_runner = broken
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'error'
    failed = _prep(conversations, CONV)
    assert failed['status'] == 'awaiting_confirm'
    assert failed['body_written'] is False
    assert failed['version_no'] == 2
    assert len(failed['versions']) == 1
    assert failed['versions'][0]['body'] == '真正的旧版正文。'
    assert failed['last_body'] == ''

    # 失败后再次发新请求：走确认中的访谈轮，不归档、不丢旧版本、不把确认卡存为正文。
    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            return json.dumps(
                {'title': '冬季安全生产培训通知', 'sections': [{'title': '培训安排'}]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)
        assert role == 'interview'
        payload = {
            'ready': True,
            'frontier': [],
            'brief': {'task': '写一份冬季安全生产培训通知', 'audience': '各生产单位'},
        }
        return '需求已确认。\n' + STATE_SENTINEL + '\n' + json.dumps(
            payload, ensure_ascii=False
        )

    service.prep._call_agent = fake_agent  # type: ignore[method-assign]
    events = await _collect(service, '补一句：引用安全生产法', session_id=CONV)
    assert events[-1]['type'] == 'run_end'
    after_request = _prep(conversations, CONV)
    assert after_request['version_no'] == 2
    assert len(after_request['versions']) == 1
    assert after_request['versions'][0]['body'] == '真正的旧版正文。'
    assert ProductWritingPrepService.has_written_body(after_request) is False
    assert after_request['status'] == 'awaiting_confirm'
    dumped = json.dumps(after_request.get('versions') or [], ensure_ascii=False)
    assert '【方案已备好' not in dumped
    assistant_texts = [
        m['content'] for m in conversations.messages[CONV] if m['role'] == 'assistant'
    ]
    assert any('【方案已备好' in str(text) for text in assistant_texts)
    assert not any('【方案已备好' in str(v.get('body') or '') for v in after_request['versions'])

    # 之后重新确认并成功交付：新正文进 last_body，旧版仍保留真实正文，版本号不倒退。
    service.writing_runner = _good_runner('新版正文。', 'case-new')
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'completed'
    done = _prep(conversations, CONV)
    assert done['status'] == 'completed'
    assert done['body_written'] is True
    assert done['last_body'] == '新版正文。'
    assert done['version_no'] == 2
    assert len(done['versions']) == 1
    assert done['versions'][0]['body'] == '真正的旧版正文。'


# --------------------------------------------------------------------------- C


async def test_finish_body_written_requires_explicit_content():
    service, conversations = _service()
    prep = service.prep

    def seed(state):
        conversations.add(CONV, state)
        return state

    # 1) 纯空白正文不算成功正文。
    seed(_state(status='writing', confirmed_at='2026-12-25 21:00:00'))
    blank = await prep.finish(
        CONV, status='completed', body='   \n\t ', pipeline={'outputs': []}
    )
    assert blank['status'] == 'completed'
    assert blank['body_written'] is False
    assert blank['last_body'] == ''

    # 2) 只有有效交付物也算写成（正文可空，版本正文只取明确正文，不取确认卡）。
    seed(_state(status='writing', confirmed_at='2026-12-25 21:00:00'))
    outs = await prep.finish(
        CONV,
        status='completed',
        body='',
        pipeline={
            'outputs': [
                {
                    'key': 'docx',
                    'name': '定稿.docx',
                    'kind': 'docx',
                    'artifact_id': 'art-1',
                    'path': '/tmp/定稿.docx',
                }
            ]
        },
    )
    assert outs['body_written'] is True
    assert outs['outputs'][0]['artifact_id'] == 'art-1'
    assert outs['last_body'] == ''
    assert ProductWritingPrepService.has_written_body(outs) is True

    # 3) 空白/无效交付物不算写成。
    seed(_state(status='writing', confirmed_at='2026-12-25 21:00:00'))
    empty_outs = await prep.finish(
        CONV,
        status='completed',
        body='',
        pipeline={'outputs': [{'key': 'docx', 'name': ' ', 'artifact_id': '', 'path': ''}]},
    )
    assert empty_outs['body_written'] is False

    # 4) 失败但已产出有效 case draft：保留失败状态并记为已写，正文取 draft。
    service.writing.cases = _CaseStore(
        {'case-draft': {'draft': {'text': '真正写出来的草稿正文。'}}}
    )
    seed(_state(status='writing', confirmed_at='2026-12-25 21:00:00'))
    drafted = await prep.finish(
        CONV,
        status='failed',
        error='终审未过',
        body='',
        pipeline={'case_id': 'case-draft', 'outputs': []},
    )
    assert drafted['status'] == 'failed'
    assert drafted['body_written'] is True
    assert drafted['last_body'] == '真正写出来的草稿正文。'
    assert drafted['case_id'] == 'case-draft'

    # 5) case draft 只有空白：不算正文，成稿前失败回退确认卡。
    service.writing.cases = _CaseStore({'case-blank': {'draft': {'text': '  \n '}}})
    seed(_state(status='writing', confirmed_at='2026-12-25 21:00:00'))
    blank_draft = await prep.finish(
        CONV,
        status='failed',
        body='',
        pipeline={'case_id': 'case-blank', 'outputs': []},
    )
    assert blank_draft['status'] == 'awaiting_confirm'
    assert blank_draft['body_written'] is False
    assert blank_draft['last_body'] == ''

    # 6) 旧版 bug：无产出失败但 confirmed_at 存在 → 不再置 body_written。
    seed(
        _state(
            status='writing',
            confirmed_at='2026-12-25 21:00:00',
            include_body_flag=False,
        )
    )
    legacy_failed = await prep.finish(CONV, status='failed', body='', pipeline={})
    assert legacy_failed['body_written'] is False
    assert legacy_failed['status'] == 'awaiting_confirm'


# --------------------------------------------------------------------------- D


def test_has_written_body_uses_content_and_heals_legacy_failed_state():
    has = ProductWritingPrepService.has_written_body
    # 旧口径：completed/failed + confirmed_at 即已写 → 现在不再成立。
    assert has({'status': 'completed', 'confirmed_at': '2026-12-25 21:00:00'}) is False
    assert has({'status': 'failed', 'confirmed_at': '2026-12-25 21:00:00'}) is False
    # 审计复现的旧失败态（flag=True 但无正文/case/交付物）：不再当真。
    assert (
        has(
            {
                'status': 'failed',
                'confirmed_at': '2026-12-25 21:00:00',
                'body_written': True,
                'last_body': '',
                'case_id': '',
                'outputs': [],
            }
        )
        is False
    )
    # 真正已有正文的失败：仍算已写（旧会话无 body_written 字段也兼容）。
    assert has({'status': 'failed', 'last_body': '真正正文。', 'case_id': ''}) is True
    assert (
        has({'status': 'completed', 'body_written': True, 'last_body': '旧版正文。'}) is True
    )
    # 有效交付物也算。
    assert (
        has(
            {
                'status': 'completed',
                'body_written': False,
                'outputs': [{'name': '定稿.docx', 'artifact_id': 'art-1'}],
            }
        )
        is True
    )
    # 空白 outputs / 仅有 base_draft 的下一版确认卡不算当前版本已写。
    assert (
        has(
            {
                'status': 'awaiting_confirm',
                'body_written': False,
                'base_draft': '保留用于下一版的旧正文。',
                'outputs': [{'name': ' ', 'artifact_id': '', 'path': ''}],
            }
        )
        is False
    )
    # 旧版 completed flag-only 会话保持兼容（既有会话不因缺少 last_body 被降级）。
    assert has({'status': 'completed', 'body_written': True, 'outputs': []}) is True


# --------------------------------------------------------------------------- E


async def test_body_for_version_never_falls_back_to_assistant_transcript():
    service, conversations = _service()
    prep = service.prep
    conversations.add(
        CONV,
        _state(status='completed', last_body=''),
        messages=[
            {'role': 'user', 'content': '确认并开始写作'},
            {'role': 'assistant', 'content': CONFIRM_CARD},
        ],
    )
    conv = conversations.rows[CONV]
    state = _prep(conversations, CONV)
    assert await prep._body_for_version(state, conv) == ''

    # 明确正文优先，且不受后续 assistant 确认卡影响。
    with_body = dict(state, last_body='明确正文。')
    assert await prep._body_for_version(with_body, conv) == '明确正文。'

    # case draft 是明确正文；纯空白 case draft 回退为空，绝不取确认卡。
    service.writing.cases = _CaseStore({'case-ok': {'draft': {'text': 'case 草稿正文。'}}})
    assert (
        await prep._body_for_version(dict(state, case_id='case-ok'), conv)
        == 'case 草稿正文。'
    )
    service.writing.cases = _CaseStore({'case-blank': {'draft': {'text': '   '}}})
    assert await prep._body_for_version(dict(state, case_id='case-blank'), conv) == ''
    # pipeline case_id 也可以作为明确来源（兼容旧调用）。
    assert (
        await prep._body_for_version(
            dict(state, case_id=''), {**conv, 'meta': {'writing_pipeline': {'case_id': 'case-ok'}}}
        )
        == ''
    )


# --------------------------------------------------------------------------- F


async def test_finish_repeat_does_not_regress_written_body_or_completed_status():
    service, conversations = _service()
    prep = service.prep
    row = conversations.add(
        CONV,
        _state(
            status='completed',
            body_written=True,
            last_body='真正的正文。',
            confirmed_at='2026-12-25 21:00:00',
            outputs=[{'name': '定稿.docx', 'artifact_id': 'art-1'}],
        ),
    )
    assert row
    repeated = await prep.finish(CONV, status='failed', error='late', body='', pipeline={})
    assert repeated['status'] == 'completed'
    assert repeated['body_written'] is True
    assert repeated['last_body'] == '真正的正文。'
    assert repeated['outputs'][0]['artifact_id'] == 'art-1'

    repeated = await prep.finish(CONV, status='completed', body='', pipeline={})
    assert repeated['status'] == 'completed'
    assert repeated['body_written'] is True
    assert repeated['last_body'] == '真正的正文。'

    # 已失败且有真实正文的状态：重复 finish(failed, body='') 不丢正文/不把 body_written 退回。
    conversations.add(
        CONV,
        _state(
            status='failed',
            body_written=True,
            last_body='上一版真实正文。',
            confirmed_at='2026-12-25 21:00:00',
        ),
    )
    again = await prep.finish(CONV, status='failed', body='', pipeline={})
    assert again['status'] == 'failed'
    assert again['body_written'] is True
    assert again['last_body'] == '上一版真实正文。'


async def test_legacy_awaiting_confirm_with_real_old_body_is_not_lost_on_prewrite_failure():
    service, conversations = _service()
    # 旧会话没有 body_written 字段，但已有真实正文；确认后成稿前失败不得退成确认卡。
    state = _state(
        status='awaiting_confirm',
        last_body='旧版真正正文。',
        confirmed_at='2026-12-25 20:30:00',
        include_body_flag=False,
    )
    conversations.add(
        CONV, state, messages=[{'role': 'assistant', 'content': CONFIRM_CARD}]
    )

    async def broken(request, emit):
        raise RuntimeError('成稿前失败')

    service.writing_runner = broken
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'error'
    after = _prep(conversations, CONV)
    assert after['status'] == 'awaiting_confirm'
    assert after['last_body'] == '旧版真正正文。'
    assert after['body_written'] is True
    assert ProductWritingPrepService.has_written_body(after) is True


async def test_legacy_bug_failed_state_is_not_written_and_new_request_does_not_archive_card():
    service, conversations = _service()
    # 审计复现修复前遗留：status=failed、body_written=True、last_body=''、case_id=''。
    state = _state(
        status='failed',
        body_written=True,
        last_body='',
        case_id='',
        confirmed_at='2026-12-25 21:00:00',
        versions=[
            {
                'version': 1,
                'body': '真正的旧版正文。',
                'status': 'completed',
                'case_id': 'case-old',
            }
        ],
        version_no=2,
    )
    conversations.add(
        CONV,
        state,
        messages=[
            {'role': 'assistant', 'content': CONFIRM_CARD},
            {'role': 'user', 'content': '确认并开始写作'},
        ],
    )
    assert ProductWritingPrepService.has_written_body(state) is False

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'interview'
        payload = {
            'ready': False,
            'frontier': ['读者'],
            'brief': {'task': '写一份冬季安全生产培训通知'},
        }
        return '这份通知发给谁？\n' + STATE_SENTINEL + '\n' + json.dumps(
            payload, ensure_ascii=False
        )

    service.prep._call_agent = fake_agent  # type: ignore[method-assign]
    events = await _collect(service, '再写一份通知', session_id=CONV)
    assert events[-1]['type'] == 'run_end'
    after = _prep(conversations, CONV)
    assert after['status'] == 'interviewing'
    assert after['version_no'] == 2
    assert len(after['versions']) == 1
    assert after['versions'][0]['body'] == '真正的旧版正文。'
    assert after['body_written'] is False
    assert '【方案已备好' not in json.dumps(after, ensure_ascii=False)


async def test_repeated_confirm_failure_does_not_treat_old_case_draft_as_new_output():
    """旧会话 awaiting_confirm 保留真实 last_body+case_id：成稿前失败不得被旧 case 当成新产出。"""

    service, conversations = _service()
    service.writing.cases = _CaseStore(
        {'case-old': {'draft': {'text': '旧版真正正文。'}, 'task_type': 'write'}}
    )
    old_version = {
        'version': 1,
        'body': '更早一版正文。',
        'status': 'completed',
        'case_id': 'case-earlier',
    }
    state = _state(
        status='awaiting_confirm',
        body_written=True,
        last_body='旧版真正正文。',
        case_id='case-old',
        outputs=[{'name': '旧稿.docx', 'artifact_id': 'art-old', 'kind': 'docx'}],
        versions=[old_version],
        version_no=2,
        confirmed_at='2026-12-25 20:30:00',
    )
    conversations.add(
        CONV,
        state,
        messages=[
            {'role': 'assistant', 'content': CONFIRM_CARD},
            {'role': 'user', 'content': '确认并开始写作'},
        ],
    )

    async def broken(request, emit):
        raise RuntimeError('第一轮成稿前失败')

    service.writing_runner = broken
    for _ in range(2):
        events = await _collect(
            service, '确认并开始写作', session_id=CONV, prep_action='confirm'
        )
        assert events[-1]['type'] == 'run_end'
        assert events[-1]['status'] == 'error'
        after = _prep(conversations, CONV)
        # 旧 case draft 不是本轮产出：仍要回确认卡且保留真实旧正文/交付物/版本。
        assert after['status'] == 'awaiting_confirm'
        assert after['body_written'] is True
        assert after['last_body'] == '旧版真正正文。'
        assert after['case_id'] == 'case-old'
        assert after['outputs'][0]['artifact_id'] == 'art-old'
        assert after['version_no'] == 2
        assert after['versions'][0]['body'] == '更早一版正文。'
        assert after['route_plan']['frozen'] is False
        assert '_confirm_retry' not in after
        assert ProductWritingPrepService.has_written_body(after) is True

    # 两轮失败后仍可再次确认并正常交付；旧版本历史保留，不把旧正文误当新稿。
    service.writing_runner = _good_runner('新版正文。', 'case-new')
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm'
    )
    assert events[-1]['status'] == 'completed'
    done = _prep(conversations, CONV)
    assert done['status'] == 'completed'
    assert done['body_written'] is True
    assert done['last_body'] == '新版正文。'
    assert done['case_id'] == 'case-new'
    assert done['version_no'] == 2
    assert done['versions'][0]['body'] == '更早一版正文。'


# --------------------------------------------------------------------------- G


async def test_confirm_in_auto_skill_mode_accepts_empty_skills_but_manual_mismatch_is_rejected():
    """S-716：自动技能模式前端固定发 skills: []，确认不能因此被拒（2.0.72 线上复现）。"""
    service, conversations = _service()
    state = _state(status='awaiting_confirm')
    state['skills'] = ['fangan']
    state['requested_skills'] = ['fangan']
    state['route_plan'] = {
        'skills': [{'id': 'fangan', 'name': '方案与立项建议书', 'role': 'writing'}],
        'frozen': False,
    }
    conversations.add(CONV, state, messages=[{'role': 'assistant', 'content': CONFIRM_CARD}])

    # 手工选了别的技能：仍必须被拒，方案不能被确认。
    rejected = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm', skills=['other']
    )
    errors = [event for event in rejected if event['type'] == 'error']
    assert errors and '技能选择与当前确认方案不一致' in errors[-1]['message']
    assert _prep(conversations, CONV)['status'] == 'awaiting_confirm'

    # 自动（推荐）模式：skills=[] 表示未手工指定，沿用方案已确认的技能，确认应真正开始写作。
    service.writing_runner = _good_runner()
    events = await _collect(
        service, '确认并开始写作', session_id=CONV, prep_action='confirm', skills=[]
    )
    assert not [event for event in events if event['type'] == 'error']
    assert events[-1]['type'] == 'run_end'
    assert events[-1]['status'] == 'completed'
    final = _prep(conversations, CONV)
    assert final['status'] == 'completed'
    assert final['body_written'] is True
    assert final['last_body'] == '成稿正文。'
