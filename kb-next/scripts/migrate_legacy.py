#!/usr/bin/env python3
"""旧知识中枢配置 → 产品 LangBot 实体的迁移入口（第 13 步先实现 models）。

用法::

    python scripts/migrate_legacy.py models --legacy-root /path/to/rag-stack \
        --product-data-root /path/to/rag-stack/data/product

密钥从旧 ``models.json`` + ``.models_secret`` 在进程内还原，只写入产品模型表；
输出只打印 UUID 与“key 已设置”，不打印密钥。迁移完成会生成旧 worker 的
``models.json`` / ``ai.model`` 单向兼容投影并记录哈希。
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import hashlib
import json
import mimetypes
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'src') not in sys.path:
    sys.path.insert(0, str(ROOT / 'src'))

PROVIDER_NAME = 'knowledgehub-deepseek'
DEFAULT_MODEL = 'deepseek-v4-flash'
REQUESTER = 'deepseek-chat-completions'


class MigrationError(RuntimeError):
    pass


def _legacy_deepseek(legacy_root: Path) -> dict[str, Any]:
    path = legacy_root / 'data' / 'config' / 'models.json'
    if not path.is_file():
        raise MigrationError(f'旧模型配置不存在：{path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise MigrationError(f'旧模型配置无法解析：{exc}') from exc
    providers = data.get('providers') if isinstance(data, dict) else None
    if not isinstance(providers, dict) or not providers:
        raise MigrationError('旧模型配置没有 provider')
    chosen_key = ''
    chosen: dict[str, Any] = {}
    for key, value in providers.items():
        if not isinstance(value, dict):
            continue
        kind = str(value.get('type') or '').lower()
        name = str(value.get('name') or '').lower()
        base = str(value.get('baseUrl') or value.get('base_url') or '').lower()
        if 'deepseek' in kind or 'deepseek' in name or 'api.deepseek.com' in base or 'deepseek' in str(key).lower():
            chosen_key, chosen = str(key), value
            break
    if not chosen:
        raise MigrationError('旧模型配置没有 DeepSeek provider')
    models = chosen.get('models') if isinstance(chosen.get('models'), list) else []
    names = [str(item) for item in models if str(item)]
    if DEFAULT_MODEL in names:
        model_name = DEFAULT_MODEL
    elif names:
        model_name = names[0]
    else:
        model_name = DEFAULT_MODEL
    api_key_enc = str(chosen.get('apiKeyEnc') or '')
    if not api_key_enc:
        raise MigrationError('旧 DeepSeek provider 没有 apiKeyEnc')
    return {
        'legacy_key': chosen_key,
        'model_name': model_name or DEFAULT_MODEL,
        'base_url': str(chosen.get('baseUrl') or chosen.get('base_url') or 'https://api.deepseek.com').rstrip('/'),
        'api_key_enc': api_key_enc,
    }


def _decrypt_key(legacy_root: Path, token: str) -> str:
    from langbot.pkg.product.settings.legacy_projection import decrypt_legacy_key

    key = decrypt_legacy_key(legacy_root, token)
    if not key:
        raise MigrationError('旧 DeepSeek 密钥无法解密或为空')
    return key


async def _migrate_models(
    legacy_root: Path,
    product_root: Path,
    *,
    force_default: bool = False,
    force_key: bool = False,
) -> dict[str, Any]:
    from langbot.pkg.product.settings.generator import write_generated_config
    from langbot.pkg.product.settings.legacy_projection import render_legacy_worker_config

    legacy_root = legacy_root.expanduser().resolve()
    product_root = product_root.expanduser().resolve()
    legacy = _legacy_deepseek(legacy_root)
    product_root.mkdir(parents=True, exist_ok=True)
    os.environ['LANGBOT_DATA_ROOT'] = str(product_root)
    os.environ['KB_ROOT'] = str(legacy_root)
    os.environ.setdefault('KB_DATA_DIR', str(legacy_root / 'data'))
    os.environ.setdefault('KB_SOURCES_DIR', str(legacy_root / 'sources'))
    os.environ.setdefault('KB_OUTPUT_DIR', str(legacy_root / 'outputs'))
    os.environ.setdefault('PLUGIN__ENABLE', 'false')
    os.environ.setdefault('BOX__ENABLED', 'false')
    write_generated_config(data_root=product_root)
    previous_cwd = os.getcwd()
    os.chdir(legacy_root)
    ap = None
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        webchat = ap.product_web_chat
        context = await webchat._request_context()

        api_key = _decrypt_key(legacy_root, legacy['api_key_enc'])
        providers = await ap.provider_service.get_providers(context, include_secret=False)
        provider = next(
            (row for row in providers if str(row.get('name') or '') == PROVIDER_NAME),
            None,
        )
        provider_uuid = str(provider.get('uuid') or '') if provider else ''
        provider_created = False
        provider_updated = False
        key_set = True
        key_matches_legacy = True
        if not provider_uuid:
            provider_uuid = await ap.provider_service.create_provider(
                context,
                {
                    'name': PROVIDER_NAME,
                    'requester': REQUESTER,
                    'base_url': legacy['base_url'],
                    'api_keys': [api_key],
                },
            )
            provider_created = True
        else:
            # 迁移不重复创建。已有 provider 要保证 requester/baseUrl/密钥有效，
            # 不能把“已有 provider”直接当成“密钥已正确设置”。
            try:
                current = await ap.provider_service.get_provider(
                    context, provider_uuid, include_secret=True
                )
            except Exception as exc:  # noqa: BLE001 - 已有密钥无法解密必须明确失败
                raise MigrationError(
                    f'已有 provider 密钥无法解密，未改动配置：{type(exc).__name__}'
                ) from exc
            if current is None:
                raise MigrationError('迁移目标 provider 在创建后消失')
            updates: dict[str, Any] = {}
            if str(current.get('requester') or '') != REQUESTER:
                updates['requester'] = REQUESTER
            if str(current.get('base_url') or '') != legacy['base_url']:
                updates['base_url'] = legacy['base_url']
            current_keys = [
                str(item)
                for item in (current.get('api_keys') or [])
                if isinstance(item, str) and item.strip()
            ]
            key_matches_legacy = api_key in current_keys
            if not current_keys:
                updates['api_keys'] = [api_key]
                key_matches_legacy = True
            elif force_key and not key_matches_legacy:
                updates['api_keys'] = [api_key]
                key_matches_legacy = True
            if updates:
                await ap.provider_service.update_provider(context, provider_uuid, updates)
                provider_updated = True
            # 重新读取确认（不回显密钥）。
            verified = await ap.provider_service.get_provider(
                context, provider_uuid, include_secret=True
            )
            verified_keys = [
                str(item)
                for item in ((verified or {}).get('api_keys') or [])
                if isinstance(item, str) and item.strip()
            ]
            if not verified_keys:
                raise MigrationError('provider 密钥为空且补写失败')
            key_set = True

        models = await ap.llm_model_service.get_llm_models(context, include_secret=False)
        model = next(
            (
                row
                for row in models
                if str(row.get('provider_uuid') or '') == provider_uuid
                and str(row.get('name') or '') == legacy['model_name']
            ),
            None,
        )
        model_uuid = str(model.get('uuid') or '') if model else ''
        model_created = False
        if not model_uuid:
            model_uuid = await ap.llm_model_service.create_llm_model(
                context,
                {
                    'name': legacy['model_name'],
                    'provider_uuid': provider_uuid,
                    'abilities': ['func_call', 'reasoning'],
                    'extra_args': {},
                },
                auto_set_to_default_pipeline=False,
            )
            model_created = True

        current_default = await ap.llm_model_service.get_default_model(context)
        default_changed = False
        if force_default or not current_default:
            await ap.llm_model_service.set_default_model(context, model_uuid)
            default_changed = True
        default_uuid = await ap.llm_model_service.get_default_model(context)

        bindings = await ap.product_models.bind_unset_targets(model_uuid)
        projection = await ap.product_model_sync.after_change('models.migrate')
        if projection is None:
            projection = await asyncio.to_thread(
                render_legacy_worker_config,
                product_data_root=product_root,
                legacy_root=legacy_root,
            )
        return {
            'ok': True,
            'provider': {
                'uuid': provider_uuid,
                'name': PROVIDER_NAME,
                'created': provider_created,
                'updated': provider_updated,
                'key_set': key_set,
                'key_matches_legacy': key_matches_legacy,
            },
            'model': {
                'uuid': model_uuid,
                'name': legacy['model_name'],
                'created': model_created,
            },
            'default_model_uuid': str(default_uuid or ''),
            'default_changed': bool(default_changed),
            'bindings': bindings,
            'projection': {
                'ok': bool(projection.get('ok')) if isinstance(projection, dict) else False,
                'projection_sha256': (
                    projection.get('projection_sha256') if isinstance(projection, dict) else ''
                ),
                'default_model': (
                    projection.get('default_model') if isinstance(projection, dict) else ''
                ),
            },
        }
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001 - 关闭失败不改写迁移结果
                pass
        os.chdir(previous_cwd)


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


def _sqlite_backup(source: Path, target: Path) -> None:
    """用 SQLite backup API 生成一致性快照（含 WAL 中尚未 checkpoint 的数据）。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_target = target.with_name(target.name + '.tmp')
    try:
        temp_target.unlink()
    except FileNotFoundError:
        pass
    try:
        with sqlite3.connect(f'file:{source}?mode=ro', uri=True) as src:
            with sqlite3.connect(str(temp_target)) as dst:
                src.backup(dst)
    except sqlite3.Error:
        # 只读连接无法读取 WAL 时，把 db/wal/shm 复制到临时目录再备份；
        # 仍然不写旧目录中的任何文件。
        with tempfile.TemporaryDirectory(prefix='kb-legacy-db-') as temp_dir:
            copy = Path(temp_dir) / 'agent.db'
            shutil.copy2(source, copy)
            for suffix in ('-wal', '-shm'):
                sidecar = source.with_name(source.name + suffix)
                if sidecar.is_file():
                    shutil.copy2(sidecar, copy.with_name(copy.name + suffix))
            with sqlite3.connect(str(copy)) as src:
                with sqlite3.connect(str(temp_target)) as dst:
                    src.backup(dst)
    os.replace(temp_target, target)


