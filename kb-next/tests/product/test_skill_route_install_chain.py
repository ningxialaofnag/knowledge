"""T5-4：新装技能包在同一进程内直接进入目录、路由、确认卡与写作调用。"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import socket
import zipfile
from types import SimpleNamespace

import httpx
from langbot_plugin.skill_store import SkillStore

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skills import ProductSkillPreloader, ProductSkillService
from langbot.pkg.product.writing import ProductWritingService, WritingCaseStore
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


def _skill_text(name: str = 'ext-route-demo') -> str:
    return '\n'.join(
        [
            '---',
            f'name: {name}',
            'display_name: 星际探险写作',
            'description: 用于星际探险题材的虚构故事写作与审校，突出设定、人物动机和场景推进。',
            'kind: writing',
            'doctype: xingji-tanxian',
            'triggers: [星际探险, 太空冒险]',
            'summary: 星际探险故事的设定、人物与场景推进',
            'task: write,revise,review,polish',
            'compatible_with: [writing-task, revise-task, review-task, polish-task]',
            'version: 1.0.0',
            'license: MIT',
            '---',
            '',
            '# 星际探险写作',
            '',
            '先核对世界设定与人物动机，再按场景推进冲突；结尾留下明确变化。',
            '',
        ]
    )


def _zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _package() -> bytes:
    return _zip(
        {
            'SKILL.md': _skill_text(),
            'tests/sample.md': '# 样例\n\n写一段星际探险的开场。\n',
        }
    )


def _transport(data: bytes) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=data, headers={'content-type': 'application/zip'})

    return httpx.MockTransport(handler)


def _patch_dns(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443))]

    monkeypatch.setattr(socket, 'getaddrinfo', fake_getaddrinfo)


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    monkeypatch.setattr(
        'langbot.pkg.product.skill_meta.default_skill_meta_db_path',
        lambda: tmp_path / 'product.db',
    )
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('test-skill-route-install-chain'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    return ap, service, meta, manager


def _need() -> dict:
    return {
        'genre': {'id': 'ext-route-demo', 'name': '星际探险写作', 'confidence': 0.9},
        'domains': [],
        'task': {'id': 'write', 'name': '写作'},
        'audience': '',
        'format': 'docx',
        'constraints': [],
    }


def _no_model(**kwargs):  # pragma: no cover - 本用例应命中规则快路径
    raise AssertionError('T5-4 全链路应命中规则快路径，不应调用模型')


def _install_new_package(tmp_path, monkeypatch):
    _patch_dns(monkeypatch)
    ap, service, meta, manager = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))
    installed = asyncio.run(installer.install_url('https://example.com/ext-route-demo.zip', actor='tester'))
    assert installed['ok'] is True and installed['installed'] is True
    return ap, service, meta, manager, installed


def test_new_url_skill_is_routed_and_called_without_restart(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, manager = _service(tmp_path, monkeypatch)
    loader = ProductSkillPreloader(service)
    asyncio.run(service.ensure_seeded())
    catalog_before = asyncio.run(service.catalog(force=True))
    assert 'ext-route-demo' not in catalog_before
    reloads_before = manager.reloads

    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))
    installed = asyncio.run(installer.install_url('https://example.com/ext-route-demo.zip', actor='tester'))
    assert installed['ok'] is True and installed['installed'] is True
    assert installed['restart_required'] is False
    assert manager.reloads > reloads_before

    # 同一个 ProductSkillService / 同一进程，不重新构造服务，也不重启。
    catalog = asyncio.run(service.catalog())
    assert 'ext-route-demo' in catalog
    assert catalog['ext-route-demo']['kind'] == 'writing'
    assert catalog['ext-route-demo']['source'] == 'external'
    assert catalog['ext-route-demo']['name'] == '星际探险写作'

    route = ProductWritingRouteService(skills=service, call_model=_no_model, timeout=0.2)
    options = asyncio.run(route.options())
    assert 'ext-route-demo' in [row['id'] for row in options]
    assert asyncio.run(route.validate_explicit(['ext-route-demo'])) == []

    plan = asyncio.run(
        route.route(
            _need(),
            text='写一篇星际探险故事，主角在火星轨道站发现异常。',
        )
    )
    selected = {row['id']: row for row in plan['skills']}
    assert plan['source'] == 'rule'
    assert plan['path'] == 'fast_rule'
    assert selected['ext-route-demo']['role'] == 'writing'
    assert selected['ext-route-demo']['source'] == 'rule'
    assert '文体 id 命中' in selected['ext-route-demo']['reason']
    assert plan['missing'] == []

    # 确认卡直接消费 route_plan；计划中的 name/revision/digest 与真实安装包一致。
    card = next(row for row in plan['skills'] if row['id'] == 'ext-route-demo')
    assert card['name'] == '星际探险写作'
    assert card['revision'] == catalog['ext-route-demo']['revision']
    assert card['digest'] == catalog['ext-route-demo']['digest']

    manual = asyncio.run(
        route.route(
            {'genre': {'id': '', 'name': '自定义文体'}, 'task': {'id': 'write'}},
            text='写一篇星际探险故事。',
            explicit=['ext-route-demo'],
            allow_auto=False,
        )
    )
    assert [row['id'] for row in manual['skills']] == ['ext-route-demo']
    assert manual['skills'][0]['source'] == 'user'
    assert manual['path'] == 'manual'

    prepared = asyncio.run(
        loader.prepare(
            '写一篇星际探险故事，主角在火星轨道站发现异常。',
            route_plan=plan,
        )
    )
    assert [row['id'] for row in prepared['skills']][0] == 'ext-route-demo'
    assert prepared['skills'][0]['role'] == 'writing'
    assert '先核对世界设定与人物动机' in prepared['text']
    assert prepared['snapshot']['authoritative'] is True

    monkeypatch.setenv('LANGBOT_DATA_ROOT', str(tmp_path / 'langbot-data'))
    webchat = SimpleNamespace(skill_preloader=loader)
    writing = ProductWritingService(
        SimpleNamespace(), webchat, cases=WritingCaseStore(tmp_path / 'cases')
    )
    prepared_case = asyncio.run(
        writing.prepare_case(
            {
                'text': '写一篇星际探险故事，主角在火星轨道站发现异常。',
                'profile': 'default',
                'materials': [],
                'retrieval': False,
                'prep': {
                    'route_plan': plan,
                    'skills': [row['id'] for row in plan['skills']],
                },
            }
        )
    )
    case = writing.cases.get(prepared_case['case_id'])
    assert 'ext-route-demo' in [row['id'] for row in case['skills']]
    assert 'ext-route-demo' in case['skill_injection']['ids']
    assert case['skill_injection']['source'] == 'route_plan'
    assert case['skill_injection']['snapshot']['authoritative'] is True
    assert case['skill_snapshot']['skills'][0]['id'] == 'ext-route-demo'
    assert prepared_case['brief'].count('【本轮已加载技能：') >= 1


def test_new_url_skill_enters_model_route_candidates_without_restart(tmp_path, monkeypatch) -> None:
    _ap, service, _meta, _manager, _installed = _install_new_package(tmp_path, monkeypatch)
    seen: list[dict] = []

    async def fake_model(*, messages, model_uuid):
        payload = json.loads(messages[1]['content'])
        seen.append(payload)
        return (
            json.dumps(
                {
                    'skills': [
                        {
                            'id': 'ext-route-demo',
                            'role': 'writing',
                            'reason': '用户要写星际探险故事',
                            'confidence': 0.86,
                        },
                        {
                            'id': 'writing-task',
                            'role': 'task',
                            'reason': '从零新写',
                            'confidence': 0.9,
                        },
                    ],
                    'missing': [],
                },
                ensure_ascii=False,
            ),
            {'uuid': model_uuid, 'name': 'fake-route-model'},
        )

    route = ProductWritingRouteService(skills=service, call_model=fake_model, timeout=1.0)
    plan = asyncio.run(
        route.route(
            {
                'genre': {'id': '', 'name': '太空冒险故事', 'confidence': 0.7},
                'domains': [],
                'task': {'id': 'write', 'name': '写作'},
            },
            text='写一篇太空冒险故事。',
        )
    )
    assert seen, '模糊文体应交给模型在候选内选择'
    candidate_ids = {row['id'] for row in seen[0]['candidates']}
    assert {'ext-route-demo', 'writing-task'} <= candidate_ids
    assert 'writing' in seen[0]['ask_roles']
    selected = {row['id']: row for row in plan['skills']}
    assert selected['ext-route-demo']['role'] == 'writing'
    assert selected['ext-route-demo']['source'] == 'model'
    assert selected['writing-task']['role'] == 'task'
    assert plan['source'] == 'model'
    assert plan['path'] == 'mixed'
    assert plan['missing'] == []
