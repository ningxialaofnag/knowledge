"""W-54 / S-561：历史技能来源 URL 的显式前进清洗、备份、审计与回滚。"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope
from langbot.pkg.product.skill_url_cleanup import (
    BACKUP_TABLE,
    CLEANUP_ACTION,
    ROLLBACK_ACTION,
    cleanup_skill_source_urls,
    rollback_skill_url_cleanup,
)

KB_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = KB_ROOT / 'scripts' / 'cleanup_skill_source_urls.py'

RAW_URL = 'https://user:secret@example.com/api/skill.zip?token=abc#frag'
SAFE_URL = 'https://example.com/api/skill.zip'
RAW_URL_2 = 'https://example.com/v2/skill.md?access_token=xyz'
SAFE_URL_2 = 'https://example.com/v2/skill.md'
RAW_AUDIT_DETAIL = json.dumps(
    {
        'name': 'alpha',
        'source_url': RAW_URL,
        'source_kind': 'url',
        'deleted': {'meta': 0, 'install': 0},
    },
    ensure_ascii=False,
    sort_keys=True,
)


def _seed_legacy_db(db_path: Path) -> None:
    """按修复前 W-03 未落地的形态直接写入原始 URL（绕过写入层脱敏）。"""

    store = SkillMetaStore(db_path, SkillScope('workspace-a', 'instance-a'))
    store.ensure_schema()
    connection = sqlite3.connect(db_path)
    connection.execute(
        'INSERT INTO kbx_skill_install '
        '(workspace_uuid, instance_uuid, name, display_name, source_url, source_kind) '
        "VALUES ('workspace-a', 'instance-a', 'alpha', '甲技能', ?, 'url')",
        (RAW_URL,),
    )
    connection.execute(
        'INSERT INTO kbx_skill_install '
        '(workspace_uuid, instance_uuid, name, display_name, source_url, source_kind) '
        "VALUES ('workspace-b', 'instance-b', 'beta', '乙技能', ?, 'url')",
        (SAFE_URL_2,),
    )
    connection.execute(
        'INSERT INTO kbx_skill_version '
        '(workspace_uuid, instance_uuid, name, revision, source_url) '
        "VALUES ('workspace-a', 'instance-a', 'alpha', 'rev-1', ?)",
        (RAW_URL,),
    )
    connection.execute(
        'INSERT INTO kbx_audit_log '
        '(workspace_uuid, instance_uuid, actor, action, target, detail) '
        "VALUES ('workspace-a', 'instance-a', 'tester', 'skill.install', 'alpha', ?)",
        (RAW_AUDIT_DETAIL,),
    )
    connection.execute(
        'INSERT INTO kbx_audit_log '
        '(workspace_uuid, instance_uuid, actor, action, target, detail) '
        "VALUES ('workspace-a', 'instance-a', 'tester', 'skill.install', 'clean', ?)",
        (json.dumps({'source_url': SAFE_URL, 'name': 'clean'}),),
    )
    connection.execute(
        'INSERT INTO kbx_audit_log '
        '(workspace_uuid, instance_uuid, actor, action, target, detail) '
        "VALUES ('workspace-a', 'instance-a', 'tester', 'skill.install', 'broken', 'not-json')",
    )
    connection.commit()
    connection.close()


def _manifest(**overrides) -> dict:
    manifest = {
        'schema': 'kb.skill-transform/v1',
        'transform_id': 'a' * 24,
        'created_at': '2026-12-01T00:00:00+00:00',
        'actor': 'tester',
        'source_url': RAW_URL_2,
        'name': 'alpha',
        'before_sha256': '1' * 64,
        'after_sha256': '2' * 64,
        'license': 'MIT',
        'license_declared': True,
        'license_missing': False,
        'description_generated': True,
        'changes': [{'field': 'description', 'action': 'added', 'before': '', 'after': 'x', 'generated': True}],
        'sample': {'name': 'alpha', 'description': 'x'},
        'warnings': [],
        'preserved': {
            'original': 'original.zip',
            'transformed': 'transformed.zip',
            'body_unchanged': True,
            'license_not_added': True,
        },
    }
    manifest.update(overrides)
    return manifest


def _seed_manifests(root: Path) -> tuple[Path, str]:
    legacy = _manifest()
    legacy_dir = root / legacy['transform_id']
    legacy_dir.mkdir(parents=True)
    legacy_path = legacy_dir / 'manifest.json'
    legacy_text = json.dumps(legacy, ensure_ascii=False, indent=2)
    legacy_path.write_text(legacy_text, encoding='utf-8')

    clean = _manifest(transform_id='b' * 24, source_url=SAFE_URL)
    clean_dir = root / clean['transform_id']
    clean_dir.mkdir(parents=True)
    (clean_dir / 'manifest.json').write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding='utf-8')
    return legacy_path, legacy_text


def _rows(db_path: Path, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        return list(connection.execute(sql, params).fetchall())
    finally:
        connection.close()


def test_dry_run_counts_without_changing_database_or_manifests(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    legacy_path, legacy_text = _seed_manifests(root)
    before = db_path.read_bytes()

    report = cleanup_skill_source_urls(db_path, transforms_root=root)

    assert report['dry_run'] is True
    assert report['changed'] == 0
    assert report['candidates'] == 4
    assert report['counts'] == {
        'kbx_skill_install': 1,
        'kbx_skill_version': 1,
        'kbx_audit_log': 1,
        'skill_transforms': 1,
    }
    assert report['run_id'] == ''
    assert report['audit_id'] is None
    assert db_path.read_bytes() == before
    assert legacy_path.read_text(encoding='utf-8') == legacy_text
    tables = _rows(db_path, "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (BACKUP_TABLE,))
    assert tables == []
    assert _rows(db_path, 'SELECT COUNT(*) AS n FROM kbx_audit_log')[0]['n'] == 3


def test_apply_sanitizes_all_targets_with_backup_and_audit(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    legacy_path, legacy_text = _seed_manifests(root)
    before_install = dict(_rows(db_path, "SELECT * FROM kbx_skill_install WHERE name = 'alpha'")[0])
    before_version = dict(_rows(db_path, 'SELECT * FROM kbx_skill_version')[0])
    before_audit = dict(_rows(db_path, "SELECT * FROM kbx_audit_log WHERE target = 'alpha'")[0])

    report = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False, actor='cleanup-test')

    assert report['dry_run'] is False
    assert report['changed'] == 4
    assert report['audit_id'] is not None
    assert report['run_id']
    install = dict(_rows(db_path, "SELECT * FROM kbx_skill_install WHERE name = 'alpha'")[0])
    version = dict(_rows(db_path, 'SELECT * FROM kbx_skill_version')[0])
    audit = dict(_rows(db_path, 'SELECT * FROM kbx_audit_log WHERE id = ?', (before_audit['id'],))[0])
    assert install['source_url'] == SAFE_URL
    assert version['source_url'] == SAFE_URL
    assert json.loads(audit['detail'])['source_url'] == SAFE_URL
    detail = json.loads(audit['detail'])
    assert detail['name'] == 'alpha'
    assert detail['deleted'] == {'meta': 0, 'install': 0}
    # 只改 source_url：其它列/字段保持原值。
    for key, value in before_install.items():
        if key != 'source_url':
            assert install[key] == value
    for key, value in before_version.items():
        if key != 'source_url':
            assert version[key] == value
    for key, value in before_audit.items():
        if key != 'detail':
            assert audit[key] == value
    # 本就干净的 install/audit 行不动。
    assert _rows(db_path, "SELECT source_url FROM kbx_skill_install WHERE name = 'beta'")[0]['source_url'] == SAFE_URL_2
    assert _rows(db_path, "SELECT detail FROM kbx_audit_log WHERE target = 'clean'")[0]['detail'] == json.dumps(
        {'source_url': SAFE_URL, 'name': 'clean'}
    )
    assert _rows(db_path, "SELECT detail FROM kbx_audit_log WHERE target = 'broken'")[0]['detail'] == 'not-json'

    cleaned_manifest = json.loads(legacy_path.read_text(encoding='utf-8'))
    original_manifest = json.loads(legacy_text)
    assert cleaned_manifest['source_url'] == SAFE_URL_2
    assert cleaned_manifest == {**original_manifest, 'source_url': SAFE_URL_2}
    assert legacy_path.read_text(encoding='utf-8') == json.dumps(cleaned_manifest, ensure_ascii=False, indent=2)

    backups = _rows(db_path, f'SELECT * FROM {BACKUP_TABLE} ORDER BY id')
    assert len(backups) == 4
    assert {row['run_id'] for row in backups} == {report['run_id']}
    original_by_target = {(row['target_name'], row['field']): row['original_value'] for row in backups}
    assert original_by_target[('kbx_skill_install', 'source_url')] == RAW_URL
    assert original_by_target[('kbx_skill_version', 'source_url')] == RAW_URL
    assert original_by_target[('kbx_audit_log', 'detail')] == RAW_AUDIT_DETAIL
    assert original_by_target[('a' * 24 + '/manifest.json', 'source_url')] == legacy_text

    cleanup_audits = _rows(db_path, 'SELECT * FROM kbx_audit_log WHERE action = ?', (CLEANUP_ACTION,))
    assert len(cleanup_audits) == 1
    row = cleanup_audits[0]
    assert row['id'] == report['audit_id']
    assert row['workspace_uuid'] == ''
    assert row['instance_uuid'] == ''
    assert row['actor'] == 'cleanup-test'
    assert row['result'] == 'ok'
    assert row['run_id'] == report['run_id']
    cleanup_detail = json.loads(row['detail'])
    assert cleanup_detail['rule'] == 'sanitize_source_url'
    assert cleanup_detail['total_rows'] == 4
    assert cleanup_detail['counts'] == report['counts']
    assert cleanup_detail['backup_table'] == BACKUP_TABLE
    assert cleanup_detail['run_id'] == report['run_id']
    assert cleanup_detail['executed_at']
    assert RAW_URL not in row['detail']


def test_apply_is_idempotent_and_rerun_changes_nothing(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    legacy_path, _ = _seed_manifests(root)
    first = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False)
    assert first['changed'] == 4
    manifest_after_first = legacy_path.read_text(encoding='utf-8')
    audit_count = _rows(db_path, 'SELECT COUNT(*) AS n FROM kbx_audit_log')[0]['n']
    backup_count = _rows(db_path, f'SELECT COUNT(*) AS n FROM {BACKUP_TABLE}')[0]['n']

    second = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False)

    assert second['changed'] == 0
    assert second['candidates'] == 0
    assert second['run_id'] == ''
    assert second['counts'] == {
        'kbx_skill_install': 0,
        'kbx_skill_version': 0,
        'kbx_audit_log': 0,
        'skill_transforms': 0,
    }
    assert _rows(db_path, 'SELECT COUNT(*) AS n FROM kbx_audit_log')[0]['n'] == audit_count
    assert _rows(db_path, f'SELECT COUNT(*) AS n FROM {BACKUP_TABLE}')[0]['n'] == backup_count
    assert legacy_path.read_text(encoding='utf-8') == manifest_after_first


def test_rollback_restores_original_values_manifest_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    legacy_path, legacy_text = _seed_manifests(root)
    first = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False)
    assert first['changed'] == 4

    report = rollback_skill_url_cleanup(db_path, first['run_id'], transforms_root=root, actor='rollback-test')

    assert report['restored'] == 4
    assert report['already_original'] == 0
    assert report['conflicts'] == 0
    assert report['conflict_details'] == []
    assert _rows(db_path, "SELECT source_url FROM kbx_skill_install WHERE name = 'alpha'")[0]['source_url'] == RAW_URL
    assert _rows(db_path, 'SELECT source_url FROM kbx_skill_version')[0]['source_url'] == RAW_URL
    audit = _rows(db_path, "SELECT detail FROM kbx_audit_log WHERE target = 'alpha' AND action = 'skill.install'")[0]
    assert audit['detail'] == RAW_AUDIT_DETAIL
    assert legacy_path.read_text(encoding='utf-8') == legacy_text
    rollback_audits = _rows(db_path, 'SELECT * FROM kbx_audit_log WHERE action = ?', (ROLLBACK_ACTION,))
    assert len(rollback_audits) == 1
    rollback_detail = json.loads(rollback_audits[0]['detail'])
    assert rollback_detail['run_id'] == first['run_id']
    assert rollback_detail['restored'] == 4
    assert rollback_audits[0]['run_id'] == first['run_id']

    second = rollback_skill_url_cleanup(db_path, first['run_id'], transforms_root=root)
    assert second['restored'] == 0
    assert second['conflicts'] == 0
    assert second['already_original'] == 4
    assert len(_rows(db_path, 'SELECT * FROM kbx_audit_log WHERE action = ?', (ROLLBACK_ACTION,))) == 1

    # 回滚后可再次显式清洗。
    again = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False)
    assert again['changed'] == 4
    assert _rows(db_path, "SELECT source_url FROM kbx_skill_install WHERE name = 'alpha'")[0]['source_url'] == SAFE_URL


def test_rollback_refuses_to_overwrite_rows_changed_after_cleanup(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    _seed_manifests(root)
    first = cleanup_skill_source_urls(db_path, transforms_root=root, dry_run=False)
    connection = sqlite3.connect(db_path)
    connection.execute(
        "UPDATE kbx_skill_install SET source_url = 'https://other.example/new.zip' WHERE name = 'alpha'"
    )
    connection.commit()
    connection.close()

    report = rollback_skill_url_cleanup(db_path, first['run_id'], transforms_root=root)

    assert report['restored'] == 3
    assert report['conflicts'] == 1
    assert len(report['conflict_details']) == 1
    assert report['conflict_details'][0]['target_name'] == 'kbx_skill_install'
    assert report['conflict_details'][0]['reason'] == 'changed_since_cleanup'
    assert (
        _rows(db_path, "SELECT source_url FROM kbx_skill_install WHERE name = 'alpha'")[0]['source_url']
        == 'https://other.example/new.zip'
    )
    assert _rows(db_path, 'SELECT source_url FROM kbx_skill_version')[0]['source_url'] == RAW_URL


def test_old_database_with_missing_columns_or_tables_is_skipped(tmp_path: Path) -> None:
    # 缺 kbx_audit_log：拒绝在不能留审计时改写历史数据。
    db_path = tmp_path / 'old.db'
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE kbx_skill_install (
            workspace_uuid TEXT NOT NULL,
            instance_uuid TEXT NOT NULL,
            name TEXT NOT NULL,
            PRIMARY KEY (workspace_uuid, instance_uuid, name)
        );
        CREATE TABLE kbx_skill_version (
            workspace_uuid TEXT NOT NULL,
            instance_uuid TEXT NOT NULL,
            name TEXT NOT NULL,
            revision TEXT NOT NULL,
            source_url TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO kbx_skill_version (workspace_uuid, instance_uuid, name, revision, source_url)
        VALUES ('w', 'i', 'gamma', 'rev-1', 'https://example.com/g.zip?token=old');
        """
    )
    connection.commit()
    connection.close()

    blocked = cleanup_skill_source_urls(db_path, transforms_root=tmp_path / 'none', dry_run=False)

    assert blocked['blocked'] == 'kbx_audit_log_missing'
    assert blocked['changed'] == 0
    assert blocked['counts']['kbx_skill_version'] == 1
    assert blocked['counts']['kbx_skill_install'] == 0
    assert blocked['skipped']['kbx_skill_install'] == 'missing_column'
    assert blocked['skipped']['kbx_audit_log'] == 'missing_table'
    assert _rows(db_path, 'SELECT source_url FROM kbx_skill_version')[0]['source_url'] == (
        'https://example.com/g.zip?token=old'
    )

    # 老库只剩空表也能干跑/执行：0 候选，不报错。
    empty_path = tmp_path / 'empty.db'
    sqlite3.connect(empty_path).close()
    empty = cleanup_skill_source_urls(empty_path, transforms_root=tmp_path / 'none', dry_run=False)
    assert empty['candidates'] == 0
    assert empty['changed'] == 0
    assert empty['counts'] == {
        'kbx_skill_install': 0,
        'kbx_skill_version': 0,
        'kbx_audit_log': 0,
        'skill_transforms': 0,
    }
    assert empty['blocked'] == ''


