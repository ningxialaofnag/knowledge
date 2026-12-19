"""同步模型端口：kb_core 只声明调用形状，产品层注入执行器。

kb_core 不读旧 models.json、不 import model_manager/config_manager、不持有 API Key。
产品层（步骤 13 的 LangBotModelBridge）调用 set_port() 注入一个实现了
chat / chat_message / chat_stream 的对象；测试注入脚本模型。
"""
from __future__ import annotations

from typing import Any

_PORT: Any = None


class ModelPortNotConfigured(RuntimeError):
    """产品层尚未注入模型端口。"""


def set_port(port: Any) -> Any:
    global _PORT
    if port is not None:
        for name in ("chat", "chat_message", "chat_stream"):
            if not callable(getattr(port, name, None)):
                raise TypeError(f"模型端口缺少可调用方法 {name}")
    _PORT = port
    return port


def get_port() -> Any:
    return _PORT


def _port() -> Any:
    if _PORT is None:
        raise ModelPortNotConfigured(
            "kb_core 模型端口尚未注入；产品层请调用 kb_core.model_port.set_port()"
        )
    return _PORT


def chat(messages, model=None, temperature=0.1, max_tokens=4000,
         retries=3, extra=None):
    return _port().chat(messages, model=model, temperature=temperature,
                        max_tokens=max_tokens, retries=retries, extra=extra)


def chat_message(messages, tools=None, model=None, temperature=0.1,
                 max_tokens=4000, retries=3, extra=None):
    return _port().chat_message(messages, tools=tools, model=model,
                                temperature=temperature, max_tokens=max_tokens,
                                retries=retries, extra=extra)


def chat_stream(messages, tools=None, model=None, temperature=0.1,
                max_tokens=4000, retries=2, extra=None):
    return _port().chat_stream(messages, tools=tools, model=model,
                               temperature=temperature, max_tokens=max_tokens,
                               retries=retries, extra=extra)


class ScriptedPort:
    """测试/冒烟用最小端口：固定的 chat 文本与可选的流事件。"""

    def __init__(self, text: str = "", events: list[dict] | None = None):
        self.text = text
        self.events = events
        self.calls: list[dict] = []

    def chat(self, messages, **kwargs):
        self.calls.append({"kind": "chat", "messages": messages, "kwargs": kwargs})
        return self.text

    def chat_message(self, messages, **kwargs):
        self.calls.append({"kind": "chat_message", "messages": messages, "kwargs": kwargs})
        return {"role": "assistant", "content": self.text}

    def chat_stream(self, messages, **kwargs):
        self.calls.append({"kind": "chat_stream", "messages": messages, "kwargs": kwargs})
        events = self.events if self.events is not None else [
            {"type": "text", "text": self.text},
            {"type": "done", "message": {"role": "assistant", "content": self.text}},
        ]
        return iter(events)
