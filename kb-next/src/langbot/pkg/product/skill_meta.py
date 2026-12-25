"""T1-5 技能扩展数据与审计读写层。

复用个人版数据库已有的六张 ``kbx_*`` 表：

* ``kbx_skill_meta``：每技能当前索引，一技能一行；
* ``kbx_skill_install``：安装状态、来源、许可、当前 revision/digest；
* ``kbx_skill_version``：只增不删的版本历史；
* ``kbx_skill_alias``：显示名/旧名到技能 id 的映射；
* ``kbx_skill_settings``：自动安装与命名询问设置；
* ``kbx_audit_log``：安装、同步、改名、启停等操作审计。

约束：

* 所有技能表都按 ``(workspace_uuid, instance_uuid)`` 隔离；
* 写当前版本必须携带读到的 revision/digest，旧值写回返回 ``revision_conflict``；
* 版本历史只插入不删除，已有版本也不改写；
* 旧的 ``kbx_writing_state`` 不读取业务数据、不迁移、不删除；
* ``ensure_schema()`` 只做幂等建表，只增不降，不碰其他表。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .skill_metadata import build_skill_meta_row, normalize_skill_metadata


def sanitize_source_url(value: Any) -> str:
    """技能来源 URL 只保留 scheme+host+path，去掉 userinfo/query/fragment。"""

    text = str(value or '').strip()
    if not text:
        return ''
    try:
        parsed = urlsplit(text)
    except ValueError:
        parsed = None
    if parsed is not None and parsed.scheme and parsed.hostname:
        host = str(parsed.hostname).strip()
        if ':' in host and not host.startswith('['):
            host = f'[{host}]'
        try:
            port = f':{parsed.port}' if parsed.port else ''
        except ValueError:
            port = ''
        return f'{parsed.scheme}://{host}{port}{parsed.path}'
    # 非法/相对 URL 也不能把 query、fragment 或 userinfo 带进落库、审计或日志。
    base = text.split('#', 1)[0].split('?', 1)[0]
    base = re.sub(r'(?i)(//)[^/@\s]+@', r'\1', base)
    base = re.sub(r'(?i)^[^/@\s]+@', '', base)
    return base[:200]


def default_skill_meta_db_path() -> Path:
    """返回技能扩展数据默认库路径；安装与卸载共用同一口径。"""

    configured = os.environ.get('LANGBOT_DATA_ROOT', '').strip()
    if configured:
        base = Path(configured)
    else:
        from kb_core import config as kb_config

        base = Path(kb_config.KB_DATA_ROOT) / 'product'
    return base / 'langbot.db'


SKILL_TABLES = (
    'kbx_skill_meta',
    'kbx_skill_install',
    'kbx_skill_version',
    'kbx_skill_alias',
    'kbx_skill_settings',
    'kbx_audit_log',
)
LEGACY_TABLE = 'kbx_writing_state'
AUDIT_TABLE = 'kbx_audit_log'

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS kbx_skill_meta (
        workspace_uuid VARCHAR(36) NOT NULL,
        instance_uuid VARCHAR(255) NOT NULL,
        name VARCHAR(64) NOT NULL,
        revision VARCHAR(71) NOT NULL,
        legacy_id VARCHAR(128) NOT NULL DEFAULT '',
        source VARCHAR(32) NOT NULL DEFAULT '',
        display_name VARCHAR(255) NOT NULL DEFAULT '',
        description TEXT NOT NULL DEFAULT '',
        kind VARCHAR(16) NOT NULL DEFAULT '',
        task VARCHAR(64) NOT NULL DEFAULT '',
        domain TEXT NOT NULL DEFAULT '',
        triggers_json TEXT NOT NULL DEFAULT '[]',
        doctype VARCHAR(64) NOT NULL DEFAULT '',
        summary VARCHAR(255) NOT NULL DEFAULT '',
        meta_json TEXT NOT NULL DEFAULT '{}',
        digest VARCHAR(80) NOT NULL DEFAULT '',
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (workspace_uuid, instance_uuid, name, revision)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kbx_skill_install (
        workspace_uuid VARCHAR(36) NOT NULL,
        instance_uuid VARCHAR(255) NOT NULL,
        name VARCHAR(64) NOT NULL,
        display_name VARCHAR(255) NOT NULL DEFAULT '',
        name_confirmed INTEGER NOT NULL DEFAULT 0,
        suggested_name VARCHAR(255) NOT NULL DEFAULT '',
        purpose TEXT NOT NULL DEFAULT '',
        applicable TEXT NOT NULL DEFAULT '',
        not_applicable TEXT NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        source_kind VARCHAR(32) NOT NULL DEFAULT '',
        license VARCHAR(255) NOT NULL DEFAULT '',
        license_declared INTEGER NOT NULL DEFAULT 0,
        version VARCHAR(64) NOT NULL DEFAULT '',
        revision VARCHAR(128) NOT NULL DEFAULT '',
        digest VARCHAR(128) NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1,
        installed INTEGER NOT NULL DEFAULT 1,
        installed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (workspace_uuid, instance_uuid, name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kbx_skill_version (
        workspace_uuid VARCHAR(36) NOT NULL,
        instance_uuid VARCHAR(255) NOT NULL,
        name VARCHAR(64) NOT NULL,
        revision VARCHAR(128) NOT NULL,
        digest VARCHAR(128) NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        license VARCHAR(255) NOT NULL DEFAULT '',
        package_sha256 VARCHAR(80) NOT NULL DEFAULT '',
        origin VARCHAR(32) NOT NULL DEFAULT '',
        installed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (workspace_uuid, instance_uuid, name, revision)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kbx_skill_alias (
        workspace_uuid VARCHAR(36) NOT NULL,
        instance_uuid VARCHAR(255) NOT NULL,
        alias VARCHAR(255) NOT NULL,
        name VARCHAR(64) NOT NULL,
        kind VARCHAR(16) NOT NULL DEFAULT 'alias',
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (workspace_uuid, instance_uuid, alias)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kbx_skill_settings (
        workspace_uuid VARCHAR(36) NOT NULL,
        instance_uuid VARCHAR(255) NOT NULL,
        auto_install INTEGER NOT NULL DEFAULT 1,
        ask_name INTEGER NOT NULL DEFAULT 1,
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (workspace_uuid, instance_uuid)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kbx_audit_log (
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
    )
    """,
)