def test_old_database_without_source_url_column_still_cleans_other_tables(tmp_path: Path) -> None:
    db_path = tmp_path / 'old2.db'
    connection = sqlite3.connect(db_path)
    connection.executescript(
        """
        CREATE TABLE kbx_skill_install (
            workspace_uuid TEXT NOT NULL,
            instance_uuid TEXT NOT NULL,
            name TEXT NOT NULL,
            PRIMARY KEY (workspace_uuid, instance_uuid, name)
        );
        CREATE TABLE kbx_skill_version (
            workspace_uuid TEXT NOT NULL,
            instance_uuid TEXT NOT NULL,
            name TEXT NOT NULL,
            revision TEXT NOT NULL,
            source_url TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE kbx_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            workspace_uuid VARCHAR(36) NOT NULL DEFAULT '',
            instance_uuid VARCHAR(255) NOT NULL DEFAULT '',
            actor TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            target TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            result TEXT NOT NULL DEFAULT '',
            run_id TEXT NOT NULL DEFAULT ''
        );
        INSERT INTO kbx_skill_version (workspace_uuid, instance_uuid, name, revision, source_url)
        VALUES ('w', 'i', 'gamma', 'rev-1', 'https://example.com/g.zip?token=old');
        INSERT INTO kbx_audit_log (workspace_uuid, instance_uuid, actor, action, target, detail)
        VALUES (
            'w', 'i', 'tester', 'skill.install', 'gamma',
            '{"source_url": "https://example.com/g.zip?token=old", "name": "gamma"}'
        );
        """
    )
    connection.commit()
    connection.close()

    report = cleanup_skill_source_urls(db_path, transforms_root=tmp_path / 'none', dry_run=False)

    assert report['blocked'] == ''
    assert report['changed'] == 2
    assert report['skipped']['kbx_skill_install'] == 'missing_column'
    assert report['counts']['kbx_skill_version'] == 1
    assert report['counts']['kbx_audit_log'] == 1
    assert _rows(db_path, 'SELECT source_url FROM kbx_skill_version')[0]['source_url'] == 'https://example.com/g.zip'
    audit = _rows(db_path, "SELECT detail FROM kbx_audit_log WHERE action = 'skill.install'")[0]
    assert json.loads(audit['detail']) == {'source_url': 'https://example.com/g.zip', 'name': 'gamma'}


