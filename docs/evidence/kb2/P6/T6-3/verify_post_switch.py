#!/usr/bin/env python3
"""T6-3：以 T6-1 生产后快照为 1.6.6 基线，核对 2.0.0 切换后的生产只读快照。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
BEFORE = ROOT / 'docs/evidence/kb2/P6/T6-1/production-after/snapshot.json'
AFTER = ROOT / 'docs/evidence/kb2/P6/T6-3/production-after.json'

checks: list[tuple[str, bool, str]] = []


def add(name: str, ok: bool, detail: str) -> None:
    checks.append((name, bool(ok), detail))


def main() -> int:
    before = json.loads(BEFORE.read_text(encoding='utf-8'))
    after = json.loads(AFTER.read_text(encoding='utf-8'))
    add('version=2.0.0', after['version']['version'] == '2.0.0', after['version']['version'])
    add('about=2.0.0', after['about']['version'] == '2.0.0', after['about']['version'])
    add('version commit', after['version']['commit'] == 'cf57bed', after['version']['commit'])
    add('四服务 active', all(v == 'active' for v in after['services'].values()), str(after['services']))
    for key in ('docs', 'nodes', 'edges', 'kpages'):
        add(f'{key} 与 1.6.6 基线相同', before['stats'][key] == after['stats'][key],
            f"{before['stats'][key]} -> {after['stats'][key]}")
    add('chunks 不减少且继续入库', after['stats']['chunks'] >= before['stats']['chunks'],
        f"{before['stats']['chunks']} -> {after['stats']['chunks']}")
    add('旧快照核心 checks 全部 true（除技能数 22）',
        all(v for k, v in after['checks'].items() if k != 'skills_22'),
        str([k for k, v in after['checks'].items() if not v]))
    old_skills = {item for values in before['skills']['by_kind'].values() for item in values}
    new_skills = {item for values in after['skills']['by_kind'].values() for item in values}
    add('旧 22 条技能全部保留', old_skills <= new_skills, f'removed={sorted(old_skills - new_skills)}')
    add('新增仅 2 个领域包', new_skills - old_skills == {'engineering-expert', 'power-expert'},
        f'added={sorted(new_skills - old_skills)}')
    add('技能 24 条全部 enabled', after['skills'].get('all_enabled') is True and after['skills'].get('count') == 24,
        f"count={after['skills'].get('count')}")
    add('13 个 legacy_id 保留', len(after['skills'].get('legacy_ids', {})) == 13,
        str(len(after['skills'].get('legacy_ids', {}))))
    add('kbx 技能四表 24', all(after['db_counts'][k] == 24 for k in
        ('kbx_skill_meta', 'kbx_skill_install', 'kbx_skill_version', 'kbx_skill_alias')),
        str({k: after['db_counts'][k] for k in ('kbx_skill_meta', 'kbx_skill_install', 'kbx_skill_version', 'kbx_skill_alias')}))
    add('审计不少于基线', after['db_counts']['kbx_audit_log'] >= before['db_counts']['kbx_audit_log'],
        f"{before['db_counts']['kbx_audit_log']} -> {after['db_counts']['kbx_audit_log']}")
    add('writing_state 保留', after['db_counts']['kbx_writing_state'] == 5,
        str(after['db_counts']['kbx_writing_state']))
    add('会话数保留', after['db_counts']['product_conversations'] == before['db_counts']['product_conversations'],
        f"{before['db_counts']['product_conversations']} -> {after['db_counts']['product_conversations']}")
    add('bots 保留', before['bots'] == after['bots'], str(after['bots']))
    add('WPS 保留', before['wps']['counts'] == after['wps']['counts'], str(after['wps']['counts']))
    add('WPS 授权', after['wps']['auth'].get('state') == 'authorized', str(after['wps']['auth'].get('state')))
    add('检索命中', len(after['search'].get('results', [])) > 0, str(len(after['search'].get('results', []))))

    for name, ok, detail in checks:
        print(f'{"PASS" if ok else "FAIL"}  {name}: {detail}')
    failed = [name for name, ok, _ in checks if not ok]
    print()
    print('RESULT:', 'PASS' if not failed else 'FAIL')
    if failed:
        print('FAILED:', failed)
    return 0 if not failed else 1


if __name__ == '__main__':
    raise SystemExit(main())
