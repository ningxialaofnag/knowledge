"""产品设置 API：对话助手（第 17A 步）。

对话助手固定为产品内置的 ``知识中枢 · 对话助手`` Agent。这里只暴露它的提示词、
模型、工具、上下文、工具轮数与超时；不创建任意 Agent，也不改写作角色。
所有写入都走 LangBot Agent 服务，不另存第二份配置；响应不回显密钥。
"""

from __future__ import annotations

import copy

from quart import jsonify, request

from ...agent.runner.config_schema import extract_model_selection
from ..labels import TOOL_LABELS

ROUTE_EXTENSION = 'product_chat_agent_settings_routes'
PROMPT_MAX_CHARS = 30000
_BODY_KEYS = frozenset(
    {
        'instructions',
        'prompt',
        'model_uuid',
        'tools',
        'max_tool_iterations',
        'timeout_seconds',
        'context',
    }
)
_CONTEXT_KEYS = frozenset(
    {'window_tokens', 'reserve_tokens', 'keep_recent_tokens', 'summary_tokens'}
)


def _error(message: str, status: int = 400):
    return jsonify({'ok': False, 'error': message}), status


def _webchat(ap):
    webchat = getattr(ap, 'product_web_chat', None)
    if webchat is None:
        raise RuntimeError('产品对话服务尚未就绪')
    return webchat


def _runner_values(config: dict) -> tuple[str, dict]:
    runner_id = str(((config or {}).get('runner') or {}).get('id') or '')
    values = ((config or {}).get('runner_config') or {}).get(runner_id) or {}
    return runner_id, values if isinstance(values, dict) else {}


def _model_primary(values: dict) -> str:
    model = values.get('model')
    if isinstance(model, dict):
        return str(model.get('primary') or '')
    return str(model or '')


def _prompt_text(values: dict) -> str:
    prompt = values.get('prompt')
    if isinstance(prompt, list):
        parts = []
        for item in prompt:
            if isinstance(item, dict) and item.get('role') == 'system':
                parts.append(str(item.get('content') or ''))
        if parts:
            return '\n\n'.join(parts)
    return ''


def _available_tools(webchat) -> list[str]:
    getter = getattr(webchat, '_default_chat_tools', None)
    if callable(getter):
        try:
            return [str(name) for name in getter()]
        except Exception:  # noqa: BLE001 - 展示不下线即返回空目录
            return []
    return []


async def _plugin_tool_names(ap) -> list[str]:
    connector = getattr(ap, 'plugin_connector', None)
    if connector is None or not getattr(connector, 'is_enable_plugin', False):
        return []
    try:
        if not connector._runtime_available():
            return []
        tools = await connector.list_tools()
    except Exception:  # noqa: BLE001 - 插件运行时异常不阻断对话助手设置
        return []
    names = []
    for tool in tools:
        metadata = getattr(tool, 'metadata', None)
        name = str(getattr(metadata, 'name', '') or '')
        if name:
            names.append(name)
    return names


async def available_chat_tools(ap, webchat) -> list[str]:
    names = _available_tools(webchat)
    names.extend(await _plugin_tool_names(ap))
    return sorted(set(names))


async def _agent(ap) -> dict:
    webchat = _webchat(ap)
    agent_uuid = await webchat.ensure_default_chat_agent()
    context = await webchat._request_context()
    agent = await ap.agent_service.get_agent(context, agent_uuid)
    if not agent:
        raise RuntimeError('默认对话助手不存在')
    return {'webchat': webchat, 'context': context, 'uuid': agent_uuid, 'agent': agent}


