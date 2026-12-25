"""W-11 / S-515：A1 硬约束进入 brief、方案/证据/写手提示与确认卡，并兼容旧会话。"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from langbot.pkg.product import writing_prep as prep_module
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.writing import (
    ProductWritingService,
    WritingCaseStore,
    _brief,
    load_profiles,
)
from langbot.pkg.product.writing_prep import (
    STATE_SENTINEL,
    ProductWritingPrepService,
    _normalize_need_brief,
    _render_plan_text,
)


def _constraint_key(text):
    value = str(text or '').strip()
    for prefix in ('必须包含', '必须', '应当', '禁止', '不要', '不要：', '字数：'):
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    return ''.join(value.split()).rstrip('。；;，,、.!！?？:：')


class _Conversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.messages: list[dict] = []

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def update(self, workspace_uuid, conversation_uuid, **kwargs):
        row = self.rows[conversation_uuid]
        if 'meta' in kwargs:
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

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        self.messages.append({'conversation': conversation_uuid, **kwargs})
        return {'ok': True}


class _Webchat:
    def __init__(self) -> None:
        self.ap = SimpleNamespace()
        self.router = ProductRouter()
        self.conversations = _Conversations()
        self.skill_preloader = None

    async def _execution_context(self, *, workspace_uuid=None):
        return SimpleNamespace(workspace_uuid='ws-1', pipeline=[])

    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')


def _service():
    webchat = _Webchat()
    service = ProductWritingPrepService(SimpleNamespace(), webchat)
    service._round_policy = lambda: (1, 3)  # type: ignore[method-assign]

    async def material_block(conversation, materials):
        return ''

    service._material_block = material_block  # type: ignore[method-assign]
    return service, webchat


def _conversation(webchat, uuid='conv-w11'):
    row = {'uuid': uuid, 'workspace_uuid': 'ws-1', 'meta': {}, 'material_sid': ''}
    webchat.conversations.rows[uuid] = row
    return row


def _interview_output(text: str, state: dict) -> str:
    return f'{text}\n{STATE_SENTINEL}\n{json.dumps(state, ensure_ascii=False)}'


def _collect(service, conversation, text, **kwargs):
    async def run():
        return [item async for item in service.run_message(conversation, text, **kwargs)]

    return asyncio.run(run())


def _confirm_state(webchat, uuid='conv-w11', *, brief, need_brief=None, profile_id='notice'):
    profiles = load_profiles()
    profile = profiles[profile_id]
    state = {
        'prep_id': f'prep-{uuid}',
        'status': 'awaiting_confirm',
        'created_at': '2026-12-25 00:00:00',
        'original_text': '写一份冬季安全生产培训通知',
        'attachments': [],
        'model_uuid': '',
        'skill': '',
        'profile_id': profile_id,
        'profile': profile,
        'task_type': 'write',
        'brief': dict(brief),
        'plan': {'title': '冬季安全生产培训通知', 'sections': [{'title': '通知缘由'}]},
        'evidence': {'items': [{'claim': '培训安排'}], 'gaps': []},
        'plan_text': '【方案已备好，确认后写正文】\n必须写：培训时间',
        'answer_rounds': 1,
        'min_rounds': 1,
        'max_rounds': 3,
        'frontier': [],
        'dialogue': [],
        'timings': {},
        'skills': [],
    }
    if need_brief is not None:
        state['need_brief'] = need_brief
    row = _conversation(webchat, uuid)
    row['meta'] = {'writing_prep': state}
    return row, row['meta']['writing_prep']


def _writer_prep(state: dict) -> dict:
    return {
        key: state.get(key)
        for key in (
            'brief',
            'plan',
            'evidence',
            'profile_id',
            'skill',
            'need_brief',
            'task_type',
            'route_plan',
            'skills',
            'route_version',
            'base_draft',
            'review_context',
        )
    }


def test_a1_constraints_are_kept_synced_and_rendered_in_card_and_all_prompts(
    monkeypatch, tmp_path
):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service, webchat = _service()
    conv = _conversation(webchat)
    seen = {'plan': [], 'evidence': []}
    calls = {'interview': 0}
    constraints = [
        '字数不超过3000字',
        ' 字数不超过3000字 ',
        {'text': '禁止编造标准号'},
        '口径与集团2026年工作会一致',
        '12月30日前报送',
        {'text': '12月30日前报送'},
        '培训时间',
    ]

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'interview':
            calls['interview'] += 1
            ready = calls['interview'] >= 2
            return _interview_output(
                '' if ready else 'Q1 需要写清哪些内容？推荐：培训时间。',
                {
                    'ready': ready,
                    'frontier': [] if ready else ['内容'],
                    'task_type': 'write',
                    'need_brief': {
                        'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.92},
                        'domains': [],
                        'task': {'id': 'write', 'name': '写作'},
                        'audience': '各生产单位',
                        'format': 'docx',
                        'constraints': constraints,
                    },
                    'brief': {
                        'task': '写一份冬季安全生产培训通知',
                        'doc_type': '通知',
                        'audience': '各生产单位',
                        'length': '3000字以内',
                        'must_include': ['培训时间', '名单报送'],
                        'must_avoid': ['编造数据'],
                    },
                },
            )
        if role == 'plan':
            seen['plan'].append(text)
            return json.dumps(
                {'title': '培训通知', 'sections': [{'title': '通知缘由'}]},
                ensure_ascii=False,
            )
        if role == 'evidence':
            seen['evidence'].append(text)
            return json.dumps({'items': [{'claim': '培训安排'}], 'gaps': []})
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    first = _collect(service, conv, '写一份冬季安全生产培训通知')
    assert first[-1]['prep']['status'] == 'interviewing'
    events = _collect(
        service,
        conv,
        '是，就按推荐',
        client_msg_id='w11-replay',
    )
    state = conv['meta']['writing_prep']
    assert events[-1]['prep']['status'] == 'awaiting_confirm'

    stored = state['need_brief']['constraints']
    expected = [
        '字数不超过3000字',
        '禁止编造标准号',
        '口径与集团2026年工作会一致',
        '12月30日前报送',
        '培训时间',
    ]
    for item in expected:
        assert item in stored
    assert len(stored) == len(expected)
    assert len(stored) == len({_constraint_key(item) for item in stored})

    # 同步进 brief 的独立硬约束列表；同一约束不重复，细节不丢。
    synced = state['brief'].get('constraints') or []
    for item in expected:
        assert item in synced
    assert len(synced) == len({_constraint_key(item) for item in synced})
    assert '名单报送' in synced
    assert any('编造数据' in item for item in synced)
    assert '字数：3000字以内' in synced

    # 确认卡明确显示字数、口径、禁止项、时限，且不重复堆叠。
    card = state['plan_text']
    assert '字数：3000字以内' in card
    assert '硬约束：' in card
    for item in ('字数不超过3000字', '口径与集团2026年工作会一致', '禁止编造标准号', '12月30日前报送'):
        assert item in card
        assert card.count(item) == 1

    # A2 / A3 实际收到的 payload 包含同一组硬约束。
    plan_payload = '\n'.join(seen['plan'])
    evidence_payload = '\n'.join(seen['evidence'])
    for item in expected:
        assert item in plan_payload
        assert item in evidence_payload

    # A4 写手实际 prompt（_brief）与 prepared case/payload 包含同一组硬约束。
    prep = _writer_prep(state)
    writer_prompt = _brief(
        {'task_text': state['brief']['task']},
        state['profile'],
        [],
        prep=prep,
    )
    assert '硬约束' in writer_prompt
    for item in expected:
        assert item in writer_prompt

    writer = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writer.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': prep,
            }
        )
    )
    for item in expected:
        assert item in prepared['brief']
    stored_case = writer.cases.get(prepared['case_id'])
    case_constraints = (stored_case.get('prep') or {}).get('brief', {}).get('constraints', [])
    for item in expected:
        assert item in case_constraints
    case_text = json.dumps(stored_case, ensure_ascii=False)
    for item in ('字数不超过3000字', '口径与集团2026年工作会一致', '禁止编造标准号', '12月30日前报送'):
        assert item in case_text

    # W-10：同键重放原确认卡，约束仍在，且不重复推进访谈。
    replay = _collect(
        service,
        conv,
        '是，就按推荐',
        client_msg_id='w11-replay',
    )
    assert replay[-1]['type'] == 'result'
    assert replay[-1]['text'] == state['plan_text']
    assert '12月30日前报送' in replay[-1]['text']
    assert calls['interview'] == 2


def test_constraint_normalization_dedupes_dirty_shapes_and_merges_brief_sources():
    result = _normalize_need_brief(
        {
            'constraints': [
                '  字数不超过3000字 ',
                {'text': '字数不超过3000字'},
                {'constraint': '口径一致'},
                {'name': '禁止编造标准号'},
                {'value': '12月30日前报送'},
                '',
                None,
                123,
                True,
                {'x': 1},
                ['nested'],
                '必须包含培训时间',
                '培训时间',
                '口径一致',
            ]
        },
        profile={'id': 'notice', 'doc': '通知'},
        brief={
            'task': '写一份通知',
            'must_include': ['培训时间'],
            'must_avoid': ['编造数据'],
            'length': '3000字以内',
        },
        task_type='write',
    )
    stored = result['constraints']
    assert stored == [
        '字数不超过3000字',
        '口径一致',
        '禁止编造标准号',
        '12月30日前报送',
        '必须包含培训时间',
    ]
    assert len(stored) == len({_constraint_key(item) for item in stored})

    merge_constraints = getattr(prep_module, 'brief_with_hard_constraints', None)
    assert callable(merge_constraints), 'W-11 缺少 brief 硬约束合并入口'
    brief = merge_constraints(
        {
            'task': '写一份通知',
            'must_include': ['培训时间', '名单报送', '培训时间'],
            'must_avoid': ['编造数据'],
            'length': '3000字以内',
        },
        result,
    )
    merged = brief['constraints']
    keys = [_constraint_key(item) for item in merged]
    assert len(keys) == len(set(keys))
    # 同一约束在 need_brief.constraints 与 brief.must_include 只保留一份。
    assert sum('培训时间' in item for item in merged) == 1
    assert any('名单报送' in item for item in merged)
    assert any('编造数据' in item for item in merged)
    assert any('3000字以内' in item for item in merged)
    assert any('12月30日前报送' in item for item in merged)


def test_legacy_need_brief_constraints_forward_migrate_on_confirm_and_writer_payload(
    monkeypatch, tmp_path
):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service, webchat = _service()
    profiles = load_profiles()
    legacy_brief = {
        'task': '写一份冬季安全生产培训通知',
        'doc_type': '通知',
        'audience': '各生产单位',
        'must_include': ['培训时间'],
    }
    need_brief = _normalize_need_brief(
        {
            'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
            'audience': '各生产单位',
            'format': 'docx',
            'constraints': ['字数不超过3000字', '12月30日前报送'],
        },
        profile=profiles['notice'],
        brief=legacy_brief,
        task_type='write',
    )
    conv, state = _confirm_state(
        webchat,
        uuid='conv-legacy-need',
        brief=legacy_brief,
        need_brief=need_brief,
    )
    # 旧 state：constraints 只在 need_brief，brief 尚未同步；读取视图必须能看到。
    view = service.view(state)
    assert '12月30日前报送' in (view['need_brief'].get('constraints') or [])
    assert view.get('constraints') and '12月30日前报送' in view['constraints']

    confirmed = asyncio.run(service.confirm(conv))
    assert confirmed['status'] == 'writing'
    synced = confirmed['brief'].get('constraints') or []
    assert '字数不超过3000字' in synced
    assert '12月30日前报送' in synced
    card = _render_plan_text(
        confirmed['brief'],
        confirmed['plan'],
        confirmed['evidence'],
        task='write',
        need_brief=confirmed['need_brief'],
    )
    assert '硬约束：' in card
    assert '12月30日前报送' in card
    assert '字数不超过3000字' in card

    # 写手实际 payload（未经过新一轮访谈，直接来自旧状态的确认结果）。
    prep = _writer_prep(confirmed)
    writer = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writer.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': prep,
            }
        )
    )
    assert '12月30日前报送' in prepared['brief']
    assert '字数不超过3000字' in prepared['brief']


def test_legacy_brief_only_constraints_are_derived_for_view_card_and_writer(
    monkeypatch, tmp_path
):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service, webchat = _service()
    old_brief = {
        'task': '写一份冬季安全生产培训通知',
        'doc_type': '通知',
        'must_include': ['培训时间'],
        'must_avoid': ['编造数据'],
        'length': '2000字以内',
    }
    conv, state = _confirm_state(
        webchat, uuid='conv-legacy-brief', brief=old_brief, need_brief=None
    )
    view = service.view(state)
    derived = view['need_brief'].get('constraints') or []
    assert '培训时间' in derived
    assert any('编造数据' in item for item in derived)
    assert any('2000字以内' in item for item in derived)

    confirmed = asyncio.run(service.confirm(conv))
    synced = confirmed['brief'].get('constraints') or []
    assert '培训时间' in synced
    card = _render_plan_text(
        confirmed['brief'],
        confirmed['plan'],
        confirmed['evidence'],
        task='write',
        need_brief=confirmed['need_brief'],
    )
    assert '字数：2000字以内' in card
    assert '硬约束：' in card
    assert '培训时间' in card
    assert '编造数据' in card

    writer_prompt = _brief(
        {'task_text': old_brief['task']},
        confirmed['profile'],
        [],
        prep=_writer_prep(confirmed),
    )
    assert '2000字以内' in writer_prompt
    assert '培训时间' in writer_prompt


def test_legacy_session_without_any_constraints_does_not_fabricate_them(
    monkeypatch, tmp_path
):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    service, webchat = _service()
    old_brief = {'task': '写一份通知', 'doc_type': '通知'}
    conv, state = _confirm_state(
        webchat, uuid='conv-legacy-empty', brief=old_brief, need_brief=None
    )
    view = service.view(state)
    assert (view['need_brief'].get('constraints') or []) == []
    assert 'constraints' not in (state.get('brief') or {})

    confirmed = asyncio.run(service.confirm(conv))
    assert (confirmed['need_brief'].get('constraints') or []) == []
    assert 'constraints' not in confirmed['brief']
    card = _render_plan_text(
        confirmed['brief'],
        confirmed['plan'],
        confirmed['evidence'],
        task='write',
        need_brief=confirmed['need_brief'],
    )
    assert '硬约束：' not in card
    assert '字数：' not in card

    writer = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writer.prepare_case(
            {
                'text': '写一份通知',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': _writer_prep(confirmed),
            }
        )
    )
    assert '硬约束' not in prepared['brief']
    assert 'constraints' not in (writer.cases.get(prepared['case_id']).get('prep') or {}).get(
        'brief', {}
    )


def test_switch_rebuild_keeps_constraints_in_new_card_and_plan_evidence_payloads(
    monkeypatch,
):
    service, webchat = _service()
    conv = _conversation(webchat, uuid='conv-switch-w11')
    profiles = load_profiles()
    brief = {'task': '写一份冬季安全生产培训通知', 'doc_type': '通知', 'must_include': ['培训时间']}
    need = _normalize_need_brief(
        {
            'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
            'domains': [],
            'task': {'id': 'write', 'name': '写作'},
            'audience': '各生产单位',
            'format': 'docx',
            'constraints': ['12月30日前报送', '禁止编造标准号'],
        },
        profile=profiles['notice'],
        brief=brief,
        task_type='write',
    )
    state = {
        'prep_id': 'prep-switch-w11',
        'status': 'awaiting_confirm',
        'original_text': '写一份冬季安全生产培训通知',
        'profile_id': 'notice',
        'profile': profiles['notice'],
        'task_type': 'write',
        'brief': dict(brief),
        'need_brief': need,
        'plan': {'title': '通知', 'sections': [{'title': '通知缘由'}]},
        'evidence': {'items': [], 'gaps': []},
        'plan_text': '旧确认卡',
        'answer_rounds': 1,
        'dialogue': [],
    }
    seen = {'plan': [], 'evidence': []}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        if role == 'plan':
            seen['plan'].append(text)
            return json.dumps(
                {'title': '论文题名', 'sections': [{'title': '摘要'}]}, ensure_ascii=False
            )
        if role == 'evidence':
            seen['evidence'].append(text)
            return json.dumps({'items': [], 'gaps': []})
        raise AssertionError(role)

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    previous = {'skills': [{'role': 'writing', 'id': 'gongwen', 'name': '通知'}]}
    switched = {
        'skills': [{'role': 'writing', 'id': 'lunwen', 'name': '论文'}],
        'route_version': 'v-w11',
    }
    rebuilt = asyncio.run(service._rebuild_route_contract(conv, state, previous, switched))
    synced = rebuilt['brief'].get('constraints') or []
    assert '12月30日前报送' in synced
    assert '禁止编造标准号' in synced
    assert '培训时间' in synced
    plan_payload = '\n'.join(seen['plan'])
    evidence_payload = '\n'.join(seen['evidence'])
    for item in ('12月30日前报送', '禁止编造标准号'):
        assert item in plan_payload
        assert item in evidence_payload
        assert item in rebuilt['plan_text']
    assert '硬约束：' in rebuilt['plan_text']


def test_revise_review_and_polish_paths_keep_constraints(monkeypatch, tmp_path):
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    profiles = load_profiles()
    brief = {
        'task': '修改这份冬季安全生产培训通知',
        'doc_type': '通知',
        'must_include': ['培训时间'],
    }
    need = _normalize_need_brief(
        {
            'genre': {'id': 'gongwen', 'name': '通知', 'confidence': 0.9},
            'domains': [],
            'task': {'id': 'revise', 'name': '修改'},
            'audience': '各生产单位',
            'format': 'docx',
            'constraints': ['12月30日前报送', '不得改变原定培训时间'],
        },
        profile=profiles['notice'],
        brief=brief,
        task_type='revise',
    )
    prep = {
        'brief': dict(brief),
        'need_brief': need,
        'task_type': 'revise',
        'profile_id': 'notice',
        'profile': profiles['notice'],
        'base_draft': '各生产单位：定于2026年12月22日举办培训，请按时参加。',
    }
    writer = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writer.prepare_case(
            {
                'text': '修改这份冬季安全生产培训通知',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': prep,
            }
        )
    )
    assert prepared['task_type'] == 'revise'
    assert '12月30日前报送' in prepared['brief']
    assert '不得改变原定培训时间' in prepared['brief']

    for task, button in (
        ('revise', '确认并开始修改'),
        ('review', '确认并开始审校'),
        ('polish', '确认并开始润色'),
    ):
        card = _render_plan_text(
            brief,
            {'title': '通知', 'sections': []},
            {'items': [], 'gaps': []},
            task=task,
            need_brief=need,
        )
        assert button in card
        assert '12月30日前报送' in card
        assert '不得改变原定培训时间' in card
        prompt = _brief(
            {'task_text': brief['task']},
            profiles['notice'],
            [],
            prep=prep,
        )
        assert '【硬约束' in prompt
        assert '12月30日前报送' in prompt
        assert '不得改变原定培训时间' in prompt