class SkillDataError(RuntimeError):
    """技能数据层写入失败；``code`` 与规范 §13 的错误码对齐。"""

    def __init__(self, message: str, code: str = 'skill_data_error') -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class SkillScope:
    """一张表里的作用域列；读写层不允许跨作用域操作。"""

    workspace_uuid: str
    instance_uuid: str

    def __post_init__(self) -> None:
        workspace = str(self.workspace_uuid or '').strip()
        instance = str(self.instance_uuid or '').strip()
        if not workspace or not instance:
            raise ValueError('技能数据作用域需要 workspace_uuid 和 instance_uuid')
        object.__setattr__(self, 'workspace_uuid', workspace)
        object.__setattr__(self, 'instance_uuid', instance)


class SkillMetaStore:
    """按作用域读写 ``kbx_skill_*`` 与 ``kbx_audit_log`` 的轻量 SQLite 层。"""

    def __init__(self, db_path: str | Path, scope: SkillScope, *, timeout: float = 10.0) -> None:
        self.db_path = Path(db_path)
        self.scope = scope
        self.timeout = timeout

    # ------------------------------------------------------------------ 连接
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=self.timeout)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        return connection

    @contextmanager
    def _read(self):
        connection = self._connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _write(self):
        connection = self._connect()
        try:
            # IMMEDIATE 让「读当前 revision → 比较 → 写」在同一把写锁内完成。
            connection.execute('BEGIN IMMEDIATE')
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _scope_values(self) -> tuple[str, str]:
        return (self.scope.workspace_uuid, self.scope.instance_uuid)

    # ------------------------------------------------------------------ 建表
    def ensure_schema(self) -> dict[str, Any]:
        """幂等创建六张表；不删除、不降级、不创建/不修改旧 ``kbx_writing_state``。"""

        with self._write() as connection:
            before = {
                row['name']
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kbx_%'"
                )
            }
            for statement in _DDL:
                connection.execute(statement)
            columns = {
                str(row['name'])
                for row in connection.execute('PRAGMA table_info(kbx_audit_log)')
            }
            for column, declaration in (
                ('workspace_uuid', 'VARCHAR(36) NOT NULL DEFAULT \'\''),
                ('instance_uuid', 'VARCHAR(255) NOT NULL DEFAULT \'\''),
            ):
                if column not in columns:
                    connection.execute(
                        f'ALTER TABLE kbx_audit_log ADD COLUMN {column} {declaration}'
                    )
            # S-554：存量审计的作用域原先只写在 detail JSON；无损回填出来，
            # 缺少作用域的旧行保留为空，不会被任何 workspace 误读。
            connection.execute(
                """
                UPDATE kbx_audit_log
                SET workspace_uuid = CASE
                        WHEN json_valid(detail)
                        THEN COALESCE(json_extract(detail, '$.workspace_uuid'), '')
                        ELSE '' END,
                    instance_uuid = CASE
                        WHEN json_valid(detail)
                        THEN COALESCE(json_extract(detail, '$.instance_uuid'), '')
                        ELSE '' END
                WHERE workspace_uuid = '' OR instance_uuid = ''
                """
            )
            after = {
                row['name']
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'kbx_%'"
                )
            }
        return {'created': sorted(after - before), 'tables': sorted(after)}

    # ------------------------------------------------------------------ 读取
    @staticmethod
    def _as_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def _get_meta(self, connection: sqlite3.Connection, name: str) -> dict[str, Any] | None:
        row = connection.execute(
            """
            SELECT * FROM kbx_skill_meta
            WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?
            ORDER BY updated_at DESC, revision DESC LIMIT 1
            """,
            (*self._scope_values(), name),
        ).fetchone()
        return self._as_dict(row)

    def _get_install(self, connection: sqlite3.Connection, name: str) -> dict[str, Any] | None:
        row = connection.execute(
            'SELECT * FROM kbx_skill_install WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
            (*self._scope_values(), name),
        ).fetchone()
        return self._as_dict(row)

    def get_meta(self, name: str) -> dict[str, Any] | None:
        with self._read() as connection:
            return self._get_meta(connection, name)

    def list_meta(self) -> list[dict[str, Any]]:
        with self._read() as connection:
            rows = connection.execute(
                'SELECT * FROM kbx_skill_meta WHERE workspace_uuid = ? AND instance_uuid = ? ORDER BY name',
                self._scope_values(),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_install(self, name: str) -> dict[str, Any] | None:
        with self._read() as connection:
            return self._get_install(connection, name)

    def list_install(self) -> list[dict[str, Any]]:
        with self._read() as connection:
            rows = connection.execute(
                'SELECT * FROM kbx_skill_install WHERE workspace_uuid = ? AND instance_uuid = ? ORDER BY name',
                self._scope_values(),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_versions(self, name: str | None = None) -> list[dict[str, Any]]:
        query = 'SELECT * FROM kbx_skill_version WHERE workspace_uuid = ? AND instance_uuid = ?'
        params: list[Any] = list(self._scope_values())
        if name is not None:
            query += ' AND name = ?'
            params.append(name)
        query += ' ORDER BY name, installed_at, revision'
        with self._read() as connection:
            rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def list_aliases(self, name: str | None = None) -> list[dict[str, Any]]:
        query = 'SELECT * FROM kbx_skill_alias WHERE workspace_uuid = ? AND instance_uuid = ?'
        params: list[Any] = list(self._scope_values())
        if name is not None:
            query += ' AND name = ?'
            params.append(name)
        query += ' ORDER BY alias'
        with self._read() as connection:
            rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def get_settings(self) -> dict[str, Any] | None:
        with self._read() as connection:
            row = connection.execute(
                'SELECT * FROM kbx_skill_settings WHERE workspace_uuid = ? AND instance_uuid = ?',
                self._scope_values(),
            ).fetchone()
        return self._as_dict(row)

    def list_audit(
        self,
        *,
        target: str | None = None,
        action: str | None = None,
        after_id: int = 0,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        query = (
            'SELECT * FROM kbx_audit_log '
            'WHERE workspace_uuid = ? AND instance_uuid = ? AND id > ?'
        )
        params: list[Any] = [*self._scope_values(), int(after_id)]
        if target is not None:
            query += ' AND target = ?'
            params.append(target)
        if action is not None:
            query += ' AND action = ?'
            params.append(action)
        query += ' ORDER BY id LIMIT ?'
        params.append(max(1, int(limit)))
        with self._read() as connection:
            rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def record_audit(
        self,
        *,
        actor: str,
        action: str,
        target: str,
        detail: Mapping[str, Any] | None = None,
        result: str = 'ok',
        run_id: str = '',
    ) -> int:
        """追加一条与技能安装/改造相关的审计，不改变技能当前状态。"""

        with self._write() as connection:
            return self._audit(
                connection,
                actor=actor,
                action=action,
                target=target,
                detail=detail or {},
                result=result,
                run_id=run_id,
            )

    def summary(self) -> dict[str, int]:
        """数据盘点；旧 writing_state 只数行数，证明未被本层创建或改动。"""

        with self._read() as connection:
            counts = {
                table: connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                for table in SKILL_TABLES
            }
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (LEGACY_TABLE,),
            ).fetchone()
            if exists:
                counts[LEGACY_TABLE] = connection.execute(f'SELECT COUNT(*) FROM {LEGACY_TABLE}').fetchone()[0]
        return counts

    # ------------------------------------------------------------------ 校验
    def _require_current(
        self,
        current: dict[str, Any] | None,
        expected_revision: str | None,
        expected_digest: str | None,
    ) -> None:
        """校验调用方读到的当前 revision/digest；缺省或旧值都拒绝覆盖。"""

        if current is None:
            if expected_revision not in (None, ''):
                raise SkillDataError('目标技能不存在，不能携带 revision 创建', 'revision_conflict')
            return
        if not expected_revision:
            raise SkillDataError('写入已存在技能必须携带当前 revision', 'revision_conflict')
        if str(expected_revision) != str(current['revision']):
            raise SkillDataError('技能 revision 已变化，拒绝旧版本回写', 'revision_conflict')
        if expected_digest is not None and str(expected_digest) != str(current['digest']):
            raise SkillDataError('技能 digest 已变化，拒绝旧版本回写', 'revision_conflict')

    def _reject_old_revision(
        self,
        connection: sqlite3.Connection,
        current: dict[str, Any] | None,
        name: str,
        revision: str,
    ) -> None:
        """旧 revision 即使带对当前值，也不能写回当前。"""

        if current is None or str(current['revision']) == revision:
            return
        row = connection.execute(
            """
            SELECT 1 FROM kbx_skill_version
            WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ? AND revision = ?
            """,
            (*self._scope_values(), name, revision),
        ).fetchone()
        if row is not None:
            raise SkillDataError('目标 revision 属于历史版本，不能写回当前', 'revision_conflict')
        row = connection.execute(
            """
            SELECT 1 FROM kbx_skill_meta
            WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ? AND revision = ?
            """,
            (*self._scope_values(), name, revision),
        ).fetchone()
        if row is not None:
            raise SkillDataError('目标 revision 已存在于元数据历史，不能写回当前', 'revision_conflict')

    # ------------------------------------------------------------------ 审计
    def _audit(
        self,
        connection: sqlite3.Connection,
        *,
        actor: str,
        action: str,
        target: str,
        detail: Mapping[str, Any],
        result: str = 'ok',
        run_id: str = '',
    ) -> int:
        payload = dict(detail)
        if 'source_url' in payload:
            payload['source_url'] = sanitize_source_url(payload['source_url'])
        payload.setdefault('workspace_uuid', self.scope.workspace_uuid)
        payload.setdefault('instance_uuid', self.scope.instance_uuid)
        cursor = connection.execute(
            """
            INSERT INTO kbx_audit_log
                (workspace_uuid, instance_uuid, actor, action, target, detail, result, run_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                self.scope.workspace_uuid,
                self.scope.instance_uuid,
                str(actor or ''),
                str(action or ''),
                str(target or ''),
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                str(result or ''),
                str(run_id or ''),
            ),
        )
        return int(cursor.lastrowid)

    # ------------------------------------------------------------------ 同步写入
    @staticmethod
    def _install_desired(
        current: dict[str, Any] | None,
        *,
        name: str,
        meta_row: dict[str, Any],
        normalized: dict[str, Any],
        revision: str,
        digest: str,
        source_kind: str | None,
        source_url: str | None,
        license_name: str | None,
        license_declared: bool | None,
        version: str | None,
        enabled: bool | None,
        install_fields: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        extra = dict(install_fields or {})
        existing = current or {}
        chosen_license = (
            license_name if license_name is not None else (normalized['license'] or existing.get('license', ''))
        )
        if not chosen_license and existing.get('license'):
            chosen_license = existing['license']
        chosen_version = version if version is not None else (normalized['version'] or existing.get('version', ''))
        chosen_source_kind = source_kind if source_kind is not None else (
            existing.get('source_kind') or normalized['source'] or 'builtin'
        )
        chosen_source_url = sanitize_source_url(
            source_url if source_url is not None else existing.get('source_url', '')
        )
        chosen_enabled = int(bool(enabled)) if enabled is not None else int(existing.get('enabled', 1))
        default_confirmed = 1 if normalized['source'] == 'builtin' else 0
        name_confirmed = extra.get('name_confirmed', existing.get('name_confirmed', default_confirmed))
        declared = (
            int(bool(license_declared))
            if license_declared is not None
            else int(existing.get('license_declared', 1 if chosen_license else 0))
        )
        return {
            'display_name': meta_row['display_name'],
            'name_confirmed': int(bool(name_confirmed)),
            'suggested_name': str(
                extra.get('suggested_name', existing.get('suggested_name') or meta_row['display_name'])
            ),
            'purpose': str(extra.get('purpose', existing.get('purpose', ''))),
            'applicable': str(extra.get('applicable', existing.get('applicable', ''))),
            'not_applicable': str(extra.get('not_applicable', existing.get('not_applicable', ''))),
            'source_url': str(chosen_source_url),
            'source_kind': str(chosen_source_kind),
            'license': str(chosen_license),
            'license_declared': declared,
            'version': str(chosen_version),
            'revision': str(revision),
            'digest': str(digest),
            'enabled': chosen_enabled,
            'installed': int(extra.get('installed', existing.get('installed', 1))),
        }

    @staticmethod
    def _differs(existing: Mapping[str, Any], desired: Mapping[str, Any]) -> bool:
        return any(str(existing.get(key, '')) != str(value) for key, value in desired.items())

    def _sync_one(
        self,
        connection: sqlite3.Connection,
        meta: Mapping[str, Any],
        *,
        revision: str,
        digest: str | None,
        expected_revision: str | None,
        expected_digest: str | None,
        actor: str,
        action: str,
        origin: str,
        source_kind: str | None,
        source_url: str | None,
        license_name: str | None,
        license_declared: bool | None,
        version: str | None,
        package_sha256: str | None,
        enabled: bool | None,
        install_fields: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        revision_text = str(revision or '').strip()
        if not revision_text:
            raise SkillDataError('写入技能必须提供 revision', 'revision_required')
        normalized = normalize_skill_metadata(dict(meta))
        name = str(normalized['name'] or '').strip()
        if not name:
            raise SkillDataError('技能缺少 name', 'skill_name_required')
        digest_text = str(digest or revision_text).strip()
        meta_row = build_skill_meta_row(dict(meta), revision=revision_text)

        current = self._get_meta(connection, name)
        self._require_current(current, expected_revision, expected_digest)
        self._reject_old_revision(connection, current, name, revision_text)

        changed_parts: list[str] = []
        meta_changed = current is None or any(
            str(current.get(column, '')) != str(meta_row.get(column, ''))
            for column in meta_row
        )
        if current is None:
            connection.execute(
                """
                INSERT INTO kbx_skill_meta (
                    workspace_uuid, instance_uuid, name, revision, legacy_id, source,
                    display_name, description, kind, task, domain, triggers_json,
                    doctype, summary, meta_json, digest
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    *self._scope_values(),
                    meta_row['name'],
                    meta_row['revision'],
                    meta_row['legacy_id'],
                    meta_row['source'],
                    meta_row['display_name'],
                    meta_row['description'],
                    meta_row['kind'],
                    meta_row['task'],
                    meta_row['domain'],
                    meta_row['triggers_json'],
                    meta_row['doctype'],
                    meta_row['summary'],
                    meta_row['meta_json'],
                    meta_row['digest'],
                ),
            )
            changed_parts.append('meta')
        elif meta_changed:
            cursor = connection.execute(
                """
                UPDATE kbx_skill_meta SET
                    revision = ?, legacy_id = ?, source = ?, display_name = ?, description = ?,
                    kind = ?, task = ?, domain = ?, triggers_json = ?, doctype = ?, summary = ?,
                    meta_json = ?, digest = ?, updated_at = CURRENT_TIMESTAMP
                WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ? AND revision = ?
                """,
                (
                    meta_row['revision'],
                    meta_row['legacy_id'],
                    meta_row['source'],
                    meta_row['display_name'],
                    meta_row['description'],
                    meta_row['kind'],
                    meta_row['task'],
                    meta_row['domain'],
                    meta_row['triggers_json'],
                    meta_row['doctype'],
                    meta_row['summary'],
                    meta_row['meta_json'],
                    meta_row['digest'],
                    *self._scope_values(),
                    name,
                    current['revision'],
                ),
            )
            if cursor.rowcount != 1:
                raise SkillDataError('元数据当前 revision 已变化，拒绝并发覆盖', 'revision_conflict')
            changed_parts.append('meta')

        current_install = self._get_install(connection, name)
        desired_install = self._install_desired(
            current_install,
            name=name,
            meta_row=meta_row,
            normalized=normalized,
            revision=revision_text,
            digest=digest_text,
            source_kind=source_kind,
            source_url=source_url,
            license_name=license_name,
            license_declared=license_declared,
            version=version,
            enabled=enabled,
            install_fields=install_fields,
        )
        if current_install is None:
            connection.execute(
                """
                INSERT INTO kbx_skill_install (
                    workspace_uuid, instance_uuid, name, display_name, name_confirmed,
                    suggested_name, purpose, applicable, not_applicable, source_url,
                    source_kind, license, license_declared, version, revision, digest,
                    enabled, installed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    *self._scope_values(),
                    name,
                    desired_install['display_name'],
                    desired_install['name_confirmed'],
                    desired_install['suggested_name'],
                    desired_install['purpose'],
                    desired_install['applicable'],
                    desired_install['not_applicable'],
                    desired_install['source_url'],
                    desired_install['source_kind'],
                    desired_install['license'],
                    desired_install['license_declared'],
                    desired_install['version'],
                    desired_install['revision'],
                    desired_install['digest'],
                    desired_install['enabled'],
                    desired_install['installed'],
                ),
            )
            changed_parts.append('install')
        elif self._differs(current_install, desired_install):
            connection.execute(
                """
                UPDATE kbx_skill_install SET
                    display_name = ?, name_confirmed = ?, suggested_name = ?, purpose = ?,
                    applicable = ?, not_applicable = ?, source_url = ?, source_kind = ?,
                    license = ?, license_declared = ?, version = ?, revision = ?, digest = ?,
                    enabled = ?, installed = ?, updated_at = CURRENT_TIMESTAMP
                WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?
                """,
                (
                    desired_install['display_name'],
                    desired_install['name_confirmed'],
                    desired_install['suggested_name'],
                    desired_install['purpose'],
                    desired_install['applicable'],
                    desired_install['not_applicable'],
                    desired_install['source_url'],
                    desired_install['source_kind'],
                    desired_install['license'],
                    desired_install['license_declared'],
                    desired_install['version'],
                    desired_install['revision'],
                    desired_install['digest'],
                    desired_install['enabled'],
                    desired_install['installed'],
                    *self._scope_values(),
                    name,
                ),
            )
            changed_parts.append('install')

        version_row = connection.execute(
            """
            SELECT 1 FROM kbx_skill_version
            WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ? AND revision = ?
            """,
            (*self._scope_values(), name, revision_text),
        ).fetchone()
        if version_row is None:
            package_hash = package_sha256 if package_sha256 is not None else digest_text.removeprefix('sha256:')
            connection.execute(
                """
                INSERT INTO kbx_skill_version (
                    workspace_uuid, instance_uuid, name, revision, digest, source_url,
                    license, package_sha256, origin
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    *self._scope_values(),
                    name,
                    revision_text,
                    digest_text,
                    desired_install['source_url'],
                    desired_install['license'],
                    package_hash,
                    str(origin or 'install'),
                ),
            )
            changed_parts.append('version')

        alias_changed = False
        alias_warning = ''
        display_name = str(meta_row['display_name'] or name)
        alias_row = connection.execute(
            'SELECT * FROM kbx_skill_alias WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
            (*self._scope_values(), display_name),
        ).fetchone()
        if alias_row is None:
            connection.execute(
                """
                INSERT INTO kbx_skill_alias (workspace_uuid, instance_uuid, alias, name, kind)
                VALUES (?, ?, ?, ?, 'display')
                """,
                (*self._scope_values(), display_name, name),
            )
            alias_changed = True
            changed_parts.append('alias')
        elif alias_row['name'] != name:
            alias_warning = f'显示名“{display_name}”已属于 {alias_row["name"]}，未抢写别名'
        elif alias_row['kind'] != 'display':
            connection.execute(
                'UPDATE kbx_skill_alias SET kind = ? WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
                ('display', *self._scope_values(), display_name),
            )
            alias_changed = True
            changed_parts.append('alias')

        audit_id = None
        if changed_parts:
            audit_id = self._audit(
                connection,
                actor=actor,
                action=action,
                target=name,
                detail={
                    'name': name,
                    'revision': revision_text,
                    'digest': digest_text,
                    'previous_revision': (current or {}).get('revision', ''),
                    'previous_digest': (current or {}).get('digest', ''),
                    'license': desired_install['license'],
                    'license_declared': bool(desired_install['license_declared']),
                    'source': normalized['source'],
                    'source_kind': desired_install['source_kind'],
                    'source_url': desired_install['source_url'],
                    'version': desired_install['version'],
                    'origin': str(origin or 'install'),
                    'package_sha256': (
                        package_sha256 if package_sha256 is not None else digest_text.removeprefix('sha256:')
                    ),
                    'changed': changed_parts,
                    'alias_warning': alias_warning,
                },
            )

        return {
            'name': name,
            'revision': revision_text,
            'digest': digest_text,
            'changed': bool(changed_parts),
            'changed_parts': changed_parts,
            'created': current is None,
            'audit_id': audit_id,
            'alias_warning': alias_warning,
            'version_added': 'version' in changed_parts,
            'meta_changed': 'meta' in changed_parts,
            'install_changed': 'install' in changed_parts,
            'alias_changed': alias_changed,
        }

    def sync_skill(
        self,
        meta: Mapping[str, Any],
        *,
        revision: str,
        expected_revision: str | None = None,
        expected_digest: str | None = None,
        digest: str | None = None,
        actor: str = 'local-service',
        action: str = 'skill_sync',
        origin: str = 'install',
        source_kind: str | None = None,
        source_url: str | None = None,
        license_name: str | None = None,
        license_declared: bool | None = None,
        version: str | None = None,
        package_sha256: str | None = None,
        enabled: bool | None = None,
        install_fields: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """写入一条技能当前版本及历史/安装/审计；旧 revision 返回冲突。

        读改写场景传 ``expected_revision``/``expected_digest``；新装传 ``None``。
        """

        with self._write() as connection:
            return self._sync_one(
                connection,
                meta,
                revision=revision,
                digest=digest,
                expected_revision=expected_revision,
                expected_digest=expected_digest,
                actor=actor,
                action=action,
                origin=origin,
                source_kind=source_kind,
                source_url=source_url,
                license_name=license_name,
                license_declared=license_declared,
                version=version,
                package_sha256=package_sha256,
                enabled=enabled,
                install_fields=install_fields,
            )

    def rebuild(
        self,
        records: Iterable[Mapping[str, Any]],
        *,
        actor: str = 'local-service',
        action: str = 'skill_rebuild',
        origin: str = 'rebuild',
    ) -> dict[str, Any]:
        """从技能仓库快照重建索引；只增改、不删除，也不清掉快照外旧行。

        ``records`` 的每项形如::

            {'meta': {...frontmatter...}, 'revision': 'sha256:...', 'digest': '...'}
        """

        created: list[str] = []
        updated: list[str] = []
        unchanged: list[str] = []
        seen: set[str] = set()
        with self._write() as connection:
            current_names = {
                row['name']
                for row in connection.execute(
                    'SELECT name FROM kbx_skill_meta WHERE workspace_uuid = ? AND instance_uuid = ?',
                    self._scope_values(),
                )
            }
            for record in records:
                if not isinstance(record, Mapping):
                    raise SkillDataError('重建记录必须是对象', 'invalid_record')
                meta = record.get('meta')
                if not isinstance(meta, Mapping):
                    raise SkillDataError('重建记录缺少 meta', 'invalid_record')
                revision = str(record.get('revision') or '').strip()
                normalized = normalize_skill_metadata(dict(meta))
                name = str(normalized['name'] or '').strip()
                if name:
                    seen.add(name)
                current = self._get_meta(connection, name) if name else None
                result = self._sync_one(
                    connection,
                    meta,
                    revision=revision,
                    digest=record.get('digest'),
                    expected_revision=current['revision'] if current else None,
                    expected_digest=current['digest'] if current else None,
                    actor=actor,
                    action=action,
                    origin=origin,
                    source_kind=record.get('source_kind'),
                    source_url=record.get('source_url'),
                    license_name=record.get('license'),
                    license_declared=record.get('license_declared'),
                    version=record.get('version'),
                    package_sha256=record.get('package_sha256'),
                    enabled=record.get('enabled'),
                    install_fields=record.get('install_fields'),
                )
                if result['created']:
                    created.append(result['name'])
                elif result['changed']:
                    updated.append(result['name'])
                else:
                    unchanged.append(result['name'])
        return {
            'total': len(records) if hasattr(records, '__len__') else len(created) + len(updated) + len(unchanged),
            'created': sorted(created),
            'updated': sorted(updated),
            'unchanged': sorted(unchanged),
            'untouched': sorted(current_names - seen),
            'changed': bool(created or updated),
        }

    # ------------------------------------------------------------------ 其他写
    def set_enabled(
        self,
        name: str,
        enabled: bool,
        *,
        expected_revision: str | None = None,
        expected_digest: str | None = None,
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        """启停只改安装状态，不删文件、不改内容 revision、不删历史。"""

        with self._write() as connection:
            current = self._get_meta(connection, name)
            self._require_current(current, expected_revision, expected_digest)
            install = self._get_install(connection, name)
            if install is None:
                raise SkillDataError('技能尚未安装', 'skill_not_found')
            changed = int(install['enabled']) != int(bool(enabled))
            audit_id = None
            if changed:
                connection.execute(
                    """
                    UPDATE kbx_skill_install SET enabled = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?
                    """,
                    (int(bool(enabled)), *self._scope_values(), name),
                )
                audit_id = self._audit(
                    connection,
                    actor=actor,
                    action='skill_toggle',
                    target=name,
                    detail={'old': bool(install['enabled']), 'new': bool(enabled), 'revision': install['revision']},
                )
        return {
            'name': name,
            'enabled': bool(enabled),
            'changed': changed,
            'audit_id': audit_id,
            'revision': (current or {}).get('revision', ''),
        }

    def set_alias(
        self,
        alias: str,
        name: str,
        *,
        kind: str = 'alias',
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        """写入别名映射；一个别名只能指向一个技能，不覆盖别的技能。"""

        alias_text = str(alias or '').strip()
        name_text = str(name or '').strip()
        if not alias_text or not name_text:
            raise SkillDataError('别名和目标技能都不能为空', 'alias_invalid')
        with self._write() as connection:
            target = self._get_meta(connection, name_text)
            if target is None:
                raise SkillDataError('别名目标技能不存在', 'skill_not_found')
            row = connection.execute(
                'SELECT * FROM kbx_skill_alias WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
                (*self._scope_values(), alias_text),
            ).fetchone()
            if row is not None and row['name'] != name_text:
                raise SkillDataError('别名已指向其他技能', 'alias_conflict')
            changed = row is None or row['kind'] != kind
            audit_id = None
            if row is None:
                connection.execute(
                    """
                    INSERT INTO kbx_skill_alias (workspace_uuid, instance_uuid, alias, name, kind)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (*self._scope_values(), alias_text, name_text, kind),
                )
            elif row['kind'] != kind:
                connection.execute(
                    'UPDATE kbx_skill_alias SET kind = ? WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
                    (kind, *self._scope_values(), alias_text),
                )
            if changed:
                audit_id = self._audit(
                    connection,
                    actor=actor,
                    action='skill_alias',
                    target=name_text,
                    detail={
                        'alias': alias_text,
                        'name': name_text,
                        'kind': kind,
                        'old_name': row['name'] if row else '',
                    },
                )
        return {'alias': alias_text, 'name': name_text, 'changed': changed, 'audit_id': audit_id}

    def set_display_name(
        self,
        name: str,
        display_name: str,
        *,
        actor: str = 'local-service',
        aliases: Iterable[str] | None = None,
        action: str = 'skill.rename',
    ) -> dict[str, Any]:
        """只改展示名和别名，不改技能 id；旧展示名保留为别名。"""

        name_text = str(name or '').strip()
        new_display = str(display_name or '').strip()
        if not name_text or not new_display:
            raise SkillDataError('技能名称和新显示名都不能为空', 'display_name_invalid')
        if len(new_display) > 80:
            raise SkillDataError('显示名不能超过 80 个字符', 'display_name_invalid')
        extra_aliases: list[str] = []
        for value in aliases or []:
            alias_text = str(value or '').strip()
            if alias_text and alias_text not in extra_aliases:
                extra_aliases.append(alias_text)
        with self._write() as connection:
            current = self._get_meta(connection, name_text)
            if current is None:
                raise SkillDataError('技能尚未安装', 'skill_not_found')
            old_display = str(current.get('display_name') or '')
            wanted = new_display.casefold()
            for row in connection.execute(
                'SELECT name, display_name FROM kbx_skill_meta '
                'WHERE workspace_uuid = ? AND instance_uuid = ?',
                self._scope_values(),
            ):
                if row['name'] == name_text:
                    continue
                blocked = {
                    str(row['name'] or '').casefold(),
                    str(row['display_name'] or '').casefold(),
                }
                if wanted in blocked:
                    raise SkillDataError(
                        f'显示名“{new_display}”已被技能 {row["name"]} 使用',
                        'display_name_conflict',
                    )
            for row in connection.execute(
                'SELECT alias, name FROM kbx_skill_alias '
                'WHERE workspace_uuid = ? AND instance_uuid = ?',
                self._scope_values(),
            ):
                if row['name'] == name_text:
                    continue
                if wanted == str(row['alias'] or '').casefold():
                    raise SkillDataError(
                        f'显示名“{new_display}”已被技能 {row["name"]} 的别名占用',
                        'display_name_conflict',
                    )

            alias_names = [value for value in [new_display, old_display, *extra_aliases] if value]
            for value in alias_names:
                folded = value.casefold()
                for row in connection.execute(
                    'SELECT alias, name FROM kbx_skill_alias '
                    'WHERE workspace_uuid = ? AND instance_uuid = ? AND LOWER(alias) = ?',
                    (*self._scope_values(), folded),
                ):
                    if row['name'] != name_text:
                        raise SkillDataError(
                            f'别名“{value}”已被技能 {row["name"]} 使用',
                            'alias_conflict',
                        )

            meta_changed = old_display != new_display
            if meta_changed:
                connection.execute(
                    'UPDATE kbx_skill_meta SET display_name = ?, updated_at = CURRENT_TIMESTAMP '
                    'WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                    (new_display, *self._scope_values(), name_text),
                )
            install = self._get_install(connection, name_text)
            install_changed = bool(
                install is None
                or install.get('display_name') != new_display
                or int(install.get('name_confirmed') or 0) != 1
                or install.get('suggested_name') != new_display
            )
            if install is not None and install_changed:
                connection.execute(
                    """
                    UPDATE kbx_skill_install
                    SET display_name = ?, name_confirmed = 1, suggested_name = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?
                    """,
                    (new_display, new_display, *self._scope_values(), name_text),
                )

            alias_changed = False
            for value in [new_display, old_display, *extra_aliases]:
                if not value:
                    continue
                kind = 'display' if value == new_display else 'alias'
                row = connection.execute(
                    'SELECT kind FROM kbx_skill_alias '
                    'WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
                    (*self._scope_values(), value),
                ).fetchone()
                if row is None:
                    connection.execute(
                        'INSERT INTO kbx_skill_alias '
                        '(workspace_uuid, instance_uuid, alias, name, kind) '
                        'VALUES (?, ?, ?, ?, ?)',
                        (*self._scope_values(), value, name_text, kind),
                    )
                    alias_changed = True
                elif row['kind'] != kind:
                    connection.execute(
                        'UPDATE kbx_skill_alias SET kind = ? '
                        'WHERE workspace_uuid = ? AND instance_uuid = ? AND alias = ?',
                        (kind, *self._scope_values(), value),
                    )
                    alias_changed = True

            audit_id = None
            if meta_changed or install_changed or alias_changed:
                audit_id = self._audit(
                    connection,
                    actor=actor,
                    action=action,
                    target=name_text,
                    detail={
                        'name': name_text,
                        'old_display_name': old_display,
                        'new_display_name': new_display,
                        'name_confirmed': True,
                        'aliases_added': [value for value in alias_names if value != new_display],
                        'revision': str(current.get('revision') or ''),
                        'digest': str(current.get('digest') or ''),
                    },
                )
        return {
            'name': name_text,
            'id': name_text,
            'old_display_name': old_display,
            'display_name': new_display,
            'name_confirmed': True,
            'changed': bool(meta_changed or install_changed or alias_changed),
            'meta_changed': meta_changed,
            'install_changed': install_changed,
            'alias_changed': alias_changed,
            'audit_id': audit_id,
        }

    def forget_installed(
        self,
        name: str,
        *,
        actor: str = 'local-service',
        action: str = 'skill.uninstall.cleanup',
        reason: str = '',
    ) -> dict[str, Any]:
        """清理已卸载技能的当前索引与别名，保留只增不删的版本历史。

        卸载后重装同一包时必须回到“新装”状态；当前 meta/install 残留会让
        安装器误判为更新并报 ``revision_conflict``。这里只删除当前索引、安装
        状态和指向该技能的别名，``kbx_skill_version`` 历史与设置表保持不动。
        """

        name_text = str(name or '').strip()
        if not name_text:
            raise SkillDataError('技能名称不能为空', 'skill_name_required')
        with self._write() as connection:
            meta = self._get_meta(connection, name_text)
            install = self._get_install(connection, name_text)
            alias_count = int(
                connection.execute(
                    'SELECT COUNT(*) FROM kbx_skill_alias WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                    (*self._scope_values(), name_text),
                ).fetchone()[0]
            )
            history_count = int(
                connection.execute(
                    'SELECT COUNT(*) FROM kbx_skill_version '
                    'WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                    (*self._scope_values(), name_text),
                ).fetchone()[0]
            )
            if meta is None and install is None and alias_count == 0:
                return {
                    'name': name_text,
                    'removed': False,
                    'deleted': {'meta': 0, 'install': 0, 'alias': 0},
                    'history_retained': history_count,
                    'audit_id': None,
                }
            connection.execute(
                'DELETE FROM kbx_skill_alias WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                (*self._scope_values(), name_text),
            )
            connection.execute(
                'DELETE FROM kbx_skill_install WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                (*self._scope_values(), name_text),
            )
            connection.execute(
                'DELETE FROM kbx_skill_meta WHERE workspace_uuid = ? AND instance_uuid = ? AND name = ?',
                (*self._scope_values(), name_text),
            )
            audit_id = self._audit(
                connection,
                actor=actor,
                action=action,
                target=name_text,
                detail={
                    'name': name_text,
                    'reason': reason,
                    'previous_revision': (meta or {}).get('revision', ''),
                    'previous_digest': (meta or {}).get('digest', ''),
                    'source_kind': (install or {}).get('source_kind', ''),
                    'source_url': (install or {}).get('source_url', ''),
                    'deleted': {
                        'meta': 1 if meta is not None else 0,
                        'install': 1 if install is not None else 0,
                        'alias': alias_count,
                    },
                    'history_retained': history_count,
                    'versions_deleted': 0,
                },
            )
        return {
            'name': name_text,
            'removed': True,
            'deleted': {
                'meta': 1 if meta is not None else 0,
                'install': 1 if install is not None else 0,
                'alias': alias_count,
            },
            'history_retained': history_count,
            'audit_id': audit_id,
        }

    def write_settings(
        self,
        *,
        auto_install: bool | None = None,
        ask_name: bool | None = None,
        actor: str = 'local-service',
    ) -> dict[str, Any]:
        """写自动安装/是否再问命名设置；未给字段保留旧值。"""

        with self._write() as connection:
            row = connection.execute(
                'SELECT * FROM kbx_skill_settings WHERE workspace_uuid = ? AND instance_uuid = ?',
                self._scope_values(),
            ).fetchone()
            desired_auto = (
                int(bool(auto_install)) if auto_install is not None else int(row['auto_install'] if row else 1)
            )
            desired_ask = int(bool(ask_name)) if ask_name is not None else int(row['ask_name'] if row else 1)
            changed = row is None or int(row['auto_install']) != desired_auto or int(row['ask_name']) != desired_ask
            audit_id = None
            if row is None:
                connection.execute(
                    'INSERT INTO kbx_skill_settings '
                    '(workspace_uuid, instance_uuid, auto_install, ask_name) VALUES (?, ?, ?, ?)',
                    (*self._scope_values(), desired_auto, desired_ask),
                )
            elif changed:
                connection.execute(
                    """
                    UPDATE kbx_skill_settings SET auto_install = ?, ask_name = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE workspace_uuid = ? AND instance_uuid = ?
                    """,
                    (desired_auto, desired_ask, *self._scope_values()),
                )
            if changed:
                audit_id = self._audit(
                    connection,
                    actor=actor,
                    action='skill_settings',
                    target='skill_settings',
                    detail={'auto_install': bool(desired_auto), 'ask_name': bool(desired_ask)},
                )
        return {
            'auto_install': bool(desired_auto),
            'ask_name': bool(desired_ask),
            'changed': changed,
            'audit_id': audit_id,
        }


__all__ = [
    'AUDIT_TABLE',
    'LEGACY_TABLE',
    'SKILL_TABLES',
    'SkillDataError',
    'SkillMetaStore',
    'SkillScope',
    'default_skill_meta_db_path',
]
