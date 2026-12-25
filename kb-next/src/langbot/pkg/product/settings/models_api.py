"""产品设置 API：模型 provider / 模型 / 工作区默认模型。

第 13 步先交付可被设置页（第 17A 步）复用的后端；页面在第 17A 步接入。
所有响应不回显密钥，所有写入走 LangBot 服务，不在产品设置表存第二份模型。
"""

from __future__ import annotations

from quart import jsonify, request

from ..models import (
    ProductModelError,
    ProductModelNotFound,
    ProductModelService,
)
from .audit import record as audit_record

ROUTE_EXTENSION = 'product_model_settings_routes'


def _audit(ap, action: str, object_id: str = '', fields=()) -> None:
    try:
        audit_record(ap, action=action, object_id=object_id, fields=fields)
    except Exception:  # noqa: BLE001 - 审计失败不阻断保存
        pass


def _service(ap) -> ProductModelService:
    service = getattr(ap, 'product_models', None)
    if service is None:
        service = ProductModelService(ap)
        ap.product_models = service
    return service


def _error(exc: Exception):
    if isinstance(exc, ProductModelNotFound):
        return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 404
    if isinstance(exc, (ProductModelError, ValueError)):
        return jsonify({'ok': False, 'error': 'invalid_request', 'message': str(exc)[:300]}), 400
    return None


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    async def _body() -> dict:
        body = await request.get_json(silent=True)
        return body if isinstance(body, dict) else {}

    @app.get('/api/product/settings/models/providers')
    async def product_model_providers_get():
        try:
            rows = await _service(ap).list_providers()
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'models_unavailable', 'message': '模型服务暂不可用'}), 503
        return jsonify({'ok': True, 'providers': rows})

    @app.get('/api/product/settings/models/provider-catalog')
    async def product_model_provider_catalog():
        try:
            rows = await _service(ap).provider_catalog()
        except Exception:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('读取服务商目录失败')
            return jsonify({'ok': False, 'error': 'model_catalog_failed', 'message': '读取服务商列表失败'}), 503
        return jsonify({'ok': True, 'providers': rows})

    @app.post('/api/product/settings/models/providers')
    async def product_model_providers_post():
        body = await _body()
        try:
            row = await _service(ap).create_provider(body)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('创建模型 provider 失败')
            return jsonify({'ok': False, 'error': 'provider_create_failed', 'message': 'provider 创建失败'}), 500
        _audit(ap, 'model.provider.create', str(row.get('uuid') or ''), ['name', 'requester', 'base_url', 'api_keys'])
        return jsonify({'ok': True, 'provider': row}), 201

    @app.put('/api/product/settings/models/providers/<provider_uuid>')
    async def product_model_providers_put(provider_uuid: str):
        body = await _body()
        try:
            row = await _service(ap).update_provider(provider_uuid, body)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'provider_update_failed', 'message': 'provider 保存失败'}), 500
        _audit(ap, 'model.provider.update', provider_uuid, ['name', 'requester', 'base_url', 'api_keys'])
        return jsonify({'ok': True, 'provider': row})

    @app.delete('/api/product/settings/models/providers/<provider_uuid>')
    async def product_model_providers_delete(provider_uuid: str):
        try:
            await _service(ap).delete_provider(provider_uuid)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'provider_delete_failed', 'message': 'provider 删除失败'}), 500
        _audit(ap, 'model.provider.delete', provider_uuid, [])
        return jsonify({'ok': True})

    @app.get('/api/product/settings/models/providers/<provider_uuid>/scan-models')
    async def product_model_provider_scan(provider_uuid: str):
        try:
            rows = await _service(ap).scan_provider_models(provider_uuid)
        except ProductModelNotFound as exc:
            return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 404
        except (ProductModelError, ValueError):
            return jsonify(
                {
                    'ok': False,
                    'error': 'model_scan_failed',
                    'message': '读取可用模型失败，请检查 API Key、接口地址与网络后重试',
                }
            ), 400
        except Exception:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('读取服务商可用模型失败')
            return jsonify(
                {
                    'ok': False,
                    'error': 'model_scan_failed',
                    'message': '读取可用模型失败，请稍后重试或手动添加模型名称',
                }
            ), 502
        return jsonify({'ok': True, 'models': rows})

    @app.post('/api/product/settings/models/providers/<provider_uuid>/import-models')
    async def product_model_provider_import(provider_uuid: str):
        body = await _body()
        names = body.get('names')
        if not isinstance(names, list):
            return jsonify({'ok': False, 'error': 'invalid_request', 'message': 'names 必须是模型名称列表'}), 400
        try:
            result = await _service(ap).import_provider_models(provider_uuid, names)
        except ProductModelNotFound as exc:
            return jsonify({'ok': False, 'error': exc.code, 'message': str(exc)[:300]}), 404
        except (ProductModelError, ValueError) as exc:
            return jsonify({'ok': False, 'error': 'invalid_request', 'message': str(exc)[:300]}), 400
        except Exception:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('导入服务商模型失败')
            return jsonify({'ok': False, 'error': 'model_import_failed', 'message': '添加模型失败，请稍后重试'}), 500
        _audit(ap, 'model.provider.import', provider_uuid, ['names'])
        return jsonify({'ok': True, **result})

    @app.get('/api/product/settings/models/llm')
    async def product_model_llm_get():
        try:
            rows, default_uuid = await _service(ap).list_models()
        except Exception:  # noqa: BLE001
            return jsonify({'ok': False, 'error': 'models_unavailable', 'message': '模型服务暂不可用'}), 503
        return jsonify({'ok': True, 'models': rows, 'default_model_uuid': default_uuid})

    @app.post('/api/product/settings/models/llm')
    async def product_model_llm_post():
        body = await _body()
        try:
            row = await _service(ap).create_model(body)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('创建模型失败')
            return jsonify({'ok': False, 'error': 'model_create_failed', 'message': '模型创建失败'}), 500
        _audit(
            ap, 'model.llm.create', str(row.get('uuid') or ''),
            ['name', 'provider_uuid', 'abilities', 'reasoning_config'],
        )
        return jsonify({'ok': True, 'model': row}), 201

    @app.put('/api/product/settings/models/llm/<model_uuid>')
    async def product_model_llm_put(model_uuid: str):
        body = await _body()
        try:
            row = await _service(ap).update_model(model_uuid, body)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'model_update_failed', 'message': '模型保存失败'}), 500
        _audit(ap, 'model.llm.update', model_uuid, ['name', 'abilities', 'reasoning_config'])
        return jsonify({'ok': True, 'model': row})

    @app.delete('/api/product/settings/models/llm/<model_uuid>')
    async def product_model_llm_delete(model_uuid: str):
        try:
            await _service(ap).delete_model(model_uuid)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'model_delete_failed', 'message': '模型删除失败'}), 500
        _audit(ap, 'model.llm.delete', model_uuid, [])
        return jsonify({'ok': True})

    @app.post('/api/product/settings/models/llm/<model_uuid>/test')
    async def product_model_llm_test(model_uuid: str):
        try:
            await _service(ap).test_model(model_uuid)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'model_test_failed', 'message': str(exc)[:300]}), 502
        return jsonify({'ok': True})

    @app.get('/api/product/settings/models/default')
    async def product_model_default_get():
        try:
            models, default_uuid = await _service(ap).list_models()
        except Exception:  # noqa: BLE001
            return jsonify({'ok': False, 'error': 'models_unavailable', 'message': '模型服务暂不可用'}), 503
        return jsonify({'ok': True, 'default_model_uuid': default_uuid, 'models': models})

    async def _put_default():
        body = await _body()
        model_uuid = str(body.get('model_uuid') or '').strip()
        try:
            value = await _service(ap).set_default(model_uuid)
        except Exception as exc:  # noqa: BLE001
            mapped = _error(exc)
            if mapped is not None:
                return mapped
            return jsonify({'ok': False, 'error': 'default_model_failed', 'message': '默认模型保存失败'}), 500
        _audit(ap, 'model.default.set', model_uuid, ['model_uuid'])
        return jsonify({'ok': True, 'default_model_uuid': value or ''})

    app.add_url_rule(
        '/api/product/settings/models/default', view_func=_put_default, methods=['PUT', 'POST']
    )
