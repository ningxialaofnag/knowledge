"""S-561（W-54）：修复前已落库技能来源 URL 的显式前进清洗。

W-03 只阻止新写入与新响应泄漏；本模块面向「修复前已经写在磁盘上」的旧数据，
提供默认干跑（dry-run）、显式执行（``--apply``）的维护入口：

* 只规范化 ``source_url`` 类字段：``kbx_skill_install.source_url``、
  ``kbx_skill_version.source_url``、``kbx_audit_log.detail`` 的 JSON 顶层
  ``source_url``，以及 ``skill_transforms/<id>/manifest.json`` 的顶层
  ``source_url``；规则与 :func:`sanitize_source_url` 完全一致；
* 改写前把原始值写入同库备份表 ``kbx_skill_url_cleanup_backup``，改写后追加一条
  系统级审计（``action=skill.source_url.cleanup``，含时间、规则、行数、备份位置、
  run_id）；不静默改写审计证据，原始值可按 run_id 回滚；
* 幂等：已规范化的值不再改写，重跑命中 0 行；旧库缺表/缺列跳过，缺审计表时
  拒绝改写任何数据；
* 本模块不随启动自动执行，只由维护者显式调用；不动其它字段、其它表、服务或版本。
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .skill_meta import sanitize_source_url

CLEANUP_TABLES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ('kbx_skill_install', ('workspace_uuid', 'instance_uuid', 'name'), 'source_url'),
    ('kbx_skill_version', ('workspace_uuid', 'instance_uuid', 'name', 'revision'), 'source_url'),
)
AUDIT_TABLE = 'kbx_audit_log'
AUDIT_FIELD = 'detail'
TRANSFORMS_TARGET = 'skill_transforms'
BACKUP_TABLE = 'kbx_skill_url_cleanup_backup'
CLEANUP_ACTION = 'skill.source_url.cleanup'
ROLLBACK_ACTION = 'skill.source_url.cleanup.rollback'
RULE = 'sanitize_source_url'
_BACKUP_INDEX = 'ix_kbx_skill_url_cleanup_backup_run'

_BACKUP_DDL = f"""
CREATE TABLE IF NOT EXISTS {BACKUP_TABLE} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    target_kind TEXT NOT NULL,
    target_name TEXT NOT NULL,
    row_key TEXT NOT NULL DEFAULT '',
    field TEXT NOT NULL,
    original_value TEXT NOT NULL,
    cleaned_value TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


def _connect(db_path: Path, *, read_only: bool) -> sqlite3.Connection:
    if read_only:
        connection = sqlite3.connect(f'{db_path.resolve().as_uri()}?mode=ro', uri=True, timeout=10.0)
    else:
        connection = sqlite3.connect(str(db_path), timeout=10.0)
    connection.row_factory = sqlite3.Row
    return connection


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {str(row['name']) for row in connection.execute(f'PRAGMA table_info({table})')}


def _new_counts() -> dict[str, int]:
    return {table: 0 for table, _, _ in CLEANUP_TABLES} | {AUDIT_TABLE: 0, TRANSFORMS_TARGET: 0}


def _new_report(dry_run: bool, transform_root: Path) -> dict[str, Any]:
    return {
        'dry_run': dry_run,
        'run_id': '',
        'changed': 0,
        'candidates': 0,
        'counts': _new_counts(),
        'scanned': {},
        'skipped': {},
        'unreadable': 0,
        'blocked': '',
        'conflicts': 0,
        'conflict_details': [],
        'backup_table': BACKUP_TABLE,
        'transform_root': str(transform_root),
        'audit_id': None,
    }


def _audit_blocked(report: dict[str, Any]) -> str:
    reason = report['skipped'].get(AUDIT_TABLE)
    if not reason:
        return ''
    return 'kbx_audit_log_missing' if reason == 'missing_table' else 'kbx_audit_log_incomplete'


