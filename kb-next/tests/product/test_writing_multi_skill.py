"""T3-1：按 route_plan 多技能注入、运行前目录/revision 快照与旧单技能兼容。"""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

from langbot_plugin.skill_store import SkillStore

from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.skills import ProductSkillPreloader, ProductSkillService
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore, planned_sections
from langbot.pkg.product.writing_route import ProductWritingRouteService
from langbot.pkg.utils import constants


class _Binding:
    workspace_uuid = 'ws-test'
    placement_generation = 1


class _WorkspaceService:
    async def get_local_execution_binding(self):
        return _Binding()


class _Manager:
    def __init__(self) -> None:
        self.reloads = 0

    async def reload_skills(self, context) -> None:
        self.reloads += 1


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


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('test-multi-skill'),
    )
    service = ProductSkillService(ap)
    asyncio.run(service.ensure_seeded())
    return service, store


def _plan(catalog, ids, *, snapshot='snap-plan-test'):
    roles = {
        'gongwen': ('writing', '用户要写一份正式通知'),
        'ehs-expert': ('domain', '主题涉及安全环保'),
        'writing-task': ('task', '新写一篇'),
    }
    return {
        'route_version': 'test',
        'catalog_snapshot': snapshot,
        'source': 'rule',
        'skills': [
            {
                'id': skill_id,
                'role': roles[skill_id][0],
                'name': catalog[skill_id]['name'],
                'revision': catalog[skill_id]['revision'],
                'digest': catalog[skill_id]['digest'],
                'reason': roles[skill_id][1],
                'confidence': 0.95,
                'source': 'rule',
            }
            for skill_id in ids
        ],
    }