def _prepare_migration_env(legacy_root: Path, product_root: Path) -> None:
    os.environ['LANGBOT_DATA_ROOT'] = str(product_root)
    os.environ['KB_ROOT'] = str(legacy_root)
    os.environ.setdefault('KB_DATA_DIR', str(legacy_root / 'data'))
    os.environ.setdefault('KB_SOURCES_DIR', str(legacy_root / 'sources'))
    os.environ.setdefault('KB_OUTPUT_DIR', str(legacy_root / 'outputs'))
    os.environ['KB_MATERIALS_DIR'] = str(product_root / 'materials')
    os.environ.setdefault('PLUGIN__ENABLE', 'false')
    os.environ.setdefault('BOX__ENABLED', 'false')


def _migration_file_service(product_root: Path):
    from langbot.pkg.product.files import ProductFileService

    # 迁移命令的目标根是显式参数，允许指向生产 data/product；仅迁移命令
    # 自身使用该 profile，运行服务仍按 KB_PROFILE 的常规保护执行。
    env = dict(os.environ)
    env['KB_PROFILE'] = 'prod'
    return ProductFileService(root=product_root, env=env)


def _write_json_file(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix='.migrate-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write('\n')
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _material_text(item: dict[str, Any]) -> str:
    text_path = str(item.get('text_path') or '')
    if text_path and os.path.isfile(text_path):
        return Path(text_path).read_text(encoding='utf-8', errors='replace')
    return '\n'.join(str(chunk) for chunk in (item.get('chunks') or []))


def _archive_text(raw_path: str, text: str) -> bool:
    return bool(raw_path) and not raw_path.startswith('artifact://') and os.path.isfile(raw_path)


def _migrate_one_material(
    service,
    item: dict[str, Any],
    *,
    conversation_id: str,
    new_text_path: Path | None,
    failures: list[dict[str, Any]],
    mismatches: list[dict[str, Any]],
    old_root: Path,
) -> dict[str, Any] | None:
    name = str(item.get('name') or '未命名')
    text = _material_text(item)
    raw_path = str(item.get('path') or '')
    data: bytes | None = None
    if _archive_text(raw_path, text):
        data = Path(raw_path).read_bytes()
        mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    elif text:
        data = text.encode('utf-8')
        mime = 'text/plain'
    else:
        failures.append(
            {
                'conversation_id': conversation_id,
                'name': name,
                'reason': 'no_file_and_no_text',
            }
        )
        return None

    digest = hashlib.sha256(data).hexdigest()
    existed = service.find_any_by_slot(
        name,
        digest,
        conversation_id=conversation_id,
        role='material',
    )
    if existed is not None and existed.get('content_ref'):
        rec = existed
    else:
        rec = service.put_bytes(
            name,
            data,
            conversation_id=conversation_id,
            role='material',
            mime_type=mime,
        )
    new_item = dict(item)
    new_item.pop('path', None)
    new_item['artifact_id'] = rec['artifact_id']
    new_item['path'] = f"artifact://{rec['artifact_id']}"
    new_item['mime'] = rec.get('mime_type') or mime
    if raw_path and not _archive_text(raw_path, text):
        new_item['missing_original_file'] = True
        failures.append(
            {
                'conversation_id': conversation_id,
                'name': name,
                'reason': 'original_file_missing_used_text',
            }
        )
    old_sha = str(item.get('sha') or '')
    if text and old_sha:
        actual = hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]
        if actual != old_sha:
            mismatches.append(
                {
                    'conversation_id': conversation_id,
                    'name': name,
                    'expected_sha': old_sha,
                    'actual_sha': actual,
                }
            )
    if new_text_path is not None:
        new_text_path.parent.mkdir(parents=True, exist_ok=True)
        new_text_path.write_text(text, encoding='utf-8')
        new_item['text_path'] = str(new_text_path)
    return new_item


