"""T3-5：审校清单（文体基线 + 领域专业项）与 A3 领域检索范围。"""

from __future__ import annotations

import asyncio
import json
import logging
from types import SimpleNamespace

from langbot_plugin.skill_store import SkillStore

from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.product.writing import (
    _ensure_review_checklist_inputs,
    build_writing_graph,
    validate_writing_skeleton,
)
from langbot.pkg.product.writing_prep import ProductWritingPrepService
from langbot.pkg.product.writing_review import (
    A5_RULE,
    A6_RULE,
    build_review_checklist,
    domain_retrieval_scope,
)
from langbot.pkg.product.writing_route import ProductWritingRouteService
from langbot.pkg.utils import constants
from langbot.pkg.workflow import templates


class _Binding:
    workspace_uuid = 'ws-test'
    placement_generation = 1


class _WorkspaceService:
    async def get_local_execution_binding(self):
        return _Binding()


class _Manager:
    async def reload_skills(self, context) -> None:
        return None


class _Repo:
    def __init__(self, store: SkillStore) -> None:
        self.store = store

    async def list_skills(self, context):
        return self.store.list_skills()

    async def get_skill(self, context, name, *, revision=None, snapshot=False):
        return self.store.get_skill(name, revision=revision)

    async def list_skill_resources(self, context, name, path='.', *, expected_revision=None):
        return self.store.list_skill_resources(name, path, expected_revision=expected_revision)

    async def read_skill_resource(self, context, name, path, *, expected_revision=None):
        return self.store.read_skill_resource(name, path, expected_revision=expected_revision)

    async def import_skill_zip(self, context, file_bytes, data, *, base_revision=None):
        return self.store.import_skill_zip(file_bytes, data, base_revision=base_revision)

    async def update_skill(self, context, name, data, *, base_revision):
        return self.store.update_skill(name, data, base_revision=base_revision)

    async def write_skill_file(self, context, name, path, content, *, base_revision):
        return self.store.write_skill_file(name, path, content, base_revision=base_revision)


def _catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=_Manager(),
        logger=logging.getLogger('test-review-checklist'),
    )
    service = ProductSkillService(ap)
    asyncio.run(service.ensure_seeded())
    return asyncio.run(service.catalog())


def _plan(catalog, ids, *, with_domain=True):
    rows = []
    for skill_id, role in ids:
        row = {
            'id': skill_id,
            'role': role,
            'name': catalog.get(skill_id, {}).get('name') or skill_id,
            'revision': catalog.get(skill_id, {}).get('revision') or '',
            'digest': catalog.get(skill_id, {}).get('digest') or '',
        }
        if role == 'domain' and with_domain:
            row['kb_scope'] = catalog[skill_id]['kb_scope']
            row['preferred_sources'] = catalog[skill_id]['preferred_sources']
        rows.append(row)
    return {'skills': rows, 'tools_needed': []}


def test_review_checklist_combines_baseline_and_domain_and_splits_a5_a6(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path, monkeypatch)
    plan = _plan(catalog, [('gongwen', 'writing'), ('ehs-expert', 'domain')])
    result = build_review_checklist(plan, catalog=catalog)

    assert result['writing']['package_found'] is True
    assert result['domain']['package_found'] is True
    assert result['writing']['checklist_source'] == 'gongwen:SKILL.md'
    assert result['domain']['checklist_source'] == 'ehs-expert:references/checklist.md'
    assert result['counts']['baseline'] >= 8
    assert result['counts']['professional'] >= 10
    assert result['fallback'] == {
        'writing_package_missing': False,
        'writing_checklist_missing': False,
        'domain_package_missing': False,
        'domain_checklist_missing': False,
        'used_default_baseline': False,
    }

    baseline_text = '\n'.join(item['text'] for item in result['baseline'])
    assert '文种选对' in baseline_text
    professional_text = '\n'.join(item['text'] for item in result['professional'])
    assert '引用的法律/法规/标准名称' in professional_text
    assert '排放量、监测数据' in professional_text

    a5 = {item['text'] for item in result['a5_items']}
    a6 = {item['text'] for item in result['a6_items']}
    assert a5 and a6
    assert a5.isdisjoint(a6)
    assert '文种选对，没有「请示报告」这种混体' in a5
    assert '章节顺序符合文体包；问题—依据—措施—验收闭环。' in a5
    assert '排放量、监测数据、统计口径有来源，单位与基准一致。' in a6
    assert result['a5'].startswith(A5_RULE)
    assert result['a6'].startswith(A6_RULE)
    assert all(item['origin'] in ('文体基线', '领域专业') for item in result['a5_items'])
    assert all(item['origin'] in ('文体基线', '领域专业') for item in result['a6_items'])