def test_preloader_injects_multiple_packages_from_route_plan(tmp_path, monkeypatch) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    catalog = asyncio.run(service.catalog())
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    preloader = ProductSkillPreloader(service)
    prepared = asyncio.run(
        preloader.prepare('写一份冬季安全生产培训通知', route_plan=plan)
    )
    assert [row['id'] for row in prepared['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert [row['role'] for row in prepared['skills']] == [
        'writing',
        'domain',
        'task',
    ]
    assert prepared['text'].count('【本轮已加载技能：') == 3
    for skill_id in ('gongwen', 'ehs-expert', 'writing-task'):
        assert f'（{skill_id}）' in prepared['text']
        assert prepared['skills'][
            [row['id'] for row in prepared['skills']].index(skill_id)
        ]['revision'] == catalog[skill_id]['revision']
        assert prepared['skills'][
            [row['id'] for row in prepared['skills']].index(skill_id)
        ]['digest'].startswith('sha256:')
    assert '由技能路由选中' in prepared['text']
    assert '按你这句话命中' not in prepared['text']
    assert prepared['snapshot']['authoritative'] is True
    assert prepared['snapshot']['catalog_size'] == 24
    assert prepared['snapshot']['catalog_snapshot'].startswith('snap-')
    assert prepared['snapshot']['route_catalog_snapshot'] == 'snap-plan-test'
    assert prepared['missing'] == []
    assert prepared['catalog']['gongwen']['digest'] == catalog['gongwen']['digest']


def test_route_plan_empty_does_not_fall_back_to_trigger_selection(tmp_path, monkeypatch) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    preloader = ProductSkillPreloader(service)
    empty = asyncio.run(
        preloader.prepare('写一份公文通知', route_plan={'skills': [], 'catalog_snapshot': ''})
    )
    assert empty['skills'] == []
    assert empty['text'] == ''
    assert empty['snapshot']['authoritative'] is True
    # 旧调用没有 route_plan，仍按显式/触发词选择一个包。
    legacy = asyncio.run(preloader.prepare('写一份公文通知'))
    assert legacy['id'] == 'gongwen'
    assert legacy['snapshot']['authoritative'] is False
    assert legacy['text'].startswith('【本轮已加载技能：公文写作（gongwen）')


def test_snapshot_pins_revision_and_is_immune_to_later_catalog_changes(
    tmp_path, monkeypatch
) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    catalog = asyncio.run(service.catalog())
    old_revision = catalog['gongwen']['revision']
    old_body = catalog['gongwen']['body']
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    preloader = ProductSkillPreloader(service)
    prepared = asyncio.run(preloader.prepare('写一份公文通知', route_plan=plan))
    assert prepared['skills'][0]['revision'] == old_revision
    assert prepared['skills'][0]['revision_matched'] is True

    updated = asyncio.run(
        service.update_skill('gongwen', instructions='# 新版本公文\n\n新版本正文。' * 30)
    )
    assert updated['revision'] != old_revision
    # 目录在运行开始后变化：已冻结的正文与目录仍保持计划版本。
    assert prepared['text'].count('【本轮已加载技能：') == 3
    assert prepared['catalog']['gongwen']['revision'] == old_revision
    assert prepared['catalog']['gongwen']['body'] == old_body

    # 新一次预加载若仍持有旧 plan，也按 plan 里的旧 revision 读取旧快照。
    pinned_again = asyncio.run(preloader.prepare('写一份公文通知', route_plan=plan))
    assert pinned_again['skills'][0]['revision'] == old_revision
    assert pinned_again['catalog']['gongwen']['body'] == old_body
    assert pinned_again['skills'][0]['revision_matched'] is True

    # 用新目录重新路由，则新运行用新版本。
    new_catalog = asyncio.run(service.catalog(force=True))
    latest = asyncio.run(
        preloader.prepare(
            '写一份公文通知', route_plan=_plan(new_catalog, ['gongwen', 'ehs-expert', 'writing-task'])
        )
    )
    assert latest['skills'][0]['revision'] == new_catalog['gongwen']['revision']
    assert latest['catalog']['gongwen']['revision'] != old_revision


def test_prepare_case_records_route_plan_multi_skills(tmp_path, monkeypatch) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    catalog = asyncio.run(service.catalog())
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    webchat = SimpleNamespace(skill_preloader=ProductSkillPreloader(service))
    writing = ProductWritingService(
        SimpleNamespace(), webchat, cases=WritingCaseStore(tmp_path / 'cases')
    )
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知。',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': {'route_plan': plan, 'skills': ['gongwen', 'ehs-expert', 'writing-task']},
            }
        )
    )
    case = writing.cases.get(prepared['case_id'])
    assert [row['id'] for row in case['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert [row['role'] for row in case['skills']] == ['writing', 'domain', 'task']
    assert case['skill_injection']['ids'] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert case['skill_injection']['source'] == 'route_plan'
    assert case['skill_injection']['snapshot']['authoritative'] is True
    assert case['skill_snapshot']['skills'][0]['revision'] == catalog['gongwen']['revision']
    assert prepared['brief'].count('【本轮已加载技能：') == 3


def test_prepare_case_uses_confirmed_plan_sections_for_default_profile(tmp_path, monkeypatch) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    webchat = SimpleNamespace(skill_preloader=None)
    writing = ProductWritingService(
        SimpleNamespace(), webchat, cases=WritingCaseStore(tmp_path / 'cases')
    )
    prep = {
        'plan': {
            'sections': [
                {'title': '摘要'},
                {'title': '引言'},
                {'title': '方法'},
                {'title': '实验与结果'},
                {'title': '结论'},
                {'title': '摘要'},
            ]
        }
    }
    assert planned_sections(prep) == ['摘要', '引言', '方法', '实验与结果', '结论']
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一篇计算机论文。',
                'profile': 'default',
                'materials': [],
                'retrieval': False,
                'prep': prep,
            }
        )
    )
    case = writing.cases.get(prepared['case_id'])
    assert case['spec']['sections'] == ['摘要', '引言', '方法', '实验与结果', '结论']