def test_cli_defaults_to_dry_run_and_applies_only_with_flag(tmp_path: Path) -> None:
    db_path = tmp_path / 'langbot.db'
    _seed_legacy_db(db_path)
    root = tmp_path / 'skill_transforms'
    _seed_manifests(root)
    before = db_path.read_bytes()
    env = dict(os.environ)
    env['PYTHONPATH'] = str(KB_ROOT / 'src')

    dry = subprocess.run(
        [sys.executable, str(SCRIPT), '--db', str(db_path), '--transforms-root', str(root), '--json'],
        capture_output=True,
        text=True,
        cwd=str(KB_ROOT),
        env=env,
        check=False,
    )
    assert dry.returncode == 0, dry.stderr
    dry_report = json.loads(dry.stdout)
    assert dry_report['dry_run'] is True
    assert dry_report['changed'] == 0
    assert dry_report['candidates'] == 4
    assert db_path.read_bytes() == before

    applied = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            '--db',
            str(db_path),
            '--transforms-root',
            str(root),
            '--apply',
            '--json',
        ],
        capture_output=True,
        text=True,
        cwd=str(KB_ROOT),
        env=env,
        check=False,
    )
    assert applied.returncode == 0, applied.stderr
    applied_report = json.loads(applied.stdout)
    assert applied_report['dry_run'] is False
    assert applied_report['changed'] == 4
    assert _rows(db_path, "SELECT source_url FROM kbx_skill_install WHERE name = 'alpha'")[0]['source_url'] == SAFE_URL
