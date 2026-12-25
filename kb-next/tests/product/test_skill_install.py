"""T1-6：URL 安装通道、安全校验、入口分流与对话工具。"""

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

from langbot.pkg.product.extensions import ExtensionCenter, ExtensionError
from langbot.pkg.product.router import ProductRouter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import (
    SkillInstaller,
    SkillInstallError,
    analyze_skill_package,
    validate_public_https,
)
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skill_naming import SkillNamingService
from langbot.pkg.product.skill_tools import invoke as invoke_skill_tool
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.product.webchat import ProductWebChatService
from langbot.pkg.product.writing import ROLE_ALLOWED_TOOLS, ROLE_TOOL_NAMES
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
    display: str = '外部示例',
    license_name: str | None = 'MIT',
    body: str = '# 外部示例\n\n按步骤检查并交付。',
    tests: str | None = None,
) -> str:
    lines = ['---', f'name: {name}', f'display_name: {display}',
             'description: 用于验证 URL 安装的外部纯文本技能包（触发词：外部示例）',
             'kind: writing', 'triggers: [外部示例]', 'summary: 外部示例技能',
             'version: 1.2.3']
    if license_name is not None:
        lines.append(f'license: {license_name}')
    if tests is not None:
        lines.append(f'tests: {tests}')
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
        logger=logging.getLogger('test-skill-install'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    ap.product_skill_installer = SkillInstaller(ap, meta_store=meta)
    return ap, service, meta, manager, store


def _transport(data: bytes, *, content_type: str = 'application/zip') -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=data, headers={'content-type': content_type})

    return httpx.MockTransport(handler)


def test_router_separates_skill_install_from_writing() -> None:
    router = ProductRouter()
    installed = router.classify('帮我安装这个技能：https://example.com/skill.zip')
    assert installed['kind'] == 'install'
    assert installed['is_task'] is False
    assert router.classify('写一份关于安装技能的通知，参考 https://example.com/skill.zip')['kind'] == 'writing'
    assert router.classify('写一个关于安装技能的通知，参考 https://example.com/skill.zip')['kind'] == 'writing'
    assert router.classify('/写一份通知')['kind'] == 'command'


@pytest.mark.parametrize(
    ('url', 'code'),
    [
        ('http://example.com/skill.zip', 'unsupported_scheme'),
        ('ftp://example.com/skill.zip', 'unsupported_scheme'),
        ('file:///etc/passwd', 'unsupported_scheme'),
        ('https://user:secret@example.com/skill.zip', 'invalid_url'),
        ('https://127.0.0.1/skill.zip', 'private_network'),
        ('https://10.0.0.5/skill.zip', 'private_network'),  # test placeholder
        ('https://[::1]/skill.zip', 'private_network'),
        ('https://localhost/skill.zip', 'private_network'),
        ('https://example.local/skill.zip', 'private_network'),
    ],
)
def test_url_gate_rejects_non_public_or_non_https(url: str, code: str) -> None:
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(validate_public_https(url))
    assert caught.value.code == code


def test_url_gate_checks_all_resolved_addresses(monkeypatch) -> None:
    answers = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443)),
    ]
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: answers)
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(validate_public_https('https://mixed.example/skill.zip'))
    assert caught.value.code == 'private_network'


def test_standard_url_install_publishes_and_refreshes_without_restart(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, manager, store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))

    result = asyncio.run(installer.install_url('https://example.com/skill.zip', actor='tester'))

    assert result['ok'] is True and result['installed'] is True
    assert result['restart_required'] is False
    assert result['skill']['name'] == 'ext-demo'
    assert result['skill']['source'] == 'external'
    assert result['skill']['license'] == 'MIT'
    assert result['skill']['version'] == '1.2.3'
    assert len(result['skill']['sha256']) == 64
    assert all(ch in '0123456789abcdef' for ch in result['skill']['sha256'])

    assert manager.reloads >= 1
    catalog = asyncio.run(service.catalog())
    assert 'ext-demo' in catalog
    assert catalog['ext-demo']['source'] == 'external'
    assert catalog['ext-demo']['license'] == 'MIT'

    row = meta.get_meta('ext-demo')
    assert row is not None
    assert row['source'] == 'external'
    assert row['revision'] == result['skill']['revision']
    install = meta.get_install('ext-demo')
    assert install['source_kind'] == 'url'
    assert install['source_url'] == 'https://example.com/skill.zip'
    assert install['license_declared'] == 1
    assert install['version'] == '1.2.3'
    audit = meta.list_audit(target='ext-demo')
    assert audit and audit[0]['action'] == 'skill.install.url'
    assert audit[0]['actor'] == 'tester'
    assert 'ext-demo' in {item['name'] for item in store.list_skills()}

    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/skill.zip'))
    assert caught.value.code == 'already_installed'


