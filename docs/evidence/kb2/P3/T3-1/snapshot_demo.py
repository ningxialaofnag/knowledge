#!/usr/bin/env python3
"""T3-1 证据：临时技能仓库上的多技能注入、revision 冻结与旧单技能兼容。

只写临时目录，不接触生产数据。输出 T3-1/snapshot-demo.json。
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'kb-next' / 'src'))

from langbot_plugin.skill_store import SkillStore  # noqa: E402

from langbot.pkg.product.skills import ProductSkillPreloader, ProductSkillService  # noqa: E402
from langbot.pkg.utils import constants  # noqa: E402


class _Binding:
    workspace_uuid = 'ws-evidence'
    placement_generation = 1


class _WorkspaceService:
    async def get_local_execution_binding(self):
        return _Binding()


class _Manager:
    async def reload_skills(self, context) -> None:
        return None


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

    async def update_skill(self, context, name, data, *, base_revision):
        return self.store.update_skill(name, data, base_revision=base_revision)

    async def write_skill_file(self, context, name, path, content, *, base_revision):
        return self.store.write_skill_file(name, path, content, base_revision=base_revision)


def _plan(catalog: dict) -> dict:
    roles = {
        'gongwen': ('writing', '用户要写一份正式通知'),
        'ehs-expert': ('domain', '主题涉及安全环保'),
        'writing-task': ('task', '新写一篇'),
    }
    return {
        'route_version': 'evidence',
        'catalog_snapshot': 'snap-evidence-route',
        'source': 'rule',
        'skills': [
            {
                'id': skill_id,
                'role': roles[skill_id][0],
                'name': catalog[skill_id]['name'],
                'revision': catalog[skill_id]['revision'],
                'digest': catalog[skill_id]['digest'],
                'reason': roles[skill_id][1],
                'confidence': 0.95,
                'source': 'rule',
            }
            for skill_id in roles
        ],
    }


def _summary(prepared: dict) -> dict:
    return {
        'ids': [row.get('id') for row in prepared.get('skills') or []],
        'roles': [row.get('role') for row in prepared.get('skills') or []],
        'revisions': [row.get('revision') for row in prepared.get('skills') or []],
        'digests': [row.get('digest') for row in prepared.get('skills') or []],
        'revision_matched': [row.get('revision_matched') for row in prepared.get('skills') or []],
        'block_count': str(prepared.get('text') or '').count('【本轮已加载技能：'),
        'text_chars': len(str(prepared.get('text') or '')),
        'brief_has_three_blocks': all(
            f'（{skill_id}）' in str(prepared.get('text') or '')
            for skill_id in ('gongwen', 'ehs-expert', 'writing-task')
        ),
        'catalog_size': (prepared.get('snapshot') or {}).get('catalog_size'),
        'catalog_snapshot': (prepared.get('snapshot') or {}).get('catalog_snapshot'),
        'route_catalog_snapshot': (prepared.get('snapshot') or {}).get('route_catalog_snapshot'),
        'authoritative': (prepared.get('snapshot') or {}).get('authoritative'),
        'missing': prepared.get('missing') or [],
    }


async def main() -> int:
    constants.instance_id = 't3-1-evidence'
    with tempfile.TemporaryDirectory(prefix='kb2-t3-1-') as tmp:
        store = SkillStore(Path(tmp) / 'skills').scoped('ws-evidence')
        ap = SimpleNamespace(
            skill_repository=_Repo(store),
            workspace_service=_WorkspaceService(),
            skill_mgr=_Manager(),
            logger=logging.getLogger('t3-1-evidence'),
        )
        service = ProductSkillService(ap)
        seeded = await service.ensure_seeded()
        catalog = await service.catalog()
        plan = _plan(catalog)
        preloader = ProductSkillPreloader(service)
        multi = await preloader.prepare('写一份冬季安全生产培训通知', route_plan=plan)
        old_revision = catalog['gongwen']['revision']
        old_body = catalog['gongwen']['body']
        updated = await service.update_skill(
            'gongwen', instructions='# 新版本公文\n\n新版本正文。' * 30
        )
        pinned = await preloader.prepare('写一份冬季安全生产培训通知', route_plan=plan)
        legacy = await preloader.prepare('写一份公文通知')
        latest_catalog = await service.catalog(force=True)
        latest = await preloader.prepare(
            '写一份公文通知', route_plan=_plan(latest_catalog)
        )
        result = {
            'temp_repo': True,
            'production_written': False,
            'seeded': len(seeded.get('seeded') or []),
            'old_revision': old_revision,
            'updated_revision': updated.get('revision'),
            'updated_body_changed': not str(old_body).startswith('# 新版本公文'),
            'multi_skill': _summary(multi),
            'same_plan_after_update': _summary(pinned),
            'legacy_single_skill': {
                'id': legacy.get('id'),
                'block_count': str(legacy.get('text') or '').count('【本轮已加载技能：'),
                'authoritative': (legacy.get('snapshot') or {}).get('authoritative'),
            },
            'new_plan_uses_new_revision': {
                'revision': (latest.get('skills') or [{}])[0].get('revision'),
                'is_new': (latest.get('skills') or [{}])[0].get('revision') == updated.get('revision'),
            },
        }
        result['checks'] = {
            'multi_injected_three_packages': result['multi_skill']['block_count'] == 3
            and result['multi_skill']['ids'] == ['gongwen', 'ehs-expert', 'writing-task'],
            'frozen_old_revision_after_catalog_update': result['same_plan_after_update']['revisions'][0]
            == old_revision
            and result['same_plan_after_update']['catalog_snapshot']
            == result['multi_skill']['catalog_snapshot'],
            'route_plan_empty_is_respected': (await preloader.prepare(
                '写一份公文通知', route_plan={'skills': []}
            ))['id'] == '',
            'legacy_single_skill_still_works': result['legacy_single_skill']['id'] == 'gongwen'
            and result['legacy_single_skill']['block_count'] == 1,
            'new_plan_gets_new_revision': result['new_plan_uses_new_revision']['is_new'],
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
