#!/usr/bin/env python3
"""T1-8 隔离验证：中文建议名、改名、旧名别名、重名备选与“以后不再问”。"""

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

TMP = Path(tempfile.mkdtemp(prefix='t1-8-verify-'))
os.environ['LANGBOT_DATA_ROOT'] = str(TMP / 'langbot-data')
os.environ['KB_DATA_DIR'] = str(TMP / 'data')
os.environ['KB_ROOT'] = str(TMP)

import httpx
from langbot_plugin.skill_store import SkillStore
from quart import Quart

from langbot.pkg.product.extensions import ExtensionCenter
from langbot.pkg.product.settings import extensions_api
from langbot.pkg.product.skill_install import SkillInstaller
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skill_naming import SkillNamingService
from langbot.pkg.product.skills import ProductSkillService
from langbot.pkg.product.web_user.routes_shell import _skills_payload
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


def skill_text(name: str, display: str) -> str:
    return '\n'.join(
        [
            '---',
            f'name: {name}',
            f'display_name: {display}',
            'kind: writing',
            'description: T1-8 naming verification skill',
            'license: MIT',
            'triggers: [命名验证]',
            'summary: 用于命名验证的中文用途说明',
            'version: 1.0.0',
            '---',
            '',
            '# 命名验证',
            '',
            '原始正文。',
            '',
        ]
    )


def package(name: str, display: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('SKILL.md', skill_text(name, display))
    return buffer.getvalue()


def transport(data: bytes) -> httpx.MockTransport:
    return httpx.MockTransport(
        lambda request: httpx.Response(
            200, content=data, headers={'content-type': 'application/zip'}
        )
    )


def audit_detail(row):
    detail = row.get('detail')
    if isinstance(detail, str):
        return json.loads(detail)
    return detail or {}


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
        logger=logging.getLogger('verify-t1-8'),
    )
    service = ProductSkillService(ap)
    ap.product_skills = service
    ap.product_extensions = ExtensionCenter(ap)
    meta = SkillMetaStore(TMP / 'product.db', SkillScope('ws-verify', 'instance-verify'))
    meta.ensure_schema()
    naming = SkillNamingService(ap, skills=service, meta_store=meta)
    ap.product_skill_naming = naming
    ap.product_skill_installer = SkillInstaller(
        ap, meta_store=meta, transform_root=TMP / 'transforms'
    )
    installer = ap.product_skill_installer
    checks: dict[str, bool] = {}

    first_data = package('create-skill', 'Create Skill')
    installer._transport = transport(first_data)
    first = await installer.auto_install_url(
        'https://example.com/create-skill.zip', actor='verify'
    )
    install = meta.get_install('create-skill')
    catalog = await service.catalog()
    checks['unconfirmed_name_is_suggested'] = (
        first.get('installed') is True
        and first['skill']['display_name'] == '创建技能'
        and first['naming']['suggested_name'] == '创建技能'
        and first['naming']['name_confirmed'] is False
        and install['name_confirmed'] == 0
    )
    checks['catalog_uses_suggestion_and_keeps_id'] = (
        catalog['create-skill']['name'] == '创建技能'
        and catalog['create-skill']['id'] == 'create-skill'
        and 'Create Skill' in catalog['create-skill']['aliases']
    )

    app = Quart(__name__)
    extensions_api.register_routes(app, ap)
    client = app.test_client()
    response = await client.get(
        '/api/product/settings/extensions/skills/create-skill/naming'
    )
    payload = await response.get_json()
    checks['naming_api_visible'] = (
        response.status_code == 200 and payload['naming']['suggested_name'] == '创建技能'
    )

    before_meta = meta.get_meta('create-skill')
    response = await client.post(
        '/api/product/settings/extensions/skills/create-skill/rename',
        json={'display_name': '创建可复用技能'},
    )
    renamed = await response.get_json()
    after_meta = meta.get_meta('create-skill')
    catalog = await service.catalog()
    old = await service.load_skill('Create Skill')
    current = await service.load_skill('创建可复用技能')
    checks['rename_keeps_internal_id'] = (
        response.status_code == 200
        and renamed.get('id') == 'create-skill'
        and store.get_skill('create-skill') is not None
        and catalog['create-skill']['name'] == '创建可复用技能'
        and catalog['create-skill']['id'] == 'create-skill'
    )
    checks['rename_keeps_revision_and_adds_aliases'] = (
        after_meta['revision'] == before_meta['revision']
        and 'Create Skill' in catalog['create-skill']['aliases']
        and '创建可复用技能' == catalog['create-skill']['name']
        and old is not None
        and old['id'] == 'create-skill'
        and current is not None
        and current['id'] == 'create-skill'
    )
    audits = meta.list_audit(target='create-skill')
    rename_audit = [row for row in audits if row['action'] == 'skill.rename']
    detail = audit_detail(rename_audit[-1]) if rename_audit else {}
    checks['rename_audit_old_new_actor'] = bool(
        rename_audit
        and detail.get('old_display_name') == 'Create Skill'
        and detail.get('new_display_name') == '创建可复用技能'
        and rename_audit[-1]['actor'] == 'local-service'
    )
    payload_rows = {row['id']: row for row in _skills_payload(ap)}
    checks['skills_payload_exposes_naming'] = (
        payload_rows['create-skill']['name'] == '创建可复用技能'
        and 'Create Skill' in payload_rows['create-skill']['aliases']
        and payload_rows['create-skill']['name_confirmed'] is True
    )

    second_data = package('review-skill', '审校技能')
    installer._transport = transport(second_data)
    await installer.auto_install_url('https://example.com/review-skill.zip', actor='verify')
    response = await client.post(
        '/api/product/settings/extensions/skills/create-skill/rename',
        json={'display_name': '审校技能'},
    )
    conflict = await response.get_json()
    checks['duplicate_name_gives_alternatives'] = (
        response.status_code == 409
        and conflict.get('code') == 'display_name_conflict'
        and bool((conflict.get('details') or {}).get('alternatives'))
    )

    meta.write_settings(ask_name=False, actor='verify')
    third_data = package('writing-assistant', 'Writing Assistant')
    installer._transport = transport(third_data)
    third = await installer.auto_install_url(
        'https://example.com/writing-assistant.zip', actor='verify'
    )
    third_install = meta.get_install('writing-assistant')
    checks['ask_name_off_applies_suggestion_without_question'] = (
        third.get('installed') is True
        and third['skill']['display_name'] == '写作助手'
        and third['skill']['name_confirmed'] is True
        and third_install['name_confirmed'] == 1
        and 'Writing Assistant' in (await service.catalog())['writing-assistant']['aliases']
    )
    third_actions = {
        row['action'] for row in meta.list_audit(target='writing-assistant')
    }
    checks['ask_name_off_has_rename_audit'] = 'skill.rename' in third_actions

    result = {
        'pass': all(checks.values()),
        'checks': checks,
        'details': {
            'rename': {
                'id': renamed.get('id'),
                'old_display_name': renamed.get('old_display_name'),
                'display_name': renamed.get('display_name'),
            },
            'conflict_alternatives': (conflict.get('details') or {}).get('alternatives'),
            'installed': sorted(str(item.get('name')) for item in store.list_skills()),
        },
        'isolated_root': str(TMP),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
