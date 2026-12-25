#!/usr/bin/env python3
"""T1-5 验收脚本：在生产库一致性副本与全新库上验证数据层。

不写生产库：生产库只用 ``mode=ro`` 读取，所有建表/重建/冲突测试都在
临时副本或临时新库上执行。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / 'kb-next' / 'src'))

from langbot_plugin.skill_store import SkillStore, skill_namespace  # noqa: E402

from langbot.pkg.product.skill_meta import (  # noqa: E402
    SKILL_TABLES,
    SkillDataError,
    SkillMetaStore,
    SkillScope,
)

DB = ROOT / 'data/product/langbot.db'
STORE_ROOT = ROOT / 'data/product/skills'
ALL_TABLES = [*SKILL_TABLES, 'kbx_writing_state']


def _rows(connection: sqlite3.Connection, table: str) -> list[dict]:
    cursor = connection.execute(f'SELECT * FROM {table}')
    columns = [item[0] for item in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    return sorted(rows, key=lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True))


def _table_digest(connection: sqlite3.Connection) -> dict[str, str]:
    return {
        table: hashlib.sha256(
            json.dumps(_rows(connection, table), ensure_ascii=False, sort_keys=True).encode('utf-8')
        ).hexdigest()
        for table in ALL_TABLES
    }


def _counts(connection: sqlite3.Connection) -> dict[str, int]:
    return {table: connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in ALL_TABLES}


def _read_production() -> tuple[dict, dict, list[dict], SkillScope]:
    connection = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        counts = _counts(connection)
        digests = _table_digest(connection)
        row = connection.execute(
            'SELECT workspace_uuid, instance_uuid FROM kbx_skill_meta ORDER BY name LIMIT 1'
        ).fetchone()
        scope = SkillScope(row['workspace_uuid'], row['instance_uuid'])
        namespace = skill_namespace(scope.instance_uuid, scope.workspace_uuid)
        skills = SkillStore(STORE_ROOT).scoped(namespace).list_skills()
        install = {item['name']: item for item in _rows(connection, 'kbx_skill_install')}
        records = [
            {
                'meta': skill,
                'revision': skill['revision'],
                'digest': install.get(skill['name'], {}).get('digest') or skill['revision'],
                'source_kind': install.get(skill['name'], {}).get('source_kind'),
                'source_url': install.get(skill['name'], {}).get('source_url'),
            }
            for skill in skills
        ]
        records.sort(key=lambda item: item['meta']['name'])
        return counts, digests, records, scope
    finally:
        connection.close()


def _backup(source_path: Path, target_path: Path) -> None:
    source = sqlite3.connect(f'file:{source_path}?mode=ro', uri=True)
    target = sqlite3.connect(target_path)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _copy_checks(records: list[dict], scope: SkillScope, temp: Path) -> dict:
    copy_db = temp / 'production-copy.db'
    _backup(DB, copy_db)
    connection = sqlite3.connect(copy_db)
    before_counts = _counts(connection)
    before_rows = {table: _rows(connection, table) for table in ALL_TABLES}
    before_digests = _table_digest(connection)
    connection.close()

    store = SkillMetaStore(copy_db, scope)
    first_ensure = store.ensure_schema()
    second_ensure = store.ensure_schema()
    rebuilt = store.rebuild(records, actor='t1-5-verify')
    after = store.summary()
    second_rebuild = store.rebuild(records, actor='t1-5-verify')
    after_second = store.summary()

    connection = sqlite3.connect(copy_db)
    after_rows = {table: _rows(connection, table) for table in ALL_TABLES}
    after_digests = _table_digest(connection)
    connection.close()

    old_audit = before_rows['kbx_audit_log']
    new_audit = after_rows['kbx_audit_log']
    new_audit_by_id = {row['id']: row for row in new_audit}
    metadata_names = {row['name'] for row in after_rows['kbx_skill_meta']}
    install_names = {row['name'] for row in after_rows['kbx_skill_install']}
    version_names = {row['name'] for row in after_rows['kbx_skill_version']}
    alias_names = {row['name'] for row in after_rows['kbx_skill_alias']}
    licenses_before = sum(1 for row in before_rows['kbx_skill_install'] if row['license'])
    licenses_after = sum(1 for row in after_rows['kbx_skill_install'] if row['license'])

    checks = {
        'ensure_schema_created': first_ensure['created'],
        'ensure_schema_second_created': second_ensure['created'],
        'counts_before': before_counts,
        'counts_after_rebuild': after,
        'counts_after_second_rebuild': after_second,
        'rebuild': rebuilt,
        'second_rebuild': second_rebuild,
        'old_audit_rows': len(old_audit),
        'new_audit_rows': len(new_audit),
        'old_audit_rows_identical': all(
            new_audit_by_id.get(row['id']) == row for row in old_audit
        ),
        'old_audit_rows_preserved': all(row in new_audit for row in old_audit),
        'meta_rows_unchanged': after_rows['kbx_skill_meta'] == before_rows['kbx_skill_meta'],
        'writing_state_unchanged': after_rows['kbx_writing_state'] == before_rows['kbx_writing_state'],
        'meta_names_preserved': metadata_names == {item['meta']['name'] for item in records},
        'install_names_preserved': install_names == metadata_names,
        'version_names_preserved': version_names == metadata_names,
        'alias_names_preserved': alias_names == metadata_names,
        'licenses_before': licenses_before,
        'licenses_after': licenses_after,
        'table_digest_before': before_digests,
        'table_digest_after': after_digests,
        'all_seven_tables_present': all(
            table in after_rows for table in ALL_TABLES
        ),
    }
    checks['pass'] = all(
        [
            checks['ensure_schema_created'] == [],
            checks['ensure_schema_second_created'] == [],
            checks['counts_after_rebuild']['kbx_skill_meta'] == 22,
            checks['counts_after_rebuild']['kbx_skill_install'] == 22,
            checks['counts_after_rebuild']['kbx_skill_version'] == 22,
            checks['counts_after_rebuild']['kbx_skill_alias'] == 22,
            checks['counts_after_rebuild']['kbx_writing_state'] == 5,
            checks['old_audit_rows_identical'],
            checks['meta_rows_unchanged'],
            checks['writing_state_unchanged'],
            checks['meta_names_preserved'],
            checks['install_names_preserved'],
            checks['version_names_preserved'],
            checks['alias_names_preserved'],
            checks['licenses_after'] >= checks['licenses_before'],
            checks['second_rebuild']['changed'] is False,
            checks['counts_after_second_rebuild']['kbx_audit_log'] == checks['counts_after_rebuild']['kbx_audit_log'],
            checks['all_seven_tables_present'],
        ]
    )
    return checks


def _fresh_checks(temp: Path) -> dict:
    fresh_db = temp / 'fresh.db'
    store = SkillMetaStore(fresh_db, SkillScope('fresh-workspace', 'fresh-instance'))
    first = store.ensure_schema()
    second = store.ensure_schema()
    connection = sqlite3.connect(fresh_db)
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kbx_%'"
        )
    }
    connection.close()
    return {
        'created': first['created'],
        'second_created': second['created'],
        'tables': sorted(tables),
        'writing_state_absent': 'kbx_writing_state' not in tables,
        'pass': (
            sorted(tables) == sorted(SKILL_TABLES)
            and second['created'] == []
            and 'kbx_writing_state' not in tables
        ),
    }


def _conflict_checks(temp: Path) -> dict:
    db = temp / 'conflict.db'
    store = SkillMetaStore(db, SkillScope('conflict-workspace', 'conflict-instance'))
    store.ensure_schema()
    meta = {
        'name': 'demo',
        'display_name': '演示技能',
        'description': '用于验证 revision（触发词：甲）',
        'summary': '演示',
        'kind': 'writing',
        'source': 'builtin',
        'license': 'MIT',
        'version': '1.0.0',
    }
    rev1 = 'sha256:' + '1' * 64
    rev2 = 'sha256:' + '2' * 64
    rev3 = 'sha256:' + '3' * 64
    store.sync_skill(meta, revision=rev1, digest='sha256:' + 'a' * 64)
    current = store.get_meta('demo')
    store.sync_skill(
        meta,
        revision=rev2,
        digest='sha256:' + 'b' * 64,
        expected_revision=current['revision'],
        expected_digest=current['digest'],
    )
    codes = {}
    for label, kwargs in {
        'stale_revision': {'revision': rev3, 'expected_revision': rev1, 'expected_digest': rev1},
        'stale_digest': {'revision': rev3, 'expected_revision': rev2, 'expected_digest': rev1},
        'old_revision_writeback': {'revision': rev1, 'expected_revision': rev2, 'expected_digest': rev2},
    }.items():
        try:
            store.sync_skill(meta, **kwargs)
            codes[label] = 'unexpected-success'
        except SkillDataError as exc:
            codes[label] = exc.code
    versions = [row['revision'] for row in store.list_versions('demo')]
    return {
        'codes': codes,
        'current_revision': store.get_meta('demo')['revision'],
        'versions': versions,
        'version_rows': len(versions),
        'pass': codes == {
            'stale_revision': 'revision_conflict',
            'stale_digest': 'revision_conflict',
            'old_revision_writeback': 'revision_conflict',
        }
        and versions == [rev1, rev2],
    }


def main() -> int:
    production_counts, production_digests, records, scope = _read_production()
    with tempfile.TemporaryDirectory(prefix='t1-5-') as raw:
        temp = Path(raw)
        copy = _copy_checks(records, scope, temp)
        fresh = _fresh_checks(temp)
        conflict = _conflict_checks(temp)
    production_after_counts, production_after_digests, records_after, _ = _read_production()
    payload = {
        'production_db_ro': True,
        'scope': {'workspace_uuid': scope.workspace_uuid, 'instance_uuid': scope.instance_uuid},
        'source_skill_count': len(records),
        'production_counts_before': production_counts,
        'production_counts_after': production_after_counts,
        'production_table_digest_before': production_digests,
        'production_table_digest_after': production_after_digests,
        'production_rows_unchanged': production_digests == production_after_digests,
        'source_records_unchanged': len(records_after) == len(records),
        'copy': copy,
        'fresh': fresh,
        'conflict': conflict,
        'pass': (
            copy['pass']
            and fresh['pass']
            and conflict['pass']
            and production_digests == production_after_digests
            and len(records_after) == len(records)
        ),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
