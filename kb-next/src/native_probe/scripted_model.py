"""确定性进程内模型桩。

用来验证 LocalAgent 的真实 AgentLoop：工具调用、流式、上下文、取消、并发
都可以重复执行，不依赖外网。真实 DeepSeek 由 deepseek_model.py 单独冒烟。
"""

from __future__ import annotations

import asyncio
import json
import typing

from langbot_plugin.api.entities.builtin.provider.message import (
    FunctionCall,
    Message,
    MessageChunk,
    ToolCall,
)

TOOL_NAME = "kb_search"
TOOL_CALL_ID = "call_step0_kb_001"


class ScriptedModel:
    def __init__(
        self,
        *,
        model_id: str = "scripted-local-model",
        default_query: str = "网络安全等级保护",
        chunk_delay: float = 0.0,
        tool_call_enabled: bool = True,
    ):
        self.model_id = model_id
        self.default_query = default_query
        self.chunk_delay = max(0.0, float(chunk_delay))
        self.tool_call_enabled = tool_call_enabled
        self.started = asyncio.Event()
        self.finished_streams = 0

    async def _tick(self) -> None:
        if self.chunk_delay:
            await asyncio.sleep(self.chunk_delay)
        await asyncio.sleep(0)

    @staticmethod
    def _tool_message(messages: list[Message]) -> Message | None:
        for message in reversed(messages):
            if message.role == "tool":
                return message
        return None

    def _tool_call(self) -> ToolCall:
        return ToolCall(
            id=TOOL_CALL_ID,
            type="function",
            function=FunctionCall(
                name=TOOL_NAME,
                arguments=json.dumps({"query": self.default_query}, ensure_ascii=False),
            ),
        )

    def _final_text(self, tool_message: Message) -> str:
        raw = tool_message.content
        if not isinstance(raw, str):
            raw = json.dumps(raw, ensure_ascii=False)
        return (
            f"关于「{self.default_query}」的检索已完成。"
            f"知识库返回：{raw[:400]}"
        )

    def build_message(self, messages: list[Message]) -> Message:
        tool = self._tool_message(messages)
        if tool is None and self.tool_call_enabled:
            return Message(
                role="assistant",
                content="我先查一下知识库。",
                tool_calls=[self._tool_call()],
            )
        if tool is not None:
            return Message(role="assistant", content=self._final_text(tool))
        return Message(role="assistant", content="没有可用工具，直接回答。")

    async def invoke(self, *, messages: list[Message], tools: list | None = None, model_id: str | None = None):
        message = self.build_message(messages)
        return message, {
            "prompt_tokens": sum(len(str(m.content or "")) for m in messages),
            "completion_tokens": len(str(message.content or "")),
        }

    @staticmethod
    def _parts(text: str, count: int = 3) -> list[str]:
        if not text:
            return [""]
        size = max(1, (len(text) + count - 1) // count)
        return [text[i : i + size] for i in range(0, len(text), size)]

    async def stream(
        self,
        *,
        messages: list[Message],
        tools: list | None = None,
        model_id: str | None = None,
    ) -> typing.AsyncIterator[MessageChunk]:
        self.started.set()
        try:
            tool = self._tool_message(messages)
            if tool is None and self.tool_call_enabled:
                for part in ("我先查一下", "知识库。"):
                    await self._tick()
                    yield MessageChunk(role="assistant", content=part, is_final=False)
                await self._tick()
                # Provider deltas are cumulative in LangBotModelAdapter's boundary;
                # the final raw chunk supplies the tool call list.
                yield MessageChunk(
                    role="assistant",
                    content="",
                    tool_calls=[self._tool_call()],
                    is_final=True,
                )
                return

            text = self.build_message(messages).content or ""
            if not isinstance(text, str):
                text = str(text)
            for part in self._parts(text, 3):
                await self._tick()
                yield MessageChunk(role="assistant", content=part, is_final=False)
            await self._tick()
            yield MessageChunk(role="assistant", content="", is_final=True)
        finally:
            self.finished_streams += 1
