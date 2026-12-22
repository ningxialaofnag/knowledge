"""kb_core 同步模型端口 → LangBot 模型服务/请求器。

``kb_core`` 只认识 :mod:`kb_core.model_port` 的同步 ``chat`` / ``chat_message`` /
``chat_stream``。它运行在知识线程池里，因此本桥接器把调用
``asyncio.run_coroutine_threadsafe`` 投递回 LangBot 事件循环，再经
``capabilities.invoke_llm`` 调用当前工作区的模型。

模型引用规则（手册 4.4）：

* ``model_ref`` 为空 → 工作区默认模型（LangBot ``get_default_model``）；
* 支持模型 UUID、模型名称，以及 provider 别名（如 ``deepseek``）；
* 不读取旧 ``models.json``，不复制 API Key。

除模型调用外，本模块不接触 8765/8766/MCP，也不启动任何 HTTP 服务。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import os
import threading
from typing import Any, Iterator

logger = logging.getLogger(__name__)


class ModelBridgeError(RuntimeError):
    """模型桥无法解析或调用模型。"""


class ModelBridgeTimeout(ModelBridgeError):
    """单次模型调用超过上限。"""


def _env_timeout(default: float = 180.0) -> float:
    raw = os.environ.get('KB_MODEL_TIMEOUT_SECONDS', '').strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _plain_content(value: Any) -> str:
    """Return text from a provider message content without importing webchat."""

    if value is None:
        return ''
    if isinstance(value, str):
        return value
    if hasattr(value, 'model_dump'):
        value = value.model_dump(mode='json')
    if isinstance(value, dict):
        if isinstance(value.get('all_content'), str):
            return value['all_content']
        value = value.get('content')
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get('type') == 'text':
                    parts.append(str(item.get('text') or ''))
            elif getattr(item, 'type', None) == 'text':
                parts.append(str(getattr(item, 'text', '') or ''))
        return ''.join(parts)
    return str(value)


def _message_payload(message: Any) -> dict[str, Any]:
    """Convert a provider Message to the dict shape kb_core expects."""

    if hasattr(message, 'model_dump'):
        message = message.model_dump(mode='json')
    if isinstance(message, dict):
        data = message
    else:
        data = {
            'role': getattr(message, 'role', 'assistant'),
            'content': getattr(message, 'content', ''),
            'tool_calls': getattr(message, 'tool_calls', None),
        }
    payload: dict[str, Any] = {
        'role': str(data.get('role') or 'assistant'),
        'content': _plain_content(data.get('content')),
    }
    tool_calls = data.get('tool_calls')
    if tool_calls:
        calls: list[dict[str, Any]] = []
        for call in tool_calls:
            if hasattr(call, 'model_dump'):
                call = call.model_dump(mode='json')
            if not isinstance(call, dict):
                continue
            function = call.get('function') if isinstance(call.get('function'), dict) else {}
            calls.append(
                {
                    'id': str(call.get('id') or ''),
                    'type': str(call.get('type') or 'function'),
                    'function': {
                        'name': str(function.get('name') or ''),
                        'arguments': str(function.get('arguments') or ''),
                    },
                }
            )
        if calls:
            payload['tool_calls'] = calls
    return payload


class LangBotModelBridge:
    """Synchronous model port backed by LangBot's workspace model services."""

    def __init__(
        self,
        ap,
        *,
        loop: asyncio.AbstractEventLoop,
        context_factory,
        timeout: float | None = None,
    ) -> None:
        self.ap = ap
        self.loop = loop
        self.context_factory = context_factory
        self.timeout = float(timeout if timeout is not None else _env_timeout())
        try:
            self._loop_thread_id = (
                threading.get_ident() if loop.is_running() and asyncio.get_running_loop() is loop else -1
            )
        except RuntimeError:
            self._loop_thread_id = -1
        except Exception:  # noqa: BLE001 - 理论上不会发生
            self._loop_thread_id = -1
        self._last: dict[str, Any] = {}

    # ------------------------------------------------------------------ 同步桥
    def _submit(self, coroutine, *, timeout: float | None = None):
        """Run a coroutine on the LangBot loop and wait in this worker thread."""

        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is self.loop or threading.get_ident() == self._loop_thread_id:
            # A-47/S-424：拒绝在事件循环线程同步等待时，必须把刚创建的协程关掉，
            # 否则 GC 时报「coroutine was never awaited」。
            coroutine.close()
            raise ModelBridgeError('不能在事件循环线程里同步调用模型端口')
        if self.loop.is_closed():
            coroutine.close()
            raise ModelBridgeError('LangBot 事件循环已关闭')
        future = asyncio.run_coroutine_threadsafe(coroutine, self.loop)
        try:
            return future.result(timeout=timeout if timeout is not None else self.timeout)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            raise ModelBridgeTimeout('模型调用超时') from exc
        finally:
            # 超时取消后不让底层任务无限悬挂；正常完成的 future 已经是 done。
            if not future.done():
                future.cancel()

    def _call_with_retry(self, factory, retries: int = 0, timeout: float | None = None):
        attempts = max(1, int(retries) + 1)
        last: BaseException | None = None
        for attempt in range(attempts):
            try:
                return self._submit(factory(), timeout=timeout)
            except ModelBridgeError:
                raise
            except Exception as exc:  # noqa: BLE001 - 保留最后一次失败
                last = exc
                logger.warning('模型调用失败（第 %s/%s 次）：%s', attempt + 1, attempts, type(exc).__name__)
        if last is None:
            raise ModelBridgeError('模型调用失败')
        raise ModelBridgeError(f'模型调用失败：{type(last).__name__}: {str(last)[:240]}') from last

    # ------------------------------------------------------------------ 模型解析
    async def _context(self):
        return await self.context_factory()

    async def resolve_model_uuid(self, model_ref: str | None, context) -> str:
        """Resolve UUID / name / provider alias; ``None`` means workspace default."""

        service = getattr(self.ap, 'llm_model_service', None)
        if service is None:
            raise ModelBridgeError('LangBot 模型服务不可用')
        ref = str(model_ref or '').strip()
        if not ref:
            chosen = await service.get_default_model(context)
            if not chosen:
                raise ModelBridgeError('工作区默认模型尚未配置')
            return str(chosen)
        models = await service.get_llm_models(context, include_secret=False)
        by_uuid = {str(item.get('uuid') or ''): item for item in models if item.get('uuid')}
        if ref in by_uuid:
            return ref
        lowered = ref.lower()
        for uuid_value, item in by_uuid.items():
            if str(item.get('name') or '').lower() == lowered:
                return uuid_value
        # Provider aliases (e.g. "deepseek") are a convenience for kb_core.
        aliases: list[str] = []
        for item in models:
            provider = item.get('provider') if isinstance(item.get('provider'), dict) else {}
            provider_name = str(provider.get('name') or '').lower()
            requester = str(provider.get('requester') or '').lower()
            if lowered and (
                lowered == provider_name
                or lowered in provider_name.split('-')
                or provider_name.endswith('-' + lowered)
                or requester.startswith(lowered + '-')
                or requester == lowered
            ):
                aliases.append(str(item.get('uuid') or ''))
        if aliases:
            default = await service.get_default_model(context)
            if default in aliases:
                return str(default)
            return aliases[0]
        raise ModelBridgeError(f'模型不存在：{ref}')

    async def _model_for_call(self, model_ref: str | None, context):
        from ..api.application import capabilities

        uuid_value = await self.resolve_model_uuid(model_ref, context)
        model = await capabilities.llm_model(self.ap, context, uuid_value)
        return model

    # ------------------------------------------------------------------ 参数映射
    def _reasoning_level(self, extra: dict[str, Any]) -> str | None:
        """Map legacy ``thinking`` extra onto LangBot reasoning levels."""

        thinking = extra.get('thinking')
        reasoning_config = extra.get('reasoning_config')
        if isinstance(reasoning_config, dict):
            level = str(reasoning_config.get('level') or '').strip()
            if level:
                return level
        if isinstance(thinking, dict):
            kind = str(thinking.get('type') or '').strip().lower()
            if kind in {'disabled', 'enabled'}:
                return kind
            if kind in {'auto', 'adaptive'}:
                return 'enabled'
        if isinstance(thinking, bool):
            return 'enabled' if thinking else 'disabled'
        if isinstance(thinking, str) and thinking.strip().lower() in {'disabled', 'enabled'}:
            return thinking.strip().lower()
        if thinking not in (None, '', {}):
            logger.warning('模型端口无法映射 extra.thinking，按模型默认推理档位执行')
        return None

    def _call_args(
        self,
        *,
        temperature: float,
        max_tokens: int,
        extra: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], str | None]:
        extra = dict(extra or {})
        level = self._reasoning_level(extra)
        extra.pop('thinking', None)
        extra.pop('reasoning_config', None)
        args: dict[str, Any] = {'temperature': temperature, 'max_tokens': max_tokens}
        args.update(extra)
        return args, level

    def _tools(self, tools: Any) -> list:
        """Best-effort conversion of OpenAI-style tool dicts to LLMTool."""

        if not tools:
            return []
        try:
            from langbot_plugin.api.entities.builtin.resource.tool import LLMTool
        except Exception:  # noqa: BLE001
            return []

        result = []
        for item in tools:
            if isinstance(item, LLMTool):
                result.append(item)
                continue
            if not isinstance(item, dict):
                continue
            function = item.get('function') if isinstance(item.get('function'), dict) else item
            name = str(function.get('name') or '').strip()
            if not name:
                continue

            async def placeholder(**_kwargs):
                return {}

            result.append(
                LLMTool(
                    name=name,
                    description=str(function.get('description') or ''),
                    parameters=function.get('parameters') if isinstance(function.get('parameters'), dict) else {},
                    human_desc=str(function.get('description') or ''),
                    func=placeholder,
                )
            )
        return result

    async def _invoke(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: Any,
        model_ref: str | None,
        temperature: float,
        max_tokens: int,
        extra: dict[str, Any] | None,
        remove_think: bool,
    ):
        from ..api.application import capabilities
        from ..provider.modelmgr import reasoning as model_reasoning

        context = await self._context()
        model = await self._model_for_call(model_ref, context)
        args, level = self._call_args(
            temperature=temperature, max_tokens=max_tokens, extra=extra
        )
        if level:
            try:
                model = model_reasoning.model_with_reasoning_level(model, level)
            except Exception as exc:  # noqa: BLE001 - 不能映射就按默认并告警
                logger.warning('模型端口推理档位 %s 不可用，按模型默认执行：%s', level, exc)
        name = str(getattr(getattr(model, 'model_entity', None), 'name', '') or '')
        self._last = {'model': name, 'model_uuid': str(getattr(getattr(model, 'model_entity', None), 'uuid', '') or '')}
        return await capabilities.invoke_llm(
            self.ap,
            context,
            model,
            messages,
            funcs=self._tools(tools),
            extra_args=args,
            remove_think=remove_think,
        )

    # ------------------------------------------------------------------ 端口接口
    def _provider(self) -> dict[str, Any]:
        return dict(self._last)

    def chat(
        self,
        messages,
        model=None,
        temperature: float = 0.1,
        max_tokens: int = 4000,
        retries: int = 3,
        extra=None,
    ) -> str:
        payload = list(messages or [])
        message = self._call_with_retry(
            lambda: self._invoke(
                messages=payload,
                tools=None,
                model_ref=model,
                temperature=temperature,
                max_tokens=max_tokens,
                extra=extra,
                remove_think=False,
            ),
            retries=retries,
        )
        if isinstance(message, tuple):
            message = message[0]
        return _plain_content(getattr(message, 'content', message))

    def chat_message(
        self,
        messages,
        tools=None,
        model=None,
        temperature: float = 0.1,
        max_tokens: int = 4000,
        retries: int = 3,
        extra=None,
    ) -> dict[str, Any]:
        payload = list(messages or [])
        message = self._call_with_retry(
            lambda: self._invoke(
                messages=payload,
                tools=tools,
                model_ref=model,
                temperature=temperature,
                max_tokens=max_tokens,
                extra=extra,
                remove_think=False,
            ),
            retries=retries,
        )
        if isinstance(message, tuple):
            message = message[0]
        return _message_payload(message)

    def chat_stream(
        self,
        messages,
        tools=None,
        model=None,
        temperature: float = 0.1,
        max_tokens: int = 4000,
        retries: int = 2,
        extra=None,
    ) -> Iterator[dict[str, Any]]:
        """Yield text deltas from a single non-streamed call.

        kb_core currently consumes only ``chat`` / ``chat_message``; keeping this
        fallback synchronous avoids a second SSE bridge while preserving the
        port contract.
        """

        result = self.chat_message(
            messages,
            tools=tools,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            retries=retries,
            extra=extra,
        )
        content = str(result.get('content') or '')
        if content:
            yield {'type': 'text', 'text': content}
        yield {'type': 'done', 'message': {'role': 'assistant', 'content': content}}