def test_markdown_url_install_works(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(_skill_text().encode(), content_type='text/markdown'),
    )
    result = asyncio.run(installer.install_url('https://example.com/SKILL.md'))
    assert result['skill']['name'] == 'ext-demo'
    assert 'ext-demo' in asyncio.run(service.catalog())


def test_legacy_zip_upload_still_installs_as_user_source(tmp_path, monkeypatch) -> None:
    ap, service, _meta, manager, _store = _service(tmp_path, monkeypatch)
    result = asyncio.run(ap.product_extensions.install_skill_zip(_package(), 'skill.zip'))
    assert result['name'] == 'ext-demo'
    assert manager.reloads >= 1
    catalog = asyncio.run(service.catalog())
    assert catalog['ext-demo']['source'] == 'user'


def test_uploaded_zip_writes_meta_and_supports_rename_and_toggle(tmp_path, monkeypatch) -> None:
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    naming = SkillNamingService(ap, skills=service, meta_store=meta)
    ap.product_skill_naming = naming

    result = asyncio.run(ap.product_extensions.install_skill_zip(_package(), 'skill.zip'))

    assert result['name'] == 'ext-demo'
    catalog = asyncio.run(service.catalog())
    assert catalog['ext-demo']['source'] == 'user'
    row = meta.get_meta('ext-demo')
    assert row is not None
    assert row['source'] == 'user'
    assert row['revision'] == result['published']['revision']
    install = meta.get_install('ext-demo')
    assert install is not None
    assert install['source_kind'] == 'upload'
    assert install['source_url'] == ''
    assert install['license'] == 'MIT'
    assert install['license_declared'] == 1
    assert install['version'] == '1.2.3'
    assert install['enabled'] == 1
    assert meta.list_aliases('ext-demo')
    assert meta.list_versions('ext-demo')
    actions = [item['action'] for item in meta.list_audit(target='ext-demo')]
    assert 'skill.install.upload' in actions

    renamed = asyncio.run(naming.rename('ext-demo', '上传技能新名', actor='tester'))
    assert renamed['display_name'] == '上传技能新名'
    disabled = asyncio.run(naming.set_enabled('ext-demo', False, actor='tester'))
    assert disabled['enabled'] is False
    assert disabled['changed'] is True

    catalog = asyncio.run(service.catalog())
    assert catalog['ext-demo']['name'] == '上传技能新名'
    assert catalog['ext-demo']['enabled'] is False
    assert meta.get_meta('ext-demo')['display_name'] == '上传技能新名'
    assert meta.get_install('ext-demo')['display_name'] == '上传技能新名'
    assert meta.get_install('ext-demo')['enabled'] == 0