def test_prepare_case_consumes_frozen_run_snapshot_after_catalog_change(
    tmp_path, monkeypatch
) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    catalog = asyncio.run(service.catalog())
    old_revision = catalog['gongwen']['revision']
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    preloader = ProductSkillPreloader(service)
    frozen = asyncio.run(preloader.prepare('写一份公文通知', route_plan=plan))
    asyncio.run(
        service.update_skill('gongwen', instructions='# 新版本公文\n\n新版本正文。' * 30)
    )
    webchat = SimpleNamespace(skill_preloader=preloader)
    writing = ProductWritingService(
        SimpleNamespace(), webchat, cases=WritingCaseStore(tmp_path / 'cases')
    )
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一份冬季安全生产培训通知。',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'prep': {
                    'route_plan': plan,
                    'skills': ['gongwen', 'ehs-expert', 'writing-task'],
                    'skill_snapshot': {
                        'text': frozen['text'],
                        'skills': frozen['skills'],
                        'snapshot': frozen['snapshot'],
                        'missing': frozen['missing'],
                    },
                },
            }
        )
    )
    case = writing.cases.get(prepared['case_id'])
    assert case['skills'][0]['revision'] == old_revision
    assert case['skill_snapshot']['skills'][0]['revision'] == old_revision
    assert prepared['brief'].count('【本轮已加载技能：') == 3
    assert '新版本正文' not in prepared['brief']