def _migrate_materials(legacy_root: Path, product_root: Path) -> dict[str, Any]:
    old_root = legacy_root / 'data' / 'agent_materials'
    if not old_root.is_dir():
        raise MigrationError(f'旧资料目录不存在：{old_root}')
    product_root.mkdir(parents=True, exist_ok=True)
    _prepare_migration_env(legacy_root, product_root)
    before = _file_manifest(old_root)
    service = _migration_file_service(product_root)
    new_root = product_root / 'materials'
    new_root.mkdir(parents=True, exist_ok=True)
    failures: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    source_items = 0
    new_items = 0
    imported_artifacts = 0
    seen_artifacts: set[str] = set()
    session_indexes = []
    for index_path in sorted(old_root.glob('*/index.json')):
        if index_path.parent.name == 'archive':
            continue
        session_indexes.append(index_path)

    for index_path in session_indexes:
        sid = index_path.parent.name
        payload = json.loads(index_path.read_text(encoding='utf-8'))
        items = payload.get('items') if isinstance(payload, dict) else None
        if not isinstance(items, list):
            failures.append({'conversation_id': sid, 'name': '', 'reason': 'invalid_index'})
            continue
        migrated = []
        for item in items:
            if not isinstance(item, dict):
                failures.append({'conversation_id': sid, 'name': '', 'reason': 'invalid_item'})
                continue
            source_items += 1
            try:
                converted = _migrate_one_material(
                    service,
                    item,
                    conversation_id=sid,
                    new_text_path=None,
                    failures=failures,
                    mismatches=mismatches,
                    old_root=old_root,
                )
            except Exception as exc:  # noqa: BLE001 - 单项资料失败不终止整批
                failures.append(
                    {
                        'conversation_id': sid,
                        'name': str(item.get('name') or ''),
                        'reason': f'material_import_failed:{type(exc).__name__}',
                    }
                )
                continue
            if converted is None:
                continue
            migrated.append(converted)
            artifact_id = str(converted.get('artifact_id') or '')
            if artifact_id and artifact_id not in seen_artifacts:
                seen_artifacts.add(artifact_id)
                imported_artifacts += 1
        new_payload = dict(payload)
        new_payload['items'] = migrated
        new_payload['sid'] = sid
        target = new_root / sid / 'index.json'
        _write_json_file(target, new_payload)
        new_items += len(migrated)

    archive_old = old_root / 'archive' / 'index.json'
    archive_items = 0
    if archive_old.is_file():
        payload = json.loads(archive_old.read_text(encoding='utf-8'))
        items = payload.get('items') if isinstance(payload, dict) else None
        if isinstance(items, list):
            migrated_archive = []
            new_archive = new_root / 'archive'
            new_texts = new_archive / 'texts'
            for item in items:
                if not isinstance(item, dict):
                    continue
                source_items += 1
                aid = str(item.get('id') or item.get('artifact_id') or 'item')
                try:
                    converted = _migrate_one_material(
                        service,
                        item,
                        conversation_id='archive',
                        new_text_path=new_texts / f'{aid}.txt',
                        failures=failures,
                        mismatches=mismatches,
                        old_root=old_root,
                    )
                except Exception as exc:  # noqa: BLE001
                    failures.append(
                        {
                            'conversation_id': 'archive',
                            'name': str(item.get('name') or ''),
                            'reason': f'material_import_failed:{type(exc).__name__}',
                        }
                    )
                    continue
                if converted is None:
                    continue
                migrated_archive.append(converted)
                artifact_id = str(converted.get('artifact_id') or '')
                if artifact_id and artifact_id not in seen_artifacts:
                    seen_artifacts.add(artifact_id)
                    imported_artifacts += 1
            new_payload = dict(payload)
            new_payload['items'] = migrated_archive
            _write_json_file(new_archive / 'index.json', new_payload)
            archive_items = len(migrated_archive)
            new_items += archive_items

    after = _file_manifest(old_root)
    result = {
        'ok': not failures,
        'command': 'materials',
        'source': str(old_root),
        'target': str(new_root),
        'source_manifest': before,
        'old_unchanged': before == after,
        'items': {
            'source': source_items,
            'new': new_items,
            'archive': archive_items,
            'artifacts': imported_artifacts,
        },
        'failures': failures,
        'mismatches': mismatches,
    }
    _write_json_file(product_root / 'legacy' / 'materials-report.json', result)
    return result


