"""T1-5：技能扩展数据层的作用域、revision/digest、历史与审计。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from langbot.pkg.product.skill_meta import (
    SKILL_TABLES,
    SkillDataError,
    SkillMetaStore,
    SkillScope,
)

SCOPE = SkillScope('workspace-a', 'instance-a')
REV1 = 'sha256:' + '1' * 64
REV2 = 'sha256:' + '2' * 64
REV3 = 'sha256:' + '3' * 64
DIGEST1 = 'sha256:' + 'a' * 64
DIGEST2 = 'sha256:' + 'b' * 64


def _store(tmp_path: Path) -> SkillMetaStore:
    store = SkillMetaStore(tmp_path / 'skills.db', SCOPE)
    store.ensure_schema()
    return store


def _meta(name: str = 'alpha', display: str = '甲技能') -> dict:
    return {
        'name': name,
        'display_name': display,
        'description': '用于验证数据层读写（触发词：甲、乙）',
        'summary': '数据层读写验证',
        'kind': 'writing',
        'task': 'write,review',
        'domain': '测试,数据',
        'triggers': ['甲', '乙'],
        'doctype': 'test',
        'source': 'builtin',
        'license': 'MIT',
        'version': '1.0.0',
        'deliverable': 'docx',
    }


def _table_counts(store: SkillMetaStore) -> dict[str, int]:
    return store.summary()


def test_ensure_schema_is_idempotent_and_leaves_legacy_table_alone(tmp_path: Path) -> None:
    store = SkillMetaStore(tmp_path / 'skills.db', SCOPE)
    connection = sqlite3.connect(store.db_path)
    connection.execute(
        """
        CREATE TABLE kbx_writing_state (
            conversation_id TEXT PRIMARY KEY,
            workspace_uuid TEXT NOT NULL,
            revision INTEGER NOT NULL,
            prep_json TEXT NOT NULL,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        INSERT INTO kbx_writing_state (conversation_id, workspace_uuid, revision, prep_json)
        VALUES ('legacy-1', 'workspace-a', 7, '{"keep": true}')
        """
    )
    connection.commit()
    connection.close()

    first = store.ensure_schema()
    assert set(SKILL_TABLES) <= set(first['tables'])
    assert 'kbx_writing_state' in first['tables']
    second = store.ensure_schema()
    assert second['created'] == []

    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)
    with sqlite3.connect(store.db_path) as connection:
        row = connection.execute(
            'SELECT conversation_id, revision, prep_json FROM kbx_writing_state'
        ).fetchone()
    assert row == ('legacy-1', 7, '{"keep": true}')

    connection = sqlite3.connect(store.db_path)
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kbx_%'"
        )
    }
    connection.close()
    assert tables == {*SKILL_TABLES, 'kbx_writing_state'}


def test_fresh_database_creates_only_the_six_skill_tables(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with sqlite3.connect(store.db_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kbx_%'"
            )
        }
    assert tables == set(SKILL_TABLES)
    assert 'kbx_writing_state' not in tables
    assert store.summary() == {table: 0 for table in SKILL_TABLES}


def test_sync_skill_writes_six_table_state_and_is_idempotent(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = store.sync_skill(_meta(), revision=REV1, digest=DIGEST1, actor='tester')
    assert result['created'] is True
    assert result['changed'] is True
    assert set(result['changed_parts']) == {'meta', 'install', 'version', 'alias'}
    assert result['audit_id'] is not None

    meta = store.get_meta('alpha')
    assert meta is not None
    assert meta['revision'] == REV1
    assert meta['digest'] == REV1
    assert meta['display_name'] == '甲技能'
    assert json.loads(meta['triggers_json']) == ['甲', '乙']
    assert json.loads(meta['meta_json'])['license'] == 'MIT'

    install = store.get_install('alpha')
    assert install is not None
    assert install['revision'] == REV1
    assert install['digest'] == DIGEST1
    assert install['license'] == 'MIT'
    assert install['license_declared'] == 1
    assert install['source_kind'] == 'builtin'
    assert install['enabled'] == 1

    versions = store.list_versions('alpha')
    assert len(versions) == 1
    assert versions[0]['revision'] == REV1
    assert versions[0]['digest'] == DIGEST1
    assert versions[0]['package_sha256'] == ('a' * 64)

    assert store.list_aliases('alpha')[0]['alias'] == '甲技能'
    audit = store.list_audit(target='alpha')
    assert len(audit) == 1
    assert audit[0]['action'] == 'skill_sync'
    assert audit[0]['actor'] == 'tester'
    detail = json.loads(audit[0]['detail'])
    assert detail['workspace_uuid'] == 'workspace-a'
    assert detail['instance_uuid'] == 'instance-a'

    again = store.sync_skill(
        _meta(),
        revision=REV1,
        digest=DIGEST1,
        expected_revision=REV1,
        expected_digest=REV1,
        actor='tester',
    )
    assert again['changed'] is False
    assert again['audit_id'] is None
    assert _table_counts(store) == {
        'kbx_skill_meta': 1,
        'kbx_skill_install': 1,
        'kbx_skill_version': 1,
        'kbx_skill_alias': 1,
        'kbx_skill_settings': 0,
        'kbx_audit_log': 1,
    }


def test_revision_and_digest_conflicts_reject_stale_writes(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)

    with pytest.raises(SkillDataError) as error:
        store.sync_skill(
            _meta(),
            revision=REV2,
            digest=DIGEST2,
            expected_revision='sha256:' + '0' * 64,
            expected_digest=REV1,
        )
    assert error.value.code == 'revision_conflict'

    with pytest.raises(SkillDataError) as error:
        store.sync_skill(
            _meta(),
            revision=REV2,
            digest=DIGEST2,
            expected_revision=REV1,
            expected_digest='sha256:' + 'f' * 64,
        )
    assert error.value.code == 'revision_conflict'

    with pytest.raises(SkillDataError) as error:
        store.sync_skill(_meta(), revision=REV2, digest=DIGEST2)
    assert error.value.code == 'revision_conflict'

    assert store.get_meta('alpha')['revision'] == REV1
    assert len(store.list_versions('alpha')) == 1

    upgraded = store.sync_skill(
        _meta(),
        revision=REV2,
        digest=DIGEST2,
        expected_revision=REV1,
        expected_digest=REV1,
        origin='upgrade',
    )
    assert upgraded['changed'] is True
    assert store.get_meta('alpha')['revision'] == REV2
    assert store.get_install('alpha')['revision'] == REV2
    assert store.get_install('alpha')['digest'] == DIGEST2
    assert [row['revision'] for row in store.list_versions('alpha')] == [REV1, REV2]

    with pytest.raises(SkillDataError) as error:
        store.sync_skill(
            _meta(),
            revision=REV1,
            digest=DIGEST1,
            expected_revision=REV2,
            expected_digest=REV2,
        )
    assert error.value.code == 'revision_conflict'
    assert store.get_meta('alpha')['revision'] == REV2
    assert len(store.list_versions('alpha')) == 2


def test_two_readers_with_same_revision_cannot_overwrite_each_other(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)
    reader_a = SkillMetaStore(store.db_path, SCOPE)
    reader_b = SkillMetaStore(store.db_path, SCOPE)
    seen_a = reader_a.get_meta('alpha')
    seen_b = reader_b.get_meta('alpha')
    assert seen_a['revision'] == seen_b['revision'] == REV1

    reader_a.sync_skill(
        _meta(),
        revision=REV2,
        digest=DIGEST2,
        expected_revision=seen_a['revision'],
        expected_digest=seen_a['digest'],
    )
    with pytest.raises(SkillDataError) as error:
        reader_b.sync_skill(
            _meta(),
            revision=REV3,
            digest='sha256:' + 'c' * 64,
            expected_revision=seen_b['revision'],
            expected_digest=seen_b['digest'],
        )
    assert error.value.code == 'revision_conflict'
    assert store.get_meta('alpha')['revision'] == REV2
    assert len(store.list_versions('alpha')) == 2


def test_new_skill_must_not_carry_an_expected_revision(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(SkillDataError) as error:
        store.sync_skill(_meta(), revision=REV1, expected_revision=REV2)
    assert error.value.code == 'revision_conflict'
    assert store.get_meta('alpha') is None


def test_reads_and_writes_are_isolated_by_workspace_and_instance(tmp_path: Path) -> None:
    store = _store(tmp_path)
    other_scope = SkillMetaStore(tmp_path / 'skills.db', SkillScope('workspace-b', 'instance-b'))
    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)

    assert other_scope.get_meta('alpha') is None
    assert other_scope.list_meta() == []
    other_scope.sync_skill(_meta(display='乙作用域技能'), revision=REV2, digest=DIGEST2)

    assert store.get_meta('alpha')['revision'] == REV1
    assert store.get_meta('alpha')['display_name'] == '甲技能'
    assert other_scope.get_meta('alpha')['revision'] == REV2
    assert other_scope.get_meta('alpha')['display_name'] == '乙作用域技能'
    assert store.list_versions('alpha')[0]['revision'] == REV1
    assert other_scope.list_versions('alpha')[0]['revision'] == REV2
    assert [row['alias'] for row in store.list_aliases()] == ['甲技能']
    assert [row['alias'] for row in other_scope.list_aliases()] == ['乙作用域技能']


def test_enable_toggle_keeps_revision_history_and_audits(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)
    before_audit = store.list_audit(target='alpha')

    disabled = store.set_enabled('alpha', False, expected_revision=REV1, expected_digest=REV1)
    assert disabled['changed'] is True
    assert disabled['revision'] == REV1
    assert store.get_install('alpha')['enabled'] == 0
    assert store.get_meta('alpha')['revision'] == REV1
    assert len(store.list_versions('alpha')) == 1
    toggle_audit = store.list_audit(target='alpha', action='skill_toggle')
    assert len(toggle_audit) == 1
    assert json.loads(toggle_audit[0]['detail'])['new'] is False

    same = store.set_enabled('alpha', False, expected_revision=REV1)
    assert same['changed'] is False
    assert len(store.list_audit(target='alpha')) == len(before_audit) + 1

    with pytest.raises(SkillDataError) as error:
        store.set_enabled('alpha', True, expected_revision=REV2)
    assert error.value.code == 'revision_conflict'
    assert store.get_install('alpha')['enabled'] == 0


def test_alias_write_is_scoped_and_refuses_to_steal(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta(), revision=REV1, digest=DIGEST1)
    store.sync_skill(_meta('beta', '乙技能'), revision=REV1, digest=DIGEST1)

    added = store.set_alias('旧名甲', 'alpha', kind='alias')
    assert added['changed'] is True
    assert added['audit_id'] is not None
    alias_row = store.list_aliases('alpha')[0]
    assert (alias_row['alias'], alias_row['name']) == ('旧名甲', 'alpha')

    with pytest.raises(SkillDataError) as error:
        store.set_alias('旧名甲', 'beta')
    assert error.value.code == 'alias_conflict'
    assert [row['name'] for row in store.list_aliases() if row['alias'] == '旧名甲'] == ['alpha']

    other_scope = SkillMetaStore(store.db_path, SkillScope('workspace-b', 'instance-b'))
    assert other_scope.list_aliases() == []
    with pytest.raises(SkillDataError) as error:
        store.set_alias('无目标', 'missing')
    assert error.value.code == 'skill_not_found'


def test_settings_write_defaults_and_preserves_unspecified_fields(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.get_settings() is None
    first = store.write_settings()
    assert first['changed'] is True
    assert first['auto_install'] is True
    assert first['ask_name'] is True

    disabled = store.write_settings(auto_install=False)
    assert disabled['changed'] is True
    assert disabled['auto_install'] is False
    assert disabled['ask_name'] is True
    current = store.get_settings()
    assert current['auto_install'] == 0
    assert current['ask_name'] == 1

    again = store.write_settings(auto_install=False)
    assert again['changed'] is False
    assert again['audit_id'] is None
    settings_audit = store.list_audit(action='skill_settings')
    assert len(settings_audit) == 2


def test_rebuild_upserts_records_but_never_deletes_untouched_rows(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta('alpha'), revision=REV1, digest=DIGEST1)
    store.sync_skill(_meta('gamma', '丙技能'), revision=REV1, digest=DIGEST1)
    gamma_audit = store.list_audit(target='gamma')

    result = store.rebuild(
        [
            {'meta': _meta('alpha'), 'revision': REV1, 'digest': DIGEST1},
            {'meta': _meta('beta', '乙技能'), 'revision': REV1, 'digest': DIGEST1},
        ]
    )
    assert result['created'] == ['beta']
    assert result['unchanged'] == ['alpha']
    assert result['untouched'] == ['gamma']
    assert result['total'] == 2
    assert {row['name'] for row in store.list_meta()} == {'alpha', 'beta', 'gamma'}
    assert {row['name'] for row in store.list_install()} == {'alpha', 'beta', 'gamma'}
    assert store.list_audit(target='gamma') == gamma_audit
    beta_audit = store.list_audit(target='beta')
    assert len(beta_audit) == 1
    assert beta_audit[0]['action'] == 'skill_rebuild'

    before_audit = len(store.list_audit())
    second = store.rebuild(
        [
            {'meta': _meta('alpha'), 'revision': REV1, 'digest': DIGEST1},
            {'meta': _meta('beta', '乙技能'), 'revision': REV1, 'digest': DIGEST1},
        ]
    )
    assert second['changed'] is False
    assert second['created'] == []
    assert second['unchanged'] == ['alpha', 'beta']
    assert len(store.list_audit()) == before_audit


def test_rebuild_fills_missing_license_and_writes_audit(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(
        _meta(),
        revision=REV1,
        digest=DIGEST1,
        license_name='',
        license_declared=False,
    )
    assert store.get_install('alpha')['license'] == ''
    record = {
        'meta': _meta(),
        'revision': REV1,
        'digest': DIGEST1,
        'license': 'MIT',
        'license_declared': True,
    }
    result = store.rebuild([record])
    assert result['updated'] == ['alpha']
    install = store.get_install('alpha')
    assert install['license'] == 'MIT'
    assert install['license_declared'] == 1
    assert store.get_meta('alpha')['revision'] == REV1
    assert len(store.list_versions('alpha')) == 1
    assert store.list_audit(target='alpha')[-1]['action'] == 'skill_rebuild'


def test_forget_installed_clears_current_index_but_keeps_version_history(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.sync_skill(_meta('alpha'), revision=REV1, digest=DIGEST1)
    assert store.get_meta('alpha') is not None
    assert store.get_install('alpha') is not None
    assert store.list_aliases('alpha')
    assert store.list_versions('alpha')

    removed = store.forget_installed(
        'alpha',
        actor='tester',
        action='skill.uninstall.cleanup',
        reason='test-uninstall',
    )

    assert removed['removed'] is True
    assert removed['deleted'] == {'meta': 1, 'install': 1, 'alias': 1}
    assert removed['history_retained'] == 1
    assert removed['audit_id'] is not None
    assert store.get_meta('alpha') is None
    assert store.get_install('alpha') is None
    assert store.list_aliases('alpha') == []
    assert len(store.list_versions('alpha')) == 1
    audit = store.list_audit(target='alpha', action='skill.uninstall.cleanup')
    assert len(audit) == 1
    detail = json.loads(audit[0]['detail'])
    assert detail['reason'] == 'test-uninstall'
    assert detail['versions_deleted'] == 0
    assert detail['history_retained'] == 1

    again = store.forget_installed('alpha')
    assert again['removed'] is False
    assert again['audit_id'] is None
    assert len(store.list_audit(target='alpha', action='skill.uninstall.cleanup')) == 1

    # 已卸载后再次安装同一 revision 必须按新装处理，不能被历史版本误判为旧 revision 写回。
    reinstalled = store.sync_skill(_meta('alpha'), revision=REV1, digest=DIGEST1)
    assert reinstalled['created'] is True
    assert store.get_meta('alpha')['revision'] == REV1
    assert len(store.list_versions('alpha')) == 1
