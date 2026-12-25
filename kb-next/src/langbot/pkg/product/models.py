"""产品域模型服务：设置页/迁移/模型桥共用的 LangBot 模型入口。

唯一真值是 LangBot 的 ``model_providers`` / ``llm_models`` 与工作区默认；
本模块不写第二份模型配置，也不把旧 ``models.json`` 当设置来源。
"""

from __future__ import annotations

import copy
import logging
from typing import Any

from ..agent.runner.config_schema import (
    extract_model_selection,
    set_llm_model_selection,
)

logger = logging.getLogger(__name__)

# 设置页「常用服务商」的展示顺序；其余内置适配器自动排在后面。
_POPULAR_PROVIDERS = (
    'deepseek-chat-completions',
    'openai-chat-completions',
    'anthropic-messages',
    'gemini-chat-completions',
    'bailian-chat-completions',
    'moonshot-cn-chat-completions',
    'zhipuai-chat-completions',
    'doubao-chat-completions',
    'siliconflow-chat-completions',
    'openrouter-chat-completions',
    'ollama-chat',
    'lmstudio-chat-completions',
)
# 需要网页登录、不能只靠 API Key 使用的适配器，不放进「选服务商」下拉。
_CATALOG_EXCLUDED = {'openai-codex'}


class ProductModelError(ValueError):
    code = 'model_error'


class ProductModelNotFound(ProductModelError):
    code = 'model_not_found'


def public_provider(data: dict[str, Any]) -> dict[str, Any]:
    """Safe provider shape: never returns API keys or credential placeholders."""

    keys = data.get('api_keys')
    if isinstance(keys, str):
        try:
            import json

            keys = json.loads(keys)
        except Exception:  # noqa: BLE001
            keys = []
    count = len([item for item in (keys or []) if isinstance(item, str) and item.strip()])
    return {
        'uuid': str(data.get('uuid') or ''),
        'name': str(data.get('name') or ''),
        'requester': str(data.get('requester') or ''),
        'base_url': str(data.get('base_url') or ''),
        'api_key_count': count,
        'api_keys_set': bool(count),
    }


def public_model(data: dict[str, Any], *, default_uuid: str = '') -> dict[str, Any]:
    return {
        'uuid': str(data.get('uuid') or ''),
        'name': str(data.get('name') or ''),
        'provider_uuid': str(data.get('provider_uuid') or ''),
        'abilities': [str(value) for value in (data.get('abilities') or [])],
        'context_length': data.get('context_length'),
        'extra_args': copy.deepcopy(data.get('extra_args') or {}),
        'reasoning_config': copy.deepcopy(data.get('reasoning_config') or {'level': 'provider_default'}),
        'prefered_ranking': int(data.get('prefered_ranking') or 0),
        'is_default': str(data.get('uuid') or '') == default_uuid,
    }