def _source_for_channel(channel: str) -> str:
    value = str(channel or '').strip().lower()
    if value in {'web', 'wechat', 'wecom', 'feishu'}:
        return value
    return 'legacy'


def _epoch_to_utc(value: Any) -> datetime.datetime:
    try:
        return datetime.datetime.fromtimestamp(int(value), tz=datetime.timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OSError):
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _truncate_content(value: Any, limit: int = 4000) -> str:
    text = str(value or '')
    if len(text) > limit:
        return text[: limit - 3] + '...'
    return text


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _resolve_legacy_attachment(legacy_root: Path, raw_path: str) -> Path | None:
    if not raw_path:
        return None
    candidates = [Path(raw_path)]
    base = os.path.basename(raw_path)
    if base:
        for directory in (
            legacy_root / 'data' / 'agent' / 'im_inbox',
            legacy_root / 'data' / 'agent' / 'attachments',
        ):
            candidates.append(directory / base)
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate.resolve()
        except OSError:
            continue
    return None


class _LegacyAttachmentImporter:
    def __init__(self, service, legacy_root: Path) -> None:
        self.service = service
        self.legacy_root = legacy_root
        self.cache: dict[tuple[str, str], dict[str, Any]] = {}
        self.failures: list[dict[str, Any]] = []
        self.imported = 0
        self.cached_artifacts: set[str] = set()

    def refs(self, conversation_id: str, raw_items: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_items, list):
            return []
        out: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or os.path.basename(str(item.get('path') or '')) or '附件')
            kind = str(item.get('kind') or 'file')
            raw_path = str(item.get('path') or '')
            size = _safe_int(item.get('size'))
            resolved = _resolve_legacy_attachment(self.legacy_root, raw_path)
            if resolved is None:
                out.append(
                    {
                        'artifact_id': '',
                        'name': name,
                        'kind': kind,
                        'size': size,
                        'missing': True,
                    }
                )
                self.failures.append(
                    {
                        'conversation_id': conversation_id,
                        'name': name,
                        'reason': 'attachment_missing',
                    }
                )
                continue
            key = (conversation_id, str(resolved))
            cached = self.cache.get(key)
            if cached is None:
                try:
                    data = resolved.read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    existed = self.service.find_any_by_slot(
                        name,
                        digest,
                        conversation_id=conversation_id,
                        role='attachment',
                    )
                    if existed is None or not existed.get('content_ref'):
                        rec = self.service.put_bytes(
                            name,
                            data,
                            conversation_id=conversation_id,
                            role='attachment',
                            mime_type=mimetypes.guess_type(name)[0] or None,
                        )
                        created = True
                    else:
                        rec = existed
                        created = False
                    cached = {
                        'artifact_id': rec['artifact_id'],
                        'name': name,
                        'kind': kind,
                        'size': len(data),
                        'mime_type': rec.get('mime_type') or '',
                        'sha256': rec.get('sha256') or '',
                    }
                except Exception as exc:  # noqa: BLE001 - 单个附件失败不终止整批迁移
                    out.append(
                        {
                            'artifact_id': '',
                            'name': name,
                            'kind': kind,
                            'size': size,
                            'missing': True,
                        }
                    )
                    self.failures.append(
                        {
                            'conversation_id': conversation_id,
                            'name': name,
                            'reason': f'attachment_import_failed:{type(exc).__name__}',
                        }
                    )
                    continue
                self.cache[key] = cached
                if created and cached['artifact_id'] not in self.cached_artifacts:
                    self.cached_artifacts.add(cached['artifact_id'])
                    self.imported += 1
            out.append(dict(cached))
        return out


