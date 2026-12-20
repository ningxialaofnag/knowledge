#!/usr/bin/env python3
"""V4 固定入口：原生主 Agent 真实链路冒烟（手册 16.1）。

一次运行走完整真实链路：真实 LangBot boot + 内置
``builtin:knowledgehub/LocalAgent/default`` Runner + 真实 DeepSeek 模型 +
真实 ``kb_search``；数据只写入临时根（``LANGBOT_DATA_ROOT``），知识根复用
``kb-next-dev/step-4-kb-root``（只读），不触碰生产数据根，不打印密钥。

同时打印并断言五项：
1. 运行进程 pid；
2. 工具调用 trace（名称、参数、pid/线程/调用栈、结果预览）；
3. plugin RPC 计数（``run_runner`` / RunnerAPIProxy / WebSocket / MCP，预期 0）；
4. 模型名称；
5. 同进程断言（调用栈 + 对象 id：Invoker、NativeAgentRunner、模型、工具）；
以 ``agent_run`` / ``agent_run_event`` / ``transcript`` 账本完整为通过标准。

用法：
    uv run python tools/smoke_native_agent.py --no-plugin-runtime
    uv run python tools/smoke_native_agent.py --no-plugin-runtime \
        --transcript docs/evidence/step-6/v4-smoke.txt
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.resources as resources
import inspect
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

LEGACY_MODELS = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/models.json")
LEGACY_SECRET = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/.models_secret")
# 默认是 NAS 开发数据；打包端/其他机器做回归时可用 KB_TEST_KB_ROOT 指向
# 自己准备的只读测试根，避免把某个开发机的绝对路径当成产品依赖。
TEST_KB_ROOT = Path(
    os.environ.get("KB_TEST_KB_ROOT")
    or "/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-4-kb-root"
)
OLD_MODELS = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/models")
ONNX_MODEL = OLD_MODELS / "onnx/bge-small-zh-v1.5.onnx"
EMBED_MODEL_DIR = OLD_MODELS / "models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master"

KB_QUERY = "网络安全等级保护"
PROMPT = (
    "请先调用 kb_search 工具检索“网络安全等级保护”，"
    "再根据检索到的资料用一两句话回答。"
)

STATS: dict = {
    "socket_connects": [],
    "forbidden_socket_attempts": [],
    "runner_api_proxy_inits": 0,
    "websocket_connects": 0,
    "ws_controller_inits": 0,
    "connector_run_runner_calls": 0,
    "connector_list_runners_calls": 0,
    "connector_wait_runner_plugin_calls": 0,
    "invoker_calls": [],
    "native_runner_invocations": [],
    "model_calls": [],
    "tool_calls": [],
    "mcp_invoke_calls": 0,
    "mcp_get_tools_calls": 0,
    "mcp_loader_absent": False,
    "patch_errors": {},
}

SECRET_VALUE: list[str] = [""]
_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_-]{8,}"), "sk-***"),
    (re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)([^\s\"',;}]+)"), r"\1***"),
)


def sanitize(value: object) -> str:
    text = str(value)
    secret = SECRET_VALUE[0]
    if secret:
        text = text.replace(secret, "***")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _patch_error(name: str, exc: BaseException) -> None:
    STATS["patch_errors"][name] = sanitize(f"{type(exc).__name__}: {exc}")


def install_guards() -> None:
    """Wrap process-wide call points so RPC / self-call / trace facts are exact."""
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def make_guard(kind: str, original):
        def guard(self, address, *args, **kwargs):
            host = address[0] if isinstance(address, tuple) and address else None
            port = address[1] if isinstance(address, tuple) and len(address) > 1 else None
            record = {"kind": kind, "host": host, "port": port}
            STATS["socket_connects"].append(record)
            if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") and port in (8765, 8766):
                STATS["forbidden_socket_attempts"].append(record)
                raise AssertionError(f"local self-call blocked: {kind} {address!r}")
            return original(self, address, *args, **kwargs)

        return guard

    socket.socket.connect = make_guard("connect", real_connect)
    socket.socket.connect_ex = make_guard("connect_ex", real_connect_ex)

    try:
        from langbot_plugin.api.proxies.runner import RunnerAPIProxy

        original_proxy_init = RunnerAPIProxy.__init__

        def counted_proxy_init(self, *args, **kwargs):
            STATS["runner_api_proxy_inits"] += 1
            return original_proxy_init(self, *args, **kwargs)

        RunnerAPIProxy.__init__ = counted_proxy_init
    except Exception as exc:  # noqa: BLE001
        _patch_error("runner_api_proxy", exc)

    try:
        import websockets

        original_ws_connect = websockets.connect

        def counted_ws_connect(*args, **kwargs):
            STATS["websocket_connects"] += 1
            return original_ws_connect(*args, **kwargs)

        websockets.connect = counted_ws_connect
    except Exception as exc:  # noqa: BLE001
        _patch_error("websockets", exc)

    try:
        from langbot_plugin.runtime.io.controllers.ws.client import WebSocketClientController

        original_ws_init = WebSocketClientController.__init__

        def counted_ws_init(self, *args, **kwargs):
            STATS["ws_controller_inits"] += 1
            return original_ws_init(self, *args, **kwargs)

        WebSocketClientController.__init__ = counted_ws_init
    except Exception as exc:  # noqa: BLE001
        _patch_error("ws_controller", exc)

    try:
        from langbot.pkg.plugin.connector import PluginRuntimeConnector

        original_run_runner = PluginRuntimeConnector.run_runner

        async def counted_run_runner(self, *args, **kwargs):
            STATS["connector_run_runner_calls"] += 1
            async for item in original_run_runner(self, *args, **kwargs):
                yield item

        PluginRuntimeConnector.run_runner = counted_run_runner

        original_list_runners = PluginRuntimeConnector.list_runners

        async def counted_list_runners(self, *args, **kwargs):
            STATS["connector_list_runners_calls"] += 1
            return await original_list_runners(self, *args, **kwargs)

        PluginRuntimeConnector.list_runners = counted_list_runners

        original_wait_runner = PluginRuntimeConnector.wait_for_runner_plugin

        async def counted_wait_runner(self, *args, **kwargs):
            STATS["connector_wait_runner_plugin_calls"] += 1
            return await original_wait_runner(self, *args, **kwargs)

        PluginRuntimeConnector.wait_for_runner_plugin = counted_wait_runner
    except Exception as exc:  # noqa: BLE001
        _patch_error("plugin_connector", exc)

    try:
        from langbot.pkg.agent.runner.invoker import RunnerInvoker

        original_invoke = RunnerInvoker.invoke

        async def counted_invoke(self, descriptor, context, *args, **kwargs):
            STATS["invoker_calls"].append(
                {
                    "descriptor_id": getattr(descriptor, "id", None),
                    "source": getattr(descriptor, "source", None),
                    "invoker_object_id": id(self),
                    "pid": os.getpid(),
                    "thread": threading.current_thread().name,
                    "stack": [frame.function for frame in inspect.stack()[:12]],
                }
            )
            async for item in original_invoke(self, descriptor, context, *args, **kwargs):
                yield item

        RunnerInvoker.invoke = counted_invoke
    except Exception as exc:  # noqa: BLE001
        _patch_error("invoker", exc)

    try:
        from langbot.pkg.agent.native.runner import NativeAgentRunner

        original_runner_invoke = NativeAgentRunner.invoke

        async def counted_runner_invoke(self, context):
            STATS["native_runner_invocations"].append(
                {
                    "runner_object_id": id(self),
                    "pid": os.getpid(),
                    "thread": threading.current_thread().name,
                    "stack": [frame.function for frame in inspect.stack()[:10]],
                }
            )
            async for item in original_runner_invoke(self, context):
                yield item

        NativeAgentRunner.invoke = counted_runner_invoke
    except Exception as exc:  # noqa: BLE001
        _patch_error("native_runner", exc)


def content_text(content: object) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for item in content:  # type: ignore[union-attr]
        if getattr(item, "type", None) == "text":
            parts.append(getattr(item, "text", "") or "")
    return "".join(parts)


def prepare_root(root: Path, no_plugin_runtime: bool) -> dict:
    """Create an isolated LangBot data root; never point at production or write KB."""
    for rel in (
        "data",
        "data/labels",
        "data/metadata",
        "data/logs",
        "data/config",
        "temp",
        "outputs",
        "agent-home",
    ):
        (root / rel).mkdir(parents=True, exist_ok=True)

    template = resources.files("langbot.templates").joinpath("config.yaml").read_text(encoding="utf-8")
    (root / "data" / "config.yaml").write_text(template, encoding="utf-8")

    if not TEST_KB_ROOT.is_dir():
        raise RuntimeError(
            f"缺少只读 dev 知识根 {TEST_KB_ROOT}（step-4 生成），无法运行真实 kb_search 冒烟"
        )

    env = {
        "LANGBOT_DATA_ROOT": str(root / "data"),
        "KB_PROFILE": "dev",
        "KB_ROOT": str(TEST_KB_ROOT),
        "KB_DATA_DIR": str(TEST_KB_ROOT / "data"),
        "KB_SOURCES_DIR": str(TEST_KB_ROOT / "sources"),
        "KB_OUTPUT_DIR": str(root / "outputs"),
        "KB_AGENT_HOME": str(root / "agent-home"),
        "PLUGIN__ENABLE": "false" if no_plugin_runtime else "true",
        "BOX__ENABLED": "false",
        "API__HOST": "127.0.0.1",
        "API__PORT": "18899",
        "SYSTEM__ENABLE_ACCESS_CONTROL": "false",
    }
    if ONNX_MODEL.exists():
        env["KB_ONNX_MODEL"] = str(ONNX_MODEL)
    if EMBED_MODEL_DIR.exists():
        env["KB_MODEL_PATH"] = str(EMBED_MODEL_DIR)
    for key in list(os.environ):
        if key.startswith(("KB_", "RAG_")) and key not in env:
            os.environ.pop(key, None)
    os.environ.update(env)
    return {
        "root": str(root),
        "kb_root": str(TEST_KB_ROOT),
        "kb_root_readonly_reused": True,
        "onnx_model": env.get("KB_ONNX_MODEL"),
        "embed_model_dir": env.get("KB_MODEL_PATH"),
        "env": {k: v for k, v in env.items() if "KEY" not in k and "SECRET" not in k},
    }


def _db_rows_to_dicts(rows) -> list[dict]:  # noqa: ANN001
    return [dict(row._mapping) for row in rows]


async def run_smoke(args: argparse.Namespace, say) -> tuple[dict, dict]:  # noqa: ANN001
    result: dict = {
        "meta": {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pid": os.getpid(),
            "repo": str(REPO_ROOT),
            "python": sys.version.split()[0],
        },
        "no_plugin_runtime": bool(args.no_plugin_runtime),
        "pass": False,
    }
    checks: dict[str, bool] = {}
    root = Path(args.root).resolve() if args.root else Path(
        tempfile.mkdtemp(prefix="kb-next-v4-smoke-", dir="/tmp")
    )
    root.mkdir(parents=True, exist_ok=True)
    result["root"] = str(root)
    original_cwd = os.getcwd()
    ap = None
    try:
        say(f"BOOT start root={root} no_plugin_runtime={bool(args.no_plugin_runtime)}")
        result["root_info"] = prepare_root(root, bool(args.no_plugin_runtime))
        os.chdir(root)
        install_guards()
        say("GUARDS installed")

        from langbot.pkg.core import boot

        loop = asyncio.get_running_loop()
        started = time.time()
        ap = await boot.make_app(loop)
        result["boot_ok"] = True
        result["boot_elapsed_s"] = round(time.time() - started, 2)
        say(f"BOOT ok in {result['boot_elapsed_s']}s")

        from langbot_plugin.api.entities.builtin.runner.delivery import DeliveryContext
        from langbot_plugin.api.entities.builtin.runner.event import ActorContext
        from langbot_plugin.api.entities.builtin.runner.input import AgentInput

        from langbot.pkg.agent.runner.host_models import (
            AgentBinding,
            AgentEventEnvelope,
            BindingScope,
            DeliveryPolicy,
            ResourcePolicy,
            StatePolicy,
        )
        from langbot.pkg.agent.runner.id import BUILTIN_LOCAL_AGENT_RUNNER_ID
        from langbot.pkg.api.context import ExecutionContext
        from langbot.pkg.utils import constants
        from native_probe.deepseek_model import load_legacy_deepseek

        plugin_enabled = getattr(ap.plugin_connector, "is_enable_plugin", None)
        result["plugin_runtime"] = {
            "is_enable_plugin": plugin_enabled,
            "connector_type": type(ap.plugin_connector).__name__,
        }
        say(
            "PLUGIN_RUNTIME "
            + json.dumps(
                {"is_enable_plugin": plugin_enabled, "connector_type": type(ap.plugin_connector).__name__},
                ensure_ascii=False,
            )
        )

        workspace_binding = await ap.workspace_service.get_local_execution_binding()
        workspace_uuid = workspace_binding.workspace_uuid
        ctx = ExecutionContext(
            instance_uuid=constants.instance_id,
            workspace_uuid=workspace_uuid,
            placement_generation=workspace_binding.placement_generation,
        )
        result["workspace_uuid"] = workspace_uuid

        descriptor = await ap.runner_registry.get(ctx, BUILTIN_LOCAL_AGENT_RUNNER_ID)
        result["runner_registry"] = {
            "id": BUILTIN_LOCAL_AGENT_RUNNER_ID,
            "source": getattr(descriptor, "source", None),
        }

        if not (LEGACY_MODELS.exists() and LEGACY_SECRET.exists()):
            raise RuntimeError("旧 models.json / .models_secret 不存在，无法做真实 DeepSeek 冒烟")
        base_url, model_name, api_key = load_legacy_deepseek(str(LEGACY_MODELS), str(LEGACY_SECRET))
        SECRET_VALUE[0] = api_key
        result["model"] = {"name": model_name, "base_url": base_url, "key_loaded": bool(api_key)}
        say(f"MODEL_CONFIG name={model_name} key_loaded={bool(api_key)}")

        provider_uuid = await ap.provider_service.create_provider(
            ctx,
            {
                "name": "knowledgehub-v4-smoke-deepseek",
                "requester": "deepseek-chat-completions",
                "base_url": base_url,
                "api_keys": [api_key],
            },
        )
        model_uuid = await ap.llm_model_service.create_llm_model(
            ctx,
            {
                "name": model_name,
                "provider_uuid": provider_uuid,
                "abilities": ["func_call", "reasoning"],
                "extra_args": {},
            },
            auto_set_to_default_pipeline=False,
        )
        result["model"].update({"provider_uuid": provider_uuid, "model_uuid": model_uuid})

        # Real provider call: capture pid + call stack to prove in-process execution.
        runtime_model = await ap.model_mgr.get_model_by_uuid(ctx, model_uuid)
        runtime_provider = runtime_model.provider
        original_provider_invoke = runtime_provider.invoke_llm

        async def counted_provider_invoke(*p_args, **p_kwargs):
            STATS["model_calls"].append(
                {
                    "pid": os.getpid(),
                    "thread": threading.current_thread().name,
                    "stack": [frame.function for frame in inspect.stack()[:12]],
                    "model_name": getattr(getattr(runtime_model, "model_entity", None), "name", None),
                }
            )
            return await original_provider_invoke(*p_args, **p_kwargs)

        runtime_provider.invoke_llm = counted_provider_invoke

        # Tool execution: capture name/params/pid/stack/result for the trace.
        original_execute = ap.tool_mgr.execute_func_call

        async def counted_execute_func_call(*e_args, **e_kwargs):
            name = e_kwargs.get("name") or (e_args[0] if e_args else None)
            parameters = e_kwargs.get("parameters")
            entry = {
                "name": name,
                "parameters": (
                    json.loads(json.dumps(parameters, ensure_ascii=False, default=str)) if parameters else {}
                ),
                "pid": os.getpid(),
                "thread": threading.current_thread().name,
                "stack": [frame.function for frame in inspect.stack()[:16]],
            }
            try:
                value = await original_execute(*e_args, **e_kwargs)
            except BaseException as exc:
                entry["error"] = sanitize(f"{type(exc).__name__}: {exc}")
                STATS["tool_calls"].append(entry)
                raise
            text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
            entry["result_preview"] = sanitize(text[:400])
            entry["result_is_error"] = bool(text.startswith("ERROR:"))
            STATS["tool_calls"].append(entry)
            return value

        ap.tool_mgr.execute_func_call = counted_execute_func_call

        # MCP 已在第 11 步清退：没有 loader 才是正确状态，不能当作补丁失败。
        mcp_loader = getattr(ap.tool_mgr, 'mcp_tool_loader', None)
        STATS["mcp_loader_absent"] = mcp_loader is None
        if mcp_loader is not None:
            try:
                original_mcp_invoke = mcp_loader.invoke_tool
                original_mcp_get_tools = mcp_loader.get_tools

                async def counted_mcp_invoke(*m_args, **m_kwargs):
                    STATS["mcp_invoke_calls"] += 1
                    return await original_mcp_invoke(*m_args, **m_kwargs)

                async def counted_mcp_get_tools(*m_args, **m_kwargs):
                    STATS["mcp_get_tools_calls"] += 1
                    return await original_mcp_get_tools(*m_args, **m_kwargs)

                mcp_loader.invoke_tool = counted_mcp_invoke
                mcp_loader.get_tools = counted_mcp_get_tools
            except Exception as exc:  # noqa: BLE001
                _patch_error("mcp", exc)

        conversation_id = f"v4-conv-{os.getpid()}"
        event_id = f"v4-evt-{os.getpid()}"
        event = AgentEventEnvelope(
            event_id=event_id,
            event_type="message.received",
            source="api",
            workspace_id=workspace_uuid,
            conversation_id=conversation_id,
            actor=ActorContext(actor_type="user", actor_id="user-1", actor_name="V4"),
            input=AgentInput(text=PROMPT, contents=[], attachments=[]),
            delivery=DeliveryContext(surface="api", automatic_reply=False, supports_streaming=False),
        )
        runner_config = {
            "model": {"primary": model_uuid, "fallbacks": [], "reasoning": {}},
            "knowledge-bases": [],
            "box-enabled": False,
            "max-tool-iterations": 5,
            "timeout": 120,
            "tool-execution-mode": "serial",
            "remove-think": True,
        }
        binding = AgentBinding(
            binding_id="agent_v4_smoke_builtin",
            scope=BindingScope(scope_type="agent", scope_id="v4-smoke-agent"),
            event_types=["message.received"],
            runner_id=BUILTIN_LOCAL_AGENT_RUNNER_ID,
            runner_config=runner_config,
            resource_policy=ResourcePolicy(allowed_tool_names=["kb_search"], allow_all_tools=False),
            state_policy=StatePolicy(),
            delivery_policy=DeliveryPolicy(
                enable_streaming=False, enable_reply=False, enable_interactions=False
            ),
            agent_id=None,
            processor_type="agent",
            processor_id=None,
        )

        run_started = time.time()
        items = []
        run_error = None
        try:
            async for item in ap.agent_run_orchestrator.run(
                event, binding, adapter_context={"_execution_context": ctx}
            ):
                items.append(item)
        except BaseException as exc:  # noqa: BLE001
            run_error = sanitize(f"{type(exc).__name__}: {exc}")
            say("RUN_TRACEBACK " + sanitize(traceback.format_exc())[:4000])

        texts = [
            content_text(getattr(item, "content", None))
            for item in items
        ]
        assistant_text = sanitize("\n".join(text for text in texts if text))
        result["run"] = {
            "elapsed_s": round(time.time() - run_started, 2),
            "items": len(items),
            "error": run_error,
            "item_types": [type(item).__name__ for item in items],
            "assistant_text": assistant_text[:1200],
        }

        # ----- ledger: agent_run / agent_run_event / transcript -----
        import sqlalchemy

        async with ap.persistence_mgr.get_db_engine().connect() as conn:
            run_rows = _db_rows_to_dicts(
                (
                    await conn.execute(
                        sqlalchemy.text(
                            "select run_id, runner_id, status, status_reason, workspace_id, conversation_id "
                            "from agent_run order by id"
                        )
                    )
                ).all()
            )
            event_rows = _db_rows_to_dicts(
                (
                    await conn.execute(
                        sqlalchemy.text(
                            "select run_id, sequence, type, source from agent_run_event order by sequence"
                        )
                    )
                ).all()
            )
            transcript_rows = _db_rows_to_dicts(
                (
                    await conn.execute(
                        sqlalchemy.text(
                            "select transcript_id, event_id, role, conversation_id, run_id, content "
                            "from transcript order by id"
                        )
                    )
                ).all()
            )
        for row in transcript_rows:
            row["content"] = sanitize(row.get("content") or "")[:160]
        result["ledger"] = {
            "agent_run": run_rows,
            "agent_run_event": event_rows,
            "transcript": transcript_rows,
        }

        # ----- assertions -----
        pid = os.getpid()
        invoker_object_id = id(ap.agent_run_orchestrator.invoker)
        model_pids = sorted({call["pid"] for call in STATS["model_calls"]})
        tool_pids = sorted({call["pid"] for call in STATS["tool_calls"]})
        invoker_pids = sorted({call["pid"] for call in STATS["invoker_calls"]})
        runner_pids = sorted({call["pid"] for call in STATS["native_runner_invocations"]})
        kb_calls = [call for call in STATS["tool_calls"] if call["name"] == "kb_search"]

        checks["boot_ok"] = bool(result.get("boot_ok"))
        checks["runner_registry_builtin"] = result["runner_registry"]["source"] == "builtin"
        if args.no_plugin_runtime:
            checks["plugin_runtime_disabled"] = plugin_enabled is False
        else:
            checks["plugin_runtime_running"] = plugin_enabled is True
        checks["guards_installed"] = not STATS["patch_errors"]
        checks["model_call_ok"] = len(STATS["model_calls"]) >= 1
        checks["kb_search_called"] = bool(kb_calls)
        checks["kb_search_returned_hits"] = any(
            "来源：" in (call.get("result_preview") or "") for call in kb_calls
        )
        checks["tool_result_ok"] = bool(kb_calls) and all(
            not call.get("error") and not call.get("result_is_error") for call in kb_calls
        )
        checks["no_8765_8766_self_call"] = not STATS["forbidden_socket_attempts"]
        checks["no_mcp_self_call"] = (
            STATS["mcp_loader_absent"]
            and STATS["mcp_invoke_calls"] == 0
            and STATS["mcp_get_tools_calls"] == 0
        )
        checks["plugin_rpc_zero"] = all(
            [
                STATS["connector_run_runner_calls"] == 0,
                STATS["connector_list_runners_calls"] == 0,
                STATS["connector_wait_runner_plugin_calls"] == 0,
                STATS["runner_api_proxy_inits"] == 0,
                STATS["websocket_connects"] == 0,
                STATS["ws_controller_inits"] == 0,
            ]
        )
        checks["same_process_model"] = bool(STATS["model_calls"]) and model_pids == [pid]
        checks["same_process_tool"] = bool(STATS["tool_calls"]) and tool_pids == [pid]
        checks["same_process_invoker"] = bool(STATS["invoker_calls"]) and invoker_pids == [pid]
        checks["same_process_native_runner"] = (
            bool(STATS["native_runner_invocations"]) and runner_pids == [pid]
        )
        checks["same_process_main_thread"] = all(
            call.get("thread") == "MainThread"
            for call in (
                STATS["model_calls"]
                + STATS["tool_calls"]
                + STATS["invoker_calls"]
                + STATS["native_runner_invocations"]
            )
        )
        checks["invoker_object_matches_orchestrator"] = bool(STATS["invoker_calls"]) and all(
            call["invoker_object_id"] == invoker_object_id for call in STATS["invoker_calls"]
        )
        checks["tool_stack_has_call_tool"] = bool(kb_calls) and all(
            ("call_tool" in call.get("stack", []) or "execute_func_call" in call.get("stack", []))
            for call in kb_calls
        )
        checks["model_stack_has_invoke_llm"] = bool(STATS["model_calls"]) and all(
            "invoke_llm" in call.get("stack", []) for call in STATS["model_calls"]
        )
        checks["builtin_invoker_path"] = any(
            call["source"] == "builtin"
            and call["descriptor_id"] == BUILTIN_LOCAL_AGENT_RUNNER_ID
            and call["invoker_object_id"] == invoker_object_id
            for call in STATS["invoker_calls"]
        )
        checks["native_runner_invoked"] = len(STATS["native_runner_invocations"]) >= 1
        checks["run_completed_without_error"] = run_error is None and bool(assistant_text.strip())

        run_ids = {row["run_id"] for row in run_rows}
        event_types = {row["type"] for row in event_rows}
        roles = {row["role"] for row in transcript_rows}
        checks["ledger_agent_run_written"] = (
            len(run_rows) == 1
            and run_rows[0]["status"] == "completed"
            and run_rows[0]["runner_id"] == BUILTIN_LOCAL_AGENT_RUNNER_ID
        )
        checks["ledger_agent_run_event_written"] = (
            len(run_rows) == 1
            and len(event_rows) >= 4
            and {row["run_id"] for row in event_rows} == run_ids
            and {"tool.call.started", "tool.call.completed", "message.completed", "run.completed"}
            <= event_types
        )
        checks["ledger_transcript_written"] = (
            len(transcript_rows) == 2
            and roles == {"user", "assistant"}
            and all(row["conversation_id"] == conversation_id for row in transcript_rows)
            and any(row["role"] == "user" and row["event_id"] == event_id for row in transcript_rows)
            and any(
                row["role"] == "assistant" and row["run_id"] in run_ids for row in transcript_rows
            )
        )

        result["same_process"] = {
            "driver_pid": pid,
            "model_call_pids": model_pids,
            "tool_call_pids": tool_pids,
            "invoker_call_pids": invoker_pids,
            "native_runner_pids": runner_pids,
            "tool_threads": [call["thread"] for call in STATS["tool_calls"]],
            "invoker_object_id": STATS["invoker_calls"][0]["invoker_object_id"]
            if STATS["invoker_calls"]
            else None,
            "orchestrator_invoker_object_id": invoker_object_id,
            "invoker_object_matches_orchestrator": checks["invoker_object_matches_orchestrator"],
            "native_runner_object_ids": [
                call["runner_object_id"] for call in STATS["native_runner_invocations"]
            ],
            "tool_stack_has_call_tool": checks["tool_stack_has_call_tool"],
            "model_stack_has_invoke_llm": checks["model_stack_has_invoke_llm"],
        }
        checks["no_fatal_error"] = True
    except BaseException as exc:  # noqa: BLE001
        result["fatal"] = sanitize(f"{type(exc).__name__}: {exc}")
        say("FATAL " + sanitize(traceback.format_exc())[:4000])
    finally:
        if ap is not None:
            try:
                await ap.shutdown()
                result["shutdown_ok"] = True
            except BaseException as exc:  # noqa: BLE001
                result["shutdown_ok"] = False
                result["shutdown_error"] = sanitize(f"{type(exc).__name__}: {exc}")
        try:
            os.chdir(original_cwd)
        except OSError:
            pass
        if not args.keep_root:
            shutil.rmtree(root, ignore_errors=True)
        checks["no_fatal_error"] = "fatal" not in result

    result["checks"] = checks
    result["stats"] = STATS
    result["pass"] = bool(checks) and all(checks.values())
    return result, checks


class Reporter:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def say(self, text: object) -> None:
        line = sanitize(text)
        print(line, flush=True)
        self.lines.append(line)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def _print_summary(reporter: Reporter, result: dict, checks: dict) -> None:
    stats = result.get("stats", STATS)
    pid = os.getpid()
    model_name = (result.get("model") or {}).get("name")
    rpc_counts = {
        "plugin_connector.run_runner": stats["connector_run_runner_calls"],
        "plugin_connector.list_runners": stats["connector_list_runners_calls"],
        "plugin_connector.wait_for_runner_plugin": stats["connector_wait_runner_plugin_calls"],
        "RunnerAPIProxy.__init__": stats["runner_api_proxy_inits"],
        "websocket.connect": stats["websocket_connects"],
        "WebSocketClientController.__init__": stats["ws_controller_inits"],
        "mcp.invoke_tool": stats["mcp_invoke_calls"],
        "mcp.get_tools": stats["mcp_get_tools_calls"],
    }
    rpc_counts["total"] = sum(rpc_counts.values())
    tool_trace = [
        {
            "name": call["name"],
            "pid": call["pid"],
            "thread": call["thread"],
            "parameters": call.get("parameters"),
            "error": call.get("error"),
            "result_is_error": call.get("result_is_error"),
            "preview": (call.get("result_preview") or "")[:180],
            "stack": call.get("stack", [])[:10],
        }
        for call in stats["tool_calls"]
    ]
    ledger = result.get("ledger", {})
    runs = ledger.get("agent_run", [])
    events = ledger.get("agent_run_event", [])
    transcripts = ledger.get("transcript", [])

    reporter.say(f"PID {pid}")
    reporter.say(f"MODEL {model_name}")
    reporter.say(
        "TOOL_CALL_TRACE "
        + json.dumps(tool_trace, ensure_ascii=False)
    )
    reporter.say("PLUGIN_RPC_COUNTERS " + json.dumps(rpc_counts, ensure_ascii=False))
    reporter.say("SAME_PROCESS " + json.dumps(result.get("same_process", {}), ensure_ascii=False))
    reporter.say(
        "LEDGER "
        + json.dumps(
            {
                "agent_run": [
                    {
                        "run_id": row.get("run_id"),
                        "runner_id": row.get("runner_id"),
                        "status": row.get("status"),
                        "conversation_id": row.get("conversation_id"),
                    }
                    for row in runs
                ],
                "agent_run_event": [
                    {"sequence": row.get("sequence"), "type": row.get("type"), "run_id": row.get("run_id")}
                    for row in events
                ],
                "transcript": [
                    {
                        "role": row.get("role"),
                        "event_id": row.get("event_id"),
                        "run_id": row.get("run_id"),
                        "preview": (row.get("content") or "")[:80],
                    }
                    for row in transcripts
                ],
                "complete": all(
                    [
                        bool(checks.get("ledger_agent_run_written")),
                        bool(checks.get("ledger_agent_run_event_written")),
                        bool(checks.get("ledger_transcript_written")),
                    ]
                ),
            },
            ensure_ascii=False,
        )
    )
    reporter.say(
        "ASSISTANT "
        + sanitize((result.get("run") or {}).get("assistant_text") or "")[:300].replace("\n", " ")
    )
    reporter.say(
        "SOCKET_CONNECTS "
        + json.dumps(
            {
                "total": len(stats["socket_connects"]),
                "forbidden_8765_8766": len(stats["forbidden_socket_attempts"]),
                "targets": stats["socket_connects"][:20],
            },
            ensure_ascii=False,
        )
    )
    if result.get("fatal"):
        reporter.say("FATAL " + sanitize(result["fatal"]))
    for key, value in checks.items():
        reporter.say(f"CHECK {key} = {value}")
    reporter.say(f"RESULT {'PASS' if result.get('pass') else 'FAIL'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="V4 原生主 Agent 真实链路冒烟（手册 16.1）")
    parser.add_argument(
        "--no-plugin-runtime",
        action="store_true",
        help="禁用 Plugin Runtime（PLUGIN__ENABLE=false），断言 0 plugin RPC",
    )
    parser.add_argument("--root", default=None, help="临时数据根（默认新建 /tmp/kb-next-v4-smoke-*）")
    parser.add_argument("--keep-root", action="store_true", help="运行结束保留临时根（默认清理）")
    parser.add_argument("--transcript", default=None, help="把脱敏后的完整输出写到此文件")
    args = parser.parse_args()

    transcript = Path(args.transcript).resolve() if args.transcript else None
    reporter = Reporter()
    result, checks = asyncio.run(run_smoke(args, reporter.say))
    _print_summary(reporter, result, checks)
    reporter.say(
        "NOTE ledger=agent_run/agent_run_event/transcript; "
        "socket guard blocks 127.0.0.1:8765/8766; secrets are redacted"
    )
    if transcript is not None:
        reporter.write(transcript)
        print(f"TRANSCRIPT {transcript}", flush=True)
    return 0 if result.get("pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
