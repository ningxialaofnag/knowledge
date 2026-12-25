"""T1-8：中文命名建议、改名、别名与“以后不再问”。"""

from __future__ import annotations

import asyncio
import io
import logging
import socket
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from langbot_plugin.skill_store import SkillStore
from quart import Quart

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skill_naming import (
    SkillNamingError,
    SkillNamingService,
    suggest_naming,
)
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.product.web_user.routes_shell import _skills_payload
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

    async def delete_skill(self, context, name):
        return self.store.delete_skill(name)


def _skill_text(
    name: str = 'create-skill',
    *,
    display: str = 'Create Skill',
    description: str = 'Create reusable skills from a concise method.',
) -> str:
    return '\n'.join(
        [
            '---',
            f'name: {name}',
            f'display_name: {display}',
            'kind: writing',
            f'description: {description}',
            'license: MIT',
            'triggers: [技能创建]',
            'summary: 用于创建可复用技能的步骤',
            'version: 1.2.3',
            '---',
            '',
            '# 创建技能',
            '',
            '原始正文不得改写。',
            '',
        ]
    )


def _zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _package(**kwargs) -> bytes:
    return _zip({'SKILL.md': _skill_text(**kwargs)})


def _patch_dns(monkeypatch) -> None:
    monkeypatch.setattr(
        socket,
        'getaddrinfo',
        lambda host, port, *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443))
        ],
    )


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('test-skill-naming'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    naming = SkillNamingService(ap, skills=service, meta_store=meta)
    ap.product_skill_naming = naming
    return ap, service, meta, naming, store


def _installer(ap, meta, data: bytes, tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=data, headers={'content-type': 'application/zip'}
        )

    return SkillInstaller(
        ap,
        meta_store=meta,
        transport=httpx.MockTransport(handler),
        transform_root=tmp_path / 'transforms',
    )


def test_suggest_naming_uses_package_display_and_avoids_duplicates() -> None:
    result = suggest_naming(
        {
            'id': 'create-skill',
            'name': 'create-skill',
            'display_name': 'Create Skill',
            'summary': '',
            'description': '',
            'kind': 'writing',
        },
        existing_names={'创建技能'},
    )
    assert result['suggested_name'] == '创建技能（2）'
    assert '创建技能（3）' in result['alternatives']

    chinese = suggest_naming(
        {
            'id': 'computer-expert',
            'name': 'computer-expert',
            'display_name': '计算机专家',
            'kind': 'domain',
        },
        existing_names=set(),
    )
    assert chinese['suggested_name'] == '计算机专家'
    assert chinese['purpose']
    assert chinese['applicable'] and chinese['not_applicable']


def test_install_creates_chinese_suggestion_and_catalog_uses_it(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, naming, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(), tmp_path)
    result = asyncio.run(
        installer.auto_install_url('https://example.com/create-skill.zip', actor='tester')
    )
    assert result['installed'] is True
    assert result['skill']['display_name'] == '创建技能'
    assert result['naming']['suggested_name'] == '创建技能'
    assert result['naming']['name_confirmed'] is False
    install = meta.get_install('create-skill')
    assert install['suggested_name'] == '创建技能'
    assert install['name_confirmed'] == 0
    assert install['name'] == 'create-skill'
    catalog = asyncio.run(service.catalog())
    assert catalog['create-skill']['name'] == '创建技能'
    assert catalog['create-skill']['id'] == 'create-skill'
    assert 'Create Skill' in catalog['create-skill']['aliases']

    suggestion = asyncio.run(naming.suggest('create-skill'))
    assert suggestion['suggested_name'] == '创建技能'
    assert suggestion['current_display_name'] == '创建技能'
    assert suggestion['name_confirmed'] is False


def test_ask_name_off_applies_suggestion_and_records_rename(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, naming, _store = _service(tmp_path, monkeypatch)
    meta.write_settings(auto_install=True, ask_name=False, actor='tester')
    installer = _installer(ap, meta, _package(), tmp_path)
    result = asyncio.run(
        installer.auto_install_url('https://example.com/create-skill.zip', actor='tester')
    )
    assert result['skill']['display_name'] == '创建技能'
    assert result['skill']['name_confirmed'] is True
    install = meta.get_install('create-skill')
    assert install['name_confirmed'] == 1
    assert install['display_name'] == '创建技能'
    asserts = meta.list_audit(target='create-skill')
    actions = [row['action'] for row in asserts]
    assert 'skill.install.url' in actions
    assert 'skill.rename' in actions
    rename = next(row for row in asserts if row['action'] == 'skill.rename')
    detail = rename['detail']
    if isinstance(detail, str):
        import json

        detail = json.loads(detail)
    assert detail['old_display_name'] == 'Create Skill'
    assert detail['new_display_name'] == '创建技能'
    assert rename['actor'] == 'tester'
    catalog = asyncio.run(service.catalog())
    assert catalog['create-skill']['name'] == '创建技能'
    assert 'Create Skill' in catalog['create-skill']['aliases']


def test_rename_keeps_id_old_alias_and_audit(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, naming, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(), tmp_path)
    asyncio.run(
        installer.auto_install_url('https://example.com/create-skill.zip', actor='tester')
    )
    before = meta.get_meta('create-skill')
    result = asyncio.run(
        naming.rename('create-skill', '创建可复用技能', actor='tester')
    )
    assert result['ok'] is True
    assert result['id'] == 'create-skill'
    assert result['display_name'] == '创建可复用技能'
    after = meta.get_meta('create-skill')
    assert after['display_name'] == '创建可复用技能'
    assert after['revision'] == before['revision']
    catalog = asyncio.run(service.catalog())
    assert 'create-skill' in catalog
    assert catalog['create-skill']['name'] == '创建可复用技能'
    assert 'Create Skill' in catalog['create-skill']['aliases']
    assert '创建可复用技能' not in catalog['create-skill']['aliases']
    assert asyncio.run(service.load_skill('Create Skill'))['id'] == 'create-skill'
    assert asyncio.run(service.load_skill('创建可复用技能'))['id'] == 'create-skill'
    audit = [row for row in meta.list_audit(target='create-skill') if row['action'] == 'skill.rename']
    assert audit
    detail = audit[-1]['detail']
    if isinstance(detail, str):
        import json

        detail = json.loads(detail)
    assert detail['old_display_name'] == 'Create Skill'
    assert detail['new_display_name'] == '创建可复用技能'
    assert audit[-1]['actor'] == 'tester'


def test_rename_conflict_returns_alternatives(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, naming, _store = _service(tmp_path, monkeypatch)
    first = _installer(ap, meta, _package(name='create-skill'), tmp_path)
    second = _installer(
        ap,
        meta,
        _package(name='review-skill', display='审校技能'),
        tmp_path,
    )
    asyncio.run(first.auto_install_url('https://example.com/a.zip', actor='tester'))
    asyncio.run(second.auto_install_url('https://example.com/b.zip', actor='tester'))
    with pytest.raises(SkillNamingError) as caught:
        asyncio.run(naming.rename('create-skill', '审校技能', actor='tester'))
    assert caught.value.code == 'display_name_conflict'
    assert caught.value.details['alternatives']
    assert '审校技能' not in caught.value.details['alternatives']


def test_naming_and_rename_api(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, naming, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(), tmp_path)
    asyncio.run(
        installer.auto_install_url('https://example.com/create-skill.zip', actor='tester')
    )
    second = _installer(
        ap,
        meta,
        _package(name='review-skill', display='审校技能'),
        tmp_path,
    )
    asyncio.run(second.auto_install_url('https://example.com/review.zip', actor='tester'))
    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    client = app.test_client()

    async def run() -> None:
        response = await client.get(
            '/api/product/settings/extensions/skills/create-skill/naming'
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['naming']['suggested_name'] == '创建技能'

        response = await client.post(
            '/api/product/settings/extensions/skills/create-skill/rename',
            json={'display_name': '创建技能'},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['ok'] is True and payload['display_name'] == '创建技能'
        assert payload['naming']['name_confirmed'] is True

        response = await client.post(
            '/api/product/settings/extensions/skills/create-skill/rename',
            json={'display_name': 'Create Skill'},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['display_name'] == 'Create Skill'

        response = await client.post(
            '/api/product/settings/extensions/skills/create-skill/rename',
            json={'accept_suggestion': True},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        assert payload['display_name'] == '创建技能'

        response = await client.post(
            '/api/product/settings/extensions/skills/create-skill/rename',
            json={},
        )
        assert response.status_code == 400

        response = await client.post(
            '/api/product/settings/extensions/skills/create-skill/rename',
            json={'display_name': '审校技能'},
        )
        assert response.status_code == 409
        payload = await response.get_json()
        assert payload['code'] == 'display_name_conflict'
        assert payload['details']['alternatives']

    asyncio.run(run())
    catalog = asyncio.run(_service_inst.catalog())
    assert catalog['create-skill']['name'] == '创建技能'
    assert 'Create Skill' in catalog['create-skill']['aliases']
    assert '创建可复用技能' not in catalog['create-skill']['aliases']
    install = meta.get_install('create-skill')
    assert install['name_confirmed'] == 1
    assert install['name'] == 'create-skill'
    rows = {row['id']: row for row in _skills_payload(ap)}
    assert rows['create-skill']['name'] == '创建技能'
    assert 'Create Skill' in rows['create-skill']['aliases']