def _plan_database(connection: sqlite3.Connection, report: dict[str, Any]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    for table, keys, field in CLEANUP_TABLES:
        if not _table_exists(connection, table):
            report['skipped'][table] = 'missing_table'
            continue
        columns = _columns(connection, table)
        if field not in columns or any(key not in columns for key in keys):
            report['skipped'][table] = 'missing_column'
            continue
        selected = ', '.join([*keys, field])
        rows = connection.execute(f'SELECT {selected} FROM {table}').fetchall()
        report['scanned'][table] = len(rows)
        for row in rows:
            value = row[field]
            if not isinstance(value, str):
                continue
            cleaned = sanitize_source_url(value)
            if cleaned == value:
                continue
            plans.append(
                {
                    'target_kind': 'table',
                    'target_name': table,
                    'row_key': {key: row[key] for key in keys},
                    'field': field,
                    'original_value': value,
                    'cleaned_value': cleaned,
                }
            )
            report['counts'][table] += 1
    if not _table_exists(connection, AUDIT_TABLE):
        report['skipped'][AUDIT_TABLE] = 'missing_table'
        return plans
    columns = _columns(connection, AUDIT_TABLE)
    if 'id' not in columns or AUDIT_FIELD not in columns:
        report['skipped'][AUDIT_TABLE] = 'missing_column'
        return plans
    rows = connection.execute(f'SELECT id, {AUDIT_FIELD} FROM {AUDIT_TABLE}').fetchall()
    report['scanned'][AUDIT_TABLE] = len(rows)
    for row in rows:
        raw = row[AUDIT_FIELD]
        if not isinstance(raw, str):
            continue
        try:
            detail = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(detail, dict):
            continue
        value = detail.get('source_url')
        if not isinstance(value, str):
            continue
        cleaned = sanitize_source_url(value)
        if cleaned == value:
            continue
        updated = dict(detail)
        updated['source_url'] = cleaned
        plans.append(
            {
                'target_kind': 'table',
                'target_name': AUDIT_TABLE,
                'row_key': {'id': row['id']},
                'field': AUDIT_FIELD,
                'original_value': raw,
                'cleaned_value': json.dumps(updated, ensure_ascii=False, sort_keys=True),
            }
        )
        report['counts'][AUDIT_TABLE] += 1
    return plans


def _plan_manifests(root: Path, report: dict[str, Any]) -> list[dict[str, Any]]:
    plans: list[dict[str, Any]] = []
    if not root.is_dir():
        report['skipped'][TRANSFORMS_TARGET] = 'missing_dir'
        return plans
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        manifest_path = directory / 'manifest.json'
        if not manifest_path.is_file():
            continue
        try:
            raw = manifest_path.read_text(encoding='utf-8')
            manifest = json.loads(raw)
        except (OSError, UnicodeDecodeError, ValueError):
            report['unreadable'] += 1
            continue
        if not isinstance(manifest, dict):
            report['unreadable'] += 1
            continue
        report['scanned'][TRANSFORMS_TARGET] = report['scanned'].get(TRANSFORMS_TARGET, 0) + 1
        value = manifest.get('source_url')
        if not isinstance(value, str):
            continue
        cleaned = sanitize_source_url(value)
        if cleaned == value:
            continue
        updated = dict(manifest)
        updated['source_url'] = cleaned
        plans.append(
            {
                'target_kind': 'manifest',
                'target_name': f'{directory.name}/manifest.json',
                'path': str(manifest_path),
                'row_key': {},
                'field': 'source_url',
                'original_value': raw,
                'cleaned_value': json.dumps(updated, ensure_ascii=False, indent=2),
            }
        )
        report['counts'][TRANSFORMS_TARGET] += 1
    return plans


def _write_text_atomic(path: Path, text: str) -> None:
    descriptor, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _new_run_id() -> str:
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]


def _record_backup(connection: sqlite3.Connection, run_id: str, item: dict[str, Any]) -> None:
    connection.execute(
        f'INSERT INTO {BACKUP_TABLE} '
        '(run_id, target_kind, target_name, row_key, field, original_value, cleaned_value) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (
            run_id,
            item['target_kind'],
            item['target_name'],
            json.dumps(item['row_key'], ensure_ascii=False, sort_keys=True) if item['row_key'] else '',
            item['field'],
            item['original_value'],
            item['cleaned_value'],
        ),
    )


