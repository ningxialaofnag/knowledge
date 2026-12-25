"""T1-9：技能启停、设置快照与候选搜索接口。"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import socket
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from langbot_plugin.skill_store import SkillStore
from quart import Quart

from kb_core import skills as kb_skills
from langbot.pkg.product import skill_search as skill_search_module
from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skill_naming import SkillNamingService
from langbot.pkg.product.skill_search import SkillSearchError, search_skill_candidates
from langbot.pkg.product.skills import ProductSkillService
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


class _Persistence:
    async def execute_async(self, query):
        return []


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

    async def delete_skill(self, context, name):
        return self.store.delete_skill(name)


def _skill(name: str = 'manage-skill', display: str = '管理技能') -> bytes:
    text = '\n'.join(
        [
            '---',
            f'name: {name}',
            f'display_name: {display}',
            'kind: writing',
            'description: 用于技能管理接口验证的纯文本技能',
            'license: MIT',
            'triggers: [技能管理验证]',
            'summary: 管理接口验证',
            'version: 1.0.0',
            '---',
            '',
            '# 管理技能',
            '',
            '原始正文。',
            '',
        ]
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('SKILL.md', text)
    return buffer.getvalue()


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    monkeypatch.setattr(
        socket,
        'getaddrinfo',
        lambda host, port, *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443))
        ],
    )
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=_Manager(),
        persistence_mgr=_Persistence(),
        logger=logging.getLogger('test-skill-management'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    naming = SkillNamingService(ap, skills=service, meta_store=meta)
    ap.product_skill_naming = naming
    ap.product_skill_installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=_skill(), headers={'content-type': 'application/zip'}
            )
        ),
        transform_root=tmp_path / 'transforms',
    )
    return ap, service, meta, naming


def test_enable_disable_changes_catalog_and_routing(tmp_path, monkeypatch) -> None:
    ap, service, meta, naming = _service(tmp_path, monkeypatch)
    installer = ap.product_skill_installer
    asyncio.run(installer.auto_install_url('https://example.com/manage.zip', actor='tester'))
    catalog = asyncio.run(service.catalog())
    assert catalog['manage-skill']['enabled'] is True
    with kb_skills.using_catalog(catalog):
        assert kb_skills.select('写一份通知', explicit='manage-skill') is not None

    result = asyncio.run(naming.set_enabled('manage-skill', False, actor='tester'))
    assert result['enabled'] is False and result['changed'] is True
    catalog = asyncio.run(service.catalog())
    assert catalog['manage-skill']['enabled'] is False
    assert meta.get_install('manage-skill')['enabled'] == 0
    assert any(row['action'] == 'skill_toggle' for row in meta.list_audit(target='manage-skill'))
    with kb_skills.using_catalog(catalog):
        assert kb_skills.select('写一份通知', explicit='manage-skill') is None

    result = asyncio.run(naming.set_enabled('manage-skill', True, actor='tester'))
    assert result['enabled'] is True
    catalog = asyncio.run(service.catalog())
    assert catalog['manage-skill']['enabled'] is True
    with kb_skills.using_catalog(catalog):
        assert kb_skills.select('写一份通知', explicit='manage-skill') is not None


def test_snapshot_exposes_naming_fields_and_skill_settings(tmp_path, monkeypatch) -> None:
    ap, _service_inst, _meta, _naming = _service(tmp_path, monkeypatch)
    installer = ap.product_skill_installer
    asyncio.run(installer.auto_install_url('https://example.com/manage.zip', actor='tester'))
    snapshot = asyncio.run(ap.product_extensions.snapshot())
    assert snapshot['skill_settings'] == {'auto_install': True, 'ask_name': True}
    row = next(item for item in snapshot['skills'] if item['id'] == 'manage-skill')
    assert row['name'] == '管理技能'
    assert row['purpose']
    assert row['license'] == 'MIT'
    assert row['version'] == '1.0.0'
    assert row['enabled'] is True
    assert row['name_confirmed'] is False
    assert row['suggested_name'] == '管理技能'


def test_candidate_search_reuses_results_and_marks_installable(monkeypatch) -> None:
    def fake_search(query, top_k=5, timeout=None):
        return {
            'query': query,
            'source': '必应',
            'items': [
                {
                    'title': '示例技能包',
                    'url': 'https://example.com/skill.zip',
                    'snippet': '一个示例',
                },
                {
                    'title': '仓库首页',
                    'url': 'https://github.com/example/skills',
                    'snippet': '仓库',
                },
                {
                    'title': 'SKILL 文件',
                    'url': 'https://example.com/x/SKILL.md',
                    'snippet': '正文',
                },
            ],
        }

    monkeypatch.setattr('langbot.pkg.product.skill_search.std_check.search', fake_search)
    monkeypatch.setattr(
        'langbot.pkg.product.skill_search._github_metadata',
        lambda owner, repo, branch='', path='': {
            'license': 'MIT',
            'license_source': '仓库 LICENSE',
            'updated_at': '2026-12-20',
        },
    )
    result = asyncio.run(search_skill_candidates('公文写作'))
    assert result['count'] == 3
    flags = {item['url']: item['installable'] for item in result['candidates']}
    assert flags['https://example.com/skill.zip'] is True
    assert flags['https://example.com/x/SKILL.md'] is True
    assert flags['https://github.com/example/skills'] is False
    github = next(item for item in result['candidates'] if item['url'] == 'https://github.com/example/skills')
    assert github['source'] == 'GitHub 仓库 example/skills'
    assert github['license'] == 'MIT'
    assert github['updated_at'] == '2026-12-20'

    monkeypatch.setattr(
        'langbot.pkg.product.skill_search.std_check.search',
        lambda *a, **k: {'error': 'network down', 'items': []},
    )
    with pytest.raises(SkillSearchError) as caught:
        asyncio.run(search_skill_candidates('公文写作'))
    assert caught.value.code == 'network_unavailable'
    assert 'HTTPS' in str(caught.value) and '.zip' in str(caught.value)


def test_candidate_search_converts_github_blob_to_raw_and_keeps_source(monkeypatch) -> None:
    page = 'https://github.com/vercel-labs/skills/blob/main/skills/find-skills/SKILL.md'

    def fake_search(query, top_k=5, timeout=None):
        return {
            'query': query,
            'source': '必应',
            'items': [
                {
                    'title': 'skills/skills/find-skills/SKILL.md at main · vercel-labs/skills',
                    'url': page,
                    'snippet': '按名字查找并安装 agent 技能',
                }
            ],
        }

    monkeypatch.setattr('langbot.pkg.product.skill_search.std_check.search', fake_search)
    monkeypatch.setattr(
        'langbot.pkg.product.skill_search._github_metadata',
        lambda owner, repo, branch='', path='': {
            'license': 'MIT',
            'license_source': '仓库 LICENSE',
            'updated_at': '2026-12-22',
        },
    )
    result = asyncio.run(search_skill_candidates('find-skills'))
    assert result['count'] == 1
    row = result['candidates'][0]
    assert row['installable'] is True
    assert row['url'] == 'https://raw.githubusercontent.com/vercel-labs/skills/main/skills/find-skills/SKILL.md'
    assert row['page_url'] == page
    assert row['source'] == 'GitHub 仓库 vercel-labs/skills'
    assert row['license'] == 'MIT'
    assert row['updated_at'] == '2026-12-22'
    assert '按名字查找' in row['summary']


def test_candidate_search_no_result_offers_url_or_zip(monkeypatch) -> None:
    monkeypatch.setattr(
        'langbot.pkg.product.skill_search.std_check.search',
        lambda *args, **kwargs: {'source': '必应', 'items': []},
    )
    result = asyncio.run(search_skill_candidates('不存在的技能'))
    assert result['count'] == 0
    assert 'HTTPS' in result['message']
    assert '.zip' in result['message']


def test_candidate_search_retries_short_name_with_skill_term(monkeypatch) -> None:
    page = 'https://github.com/anthropics/skills/blob/main/skills/docx/SKILL.md'

    def fake_search(query, top_k=8, timeout=None):
        if query == 'site:github.com docx skill':
            return {
                'source': '必应',
                'items': [{'title': 'docx SKILL.md', 'url': page, 'snippet': 'Word 文档技能'}],
            }
        return {'source': '必应', 'items': []}

    monkeypatch.setattr('langbot.pkg.product.skill_search.std_check.search', fake_search)
    monkeypatch.setattr(
        'langbot.pkg.product.skill_search._github_metadata',
        lambda owner, repo, branch='', path='': {
            'license': '未声明',
            'license_source': '仓库未找到 LICENSE',
            'updated_at': '2026-12-22',
        },
    )
    result = asyncio.run(search_skill_candidates('docx 技能包'))
    assert result['count'] == 1
    row = result['candidates'][0]
    assert row['installable'] is True
    assert row['url'] == 'https://raw.githubusercontent.com/anthropics/skills/main/skills/docx/SKILL.md'


def test_github_metadata_reports_package_license_and_invalid_spdx(monkeypatch) -> None:
    def fake_fetch(url, *, timeout, limit=131072):
        if 'api.github.com/repos/anthropics/skills/commits' in url:
            return json.dumps(
                [{'commit': {'committer': {'date': '2026-12-22T04:41:50Z'}}}]
            )
        if url.endswith('/HEAD/LICENSE'):
            return 'MIT License\n\nCopyright'
        if url.endswith('/skills/docx/SKILL.md'):
            return (
                '---\nname: docx\ndescription: 处理 Word 文档\n'
                'license: Complete terms in LICENSE.txt\n---\n正文'
            )
        if url.endswith('.atom'):
            return '<feed><updated>2026-12-22T04:41:50Z</updated></feed>'
        raise AssertionError(url)

    monkeypatch.setattr(skill_search_module, '_fetch_text', fake_fetch)
    meta = skill_search_module._github_metadata(
        'anthropics', 'skills', 'main', 'skills/docx/SKILL.md'
    )
    assert meta['license'] == 'Complete terms in LICENSE.txt'
    assert meta['license_valid'] is False
    assert meta['repo_license'] == 'MIT'
    assert meta['license_source'] == 'SKILL.md frontmatter'
    assert meta['updated_at'] == '2026-12-22'
    assert meta['description'] == '处理 Word 文档'


def test_management_api_toggle_and_search(monkeypatch) -> None:
    async def fake_search(query, top_k=8):
        return {
            'ok': True,
            'query': query,
            'candidates': [{'title': '示例', 'url': 'https://example.com/skill.zip', 'installable': True}],
            'count': 1,
            'message': '',
        }

    ap = SimpleNamespace(product_skill_installer=None, logger=None)
    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    monkeypatch.setattr(extensions_api, 'search_skill_candidates', fake_search)

    class _Naming:
        async def set_enabled(self, name, enabled, *, actor='local-service'):
            return {'ok': True, 'id': name, 'name': '管理技能', 'enabled': enabled, 'changed': True}

    monkeypatch.setattr(extensions_api, 'get_naming_service', lambda ap: _Naming())
    client = app.test_client()

    async def run() -> None:
        response = await client.post(
            '/api/product/settings/extensions/skills/search-candidates',
            json={'query': '公文写作'},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['count'] == 1

        response = await client.post(
            '/api/product/settings/extensions/skills/manage-skill/toggle',
            json={'enabled': False},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['enabled'] is False

        response = await client.post(
            '/api/product/settings/extensions/skills/search-candidates',
            json={},
        )
        assert response.status_code == 400

    asyncio.run(run())
