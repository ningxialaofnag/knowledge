"""第 18 步扩展中心：静态目录、扩展包校验、来源解析与许可证测试。"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from langbot.pkg.product.extensions import (
    ExtensionCenter,
    ExtensionError,
    load_catalog,
)


def _plugin_manifest(
    *,
    author: str = 'acme',
    name: str = 'Demo',
    version: str = '0.1.0',
    license_name: str | None = 'MIT',
    compatibility: dict | None = None,
    permissions: dict | None = None,
    component_kinds: dict | None = None,
) -> dict:
    manifest = {
        'apiVersion': 'v1',
        'kind': 'Plugin',
        'metadata': {
            'author': author,
            'name': name,
            'version': version,
            'label': {'en_US': name, 'zh_Hans': name},
            'description': {'en_US': name, 'zh_Hans': name},
        },
        'spec': {
            'config': [],
            'components': component_kinds or {'Tool': {'fromDirs': [{'path': 'components/tools/'}]}},
        },
        'execution': {'python': {'path': 'main.py', 'attr': 'DemoPlugin'}},
    }
    if license_name:
        manifest['metadata']['license'] = license_name
    if compatibility is not None:
        manifest['metadata']['compatibility'] = compatibility
    if permissions is not None:
        manifest['spec']['permissions'] = permissions
    return manifest


def _plugin_zip(**kwargs) -> bytes:
    manifest = _plugin_manifest(**kwargs)
    tool_yaml = {
        'apiVersion': 'v1',
        'kind': 'Tool',
        'metadata': {'name': 'ping', 'label': {'en_US': 'Ping'}, 'description': {'en_US': 'Ping'}},
        'spec': {'parameters': {}, 'llm_prompt': 'Return pong'},
        'execution': {'python': {'path': 'ping.py', 'attr': 'PingTool'}},
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.yaml', yaml.safe_dump(manifest, allow_unicode=True))
        archive.writestr(
            'main.py',
            'from langbot_plugin.api.definition.plugin import BasePlugin\nclass DemoPlugin(BasePlugin):\n    pass\n',
        )
        archive.writestr('components/tools/ping.yaml', yaml.safe_dump(tool_yaml, allow_unicode=True))
        archive.writestr(
            'components/tools/ping.py',
            'from langbot_plugin.api.definition.components.tool.tool import Tool\n'
            'class PingTool(Tool):\n'
            '    async def call(self, params, session, query_id):\n'
            '        return {"result": "pong"}\n',
        )
    return buffer.getvalue()


def _center(tmp_path: Path, entries: list[dict] | None = None) -> ExtensionCenter:
    if entries is not None:
        catalog_path = tmp_path / 'extensions.json'
        catalog_path.write_text(json.dumps({'version': 1, 'extensions': entries}), encoding='utf-8')
        return ExtensionCenter(SimpleNamespace(logger=None), catalog_path=catalog_path)
    return ExtensionCenter(SimpleNamespace(logger=None))


def test_default_catalog_is_valid_and_has_no_rag_mcp_or_market() -> None:
    entries, invalid = load_catalog()
    assert invalid == []
    assert len(entries) == 7
    assert {entry['source'] for entry in entries} == {'builtin', 'release', 'repo'}
    assert all(entry['license'] not in {'UNKNOWN', 'NOASSERTION'} for entry in entries)
    text = json.dumps(entries, ensure_ascii=False).lower()
    for forbidden in ('knowledgeengine', '"rag"', '"mcp"', 'marketplace'):
        assert forbidden not in text
    assert not any(kind in {'Page', 'KnowledgeEngine', 'Parser'} for entry in entries for kind in entry['components'])


def test_catalog_loader_drops_bad_entries(tmp_path: Path) -> None:
    base = {
        'id': 'ok-1',
        'name': 'OK',
        'kind': 'plugin',
        'source': 'release',
        'provider': 'github',
        'url': 'https://github.com/acme/ok/releases/download/v1/ok.lbpkg',
        'version': '0.1.0',
        'license': 'MIT',
        'core': {'min': '4.12.0', 'max': '4.12.x'},
        'permissions': [],
        'components': ['Tool'],
        'sha256': '0' * 64,
        'description': 'ok',
    }
    entries = [
        {**base, 'id': 'bad-license', 'license': 'UNKNOWN'},
        {
            **base,
            'id': 'bad-core',
            'url': 'https://github.com/acme/bad/releases/download/v1/bad.lbpkg',
            'core': {'min': '99.0.0', 'max': '99.9.x'},
        },
        {
            **base,
            'id': 'bad-perm',
            'url': 'https://github.com/acme/perm/releases/download/v1/perm.lbpkg',
            'permissions': ['not_a_real_capability'],
        },
        {
            **base,
            'id': 'bad-component',
            'url': 'https://github.com/acme/page/releases/download/v1/page.lbpkg',
            'components': ['Unknown'],
        },
        {
            **base,
            'id': 'bad-host',
            'provider': 'github',
            'url': 'https://gitee.com/acme/wrong/releases/download/v1/wrong.lbpkg',
        },
        base,
        dict(base),
    ]
    catalog_path = tmp_path / 'extensions.json'
    catalog_path.write_text(json.dumps({'version': 1, 'extensions': entries}), encoding='utf-8')
    valid, invalid = load_catalog(catalog_path)
    assert [entry['id'] for entry in valid] == ['ok-1']
    reasons = ' '.join(item['reason'] for item in invalid)
    assert len(invalid) == 6
    assert 'SPDX' in reasons and '不兼容' in reasons and '权限' in reasons
    assert '组件' in reasons and 'github.com' in reasons and '重复' in reasons


def test_inspect_plugin_rejects_missing_license_incompatible_or_overreach(tmp_path: Path) -> None:
    center = _center(tmp_path)
    compatible = {'langbot': {'min': '4.12.0', 'max': '4.12.x'}}
    good = center.inspect_plugin(_plugin_zip(compatibility=compatible))
    assert good['author'] == 'acme' and good['license'] == 'MIT'
    assert good['components'] == ['Tool']

    cases = [
        (_plugin_zip(license_name=None, compatibility=compatible), 'extension_license_missing'),
        (
            _plugin_zip(compatibility={'langbot': {'min': '99.0.0', 'max': '99.9.x'}}),
            'extension_incompatible',
        ),
        (
            _plugin_zip(permissions={'workspace_operations': [], 'capabilities': ['not_a_real_capability']}),
            'extension_permission_invalid',
        ),
        (
            _plugin_zip(component_kinds={'Unknown': {'fromDirs': [{'path': 'components/unknown/'}]}}),
            'extension_component_rejected',
        ),
    ]
    for data, code in cases:
        with pytest.raises(ExtensionError) as caught:
            center.inspect_plugin(data)
        assert caught.value.code == code
    with pytest.raises(ExtensionError) as caught:
        center.inspect_plugin(b'not a zip')
    assert caught.value.code == 'extension_package_invalid'


def test_inspect_plugin_accepts_supported_sdk_components_and_rejects_retired_knowledge_components(tmp_path: Path) -> None:
    center = _center(tmp_path)
    compatible = {'langbot': {'min': '4.12.0', 'max': '4.12.x'}}
    bundle = _plugin_zip(
        compatibility=compatible,
        permissions={'workspace_operations': [], 'capabilities': []},
        component_kinds={'Page': {'fromDirs': [{'path': 'components/pages/'}]}},
    )
    info = center.inspect_plugin(bundle)
    assert set(info['components']) == {'Page'}
    bundle = _plugin_zip(
        compatibility=compatible,
        permissions={'workspace_operations': [], 'capabilities': ['knowledge.vector', 'knowledge.parser']},
        component_kinds={
            'Page': {'fromDirs': [{'path': 'components/pages/'}]},
            'KnowledgeEngine': {'fromDirs': [{'path': 'components/engines/'}]},
            'Parser': {'fromDirs': [{'path': 'components/parsers/'}]},
        },
    )
    with pytest.raises(ExtensionError) as caught:
        center.inspect_plugin(bundle)
    assert caught.value.code == 'extension_component_rejected'
    bundle = _plugin_zip(
        compatibility=compatible,
        permissions={'workspace_operations': [], 'capabilities': ['knowledge.vector', 'knowledge.parser']},
        component_kinds={'Page': {'fromDirs': [{'path': 'components/pages/'}]}},
    )
    with pytest.raises(ExtensionError) as caught:
        center.inspect_plugin(bundle)
    assert caught.value.code == 'extension_permission_rejected'


@pytest.mark.asyncio
async def test_resolve_github_and_gitee_release_fixtures(tmp_path: Path) -> None:
    gh = _plugin_zip(author='acme-gh', name='GhTool', license_name=None)
    gitee = _plugin_zip(author='acme-gitee', name='GiteeTool')
    entries = [
        {
            'id': 'gh',
            'name': 'GH',
            'kind': 'plugin',
            'source': 'release',
            'provider': 'github',
            'url': 'https://github.com/acme-gh/gh/releases/tag/v1',
            'version': '0.1.0',
            'license': 'MIT',
            'core': {'min': '4.12.0', 'max': '4.12.x'},
            'permissions': [],
            'components': ['Tool'],
            'sha256': hashlib.sha256(gh).hexdigest(),
            'description': 'gh fixture',
        },
        {
            'id': 'gitee',
            'name': 'Gitee',
            'kind': 'plugin',
            'source': 'release',
            'provider': 'gitee',
            'url': 'https://gitee.com/acme-gitee/gitee/releases/tag/v1',
            'version': '0.1.0',
            'license': 'MIT',
            'core': {'min': '4.12.0', 'max': '4.12.x'},
            'permissions': [],
            'components': ['Tool'],
            'sha256': hashlib.sha256(gitee).hexdigest(),
            'description': 'gitee fixture',
        },
    ]

    async def fetch_json(url: str):
        if 'api.github.com/repos/acme-gh/gh/releases/tags/v1' in url:
            return {
                'assets': [
                    {
                        'name': 'acme-gh-GhTool-0.1.0.lbpkg',
                        'browser_download_url': 'https://github.com/acme-gh/gh/releases/download/v1/acme-gh-GhTool-0.1.0.lbpkg',
                        'digest': 'sha256:' + hashlib.sha256(gh).hexdigest(),
                    }
                ]
            }
        if 'gitee.com/api/v5/repos/acme-gitee/gitee/releases/v1' in url:
            return {
                'assets': [
                    {
                        'name': 'acme-gitee-GiteeTool-0.1.0.lbpkg',
                        'browser_download_url': 'https://gitee.com/acme-gitee/gitee/releases/attach_files/1/download',
                    }
                ]
            }
        raise AssertionError(url)

    async def fetch_bytes(url: str):
        if url.endswith('acme-gh-GhTool-0.1.0.lbpkg'):
            return gh
        if url.endswith('/attach_files/1/download'):
            return gitee
        raise AssertionError(url)

    catalog_path = tmp_path / 'extensions.json'
    catalog_path.write_text(json.dumps({'extensions': entries}), encoding='utf-8')
    center = ExtensionCenter(
        SimpleNamespace(logger=None), catalog_path=catalog_path, fetch_json=fetch_json, fetch_bytes=fetch_bytes
    )
    valid, invalid = center.catalog()
    assert invalid == [] and len(valid) == 2
    gh_bytes, gh_origin = await center.resolve_entry(valid[0])
    gitee_bytes, gitee_origin = await center.resolve_entry(valid[1])
    assert gh_bytes == gh and gh_origin['source'] == 'release'
    assert gitee_bytes == gitee and gitee_origin['source'] == 'release'
    bad_gitee = {**valid[1], 'sha256': '0' * 64}
    with pytest.raises(ExtensionError) as caught:
        await center.resolve_entry(bad_gitee)
    assert caught.value.code == 'extension_sha256_mismatch'


@pytest.mark.asyncio
async def test_direct_release_download_verifies_catalog_sha256(tmp_path: Path) -> None:
    package = _plugin_zip(author='acme-direct', name='DirectTool')
    digest = hashlib.sha256(package).hexdigest()
    entry = {
        'id': 'direct',
        'name': 'Direct',
        'kind': 'plugin',
        'source': 'release',
        'provider': 'github',
        'url': 'https://github.com/acme-direct/direct/releases/download/v1/direct.lbpkg',
        'version': '0.1.0',
        'license': 'MIT',
        'core': {'min': '4.12.0', 'max': '4.12.x'},
        'permissions': [],
        'components': ['Tool'],
        'sha256': digest,
        'description': 'direct fixture',
    }

    async def fetch_bytes(url: str):
        assert url == entry['url']
        return package

    catalog_path = tmp_path / 'extensions.json'
    catalog_path.write_text(json.dumps({'extensions': [entry]}), encoding='utf-8')
    center = ExtensionCenter(
        SimpleNamespace(logger=None), catalog_path=catalog_path, fetch_bytes=fetch_bytes
    )
    valid, invalid = center.catalog()
    assert invalid == []
    data, origin = await center.resolve_entry(valid[0])
    assert data == package and origin['source'] == 'release'
    mismatch = {**valid[0], 'sha256': '0' * 64}
    with pytest.raises(ExtensionError) as caught:
        await center.resolve_entry(mismatch)
    assert caught.value.code == 'extension_sha256_mismatch'


@pytest.mark.asyncio
async def test_resolve_repo_builds_plugin_package(tmp_path: Path) -> None:
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, 'w', zipfile.ZIP_DEFLATED) as archive:
        manifest = _plugin_manifest(author='acme-repo', name='RepoPlugin')
        archive.writestr('repo-main/manifest.yaml', yaml.safe_dump(manifest, allow_unicode=True))
        archive.writestr(
            'repo-main/main.py',
            'from langbot_plugin.api.definition.plugin import BasePlugin\n'
            'class DemoPlugin(BasePlugin):\n    pass\n',
        )
        archive.writestr(
            'repo-main/components/tools/ping.yaml',
            yaml.safe_dump(
                {
                    'apiVersion': 'v1',
                    'kind': 'Tool',
                    'metadata': {'name': 'ping', 'label': {'en_US': 'Ping'}, 'description': {'en_US': 'Ping'}},
                    'spec': {'parameters': {}, 'llm_prompt': 'Return pong'},
                    'execution': {'python': {'path': 'ping.py', 'attr': 'PingTool'}},
                },
                allow_unicode=True,
            ),
        )
        archive.writestr(
            'repo-main/components/tools/ping.py',
            'from langbot_plugin.api.definition.components.tool.tool import Tool\n'
            'class PingTool(Tool):\n'
            '    async def call(self, params, session, query_id):\n'
            '        return {"result": "pong"}\n',
        )
    repo_zip = inner.getvalue()
    entries = [
        {
            'id': 'repo',
            'name': 'Repo',
            'kind': 'plugin',
            'source': 'repo',
            'provider': 'github',
            'url': 'https://github.com/acme-repo/repo',
            'ref': 'main',
            'version': '0.1.0',
            'license': 'MIT',
            'core': {'min': '4.12.0', 'max': '4.12.x'},
            'permissions': [],
            'components': ['Tool'],
            'description': 'repo fixture',
        }
    ]

    async def fetch_bytes(url: str):
        assert url == 'https://codeload.github.com/acme-repo/repo/zip/main'
        return repo_zip

    catalog_path = tmp_path / 'extensions.json'
    catalog_path.write_text(json.dumps({'extensions': entries}), encoding='utf-8')
    center = ExtensionCenter(
        SimpleNamespace(logger=None), catalog_path=catalog_path, fetch_bytes=fetch_bytes
    )
    row = center.catalog()[0][0]
    package, origin = await center.resolve_entry(row)
    package_again, _ = await center.resolve_entry(row)
    assert package == package_again, '仓库重建应使用固定时间戳，sha256 才可复现'
    inspected = center.inspect_plugin(package)
    assert inspected['author'] == 'acme-repo' and inspected['name'] == 'RepoPlugin'
    assert origin['source'] == 'repo'
    entries[0]['sha256'] = '0' * 64
    catalog_path.write_text(json.dumps({'extensions': entries}), encoding='utf-8')
    mismatch_center = ExtensionCenter(
        SimpleNamespace(logger=None), catalog_path=catalog_path, fetch_bytes=fetch_bytes
    )
    with pytest.raises(ExtensionError) as caught:
        await mismatch_center.install_entry('repo')
    assert caught.value.code == 'extension_sha256_mismatch'


@pytest.mark.asyncio
async def test_install_start_failure_rolls_back_new_install(tmp_path: Path, monkeypatch) -> None:
    from langbot.pkg.product import extensions as ext

    events: list[tuple] = []

    class FakeConnector:
        async def install_plugin(self, source, info):
            events.append(('install', info['plugin_name']))

        async def delete_plugin(self, author, name, delete_data=False):
            events.append(('delete', author, name, delete_data))

        async def set_plugin_enabled(self, author, name, enabled):
            events.append(('toggle', author, name, enabled))

    center = _center(tmp_path)
    fake = FakeConnector()
    center._require_runtime = lambda: fake
    calls = {'count': 0}

    async def setting(author, name):
        calls['count'] += 1
        if calls['count'] == 1:
            return None
        return SimpleNamespace(plugin_author=author, plugin_name=name, enabled=False)

    async def noop_context():
        return SimpleNamespace()

    async def noop_confirm(*args, **kwargs):
        return None

    async def fail_ready(*args, **kwargs):
        raise ExtensionError('boom', 'extension_start_failed')

    center._setting = setting
    center._context = noop_context
    center._wait_ready = fail_ready
    center._audit = lambda *args, **kwargs: None
    monkeypatch.setattr(ext, 'auto_confirm_declared', noop_confirm)
    center.inspect_plugin = lambda data, catalog_entry=None: {
        'author': 'a',
        'name': 'b',
        'version': '1',
        'license': 'MIT',
        'compatibility': {},
        'components': ['Tool'],
        'permissions': [],
        'permission_declared': False,
        'catalog_id': '',
        'sha256': 'x',
    }
    with pytest.raises(ExtensionError) as caught:
        await center.install_plugin_bytes(b'x')
    assert caught.value.code == 'extension_start_failed'
    assert events == [('install', 'b'), ('delete', 'a', 'b', True)]


@pytest.mark.asyncio
async def test_enable_start_failure_rolls_back_to_disabled(tmp_path: Path, monkeypatch) -> None:
    from langbot.pkg.product import extensions as ext

    events: list[tuple] = []

    class FakeConnector:
        async def set_plugin_enabled(self, author, name, enabled):
            events.append((author, name, enabled))

    center = _center(tmp_path)
    fake = FakeConnector()
    center._require_runtime = lambda: fake
    setting = SimpleNamespace(
        plugin_author='a', plugin_name='b', enabled=False, permission_snapshot={'x': True},
        permission_declaration={'x': True}, tombstoned_at=None,
    )

    async def get_setting(author, name):
        return setting

    async def fail_ready(*args, **kwargs):
        raise ExtensionError('boom', 'extension_start_failed')

    center._setting = get_setting
    center._wait_ready = fail_ready
    center._audit = lambda *args, **kwargs: None
    monkeypatch.setattr(ext, 'permission_status', lambda ap, row: {'pending_confirmation': False})
    with pytest.raises(ExtensionError) as caught:
        await center.set_plugin_enabled('a/b', True)
    assert caught.value.code == 'extension_start_failed'
    assert events == [('a', 'b', True), ('a', 'b', False)]


def test_skill_zip_requires_license_and_marks_source(tmp_path: Path) -> None:
    center = _center(tmp_path)

    def skill_zip(license_line: str) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(
                'demo/SKILL.md',
                '---\nname: demo\ndisplay_name: Demo\ndescription: demo skill\n'
                + license_line
                + '---\n\n# Demo\n',
            )
        return buffer.getvalue()

    rewritten, name = center._prepare_skill_zip(skill_zip('license: MIT\n'))
    assert name == 'demo'
    with zipfile.ZipFile(io.BytesIO(rewritten)) as archive:
        text = archive.read('demo/SKILL.md').decode('utf-8')
        assert 'source: user' in text
        assert 'demo/LICENSE' in archive.namelist()
    with pytest.raises(ExtensionError) as caught:
        center._prepare_skill_zip(skill_zip(''))
    assert caught.value.code == 'extension_license_missing'


def test_license_documents_and_text(tmp_path: Path) -> None:
    center = _center(tmp_path)
    names = {doc['name'] for doc in center.license_documents()}
    assert 'THIRD-PARTY-NOTICES.md' in names
    assert 'LangBot-Apache-2.0.txt' in names
    assert 'Apache-2.0' in center.license_text('THIRD-PARTY-NOTICES.md')
    with pytest.raises(ExtensionError) as caught:
        center.license_text('../README.md')
    assert caught.value.code == 'extension_license_document_missing'