def test_review_checklist_without_domain_returns_writing_baseline_only(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path, monkeypatch)
    plan = _plan(catalog, [('gongwen', 'writing')], with_domain=False)
    result = build_review_checklist(plan, catalog=catalog)

    assert result['professional'] == []
    assert result['domain']['package_found'] is False
    assert result['domain']['checklist_source'] == ''
    assert result['fallback']['domain_checklist_missing'] is False
    assert result['fallback']['used_default_baseline'] is False
    assert '文种选对' in result['a5']
    assert all(item['origin'] == '文体基线' for item in result['a6_items'])


def test_review_checklist_missing_packages_fall_back_to_existing_baseline(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path, monkeypatch)
    plan = _plan(
        catalog,
        [('missing-writing', 'writing'), ('missing-domain', 'domain')],
        with_domain=False,
    )
    result = build_review_checklist(plan, catalog=catalog)

    assert result['fallback']['writing_package_missing'] is True
    assert result['fallback']['domain_package_missing'] is True
    assert result['fallback']['domain_checklist_missing'] is False
    assert result['fallback']['used_default_baseline'] is True
    assert result['professional'] == []
    assert len(result['baseline']) == 6
    assert '事实、数字、日期、名称能在证据台账或素材中找到依据' in result['a6']
    assert '章节、标题与顺序符合方案和文种要求，必写项齐全' in result['a5']


def test_review_checklist_is_rendered_into_a5_a6_workflow_inputs(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path, monkeypatch)
    plan = _plan(catalog, [('gongwen', 'writing'), ('ehs-expert', 'domain')])
    checklist = build_review_checklist(plan, catalog=catalog)
    graph = build_writing_graph()
    node = next(item for item in graph['nodes'] if item['id'] == 'review_parallel')
    results = {
        'prepare': {'result': {'case_id': 'case-1', 'brief': '需求', 'review_checklist': checklist}},
        'gate_draft': {'result': {'summary': '起草门禁'}},
        'selfcheck': {'result': {'summary': '自检', 'text': '待审稿'}},
    }
    rendered = templates.render(node['config']['params'], results, memory={})
    assert '文种选对' in rendered['initial_input']
    assert '引用的法律/法规/标准名称' in rendered['detailed_input']
    assert '引用的法律/法规/标准名称' not in rendered['initial_input']
    assert '文种选对' not in rendered['detailed_input']
    assert '结构审校清单（A5' in rendered['initial_input']
    assert '事实审校清单（A6' in rendered['detailed_input']


def test_old_workflow_gets_review_checklist_migration() -> None:
    old = json.loads(json.dumps(build_writing_graph()))
    for node in old['nodes']:
        if node['id'] in ('review_initial', 'review_detailed', 'review_initial2', 'review_detailed2'):
            node['config']['input'] = '旧输入'
        if node['id'] in ('review_parallel', 'review_parallel2'):
            node['config']['params']['initial_input'] = '旧输入'
            node['config']['params']['detailed_input'] = '旧输入'
    assert _ensure_review_checklist_inputs(old) is True
    validate_writing_skeleton(old)
    assert _ensure_review_checklist_inputs(old) is False


class _Conversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)


class _Webchat:
    def __init__(self) -> None:
        self.ap = SimpleNamespace()
        self.skill_preloader = None
        self.conversations = _Conversations()

    async def _execution_context(self, *, workspace_uuid=None):
        return SimpleNamespace(workspace_uuid='ws-1')

    async def _request_context(self):
        return SimpleNamespace(workspace_uuid='ws-1')