async def _payload(ap, agent_info: dict) -> dict:
    agent = agent_info['agent']
    config = copy.deepcopy(agent.get('config') or {})
    runner_id, values = _runner_values(config)
    descriptor = None
    try:
        descriptor = await ap.runner_registry.get(agent_info['context'], runner_id)
    except Exception:  # noqa: BLE001 - Runner 描述不可用时仍可读配置
        descriptor = None
    primary, fallbacks = extract_model_selection(descriptor, values)
    return {
        'ok': True,
        'agent': {
            'uuid': agent_info['uuid'],
            'name': str(agent.get('name') or ''),
            'description': str(agent.get('description') or ''),
            'emoji': str(agent.get('emoji') or ''),
            'branch': 'chat',
        },
        'runner_id': runner_id,
        'instructions': _prompt_text(values),
        'model_uuid': primary or _model_primary(values),
        'fallback_model_uuids': fallbacks,
        'tools': [str(name) for name in (config.get('allowed_tools') or [])],
        'available_tools': await available_chat_tools(ap, agent_info['webchat']),
        'tool_labels': TOOL_LABELS,
        'max_tool_iterations': int(values.get('max-tool-iterations') or 100),
        'timeout_seconds': int(values.get('timeout') or 300),
        'context': {
            'window_tokens': int(values.get('context-window-tokens') or 200000),
            'reserve_tokens': int(values.get('context-reserve-tokens') or 16384),
            'keep_recent_tokens': int(values.get('context-keep-recent-tokens') or 20000),
            'summary_tokens': int(values.get('context-summary-tokens') or 8000),
        },
        'effects': {
            'instructions': 'next_run',
            'model_uuid': 'next_run',
            'tools': 'next_run',
            'max_tool_iterations': 'next_run',
            'timeout_seconds': 'next_run',
            'context': 'next_run',
        },
        'context_compression': '首次超窗时自动摘要；不单独开关',
    }


def _unknown_tools(agent_info: dict, requested: list[str], available: list[str]) -> list[str]:
    allowed = set(available)
    allowed.update(str(name) for name in (agent_info['agent'].get('config') or {}).get('allowed_tools') or [])
    return [name for name in requested if name not in allowed]


def _set_prompt(config: dict, values: dict, text: str) -> None:
    prompt_items = (
        [item for item in values.get('prompt') or [] if isinstance(item, dict)]
        if isinstance(values.get('prompt'), list)
        else []
    )
    rest = [item for item in prompt_items if item.get('role') != 'system']
    values['prompt'] = [{'role': 'system', 'content': text}, *rest]


async def _apply(ap, body: dict) -> dict:
    unknown = sorted(set(body) - _BODY_KEYS)
    if unknown:
        raise ValueError(f'未知字段：{unknown[:3]}')
    if isinstance(body.get('context'), dict):
        unknown = sorted(set(body['context']) - _CONTEXT_KEYS)
        if unknown:
            raise ValueError(f'未知上下文字段：{unknown[:3]}')
    info = await _agent(ap)
    agent = info['agent']
    config = copy.deepcopy(agent.get('config') or {})
    runner_id, values = _runner_values(config)
    if not runner_id:
        raise ValueError('对话助手没有可用的 Runner')
    if 'instructions' in body or 'prompt' in body:
        text = str(body.get('instructions', body.get('prompt')) or '').strip()
        if not text:
            raise ValueError('提示词不能为空')
        if len(text) > PROMPT_MAX_CHARS:
            raise ValueError(f'提示词过长（最多 {PROMPT_MAX_CHARS} 字）')
        _set_prompt(config, values, text)
    if 'model_uuid' in body:
        chosen = str(body.get('model_uuid') or '').strip()
        if chosen:
            models = await ap.llm_model_service.get_llm_models(info['context'], include_secret=False)
            if not any(str(item.get('uuid')) == chosen for item in models):
                raise ValueError('对话模型不存在')
        current = values.get('model')
        if isinstance(current, dict):
            current = dict(current)
            current['primary'] = chosen
        else:
            current = {'primary': chosen, 'fallbacks': [], 'reasoning': {}}
        values['model'] = current
    if 'tools' in body:
        tools = body.get('tools')
        if not isinstance(tools, list):
            raise ValueError('tools 必须是数组')
        cleaned = [str(item).strip() for item in tools if str(item).strip()]
        available = await available_chat_tools(ap, info['webchat'])
        unknown = _unknown_tools(info, cleaned, available)
        if unknown:
            raise ValueError(f'不支持的工具：{unknown[:3]}')
        config['allowed_tools'] = list(dict.fromkeys(cleaned))
    if 'max_tool_iterations' in body:
        try:
            iterations = int(body.get('max_tool_iterations'))
        except (TypeError, ValueError):
            raise ValueError('max_tool_iterations 必须是整数') from None
        if not 1 <= iterations <= 100:
            raise ValueError('max_tool_iterations 需在 1~100 之间')
        values['max-tool-iterations'] = iterations
    if 'timeout_seconds' in body:
        try:
            timeout = int(body.get('timeout_seconds'))
        except (TypeError, ValueError):
            raise ValueError('timeout_seconds 必须是整数') from None
        if not 30 <= timeout <= 7200:
            raise ValueError('timeout_seconds 需在 30~7200 之间')
        values['timeout'] = timeout
    context_body = body.get('context') if isinstance(body.get('context'), dict) else {}
    for api_key, runner_key in (
        ('window_tokens', 'context-window-tokens'),
        ('reserve_tokens', 'context-reserve-tokens'),
        ('keep_recent_tokens', 'context-keep-recent-tokens'),
        ('summary_tokens', 'context-summary-tokens'),
    ):
        if api_key not in context_body:
            continue
        try:
            number = int(context_body.get(api_key))
        except (TypeError, ValueError):
            raise ValueError(f'context.{api_key} 必须是整数') from None
        if number < 0 or number > 4_000_000:
            raise ValueError(f'context.{api_key} 越界')
        values[runner_key] = number
    config['runner_config'][runner_id] = values
    config.setdefault('runner', {'id': runner_id})
    await ap.agent_service.update_agent(info['context'], info['uuid'], {'config': config})
    await _audit(ap, 'chat-agent.update', 'chat-agent', sorted(body.keys()))
    return await _payload(ap, await _agent(ap))


