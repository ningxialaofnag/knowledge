#!/usr/bin/env python3
"""T1-6 隔离环境真实公网 HTTPS 安装验证。

不写生产技能目录、生产 kbx_* 或生产审计；使用临时 SkillStore、临时 SQLite
和临时 LANGBOT_DATA_ROOT。真实 URL 指向公开 MIT 技能的固定提交。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[5]
SRC = ROOT / 'kb-next' / 'src'
sys.path.insert(0, str(SRC))

TMP = Path(tempfile.mkdtemp(prefix='t1-6-real-'))
os.environ['LANGBOT_DATA_ROOT'] = str(TMP / 'langbot-data')
os.environ['KB_DATA_DIR'] = str(TMP / 'data')
os.environ['KB_ROOT'] = str(TMP)

from langbot_plugin.skill_store import SkillStore
from quart import Quart

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.utils import constants

PUBLIC_URL = (
    'https://raw.githubusercontent.com/pjt222/agent-almanac/'
    '002ec252499c1037105bc66cdcf4ee8ca7afc4a4/skills/create-skill/SKILL.md'
)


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


async def main() -> int:
    constants.instance_id = 'instance-verify'
    store = SkillStore(TMP / 'skills').scoped('ws-verify')
    manager = Manager()
    ap = SimpleNamespace(
        skill_repository=Repository(store),
        workspace_service=WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('verify-t1-6'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(TMP / 'product.db', SkillScope('ws-verify', 'instance-verify'))
    meta.ensure_schema()
    ap.product_skill_installer = SkillInstaller(ap, meta_store=meta)

    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    client = app.test_client()

    response = await client.post(
        '/api/product/settings/extensions/skills/install-url',
        json={'url': PUBLIC_URL},
    )
    payload = await response.get_json()
    status = response.status_code
    if status != 200 or not payload.get('ok'):
        print(json.dumps({'pass': False, 'status': status, 'payload': payload}, ensure_ascii=False, indent=2))
        return 1

    name = str((payload.get('skill') or {}).get('name') or '')
    catalog = await service.catalog()
    row = meta.get_meta(name)
    install = meta.get_install(name)
    audit = meta.list_audit(target=name)
    checks = {
        'api_200': status == 200,
        'public_url_succeeded': bool(payload.get('installed')),
        'source_external': (payload.get('skill') or {}).get('source') == 'external',
        'license_mit': (payload.get('skill') or {}).get('license') == 'MIT',
        'sha256_64': len(str((payload.get('skill') or {}).get('sha256') or '')) == 64,
        'catalog_visible_without_restart': name in catalog,
        'catalog_source_external': (catalog.get(name) or {}).get('source') == 'external',
        'manager_reloaded': manager.reloads >= 1,
        'kbx_meta_written': row is not None and row.get('source') == 'external',
        'kbx_install_written': install is not None and install.get('source_kind') == 'url',
        'kbx_source_url_recorded': (install or {}).get('source_url') == PUBLIC_URL,
        'kbx_license_recorded': (install or {}).get('license') == 'MIT',
        'kbx_version_recorded': (install or {}).get('version') == '1.2',
        'kbx_audit_recorded': bool(audit) and audit[0].get('action') == 'skill.install.url',
    }

    for url, code in (
        ('http://example.com/skill.zip', 'unsupported_scheme'),
        ('https://127.0.0.1/skill.zip', 'private_network'),
    ):
        bad_response = await client.post(
            '/api/product/settings/extensions/skills/install-url',
            json={'url': url},
        )
        bad = await bad_response.get_json()
        checks[f'rejects_{code}'] = (
            bad_response.status_code == 400 and bad.get('code') == code
        )

    result = {
        'pass': all(checks.values()),
        'public_url': PUBLIC_URL,
        'name': name,
        'skill': payload.get('skill'),
        'checks': checks,
        'installed_files': sorted(str(item.get('name')) for item in store.list_skills()),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