def test_a3_evidence_context_uses_domain_scope_and_internal_first(monkeypatch) -> None:
    service = ProductWritingPrepService(SimpleNamespace(), _Webchat())
    captured: dict[str, str] = {}

    async def fake_agent(role, *, text, prompt_extra, model_uuid, conversation_id):
        assert role == 'evidence'
        captured['text'] = text
        return json.dumps({'items': [], 'gaps': []}, ensure_ascii=False)

    async def fake_tools(role):
        return ['kb_search', 'doc_read', 'std_check']

    async def fake_materials(conversation, materials):
        return ''

    monkeypatch.setattr(service, '_call_agent', fake_agent)
    monkeypatch.setattr(service, '_configured_prep_tools', fake_tools)
    monkeypatch.setattr(service, '_material_block', fake_materials)
    plan = {
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作'},
            {
                'id': 'ehs-expert',
                'role': 'domain',
                'name': '安全环保专家',
                'kb_scope': '安全环保类知识库;法规标准库',
                'preferred_sources': '知识中枢知识库;公开法规与标准',
            },
        ]
    }
    state = {
        'prep_id': 'prep-1',
        'brief': {'task': '写一份安全环保通知'},
        'profile': {'id': 'default', 'name': '默认'},
        'model_uuid': '',
        'skill': '',
        'original_text': '写一份安全环保通知',
        'route_plan': plan,
    }
    plan_result, evidence = asyncio.run(
        service._plan_and_evidence(
            {'uuid': 'conv-1', 'material_sid': ''},
            state,
            [],
            include_plan=False,
        )
    )
    assert plan_result == {}
    payload = json.loads(captured['text'].split('\n', 1)[1])
    scope = payload['retrieval_scope']
    assert scope['domain_id'] == 'ehs-expert'
    assert scope['kb_scope'] == '安全环保类知识库;法规标准库'
    assert scope['preferred_sources'] == '知识中枢知识库;公开法规与标准'
    assert scope['source_priority'][:2] == ['用户提供的材料', '知识中枢内部知识库']
    assert scope['source_priority'] == [
        '用户提供的材料',
        '知识中枢内部知识库',
        '公开法规与标准',
        '其他公开来源',
    ]
    assert scope['internal_first'] is True
    assert scope['external_only_for_supplement'] is True
    assert scope['missing_marker'] == '待核实'
    assert '按 retrieval_scope 的 kb_scope/preferred_sources' in captured['text']
    assert '内部知识库优先' in captured['text']
    assert evidence['retrieval_scope'] == scope


def test_a3_without_domain_keeps_existing_default_scope() -> None:
    scope = domain_retrieval_scope({'skills': [{'id': 'gongwen', 'role': 'writing'}]})
    assert scope['domain_selected'] is False
    assert scope['internal_first'] is True
    assert scope['missing_marker'] == '待核实'
    assert '知识中枢内部知识库' in scope['kb_scope']
    assert scope['source_priority'][:2] == ['用户提供的材料', '知识中枢内部知识库']


def test_route_plan_carries_domain_scope_fields(tmp_path, monkeypatch) -> None:
    catalog = _catalog(tmp_path, monkeypatch)
    service = ProductWritingRouteService()

    async def no_model(**kwargs):  # pragma: no cover - 手工选择不调用模型
        raise AssertionError('manual selection must not call model')

    service._call_model_fn = no_model
    result = asyncio.run(
        service.route(
            {},
            text='写一份安全环保通知',
            catalog=catalog,
            explicit=['gongwen', 'ehs-expert'],
            allow_auto=False,
        )
    )
    rows = {row['id']: row for row in result['skills']}
    assert rows['ehs-expert']['kb_scope'] == '安全环保类知识库;法规标准库'
    assert rows['ehs-expert']['preferred_sources'] == '知识中枢知识库;公开法规与标准'
    assert rows['ehs-expert']['review_profile'] == 'ehs'
    assert rows['gongwen']['kb_scope'] == ''


def test_prepare_case_exposes_and_persists_review_checklist(tmp_path, monkeypatch) -> None:
    from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore

    catalog = _catalog(tmp_path, monkeypatch)
    plan = _plan(catalog, [('gongwen', 'writing'), ('ehs-expert', 'domain')])
    checklist = build_review_checklist(plan, catalog=catalog)
    service = ProductWritingService(
        SimpleNamespace(),
        SimpleNamespace(),
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        service.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知',
                'retrieval': False,
                'prep': {
                    'route_plan': plan,
                    'skill_snapshot': {
                        'text': '',
                        'skills': [],
                        'snapshot': {},
                        'missing': [],
                        'budget': {},
                        'review_checklist': checklist,
                    },
                },
            }
        )
    )
    assert prepared['review_checklist']['a5'] == checklist['a5']
    case = service.cases.get(prepared['case_id'])
    assert case['review_checklist']['a6'] == checklist['a6']
    assert case['review_checklist']['domain']['id'] == 'ehs-expert'