class ProductModelService:
    """Thin product-layer adapter over LangBot provider/model services."""

    def __init__(self, ap) -> None:
        self.ap = ap

    async def _context(self, *, workspace_uuid: str | None = None):
        webchat = getattr(self.ap, 'product_web_chat', None)
        if webchat is None:
            raise ProductModelError('产品对话服务尚未就绪')
        return await webchat._request_context(workspace_uuid=workspace_uuid)

    # ------------------------------------------------------------------ providers
    async def list_providers(self) -> list[dict[str, Any]]:
        context = await self._context()
        rows = await self.ap.provider_service.get_providers(context, include_secret=False)
        return [public_provider(row) for row in rows]

    async def create_provider(self, payload: dict[str, Any]) -> dict[str, Any]:
        context = await self._context()
        data = {
            'name': str(payload.get('name') or '').strip(),
            'requester': str(payload.get('requester') or '').strip(),
            'base_url': str(payload.get('base_url') or '').strip(),
            'api_keys': payload.get('api_keys') or [],
        }
        if not data['name'] or not data['requester']:
            raise ProductModelError('provider 名称和 requester 不能为空')
        uuid_value = await self.ap.provider_service.create_provider(context, data)
        row = await self.ap.provider_service.get_provider(context, uuid_value, include_secret=False)
        return public_provider(
            row
            or {
                'uuid': uuid_value,
                'name': data['name'],
                'requester': data['requester'],
                'base_url': data['base_url'],
            }
        )

    async def update_provider(self, provider_uuid: str, payload: dict[str, Any]) -> dict[str, Any]:
        context = await self._context()
        current = await self.ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('provider 不存在')
        data: dict[str, Any] = {}
        for key in ('name', 'requester', 'base_url'):
            if key in payload:
                data[key] = str(payload.get(key) or '').strip()
        if 'api_keys' in payload:
            data['api_keys'] = payload.get('api_keys') or []
        await self.ap.provider_service.update_provider(context, provider_uuid, data)
        row = await self.ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
        return public_provider(row or current)

    async def delete_provider(self, provider_uuid: str) -> None:
        context = await self._context()
        current = await self.ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('provider 不存在')
        await self.ap.provider_service.delete_provider(context, provider_uuid, cascade=False)

    async def provider_catalog(self) -> list[dict[str, Any]]:
        """设置页「服务商」下拉：LangBot 自带全部 LLM 适配器的中文名与默认地址。

        只暴露展示所需字段（不含任何凭据/配置细节）；常用服务商排前，其余按名称排。
        """

        manager = getattr(self.ap, 'model_mgr', None)
        getter = getattr(manager, 'get_available_requesters_info', None)
        rows = getter('llm') if callable(getter) else []
        out: list[dict[str, Any]] = []
        for item in rows or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or '').strip()
            if not name or name in _CATALOG_EXCLUDED:
                continue
            label = item.get('label')
            if isinstance(label, dict):
                title = str(label.get('zh_Hans') or label.get('en_US') or label.get('zh_CN') or name)
            else:
                title = str(label or name)
            spec = item.get('spec') if isinstance(item.get('spec'), dict) else {}
            base_url = ''
            for entry in spec.get('config') or []:
                if isinstance(entry, dict) and entry.get('name') == 'base_url':
                    base_url = str(entry.get('default') or '')
                    break
            description = item.get('description')
            if isinstance(description, dict):
                description = description.get('zh_Hans') or description.get('en_US') or ''
            lowered = base_url.lower()
            local_hosts = ('://127.0.0.1', '://localhost', '://0.0.0.0', '://[::1]')
            local = any(host in lowered for host in local_hosts) or name in (
                'ollama-chat',
                'lmstudio-chat-completions',
                'rapid-mlx-chat-completions',
            )
            popular = name in _POPULAR_PROVIDERS
            out.append(
                {
                    'name': name,
                    'label': title,
                    'base_url': base_url,
                    'description': str(description or '')[:240],
                    'local': local,
                    'popular': popular,
                    'order': _POPULAR_PROVIDERS.index(name) if popular else 10_000,
                }
            )
        out.sort(key=lambda row: (0 if row['popular'] else 1, row['order'], row['label'].lower()))
        return out

    async def scan_provider_models(self, provider_uuid: str) -> list[dict[str, Any]]:
        """向服务商读取可用 LLM 列表（只回设置页需要的白名单字段）。

        实际请求由 LangBot provider 自带的 ``scan_provider_models`` 完成；
        这里不返回 ``debug``、密钥或上游原始响应，避免把无关信息带进页面。
        """

        context = await self._context()
        current = await self.ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('provider 不存在')
        result = await self.ap.provider_service.scan_provider_models(context, provider_uuid, 'llm')
        rows = result.get('models', []) if isinstance(result, dict) else []
        out: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = str(row.get('name') or row.get('id') or '').strip()
            if not name:
                continue
            out.append(
                {
                    'name': name,
                    'abilities': [str(value) for value in (row.get('abilities') or [])],
                    'context_length': row.get('context_length'),
                    'already_added': bool(row.get('already_added')),
                    'display_name': str(row.get('display_name') or ''),
                }
            )
        return out

    async def import_provider_models(self, provider_uuid: str, names: Any) -> dict[str, Any]:
        """把用户勾选、且服务商本次仍返回的模型写入 LLM 模型列表。

        - 只创建「扫描返回 + 尚未添加 + 本次勾选」的模型，不认识的名称跳过；
        - 若当前没有默认模型，把第一个新建的设为默认（已有默认值不覆盖）；
        - 不调用模型测试、不改其它 provider / 角色 / 对话助手配置。
        """

        wanted: list[str] = []
        for value in names if isinstance(names, (list, tuple)) else []:
            name = str(value or '').strip()
            if name and name not in wanted:
                wanted.append(name)
        if not wanted:
            raise ProductModelError('请选择要添加的模型')

        context = await self._context()
        current = await self.ap.provider_service.get_provider(context, provider_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('provider 不存在')
        scanned = await self.scan_provider_models(provider_uuid)
        by_name = {row['name']: row for row in scanned if not row['already_added']}
        candidates = [by_name[name] for name in wanted if name in by_name]
        if not candidates:
            raise ProductModelError('所选模型均已添加或不在服务商返回的列表中')

        created: list[dict[str, Any]] = []
        for row in candidates:
            payload: dict[str, Any] = {
                'provider_uuid': provider_uuid,
                'name': row['name'],
                'abilities': row['abilities'],
                'reasoning_config': {'level': 'provider_default'},
            }
            if row.get('context_length') is not None:
                payload['context_length'] = row['context_length']
            model_uuid = await self.ap.llm_model_service.create_llm_model(
                context,
                self._model_data(payload, provider_uuid=provider_uuid, name=row['name']),
                auto_set_to_default_pipeline=False,
            )
            created.append({'uuid': str(model_uuid), 'name': row['name']})

        created_names = {row['name'] for row in created}
        default_uuid = str(await self.ap.llm_model_service.get_default_model(context) or '')
        set_default = False
        if not default_uuid:
            await self.ap.llm_model_service.set_default_model(context, created[0]['uuid'])
            default_uuid = created[0]['uuid']
            set_default = True
        return {
            'created': created,
            'skipped': [name for name in wanted if name not in created_names],
            'default_model_uuid': default_uuid,
            'set_default': set_default,
        }

    # ------------------------------------------------------------------ llm models
    async def list_models(self) -> tuple[list[dict[str, Any]], str]:
        context = await self._context()
        rows = await self.ap.llm_model_service.get_llm_models(context, include_secret=False)
        default_uuid = str(await self.ap.llm_model_service.get_default_model(context) or '')
        return [public_model(row, default_uuid=default_uuid) for row in rows], default_uuid

    async def create_model(self, payload: dict[str, Any]) -> dict[str, Any]:
        context = await self._context()
        provider_uuid = str(payload.get('provider_uuid') or '').strip()
        name = str(payload.get('name') or '').strip()
        if not provider_uuid or not name:
            raise ProductModelError('provider_uuid 和模型名称不能为空')
        data = self._model_data(payload, provider_uuid=provider_uuid, name=name)
        uuid_value = await self.ap.llm_model_service.create_llm_model(
            context, data, auto_set_to_default_pipeline=False
        )
        row = await self.ap.llm_model_service.get_llm_model(context, uuid_value, include_secret=False)
        return public_model(row or {'uuid': uuid_value, 'name': name, 'provider_uuid': provider_uuid})

    async def update_model(self, model_uuid: str, payload: dict[str, Any]) -> dict[str, Any]:
        context = await self._context()
        current = await self.ap.llm_model_service.get_llm_model(context, model_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('模型不存在')
        data = self._model_data(payload, provider_uuid=current.get('provider_uuid'), name=current.get('name'))
        await self.ap.llm_model_service.update_llm_model(context, model_uuid, data)
        row = await self.ap.llm_model_service.get_llm_model(context, model_uuid, include_secret=False)
        return public_model(row or current)

    async def delete_model(self, model_uuid: str) -> None:
        context = await self._context()
        current = await self.ap.llm_model_service.get_llm_model(context, model_uuid, include_secret=False)
        if current is None:
            raise ProductModelNotFound('模型不存在')
        await self.ap.llm_model_service.delete_llm_model(context, model_uuid)
        if str(await self.ap.llm_model_service.get_default_model(context) or '') == model_uuid:
            await self.ap.llm_model_service.set_default_model(context, None)

    async def test_model(self, model_uuid: str) -> None:
        context = await self._context()
        current = await self.ap.llm_model_service.get_llm_model(context, model_uuid, include_secret=True)
        if current is None:
            raise ProductModelNotFound('模型不存在')
        await self.ap.llm_model_service.test_llm_model(
            context,
            model_uuid,
            {'name': current.get('name'), 'extra_args': current.get('extra_args') or {}},
        )

    async def set_default(self, model_uuid: str | None) -> str | None:
        context = await self._context()
        await self.ap.llm_model_service.set_default_model(context, model_uuid or None)
        return await self.ap.llm_model_service.get_default_model(context)

    # ------------------------------------------------------------------ 迁移/初始化
    async def bind_unset_targets(self, model_uuid: str) -> dict[str, Any]:
        """Bind the imported/default model where a model selector is still empty.

        The workspace default, the chat Assistant and the writing roles are
        independent owners. Only empty selectors are filled; an explicit
        per-role/agent choice is never overwritten by this helper.
        """

        result = {'chat_agent': False, 'writing_roles': False}
        webchat = getattr(self.ap, 'product_web_chat', None)
        if webchat is None:
            return result
        context = await self._context()
        try:
            agent_uuid = await webchat.ensure_default_chat_agent()
            agent = await self.ap.agent_service.get_agent(context, agent_uuid)
            if agent and isinstance(agent.get('config'), dict):
                config = copy.deepcopy(agent['config'])
                _runner_id, runner_id, runner_config = _resolve_runner_config(config)
                if runner_id:
                    execution = await webchat._execution_context(
                        workspace_uuid=getattr(context, 'workspace_uuid', None)
                    )
                    descriptor = await self.ap.runner_registry.get(execution, runner_id)
                    primary, _fallbacks = extract_model_selection(descriptor, runner_config)
                    if not primary and set_llm_model_selection(descriptor, runner_config, model_uuid):
                        await self.ap.agent_service.update_agent(
                            context, agent_uuid, {'config': config}
                        )
                        result['chat_agent'] = True
        except Exception as exc:  # noqa: BLE001 - 不阻断模型导入，但必须留痕
            logger.warning('对话助手模型自动绑定失败：%s', exc)
        try:
            writing = getattr(self.ap, 'product_writing', None)
            if writing is not None:
                result['writing_roles'] = bool(
                    await writing.apply_default_model_to_unset_roles(model_uuid)
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning('写作角色模型自动绑定失败：%s', exc)
        return result

    @staticmethod
    def _model_data(payload: dict[str, Any], *, provider_uuid: Any, name: Any) -> dict[str, Any]:
        result: dict[str, Any] = {
            'provider_uuid': str(provider_uuid or ''),
            'name': str(name or ''),
        }
        if 'abilities' in payload:
            abilities = payload.get('abilities')
            result['abilities'] = [str(value) for value in (abilities or [])]
        for key in ('context_length', 'prefered_ranking'):
            if key in payload:
                result[key] = payload.get(key)
        if 'extra_args' in payload:
            result['extra_args'] = payload.get('extra_args') or {}
        if 'reasoning_config' in payload:
            result['reasoning_config'] = payload.get('reasoning_config') or {'level': 'provider_default'}
        return result


def _resolve_runner_config(config: dict[str, Any]):
    from ..agent.runner.config_resolver import RunnerConfigResolver

    return RunnerConfigResolver.resolve_agent_config(config)


class ProductModelSync:
    """Write-through projection of model settings to the legacy worker.

    LangBot's provider/model service calls this after a committed mutation. It
    runs the existing one-way renderer and records its hashes in
    ``product_schema_meta``; failures keep the previous valid projection.
    """

    def __init__(self, ap) -> None:
        self.ap = ap
        self.events: list[dict[str, Any]] = []

    async def after_change(self, reason: str) -> dict[str, Any] | None:
        import asyncio as _asyncio

        from .settings.legacy_projection import render_legacy_worker_config

        try:
            result = await _asyncio.to_thread(render_legacy_worker_config)
        except Exception as exc:  # noqa: BLE001 - 保留上一个有效文件
            logger.warning('旧 worker 模型投影失败（%s）：%s', reason, exc)
            entry = {'reason': reason, 'ok': False, 'error': type(exc).__name__}
            self.events.append(entry)
            return entry
        entry = {
            'reason': reason,
            'ok': True,
            'projection_sha256': result.get('projection_sha256'),
            'default_model': result.get('default_model'),
        }
        self.events.append(entry)
        return entry