def _apply_table_item(connection: sqlite3.Connection, item: dict[str, Any]) -> None:
    keys = item['row_key']
    where = ' AND '.join(f'{key} = ?' for key in keys)
    cursor = connection.execute(
        f'UPDATE {item["target_name"]} SET {item["field"]} = ? WHERE {where}',
        (item['cleaned_value'], *keys.values()),
    )
    if cursor.rowcount != 1:
        raise RuntimeError(
            f'清洗 {item["target_name"]} 时命中了 {cursor.rowcount} 行（期望 1 行），已回退本次事务'
        )


def cleanup_skill_source_urls(
    db_path: str | Path,
    *,
    transforms_root: str | Path | None = None,
    dry_run: bool = True,
    actor: str = 'local-service',
    run_id: str | None = None,
) -> dict[str, Any]:
    """清洗已落库的历史 ``source_url``；默认干跑，``dry_run=False`` 才写库/写文件。

    :param db_path: 技能扩展 SQLite 库路径（如 ``.../data/product/langbot.db``）
    :param transforms_root: 改造 manifest 根目录，缺省为库同级的 ``skill_transforms``
    :param dry_run: True 只统计不改；False 才执行清洗（备份 + 改写 + 审计）
    :param actor: 写入清洗审计的 actor
    :param run_id: 指定本次 run_id（缺省自动生成）
    """

    database = Path(db_path)
    root = Path(transforms_root) if transforms_root is not None else database.parent / 'skill_transforms'
    report = _new_report(dry_run, root)
    if not database.is_file():
        raise FileNotFoundError(f'技能数据库不存在: {database}')

    if dry_run:
        connection = _connect(database, read_only=True)
        try:
            plans = _plan_database(connection, report) + _plan_manifests(root, report)
        finally:
            connection.close()
        report['candidates'] = len(plans)
        if plans and report['skipped'].get(AUDIT_TABLE):
            report['blocked'] = _audit_blocked(report)
        return report

    connection = _connect(database, read_only=False)
    written: list[dict[str, Any]] = []
    try:
        connection.execute('BEGIN IMMEDIATE')
        plans = _plan_database(connection, report) + _plan_manifests(root, report)
        report['candidates'] = len(plans)
        if not plans:
            connection.rollback()
            return report
        if report['skipped'].get(AUDIT_TABLE):
            report['blocked'] = _audit_blocked(report)
            connection.rollback()
            return report
        execution_run_id = str(run_id or '').strip() or _new_run_id()
        connection.execute(_BACKUP_DDL)
        connection.execute(f'CREATE INDEX IF NOT EXISTS {_BACKUP_INDEX} ON {BACKUP_TABLE} (run_id)')
        for item in plans:
            _record_backup(connection, execution_run_id, item)
            if item['target_kind'] == 'table':
                _apply_table_item(connection, item)
            else:
                _write_text_atomic(Path(item['path']), item['cleaned_value'])
                written.append(item)
        executed_at = datetime.now(timezone.utc).isoformat()
        detail = {
            'run_id': execution_run_id,
            'rule': RULE,
            'counts': dict(report['counts']),
            'total_rows': len(plans),
            'backup_table': BACKUP_TABLE,
            'backup_db': str(database),
            'executed_at': executed_at,
        }
        cursor = connection.execute(
            'INSERT INTO kbx_audit_log '
            '(workspace_uuid, instance_uuid, actor, action, target, detail, result, run_id) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (
                '',
                '',
                str(actor or ''),
                CLEANUP_ACTION,
                '',
                json.dumps(detail, ensure_ascii=False, sort_keys=True),
                'ok',
                execution_run_id,
            ),
        )
        connection.commit()
        report['run_id'] = execution_run_id
        report['changed'] = len(plans)
        report['audit_id'] = int(cursor.lastrowid)
        return report
    except BaseException:
        try:
            connection.rollback()
        except sqlite3.Error:
            pass
        for item in reversed(written):
            try:
                _write_text_atomic(Path(item['path']), item['original_value'])
            except OSError:
                pass
        raise
    finally:
        connection.close()


