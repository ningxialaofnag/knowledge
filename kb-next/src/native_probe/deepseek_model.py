"""用旧系统的 DeepSeek 配置做真实模型冒烟。

密钥只在进程内从旧配置解密，不写盘、不打印、不进证据。真实模型测试只用于
证明“原生 AgentLoop 能在进程内完成真实模型 turn”，产品迁移仍走第 13 步。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path

from openai import AsyncOpenAI
from langbot_plugin.api.entities.builtin.provider.message import (
    FunctionCall,
    Message,
    ToolCall,
)


def decrypt_legacy_key(token: str, secret_hex: str) -> str:
    if not token:
        return ""
    if not token.startswith("enc:v1:"):
        return token
    secret = bytes.fromhex(secret_hex.strip())
    raw = base64.urlsafe_b64decode(token[7:].encode("ascii"))
    nonce, tag, ciphertext = raw[:16], raw[16:32], raw[32:]
    want = hmac.new(secret, nonce + ciphertext, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, want):
        raise ValueError("旧模型密钥校验失败")
    stream = bytearray()
    counter = 0
    while len(stream) < len(ciphertext):
        stream += hashlib.sha256(secret + nonce + counter.to_bytes(8, "big")).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")


def load_legacy_deepseek(models_config: str, secret_file: str) -> tuple[str, str, str]:
    config_path = Path(models_config)
    data = json.loads(config_path.read_text(encoding="utf-8"))
    provider = data["providers"]["deepseek"]
    key = decrypt_legacy_key(
        provider.get("apiKeyEnc") or "",
        Path(secret_file).read_text(encoding="utf-8"),
    )
    if not key:
        raise RuntimeError("旧 DeepSeek 密钥为空或无法解密")
    model = (provider.get("models") or ["deepseek-v4-flash"])[0]
    base_url = provider.get("baseUrl") or "https://api.deepseek.com"
    return base_url, model, key


def _as_text(content) -> str:  # noqa: ANN001
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for item in content:
        if getattr(item, "type", None) == "text":
            parts.append(getattr(item, "text", "") or "")
    return "".join(parts)


def _to_openai_message(message: Message) -> dict:
    if message.role == "tool":
        return {
            "role": "tool",
            "tool_call_id": message.tool_call_id,
            "content": _as_text(message.content),
        }
    result: dict = {"role": message.role, "content": _as_text(message.content)}
    if message.role == "assistant" and message.tool_calls:
        result["tool_calls"] = [
            {
                "id": call.id,
                "type": call.type or "function",
                "function": {
                    "name": call.function.name if call.function else "",
                    "arguments": call.function.arguments if call.function else "",
                },
            }
            for call in message.tool_calls
        ]
    return result


class DeepSeekModel:
    def __init__(self, *, base_url: str, model: str, api_key: str, timeout: float = 90.0):
        self.model = model
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=1,
        )

    async def aclose(self) -> None:
        await self._client.close()

    async def invoke(
        self,
        *,
        messages: list[Message],
        tools: list | None = None,
        model_id: str | None = None,
    ):
        request: dict = {
            "model": model_id or self.model,
            "messages": [_to_openai_message(message) for message in messages],
            "temperature": 0,
        }
        if tools:
            request["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or tool.human_desc or "",
                        "parameters": tool.parameters or {"type": "object", "properties": {}},
                    },
                }
                for tool in tools
            ]
            request["tool_choice"] = "auto"
        response = await self._client.chat.completions.create(**request)
        choice = response.choices[0]
        assistant = choice.message
        tool_calls = [
            ToolCall(
                id=call.id,
                type="function",
                function=FunctionCall(
                    name=call.function.name,
                    arguments=call.function.arguments,
                ),
            )
            for call in (assistant.tool_calls or [])
        ]
        message = Message(
            role="assistant",
            content=assistant.content or "",
            tool_calls=tool_calls or None,
            provider_specific_fields={"finish_reason": choice.finish_reason} if choice.finish_reason else None,
        )
        usage = response.usage.model_dump() if response.usage is not None else None
        return message, usage
