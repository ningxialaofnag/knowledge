"""核心 Skill 的仓库发布、旧 id 别名、确定性注入与模板/规则/门禁。"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

from langbot_plugin.skill_store import SkillStore

from kb_core.writing import workflows as legacy_workflows
from langbot.pkg.agent.native.descriptor import BUILTIN_LOCAL_AGENT_RUNNER_ID
from langbot.pkg.api.context import ExecutionContext
from langbot.pkg.product.skills import (
    ProductSkillPreloader,
    ProductSkillService,
    builtin_skill_specs,
)
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import (
    ROLE_ALLOWED_TOOLS,
    ROLE_TOOL_NAMES,
    ProductWritingService,
    WritingCaseStore,
    load_profiles,
)
from langbot.pkg.provider.tools.loaders.host import SKILL_CATALOG_KEY, HostToolLoader
from langbot.pkg.utils import constants
from langbot.pkg.workflow import agents as workflow_agents
from langbot.pkg.workflow.runtime import WorkflowRuntime

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILTIN_SKILLS = [
    'biaoshu',
    'computer-expert',
    'ehs-expert',
    'engineering-expert',
    'excel',
    'fangan',
    'gongwen',
    'grilling',
    'guifan',
    'jiancha',
    'jishu-wendang',
    'legal-finance-expert',
    'lunwen',
    'polish-task',
    'power-expert',
    'ppt',
    'review-task',
    'revise-task',
    'shige',
    'writing-task',
    'xiaoshuo',
    'zhaobiao',
    'zhidu',
    'capital-21c',
]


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
    """async repository adapter over the real SkillStore (filesystem mode)."""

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
        logger=logging.getLogger('test-step9'),
    )
    return ProductSkillService(ap), manager, store


def test_builtin_assets_are_complete_and_aliases_kept() -> None:
    specs = builtin_skill_specs()
    assert [spec['name'] for spec in specs] == BUILTIN_SKILLS
    names = {spec['name']: spec['display_name'] for spec in specs}
    assert names['gongwen'] == '公文写作'
    assert names['capital-21c'] == '21世纪资本论'
    assert all(spec['description'] for spec in specs)
    # 13 个 1.6.6 旧种子有 legacy_id；T1-3 补入的 7 个核心扩展沿用原 id，不伪造旧 id。
    assert {spec['name'] for spec in specs if spec['legacy_id']} == {
        'biaoshu', 'capital-21c', 'excel', 'fangan', 'gongwen', 'grilling', 'guifan',
        'jiancha', 'jishu-wendang', 'lunwen', 'ppt', 'zhaobiao', 'zhidu',
    }
    alias = (REPO_ROOT / 'builtin' / 'skills' / 'aliases.json').read_text(encoding='utf-8')
    assert '21世纪资本论' in alias and 'capital-21c' in alias
    assert len(list((REPO_ROOT / 'builtin' / 'doc_templates').glob('*.json'))) == 8
    assert len(list((REPO_ROOT / 'builtin' / 'writing_rules').glob('*.md'))) == 7
    assert len(list((REPO_ROOT / 'builtin' / 'writing_profiles').glob('*.json'))) == 11
    chapters = REPO_ROOT / 'builtin' / 'user_skills' / 'capital-21c' / 'chapters'
    assert sorted(path.name for path in chapters.glob('*.md')) == [
        'ch01.md', 'ch02.md', 'ch03.md', 'ch04.md', 'ch05.md',
        'ch06-21.md', 'ch07.md', 'ch08.md', 'ch09.md', 'ch10.md',
    ]


def test_seed_publishes_all_skills_idempotently(tmp_path, monkeypatch) -> None:
    service, manager, store = _service(tmp_path, monkeypatch)
    first = asyncio.run(service.ensure_seeded())
    assert first['seeded'] == BUILTIN_SKILLS
    assert first['failed'] == {}
    assert manager.reloads == 1
    skills = store.list_skills()
    assert len(skills) == 24
    by_name = {item['name']: item for item in skills}
    assert by_name['gongwen']['display_name'] == '公文写作'
    assert '触发词' in by_name['gongwen']['description']
    assert by_name['capital-21c']['metadata']['legacy_id'] == '21世纪资本论'
    assert all(item['instructions'].strip() for item in skills)
    # 第二次只补缺失，不覆盖人为编辑后的版本。
    asyncio.run(service.update_skill('gongwen', instructions='# 用户修订版\n\n' + '修订正文。' * 20))
    second = asyncio.run(service.ensure_seeded())
    assert second['seeded'] == []
    assert second['skipped'] == BUILTIN_SKILLS
    assert store.get_skill('gongwen')['instructions'].startswith('# 用户修订版')


def test_catalog_alias_and_preloader_are_deterministic(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    catalog = asyncio.run(service.catalog())
    assert len(catalog) == 24
    user = catalog['capital-21c']
    assert user['name'] == '21世纪资本论'
    assert user['package'] is True
    assert 'chapters/ch01.md' in user['contents']
    assert '21世纪资本论' in user['aliases']
    # SKILL.md 的扩展字段不能被 SkillStore metadata / kbx_skill_meta 的缺失吞掉。
    assert catalog['ehs-expert']['roles'] == ['A2', 'A5', 'A6', 'A7']
    assert catalog['computer-expert']['roles'] == ['A2', 'A5', 'A6', 'A7']



def test_catalog_uses_builtin_seed_metadata_when_installed_package_is_old(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())

    async def no_package_meta(context, skill):
        return {}

    monkeypatch.setattr(service, '_package_metadata', no_package_meta)
    catalog = asyncio.run(service.catalog(force=True))
    # 1.6.6 安装仓库的旧 SKILL.md 没有 roles；2.0 种子声明必须参与路由，否则领域包落到 A3 会被误拦。
    assert catalog['ehs-expert']['roles'] == ['A2', 'A5', 'A6', 'A7']
    assert catalog['ehs-expert']['review_profile'] == 'ehs'
    assert catalog['computer-expert']['roles'] == ['A2', 'A5', 'A6', 'A7']
    preloader = ProductSkillPreloader(service)
    hit = asyncio.run(preloader.prepare('写一份公文通知'))
    assert hit['id'] == 'gongwen'
    assert hit['name'] == '公文写作'
    assert '【本轮已加载技能：公文写作（gongwen）' in hit['text']
    assert '公文写作' in hit['catalog']['gongwen']['body']
    # 没有命中触发时绝不强行注入；明确点名可绕过意图词。
    assert asyncio.run(preloader.prepare('今天天气怎么样'))['id'] == ''
    explicit = asyncio.run(preloader.prepare('随便问问', explicit='capital-21c'))
    assert explicit['id'] == 'capital-21c'


def test_catalog_normalizes_legacy_nested_metadata(tmp_path, monkeypatch) -> None:
    service, _manager, store = _service(tmp_path, monkeypatch)
    package = tmp_path / 'legacy-src' / 'legacy-skill'
    package.mkdir(parents=True)
    (package / 'SKILL.md').write_text(
        """---