def test_uploaded_zip_uses_same_security_checks_as_url_channel(tmp_path, monkeypatch) -> None:
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)

    symlink = io.BytesIO()
    with zipfile.ZipFile(symlink, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('SKILL.md', _skill_text())
        link = zipfile.ZipInfo('link.md')
        link.external_attr = 0o120777 << 16
        archive.writestr(link, '/etc/passwd')
    cases = [
        (_package({'scripts/run.py': 'print(1)\n'}), 'script_requires_confirm'),
        (
            _package(body='# 示例\n\napi_key = "sk-proj-1234567890abcdefghijklmnop"\n'),  # test placeholder
            'credential_detected',
        ),
        (_zip({'SKILL.md': _skill_text(), '../escape.md': 'x'}), 'extension_archive_invalid'),
        (_zip({'SKILL.md': _skill_text(), 'payload.zip': b'PK\x03\x04bad'}), 'extension_archive_invalid'),
        (
            _zip({'SKILL.md': '---\nname: ext-demo\nlicense: MIT\n---\n\n# 无描述\n'}),
            'extension_skill_invalid',
        ),
        (symlink.getvalue(), 'extension_archive_invalid'),
        (_package(body='# 长稿\n\n' + 'x' * 100001), 'extension_skill_invalid'),
        (_package(license_name=None), 'extension_license_missing'),
    ]
    for data, expected_code in cases:
        with pytest.raises(ExtensionError) as caught:
            asyncio.run(ap.product_extensions.install_skill_zip(data, 'skill.zip'))
        assert caught.value.code == expected_code
        assert meta.get_meta('ext-demo') is None
        assert 'ext-demo' not in asyncio.run(service.catalog())
    with pytest.raises(ExtensionError) as caught:
        asyncio.run(ap.product_extensions.install_skill_zip(_package(), 'skill.txt'))
    assert caught.value.code == 'extension_skill_invalid'


def test_prepared_zip_publish_skips_reanalysis_and_meta_sync(tmp_path, monkeypatch) -> None:
    import langbot.pkg.product.skill_install as skill_install

    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    rewritten, _name = ap.product_extensions._prepare_skill_zip(_package(), source='external')

    def _unexpected(*args, **kwargs):
        raise AssertionError('prepared=True 不应重复分析')

    monkeypatch.setattr(skill_install, 'analyze_skill_package', _unexpected)
    result = asyncio.run(
        ap.product_extensions.install_skill_zip(
            rewritten, 'skill.zip', source='external', prepared=True, name='ext-demo'
        )
    )
    assert result['name'] == 'ext-demo'
    assert meta.get_meta('ext-demo') is None
    catalog = asyncio.run(service.catalog())
    assert catalog['ext-demo']['source'] == 'external'


def test_published_skill_record_accepts_dict_and_list_shapes() -> None:
    from langbot.pkg.product.skill_install import published_skill_record

    skill = {'name': 'ext-demo', 'revision': 'sha256:abc'}
    assert published_skill_record(skill) == skill
    assert published_skill_record([skill]) == skill
    assert published_skill_record([{'name': 'other'}, {'skill': skill}], name='ext-demo') == skill


def test_url_and_upload_accept_list_shaped_repository_result(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)

    class _ListRepo:
        def __init__(self, inner) -> None:
            self.inner = inner

        async def import_skill_zip(self, context, file_bytes, data, *, base_revision=None):
            result = await self.inner.import_skill_zip(
                context, file_bytes, data, base_revision=base_revision
            )
            return [result]

        def __getattr__(self, item):
            return getattr(self.inner, item)

    ap.skill_repository = _ListRepo(ap.skill_repository)
    installer = SkillInstaller(
        ap, meta_store=meta, transport=_transport(_package(name='url-list-demo'))
    )
    url_result = asyncio.run(installer.install_url('https://example.com/list-demo.zip'))
    assert url_result['skill']['name'] == 'url-list-demo'
    assert url_result['skill']['revision']
    assert meta.get_install('url-list-demo')['source_kind'] == 'url'

    upload_result = asyncio.run(
        ap.product_extensions.install_skill_zip(_package(name='upload-list-demo'), 'skill.zip')
    )
    assert upload_result['name'] == 'upload-list-demo'
    assert upload_result['published']['revision']
    assert meta.get_meta('upload-list-demo')['source'] == 'user'


def test_install_tool_is_chat_only() -> None:
    assert 'skill_install_url' in ProductWebChatService._default_chat_tools()
    assert 'skill_install_url' not in ROLE_ALLOWED_TOOLS
    assert 'skill_install_url' not in ROLE_TOOL_NAMES


def test_existing_default_chat_agent_gets_install_tool_without_overwriting_custom_tools() -> None:
    defaults = ProductWebChatService._default_chat_tools()
    new_tools = {'skill_install_url', 'skill_search_candidates'}
    legacy = [name for name in defaults if name not in new_tools]

    class _AgentService:
        def __init__(self, tools):
            self.tools = list(tools)
            self.updated = None

        async def get_agent(self, context, uuid):
            return {'uuid': uuid, 'config': {'allowed_tools': list(self.tools)}}

        async def update_agent(self, context, uuid, patch):
            self.updated = patch
            self.tools = list((patch.get('config') or {}).get('allowed_tools') or [])

    service = _AgentService(legacy)
    fake = SimpleNamespace(
        ap=SimpleNamespace(agent_service=service),
        _default_chat_tools=ProductWebChatService._default_chat_tools,
    )
    asyncio.run(
        ProductWebChatService._upgrade_chat_install_tool(fake, 'ctx', 'agent-uuid')
    )
    assert service.tools.count('skill_install_url') == 1
    assert service.tools.count('skill_search_candidates') == 1

    custom = _AgentService([name for name in legacy if name != 'kb_search'])
    fake = SimpleNamespace(
        ap=SimpleNamespace(agent_service=custom),
        _default_chat_tools=ProductWebChatService._default_chat_tools,
    )
    asyncio.run(
        ProductWebChatService._upgrade_chat_install_tool(fake, 'ctx', 'agent-uuid')
    )
    assert custom.updated is None


def test_missing_or_invalid_license_are_rejected(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package(license_name=None)))
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/no-license.zip'))
    assert caught.value.code == 'license_missing'

    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(_package(license_name='NOT-A-REAL-LICENSE')),
    )
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/bad-license.zip'))
    assert caught.value.code == 'license_invalid'


