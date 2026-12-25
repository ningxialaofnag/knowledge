#!/usr/bin/env python3
"""T1-7 隔离环境验证：自动开关、许可确认、插件分支与改造器。

不写生产技能目录、生产 kbx_*、生产审计或生产改造目录；全部使用临时
SkillStore、临时 SQLite、临时 LANGBOT_DATA_ROOT 与 MockTransport。
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import socket
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[5]
SRC = ROOT / 'kb-next' / 'src'
sys.path.insert(0, str(SRC))

TMP = Path(tempfile.mkdtemp(prefix='t1-7-verify-'))
os.environ['LANGBOT_DATA_ROOT'] = str(TMP / 'langbot-data')
os.environ['KB_DATA_DIR'] = str(TMP / 'data')
os.environ['KB_ROOT'] = str(TMP)

import httpx
from langbot_plugin.skill_store import SkillStore

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.utils import constants


class Binding:
    workspace_uuid = 'ws-verify'
    placement_generation = 1


class WorkspaceService:
    async def get_local_execution_binding(self):
        return Binding()


class Manager:
    def __init__(self) -> None:
        self.reloads = 0

    async def reload_skills(self, context) -> None:
        self.reloads += 1


class Repository:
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


def skill_text(name: str, *, license_name: str | None = 'MIT', description: bool = True) -> str:
    lines = [
        '---',
        f'name: {name}',
        'display_name: 验证技能',
        'kind: writing',
        'triggers: [验证技能]',
        'summary: T1-7 隔离验证',
        'version: 1.0.0',
    ]
    if description:
        lines.append('description: 用于 T1-7 自动安装和改造分支验证的技能包')
    if license_name is not None:
        lines.append(f'license: {license_name}')
    lines += ['---', '', '# 验证技能', '', '原始正文，不得改写。', '']
    return '\n'.join(lines)


def package(**kwargs) -> bytes:
    files: dict[str, bytes] = {
        'SKILL.md': skill_text(**kwargs).encode('utf-8'),
        'notes.txt': '原有随包说明。\n'.encode('utf-8'),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def transport(data: bytes) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=data, headers={'content-type': 'application/zip'}
        )

    return httpx.MockTransport(handler)


async def main() -> int:
    constants.instance_id = 'instance-verify'
    socket.getaddrinfo = lambda host, port, *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port or 443))
    ]
    store = SkillStore(TMP / 'skills').scoped('ws-verify')
    manager = Manager()
    ap = SimpleNamespace(
        skill_repository=Repository(store),
        workspace_service=WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('verify-t1-7'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(TMP / 'product.db', SkillScope('ws-verify', 'instance-verify'))
    meta.ensure_schema()
    ap.product_skill_installer = SkillInstaller(
        ap, meta_store=meta, transform_root=TMP / 'transforms'
    )
    installer = ap.product_skill_installer

    checks: dict[str, bool] = {}
    details: dict[str, object] = {}

    meta.write_settings(auto_install=False, actor='verify')
    off_result = await installer.auto_install_url(
        'https://example.com/off.zip', actor='verify'
    )
    checks['auto_install_can_be_disabled'] = (
        off_result.get('decision') == 'auto_install_disabled'
        and not off_result.get('installed')
    )
    checks['settings_audited'] = any(
        row.get('action') == 'skill_settings'
        for row in meta.list_audit(action='skill_settings')
    )
    meta.write_settings(auto_install=True, actor='verify')

    standard = SkillInstaller(
        ap,
        meta_store=meta,
        transport=transport(package(name='verify-standard')),
        transform_root=TMP / 'transforms',
    )
    standard_result = await standard.auto_install_url(
        'https://example.com/standard.zip', actor='verify'
    )
    checks['standard_auto_installed'] = (
        standard_result.get('decision') == 'installed'
        and bool(standard_result.get('installed'))
    )
    checks['standard_catalog_visible'] = 'verify-standard' in await service.catalog()
    checks['standard_audited'] = any(
        row.get('action') == 'skill.install.url'
        for row in meta.list_audit(target='verify-standard')
    )

    license_installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=transport(package(name='verify-license', license_name=None)),
        transform_root=TMP / 'transforms',
    )
    license_decision = await license_installer.auto_install_url(
        'https://example.com/no-license.zip', actor='verify'
    )
    checks['missing_license_requires_confirmation'] = (
        license_decision.get('decision') == 'needs_license_confirmation'
        and bool(license_decision.get('requires_confirmation'))
        and 'verify-license' not in await service.catalog()
    )
    license_result = await license_installer.install_url(
        'https://example.com/no-license.zip',
        actor='verify',
        confirm_local_use=True,
    )
    license_paths = {
        str(item.get('path') or '')
        for item in store.list_skill_resources('verify-license').get('entries', [])
        if not item.get('is_dir')
    }
    checks['local_use_install_does_not_fake_license'] = (
        bool(license_result.get('installed'))
        and not license_result['skill'].get('license_declared')
        and 'LICENSE' not in license_paths
    )
    checks['local_use_confirmation_audited'] = any(
        row.get('action') == 'skill.license.local_use_confirmed'
        for row in meta.list_audit(target='verify-license')
    )

    marker = TMP / 'script-ran.txt'
    script_data = package(name='verify-script')
    script_buffer = io.BytesIO(script_data)
    with zipfile.ZipFile(script_buffer, 'a', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            'scripts/run.py',
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\n",
        )
    script_data = script_buffer.getvalue()
    script_installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=transport(script_data),
        transform_root=TMP / 'transforms',
    )
    script_result = await script_installer.auto_install_url(
        'https://example.com/script.zip', actor='verify'
    )
    checks['script_goes_to_plugin_branch'] = (
        script_result.get('decision') == 'plugin_required'
        and script_result.get('branch') == 'plugin'
        and script_result.get('auto_executed') is False
        and not marker.exists()
        and 'verify-script' not in await service.catalog()
    )

    transform_original = package(name='verify-transform', description=False)
    transform_installer = SkillInstaller(
        ap,
        meta_store=meta,
        transport=transport(transform_original),
        transform_root=TMP / 'transforms',
    )
    transform_preview = await transform_installer.auto_install_url(
        'https://example.com/transform.zip', actor='verify'
    )
    transform_id = str(transform_preview.get('transform_id') or '')
    transform_dir = TMP / 'transforms' / transform_id
    manifest = json.loads((transform_dir / 'manifest.json').read_text(encoding='utf-8'))
    transformed = zipfile.ZipFile(io.BytesIO((transform_dir / 'transformed.zip').read_bytes()))
    transformed_text = transformed.read('SKILL.md').decode('utf-8')
    checks['transform_preview_only'] = (
        transform_preview.get('decision') == 'needs_transform'
        and not transform_preview.get('installed')
        and 'verify-transform' not in await service.catalog()
    )
    checks['transform_keeps_original_and_body'] = (
        (transform_dir / 'original.zip').read_bytes() == transform_original
        and manifest['preserved']['body_unchanged'] is True
        and '原始正文，不得改写。' in transformed_text
        and 'notes.txt' in transformed.namelist()
        and '由智能体补写' in transformed_text
    )
    checks['transform_does_not_add_license'] = (
        manifest['preserved']['license_not_added'] is True
        and 'LICENSE' not in transformed.namelist()
    )
    transformed.close()
    transform_installed = await transform_installer.install_transform(
        transform_id, actor='verify'
    )
    checks['transform_installs_after_confirmation'] = (
        transform_installed.get('installed') is True
        and 'verify-transform' in await service.catalog()
        and (transform_installed.get('transform') or {}).get('transform_id') == transform_id
    )
    checks['transform_audited'] = {
        row.get('action') for row in meta.list_audit(target='verify-transform')
    } >= {'skill.transform.preview', 'skill.transform.install'}

    details['transform_changes'] = transform_preview.get('changes') or []
    details['installed'] = sorted(str(item.get('name')) for item in store.list_skills())
    details['manager_reloads'] = manager.reloads
    result = {
        'pass': all(checks.values()),
        'checks': checks,
        'details': details,
        'isolated_root': str(TMP),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
