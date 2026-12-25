from __future__ import annotations

import json
import sqlite3

from langbot.pkg.product.skill_meta import SkillMetaStore, SkillScope


def test_audit_log_is_scoped_and_legacy_detail_scope_is_backfilled(tmp_path):
    db = tmp_path / 'legacy.db'
    connection = sqlite3.connect(db)
    connection.execute(
        """
        CREATE TABLE kbx_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            actor TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            target TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            result TEXT NOT NULL DEFAULT '',
            run_id TEXT NOT NULL DEFAULT ''
        )
        """
    )
    connection.execute(
        'INSERT INTO kbx_audit_log (actor, action, target, detail, result) VALUES (?, ?, ?, ?, ?)',
        ('legacy', 'skill_sync', 'alpha', json.dumps({
            'workspace_uuid': 'ws-A', 'instance_uuid': 'inst-1', 'mark': 'old',
        }), 'ok'),
    )
    connection.commit()
    connection.close()

    store_a = SkillMetaStore(db, SkillScope('ws-A', 'inst-1'))
    store_a.ensure_schema()
    legacy = store_a.list_audit()
    assert len(legacy) == 1
    assert legacy[0]['action'] == 'skill_sync'
    assert legacy[0]['workspace_uuid'] == 'ws-A'
    assert json.loads(legacy[0]['detail'])['mark'] == 'old'

    store_b = SkillMetaStore(db, SkillScope('ws-B', 'inst-1'))
    assert store_b.list_audit() == []
    store_a.record_audit(actor='a', action='skill_toggle', target='alpha', detail={'mark': 'A'})
    store_b.record_audit(actor='b', action='skill_toggle', target='alpha', detail={'mark': 'B'})

    rows_a = store_a.list_audit(target='alpha')
    rows_b = store_b.list_audit(target='alpha')
    assert [json.loads(row['detail'])['mark'] for row in rows_a] == ['old', 'A']
    assert [json.loads(row['detail'])['mark'] for row in rows_b] == ['B']
    assert all(row['workspace_uuid'] == 'ws-A' for row in rows_a)
    assert all(row['workspace_uuid'] == 'ws-B' for row in rows_b)
    assert all(row['instance_uuid'] == 'inst-1' for row in [*rows_a, *rows_b])
