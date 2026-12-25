"""T1-7：自动安装开关、许可/脚本分支、改造器与对话自动安装。"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import socket
import sqlite3
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from langbot_plugin.skill_store import SkillStore
from quart import Quart

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import SkillInstaller, SkillInstallError
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.product.webchat import ProductWebChatService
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
    name: str = 'ext-demo',
    *,
    license_name: str | None = 'MIT',
    description: bool = True,
    body: str = '# 外部示例\n\n按步骤检查并交付。',
) -> str:
    lines = [
        '---',
        f'name: {name}',
        'display_name: 外部示例',
        'kind: writing',
        'triggers: [外部示例]',
        'summary: 外部示例技能',
        'version: 1.2.3',
    ]
    if description:
        lines.append('description: 用于验证 URL 安装的外部纯文本技能包（触发词：外部示例）')
    if license_name is not None:
        lines.append(f'license: {license_name}')
    lines += ['---', '', body, '']
    return '\n'.join(lines)


def _zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _package(files: dict[str, str | bytes] | None = None, **kwargs) -> bytes:
    merged: dict[str, str | bytes] = {'SKILL.md': _skill_text(**kwargs)}
    if files:
        merged.update(files)
    return _zip(merged)


def _patch_dns(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443))]

    monkeypatch.setattr(socket, 'getaddrinfo', fake_getaddrinfo)


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('test-skill-auto-install'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    return ap, service, meta, manager, store


def _transport(data: bytes, *, content_type: str = 'application/zip') -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=data, headers={'content-type': content_type})

    return httpx.MockTransport(handler)


def _installer(ap, meta, data, tmp_path, *, content_type: str = 'application/zip'):
    return SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(data, content_type=content_type),
        transform_root=tmp_path / 'transforms',
    )


def test_auto_install_standard_can_be_disabled_without_download(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)

    def fail(request):
        raise AssertionError('自动安装关闭时不应下载或安装')

    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=httpx.MockTransport(fail),
        transform_root=tmp_path / 'transforms',
    )
    meta.write_settings(auto_install=False, actor='tester')
    result = asyncio.run(
        installer.auto_install_url('https://example.com/skill.zip', actor='tester')
    )
    assert result['installed'] is False
    assert result['decision'] == 'auto_install_disabled'
    assert 'ext-demo' not in asyncio.run(service.catalog())
    settings_audit = meta.list_audit(action='skill_settings')
    assert settings_audit and settings_audit[0]['actor'] == 'tester'


def test_auto_install_standard_when_enabled(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(), tmp_path)
    result = asyncio.run(
        installer.auto_install_url('https://example.com/skill.zip', actor='tester')
    )
    assert result['installed'] is True
    assert result['decision'] == 'installed'
    assert 'ext-demo' in asyncio.run(service.catalog())
    audit = meta.list_audit(target='ext-demo')
    assert audit and audit[0]['action'] == 'skill.install.url'
    assert audit[0]['actor'] == 'tester'


def test_missing_license_needs_confirmation_and_no_fake_license(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(license_name=None), tmp_path)
    result = asyncio.run(
        installer.auto_install_url('https://example.com/no-license.zip', actor='tester')
    )
    assert result['installed'] is False
    assert result['decision'] == 'needs_license_confirmation'
    assert result['requires_confirmation'] is True
    assert 'ext-demo' not in asyncio.run(service.catalog())

    installed = asyncio.run(
        installer.install_url(
            'https://example.com/no-license.zip', actor='tester', confirm_local_use=True
        )
    )
    assert installed['installed'] is True
    assert installed['skill']['license'] == ''
    assert installed['skill']['license_declared'] is False
    assert installed['skill']['license_confirmed_local_use'] is True
    catalog = asyncio.run(service.catalog())
    assert 'ext-demo' in catalog
    assert catalog['ext-demo']['source'] == 'external'
    assert meta.get_install('ext-demo')['license_declared'] == 0
    paths = {
        str(entry.get('path') or '')
        for entry in store.list_skill_resources('ext-demo').get('entries', [])
        if not entry.get('is_dir')
    }
    assert 'LICENSE' not in paths
    actions = {row['action'] for row in meta.list_audit(target='ext-demo')}
    assert 'skill.license.local_use_confirmed' in actions


def test_scripts_go_to_plugin_branch_and_never_execute(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    marker = tmp_path / 'script-ran.txt'
    data = _package({'scripts/run.py': f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n"})
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, data, tmp_path)

    result = asyncio.run(
        installer.auto_install_url('https://example.com/script.zip', actor='tester')
    )
    assert result['installed'] is False
    assert result['decision'] == 'plugin_required'
    assert result['branch'] == 'plugin'
    assert result['auto_executed'] is False
    assert 'upload' in result['plugin_install']['endpoint']
    assert 'ext-demo' not in asyncio.run(service.catalog())
    assert not marker.exists()

    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/script.zip'))
    assert caught.value.code == 'script_requires_confirm'
    assert caught.value.details['branch'] == 'plugin'
    assert caught.value.details['auto_executed'] is False
    assert not marker.exists()


def test_transform_preview_preserves_original_then_installs_only_after_confirmation(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, store = _service(tmp_path, monkeypatch)
    original = _package(
        {'notes.txt': '原有随包说明\n'},
        description=False,
        body='# 外部示例\n\n原始正文第一句。\n\n不得改写这段正文。\n',
    )
    installer = _installer(ap, meta, original, tmp_path)
    result = asyncio.run(
        installer.auto_install_url('https://example.com/no-description.zip', actor='tester')
    )
    assert result['installed'] is False
    assert result['decision'] == 'needs_transform'
    assert result['requires_confirmation'] is True
    assert result['changes'][0]['field'] == 'description'
    assert result['changes'][0]['generated'] is True
    assert '由智能体补写' in result['changes'][0]['after']
    assert 'ext-demo' not in asyncio.run(service.catalog())

    directory = tmp_path / 'transforms' / result['transform_id']
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['preserved']['license_not_added'] is True
    assert manifest['preserved']['body_unchanged'] is True
    assert manifest['before_sha256'] == result['before_sha256']
    assert manifest['after_sha256'] == result['after_sha256']
    assert (directory / 'original.zip').read_bytes() == original
    assert (directory / 'transformed.zip').is_file()

    preview_skill = zipfile.ZipFile(io.BytesIO((directory / 'transformed.zip').read_bytes()))
    preview_text = preview_skill.read('SKILL.md').decode('utf-8')
    assert '原始正文第一句。' in preview_text
    assert '不得改写这段正文。' in preview_text
    assert '由智能体补写' in preview_text
    assert 'notes.txt' in preview_skill.namelist()
    preview_skill.close()

    installed = asyncio.run(
        installer.install_transform(result['transform_id'], actor='tester')
    )
    assert installed['installed'] is True
    assert installed['transform']['transform_id'] == result['transform_id']
    assert 'ext-demo' in asyncio.run(service.catalog())
    content = store.read_skill_resource('ext-demo', 'SKILL.md')['content']
    assert '由智能体补写' in content
    assert '不得改写这段正文。' in content
    actions = {row['action'] for row in meta.list_audit(target='ext-demo')}
    assert {'skill.transform.preview', 'skill.transform.install'} <= actions


def test_transform_preview_and_install_redact_url_query_and_fragment(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    token = 'preview-secret-543'  # test placeholder
    fragment = 'frag-secret-543'
    clean = 'https://example.com/no-description.zip'
    installer = _installer(ap, meta, _package(description=False), tmp_path)

    preview = asyncio.run(
        installer.auto_install_url(f'{clean}?token={token}#{fragment}', actor='tester')
    )

    assert preview['decision'] == 'needs_transform'
    assert token not in json.dumps(preview, ensure_ascii=False)
    assert fragment not in json.dumps(preview, ensure_ascii=False)
    directory = tmp_path / 'transforms' / preview['transform_id']
    manifest_text = (directory / 'manifest.json').read_text(encoding='utf-8')
    manifest = json.loads(manifest_text)
    assert manifest['source_url'] == clean
    assert token not in manifest_text
    assert fragment not in manifest_text
    preview_audit = meta.list_audit(action='skill.transform.preview')
    assert preview_audit
    preview_detail = json.loads(preview_audit[-1]['detail'])
    assert preview_detail['source_url'] == clean
    assert token not in preview_audit[-1]['detail']
    assert fragment not in preview_audit[-1]['detail']

    installed = asyncio.run(installer.install_transform(preview['transform_id'], actor='tester'))

    assert installed['installed'] is True
    assert installed['skill']['source_url'] == clean
    assert installed['skill']['final_url'] == clean
    assert token not in json.dumps(installed, ensure_ascii=False)
    assert fragment not in json.dumps(installed, ensure_ascii=False)
    assert meta.get_install('ext-demo')['source_url'] == clean
    versions = meta.list_versions('ext-demo')
    assert versions and all(row['source_url'] == clean for row in versions)
    audits = meta.list_audit(target='ext-demo')
    assert audits
    for row in audits:
        assert token not in row['detail']
        assert fragment not in row['detail']
    with sqlite3.connect(tmp_path / 'product.db') as connection:
        blob = '\n'.join(
            [
                *(
                    row[0]
                    for row in connection.execute('SELECT source_url FROM kbx_skill_install')
                ),
                *(
                    row[0]
                    for row in connection.execute('SELECT source_url FROM kbx_skill_version')
                ),
                *(
                    row[0]
                    for row in connection.execute('SELECT detail FROM kbx_audit_log')
                ),
            ]
        )
    assert token not in blob
    assert fragment not in blob


def test_direct_transform_preview_redacts_url_query_and_fragment(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    token = 'direct-preview-secret-543'  # test placeholder
    fragment = 'direct-frag-secret-543'
    installer = _installer(ap, meta, _package(description=False), tmp_path)

    result = asyncio.run(
        installer.preview_transform_url(
            f'https://example.com/direct-preview.zip?token={token}#{fragment}',
            actor='tester',
        )
    )

    assert result['decision'] == 'needs_transform'
    assert token not in json.dumps(result, ensure_ascii=False)
    assert fragment not in json.dumps(result, ensure_ascii=False)
    directory = tmp_path / 'transforms' / result['transform_id']
    manifest_text = (directory / 'manifest.json').read_text(encoding='utf-8')
    manifest = json.loads(manifest_text)
    assert manifest['source_url'] == 'https://example.com/direct-preview.zip'
    assert token not in manifest_text
    assert fragment not in manifest_text
    audit = meta.list_audit(action='skill.transform.preview')
    assert audit
    detail = json.loads(audit[-1]['detail'])
    assert detail['source_url'] == 'https://example.com/direct-preview.zip'
    assert token not in audit[-1]['detail']
    assert fragment not in audit[-1]['detail']


def test_auto_install_disabled_branch_redacts_url_query_and_fragment(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = _installer(ap, meta, _package(), tmp_path)
    meta.write_settings(auto_install=False, actor='tester')

    result = asyncio.run(
        installer.auto_install_url(
            'https://example.com/skill.zip?token=branch-secret-543#frag-secret-543',
            actor='tester',
        )
    )

    assert result['decision'] == 'auto_install_disabled'
    assert 'branch-secret-543' not in json.dumps(result, ensure_ascii=False)
    assert 'frag-secret-543' not in json.dumps(result, ensure_ascii=False)
    audit = meta.list_audit(action='skill.install.branch')
    assert audit
    detail = json.loads(audit[-1]['detail'])
    assert detail['source_url'] == 'https://example.com/skill.zip'
    assert 'branch-secret-543' not in audit[-1]['detail']
    assert 'frag-secret-543' not in audit[-1]['detail']


def test_unsafe_transform_stops_without_installing(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    data = _zip({
        'SKILL.md': '---\ndisplay_name: 没有 name\nlicense: MIT\n---\n# x\n',
    })
    installer = _installer(ap, meta, data, tmp_path)
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(
            installer.preview_transform_url('https://example.com/unsafe.zip', actor='tester')
        )
    assert caught.value.code == 'invalid_package'
    assert 'ext-demo' not in asyncio.run(service.catalog())
    assert not (tmp_path / 'transforms').exists()


def test_transform_with_missing_license_still_requires_local_use_confirmation(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, store = _service(tmp_path, monkeypatch)
    installer = _installer(
        ap,
        meta,
        _package(description=False, license_name=None),
        tmp_path,
    )
    result = asyncio.run(
        installer.preview_transform_url('https://example.com/no-desc-license.zip', actor='tester')
    )
    assert result['decision'] == 'needs_transform'
    assert result['license_missing'] is True
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_transform(result['transform_id'], actor='tester'))
    assert caught.value.code == 'license_missing'
    assert 'ext-demo' not in asyncio.run(service.catalog())

    installed = asyncio.run(
        installer.install_transform(
            result['transform_id'], actor='tester', confirm_local_use=True
        )
    )
    assert installed['installed'] is True
    assert installed['skill']['license_declared'] is False
    assert installed['skill']['license_confirmed_local_use'] is True
    paths = {
        str(entry.get('path') or '')
        for entry in store.list_skill_resources('ext-demo').get('entries', [])
        if not entry.get('is_dir')
    }
    assert 'LICENSE' not in paths


def test_router_accepts_bare_skill_package_link_but_not_writing_request() -> None:
    router = ProductRouter()
    assert router.classify('https://example.com/skill.zip')['kind'] == 'install'
    assert router.classify('看这个包：https://example.com/skill.zip')['kind'] == 'chat'
    assert router.classify('参考 https://example.com/skill.zip 写一份通知')['kind'] == 'writing'


class _ApiInstaller:
    def __init__(self) -> None:
        self.installed: list[dict] = []
        self.settings = {'auto_install': True, 'ask_name': True}

    async def install_url(self, url, *, actor='local-service', confirm_local_use=False):
        self.installed.append(
            {'url': url, 'actor': actor, 'confirm_local_use': confirm_local_use}
        )
        if not confirm_local_use:
            raise SkillInstallError('缺少许可证', 'license_missing')
        return {'ok': True, 'installed': True, 'decision': 'installed', 'skill': {'name': 'demo'}}

    async def get_settings(self):
        return dict(self.settings)

    async def write_settings(self, *, auto_install=None, ask_name=None, actor='local-service'):
        if auto_install is not None:
            self.settings['auto_install'] = auto_install
        if ask_name is not None:
            self.settings['ask_name'] = ask_name
        return {**self.settings, 'audit_id': 9}

    async def preview_transform_url(self, url, *, actor='local-service'):
        return {
            'ok': True,
            'decision': 'needs_transform',
            'transform_id': 'a' * 24,
            'changes': [{'field': 'description'}],
        }

    async def install_transform(self, transform_id, *, actor='local-service', confirm_local_use=False):
        return {
            'ok': True,
            'installed': True,
            'transform': {'transform_id': transform_id},
            'confirm_local_use': confirm_local_use,
        }


def test_settings_and_transform_api_and_license_confirmation() -> None:
    installer = _ApiInstaller()
    ap = SimpleNamespace(product_skill_installer=installer, logger=None)
    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    client = app.test_client()

    async def run() -> None:
        response = await client.get('/api/product/settings/extensions/skills/settings')
        assert response.status_code == 200
        assert (await response.get_json())['settings']['auto_install'] is True

        response = await client.post(
            '/api/product/settings/extensions/skills/settings',
            json={'auto_install': False},
        )
        assert response.status_code == 200
        assert (await response.get_json())['settings']['auto_install'] is False

        response = await client.post(
            '/api/product/settings/extensions/skills/install-url',
            json={'url': 'https://example.com/demo.zip', 'confirm_local_use': True},
        )
        assert response.status_code == 200
        assert installer.installed and installer.installed[0]['confirm_local_use'] is True

        response = await client.post(
            '/api/product/settings/extensions/skills/transform',
            json={'url': 'https://example.com/no-desc.zip'},
        )
        assert response.status_code == 200
        payload = await response.get_json()
        transform_id = payload['transform_id']

        response = await client.post(
            f'/api/product/settings/extensions/skills/transforms/{transform_id}/install',
            json={'confirm_local_use': True},
        )
        assert response.status_code == 200
        assert (await response.get_json())['installed'] is True

    asyncio.run(run())


class _ChatConversations:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.appends: list[dict] = []

    async def ensure(self, workspace_uuid, conversation_uuid=None, **kwargs):
        conversation_uuid = conversation_uuid or 'conv-1'
        row = self.rows.get(conversation_uuid)
        if row is None:
            row = {
                'id': conversation_uuid,
                'uuid': conversation_uuid,
                'workspace_uuid': workspace_uuid,
                'title': kwargs.get('title') or '新对话',
                'kind': kwargs.get('kind') or 'chat',
                'source': kwargs.get('source') or 'web',
                'agent_uuid': 'agent-1',
                'model_uuid': None,
                'material_sid': conversation_uuid,
                'legacy': False,
                'read_only': False,
                'archived': False,
                'meta': None,
            }
            self.rows[conversation_uuid] = row
        return row

    async def get(self, workspace_uuid, conversation_uuid):
        return self.rows.get(conversation_uuid)

    async def touch(self, workspace_uuid, conversation_uuid, *, title=None):
        return None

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

    async def append_message(self, workspace_uuid, conversation_uuid, **kwargs):
        self.appends.append(kwargs)


class _ChatInstaller:
    async def auto_install_url(self, url, *, actor='chat-assistant'):
        return {
            'ok': True,
            'installed': True,
            'decision': 'installed',
            'skill': {
                'name': 'demo',
                'display_name': '示例技能',
                'source_url': url,
                'version': '1.2.3',
            },
        }


def test_chat_install_route_auto_installs_without_llm(monkeypatch) -> None:
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    conversations = _ChatConversations()
    ap = SimpleNamespace(
        workspace_service=_WorkspaceService(),
        product_skill_installer=_ChatInstaller(),
        logger=logging.getLogger('test-chat-install'),
    )
    service = ProductWebChatService(ap, conversations=conversations)
    service.local_account_uuid = 'acct-1'

    async def run():
        return [
            event
            async for event in service.stream_events(
                '帮我安装这个技能：https://example.com/skill.zip'
            )
        ]

    events = asyncio.run(run())
    assert any(
        event.get('type') == 'text_delta' and '已自动安装' in str(event.get('text') or '')
        for event in events
    )
    assert any(event.get('type') == 'run_end' and event.get('status') == 'completed' for event in events)
    assert len(conversations.appends) == 2
    assert {item['role'] for item in conversations.appends} == {'user', 'assistant'}
