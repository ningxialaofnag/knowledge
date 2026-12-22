"""A-47/S-424：spec 规格细化在异步调用方经 to_thread 调模型，不再丢弃协程。"""
from __future__ import annotations

import asyncio
import warnings

from kb_core import model_port
from kb_core.writing import spec


class _LoopAwarePort:
    def __init__(self):
        self.on_event_loop = []

    def chat(self, messages, **kwargs):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            self.on_event_loop.append(False)
        else:
            self.on_event_loop.append(True)
            raise RuntimeError('不能在事件循环线程同步调用')
        return ('{"scenario":"补全场景","audience":"评审专家",'
                '"constraints":["硬性约束"],"keywords":["检索词"]}')

    def chat_message(self, messages, **kwargs):  # pragma: no cover - 端口形状要求
        return {'role': 'assistant', 'content': self.chat(messages, **kwargs)}

    def chat_stream(self, messages, **kwargs):  # pragma: no cover - 端口形状要求
        yield {'type': 'text', 'text': self.chat(messages, **kwargs)}


async def test_parse_async_refines_off_event_loop_without_warning():
    port = _LoopAwarePort()
    model_port.set_port(port)
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            result = await spec.parse_async('写一份关于开展培训的通知，需要检索资料')
        assert result['source'] == 'rule+llm', result
        assert result['scenario'] == '补全场景'
        assert '硬性约束' in result['constraints']
        assert port.on_event_loop == [False], port.on_event_loop
        assert not [w for w in caught if issubclass(w.category, RuntimeWarning)], caught
    finally:
        model_port.set_port(None)