def _rollback_item(connection: sqlite3.Connection, root: Path, item: dict[str, Any]) -> str:
    if item['target_kind'] == 'table':
        table = item['target_name']
        field = item['field']
        keys = item['row_key']
        if not _table_exists(connection, table):
            return 'target_missing'
        columns = _columns(connection, table)
        if field not in columns or any(key not in columns for key in keys):
            return 'target_missing'
        where = ' AND '.join(f'{key} = ?' for key in keys)
        row = connection.execute(
            f'SELECT {field} FROM {table} WHERE {where}', tuple(keys.values())
        ).fetchone()
        if row is None:
            return 'row_missing'
        current = row[field]
        if current == item['original_value']:
            return 'already_original'
        if current != item['cleaned_value']:
            return 'changed_since_cleanup'
        cursor = connection.execute(
            f'UPDATE {table} SET {field} = ? WHERE {where}',
            (item['original_value'], *keys.values()),
        )
        return 'restored' if cursor.rowcount == 1 else 'update_failed'
    if item['target_kind'] == 'manifest':
        path = root / item['target_name']
        try:
            path.resolve().relative_to(root.resolve())
        except ValueError:
            return 'target_missing'
        if not path.is_file():
            return 'target_missing'
        try:
            current = path.read_text(encoding='utf-8')
        except OSError:
            return 'target_unreadable'
        if current == item['original_value']:
            return 'already_original'
        if current != item['cleaned_value']:
            return 'changed_since_cleanup'
        _write_text_atomic(path, item['original_value'])
        return 'restored'
    return 'unknown_target'


def rollback_skill_url_cleanup(
    db_path: str | Path,
    run_id: str,
    *,
    transforms_root: str | Path | None = None,
    actor: str = 'local-service',
) -> dict[str, Any]:
    """按 run_id 把一次清洗的原始值恢复回去；只恢复自清洗后未被改动的行/文件。"""

    database = Path(db_path)
    root = Path(transforms_root) if transforms_root is not None else database.parent / 'skill_transforms'
    target_run = str(run_id or '').strip()
    if not target_run:
        raise ValueError('回滚需要一个 run_id')
    report: dict[str, Any] = {
        'run_id': target_run,
        'restored': 0,
        'already_original': 0,
        'conflicts': 0,
        'conflict_details': [],
        'backup_rows': 0,
        'audit_id': None,
        'transform_root': str(root),
    }
    if not database.is_file():
        raise FileNotFoundError(f'技能数据库不存在: {database}')
    connection = _connect(database, read_only=False)
    try:
        connection.execute('BEGIN IMMEDIATE')
        if not _table_exists(connection, BACKUP_TABLE):
            connection.rollback()
            return report
        rows = connection.execute(
            f'SELECT * FROM {BACKUP_TABLE} WHERE run_id = ? ORDER BY id', (target_run,)
        ).fetchall()
        report['backup_rows'] = len(rows)
        restored = 0
        for row in rows:
            item = {
                'target_kind': row['target_kind'],
                'target_name': row['target_name'],
                'field': row['field'],
                'row_key': json.loads(row['row_key']) if row['row_key'] else {},
                'original_value': row['original_value'],
                'cleaned_value': row['cleaned_value'],
            }
            try:
                outcome = _rollback_item(connection, root, item)
            except (ValueError, OSError, sqlite3.Error) as exc:
                outcome = f'error: {exc}'
            if outcome == 'restored':
                restored += 1
            elif outcome == 'already_original':
                report['already_original'] += 1
            else:
                report['conflicts'] += 1
                report['conflict_details'].append(
                    {
                        'target_kind': item['target_kind'],
                        'target_name': item['target_name'],
                        'row_key': item['row_key'],
                        'reason': outcome,
                    }
                )
        report['restored'] = restored
        if restored:
            detail = {
                'run_id': target_run,
                'rule': RULE,
                'restored': restored,
                'already_original': report['already_original'],
                'conflicts': report['conflicts'],
                'backup_table': BACKUP_TABLE,
                'executed_at': datetime.now(timezone.utc).isoformat(),
            }
            cursor = connection.execute(
                'INSERT INTO kbx_audit_log '
                '(workspace_uuid, instance_uuid, actor, action, target, detail, result, run_id) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (
                    '',
                    '',
                    str(actor or ''),
                    ROLLBACK_ACTION,
                    '',
                    json.dumps(detail, ensure_ascii=False, sort_keys=True),
                    'ok',
                    target_run,
                ),
            )
            report['audit_id'] = int(cursor.lastrowid)
            connection.commit()
        else:
            connection.rollback()
        return report
    except BaseException:
        try:
            connection.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        connection.close()
