"""T1-3：4 个任务包 + 3 个领域包的规范字段、角色/门禁、样例与路由可读。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import yaml
from langbot_plugin.skill_store import SkillStore

from kb_core import skills as kb_skills
from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skills import (
    ProductSkillPreloader,
    ProductSkillService,
    builtin_skill_specs,
)
from langbot.pkg.utils import constants

REPO_ROOT = Path(__file__).resolve().parents[2]
SEED_ROOT = REPO_ROOT / 'builtin' / 'skills'

TASK_PACKAGES = {
    'writing-task': 'write',
    'revise-task': 'revise',
    'review-task': 'review',
    'polish-task': 'polish',
}
TASK_ROLES = {
    'writing-task': ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8'],
    'revise-task': ['A1', 'A2', 'A4', 'A7', 'A8'],
    'review-task': ['A1', 'A5', 'A6', 'A8'],
    'polish-task': ['A7', 'A8'],
}
DOMAIN_PACKAGES = {
    'ehs-expert': 'ehs',
    'computer-expert': 'computer',
    'legal-finance-expert': 'legal-finance',
}
CORE_IDS = {*TASK_PACKAGES, *DOMAIN_PACKAGES}
# T5-3 新增的核心文种/领域包；旧 13 种子与 T1-3 的 7 个核心包保持原 id。
NEW_CORE_IDS = {'xiaoshuo', 'shige', 'power-expert', 'engineering-expert'}
ALL_CORE_IDS = CORE_IDS | NEW_CORE_IDS
LEGACY_13 = {
    'biaoshu', 'capital-21c', 'excel', 'fangan', 'gongwen', 'grilling', 'guifan',
    'jiancha', 'jishu-wendang', 'lunwen', 'ppt', 'zhaobiao', 'zhidu',
}
ALLOWED_EXTENSIONS = {
    '.md', '.markdown', '.txt', '.csv', '.json', '.yaml', '.yml',
    '.png', '.jpg', '.jpeg', '.svg', '.webp', '.docx', '.xlsx', '.pptx', '.pdf',
}


def _frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding='utf-8')
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.S)
    assert match, path
    meta = yaml.safe_load(match.group(1))
    assert isinstance(meta, dict), path
    return meta, text[match.end():]


def test_core_packages_have_top_level_fields_without_legacy_metadata_key() -> None:
    specs = {spec['name']: spec for spec in builtin_skill_specs()}
    assert set(specs) == LEGACY_13 | ALL_CORE_IDS
    assert len(specs) == 24
    for name in sorted(ALL_CORE_IDS):
        package = SEED_ROOT / name
        meta, body = _frontmatter(package / 'SKILL.md')
        assert 'metadata' not in meta, name
        assert meta['name'] == specs[name]['name'] == name
        assert meta['display_name'] == specs[name]['display_name']
        assert meta['description'] == specs[name]['description']
        assert meta['kind'] == specs[name]['kind']
        assert meta['summary'] == specs[name]['summary']
        assert meta['triggers'] == specs[name]['triggers']
        assert meta['license'] == 'MIT'
        assert meta['source'] == 'builtin'
        assert meta['version'] == '1.0.0'
        assert meta['tests'] == 'tests'
        assert '`kb.' not in body, name
        assert len(body) <= 24000, name
        assert (package / 'SKILL.md').stat().st_size <= 512 * 1024


def test_core_tasks_keep_role_subsets_gates_and_samples() -> None:
    for name, task in TASK_PACKAGES.items():
        package = SEED_ROOT / name
        meta, body = _frontmatter(package / 'SKILL.md')
        assert meta['kind'] == 'task'
        assert meta['task'] == task
        assert meta['roles'] == TASK_ROLES[name]
        assert meta['primary'] == 'true'
        assert meta['deliverable']
        assert '## 角色子集' in body
        assert '## 门禁' in body
        assert '## 样例' in body
        assert 'tests/samples.json' in body
        samples = json.loads((package / 'tests' / 'samples.json').read_text(encoding='utf-8'))
        assert samples['task'] == task
        assert len(samples['samples']) == 2
        for sample in samples['samples']:
            assert sample['input']
            assert sample['expected']['task'] == task
            assert sample['expected']['roles'] == TASK_ROLES[name]
            assert sample['expected']['primary'] is True


def test_core_domains_have_roles_gates_checklists_and_samples() -> None:
    for name, profile in DOMAIN_PACKAGES.items():
        package = SEED_ROOT / name
        meta, body = _frontmatter(package / 'SKILL.md')
        assert meta['kind'] == 'domain'
        assert meta['task'] == 'write,revise,review'
        assert meta['roles'] == ['A2', 'A5', 'A6', 'A7']
        assert meta['review_profile'] == profile
        assert meta['requires_tools'] == ['kb_search', 'web_search']
        assert '## 角色子集与门禁' in body
        assert '门禁：' in body
        assert '## 检查清单' in body
        assert '## 样例' in body
        assert 'tests/samples.json' in body
        assert (package / 'references' / 'checklist.md').is_file()
        samples = json.loads((package / 'tests' / 'samples.json').read_text(encoding='utf-8'))
        assert samples['kind'] == 'domain'
        assert len(samples['samples']) == 2
        for sample in samples['samples']:
            assert sample['input']
            assert sample['expected']['kind'] == 'domain'
            assert sample['expected']['roles'] == ['A2', 'A5', 'A6', 'A7']
            assert sample['expected']['review_profile'] == profile
            assert sample['expected']['requires_tools'] == ['kb_search', 'web_search']


def test_core_packages_do_not_conflict_with_existing_assets_or_budgets() -> None:
    specs = builtin_skill_specs()
    ids = [spec['name'] for spec in specs]
    displays = [spec['display_name'] for spec in specs]
    triggers = [trigger for spec in specs for trigger in spec['triggers']]
    assert len(ids) == len(set(ids)) == 24
    assert len(displays) == len(set(displays)) == 24
    assert len(triggers) == len(set(triggers))
    assert LEGACY_13.isdisjoint(CORE_IDS)
    for name in sorted(CORE_IDS):
        package = SEED_ROOT / name
        files = [path for path in package.rglob('*') if path.is_file()]
        assert sum(path.stat().st_size for path in files) <= 32 * 1024 * 1024
        assert len(files) <= 500
        for path in files:
            assert not path.is_symlink()
            assert path.suffix.lower() in ALLOWED_EXTENSIONS, path
            assert path.stat().st_size <= 10 * 1024 * 1024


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

    async def update_skill(self, context, name, data, *, base_revision):
        return self.store.update_skill(name, data, base_revision=base_revision)

    async def write_skill_file(self, context, name, path, content, *, base_revision):
        return self.store.write_skill_file(name, path, content, base_revision=base_revision)


def _service(tmp_path, monkeypatch):
    monkeypatch.setattr(constants, 'instance_id', 'instance-test')
    store = SkillStore(tmp_path / 'skills').scoped('ws-test')
    manager = _Manager()
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=manager,
        logger=logging.getLogger('test-t1-3'),
    )
    return ProductSkillService(ap), manager, store


def test_core_packages_install_select_and_are_visible_to_router(tmp_path, monkeypatch) -> None:
    service, manager, store = _service(tmp_path, monkeypatch)
    seeded = asyncio.run(service.ensure_seeded())
    assert set(seeded['seeded']) == LEGACY_13 | ALL_CORE_IDS
    assert seeded['failed'] == {}
    assert manager.reloads == 1
    assert {item['name'] for item in store.list_skills()} == LEGACY_13 | ALL_CORE_IDS

    catalog = asyncio.run(service.catalog())
    preloader = ProductSkillPreloader(service)
    with kb_skills.using_catalog(catalog):
        for name in sorted(CORE_IDS):
            record = catalog[name]
            assert record['kind'] in {'task', 'domain'}
            assert record['tests'] == 'tests'
            files = {item['path'] for item in record['files']}
            assert 'tests/samples.json' in files
            sample_text = store.read_skill_resource(name, 'tests/samples.json')['content']
            assert json.loads(sample_text)['samples']
            selected = kb_skills.select('按这个包处理', explicit=name)
            assert selected and selected['id'] == name
            hits = [hit['id'] for hit in kb_skills.match(record['triggers'][0], limit=20)]
            assert name in hits
            manual = asyncio.run(preloader.prepare('按这个包处理', explicit=name))
            assert manual['id'] == name
            manual_by_name = asyncio.run(
                preloader.prepare('按这个包处理', explicit=record['name'])
            )
            assert manual_by_name['id'] == name

    # 7 个核心包进入统一目录后，原 13 个种子仍在，用户显式选择不被覆盖。
    explicit = asyncio.run(preloader.prepare('随便问问', explicit='polish-task'))
    assert explicit['id'] == 'polish-task'
    assert explicit['reason'] == 'explicit'


def test_seed_meta_backfills_missing_rows_without_overwriting(tmp_path, monkeypatch) -> None:
    service, _manager, store = _service(tmp_path, monkeypatch)
    asyncio.run(service.ensure_seeded())
    meta = SkillMetaStore(tmp_path / 'product.db', SkillScope('ws-test', 'instance-test'))
    meta.ensure_schema()
    assert meta.get_meta('power-expert') is None

    expected = LEGACY_13 | ALL_CORE_IDS
    first = asyncio.run(service.sync_seed_meta(meta_store=meta))
    assert set(first['created']) == expected
    assert first['failed'] == {}
    assert meta.get_meta('power-expert')['display_name'] == '电力能源专家'
    assert meta.get_install('power-expert')['source_kind'] == 'builtin'
    assert meta.get_meta('power-expert')['revision'] == store.get_skill('power-expert')['revision']

    second = asyncio.run(service.sync_seed_meta(meta_store=meta))
    assert second == {'created': [], 'failed': {}}
