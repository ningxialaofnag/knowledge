#!/usr/bin/env python3
"""第 18 步扩展中心冒烟：真实 boot + Plugin Runtime + Quart test client（临时根）。

覆盖：静态目录校验、本地 .lbpkg 安装/启停/挂接/卸载、GitHub/Gitee Release
fixture 安装、缺许可证/不兼容/越权/页面组件包被拒、许可证清单、无市场路由。
不访问真实 GitHub/Gitee 网络，不写生产 rag-stack。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for value in (ROOT / 'tools', ROOT / 'src'):
    if str(value) not in sys.path:
        sys.path.insert(0, str(value))

from quart.datastructures import FileStorage  # noqa: E402
from smoke_native_agent import prepare_root  # noqa: E402


def build_skill(name: str = 'ui-skill', license_line: str = 'license: MIT\n') -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f'{name}/SKILL.md',
            '---\n'
            f'name: {name}\n'
            'display_name: UI 测试 Skill\n'
            'description: 扩展中心 Skill 上传测试（触发词：测试技能）\n'
            'kind: writing\n'
            + license_line
            + '---\n\n# UI 测试 Skill\n\n只用于第 18 步冒烟。\n',
        )
    return buffer.getvalue()


def build_plugin(
    *,
    author: str,
    name: str,
    version: str = '0.1.0',
    tool: str = 'ping',
    license_name: str | None = 'MIT',
    compatibility: dict | None = None,
    permissions: dict | None = None,
    component_kinds: dict | None = None,
    startup_error: bool = False,
) -> bytes:
    compatibility = compatibility if compatibility is not None else {'langbot': {'min': '4.12.0', 'max': '4.12.x'}}
    metadata = {
        'author': author,
        'name': name,
        'version': version,
        'label': {'en_US': name, 'zh_Hans': name},
        'description': {'en_US': f'{name} fixture', 'zh_Hans': f'{name} 测试插件'},
    }
    if license_name:
        metadata['license'] = license_name
    manifest = {
        'apiVersion': 'v1',
        'kind': 'Plugin',
        'metadata': metadata,
        'spec': {
            'config': [],
            'components': component_kinds or {'Tool': {'fromDirs': [{'path': 'components/tools/'}]}},
        },
        'execution': {'python': {'path': 'main.py', 'attr': f'{name}Plugin'}},
    }
    if compatibility is not None:
        manifest['metadata']['compatibility'] = compatibility
    if permissions is not None:
        manifest['spec']['permissions'] = permissions
    import yaml

    if startup_error:
        main = "raise RuntimeError('boom fixture')\n"
    else:
        main = (
            'from langbot_plugin.api.definition.plugin import BasePlugin\n'
            f'class {name}Plugin(BasePlugin):\n    pass\n'
        )
    tool_yaml = {
        'apiVersion': 'v1',
        'kind': 'Tool',
        'metadata': {
            'name': tool,
            'label': {'en_US': tool, 'zh_Hans': tool},
            'description': {'en_US': tool, 'zh_Hans': tool},
        },
        'spec': {'parameters': {}, 'llm_prompt': f'Return {tool}'},
        'execution': {'python': {'path': f'{tool}.py', 'attr': 'ToolImplementation'}},
    }
    tool_py = (
        'from __future__ import annotations\n\n'
        'from typing import Any\n\n'
        'from langbot_plugin.api.definition.components.tool.tool import Tool\n'
        'from langbot_plugin.api.entities.builtin.provider import session as provider_session\n\n\n'
        'class ToolImplementation(Tool):\n'
        '    async def call(\n'
        '        self, params: dict[str, Any], session: provider_session.Session, query_id: int\n'
        '    ) -> dict[str, Any]:\n'
        "        return {'result': 'ok'}\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.yaml', yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False))
        archive.writestr('main.py', main)
        archive.writestr('components/tools/tool.yaml', yaml.safe_dump(tool_yaml, allow_unicode=True, sort_keys=False))
        archive.writestr(f'components/tools/{tool}.py', tool_py)
        if license_name:
            archive.writestr('LICENSE', f'{license_name}\n')
    return buffer.getvalue()


async def _json(client, path, *, method='GET', **kwargs):
    if method == 'GET':
        response = await client.get(path, **kwargs)
    elif method == 'DELETE':
        response = await client.delete(path, **kwargs)
    else:
        response = await client.open(path, method=method, **kwargs)
    text = await response.get_data(as_text=True)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = None
    return response, payload, text


async def run(args, say):
    checks: dict[str, bool] = {}
    result = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'pass': False, 'checks': checks}
    root = Path(args.root).resolve() if args.root else Path(tempfile.mkdtemp(prefix='kb-next-step18-', dir='/tmp'))
    root.mkdir(parents=True, exist_ok=True)
    previous = os.getcwd()
    started = time.time()
    packages = {
        'local': build_plugin(author='kb-fixture', name='LocalTool', tool='ping'),
        'no_license': build_plugin(author='kb-bad', name='NoLicense', tool='nolic', license_name=None),
        'incompatible': build_plugin(
            author='kb-bad',
            name='OldRange',
            tool='old',
            compatibility={'langbot': {'min': '99.0.0', 'max': '99.9.x'}},
        ),
        'mcp_permission': build_plugin(
            author='kb-bad',
            name='McpPlugin',
            tool='mcp_tool',
            permissions={'workspace_operations': [], 'capabilities': ['mcp']},
        ),
        'page_component': build_plugin(
            author='kb-bad',
            name='PagePlugin',
            tool='page_tool',
            component_kinds={'Page': {'fromDirs': [{'path': 'components/pages/'}]}},
        ),
    }
    packages['github'] = build_plugin(author='acme-gh', name='GhTool', tool='gh_echo', license_name=None)
    packages['gitee'] = build_plugin(author='acme-gitee', name='GiteeTool', tool='gitee_echo')
    packages['boom'] = build_plugin(author='kb-bad', name='Boom', tool='boom', startup_error=True)
    packages['skill'] = build_skill()
    packages['skill_no_license'] = build_skill(name='ui-skill-bad', license_line='')
    digests = {key: hashlib.sha256(value).hexdigest() for key, value in packages.items()}
    catalog = {
        'version': 1,
        'extensions': [
            {
                'id': 'gh-release',
                'name': 'GH Release fixture',
                'kind': 'plugin',
                'source': 'release',
                'provider': 'github',
                'url': 'https://github.com/acme-gh/gh-plugin/releases/tag/v1.0.0',
                'version': '0.1.0',
                'license': 'MIT',
                'core': {'min': '4.12.0', 'max': '4.12.x'},
                'permissions': [],
                'components': ['Tool'],
                'author': 'acme-gh',
                'plugin_name': 'GhTool',
                'sha256': digests['github'],
                'description': 'GitHub Release fixture',
            },
            {
                'id': 'gh-direct',
                'name': 'GH Direct Release fixture',
                'kind': 'plugin',
                'source': 'release',
                'provider': 'github',
                'url': 'https://github.com/acme-gh/gh-plugin/releases/download/v1.0.0/acme-gh-GhTool-0.1.0.lbpkg',
                'version': '0.1.0',
                'license': 'MIT',
                'core': {'min': '4.12.0', 'max': '4.12.x'},
                'permissions': [],
                'components': ['Tool'],
                'author': 'acme-gh',
                'plugin_name': 'GhTool',
                'sha256': digests['github'],
                'description': 'GitHub direct release asset fixture',
            },
            {
                'id': 'gitee-release',
                'name': 'Gitee Release fixture',
                'kind': 'plugin',
                'source': 'release',
                'provider': 'gitee',
                'url': 'https://gitee.com/acme-gitee/gitee-plugin/releases/tag/v1.0.0',
                'version': '0.1.0',
                'license': 'MIT',
                'core': {'min': '4.12.0', 'max': '4.12.x'},
                'permissions': [],
                'components': ['Tool'],
                'author': 'acme-gitee',
                'plugin_name': 'GiteeTool',
                'sha256': digests['gitee'],
                'description': 'Gitee Release fixture',
            },
            {
                'id': 'bad-license',
                'name': 'Bad license entry',
                'kind': 'plugin',
                'source': 'release',
                'provider': 'github',
                'url': 'https://github.com/acme/bad/releases/download/v1/bad.lbpkg',
                'version': '0.1.0',
                'license': 'UNKNOWN',
                'core': {'min': '4.12.0', 'max': '4.12.x'},
                'permissions': [],
                'components': ['Tool'],
                'sha256': '0' * 64,
                'description': '该条目应在加载时被拒绝（许可证 UNKNOWN）',
            },
        ],
    }
    catalog_path = root / 'extensions.json'
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')

    async def fetch_json(url: str):
        if 'api.github.com/repos/acme-gh/gh-plugin/releases/tags/v1.0.0' in url:
            return {
                'assets': [
                    {
                        'name': 'acme-gh-GhTool-0.1.0.lbpkg',
                        'browser_download_url': 'https://github.com/acme-gh/gh-plugin/releases/download/v1.0.0/acme-gh-GhTool-0.1.0.lbpkg',
                        'digest': 'sha256:' + digests['github'],
                    }
                ]
            }
        if 'gitee.com/api/v5/repos/acme-gitee/gitee-plugin/releases/v1.0.0' in url:
            return {
                'assets': [
                    {
                        'name': 'acme-gitee-GiteeTool-0.1.0.lbpkg',
                        'browser_download_url': 'https://gitee.com/acme-gitee/gitee-plugin/releases/attach_files/1/download',
                    }
                ]
            }
        raise ValueError(f'unexpected JSON url: {url}')

    async def fetch_bytes(url: str):
        mapping = {
            (
                'https://github.com/acme-gh/gh-plugin/releases/download/v1.0.0/'
                'acme-gh-GhTool-0.1.0.lbpkg'
            ): packages['github'],
            'https://gitee.com/acme-gitee/gitee-plugin/releases/attach_files/1/download': packages['gitee'],
        }
        if url not in mapping:
            raise ValueError(f'unexpected bytes url: {url}')
        return mapping[url]

    os.environ['KB_EXTENSION_START_TIMEOUT'] = '5'
    try:
        info = prepare_root(root, no_plugin_runtime=False)
        result['kb_root'] = info['kb_root']
        os.environ['WORKLIB_DISABLE'] = '1'
        os.chdir(root)
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        result['boot_elapsed_s'] = round(time.time() - started, 2)
        connector = ap.plugin_connector
        client = ap.http_ctrl.quart_app.test_client()
        try:
            await asyncio.wait_for(connector.initialize(), timeout=90)
            checks['runtime_connected'] = bool(connector._runtime_available())
            say(f'BOOT ok in {result["boot_elapsed_s"]}s runtime={checks["runtime_connected"]}')

            from langbot.pkg.product.extensions import ExtensionCenter, load_catalog

            default_entries, default_invalid = load_catalog()
            checks['default_catalog_7'] = len(default_entries) == 7 and not default_invalid

            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            checks['extensions_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            checks['extensions_7_catalog'] = len((payload or {}).get('catalog') or []) == 7
            checks['extensions_invalid_0'] = len((payload or {}).get('invalid_catalog') or []) == 0
            checks['runtime_payload_connected'] = bool(((payload or {}).get('plugin_runtime') or {}).get('connected'))
            checks['no_rag_mcp_categories'] = not any(
                word in json.dumps(payload or {}, ensure_ascii=False).lower()
                for word in ('"knowledgeengine"', '"rag"', '"mcp"', '"marketplace"')
            )

            ap.product_extensions = ExtensionCenter(
                ap, catalog_path=catalog_path, fetch_json=fetch_json, fetch_bytes=fetch_bytes
            )
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            checks['fixture_catalog_3_valid'] = len((payload or {}).get('catalog') or []) == 3
            checks['fixture_invalid_1'] = len((payload or {}).get('invalid_catalog') or []) == 1

            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/upload',
                method='POST',
                files={'file': FileStorage(io.BytesIO(packages['local']), 'kb-fixture-LocalTool-0.1.0.lbpkg')},
            )
            checks['local_install_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            checks['local_install_enabled'] = bool(((payload or {}).get('plugin') or {}).get('enabled'))
            checks['local_install_tools'] = ((payload or {}).get('plugin') or {}).get('tools') == ['ping']

            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            plugins = (payload or {}).get('plugins') or []
            local_row = next((row for row in plugins if row.get('id') == 'kb-fixture/LocalTool'), {})
            checks['listed_local_plugin'] = bool(local_row) and local_row.get('enabled') is True
            checks['listed_local_tools'] = local_row.get('tools') == ['ping']

            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/toggle',
                method='POST',
                json={'enabled': False},
            )
            checks['toggle_off'] = (
                response.status_code == 200
                and ((payload or {}).get('plugin') or {}).get('enabled') is False
            )
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/toggle',
                method='POST',
                json={'enabled': True},
            )
            checks['toggle_on'] = (
                response.status_code == 200
                and ((payload or {}).get('plugin') or {}).get('enabled') is True
            )

            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/attach',
                method='POST',
                json={'role': 'chat', 'enabled': True},
            )
            checks['attach_chat'] = response.status_code == 200 and 'ping' in ((payload or {}).get('tools') or [])
            if not checks['attach_chat']:
                say('ATTACH ERR ' + str(response.status_code) + ' ' + str(payload))
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            local_row = next(
                (row for row in (payload or {}).get('plugins') or [] if row.get('id') == 'kb-fixture/LocalTool'),
                {},
            )
            checks['chat_attached_visible'] = local_row.get('chat_attached') is True
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/attach',
                method='POST',
                json={'role': 'chat', 'enabled': False},
            )
            checks['detach_chat'] = (
                response.status_code == 200 and 'ping' not in ((payload or {}).get('chat_tools') or [])
            )
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/attach',
                method='POST',
                json={'role': 'draft', 'enabled': True},
            )
            checks['attach_writing_role_rejected'] = response.status_code == 400

            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/attach',
                method='POST',
                json={'role': 'chat', 'enabled': True},
            )
            checks['reattach_before_uninstall'] = response.status_code == 200
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool/toggle',
                method='POST',
                json={'enabled': False},
            )
            checks['disable_before_uninstall'] = response.status_code == 200
            response, _, _ = await _json(
                client,
                '/api/product/settings/extensions/plugins/kb-fixture/LocalTool',
                method='DELETE',
            )
            checks['uninstall_200'] = response.status_code == 200
            response, payload, _ = await _json(client, '/api/product/settings/chat-agent')
            checks['uninstall_detaches_chat_tools'] = 'ping' not in ((payload or {}).get('tools') or [])
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            checks['uninstall_gone'] = not any(
                row.get('id') == 'kb-fixture/LocalTool' for row in (payload or {}).get('plugins') or []
            )

            response, payload, _ = await _json(
                client, '/api/product/settings/extensions/install', method='POST', json={'id': 'gh-release'}
            )
            checks['github_release_install_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            checks['github_release_tools'] = ((payload or {}).get('plugin') or {}).get('tools') == ['gh_echo']
            response, payload, _ = await _json(
                client, '/api/product/settings/extensions/install', method='POST', json={'id': 'gitee-release'}
            )
            checks['gitee_release_install_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            checks['gitee_release_tools'] = ((payload or {}).get('plugin') or {}).get('tools') == ['gitee_echo']
            response, payload, _ = await _json(
                client, '/api/product/settings/extensions/install', method='POST', json={'id': 'gh-direct'}
            )
            checks['github_direct_release_install_200'] = (
                response.status_code == 200 and (payload or {}).get('ok') is True
            )
            checks['github_direct_release_tools'] = ((payload or {}).get('plugin') or {}).get('tools') == ['gh_echo']
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            ids = {row.get('id') for row in (payload or {}).get('plugins') or []}
            checks['release_plugins_listed'] = {'acme-gh/GhTool', 'acme-gitee/GiteeTool'} <= ids
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/skills/upload',
                method='POST',
                files={'file': FileStorage(io.BytesIO(packages['skill']), 'ui-skill.zip')},
            )
            checks['skill_install_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            skill_rows = {row.get('id'): row for row in (payload or {}).get('skills') or []}
            checks['skill_listed_user'] = (
                'ui-skill' in skill_rows
                and skill_rows['ui-skill'].get('builtin') is False
                and skill_rows['ui-skill'].get('can_delete') is True
            )
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/skills/upload',
                method='POST',
                files={'file': FileStorage(io.BytesIO(packages['skill_no_license']), 'ui-skill-bad.zip')},
            )
            checks['skill_no_license_rejected'] = (
                response.status_code == 400 and (payload or {}).get('code') == 'extension_license_missing'
            )
            response, payload, _ = await _json(
                client, '/api/product/settings/extensions/skills/biaoshu', method='DELETE'
            )
            checks['skill_builtin_delete_rejected'] = (
                response.status_code == 400 and (payload or {}).get('code') == 'extension_builtin'
            )
            response, payload, _ = await _json(
                client, '/api/product/settings/extensions/skills/ui-skill', method='DELETE'
            )
            checks['skill_uninstall_200'] = response.status_code == 200 and (payload or {}).get('ok') is True
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            skill_ids = {row.get('id') for row in (payload or {}).get('skills') or []}
            checks['skill_uninstall_gone'] = 'ui-skill' not in skill_ids


            for key, code in (
                ('no_license', 'extension_license_missing'),
                ('incompatible', 'extension_incompatible'),
                ('mcp_permission', 'extension_permission_rejected'),
                ('page_component', 'extension_component_rejected'),
            ):
                response, payload, _ = await _json(
                    client,
                    '/api/product/settings/extensions/upload',
                    method='POST',
                    files={'file': FileStorage(io.BytesIO(packages[key]), f'bad-{key}.lbpkg')},
                )
                checks[f'reject_{key}'] = response.status_code == 400 and (payload or {}).get('code') == code
                if not checks[f'reject_{key}']:
                    say(f'REJECT {key}: {response.status_code} {payload}')
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            bad_ids = {row.get('id') for row in (payload or {}).get('plugins') or []}
            checks['bad_packages_not_installed'] = not any('kb-bad/' in item for item in bad_ids)

            response, payload, _ = await _json(client, '/api/product/settings/extensions/licenses')
            checks['licenses_200'] = response.status_code == 200 and len((payload or {}).get('files') or []) >= 3
            response, _, text = await _json(
                client, '/api/product/settings/extensions/licenses/THIRD-PARTY-NOTICES.md'
            )
            checks['license_text_200'] = response.status_code == 200 and 'Apache-2.0' in text
            response, _, _ = await _json(
                client, '/api/product/settings/extensions/licenses/..%2FREADME.md'
            )
            checks['license_traversal_rejected'] = response.status_code == 404

            for path in ('/api/v1/marketplace', '/api/marketplace', '/admin/', '/api/v1'):
                response, _, _ = await _json(client, path)
                checks['no_market_route_' + path.strip('/').replace('/', '_')] = response.status_code == 404

            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/upload',
                method='POST',
                files={'file': FileStorage(io.BytesIO(packages['boom']), 'kb-bad-Boom-0.1.0.lbpkg')},
            )
            checks['boom_start_failed_400'] = (
                response.status_code == 400 and (payload or {}).get('code') == 'extension_start_failed'
            )
            response, payload, _ = await _json(client, '/api/product/settings/extensions')
            checks['boom_start_failure_rolled_back'] = not any(
                row.get('id') == 'kb-bad/Boom' for row in (payload or {}).get('plugins') or []
            )
            response, payload, _ = await _json(
                client,
                '/api/product/settings/extensions/upload',
                method='POST',
                files={'file': FileStorage(io.BytesIO(b'0' * (31 * 1024 * 1024)), 'oversize.lbpkg')},
            )
            checks['oversize_upload_400'] = (
                response.status_code == 400
                and (payload or {}).get('code') == 'extension_upload_too_large'
                and 'RequestEntityTooLarge' not in str(payload)
            )

            result['pass'] = all(checks.values())
            say('CHECKS ' + json.dumps(checks, ensure_ascii=False))
        finally:
            await connector.aclose()
    except Exception as exc:  # noqa: BLE001
        result['error'] = f'{type(exc).__name__}: {exc}'
        result['traceback'] = __import__('traceback').format_exc()[-4000:]
        say('ERROR ' + result['error'])
    finally:
        try:
            os.chdir(previous)
        except Exception:
            pass
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--out')
    args = parser.parse_args()

    def say(message: str) -> None:
        print(message, file=sys.stderr if args.json else sys.stdout, flush=True)

    result = asyncio.run(run(args, say))
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('RESULT', 'PASS' if result['pass'] else 'FAIL')
        for key, value in result.get('checks', {}).items():
            print(f'{key}: {value}')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
