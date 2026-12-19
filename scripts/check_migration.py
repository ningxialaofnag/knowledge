#!/usr/bin/env python3
"""V8：第 14 步迁移对照检查（只读，不改旧库/新库）。

核对：旧会话快照 247/1577 与产品库逐会话一致、旧资料 7 项与新产品索引/artifact
字节一致、附件引用可下载、旧目录/旧库未被迁移改动。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _file_manifest(root: Path) -> dict[str, Any]:
    rows: list[str] = []
    total = 0
    if root.is_dir():
        for path in sorted(root.rglob('*')):
            if not path.is_file():
                continue
            size = path.stat().st_size
            total += size
            rows.append(f'{path.relative_to(root).as_posix()}\t{size}\t{_sha256_file(path)}')
    return {
        'files': len(rows),
        'bytes': total,
        'sha256': hashlib.sha256('\n'.join(rows).encode('utf-8')).hexdigest(),
    }


def _truncate(value: Any, limit: int = 4000) -> str:
    text = str(value or '')
    return text[: limit - 3] + '...' if len(text) > limit else text


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))


def _load_snapshot(
    snapshot: Path,
) -> tuple[
    dict[str, dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    list[dict[str, Any]],
]:
    connection = sqlite3.connect(f'file:{snapshot}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        sessions = [dict(row) for row in connection.execute('SELECT * FROM sessions ORDER BY created_at, id')]
        messages: dict[str, list[dict[str, Any]]] = {}
        for row in connection.execute('SELECT * FROM messages ORDER BY session_id, seq, id'):
            messages.setdefault(str(row['session_id']), []).append(dict(row))
        attachments = [dict(row) for row in connection.execute('SELECT * FROM attachments')]
    finally:
        connection.close()
    return {str(item['id']): item for item in sessions}, messages, attachments


def _check_sessions(product_db: Path, snapshot: Path, service, failures: list[dict[str, Any]]) -> dict[str, Any]:
    sessions, messages, attachments = _load_snapshot(snapshot)
    connection = sqlite3.connect(f'file:{product_db}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        conversations = {
            str(row['uuid']): dict(row)
            for row in connection.execute(
                'SELECT uuid, legacy, read_only, material_sid, source, title, meta_json FROM product_conversations'
            )
        }
        transcripts: dict[str, list[dict[str, Any]]] = {}
        for row in connection.execute(
            'SELECT transcript_id, conversation_id, seq, role, item_type, content, attachment_refs_json '
            'FROM transcript ORDER BY conversation_id, seq, id'
        ):
            transcripts.setdefault(str(row['conversation_id']), []).append(dict(row))
    finally:
        connection.close()

    legacy_conversations = {key: value for key, value in conversations.items() if value.get('legacy')}
    mismatch_sessions = 0
    mismatch_messages = 0
    role_counts: dict[str, int] = {}
    attachment_refs = 0
    attachment_missing = 0
    artifacts_ok = 0
    artifacts_failed = 0
    summaries_declared = 0
    for sid, old_session in sessions.items():
        conversation = conversations.get(sid)
        if conversation is None or not conversation.get('legacy') or not conversation.get('read_only'):
            mismatch_sessions += 1
            failures.append({'session_id': sid, 'reason': 'legacy_conversation_missing_or_not_read_only'})
            continue
        if str(conversation.get('material_sid') or '') != sid:
            mismatch_sessions += 1
            failures.append({'session_id': sid, 'reason': 'material_sid_mismatch'})
        meta = json.loads(conversation.get('meta_json') or '{}')
        summaries_declared += len(meta.get('legacy_summaries') or [])
        old_messages = messages.get(sid, [])
        new_messages = transcripts.get(sid, [])
        if len(old_messages) != len(new_messages):
            mismatch_messages += 1
            failures.append(
                {
                    'session_id': sid,
                    'reason': 'message_count_mismatch',
                    'old': len(old_messages),
                    'new': len(new_messages),
                }
            )
            continue
        for old_message, new_message in zip(old_messages, new_messages):
            role = str(old_message.get('role') or 'user')
            role_counts[role] = role_counts.get(role, 0) + 1
            if (
                str(new_message.get('role')) != role
                or int(new_message.get('seq')) != int(old_message.get('seq'))
                or str(new_message.get('content') or '') != _truncate(old_message.get('content'))
                or new_message.get('item_type') != 'message'
            ):
                mismatch_messages += 1
                failures.append(
                    {
                        'session_id': sid,
                        'seq': int(old_message.get('seq')),
                        'reason': 'message_content_or_seq_mismatch',
                    }
                )
                break
            refs = json.loads(new_message.get('attachment_refs_json') or '[]')
            for ref in refs:
                if not isinstance(ref, dict):
                    continue
                attachment_refs += 1
                artifact_id = str(ref.get('artifact_id') or '')
                if not artifact_id:
                    if ref.get('missing'):
                        attachment_missing += 1
                    else:
                        artifacts_failed += 1
                        failures.append({'session_id': sid, 'reason': 'attachment_without_artifact_id'})
                    continue
                try:
                    _record, data = service.read_bytes(artifact_id)
                except Exception as exc:  # noqa: BLE001
                    artifacts_failed += 1
                    failures.append(
                        {
                            'session_id': sid,
                            'artifact_id': artifact_id,
                            'reason': f'artifact_unreadable:{type(exc).__name__}',
                        }
                    )
                else:
                    if ref.get('sha256') and hashlib.sha256(data).hexdigest() != ref['sha256']:
                        artifacts_failed += 1
                        failures.append({'session_id': sid, 'reason': 'attachment_sha_mismatch'})
                    else:
                        artifacts_ok += 1
    return {
        'old_sessions': len(sessions),
        'old_messages': sum(len(items) for items in messages.values()),
        'old_attachments': len(attachments),
        'product_legacy_conversations': len(legacy_conversations),
        'product_legacy_messages': sum(
            len(items) for sid, items in transcripts.items() if sid in sessions
        ),
        'mismatch_sessions': mismatch_sessions,
        'mismatch_messages': mismatch_messages,
        'roles': role_counts,
        'legacy_summary_records_in_meta': summaries_declared,
        'attachment_refs': attachment_refs,
        'attachment_refs_missing': attachment_missing,
        'attachment_artifacts_ok': artifacts_ok,
        'attachment_artifacts_failed': artifacts_failed,
    }


def _compare_material_items(
    old_items: list[dict[str, Any]],
    new_items: list[dict[str, Any]],
    *,
    conversation_id: str,
    service,
    failures: list[dict[str, Any]],
) -> tuple[int, int]:
    old_by_id = {str(item.get('id')): item for item in old_items if isinstance(item, dict)}
    new_by_id = {str(item.get('id')): item for item in new_items if isinstance(item, dict)}
    checked = 0
    artifacts = 0
    if set(old_by_id) != set(new_by_id):
        failures.append({'conversation_id': conversation_id, 'reason': 'material_item_ids_mismatch'})
    for item_id, old_item in old_by_id.items():
        new_item = new_by_id.get(item_id)
        if new_item is None:
            failures.append({'conversation_id': conversation_id, 'material_id': item_id, 'reason': 'missing'})
            continue
        checked += 1
        for key in ('name', 'kind', 'enabled', 'sha', 'chars'):
            if old_item.get(key) != new_item.get(key):
                failures.append(
                    {
                        'conversation_id': conversation_id,
                        'material_id': item_id,
                        'reason': f'field_mismatch:{key}',
                    }
                )
        if old_item.get('chunks') != new_item.get('chunks'):
            failures.append(
                {
                    'conversation_id': conversation_id,
                    'material_id': item_id,
                    'reason': 'chunks_mismatch',
                }
            )
        artifact_id = str(new_item.get('artifact_id') or '')
        if not artifact_id:
            failures.append(
                {
                    'conversation_id': conversation_id,
                    'material_id': item_id,
                    'reason': 'artifact_id_missing',
                }
            )
            continue
        try:
            _record, data = service.read_bytes(artifact_id)
        except Exception as exc:  # noqa: BLE001
            failures.append(
                {
                    'conversation_id': conversation_id,
                    'material_id': item_id,
                    'reason': f'artifact_unreadable:{type(exc).__name__}',
                }
            )
            continue
        old_path = str(old_item.get('path') or '')
        if old_path and not old_path.startswith('artifact://') and os.path.isfile(old_path):
            if hashlib.sha256(data).hexdigest() != _sha256_file(Path(old_path)):
                failures.append(
                    {
                        'conversation_id': conversation_id,
                        'material_id': item_id,
                        'reason': 'artifact_bytes_mismatch',
                    }
                )
        else:
            chunks = '\n'.join(str(chunk) for chunk in (old_item.get('chunks') or []))
            text_path = str(old_item.get('text_path') or '')
            expected_text = (
                Path(text_path).read_text(encoding='utf-8', errors='replace')
                if text_path and os.path.isfile(text_path)
                else chunks
            )
            try:
                actual_text = data.decode('utf-8')
            except UnicodeDecodeError:
                actual_text = ''
            if expected_text and actual_text != expected_text:
                failures.append(
                    {
                        'conversation_id': conversation_id,
                        'material_id': item_id,
                        'reason': 'artifact_text_mismatch',
                    }
                )
        artifacts += 1
    return checked, artifacts


def _check_materials(
    legacy_root: Path,
    product_root: Path,
    service,
    failures: list[dict[str, Any]],
    report: dict[str, Any],
) -> dict[str, Any]:
    old_root = legacy_root / 'data' / 'agent_materials'
    new_root = product_root / 'materials'
    old_indexes = sorted(old_root.glob('*/index.json'))
    new_indexes = sorted(new_root.glob('*/index.json'))
    old_sids = {path.parent.name for path in old_indexes}
    new_sids = {path.parent.name for path in new_indexes}
    if old_sids != new_sids:
        failures.append(
            {
                'reason': 'material_index_set_mismatch',
                'old': sorted(old_sids),
                'new': sorted(new_sids),
            }
        )
    sources = 0
    migrated = 0
    artifacts = 0
    for index_path in old_indexes:
        sid = index_path.parent.name
        old_payload = _read_json(index_path)
        new_payload = _read_json(new_root / sid / 'index.json')
        old_items = old_payload.get('items') if isinstance(old_payload, dict) else []
        new_items = new_payload.get('items') if isinstance(new_payload, dict) else []
        if not isinstance(old_items, list):
            old_items = []
        if not isinstance(new_items, list):
            new_items = []
        sources += len(old_items)
        checked, artifact_count = _compare_material_items(
            old_items,
            new_items,
            conversation_id=sid,
            service=service,
            failures=failures,
        )
        migrated += checked
        artifacts += artifact_count
    old_manifest = _file_manifest(old_root)
    before_manifest = report.get('source_manifest') or {}
    if old_manifest != before_manifest:
        failures.append({'reason': 'old_material_directory_changed'})
    if report.get('old_unchanged') is not True:
        failures.append({'reason': 'migration_report_old_unchanged_is_false'})
    return {
        'source_items': sources,
        'migrated_items': migrated,
        'material_artifacts_ok': artifacts,
        'old_directory_manifest': old_manifest,
        'old_directory_matches_report': old_manifest == before_manifest,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='检查第 14 步会话/资料/附件迁移对照')
    parser.add_argument('--legacy-root', default=os.environ.get('KB_ROOT') or '')
    parser.add_argument('--product-data-root', default=os.environ.get('LANGBOT_DATA_ROOT') or '')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    legacy_root = Path(args.legacy_root).expanduser().resolve()
    product_root = Path(args.product_data_root).expanduser().resolve()
    failures: list[dict[str, Any]] = []
    result: dict[str, Any] = {'ok': False, 'failures': failures, 'checks': {}}
    try:
        from langbot.pkg.product.files import ProductFileService

        snapshot = product_root / 'legacy' / 'agent.db.snapshot'
        product_db = product_root / 'langbot.db'
        sessions_report = _read_json(product_root / 'legacy' / 'sessions-report.json')
        materials_report = _read_json(product_root / 'legacy' / 'materials-report.json')
        env = dict(os.environ)
        env['KB_PROFILE'] = 'prod'
        service = ProductFileService(root=product_root, env=env)
        result['checks']['sessions'] = _check_sessions(product_db, snapshot, service, failures)
        result['checks']['materials'] = _check_materials(
            legacy_root, product_root, service, failures, materials_report
        )
        result['reports'] = {
            'sessions': {
                'source_counts': sessions_report.get('source_counts'),
                'imported': sessions_report.get('imported'),
                'skipped': sessions_report.get('skipped'),
                'product_counts': sessions_report.get('product_counts'),
                'failures': len(sessions_report.get('failures') or []),
                'source_changed_during_migration': sessions_report.get(
                    'source_changed_during_migration'
                ),
            },
            'materials': {
                'items': materials_report.get('items'),
                'failures': len(materials_report.get('failures') or []),
                'mismatches': len(materials_report.get('mismatches') or []),
                'old_unchanged': materials_report.get('old_unchanged'),
            },
        }
        if sessions_report.get('source_changed_during_migration'):
            failures.append({'reason': 'legacy_agent_db_changed_during_migration'})
        result['ok'] = not failures
    except Exception as exc:  # noqa: BLE001
        failures.append({'reason': f'{type(exc).__name__}: {exc}'})
        result['ok'] = False
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        checks = result.get('checks') or {}
        session_checks = checks.get('sessions') or {}
        material_checks = checks.get('materials') or {}
        print(
            'V8 {status}: sessions {old_sessions}/{old_messages} -> product '
            '{product_legacy_conversations}/{product_legacy_messages}; '
            'materials {source_items} -> {migrated_items}; failures={failures}'.format(
                status='PASS' if result['ok'] else 'FAIL',
                old_sessions=session_checks.get('old_sessions'),
                old_messages=session_checks.get('old_messages'),
                product_legacy_conversations=session_checks.get('product_legacy_conversations'),
                product_legacy_messages=session_checks.get('product_legacy_messages'),
                source_items=material_checks.get('source_items'),
                migrated_items=material_checks.get('migrated_items'),
                failures=len(failures),
            )
        )
        for failure in failures[:20]:
            print(' -', json.dumps(failure, ensure_ascii=False)[:300])
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
