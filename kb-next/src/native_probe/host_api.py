"""第 0 步的最小 NativeHostAPI（duck-typed，不继承 RunnerAPIProxy）。

它只覆盖本原型用到的 Host 能力：模型调用、工具执行、记录/证据。真实产品第 6 步
会把模型/工具/历史/Box/账本等能力接到 LangBot 核心服务，并复用同一语义。
"""

from __future__ import annotations

import inspect
import os
import time
import typing


class NativeHostAPI:
    def __init__(
        self,
        *,
        model: typing.Any,
        tools: dict[str, typing.Callable[..., typing.Any]],
        session_id: str,
        model_id: str,
    ):
        self.model = model
        self.tools = dict(tools)
        self.session_id = session_id
        self.model_id = model_id
        self.model_calls: list[dict] = []
        self.tool_calls: list[dict] = []
        self.messages_seen: list[list] = []
        self.model_usage: list[typing.Any] = []

    @staticmethod
    def _trace_messages(messages: list) -> list[dict]:
        trace: list[dict] = []
        for message in messages:
            content = message.content
            if not isinstance(content, str):
                content = str(content)
            trace.append(
                {
                    "role": message.role,
                    "content_chars": len(content),
                    "content_preview": content[:120],
                    "has_tool_calls": bool(message.tool_calls),
                    "tool_call_id": message.tool_call_id,
                }
            )
        return trace

    def _record_model_call(self, *, stage: str, llm_model_uuid: str, messages: list, tools: list | None) -> None:
        self.model_calls.append(
            {
                "stage": stage,
                "model_id": llm_model_uuid,
                "pid": os.getpid(),
                "session_id": self.session_id,
                "tool_names": [tool.name for tool in (tools or [])],
                "messages": self._trace_messages(messages),
            }
        )
        self.messages_seen.append([message.model_copy(deep=True) for message in messages])

    async def invoke_llm(
        self,
        *,
        llm_model_uuid: str,
        messages: list,
        funcs: list | None = None,
        remove_think: bool = False,
        reasoning_level: str = "provider_default",
    ):
        self._record_model_call(stage="invoke", llm_model_uuid=llm_model_uuid, messages=messages, tools=funcs)
        message, _usage = await self.model.invoke(
            messages=messages,
            tools=funcs,
            model_id=llm_model_uuid,
        )
        return message

    async def invoke_llm_with_usage(
        self,
        *,
        llm_model_uuid: str,
        messages: list,
        funcs: list | None = None,
        remove_think: bool = False,
        reasoning_level: str = "provider_default",
    ):
        self._record_model_call(stage="invoke", llm_model_uuid=llm_model_uuid, messages=messages, tools=funcs)
        message, usage = await self.model.invoke(
            messages=messages,
            tools=funcs,
            model_id=llm_model_uuid,
        )
        self.model_usage.append(usage)
        return {"message": message, "usage": usage}

    def invoke_llm_stream(
        self,
        *,
        llm_model_uuid: str,
        messages: list,
        funcs: list | None = None,
        remove_think: bool = False,
        reasoning_level: str = "provider_default",
    ):
        self._record_model_call(stage="stream", llm_model_uuid=llm_model_uuid, messages=messages, tools=funcs)
        return self.model.stream(messages=messages, tools=funcs, model_id=llm_model_uuid)

    async def call_tool(self, *, tool_name: str, parameters: dict):
        if tool_name not in self.tools:
            raise KeyError(f"未注册的原生工具：{tool_name}")
        started = time.monotonic()
        result = self.tools[tool_name](**parameters)
        if inspect.isawaitable(result):
            result = await result
        self.tool_calls.append(
            {
                "tool_name": tool_name,
                "parameters": dict(parameters),
                "pid": os.getpid(),
                "session_id": self.session_id,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
                "result_preview": str(result)[:200],
            }
        )
        return result
