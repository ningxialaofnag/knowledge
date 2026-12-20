"""LangBot-native agent runtime primitives for the product's primary Agent.

Ported from LocalAgent 0.2.22 into the kb-next core process. This package uses
LangBot SDK message/tool/result data types but does not construct Plugin
Runtime RPC proxies. ``NativeAgentRunner`` is the built-in Runner invoked by
``RunnerInvoker``; ``NativeHostAPI`` (host_api.py) supplies same-process Host
capabilities.
"""

from .loop import AgentLoop
from .model_adapter import LangBotModelAdapter
from .runner import NativeAgentRunner
from .tool_adapter import LangBotContextHooks, LangBotSteeringPuller, LangBotToolExecutor
from .types import (
    AgentLoopEvent,
    AgentLoopEventType,
    AgentLoopHooks,
    ModelTurnEvent,
    ModelTurnEventType,
    ModelTurnResult,
    NonRetryableToolError,
    PreparedToolCall,
    ToolCallRequest,
    ToolExecutionMode,
    ToolExecutionOutcome,
)

__all__ = [
    "AgentLoop",
    "AgentLoopEvent",
    "AgentLoopEventType",
    "AgentLoopHooks",
    "LangBotContextHooks",
    "LangBotModelAdapter",
    "LangBotSteeringPuller",
    "LangBotToolExecutor",
    "ModelTurnEvent",
    "ModelTurnEventType",
    "ModelTurnResult",
    "NativeAgentRunner",
    "NonRetryableToolError",
    "PreparedToolCall",
    "ToolCallRequest",
    "ToolExecutionMode",
    "ToolExecutionOutcome",
]