name: legacy-skill
display_name: 旧格式技能
description: 用于验证旧格式（触发词：甲、乙）
metadata:
  kb.kind: delivery
  kb.summary: 旧格式摘要
  kb.triggers: 甲,乙
  kb.task: review
  kb.domain: 写作,任务
  kb.requires_tools: doc_check,web_search
  kb.legacy_id: 旧名字
  kb.source: builtin
---

# 旧格式正文
""",
        encoding='utf-8',
    )
    store.import_skill_directory(
        str(package),
        {
            'name': 'legacy-skill',
            'display_name': '旧格式技能',
            'description': '用于验证旧格式（触发词：甲、乙）',
        },
        source_root=str(tmp_path / 'legacy-src'),
    )
    catalog = asyncio.run(service.catalog())
    record = catalog['legacy-skill']
    assert record['kind'] == 'task'
    assert record['kind_raw'] == 'delivery'
    assert record['summary'] == '旧格式摘要'
    assert record['triggers'] == ['甲', '乙']
    assert record['legacy_id'] == '旧名字'
    assert record['requires_tools'] == ['doc_check', 'web_search']
    assert record['task'] == 'review'
    assert record['domain'] == '写作,任务'
    assert record['license'] == 'MIT'
    assert '旧名字' in record['aliases']


def test_seed_specs_are_normalized_and_keep_legacy_kind() -> None:
    specs = {spec['name']: spec for spec in builtin_skill_specs()}
    assert len(specs) == 24
    assert specs['grilling']['kind'] == 'task'
    assert specs['grilling']['kind_raw'] == 'interview'
    assert specs['jiancha']['kind'] == 'task'
    assert specs['jiancha']['kind_raw'] == 'delivery'
    assert specs['gongwen']['task'] == 'write,revise,review,polish'
    assert specs['gongwen']['license'] == 'MIT'
    assert specs['capital-21c']['source'] == 'user'
    assert specs['capital-21c']['license'] == ''
    for spec in specs.values():
        assert spec['display_name']
        assert spec['description']
        assert spec['summary']
        assert spec['triggers']
        assert spec['task']
        assert spec['domain']


def test_repo_snapshot_tools_alias_and_chapters(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    catalog = asyncio.run(service.catalog())
    loader = HostToolLoader(SimpleNamespace(logger=logging.getLogger('test-host')))
    query = SimpleNamespace(
        variables={SKILL_CATALOG_KEY: catalog},
        _execution_context=SimpleNamespace(),
        conversation_id='conv-step9',
    )

    async def run() -> None:
        await loader.initialize()
        try:
            listed = await loader.invoke_tool('skill_list', {}, query)
            assert '21世纪资本论' in listed and '公文写作' in listed
            for name in BUILTIN_SKILLS:
                loaded = await loader.invoke_tool('skill_load', {'skill_id': name}, query)
                assert loaded.startswith('# '), (name, loaded[:80])
            alias = await loader.invoke_tool('skill_load', {'skill_id': '21世纪资本论'}, query)
            assert alias.startswith('# 21世纪资本论')
            chapter = await loader.invoke_tool(
                'skill_read_file',
                {'skill_id': '21世纪资本论', 'path': 'chapters/ch01.md'},
                query,
            )
            assert chapter.startswith('# 21世纪资本论 / chapters/ch01.md')
            # 模板/规则走迁入后的 builtin 路径。
            templates = await loader.invoke_tool('doc_template_list', {}, query)
            assert '共 8 套模板' in templates
            rules = await loader.invoke_tool('doc_rules', {'topic': '公文格式'}, query)
            assert 'GB/T 9704-2012' in rules
        finally:
            await loader.shutdown()

    asyncio.run(run())


def test_edit_creates_new_revision_and_old_snapshot_stays_frozen(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    old = asyncio.run(service.catalog())
    old_revision = old['gongwen']['revision']
    old_body = old['gongwen']['body']
    updated = asyncio.run(
        service.update_skill('gongwen', instructions='# 新版公文\n\n' + '新版本正文。' * 30)
    )
    assert updated['revision'] != old_revision
    new_catalog = asyncio.run(service.catalog(force=True))
    assert new_catalog['gongwen']['revision'] != old_revision
    assert new_catalog['gongwen']['body'].startswith('# 新版公文')
    # 已经交给旧运行的快照仍保持旧版本；下一次预加载才用新版本。
    assert old['gongwen']['revision'] == old_revision
    assert old['gongwen']['body'] == old_body
    preloader = ProductSkillPreloader(service)
    latest = asyncio.run(preloader.prepare('写一份公文通知'))
    assert latest['catalog']['gongwen']['revision'] != old_revision
    assert latest['catalog']['gongwen']['body'].startswith('# 新版公文')


def test_webchat_passes_skill_snapshot_to_the_runner(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    webchat = object.__new__(ProductWebChatService)
    webchat.skill_provider = None
    webchat.skill_preloader = ProductSkillPreloader(service)
    webchat.ap = SimpleNamespace(skill_repository=object())
    context = asyncio.run(webchat._skill_context('写一份公文通知'))
    assert context['text'].startswith('【本轮已加载技能：公文写作（gongwen）')
    assert context['catalog']['gongwen']['body']
    captured: dict = {}

    async def fake_debug(context_, agent_uuid, payload, *, on_result=None, prompt_extra='', skill_catalog=None):
        captured.update(
            {
                'prompt_extra': prompt_extra,
                'skill_catalog': skill_catalog,
            }
        )
        return {'final_text': 'ok'}

    webchat.ap = SimpleNamespace(agent_service=SimpleNamespace(debug_agent=fake_debug))
    result = asyncio.run(
        webchat._default_chat_runner(
            {
                'context': SimpleNamespace(),
                'agent_uuid': 'agent-1',
                'text': '写一份公文通知',
                'conversation': {'uuid': 'conv-skill'},
                'attachments': [],
                'prompt_extra': context['text'],
                'skill_catalog': context['catalog'],
            },
            None,
        )
    )
    assert result['final_text'] == 'ok'
    assert captured['skill_catalog']['gongwen']['id'] == 'gongwen'
    assert '公文写作' in captured['prompt_extra']


def test_writing_prepare_records_hit_skill_and_injects_it(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    webchat = SimpleNamespace(skill_preloader=ProductSkillPreloader(service))
    writing = ProductWritingService(
        SimpleNamespace(),
        webchat,
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一份关于冬季培训的通知。',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
            }
        )
    )
    case = writing.cases.get(prepared['case_id'])
    assert case['skills'][0]['id'] == 'gongwen'
    assert '【本轮已加载技能：公文写作（gongwen）' in prepared['brief']


def test_writing_prepare_uses_explicit_skill(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    webchat = SimpleNamespace(skill_preloader=ProductSkillPreloader(service))
    writing = ProductWritingService(
        SimpleNamespace(),
        webchat,
        cases=WritingCaseStore(tmp_path / 'cases'),
    )
    prepared = asyncio.run(
        writing.prepare_case(
            {
                'text': '帮我整理一下这段内容。',
                'profile': 'notice',
                'materials': [],
                'retrieval': False,
                'skill': 'gongwen',
            }
        )
    )
    case = writing.cases.get(prepared['case_id'])
    assert case['skills'][0]['id'] == 'gongwen'
    assert case['skills'][0]['reason'] == 'explicit'
    assert '【本轮已加载技能：公文写作（gongwen），用户指定】' in prepared['brief']


def test_activate_tool_is_allowed_for_chat_and_roles() -> None:
    tools = ProductWebChatService._default_chat_tools()
    assert 'activate' in tools
    assert 'activate' in ROLE_ALLOWED_TOOLS
    assert 'activate' in ROLE_TOOL_NAMES


def test_run_agent_injects_skill_prompt_and_catalog(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())

    class _Preloader:
        calls = 0

        async def prepare(self, text, **kwargs):
            _Preloader.calls += 1
            return {
                'text': '【本轮已加载技能：公文写作（gongwen）】\n正文',
                'catalog': {'gongwen': {'id': 'gongwen', 'body': '正文'}},
                'id': 'gongwen',
            }

    class _Orchestrator:
        def __init__(self) -> None:
            self.captured: dict = {}

        def run(self, envelope, binding, adapter_context=None):
            self.captured = {
                'envelope': envelope,
                'binding': binding,
                'adapter_context': adapter_context,
            }

            async def stream():
                yield SimpleNamespace(all_content='ok')

            return stream()

    orchestrator = _Orchestrator()
    ap = SimpleNamespace(
        product_skill_preloader=_Preloader(),
        agent_run_orchestrator=orchestrator,
    )
    config = {
        'runner': {'id': BUILTIN_LOCAL_AGENT_RUNNER_ID},
        'runner_config': {
            BUILTIN_LOCAL_AGENT_RUNNER_ID: {'prompt': [{'role': 'system', 'content': 'BASE'}]}
        },
        'allowed_tools': [],
        'allowed_platform_tools': [],
        'allowed_workspace_operations': [],
        'max_concurrent_runs': 0,
    }
    runtime = WorkflowRuntime(
        ExecutionContext(instance_uuid='i', workspace_uuid='w', placement_generation=1),
        workflow_uuid='wf',
        workflow_name='wf',
    )
    monkeypatch.setattr(
        workflow_agents,
        '_envelope',
        lambda _runtime, _message, _text: SimpleNamespace(
            event_id='',
            workspace_id='w',
            conversation_id=None,
            event_type='message.received',
            delivery=SimpleNamespace(supports_streaming=False),
        ),
    )
    answer = asyncio.run(
        workflow_agents.run_agent(
            ap,
            runtime,
            SimpleNamespace(),
            config=config,
            text='写一份公文通知',
            deliver=False,
            use_history=False,
            step_id='step-1',
            processor_id='agent-1',
        )
    )
    assert answer == 'ok'
    assert _Preloader.calls == 1
    assert orchestrator.captured['adapter_context']['_product_skill_catalog']['gongwen']['id'] == 'gongwen'
    prompt = orchestrator.captured['binding'].runner_config['prompt']
    assert prompt[-1]['role'] == 'system'
    assert '【本轮已加载技能：公文写作（gongwen）' in prompt[-1]['content']
    # 写作 workflow 已把 Skill 写进 brief；run_agent 不得重复注入。
    runtime.skill_prompt_injected = True
    runtime.skill_catalog = {'gongwen': {'id': 'gongwen', 'body': '旧快照'}}
    _Preloader.calls = 0
    asyncio.run(
        workflow_agents.run_agent(
            ap,
            runtime,
            SimpleNamespace(),
            config=config,
            text='再跑一次',
            deliver=False,
            use_history=False,
            step_id='step-2',
            processor_id='agent-1',
        )
    )
    assert _Preloader.calls == 0
    assert orchestrator.captured['adapter_context']['_product_skill_catalog']['gongwen']['body'] == '旧快照'
    assert len(orchestrator.captured['binding'].runner_config['prompt']) == 1


def test_writing_run_attaches_skill_catalog_and_skips_agent_reinjection(tmp_path, monkeypatch) -> None:
    service, _manager, _store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())

    class _Preloader:
        calls: list[dict] = []

        async def prepare(self, text, **kwargs):
            _Preloader.calls.append(kwargs)
            return {
                'text': '【本轮已加载技能：公文写作（gongwen）】\n正文',
                'catalog': {'gongwen': {'id': 'gongwen', 'body': '正文'}},
                'id': 'gongwen',
            }

    class _WorkflowService:
        def __init__(self) -> None:
            self.runtime = None
            self.trigger_data = None

        async def execute_workflow(self, execution, workflow_uuid, **kwargs):
            self.runtime = kwargs['runtime']
            self.trigger_data = kwargs.get('trigger_data')
            return 'exec-1', self.runtime

        async def get_execution(self, context, workflow_uuid, execution_uuid):
            return {'steps': []}

    workflow_service = _WorkflowService()
    ap = SimpleNamespace(workflow_service=workflow_service)
    webchat = SimpleNamespace(
        skill_preloader=_Preloader(),
        ensure_local_owner=lambda: _async_value('acct-1'),
        _request_context=lambda: _async_value(None),
    )
    writing = ProductWritingService(ap, webchat, cases=WritingCaseStore(tmp_path / 'cases'))

    async def _ensure() -> str:
        return 'wf-1'

    async def _graph(model_uuid='', *, fast=False):
        assert fast is False
        return {'nodes': [], 'edges': []}, 'model-1'

    async def _execution(workspace_uuid):
        return ExecutionContext(instance_uuid='i', workspace_uuid='w', placement_generation=1)

    monkeypatch.setattr(writing, 'ensure_workflow', _ensure)
    monkeypatch.setattr(writing, '_graph_for_run', _graph)
    monkeypatch.setattr(writing, '_execution_context', _execution)
    result = asyncio.run(
        writing.run(
            {
                'context': SimpleNamespace(workspace_uuid='w'),
                'conversation': {'uuid': 'conv-1'},
                'text': '写一份公文通知',
                'skill': 'ppt',
            },
            lambda event: _async_value(None),
        )
    )
    assert result['status'] == 'completed'
    runtime = workflow_service.runtime
    assert runtime.skill_catalog['gongwen']['id'] == 'gongwen'
    assert runtime.skill_prompt_injected is True
    assert _Preloader.calls[0]['explicit'] == 'ppt'
    assert workflow_service.trigger_data['payload']['skill'] == 'ppt'


async def _async_value(value):
    return value


def test_profiles_gate_draft_with_minutes_and_notice() -> None:
    profiles = load_profiles()
    assert len(profiles) == 11
    minutes = profiles['minutes']
    notice = profiles['notice']
    assert minutes['sections'] == ['会议基本情况', '议定事项', '责任分工与时限']
    assert notice['sections'] == ['通知缘由', '有关事项', '工作要求', '联系方式']

    minutes_text = (
        '会议基本情况\n2026年12月19日召开专题会议，研究年度重点工作。\n'
        '议定事项\n一、由安全环保部牵头，于2026年12月29日前完成培训并报送台账。\n'
        '二、由各生产单位负责，于2026年12月20日前报送参训名单。\n'
        '责任分工与时限\n各责任部门于2026年12月31日前完成整改并反馈。'
        + '会议明确事项要逐项落实、逐项销号。' * 20
    )
    minutes_gate = legacy_workflows.draft_gate(minutes_text, minutes)
    assert minutes_gate['pass'] is True, minutes_gate['reasons']
    assert any(check['id'] == 'must' and check['ok'] for check in minutes_gate['checks'])

    notice_text = (
        '通知缘由\n为做好冬季安全生产工作，举办本次培训。\n'
        '有关事项\n一、培训时间：2026年12月22日上午9:00。\n'
        '二、名单报送：于2026年12月20日前报送安全环保部。\n'
        '工作要求\n请各单位认真组织落实，按时报送名单。\n'
        '联系方式\n联系人：张工；联系电话：020-12345678。'
        + '请各单位认真组织落实，按时报送名单。' * 20
    )
    notice_gate = legacy_workflows.draft_gate(notice_text, notice)
    assert notice_gate['pass'] is True, notice_gate['reasons']
    assert any(check['id'] == 'must' and check['ok'] for check in notice_gate['checks'])
    # 去掉必含要素后门禁必须拒绝，不能靠模型自报。
    broken = legacy_workflows.draft_gate(
        '会议基本情况\n本次会议召开。\n议定事项\n请按要求办理。\n责任分工与时限\n尽快完成。' + '内容。' * 80,
        minutes,
    )
    assert broken['pass'] is False
    assert any(check['id'] == 'must' and not check['ok'] for check in broken['checks'])
