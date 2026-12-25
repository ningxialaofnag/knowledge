"""W-13 / S-518：A5/A6 高强度问题经 A7 改稿后逐条闭环，未闭环阻断交付。"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from types import SimpleNamespace

import pytest

from langbot.pkg.product.files import ProductFileService
from langbot.pkg.product.writing import (
    WRITING_WORKFLOW_DESCRIPTION,
    WRITING_WORKFLOW_MARKER,
    WRITING_WORKFLOW_NAME,
    ProductWritingError,
    ProductWritingService,
    WritingCaseStore,
    build_fast_writing_graph,
    build_task_writing_graph,
    build_writing_graph,
    validate_task_writing_skeleton,
    validate_writing_fast_skeleton,
    validate_writing_skeleton,
)

MATERIAL = [
    {
        'title': '培训安排',
        'source': '安全环保部',
        'text': (
            '主送各生产单位。定于2026年12月22日上午9:00在办公楼三楼会议室举办培训。'
            '请于2026年12月20日前报送名单。联系人：张工；联系电话：020-12345678。'
        ),
    }
]

OLD_DRAFT = (
    '各生产单位：\n'
    '【小节】通知缘由\n'
    '为做好2026年冬季安全生产工作，公司决定举办冬季安全生产培训。'
    '现将有关事项通知如下：'
    + '各单位要高度重视此次培训，认真组织人员参加，严格落实培训要求，确保培训取得实效。' * 7
    + '\n'
    '【小节】有关事项\n'
    '一、培训时间：2026年12月22日上午9:00。\n'
    '二、名单报送：请于2026年12月20日前将名单报送安全环保部。\n'
    '【小节】工作要求\n'
    '一、各生产单位负责人带队参加。\n'
    '二、请于2026年12月20日前将名单报送安全环保部。'
    '联系人：张工；联系电话：020-12345678。\n'
    '【小节】联系方式\n'
    '联系人：张工；联系电话：020-12345678。\n'
)

FIXED_DRAFT = OLD_DRAFT.replace(
    '一、培训时间：2026年12月22日上午9:00。\n',
    '一、培训时间：2026年12月22日上午9:00。\n二、培训地点：办公楼三楼会议室。\n',
).replace(
    '二、名单报送：请于2026年12月20日前将名单报送安全环保部。\n',
    '三、名单报送：请于2026年12月20日前将名单报送安全环保部。\n',
)
LOCATION_BEFORE = (
    '一、培训时间：2026年12月22日上午9:00。\n'
    '二、名单报送：请于2026年12月20日前将名单报送安全环保部。'
)
LOCATION_AFTER = (
    '一、培训时间：2026年12月22日上午9:00。\n'
    '二、培训地点：办公楼三楼会议室。\n'
    '三、名单报送：请于2026年12月20日前将名单报送安全环保部。'
)

A8_PASS = json.dumps(
    {
        'items': [{'name': '检查', 'verdict': 'pass', 'note': '通过'}],
        'verdict': 'pass',
    },
    ensure_ascii=False,
)

LOCATION_ISSUE = {
    'loc': '【小节】有关事项',
    'problem': '缺少培训地点，无法执行',
    'severity': 'high',
    'fix': '补充培训地点：办公楼三楼会议室',
}


def _service(tmp_path):
    return ProductWritingService(
        SimpleNamespace(), SimpleNamespace(), cases=WritingCaseStore(tmp_path / 'cases')
    )


def _prepared(tmp_path):
    service = _service(tmp_path)
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份关于冬季安全生产培训的通知。',
                'profile': 'notice',
                'materials': MATERIAL,
                'retrieval': False,
            }
        )
    )
    case_id = prepared['case_id']
    case = service.cases.get(case_id)
    case['draft'] = {'text': OLD_DRAFT}
    service.cases.save(case)
    return service, case_id


def _review(service, case_id, stage: str, issues: list[dict], round_no: int = 1) -> dict:
    return asyncio.run(
        service.gate_review_case(
            {
                'case_id': case_id,
                'stage': stage,
                'round': round_no,
                'text': json.dumps({'issues': issues}, ensure_ascii=False),
                'draft': OLD_DRAFT if round_no == 1 else FIXED_DRAFT,
            }
        )
    )


def _revision(service, case_id: str, *, text: str, changes: list[dict]) -> dict:
    return asyncio.run(
        service.collect_revision(
            {
                'case_id': case_id,
                'round': 1,
                'text': json.dumps({'revised': text, 'changes': changes}, ensure_ascii=False),
            }
        )
    )


def test_default_fast_and_task_graphs_no_longer_ignore_reviews() -> None:
    full = build_writing_graph()
    full_nodes = {node['id']: node for node in full['nodes']}
    for node_id in ('gate_final', 'gate_final2'):
        params = full_nodes[node_id]['config']['params']
        assert params.get('ignore_reviews') is not True

    fast = build_fast_writing_graph()
    fast_nodes = {node['id']: node for node in fast['nodes']}
    for node_id in ('gate_final', 'gate_final2'):
        assert fast_nodes[node_id]['config']['params'].get('ignore_reviews') is not True
    validate_writing_fast_skeleton(fast)
    tampered = copy.deepcopy(fast)
    next(node for node in tampered['nodes'] if node['id'] == 'gate_final')['config']['params'][
        'ignore_reviews'
    ] = True
    with pytest.raises(ProductWritingError):
        validate_writing_fast_skeleton(tampered)

    for task in ('revise', 'review', 'polish'):
        graph = build_task_writing_graph(task, base_graph=full)
        node = next(node for node in graph['nodes'] if node['id'] == 'gate_final')
        assert node['config']['params'].get('ignore_reviews') is not True
        validate_task_writing_skeleton(graph, task)
        tampered = copy.deepcopy(graph)
        next(
            node for node in tampered['nodes'] if node['id'] == 'gate_final'
        )['config']['params']['ignore_reviews'] = True
        with pytest.raises(ProductWritingError):
            validate_task_writing_skeleton(tampered, task)


def test_unclosed_high_issue_blocks_delivery_even_with_a8_pass_and_legacy_ignore(tmp_path) -> None:
    service, case_id = _prepared(tmp_path)
    review = _review(service, case_id, 'initial', [LOCATION_ISSUE])
    assert review['issues'][0]['id'] == 'initial-1-1'
    _review(service, case_id, 'detailed', [])

    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': A8_PASS,
                'draft': OLD_DRAFT,
                'ignore_reviews': True,
            }
        )
    )
    assert final['model_verdict'] == 'pass'
    assert final['pass'] is False
    assert final['all_pass'] is False
    assert final['should_revise'] is True
    assert final['review_closures']
    entry = final['review_closures'][0]
    assert entry['issue_id'] == 'initial-1-1'
    assert entry['severity'] == 'high'
    assert entry['status'] == 'open'
    case = service.cases.get(case_id)
    assert case['status'] == 'final_failed'
    with pytest.raises(ProductWritingError):
        asyncio.run(service.pack_case({'case_id': case_id}, success=True))


def test_high_issue_closed_by_verified_a7_change_allows_delivery(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    monkeypatch.setenv('KB_OUTPUT_DIR', str(tmp_path / 'outputs'))
    monkeypatch.setenv('KB_DATA_DIR', str(tmp_path / 'kb-data'))
    monkeypatch.setenv('KB_ROOT', str(tmp_path / 'kb'))
    service, case_id = _prepared(tmp_path)
    service._file_service = ProductFileService(root=tmp_path / 'files')
    _review(service, case_id, 'initial', [LOCATION_ISSUE])
    _review(service, case_id, 'detailed', [])

    collected = _revision(
        service,
        case_id,
        text=FIXED_DRAFT,
        changes=[
            {
                'before': LOCATION_BEFORE,
                'after': LOCATION_AFTER,
                'why': 'initial-1-1 补充培训地点并调整序号',
            }
        ],
    )
    assert collected['applied'] is True
    stored = service.cases.get(case_id)
    revision = stored['revisions']['1']
    assert revision['base_text'] == OLD_DRAFT

    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': A8_PASS,
                'draft': FIXED_DRAFT,
                'ignore_reviews': True,
            }
        )
    )
    assert final['pass'] is True
    assert final['all_pass'] is True
    entry = final['review_closures'][0]
    assert entry['status'] == 'closed'
    assert entry['method'] == 'change-verified'
    assert entry['evidence']
    case = service.cases.get(case_id)
    assert case['finals']['1']['all_pass'] is True
    assert case['review_closures']['1'][0]['status'] == 'closed'
    packed = asyncio.run(service.pack_case({'case_id': case_id}, success=True))
    assert packed['deliverables']['docx']['path'].endswith('.docx')
    assert service.cases.get(case_id)['status'] == 'delivered'
    history = open(
        packed['deliverables']['history_md']['path'], encoding='utf-8'
    ).read()
    assert 'A5/A6 高强度问题闭环记录' in history
    assert 'initial-1-1' in history and '已闭环' in history


def test_high_issue_closed_by_deterministic_loc_removal(tmp_path) -> None:
    issue = {
        'loc': '二、名单报送：请于2026年12月20日前将名单报送安全环保部。',
        'problem': '报送事项重复',
        'severity': 'blocker',
        'fix': '删除重复的名单报送条',
    }
    service, case_id = _prepared(tmp_path)
    _review(service, case_id, 'initial', [issue])
    _review(service, case_id, 'detailed', [])
    _revision(
        service,
        case_id,
        text=FIXED_DRAFT,
        changes=[],
    )
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': A8_PASS,
                'draft': FIXED_DRAFT,
            }
        )
    )
    assert final['all_pass'] is True
    assert final['review_closures'][0]['status'] == 'closed'
    assert final['review_closures'][0]['method'] == 'loc-removed'


def test_high_issue_closed_by_fixed_date_token_even_when_changes_are_empty(tmp_path) -> None:
    bad_draft = OLD_DRAFT.replace('2026年12月22日上午9:00', '2026年12月21日上午9:00')
    service, case_id = _prepared(tmp_path)
    case = service.cases.get(case_id)
    case['draft'] = {'text': bad_draft}
    service.cases.save(case)
    issue = {
        'loc': '【小节】有关事项',
        'problem': '培训时间写成2026年12月21日上午9:00，与素材2026年12月22日上午9:00不一致',
        'severity': 'high',
        'fix': '改为2026年12月22日上午9:00',
    }
    _review(service, case_id, 'initial', [issue])
    _review(service, case_id, 'detailed', [])
    _revision(service, case_id, text=FIXED_DRAFT, changes=[])
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': A8_PASS,
                'draft': FIXED_DRAFT,
            }
        )
    )
    assert final['all_pass'] is True
    assert final['review_closures'][0]['status'] == 'closed'
    assert final['review_closures'][0]['method'] == 'token-fixed'
    assert '2026年12月21日' in final['review_closures'][0]['evidence']


def test_false_positive_requires_issue_id_reason_and_evidence(tmp_path) -> None:
    service, case_id = _prepared(tmp_path)
    _review(service, case_id, 'initial', [LOCATION_ISSUE])
    _review(service, case_id, 'detailed', [])

    without_evidence = json.dumps(
        {
            'items': [{'name': '检查', 'verdict': 'pass', 'note': '通过'}],
            'verdict': 'pass',
            'false_positives': [
                {'issue_id': 'initial-1-1', 'reason': '素材里已有地点', 'evidence': ''}
            ],
        },
        ensure_ascii=False,
    )
    blocked = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': without_evidence,
                'draft': OLD_DRAFT,
                'ignore_reviews': True,
            }
        )
    )
    assert blocked['all_pass'] is False
    assert blocked['review_closures'][0]['status'] == 'open'

    with_evidence = json.dumps(
        {
            'items': [{'name': '检查', 'verdict': 'pass', 'note': '通过'}],
            'verdict': 'pass',
            'false_positives': [
                {
                    'issue_id': 'initial-1-1',
                    'reason': '原稿有关事项已写办公楼三楼会议室，问题所述缺失不成立',
                    'evidence': '原稿“二、名单报送”前无地点句，但【小节】有关事项标题未丢；待核实项按原文核对',
                    'confirmed_by': 'final',
                }
            ],
        },
        ensure_ascii=False,
    )
    passed = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 1,
                'items': with_evidence,
                'draft': OLD_DRAFT,
                'ignore_reviews': True,
            }
        )
    )
    assert passed['all_pass'] is True
    entry = passed['review_closures'][0]
    assert entry['status'] == 'false_positive'
    assert entry['reason'] and entry['evidence']
    assert entry['confirmed_by'] == 'final'


def test_round2_high_issue_cannot_be_ignored_even_if_a7_changed_the_text(tmp_path) -> None:
    service, case_id = _prepared(tmp_path)
    case = service.cases.get(case_id)
    case['draft'] = {'text': FIXED_DRAFT}
    case['reviews'] = {
        'initial': {'2': {'pass': False, 'issues': [dict(LOCATION_ISSUE, id='initial-2-1')]}},
        'detailed': {'2': {'pass': True, 'issues': []}},
    }
    case['revisions'] = {
        '2': {
            'applied': True,
            'base_text': OLD_DRAFT,
            'changes': [
                {
                    'before': '一、培训时间：2026年12月22日上午9:00。',
                    'after': (
                        '一、培训时间：2026年12月22日上午9:00。\n'
                        '二、培训地点：办公楼三楼会议室。'
                    ),
                    'why': 'initial-2-1',
                }
            ],
        }
    }
    service.cases.save(case)
    final = asyncio.run(
        service.gate_final_case(
            {
                'case_id': case_id,
                'round': 2,
                'items': A8_PASS,
                'draft': FIXED_DRAFT,
                'ignore_reviews': True,
            }
        )
    )
    assert final['all_pass'] is False
    assert final['review_closures'][0]['status'] == 'open'
    with pytest.raises(ProductWritingError):
        asyncio.run(service.pack_case({'case_id': case_id}, success=True))


def test_persisted_v3_workflow_is_upgraded_without_ignore_reviews_bypass(tmp_path) -> None:
    old_graph = build_writing_graph()
    for node in old_graph['nodes']:
        if node['id'] in ('gate_final', 'gate_final2'):
            node['config']['params']['ignore_reviews'] = True
    with pytest.raises(ProductWritingError):
        validate_writing_skeleton(old_graph)

    class _WorkflowService:
        def __init__(self) -> None:
            self.updated = None

        async def get_workflows(self, context):
            return [{'uuid': 'wf-v3', 'name': WRITING_WORKFLOW_NAME}]

        async def get_workflow(self, context, workflow_uuid):
            return {'description': '固定骨架 writing=v3', 'graph': old_graph}

        async def validate_graph(self, context, graph):
            return []

        async def update_workflow(self, context, workflow_uuid, payload):
            self.updated = payload

    workflows = _WorkflowService()

    async def request_context():
        return None

    async def default_model():
        return ''

    service = ProductWritingService(
        SimpleNamespace(workflow_service=workflows),
        SimpleNamespace(_request_context=request_context),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    service._default_model = default_model
    assert WRITING_WORKFLOW_MARKER == 'writing=v4'
    assert asyncio.run(service.ensure_workflow()) == 'wf-v3'
    assert workflows.updated is not None
    assert workflows.updated['description'] == WRITING_WORKFLOW_DESCRIPTION
    updated = {node['id']: node for node in workflows.updated['graph']['nodes']}
    for node_id in ('gate_final', 'gate_final2'):
        assert 'ignore_reviews' not in updated[node_id]['config']['params']
    validate_writing_skeleton(workflows.updated['graph'])
    assert (tmp_path / 'writing-workflow-v3-backup.json').is_file()


def test_legacy_default_a7_a8_prompts_upgrade_while_custom_prompt_is_preserved(
    monkeypatch,
) -> None:
    from langbot.pkg.product import writing as writing_mod

    old_revise = 'OLD DEFAULT REVISE PROMPT'
    digest = hashlib.sha256(old_revise.encode('utf-8')).hexdigest()
    monkeypatch.setitem(
        writing_mod.REVIEW_CLOSURE_LEGACY_PROMPT_SHA256, 'revise', {digest}
    )
    graph = build_writing_graph()
    for node in graph['nodes']:
        if node.get('type') != 'agent' or node['config'].get('role') != 'revise':
            continue
        node['config']['instructions'] = old_revise
        runner_id = node['config']['agent']['runner']['id']
        node['config']['agent']['runner_config'][runner_id]['prompt'] = [
            {'role': 'system', 'content': old_revise}
        ]
    custom_final = next(node for node in graph['nodes'] if node['id'] == 'review_final')
    custom_final['config']['instructions'] = 'CUSTOM FINAL PROMPT'
    runner_id = custom_final['config']['agent']['runner']['id']
    custom_final['config']['agent']['runner_config'][runner_id]['prompt'] = [
        {'role': 'system', 'content': 'CUSTOM FINAL PROMPT'}
    ]

    assert writing_mod._ensure_review_closure_prompts(graph) is True
    for node in graph['nodes']:
        if node.get('type') != 'agent' or node['config'].get('role') != 'revise':
            continue
        assert node['config']['instructions'] != old_revise
        assert 'A5/A6' in node['config']['instructions']
        current_runner = node['config']['agent']['runner']['id']
        assert (
            node['config']['agent']['runner_config'][current_runner]['prompt'][0]['content']
            == node['config']['instructions']
        )
    assert custom_final['config']['instructions'] == 'CUSTOM FINAL PROMPT'
    assert (
        custom_final['config']['agent']['runner_config'][runner_id]['prompt'][0]['content']
        == 'CUSTOM FINAL PROMPT'
    )


def test_old_final_without_closure_ledger_cannot_bypass_on_pack(tmp_path) -> None:
    service, case_id = _prepared(tmp_path)
    case = service.cases.get(case_id)
    case['draft'] = {'text': OLD_DRAFT}
    case['reviews'] = {
        'initial': {
            '1': {
                'pass': False,
                'issues': [dict(LOCATION_ISSUE, id='initial-1-1')],
            }
        },
        'detailed': {'1': {'pass': True, 'issues': []}},
    }
    # 旧版本 ignore_reviews=True 留下的 all_pass=True，且没有新闭环账本。
    case['finals'] = {'1': {'all_pass': True, 'pass': True, 'items': []}}
    case['round'] = 1
    service.cases.save(case)
    with pytest.raises(ProductWritingError) as excinfo:
        asyncio.run(service.pack_case({'case_id': case_id}, success=True))
    assert 'A5/A6' in str(excinfo.value)
