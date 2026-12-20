"""Encrypt model provider API keys at rest with the Workspace encryption key.

LangBot's model provider table stores ``api_keys`` as a JSON array. The product
fork keeps the same shape but wraps every value as ``wsec:v1:<fernet token>``
derived from the instance JWT secret + Workspace UUID. Reads accept legacy
plaintext values so existing databases keep working until the next write.

Purpose string is pinned; changing it makes existing ciphertext unreadable.
"""

from __future__ import annotations

from typing import Any

from .workspace_cipher import cipher

KEY_PREFIX = 'wsec:v1:'
PURPOSE = b'model_provider_api_keys'


class SecretStoreError(RuntimeError):
    pass


def _as_values(api_keys: Any) -> list[str]:
    if api_keys is None:
        return []
    if isinstance(api_keys, str):
        return [api_keys] if api_keys else []
    if isinstance(api_keys, dict):
        return [str(value) for value in api_keys.values() if isinstance(value, str) and value]
    if isinstance(api_keys, (list, tuple)):
        values: list[str] = []
        for item in api_keys:
            if isinstance(item, str) and item:
                values.append(item)
            elif isinstance(item, dict):
                values.extend(str(value) for value in item.values() if isinstance(value, str) and value)
        return values
    return []


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(KEY_PREFIX)


def encrypt_keys(ap, workspace_uuid: str, api_keys: Any) -> list[str]:
    values = _as_values(api_keys)
    if not values:
        return []
    box = cipher(ap, workspace_uuid, PURPOSE)
    result: list[str] = []
    for value in values:
        if is_encrypted(value):
            result.append(value)
        else:
            result.append(KEY_PREFIX + box.encrypt(value.encode('utf-8')).decode('ascii'))
    return result


def decrypt_keys(ap, workspace_uuid: str, api_keys: Any) -> list[str]:
    values = _as_values(api_keys)
    encrypted = [value for value in values if is_encrypted(value)]
    if not encrypted:
        return values
    box = cipher(ap, workspace_uuid, PURPOSE)
    result: list[str] = []
    for value in values:
        if not is_encrypted(value):
            # Preserve legacy plaintext entries during the migration window.
            result.append(value)
            continue
        try:
            result.append(box.decrypt(value[len(KEY_PREFIX):].encode('ascii')).decode('utf-8'))
        except Exception as exc:  # noqa: BLE001
            raise SecretStoreError('模型 provider 密钥无法解密') from exc
    return result


def decrypt_keys_with_secret(secret: str, workspace_uuid: str, api_keys: Any) -> list[str]:
    from types import SimpleNamespace

    ap = SimpleNamespace(
        instance_config=SimpleNamespace(data={'system': {'jwt': {'secret': secret}}})
    )
    return decrypt_keys(ap, workspace_uuid, api_keys)
