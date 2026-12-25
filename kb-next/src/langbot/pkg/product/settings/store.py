"""product_settings 的白名单读写（字段归属矩阵的唯一写入口）。"""

from __future__ import annotations

import asyncio
import datetime
import json
from typing import Any

import sqlalchemy

from ...entity.persistence.product import ProductSchemaMeta, ProductSetting
from .schema import PRODUCT_SETTING_KEYS


class ProductSettingsError(ValueError):
    """设置键不在白名单或值不合法。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _parse_json(value: Any, key: str) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise ProductSettingsError('invalid_value', f'{key} 不是合法 JSON') from exc
    return value


def validate_setting(key: str, value: Any) -> Any:
    """校验并归一化一个白名单键；None 表示恢复默认（删除行）。"""
    if key not in PRODUCT_SETTING_KEYS:
        raise ProductSettingsError('unknown_setting', f'不允许的设置键：{key}')
    if value is None:
        return None
    meta = PRODUCT_SETTING_KEYS[key]
    kind = meta['type']
    if key in ('outbound_allowlist_json', 'inbound_allowlist_json'):
        value = _parse_json(value, key)
        if not isinstance(value, dict):
            raise ProductSettingsError('invalid_value', f'{key} 必须是对象')
        normalized: dict[str, list[str]] = {}
        for platform, peers in value.items():
            if not isinstance(platform, str) or not platform.strip():
                raise ProductSettingsError('invalid_value', '白名单平台名必须是非空字符串')
            if isinstance(peers, str):
                peers = [peers]
            if not isinstance(peers, list) or any(not isinstance(item, str) for item in peers):
                raise ProductSettingsError('invalid_value', f'{key}.{platform} 必须是字符串数组')
            normalized[platform.strip()] = [item.strip() for item in peers if item.strip()]
        return normalized
    if key == 'feature_flags_json':
        value = _parse_json(value, key)
        if not isinstance(value, dict):
            raise ProductSettingsError('invalid_value', f'{key} 必须是对象')
        if any(not isinstance(flag, bool) for flag in value.values()):
            raise ProductSettingsError('invalid_value', f'{key} 的值必须是布尔')
        return {str(flag): bool(enabled) for flag, enabled in value.items()}
    if key == 'writing_tool_grants_json':
        value = _parse_json(value, key)
        if not isinstance(value, dict):
            raise ProductSettingsError('invalid_value', f'{key} 必须是对象')
        normalized_grants: dict[str, list[str]] = {}
        for raw_plugin, raw_tools in value.items():
            plugin_id = str(raw_plugin or '').strip()
            if not plugin_id or '/' not in plugin_id:
                raise ProductSettingsError(
                    'invalid_value', f'{key} 的插件 id 必须是 author/name'
                )
            if not isinstance(raw_tools, list) or not raw_tools:
                raise ProductSettingsError(
                    'invalid_value', f'{key}.{plugin_id} 必须是非空工具名数组'
                )
            tools: list[str] = []
            for tool in raw_tools:
                if not isinstance(tool, str) or not tool.strip():
                    raise ProductSettingsError(
                        'invalid_value', f'{key}.{plugin_id} 的工具名必须是非空字符串'
                    )
                tools.append(tool.strip())
            normalized_grants[plugin_id] = sorted(set(tools))
        return normalized_grants
    if kind == 'string':
        if not isinstance(value, str):
            raise ProductSettingsError('invalid_value', f'{key} 必须是字符串')
        value = value.strip()
        if not 1 <= len(value) <= 64 or '\n' in value or '\r' in value:
            raise ProductSettingsError('invalid_value', f'{key} 长度必须为 1..64 且不能换行')
        return value
    if kind == 'integer':
        if isinstance(value, bool) or not isinstance(value, int):
            raise ProductSettingsError('invalid_value', f'{key} 必须是整数')
        minimum = int(meta.get('minimum', -(2**31)))
        maximum = int(meta.get('maximum', 2**31 - 1))
        if not minimum <= value <= maximum:
            raise ProductSettingsError('invalid_value', f'{key} 必须在 {minimum}..{maximum}')
        return value
    raise ProductSettingsError('invalid_value', f'{key} 的类型未定义')


def normalize_values(values: Any, *, partial: bool = True) -> dict[str, Any]:
    if not isinstance(values, dict) or not values:
        raise ProductSettingsError('invalid_request', '请求必须是包含设置键的对象')
    if not partial:
        missing = set(PRODUCT_SETTING_KEYS) - set(values)
        if missing:
            raise ProductSettingsError('missing_setting', f'缺少设置键：{", ".join(sorted(missing))}')
    normalized: dict[str, Any] = {}
    for key, value in values.items():
        normalized[str(key)] = validate_setting(str(key), value)
    return normalized


def default_values() -> dict[str, Any]:
    return {key: meta['default'] for key, meta in PRODUCT_SETTING_KEYS.items()}


class ProductSettingsStore:
    """Async access to product_settings; only this class writes the table."""

    def __init__(self, ap) -> None:
        self.ap = ap
        # A-45：设置/白名单的读改写必须串行，避免两个并发写互相覆盖。
        self._write_lock = asyncio.Lock()

    async def values(self) -> dict[str, Any]:
        result = await self.ap.persistence_mgr.execute_async(sqlalchemy.select(ProductSetting))
        rows = result.all()
        values = default_values()
        for row in rows:
            if row.key not in PRODUCT_SETTING_KEYS:
                continue
            try:
                values[row.key] = json.loads(row.value_json)
            except (TypeError, json.JSONDecodeError):
                continue
        return values

    async def raw_rows(self) -> list[dict[str, Any]]:
        result = await self.ap.persistence_mgr.execute_async(sqlalchemy.select(ProductSetting))
        rows = result.all()
        return [
            {
                'key': row.key,
                'value': _safe_json(row.value_json),
                'updated_at': row.updated_at.isoformat() if row.updated_at else None,
                'updated_by': row.updated_by,
            }
            for row in rows
            if row.key in PRODUCT_SETTING_KEYS
        ]

    async def write(self, values: dict[str, Any], *, updated_by: str = 'local-service') -> dict[str, Any]:
        normalized = normalize_values(values)
        async with self._write_lock:
            return await self._write_locked(normalized, updated_by=updated_by)

    async def update(
        self,
        key: str,
        updater,
        *,
        updated_by: str = 'local-service',
    ) -> dict[str, Any]:
        """Atomic read-modify-write of one whitelisted key (A-45).

        ``updater(current_value)`` runs while the write lock is held, so two
        concurrent callers (e.g. adding two channel senders) cannot overwrite
        each other's changes.
        """
        if key not in PRODUCT_SETTING_KEYS:
            raise ProductSettingsError('unknown_setting', f'不允许的设置键：{key}')
        async with self._write_lock:
            current = (await self.values()).get(key)
            normalized = normalize_values({key: updater(current)})
            return await self._write_locked(normalized, updated_by=updated_by)

    async def _write_locked(
        self, normalized: dict[str, Any], *, updated_by: str = 'local-service'
    ) -> dict[str, Any]:
        now = _utcnow()
        for key, value in normalized.items():
            if value is None:
                await self.ap.persistence_mgr.execute_async(
                    sqlalchemy.delete(ProductSetting).where(ProductSetting.key == key)
                )
                continue
            value_json = json.dumps(value, ensure_ascii=False, sort_keys=True)
            existing = await self.ap.persistence_mgr.execute_async(
                sqlalchemy.select(ProductSetting).where(ProductSetting.key == key)
            )
            if existing.first() is None:
                await self.ap.persistence_mgr.execute_async(
                    sqlalchemy.insert(ProductSetting).values(
                        key=key,
                        value_json=value_json,
                        updated_at=now,
                        updated_by=updated_by,
                        description=PRODUCT_SETTING_KEYS[key]['description'],
                    )
                )
            else:
                await self.ap.persistence_mgr.execute_async(
                    sqlalchemy.update(ProductSetting)
                    .where(ProductSetting.key == key)
                    .values(
                        value_json=value_json,
                        updated_at=now,
                        updated_by=updated_by,
                        description=PRODUCT_SETTING_KEYS[key]['description'],
                    )
                )
        logger = getattr(self.ap, 'logger', None)
        if logger is not None:
            logger.info(
                'product_settings.write keys=%s by=%s',
                ','.join(sorted(normalized)),
                updated_by,
            )
        return await self.values()

    async def set_meta(self, key: str, value_json: str | dict[str, Any]) -> None:
        payload = value_json if isinstance(value_json, str) else json.dumps(value_json, ensure_ascii=False)
        now = _utcnow()
        async with self._write_lock:
            existing = await self.ap.persistence_mgr.execute_async(
                sqlalchemy.select(ProductSchemaMeta).where(ProductSchemaMeta.key == key)
            )
            if existing.first() is None:
                await self.ap.persistence_mgr.execute_async(
                    sqlalchemy.insert(ProductSchemaMeta).values(key=key, value_json=payload, updated_at=now)
                )
            else:
                await self.ap.persistence_mgr.execute_async(
                    sqlalchemy.update(ProductSchemaMeta)
                    .where(ProductSchemaMeta.key == key)
                    .values(value_json=payload, updated_at=now)
                )

    async def meta(self) -> dict[str, Any]:
        result = await self.ap.persistence_mgr.execute_async(sqlalchemy.select(ProductSchemaMeta))
        return {row.key: _safe_json(row.value_json) for row in result.all()}


def _safe_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value
