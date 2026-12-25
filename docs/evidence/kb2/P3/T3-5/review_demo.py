"""T3-5 确定性演示：审校清单分组、缺包回退与 A3 领域检索范围。"""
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
sys.path.insert(0, str(ROOT / 'kb-next' / 'sdk' / 'src'))

from langbot_plugin.skill_store import SkillStore  # noqa: E402

from langbot.pkg.product.skills import ProductSkillService  # noqa: E402
from langbot.pkg.product.writing_review import (  # noqa: E402
    build_review_checklist,
    domain_retrieval_scope,
)
from langbot.pkg.product.writing_route import ProductWritingRouteService  # noqa: E402
from langbot.pkg.utils import constants  # noqa: E402


class _Binding:
    workspace_uuid = 'ws-demo'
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


def main() -> None:
    constants.instance_id = 'instance-demo'
    root = Path(tempfile.mkdtemp(prefix='kb-t3-5-'))
    store = SkillStore(root / 'skills').scoped('ws-demo')
    ap = SimpleNamespace(
        skill_repository=_Repo(store),
        workspace_service=_WorkspaceService(),
        skill_mgr=_Manager(),
        logger=logging.getLogger('review-demo'),
    )
    service = ProductSkillService(ap)
    asyncio.run(service.ensure_seeded())
    catalog = asyncio.run(service.catalog())

    def plan(ids):
        rows = []
        for skill_id, role in ids:
            rows.append(
                {
                    'id': skill_id,
                    'role': role,
                    'name': catalog[skill_id]['name'],
                    'kb_scope': catalog[skill_id].get('kb_scope', ''),
                    'preferred_sources': catalog[skill_id].get('preferred_sources', ''),
                    'review_profile': catalog[skill_id].get('review_profile', ''),
                }
            )
        return {'skills': rows, 'tools_needed': []}

    full_plan = plan([('gongwen', 'writing'), ('ehs-expert', 'domain')])
    baseline_only_plan = plan([('gongwen', 'writing')])
    missing_plan = {
        'skills': [
            {'id': 'not-installed-writing', 'role': 'writing', 'name': '未安装文体包'},
            {'id': 'not-installed-domain', 'role': 'domain', 'name': '未安装领域包'},
        ],
        'tools_needed': [],
    }

    checklist = build_review_checklist(full_plan, catalog=catalog)
    baseline_only = build_review_checklist(baseline_only_plan, catalog=catalog)
    missing = build_review_checklist(missing_plan, catalog=catalog)

    async def no_model(**kwargs):  # pragma: no cover - 手工选择不调用模型
        raise AssertionError('manual selection must not call model')

    route = ProductWritingRouteService(call_model=no_model)
    routed = asyncio.run(
        route.route(
            {},
            text='写一份冬季安全生产培训通知',
            catalog={
                key: catalog[key]
                for key in ('gongwen', 'ehs-expert')
            },
            explicit=['gongwen', 'ehs-expert'],
            allow_auto=False,
        )
    )

    result = {
        'route_plan': routed,
        'checklist': {
            'writing': checklist['writing'],
            'domain': checklist['domain'],
            'counts': checklist['counts'],
            'fallback': checklist['fallback'],
            'a5': checklist['a5'],
            'a6': checklist['a6'],
            'a5_items': checklist['a5_items'],
            'a6_items': checklist['a6_items'],
        },
        'baseline_only': {
            'writing': baseline_only['writing'],
            'domain': baseline_only['domain'],
            'counts': baseline_only['counts'],
            'fallback': baseline_only['fallback'],
            'a5': baseline_only['a5'],
            'a6': baseline_only['a6'],
        },
        'missing_packages': {
            'writing': missing['writing'],
            'domain': missing['domain'],
            'counts': missing['counts'],
            'fallback': missing['fallback'],
            'a5': missing['a5'],
            'a6': missing['a6'],
        },
        'retrieval_scope': {
            'domain': domain_retrieval_scope(full_plan),
            'without_domain': domain_retrieval_scope(baseline_only_plan),
        },
        'checks': {
            'baseline_from_writing_package': checklist['writing']['checklist_source'] == 'gongwen:SKILL.md',
            'professional_from_domain_reference': checklist['domain']['checklist_source']
            == 'ehs-expert:references/checklist.md',
            'a5_a6_disjoint': not (
                {item['text'] for item in checklist['a5_items']}
                & {item['text'] for item in checklist['a6_items']}
            ),
            'no_domain_has_no_professional_items': baseline_only['professional'] == [],
            'missing_package_falls_back': missing['fallback']['used_default_baseline'] is True,
            'missing_domain_has_no_professional_items': missing['professional'] == [],
            'route_plan_has_domain_scope': any(
                row.get('kb_scope') and row.get('preferred_sources')
                for row in routed['skills']
            ),
            'a3_internal_first': domain_retrieval_scope(full_plan)['source_priority'][:2]
            == ['用户提供的材料', '知识中枢内部知识库'],
            'a3_missing_marker': domain_retrieval_scope(full_plan)['missing_marker'] == '待核实',
            'a3_without_domain_keeps_default': domain_retrieval_scope(baseline_only_plan)[
                'domain_selected'
            ]
            is False,
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
