"""产品设置 API（字段归属矩阵的产品入口）。

第 12B 步先交付 ``/api/product/settings/schema`` 与 ``/api/product/settings/policy``；
模型、对话助手、渠道、流程、扩展五节的写服务在第 13/17 步接上，但六个设置节的
数据契约已由 :mod:`...settings.schema` 固定。
"""

from __future__ import annotations

from quart import jsonify, request

from .audit import record as audit_record
from .generator import write_generated_config
from .schema import FIELD_OWNERSHIP_VERSION, PRODUCT_SETTING_KEYS
from .store import ProductSettingsError, ProductSettingsStore

ROUTE_EXTENSION = 'product_settings_routes'


def _store(ap) -> ProductSettingsStore:
    store = getattr(ap, 'product_settings', None)
    if store is None:
        store = ProductSettingsStore(ap)
        ap.product_settings = store
    return store


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/product/settings/schema')
    async def product_settings_schema():
        from .schema import public_schema

        store = _store(ap)
        try:
            meta = await store.meta()
        except Exception:  # noqa: BLE001 - schema is read-only and must stay available
            meta = {}
        return jsonify({'ok': True, 'schema': public_schema(), 'meta': meta})

    @app.get('/api/product/settings/policy')
    async def product_settings_policy_get():
        store = _store(ap)
        try:
            values = await store.values()
            rows = await store.raw_rows()
        except Exception:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('Product settings read failed')
            return jsonify({'ok': False, 'error': 'settings_unavailable', 'message': '设置存储暂不可用'}), 500
        return jsonify(
            {
                'ok': True,
                'values': values,
                'updated': rows,
                'allowed_keys': sorted(PRODUCT_SETTING_KEYS),
            }
        )

    async def _put_policy():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({'ok': False, 'error': 'invalid_request', 'message': '请求体必须是对象'}), 400
        values = body.get('values') if isinstance(body.get('values'), dict) else body
        if 'values' in values and len(values) == 1:
            values = values['values']
        store = _store(ap)
        try:
            result = await store.write(values, updated_by='local-service')
            generated = write_generated_config()
        except ProductSettingsError as exc:
            return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)}), 400
        except Exception:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('Product settings write failed')
            return jsonify({'ok': False, 'error': 'settings_write_failed', 'message': '设置保存失败'}), 500
        try:
            audit_record(ap, action='policy.update', object_id='policy', fields=sorted(values.keys()))
        except Exception:  # noqa: BLE001 - 审计失败不阻断保存
            pass
        if hasattr(ap, 'product_name'):
            ap.product_name = result.get('product_name', '知识中枢')
        return jsonify(
            {
                'ok': True,
                'values': result,
                # 不回传绝对路径（手册 4.8 边界）；只回传生成物身份与哈希。
                'generated': {'artifact': 'config.yaml', 'sha256': generated['sha256']},
                # 六节中只有不可热改的字段需要重启；policy 节当前全部即时/下次 run。
                'effect': {
                    'outbound_allowlist_json': 'immediate',
                    'inbound_allowlist_json': 'immediate',
                    'feature_flags_json': 'immediate',
                    'product_name': 'restart',
                    'run_timeout_seconds': 'next_run',
                    'max_audit_rounds': 'next_run',
                },
                'schema_version': FIELD_OWNERSHIP_VERSION,
            }
        )

    app.add_url_rule('/api/product/settings/policy', view_func=_put_policy, methods=['PUT', 'POST'])
