"""LangBot 模型设置 → 旧知识维护 worker 的单向兼容投影。

旧 worker 在第三步迁移前继续运行，只读 ``data/config/models.json`` 与
``data/config/system.json`` 的 ``ai.model``。本模块从产品库 ``langbot.db`` 的
``model_providers`` / ``llm_models`` / ``workspace_metadata`` 读取权威设置，
生成旧格式投影；密钥只以旧版 ``enc:v1:...`` 形式落盘，绝不打印。

投影是只读生成物：手工修改 ``models.json`` / ``system.json`` 不会回写产品设置；
下次调用本模块会重新覆盖。
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import yaml

from ...utils.workspace_secret import decrypt_keys_with_secret, is_encrypted
from .generator import data_root_path

LEGACY_CONFIG_DIR = Path('data/config')
MODELS_FILENAME = 'models.json'
SECRET_FILENAME = '.models_secret'
SYSTEM_FILENAME = 'system.json'
PROVIDER_REQUESTER_PREFIX = '-chat-completions'


class LegacyProjectionError(RuntimeError):
    pass


def _utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


def _secret_at(config_dir: Path) -> bytes:
    path = config_dir / SECRET_FILENAME
    if path.is_file():
        raw = path.read_text(encoding='utf-8').strip()
        try:
            data = bytes.fromhex(raw)
            if len(data) >= 32:
                return data
        except ValueError:
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    data = os.urandom(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(data.hex())
    return data


def _legacy_secret(legacy_root: Path) -> bytes:
    return _secret_at(legacy_root / LEGACY_CONFIG_DIR)


def _keystream(secret: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hashlib.sha256(secret + nonce + counter.to_bytes(8, 'big')).digest()
        counter += 1
    return bytes(out[:length])


def _encrypt_key_at(config_dir: Path, plain: str) -> str:
    if not plain:
        return ''
    secret = _secret_at(config_dir)
    data = plain.encode('utf-8')
    # 确定性 nonce：同一产品设置重复投影得到同一哈希；旧 worker 的解密格式不变。
    nonce = hmac.new(secret, b'knowledge-hub-legacy-v1' + data, hashlib.sha256).digest()[:16]
    stream = _keystream(secret, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(secret, nonce + ciphertext, hashlib.sha256).digest()[:16]
    return 'enc:v1:' + base64.urlsafe_b64encode(nonce + tag + ciphertext).decode('ascii')


def encrypt_legacy_key(legacy_root: Path, plain: str) -> str:
    return _encrypt_key_at(legacy_root / LEGACY_CONFIG_DIR, plain)


def _decrypt_key_at(config_dir: Path, token: str) -> str:
    if not token:
        return ''
    if not token.startswith('enc:v1:'):
        return token
    try:
        raw = base64.urlsafe_b64decode(token[7:].encode('ascii'))
        nonce, tag, ciphertext = raw[:16], raw[16:32], raw[32:]
        secret = _secret_at(config_dir)
        want = hmac.new(secret, nonce + ciphertext, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, want):
            return ''
        stream = _keystream(secret, nonce, len(ciphertext))
        return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode('utf-8')
    except Exception:
        return ''


def decrypt_legacy_key(legacy_root: Path, token: str) -> str:
    return _decrypt_key_at(legacy_root / LEGACY_CONFIG_DIR, token)


def _atomic_write(path: Path, text: str) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return text.encode('utf-8')


def _first_key(api_keys: Any) -> str:
    if isinstance(api_keys, str):
        try:
            api_keys = json.loads(api_keys)
        except json.JSONDecodeError:
            return api_keys.strip()
    if isinstance(api_keys, dict):
        api_keys = [api_keys]
    if isinstance(api_keys, list):
        for item in api_keys:
            if isinstance(item, str) and item.strip():
                return item.strip()
            if isinstance(item, dict):
                for candidate in item.values():
                    if isinstance(candidate, str) and candidate.strip():
                        return candidate.strip()
    return ''


def _legacy_type(requester: str) -> str:
    value = str(requester or '').strip()
    if value.endswith(PROVIDER_REQUESTER_PREFIX):
        value = value[: -len(PROVIDER_REQUESTER_PREFIX)]
    return value or 'openai'


def _read_database(db: Path) -> dict[str, Any]:
    if not db.is_file():
        raise LegacyProjectionError(f'产品数据库不存在：{db}')
    with sqlite3.connect(str(db), timeout=5) as conn:
        tables = {
            row[0]
            for row in conn.execute("select name from sqlite_master where type='table'")
        }
        if not {'model_providers', 'llm_models'}.issubset(tables):
            raise LegacyProjectionError('产品库缺少 model_providers/llm_models 表')
        provider_columns = {row[1] for row in conn.execute('pragma table_info(model_providers)')}
        fields = ['uuid', 'name', 'requester', 'base_url', 'api_keys']
        if 'workspace_uuid' in provider_columns:
            fields.append('workspace_uuid')
        providers = [
            dict(zip(fields, row))
            for row in conn.execute(f'select {", ".join(fields)} from model_providers')
        ]
        models = [
            dict(zip(('uuid', 'provider_uuid', 'name', 'prefered_ranking'), row))
            for row in conn.execute('select uuid, provider_uuid, name, prefered_ranking from llm_models')
        ]
        updated_at = ''
        for table in ('model_providers', 'llm_models'):
            columns = {row[1] for row in conn.execute(f'pragma table_info({table})')}
            if 'updated_at' in columns:
                row = conn.execute(f'select max(updated_at) from {table}').fetchone()
                if row and row[0] is not None:
                    updated_at = max(updated_at, str(row[0]))
        starred = ''
        if 'workspace_metadata' in tables:
            row = conn.execute(
                "select value from workspace_metadata where key = 'starred_llm_model' and value != '' limit 1"
            ).fetchone()
            starred = str(row[0] or '') if row else ''
    secret = ''
    config_path = db.with_name('config.yaml')
    if config_path.is_file():
        try:
            loaded_config = yaml.safe_load(config_path.read_text(encoding='utf-8'))
            secret = str(
                ((loaded_config or {}).get('system') or {}).get('jwt', {}).get('secret') or ''
            )
        except (OSError, yaml.YAMLError):
            secret = ''
    return {
        'providers': providers,
        'models': models,
        'starred': starred,
        'updated_at': updated_at,
        'secret': secret,
    }


def build_projection(
    legacy_root: Path | None,
    db: Path,
    existing_models: dict[str, Any] | None = None,
    *,
    config_dir: Path | None = None,
) -> tuple[dict[str, Any], str]:
    if config_dir is None:
        if legacy_root is None:
            raise LegacyProjectionError('缺少旧 worker 配置目录')
        config_dir = legacy_root / LEGACY_CONFIG_DIR
    data = _read_database(db)
    providers = data['providers']
    models = data['models']
    if not providers or not models:
        raise LegacyProjectionError('产品模型设置尚为空，拒绝覆盖旧 worker 配置')
    by_provider: dict[str, list[dict[str, Any]]] = {}
    for model in models:
        by_provider.setdefault(model['provider_uuid'], []).append(model)
    old_providers: dict[str, Any] = {}
    used_keys: set[str] = set()
    for provider in providers:
        provider_models = by_provider.get(provider['uuid']) or []
        if not provider_models:
            continue
        legacy_type = _legacy_type(provider['requester'])
        key = legacy_type
        if key in used_keys:
            key = f"{legacy_type}-{provider['uuid'][:8]}"
        used_keys.add(key)
        ordered = sorted(
            provider_models,
            key=lambda item: (-int(item.get('prefered_ranking') or 0), str(item.get('name') or '')),
        )
        raw_key = _first_key(provider['api_keys'])
        plain_key = raw_key
        if is_encrypted(raw_key):
            workspace_uuid = str(provider.get('workspace_uuid') or '')
            secret = str(data.get('secret') or '')
            if not workspace_uuid or not secret:
                raise LegacyProjectionError('无法解密产品模型密钥：缺少工作区或实例密钥')
            try:
                plain_key = _first_key(
                    decrypt_keys_with_secret(secret, workspace_uuid, [raw_key])
                )
            except Exception as exc:  # noqa: BLE001 - 保留上一个有效投影
                raise LegacyProjectionError('无法解密产品模型密钥') from exc
        existing_provider = {}
        if isinstance(existing_models, dict):
            existing_provider = (existing_models.get('providers') or {}).get(key) or {}
        old_enc = str(existing_provider.get('apiKeyEnc') or '') if isinstance(existing_provider, dict) else ''
        if plain_key and old_enc and _decrypt_key_at(config_dir, old_enc) == plain_key:
            api_key_enc = old_enc
        else:
            api_key_enc = _encrypt_key_at(config_dir, plain_key)
        old_providers[key] = {
            'name': str(provider['name'] or legacy_type),
            'type': legacy_type,
            'enabled': True,
            'baseUrl': str(provider['base_url'] or ''),
            'apiKeyRef': '',
            'models': [str(item['name']) for item in ordered],
            'apiKeyEnc': api_key_enc,
        }
    if not old_providers:
        raise LegacyProjectionError('没有可投影的 LLM provider')
    all_model_names = [name for provider in old_providers.values() for name in provider['models']]
    starred = str(data['starred'] or '')
    # workspace_metadata.starred_llm_model 存的是模型 UUID，不是名称。
    by_uuid = {str(item['uuid']): str(item['name']) for item in models}
    if starred in by_uuid:
        default_model = by_uuid[starred]
    elif starred in all_model_names:
        default_model = starred
    else:
        default_model = all_model_names[0]
    models_json = {
        'version': 1,
        'providers': old_providers,
        'updatedAt': data['updated_at'],
    }
    return models_json, default_model


def _update_system_ai(
    legacy_root: Path | None,
    default_model: str,
    *,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    if config_dir is None:
        if legacy_root is None:
            raise LegacyProjectionError('缺少旧 worker 配置目录')
        config_dir = legacy_root / LEGACY_CONFIG_DIR
    path = config_dir / SYSTEM_FILENAME
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError) as exc:
            raise LegacyProjectionError(f'旧 worker system.json 无法解析：{exc}') from exc
    ai = data.get('ai')
    if not isinstance(ai, dict):
        ai = {}
    ai['model'] = default_model
    data['ai'] = ai
    return data


def _record_meta(db: Path, key: str, value: str) -> None:
    try:
        with sqlite3.connect(str(db), timeout=5) as conn:
            table = conn.execute(
                "select name from sqlite_master where type='table' and name='product_schema_meta'"
            ).fetchone()
            if not table:
                return
            conn.execute(
                'insert into product_schema_meta(key, value_json, updated_at) values(?, ?, ?) '
                'on conflict(key) do update set value_json=excluded.value_json, updated_at=excluded.updated_at',
                (key, value, datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(' ')),
            )
            conn.commit()
    except sqlite3.Error:
        return


def _default_config_dir() -> Path:
    """不传 legacy_root 时，写到旧 worker 实际读取的配置目录。

    S-616 之后数据目录可以是知识根的 ``系统数据``，不再是 ``KB_ROOT/data``。
    仍兼容旧布局（KB_DATA_DIR 未设时回退 ``KB_ROOT/data/config``）。
    """
    for name in ('KB_DATA_DIR', 'KB_DATA_ROOT', 'RAG_DATA_DIR'):
        value = (os.environ.get(name) or '').strip()
        if value:
            return Path(value).expanduser().resolve() / 'config'
    return Path(os.environ.get('KB_ROOT') or '.').resolve() / LEGACY_CONFIG_DIR


def render_legacy_worker_config(
    *,
    product_data_root: Path | str | None = None,
    legacy_root: Path | str | None = None,
    record_meta: bool = True,
) -> dict[str, Any]:
    root = data_root_path(product_data_root)
    if legacy_root:
        legacy = Path(legacy_root).expanduser().resolve()
        config_dir = legacy / LEGACY_CONFIG_DIR
    else:
        legacy = None
        config_dir = _default_config_dir()
    db = root / 'langbot.db'
    existing_models: dict[str, Any] | None = None
    existing_path = config_dir / MODELS_FILENAME
    if existing_path.is_file():
        try:
            loaded = json.loads(existing_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                existing_models = loaded
        except (OSError, json.JSONDecodeError):
            existing_models = None
    models_json, default_model = build_projection(
        legacy, db, existing_models, config_dir=config_dir
    )
    system_json = _update_system_ai(legacy, default_model, config_dir=config_dir)
    models_bytes = _atomic_write(
        config_dir / MODELS_FILENAME,
        json.dumps(models_json, ensure_ascii=False, indent=2) + '\n',
    )
    system_bytes = _atomic_write(
        config_dir / SYSTEM_FILENAME,
        json.dumps(system_json, ensure_ascii=False, indent=2) + '\n',
    )
    models_hash = hashlib.sha256(models_bytes).hexdigest()
    system_hash = hashlib.sha256(system_bytes).hexdigest()
    combined = hashlib.sha256(models_bytes + b'\n' + system_bytes).hexdigest()
    if record_meta:
        _record_meta(db, 'legacy_worker_models_sha256', models_hash)
        _record_meta(db, 'legacy_worker_ai_model_sha256', system_hash)
        _record_meta(db, 'legacy_worker_projection_sha256', combined)
        _record_meta(db, 'legacy_worker_default_model', default_model)
    return {
        'models_path': str(config_dir / MODELS_FILENAME),
        'system_path': str(config_dir / SYSTEM_FILENAME),
        'models_sha256': models_hash,
        'system_sha256': system_hash,
        'projection_sha256': combined,
        'default_model': default_model,
        'provider_count': len(models_json['providers']),
        'model_count': sum(len(item['models']) for item in models_json['providers'].values()),
    }