async def _migrate_sessions(legacy_root: Path, product_root: Path) -> dict[str, Any]:
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from langbot.pkg.entity.persistence.product import ProductConversation
    from langbot.pkg.entity.persistence.transcript import Transcript
    from langbot.pkg.product.settings.generator import write_generated_config

    legacy_root = legacy_root.expanduser().resolve()
    product_root = product_root.expanduser().resolve()
    source_db = legacy_root / 'data' / 'agent' / 'agent.db'
    if not source_db.is_file():
        raise MigrationError(f'旧 Agent 数据库不存在：{source_db}')
    snapshot = product_root / 'legacy' / 'agent.db.snapshot'
    product_root.mkdir(parents=True, exist_ok=True)
    source_before = _sha256_file(source_db)
    _sqlite_backup(source_db, snapshot)
    _prepare_migration_env(legacy_root, product_root)
    write_generated_config(data_root=product_root)

    connection = sqlite3.connect(f'file:{snapshot}?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        sessions = [dict(row) for row in connection.execute('SELECT * FROM sessions ORDER BY created_at, id')]
        summaries_by_session: dict[str, list[dict[str, Any]]] = {}
        for row in connection.execute('SELECT * FROM summaries ORDER BY to_seq, id'):
            summaries_by_session.setdefault(str(row['session_id']), []).append(
                {
                    'from_seq': row['from_seq'],
                    'to_seq': row['to_seq'],
                    'summary': row['summary'],
                    'created_at': row['created_at'],
                }
            )
        attachment_rows = [dict(row) for row in connection.execute('SELECT * FROM attachments')]
    finally:
        connection.close()

    previous_cwd = os.getcwd()
    os.chdir(legacy_root)
    ap = None
    try:
        from langbot.pkg.core import boot

        ap = await boot.make_app(asyncio.get_running_loop())
        webchat = ap.product_web_chat
        execution = await webchat._execution_context()
        workspace_uuid = str(execution.workspace_uuid)
        service = _migration_file_service(product_root)
        importer = _LegacyAttachmentImporter(service, legacy_root)
        engine = ap.persistence_mgr.get_db_engine()
        maker = async_sessionmaker(engine, expire_on_commit=False)
        source_message_count = 0
        created_sessions = 0
        created_messages = 0
        skipped_sessions = 0
        skipped_messages = 0
        failures: list[dict[str, Any]] = []
        with sqlite3.connect(f'file:{snapshot}?mode=ro', uri=True) as reader:
            reader.row_factory = sqlite3.Row
            message_rows = [dict(row) for row in reader.execute('SELECT * FROM messages ORDER BY session_id, seq, id')]
        messages_by_session: dict[str, list[dict[str, Any]]] = {}
        for row in message_rows:
            messages_by_session.setdefault(str(row['session_id']), []).append(row)
            source_message_count += 1

        async with maker() as session:
            for old_session in sessions:
                sid = str(old_session['id'])
                old_messages = messages_by_session.get(sid, [])
                conversation_uuid = sid
                existing = (
                    await session.execute(
                        select(ProductConversation).where(ProductConversation.uuid == conversation_uuid)
                    )
                ).scalar_one_or_none()
                if existing is not None and not existing.legacy:
                    failures.append(
                        {
                            'session_id': sid,
                            'reason': 'session_id_conflicts_with_new_conversation',
                        }
                    )
                    continue
                if existing is None:
                    meta = {
                        'legacy_channel': old_session.get('channel') or '',
                        'legacy_user_id': old_session.get('user_id') or '',
                        'legacy_kb_cursor': int(old_session.get('kb_cursor') or 0),
                        'legacy_summaries': summaries_by_session.get(sid, []),
                    }
                    session.add(
                        ProductConversation(
                            uuid=conversation_uuid,
                            workspace_uuid=workspace_uuid,
                            title=_truncate_content(old_session.get('title') or '旧会话', 80),
                            kind='chat',
                            source=_source_for_channel(str(old_session.get('channel') or '')),
                            agent_uuid=None,
                            model_uuid=None,
                            material_sid=sid,
                            legacy=True,
                            read_only=True,
                            archived=bool(old_session.get('archived')),
                            created_at=_epoch_to_utc(old_session.get('created_at')),
                            updated_at=_epoch_to_utc(old_session.get('updated_at')),
                            meta_json=json.dumps(meta, ensure_ascii=False),
                        )
                    )
                    await session.flush()
                    created_sessions += 1
                else:
                    skipped_sessions += 1

                existing_ids = set(
                    (
                        await session.execute(
                            select(Transcript.transcript_id).where(
                                Transcript.conversation_id == conversation_uuid
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for old_message in old_messages:
                    seq = int(old_message.get('seq') or 0)
                    transcript_id = f'legacy:{sid}:{seq}'
                    if transcript_id in existing_ids:
                        skipped_messages += 1
                        continue
                    try:
                        raw_attachments = json.loads(old_message.get('attachments') or '[]')
                    except json.JSONDecodeError:
                        raw_attachments = []
                    refs = importer.refs(sid, raw_attachments)
                    try:
                        tool_calls = json.loads(old_message.get('tool_calls') or 'null')
                    except json.JSONDecodeError:
                        tool_calls = None
                    full_content = {
                        'role': old_message.get('role') or 'user',
                        'content': old_message.get('content') or '',
                        'tokens': int(old_message.get('tokens') or 0),
                        'created_at': int(old_message.get('created_at') or 0),
                        'legacy': True,
                    }
                    if tool_calls is not None:
                        full_content['tool_calls'] = tool_calls
                    if old_message.get('tool_call_id'):
                        full_content['tool_call_id'] = old_message['tool_call_id']
                    if refs:
                        full_content['attachments'] = refs
                    session.add(
                        Transcript(
                            transcript_id=transcript_id,
                            event_id=transcript_id,
                            bot_id=None,
                            workspace_id=workspace_uuid,
                            conversation_id=conversation_uuid,
                            thread_id=None,
                            role=str(old_message.get('role') or 'user'),
                            item_type='message',
                            content=_truncate_content(old_message.get('content')),
                            content_json=json.dumps(full_content, ensure_ascii=False),
                            attachment_refs_json=json.dumps(refs, ensure_ascii=False) if refs else None,
                            seq=seq,
                            run_id=None,
                            runner_id=None,
                            created_at=_epoch_to_utc(old_message.get('created_at')),
                            metadata_json=json.dumps({'legacy': True}, ensure_ascii=False),
                        )
                    )
                    created_messages += 1
                await session.commit()

            # attachments 表里未被消息引用的旧附件也要登记 artifact 或报缺失。
            for row in attachment_rows:
                importer.refs(
                    str(row.get('session_id') or ''),
                    [
                        {
                            'kind': row.get('kind'),
                            'name': row.get('name'),
                            'path': row.get('path'),
                            'size': row.get('size'),
                        }
                    ],
                )
            await session.commit()
            legacy_ids = [str(item['id']) for item in sessions]
            imported_conversations = await session.scalar(
                select(func.count())
                .select_from(ProductConversation)
                .where(ProductConversation.legacy.is_(True))
            )
            imported_messages = await session.scalar(
                select(func.count())
                .select_from(Transcript)
                .where(Transcript.conversation_id.in_(legacy_ids))
            )
            legacy_read_only = await session.scalar(
                select(func.count())
                .select_from(ProductConversation)
                .where(ProductConversation.legacy.is_(True), ProductConversation.read_only.is_(True))
            )

        source_after = _sha256_file(source_db)
        result = {
            'ok': not failures,
            'command': 'sessions',
            'snapshot': str(snapshot),
            'snapshot_sha256': _sha256_file(snapshot),
            'source_sha256_before': source_before,
            'source_sha256_after': source_after,
            'source_changed_during_migration': source_before != source_after,
            'source_counts': {
                'sessions': len(sessions),
                'messages': source_message_count,
                'attachments': len(attachment_rows),
                'summaries': sum(len(value) for value in summaries_by_session.values()),
            },
            'imported': {
                'sessions_created': created_sessions,
                'messages_created': created_messages,
                'attachments': importer.imported,
            },
            'skipped': {
                'sessions': skipped_sessions,
                'messages': skipped_messages,
            },
            'product_counts': {
                'legacy_conversations': int(imported_conversations or 0),
                'legacy_read_only': int(legacy_read_only or 0),
                'legacy_messages': int(imported_messages or 0),
            },
            'failures': failures + importer.failures,
        }
        _write_json_file(product_root / 'legacy' / 'sessions-report.json', result)
        return result
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
            except Exception:  # noqa: BLE001
                pass
        os.chdir(previous_cwd)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='旧知识中枢数据迁移（产品 LangBot）')
    sub = parser.add_subparsers(dest='command', required=True)
    models = sub.add_parser('models', help='迁移旧 models.json 的 DeepSeek provider/模型')
    models.add_argument('--legacy-root', default=os.environ.get('KB_ROOT') or '')
    models.add_argument('--product-data-root', default=os.environ.get('LANGBOT_DATA_ROOT') or '')
    models.add_argument('--force-default', action='store_true', help='把工作区默认改回导入模型')
    models.add_argument('--force-key', action='store_true', help='用旧模型配置的 Key 覆盖已有 provider Key')
    models.add_argument('--json', action='store_true')
    sessions = sub.add_parser('sessions', help='只读导入旧 agent.db 的会话与消息')
    sessions.add_argument('--legacy-root', default=os.environ.get('KB_ROOT') or '')
    sessions.add_argument('--product-data-root', default=os.environ.get('LANGBOT_DATA_ROOT') or '')
    sessions.add_argument('--json', action='store_true')
    materials = sub.add_parser('materials', help='迁移旧会话资料到新产品资料根与 artifact 存储')
    materials.add_argument('--legacy-root', default=os.environ.get('KB_ROOT') or '')
    materials.add_argument('--product-data-root', default=os.environ.get('LANGBOT_DATA_ROOT') or '')
    materials.add_argument('--json', action='store_true')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    legacy_root = Path(args.legacy_root).expanduser() if args.legacy_root else None
    if legacy_root is None:
        print('FAIL: 需要 --legacy-root 或 KB_ROOT', file=sys.stderr)
        return 2
    product_root = (
        Path(args.product_data_root).expanduser()
        if args.product_data_root
        else legacy_root / 'data' / 'product'
    )
    original_stdout = sys.stdout
    if args.json:
        # LangBot 的启动日志也写 stdout；JSON 模式下定向到 stderr，保证 stdout 只有 JSON。
        sys.stdout = sys.stderr
    try:
        if args.command == 'models':
            result = asyncio.run(
                _migrate_models(
                    legacy_root,
                    product_root,
                    force_default=bool(args.force_default),
                    force_key=bool(args.force_key),
                )
            )
        elif args.command == 'sessions':
            result = asyncio.run(_migrate_sessions(legacy_root, product_root))
        else:
            result = _migrate_materials(legacy_root, product_root)
    except MigrationError as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - 不打印堆栈中可能出现的请求内容
        print(f'FAIL: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 1
    finally:
        sys.stdout = original_stdout
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == 'sessions':
        print(
            'OK: 会话来源 {source_sessions}/{source_messages}，导入 {created_sessions}/{created_messages}，'
            '跳过 {skipped_sessions}/{skipped_messages}，产品库 {product_conversations}/{product_messages}，'
            '失败 {failures}'.format(
                source_sessions=result['source_counts']['sessions'],
                source_messages=result['source_counts']['messages'],
                created_sessions=result['imported']['sessions_created'],
                created_messages=result['imported']['messages_created'],
                skipped_sessions=result['skipped']['sessions'],
                skipped_messages=result['skipped']['messages'],
                product_conversations=result['product_counts']['legacy_conversations'],
                product_messages=result['product_counts']['legacy_messages'],
                failures=len(result['failures']),
            )
        )
    elif args.command == 'materials':
        print(
            'OK: 资料来源 {source} 项，迁移 {new} 项（档案 {archive}），产物 {artifacts}，失败 {failures}，'
            '旧目录未改={old_unchanged}'.format(
                source=result['items']['source'],
                new=result['items']['new'],
                archive=result['items']['archive'],
                artifacts=result['items']['artifacts'],
                failures=len(result['failures']),
                old_unchanged=result['old_unchanged'],
            )
        )
    else:
        key_state = '与旧配置一致' if result['provider'].get('key_matches_legacy') else '已设置但与旧配置不同'
        if not result['provider'].get('key_matches_legacy'):
            print('WARN: 已有 provider 密钥与旧配置不同；如需覆盖请加 --force-key', file=sys.stderr)
        print(
            'OK: 已迁移 provider={uuid} model={model} key={key}；默认={default}；'
            '绑定 chat_agent={chat} writing_roles={writing}；投影={sha}'.format(
                uuid=result['provider']['uuid'],
                model=result['model']['name'],
                key=key_state,
                default=result['default_model_uuid'],
                chat=result['bindings'].get('chat_agent'),
                writing=result['bindings'].get('writing_roles'),
                sha=str(result['projection'].get('projection_sha256') or '')[:16],
            )
        )
    if isinstance(result.get('failures'), list) and result['failures'] and not args.json:
        print('WARN: 有未迁移项，见失败清单；旧数据未删除', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