def test_scripts_credentials_and_path_escape_are_rejected(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)

    cases = [
        (_package({'scripts/run.py': 'print(1)\n'}), 'script_requires_confirm'),
        (
            _package(body='# 示例\n\napi_key = "sk-proj-1234567890abcdefghijklmnop"\n'),  # test placeholder
            'credential_detected',
        ),
        (_zip({'SKILL.md': _skill_text(), '../escape.md': 'x'}), 'path_escape'),
        (_zip({'SKILL.md': _skill_text(), 'payload.zip': b'PK\x03\x04bad'}), 'unsupported_archive'),
    ]
    for data, code in cases:
        installer = SkillInstaller(ap, meta_store=meta, transport=_transport(data))
        with pytest.raises(SkillInstallError) as caught:
            asyncio.run(installer.install_url(f'https://example.com/{code}.zip'))
        assert caught.value.code == code
        assert 'sk-proj-' not in str(caught.value)


def test_limits_and_malformed_packages_are_rejected(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)

    for data, code in (
        (b'not a zip at all', 'unsupported_archive'),
        (_zip({'SKILL.md': '---\nname: bad name\ndescription: x\nlicense: MIT\n---\n'}), 'invalid_package'),
        (_zip({'SKILL.md': '---\nname: no-desc\nlicense: MIT\n---\n# hi\n'}), 'invalid_package'),
        (_zip({'README.md': 'no skill file'}), 'invalid_package'),
    ):
        installer = SkillInstaller(ap, meta_store=meta, transport=_transport(data))
        with pytest.raises(SkillInstallError) as caught:
            asyncio.run(installer.install_url('https://example.com/bad.zip'))
        assert caught.value.code == code

    monkeypatch.setattr('langbot.pkg.product.skill_install.MAX_ENTRIES', 2)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_zip({
        'SKILL.md': _skill_text(), 'a.txt': 'a', 'b.txt': 'b',
    })))
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/many.zip'))
    assert caught.value.code == 'too_many_entries'


def test_redirect_loop_to_private_is_blocked(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={'location': 'https://127.0.0.1/skill.zip'})

    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/skill.zip'))
    assert caught.value.code == 'redirect_blocked'


def test_download_connects_to_validated_ip_instead_of_reresolving(tmp_path, monkeypatch) -> None:
    """校验后 DNS 改答回环地址时，下载仍必须连到校验时的公网 IP。"""

    answers = iter(['93.184.216.34', '127.0.0.1'])
    monkeypatch.setattr(
        socket,
        'getaddrinfo',
        lambda *args, **kwargs: [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                '',
                (next(answers), 443),
            )
        ],
    )
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != '93.184.216.34':
            rebound = socket.getaddrinfo(request.url.host, 443)[0][4][0]
            raise AssertionError(f'下载重新解析域名并连到了 {rebound}')
        assert request.headers['host'] == 'example.com'
        assert request.extensions.get('sni_hostname') == 'example.com'
        return httpx.Response(200, content=_package())

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    data, _content_type, final_url = asyncio.run(
        installer._download('https://example.com/skill.zip')
    )
    assert data.startswith(b'PK')
    assert final_url == 'https://example.com/skill.zip'


