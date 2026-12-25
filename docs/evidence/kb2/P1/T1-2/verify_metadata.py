#!/usr/bin/env python3
"""T1-2 只读核对：22 条存量技能、种子 frontmatter 与 kbx_skill_meta 重建。"""

from __future__ import annotations

import collections
import json
import re
import sqlite3
from pathlib import Path

import yaml
from langbot_plugin.skill_store import SkillStore, skill_namespace

from langbot.pkg.product.skill_metadata import (
    build_skill_meta_row,
    normalize_skill_metadata,
)


ROOT = Path('/vol2/@appdata/trim.knowledgehub/rag-stack')
DB = ROOT / 'data/product/langbot.db'
EV = ROOT / 'docs/evidence/kb2/P1/T1-2'
FM_RE = re.compile(r'^---\s*\n(.*?)\n---[ \t]*\n', re.S)
REQUIRED = ('display_name', 'description', 'kind', 'task', 'domain', 'triggers', 'summary', 'source')
FIELDS = ('display_name', 'description', 'kind', 'domain', 'task', 'triggers', 'doctype', 'license', 'source')


def connection():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def read_store(con) -> tuple[SkillStore, str]:
    row = con.execute('select workspace_uuid, instance_uuid from kbx_skill_meta limit 1').fetchone()
    namespace = skill_namespace(row['instance_uuid'], row['workspace_uuid'])
    return SkillStore(ROOT / 'data/product/skills').scoped(namespace), namespace


def current_rows(con):
    return {row['name']: dict(row) for row in con.execute('select * from kbx_skill_meta order by name')}


def main() -> int:
    con = connection()
    store, namespace = read_store(con)
    skills = store.list_skills()
    records = {skill['name']: normalize_skill_metadata(skill) for skill in skills}
    db_rows = current_rows(con)
    before = {row['name']: row for row in json.loads((EV / 'db-meta-before.json').read_text(encoding='utf-8'))}
    aliases = list(con.execute('select name, alias from kbx_skill_alias order by name, alias'))

    failures: list[str] = []
    print('== 1. 22 条存量技能元数据完整性 ==')
    print('namespace:', namespace, 'skills:', len(skills), 'kbx_skill_meta:', len(db_rows))
    if len(skills) != 22 or len(db_rows) != 22:
        failures.append('技能或 kbx_skill_meta 数量不是 22')
    if set(records) != set(db_rows):
        failures.append('技能仓库与 kbx_skill_meta 的 id 集合不一致')
    for name, record in sorted(records.items()):
        missing = [field for field in REQUIRED if not record.get(field)]
        if missing:
            failures.append(f'{name} 缺字段 {missing}')
        if record['source'] == 'builtin' and not record['license']:
            failures.append(f'{name} 内置技能缺 license')
        print(
            f'  {name:22} kind={record["kind"]:7} source={record["source"]:7} '
            f'license={record["license"] or "-":4} task={record["task"] or "-":24} '
            f'domain={record["domain"] or "-"}'
        )

    print('\n== 2. 显示名/触发词重复 ==')
    displays = collections.Counter(record['display_name'] for record in records.values())
    print('duplicate display_name:', [key for key, count in displays.items() if count > 1])
    trigger_map = collections.defaultdict(list)
    for name, record in records.items():
        for trigger in record['triggers']:
            trigger_map[trigger].append(name)
    dupes = {key: value for key, value in trigger_map.items() if len(value) > 1}
    print('duplicate triggers:', dupes)
    if any(count > 1 for count in displays.values()) or dupes:
        failures.append('存在重复显示名或触发词')

    print('\n== 3. 原 id/显示名/触发词/别名/legacy_id 保留 ==')
    for name, record in sorted(records.items()):
        old = before.get(name)
        if old is None:
            failures.append(f'{name} 不在 before 快照')
            continue
        if old['display_name'] != record['display_name']:
            failures.append(f'{name} 显示名变化')
        if json.loads(old['triggers_json'] or '[]') != record['triggers']:
            failures.append(f'{name} 触发词变化')
        if old['legacy_id'] != record['legacy_id']:
            failures.append(f'{name} legacy_id 变化')
    print('before rows:', len(before), 'alias rows:', len(aliases))
    print('alias/display rows preserved:', len(aliases) == 22 and len(before) == 22)
    if len(before) != 22 or len(aliases) != 22:
        failures.append('before 快照/别名表条数变化')

    print('\n== 4. kbx_skill_meta 重建核对 ==')
    mismatches = 0
    for name, record in sorted(records.items()):
        skill = next(item for item in skills if item['name'] == name)
        rebuilt = build_skill_meta_row(skill, revision=skill['revision'])
        existing = db_rows[name]
        for column in (
            'name', 'revision', 'legacy_id', 'source', 'display_name', 'description',
            'kind', 'task', 'domain', 'triggers_json', 'doctype', 'summary', 'meta_json', 'digest',
        ):
            if str(rebuilt[column]) != str(existing[column]):
                mismatches += 1
                print('  MISMATCH', name, column, repr(existing[column])[:100], '!=', repr(rebuilt[column])[:100])
    print('rebuilt rows:', len(records), 'mismatched columns:', mismatches)
    if mismatches:
        failures.append('kbx_skill_meta 重建存在差异')

    print('\n== 5. 13 个种子 frontmatter 核对 ==')
    seed_count = 0
    for root in (ROOT / 'kb-next/builtin/skills', ROOT / 'kb-next/builtin/user_skills'):
        for path in sorted(root.glob('*/SKILL.md')):
            text = path.read_text(encoding='utf-8')
            match = FM_RE.match(text)
            meta = yaml.safe_load(match.group(1)) if match else {}
            normalized = normalize_skill_metadata(meta)
            seed_count += 1
            missing = [field for field in FIELDS if not normalized.get(field)]
            print(
                f'  {path.parent.name:22} kind={normalized["kind"]:7} raw={normalized["kind_raw"]:9} '
                f'missing={missing}'
            )
            if normalized['kind'] not in {'writing', 'domain', 'task'}:
                failures.append(f'{path.parent.name} 种子 kind 归一失败')
            # 种子上要求补的字段：写作文种/任务/领域包必有的字段；doctype 仅适用时。
            required_seed = ('display_name', 'description', 'kind', 'domain', 'task', 'triggers', 'summary', 'source')
            if any(not normalized.get(field) for field in required_seed):
                failures.append(f'{path.parent.name} 种子缺必要字段')
            if normalized['source'] == 'builtin' and not normalized['license']:
                failures.append(f'{path.parent.name} 内置种子缺 license')
    print('seed count:', seed_count)
    if seed_count != 13:
        failures.append('种子数量不是 13')

    print('\n== RESULT ==')
    if failures:
        print('FAIL:', len(failures))
        for failure in failures:
            print('-', failure)
        return 1
    print('PASS: 22 条元数据齐全，22 条索引可重建且 0 差异，13 个种子元数据已补齐，无重复/误删')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