async def _audit(ap, action: str, object_id: str, fields: list[str]) -> None:
    try:
        from .audit import record

        record(ap, action=action, object_id=object_id, fields=fields)
    except Exception:  # noqa: BLE001 - 审计失败不阻断保存
        logger = getattr(ap, 'logger', None)
        if logger is not None:
            logger.warning('设置审计写入失败：%s', action)


def register_routes(app, ap) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/product/settings/chat-agent')
    async def product_chat_agent_get():
        try:
            return jsonify(await _payload(ap, await _agent(ap)))
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('对话助手设置读取失败')
            return _error(f'对话助手设置读取失败：{type(exc).__name__}', 503)

    @app.put('/api/product/settings/chat-agent')
    @app.post('/api/product/settings/chat-agent')
    async def product_chat_agent_put():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return _error('请求体必须是 JSON 对象')
        try:
            return jsonify(await _apply(ap, body))
        except ValueError as exc:
            return _error(str(exc)[:300])
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('对话助手设置保存失败')
            return _error(f'对话助手设置保存失败：{type(exc).__name__}', 500)

    @app.post('/api/product/settings/chat-agent/test')
    async def product_chat_agent_test():
        body = await request.get_json(silent=True) or {}
        if not isinstance(body, dict):
            body = {}
        try:
            info = await _agent(ap)
            config = info['agent'].get('config') or {}
            runner_id, values = _runner_values(config)
            descriptor = await ap.runner_registry.get(info['context'], runner_id)
            primary, _fallbacks = extract_model_selection(descriptor, values)
            chosen = str(body.get('model_uuid') or primary or '').strip()
            if not chosen:
                return _error('还没有配置对话模型')
            models = await ap.llm_model_service.get_llm_models(info['context'], include_secret=False)
            if not any(str(item.get('uuid')) == chosen for item in models):
                return _error('对话模型不存在')
            from ..models import ProductModelService

            await ProductModelService(ap).test_model(chosen)
            return jsonify({'ok': True, 'model_uuid': chosen, 'tested': True})
        except ValueError as exc:
            return _error(str(exc)[:300])
        except Exception as exc:  # noqa: BLE001
            if getattr(ap, 'logger', None) is not None:
                ap.logger.exception('对话助手测试失败')
            return _error(f'对话助手测试失败：{str(exc)[:200]}', 502)


__all__ = ['ROUTE_EXTENSION', 'register_routes']