def test_download_falls_back_across_validated_addresses_without_reresolving(
    tmp_path, monkeypatch
) -> None:
    """多地址仍可顺序回退，但整个下载只使用校验时那一组 IP，不再次解析。"""

    calls: list[str] = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        calls.append(host)
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.35', port or 443)),
        ]

    monkeypatch.setattr(socket, 'getaddrinfo', fake_getaddrinfo)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == '93.184.216.34':
            raise httpx.ConnectError('first address unavailable', request=request)
        assert request.headers['host'] == 'example.com'
        assert request.extensions.get('sni_hostname') == 'example.com'
        return httpx.Response(200, content=_package())

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    data, _content_type, _final_url = asyncio.run(
        installer._download('https://example.com/skill.zip')
    )
    assert data.startswith(b'PK')
    assert seen == ['93.184.216.34', '93.184.216.35']
    assert calls == ['example.com']


def test_download_pins_each_redirect_hop_against_dns_rebinding(tmp_path, monkeypatch) -> None:
    """每次跳转都重新校验并连接该跳自己的已验证 IP，不把域名交给连接层再解析。"""

    resolved = {
        'origin.example': iter(['93.184.216.34', '127.0.0.1']),
        'cdn.example': iter(['93.184.216.35', '127.0.0.1']),
    }

    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                '',
                (next(resolved[host]), port or 443),
            )
        ]

    monkeypatch.setattr(socket, 'getaddrinfo', fake_getaddrinfo)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    expected = {'origin.example': '93.184.216.34', 'cdn.example': '93.184.216.35'}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers['host']
        if request.url.host != expected[host]:
            rebound = socket.getaddrinfo(request.url.host, 443)[0][4][0]
            raise AssertionError(f'重定向后重新解析域名并连到了 {rebound}')
        assert request.extensions.get('sni_hostname') == host
        if host == 'origin.example':
            return httpx.Response(
                302, headers={'location': 'https://cdn.example/skill.zip'}
            )
        return httpx.Response(200, content=_package())

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    data, _content_type, final_url = asyncio.run(
        installer._download('https://origin.example/skill.zip')
    )
    assert data.startswith(b'PK')
    assert final_url == 'https://cdn.example/skill.zip'


def test_download_not_found_and_network_errors(monkeypatch, tmp_path) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=httpx.MockTransport(lambda request: httpx.Response(404)),
    )
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/missing.zip'))
    assert caught.value.code == 'not_found'


def test_download_size_limit_and_redirect_limit(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    monkeypatch.setattr('langbot.pkg.product.skill_install.MAX_DOWNLOAD_BYTES', 100)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/skill.zip'))
    assert caught.value.code == 'too_large'

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={'location': 'https://example.com/loop.zip'})

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/loop.zip'))
    assert caught.value.code == 'redirect_blocked'


def test_license_file_alone_is_accepted(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    data = _package(
        {'LICENSE': 'MIT License\n\nCopyright (c) example\n'}, license_name=None
    )
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(data))
    result = asyncio.run(installer.install_url('https://example.com/license-file.zip'))
    assert result['skill']['license'] == 'MIT'
    assert result['skill']['license_declared'] is True
    assert result['skill']['license_source'] == 'license_file_spdx'
    assert meta.get_install('ext-demo')['license'] == 'MIT'
    assert 'ext-demo' in asyncio.run(service.catalog())


def test_unrecognized_license_file_records_explicit_fallback(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    data = _package(
        {'LICENSE': 'Custom internal terms; all rights reserved.\n'}, license_name=None
    )
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(data))
    result = asyncio.run(installer.install_url('https://example.com/custom-license.zip'))
    assert result['skill']['license'] == '包内 LICENSE（未识别 SPDX）'
    assert result['skill']['license_declared'] is True
    assert result['skill']['license_source'] == 'license_file_unrecognized'
    assert meta.get_install('ext-demo')['license'] == '包内 LICENSE（未识别 SPDX）'
    assert 'ext-demo' in asyncio.run(service.catalog())


def test_chat_tool_returns_actionable_message(monkeypatch, tmp_path) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    ap.product_skill_installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))
    message = asyncio.run(
        invoke_skill_tool(ap, 'skill_install_url', {'url': 'https://example.com/skill.zip'})
    )
    assert '已安装技能' in message
    assert '无需重启' in message