def test_writing_run_freezes_skills_before_workflow_catalog_change(
    tmp_path, monkeypatch
) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    catalog = asyncio.run(service.catalog())
    old_revision = catalog['gongwen']['revision']
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    preloader = ProductSkillPreloader(service)

    class _WorkflowService:
        def __init__(self) -> None:
            self.runtime = None
            self.trigger_data = None
            self.case = None

        async def execute_workflow(self, execution, workflow_uuid, **kwargs):
            self.runtime = kwargs['runtime']
            self.trigger_data = kwargs.get('trigger_data')
            # 模拟运行开始后目录被改：prepare 节点必须仍消费 run() 冻结的快照。
            await service.update_skill(
                'gongwen', instructions='# 新版本公文\n\n新版本正文。' * 30
            )
            payload = self.trigger_data['payload']
            prepared = await writing.prepare_case(
                {
                    'text': self.trigger_data['message'],
                    'profile': payload.get('profile') or '',
                    'materials': payload.get('materials') or [],
                    'attachments': payload.get('attachments') or [],
                    'conversation_id': payload.get('conversation_id') or '',
                    'model_uuid': payload.get('model_uuid') or '',
                    'retrieval': payload.get('retrieval', True),
                    'skill': payload.get('skill') or '',
                    'prep': payload.get('prep') or {},
                }
            )
            self.case = writing.cases.get(prepared['case_id'])
            return 'exec-1', self.runtime

        async def get_execution(self, context, workflow_uuid, execution_uuid):
            return {'steps': []}

    workflow_service = _WorkflowService()
    ap = SimpleNamespace(workflow_service=workflow_service)

    async def _ensure() -> str:
        return 'wf-1'

    async def _graph(model_uuid='', *, fast=False):
        assert fast is False
        # 安全环保领域包声明 kb_search/web_search；T3-6 起角色基础工具未配置会在
        # 调用模型前停住，所以这里按角色设置只读工具，保留本用例的快照目标。
        nodes = []
        for node_id, role in (
            ('draft', 'draft'),
            ('review_initial', 'initial'),
            ('review_detailed', 'detailed'),
            ('revise', 'revise'),
            ('review_final', 'final'),
        ):
            nodes.append(
                {
                    'id': node_id,
                    'type': 'agent',
                    'config': {
                        'role': role,
                        'agent': {'allowed_tools': ['kb_search', 'web_search']},
                    },
                }
            )
        return {'nodes': nodes, 'edges': []}, 'model-1'

    async def _execution(workspace_uuid):
        return ExecutionContext(instance_uuid='i', workspace_uuid='w', placement_generation=1)

    async def _value(value):
        return value

    webchat = SimpleNamespace(
        skill_preloader=preloader,
        ensure_local_owner=lambda: _value('acct-1'),
        _request_context=lambda: _value(None),
    )
    writing = ProductWritingService(
        ap, webchat, cases=WritingCaseStore(tmp_path / 'cases')
    )
    monkeypatch.setattr(writing, 'ensure_workflow', _ensure)
    monkeypatch.setattr(writing, '_graph_for_run', _graph)
    monkeypatch.setattr(writing, '_execution_context', _execution)
    result = asyncio.run(
        writing.run(
            {
                'context': SimpleNamespace(workspace_uuid='w'),
                'conversation': {'uuid': 'conv-1'},
                'text': '写一份冬季安全生产培训通知',
                'prep': {'route_plan': plan, 'skills': ['gongwen', 'ehs-expert', 'writing-task']},
            },
            lambda event: _value(None),
        )
    )
    assert result['status'] == 'completed'
    snapshot = workflow_service.trigger_data['payload']['prep']['skill_snapshot']
    assert snapshot['text'].count('【本轮已加载技能：') == 3
    assert [row['id'] for row in snapshot['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert workflow_service.runtime.skill_catalog['gongwen']['revision'] == old_revision
    assert workflow_service.case['skills'][0]['revision'] == old_revision
    assert '新版本正文' not in snapshot['text']

def test_snapshot_reports_missing_and_unavailable_revision_without_failing(
    tmp_path, monkeypatch
) -> None:
    service, _store = _service(tmp_path, monkeypatch)
    catalog = asyncio.run(service.catalog())
    plan = _plan(catalog, ['gongwen', 'ehs-expert', 'writing-task'])
    plan['skills'][0]['revision'] = 'sha256:' + 'f' * 64
    plan['skills'][1]['id'] = 'not-installed-domain'
    preloader = ProductSkillPreloader(service)
    prepared = asyncio.run(preloader.prepare('写一份公文通知', route_plan=plan))
    # 旧版本不可用：保留当前版本继续注入，但明确记录 revision_matched=false。
    assert prepared['skills'][0]['id'] == 'gongwen'
    assert prepared['skills'][0]['revision_matched'] is False
    assert prepared['skills'][0]['revision'] == catalog['gongwen']['revision']
    kinds = {row['kind']: row['id'] for row in prepared['missing']}
    assert kinds['revision_unavailable'] == 'gongwen'
    assert kinds['missing'] == 'not-installed-domain'
    assert [row['id'] for row in prepared['skills']] == ['gongwen', 'writing-task']
    assert prepared['text'].count('【本轮已加载技能：') == 2

def test_real_route_plan_feeds_multi_skill_injection(tmp_path, monkeypatch) -> None:
    service, _store = _service(tmp_path, monkeypatch)

    async def no_model(**kwargs):  # pragma: no cover - 规则快路径不应调用模型
        raise AssertionError('fast path must not call model')

    route = ProductWritingRouteService(
        skills=service, call_model=no_model, timeout=0.2
    )
    plan = asyncio.run(
        route.route(
            {
                'genre': {'id': 'gongwen', 'name': '通知'},
                'domains': [{'id': 'ehs-expert', 'name': '安全环保'}],
                'task': {'id': 'write', 'name': '写作'},
            },
            text='写一份冬季安全生产培训通知',
        )
    )
    assert [row['id'] for row in plan['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert all(row['digest'].startswith('sha256:') for row in plan['skills'])
    prepared = asyncio.run(
        ProductSkillPreloader(service).prepare(
            '写一份冬季安全生产培训通知', route_plan=plan
        )
    )
    assert [row['id'] for row in prepared['skills']] == [
        'gongwen',
        'ehs-expert',
        'writing-task',
    ]
    assert prepared['text'].count('【本轮已加载技能：') == 3
    assert prepared['snapshot']['route_catalog_snapshot'] == plan['catalog_snapshot']
    assert [row['digest'] for row in prepared['skills']] == [
        row['digest'] for row in plan['skills']
    ]
    assert prepared['missing'] == []