async def test_install_url_api_success_and_specific_error() -> None:
    class _Installer:
        async def install_url(self, url, *, actor='local-service'):
            if 'bad' in url:
                raise SkillInstallError('缺许可', 'license_missing')
            return {'ok': True, 'installed': True, 'skill': {'name': 'demo'}}

    ap = SimpleNamespace(product_skill_installer=_Installer(), logger=None)
    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    client = app.test_client()

    response = await client.post(
        '/api/product/settings/extensions/skills/install-url',
        json={'url': 'https://example.com/demo.zip'},
    )
    assert response.status_code == 200
    assert (await response.get_json())['skill']['name'] == 'demo'

    response = await client.post(
        '/api/product/settings/extensions/skills/install-url',
        json={'url': 'https://example.com/bad.zip'},
    )
    assert response.status_code == 400
    payload = await response.get_json()
    assert payload['ok'] is False and payload['code'] == 'license_missing'

    response = await client.post(
        '/api/product/settings/extensions/skills/install-url', json={}
    )
    assert response.status_code == 400
    assert (await response.get_json())['code'] == 'invalid_url'


def test_analyze_package_reports_specific_errors() -> None:
    with pytest.raises(SkillInstallError) as caught:
        analyze_skill_package(_zip({'SKILL.md': _skill_text(license_name=None)}))
    assert caught.value.code == 'license_missing'
    result = analyze_skill_package(_package())
    assert result['package_format'] == 'zip'
    assert result['name'] == 'ext-demo'
    assert result['license_declared'] is True


def test_uninstall_cleans_metadata_and_reinstall_succeeds(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))

    first = asyncio.run(installer.install_url('https://example.com/skill.zip', actor='tester'))
    assert first['installed'] is True
    assert meta.get_meta('ext-demo') is not None
    assert meta.get_install('ext-demo') is not None
    assert meta.list_aliases('ext-demo')

    removal = asyncio.run(ap.product_extensions.uninstall_skill('ext-demo'))

    assert removal['removed'] is True
    assert removal['metadata_cleanup']['removed'] is True
    assert meta.get_meta('ext-demo') is None
    assert meta.get_install('ext-demo') is None
    assert meta.list_aliases('ext-demo') == []
    assert meta.list_versions('ext-demo')
    assert 'ext-demo' not in asyncio.run(service.catalog(force=True))
    actions = [row['action'] for row in meta.list_audit(target='ext-demo')]
    assert 'skill.install.url' in actions
    assert 'skill.install.acceptance' in actions
    assert 'skill.uninstall.cleanup' in actions

    second = asyncio.run(installer.install_url('https://example.com/skill.zip', actor='tester'))
    assert second['installed'] is True
    assert second['stale_metadata_cleanup'] is None
    assert meta.get_meta('ext-demo') is not None


def test_install_recovers_stale_metadata_left_by_old_uninstall(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, service, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))

    asyncio.run(installer.install_url('https://example.com/skill.zip', actor='tester'))
    # 复现 T1-9 的旧卸载：只删仓库记录、不删 kbx_skill_* 当前索引。
    async def old_uninstall():
        context = await service._context()
        await service._repository().delete_skill(context, 'ext-demo')
        await service.catalog(force=True)

    asyncio.run(old_uninstall())
    assert meta.get_meta('ext-demo') is not None
    assert 'ext-demo' not in asyncio.run(service.catalog())

    recovered = asyncio.run(installer.install_url('https://example.com/skill.zip', actor='tester'))

    assert recovered['installed'] is True
    stale = recovered['stale_metadata_cleanup']
    assert stale and stale['removed'] is True
    assert stale['history_retained'] >= 1
    actions = [row['action'] for row in meta.list_audit(target='ext-demo')]
    assert 'skill.install.stale_cleanup' in actions
    assert 'ext-demo' in asyncio.run(service.catalog())


def test_rejected_package_is_audited_without_leaking_secret(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    secret = 'sk-proj-1234567890abcdefghijklmnop'  # test placeholder
    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(_package(body=f'# 示例\n\napi_key = "{secret}"\n')),
    )

    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(installer.install_url('https://example.com/secret.zip?token=leak'))

    assert caught.value.code == 'credential_detected'
    audit = meta.list_audit(action='skill.install.rejected')
    assert len(audit) == 1
    detail = json.loads(audit[0]['detail'])
    assert audit[0]['result'] == 'rejected'
    assert detail['entry'] == 'install_url'
    assert detail['code'] == 'credential_detected'
    assert detail['source_url'] == 'https://example.com/secret.zip'
    assert secret not in audit[0]['detail']
    assert 'leak' not in audit[0]['detail']


def test_install_url_redacts_query_and_fragment_from_storage_audit_and_response(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    token = 'install-secret-543'  # test placeholder
    signature = 'sig-secret-543'
    fragment = 'frag-secret-543'
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen['query'] = request.url.query.decode()
        seen['host'] = request.headers.get('host', '')
        return httpx.Response(200, content=_package())

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(
        installer.install_url(
            f'https://example.com/skill.zip?token={token}&signature={signature}#{fragment}',
            actor='tester',
        )
    )

    assert result['installed'] is True
    assert seen == {
        'query': f'token={token}&signature={signature}',
        'host': 'example.com',
    }
    clean = 'https://example.com/skill.zip'
    assert result['skill']['source_url'] == clean
    assert result['skill']['final_url'] == clean
    serialized = json.dumps(result, ensure_ascii=False)
    for secret in (token, signature, fragment):
        assert secret not in serialized

    install = meta.get_install('ext-demo')
    assert install['source_url'] == clean
    versions = meta.list_versions('ext-demo')
    assert versions and all(row['source_url'] == clean for row in versions)
    audits = meta.list_audit(target='ext-demo')
    assert audits
    for row in audits:
        detail = json.loads(row['detail'])
        if 'source_url' in detail:
            assert detail['source_url'] == clean
        for secret in (token, signature, fragment):
            assert secret not in row['detail']

    with sqlite3.connect(tmp_path / 'product.db') as connection:
        install_urls = [
            row[0] for row in connection.execute('SELECT source_url FROM kbx_skill_install')
        ]
        version_urls = [
            row[0] for row in connection.execute('SELECT source_url FROM kbx_skill_version')
        ]
        audit_details = [
            row[0] for row in connection.execute('SELECT detail FROM kbx_audit_log')
        ]
    assert install_urls == [clean]
    assert version_urls and all(value == clean for value in version_urls)
    assert audit_details
    blob = '\n'.join([*install_urls, *version_urls, *audit_details])
    for secret in (token, signature, fragment):
        assert secret not in blob


def test_install_url_redirect_final_url_is_redacted_but_requests_keep_query(
    tmp_path, monkeypatch
) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    origin_secret = 'origin-secret-543'  # test placeholder
    redirect_secret = 'redirect-secret-543'  # test placeholder
    fragment = 'frag-secret-543'
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.headers.get('host', '')
        seen.append((host, request.url.query.decode()))
        if host == 'origin.example':
            return httpx.Response(
                302,
                headers={
                    'location': (
                        f'https://cdn.example/final.zip?token={redirect_secret}#{fragment}'
                    )
                },
            )
        return httpx.Response(200, content=_package())

    installer = SkillInstaller(
        ap, meta_store=meta, transport=httpx.MockTransport(handler)
    )
    result = asyncio.run(
        installer.install_url(
            f'https://origin.example/start.zip?token={origin_secret}#{fragment}',
            actor='tester',
        )
    )

    assert result['installed'] is True
    assert seen == [
        ('origin.example', f'token={origin_secret}'),
        ('cdn.example', f'token={redirect_secret}'),
    ]
    assert result['skill']['source_url'] == 'https://origin.example/start.zip'
    assert result['skill']['final_url'] == 'https://cdn.example/final.zip'
    serialized = json.dumps(result, ensure_ascii=False)
    for secret in (origin_secret, redirect_secret, fragment):
        assert secret not in serialized

    install = meta.get_install('ext-demo')
    assert install['source_url'] == 'https://origin.example/start.zip'
    versions = meta.list_versions('ext-demo')
    assert versions and all(
        row['source_url'] == 'https://origin.example/start.zip' for row in versions
    )
    audits = meta.list_audit(target='ext-demo')
    assert audits
    for row in audits:
        for secret in (origin_secret, redirect_secret, fragment):
            assert secret not in row['detail']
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
    for secret in (origin_secret, redirect_secret, fragment):
        assert secret not in blob


def test_audit_url_strips_userinfo_query_fragment_and_keeps_path_shape() -> None:
    assert (
        SkillInstaller._audit_url('https://example.com/a/b?token=x#frag')
        == 'https://example.com/a/b'
    )
    assert (
        SkillInstaller._audit_url('https://user:pass@example.com/a?token=x#frag')
        == 'https://example.com/a'
    )
    assert SkillInstaller._audit_url('https://example.com?token=x#frag') == 'https://example.com'
    assert (
        SkillInstaller._audit_url('https://example.com/?token=x#frag') == 'https://example.com/'
    )
    assert (
        SkillInstaller._audit_url('example.com/skill.zip?token=x#frag')
        == 'example.com/skill.zip'
    )
    assert (
        SkillInstaller._audit_url('user:pass@example.com/a?token=x#frag')
        == 'example.com/a'
    )


def test_rejected_install_url_audit_does_not_leak_query_fragment_or_userinfo(
    tmp_path, monkeypatch
) -> None:
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(ap, meta_store=meta, transport=_transport(_package()))
    with pytest.raises(SkillInstallError) as caught:
        asyncio.run(
            installer.install_url(
                'example.com/skill.zip?token=reject-secret-543#frag-secret-543'
            )
        )
    assert caught.value.code == 'unsupported_scheme'
    assert 'reject-secret-543' not in str(caught.value)
    assert 'frag-secret-543' not in str(caught.value)
    audit = meta.list_audit(action='skill.install.rejected')
    assert audit
    detail = json.loads(audit[-1]['detail'])
    assert detail['source_url'] == 'example.com/skill.zip'
    assert 'reject-secret-543' not in audit[-1]['detail']
    assert 'frag-secret-543' not in audit[-1]['detail']

    with pytest.raises(SkillInstallError) as caught_userinfo:
        asyncio.run(
            installer.install_url(
                'https://user:userinfo-secret-543@example.com/skill.zip'
                '?token=query-secret-543#frag-secret-543'
            )
        )
    assert caught_userinfo.value.code == 'invalid_url'
    for secret in ('userinfo-secret-543', 'query-secret-543', 'frag-secret-543'):
        assert secret not in str(caught_userinfo.value)
    audit = meta.list_audit(action='skill.install.rejected')
    assert len(audit) == 2
    detail = json.loads(audit[-1]['detail'])
    assert detail['source_url'] == 'https://example.com/skill.zip'
    for secret in ('userinfo-secret-543', 'query-secret-543', 'frag-secret-543'):
        assert secret not in audit[-1]['detail']


def test_auto_install_branches_are_audited_and_not_installed(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(_package(license_name=None)),
    )

    license_branch = asyncio.run(
        installer.auto_install_url('https://example.com/no-license.zip', actor='tester')
    )

    assert license_branch['installed'] is False
    assert license_branch['decision'] == 'needs_license_confirmation'
    script_installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(_package({'scripts/run.py': 'print(1)\n'})),
    )
    script_branch = asyncio.run(
        script_installer.auto_install_url('https://example.com/script.zip', actor='tester')
    )
    assert script_branch['installed'] is False
    assert script_branch['decision'] == 'plugin_required'
    assert script_branch['auto_executed'] is False
    branches = [json.loads(row['detail']) for row in meta.list_audit(action='skill.install.branch')]
    assert {item['decision'] for item in branches} == {
        'needs_license_confirmation',
        'plugin_required',
    }
    assert all(item['source_url'].startswith('https://example.com/') for item in branches)


def test_install_acceptance_records_sample_status(tmp_path, monkeypatch) -> None:
    _patch_dns(monkeypatch)
    ap, _service_inst, meta, _manager, _store = _service(tmp_path, monkeypatch)
    installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=_transport(
            _package(
                {'tests/case.md': '# 样例\n\n输入与预期输出。\n'},
                tests='tests',
            )
        ),
    )

    result = asyncio.run(installer.install_url('https://example.com/sample.zip', actor='tester'))

    assert result['installed'] is True
    assert result['acceptance']['sample']['declared'] is True
    assert result['acceptance']['sample']['locatable'] is True
    assert result['acceptance']['sample']['files'] == 1
    assert result['acceptance']['warnings'] == []
    assert result['acceptance']['audit_id']
    audit = meta.list_audit(target='ext-demo', action='skill.install.acceptance')
    detail = json.loads(audit[0]['detail'])
    assert detail['checks']['sample']['found_paths'] == ['tests']
    assert detail['checks']['credential_scan'] == 'clean'
