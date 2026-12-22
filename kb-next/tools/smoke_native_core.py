#!/usr/bin/env python3
"""原生 AgentLoop 同进程冒烟（第 0 步 V0A 带入第 2 步产品仓库）。

V0A 口径见 docs/evidence/step-0/GATE-0.md；复跑证据写到 docs/evidence/step-2/。
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

DEFAULT_LOCALAGENT = REPO_ROOT / "src" / "langbot" / "pkg" / "agent" / "native" / "localagent"
DEFAULT_KB_ROOT = Path("/vol2/@appdata/trim.knowledgehub/kb-next-dev/step-2-native")
DEFAULT_MODELS_CFG = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/models.json")
DEFAULT_MODELS_SECRET = Path("/vol2/@appdata/trim.knowledgehub/rag-stack/data/config/.models_secret")

# A-38：localagent/ 只保留 manifest（不再把旧源码副本加入 sys.path）；
# 运行时代码统一用已移植的 langbot.pkg.agent.native。
LOCALAGENT_SRC = Path(os.environ.get("LOCALAGENT_SRC", str(DEFAULT_LOCALAGENT)))

from langbot_plugin.api.entities.builtin.provider.message import Message  # noqa: E402
from langbot_plugin.api.entities.builtin.resource.tool import LLMTool  # noqa: E402
from langbot.pkg.agent.native import (  # noqa: E402
    AgentLoop,
    AgentLoopEventType,
    LangBotContextHooks,
    LangBotModelAdapter,
    LangBotToolExecutor,
)
from langbot.pkg.agent.native.context_pipeline import ContextBudget, ContextCompactor  # noqa: E402

from native_probe.deepseek_model import DeepSeekModel, load_legacy_deepseek  # noqa: E402
from native_probe.guards import RuntimeGuards  # noqa: E402
from native_probe.host_api import NativeHostAPI  # noqa: E402
from native_probe.scripted_model import ScriptedModel  # noqa: E402

KB_TOOL_NAME = "kb_search"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def content_text(content) -> str:  # noqa: ANN001
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for item in content:
        if getattr(item, "type", None) == "text":
            parts.append(getattr(item, "text", "") or "")
    return "".join(parts)


def ensure_test_kb(kb_root: Path) -> Path:
    resolved = kb_root.resolve()
    if "kb-next-dev" not in resolved.parts:
        raise SystemExit(f"拒绝写测试根：{resolved} 不在 kb-next-dev 下")
    data_dir = resolved / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    kb_file = data_dir / "kb.json"
    kb_file.write_text(
        json.dumps(
            [
                {
                    "id": "doc-1",
                    "title": "网络安全等级保护要点",
                    "text": (
                        "网络安全等级保护制度要求落实定级、备案、建设整改、等级测评和监督检查。"
                        "第三级的核心要求包括身份鉴别、访问控制、安全审计、入侵防范和集中管控。"
                    ),
                },
                {
                    "id": "doc-2",
                    "title": "数据分类分级指南",
                    "text": "数据分类分级按重要程度和敏感程度划分，核心数据、重要数据和一般数据采取不同保护措施。",
                },
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return kb_file


def build_kb_tool(kb_file: Path) -> tuple[LLMTool, dict]:
    def kb_search(query: str) -> dict:
        docs = json.loads(kb_file.read_text(encoding="utf-8"))
        needle = query.strip().lower()
        hits = []
        for doc in docs:
            haystack = (doc["title"] + "\n" + doc["text"]).lower()
            if needle in haystack:
                hits.append(
                    {
                        "id": doc["id"],
                        "title": doc["title"],
                        "snippet": doc["text"][:160],
                    }
                )
        return {"query": query, "hits": hits, "pid": os.getpid()}

    async def placeholder(**kwargs):  # noqa: ANN003
        return kwargs

    tool = LLMTool(
        name=KB_TOOL_NAME,
        human_desc="在本地测试知识索引中检索相关段落",
        description="在本地测试知识索引中检索相关段落。参数 query 为检索词。",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "检索词"}},
            "required": ["query"],
        },
        func=placeholder,
    )
    return tool, {KB_TOOL_NAME: kb_search}


@dataclass
class LoopRun:
    events: list
    final_message: Message | None
    success: bool
    updates_by_turn: dict[int, list[str]]

    def last_update(self, turn: int) -> str:
        updates = self.updates_by_turn.get(turn) or []
        return updates[-1] if updates else ""


async def run_loop(loop: AgentLoop, timeout: float = 30.0) -> LoopRun:
    async def consume() -> list:
        return [event async for event in loop.run()]

    events = await asyncio.wait_for(consume(), timeout=timeout)
    final_message: Message | None = None
    updates_by_turn: dict[int, list[str]] = defaultdict(list)
    turn = -1
    for event in events:
        if event.type == AgentLoopEventType.TURN_START:
            turn += 1
        elif event.type == AgentLoopEventType.MESSAGE_UPDATE and event.chunk is not None:
            updates_by_turn[turn].append(content_text(event.chunk.content))
        elif (
            event.type == AgentLoopEventType.MESSAGE_END
            and event.message is not None
            and event.message.role == "assistant"
            and not event.message.tool_calls
        ):
            final_message = event.message
    success = bool(events) and events[-1].type == AgentLoopEventType.AGENT_END
    return LoopRun(events=events, final_message=final_message, success=success, updates_by_turn=updates_by_turn)


def event_summary(events: list) -> list[str]:
    return [f"{event.type.value}" for event in events]


def make_loop(
    *,
    model,
    tools: list,
    tool_funcs: dict,
    session_id: str,
    model_id: str,
    messages: list,
    streaming: bool = True,
    max_tool_iterations: int = 3,
    hooks=None,
) -> tuple[AgentLoop, NativeHostAPI]:
    api = NativeHostAPI(model=model, tools=tool_funcs, session_id=session_id, model_id=model_id)
    loop = AgentLoop(
        model_adapter=LangBotModelAdapter(api),
        tool_executor=LangBotToolExecutor(api, {KB_TOOL_NAME}),
        model_ids=[model_id],
        messages=messages,
        tools=tools,
        streaming=streaming,
        max_tool_iterations=max_tool_iterations,
        hooks=hooks,
    )
    return loop, api


async def test_scripted_core(tools: list, tool_funcs: dict, kb_file: Path) -> dict:
    query = "网络安全等级保护"
    model = ScriptedModel(default_query=query, chunk_delay=0.0)
    messages = [
        Message(role="system", content="你是知识中枢测试助手。需要事实时先调用 kb_search。"),
        Message(role="user", content="上一轮：请介绍一下知识中枢。"),
        Message(role="assistant", content="上一轮：知识中枢是一个本地知识库应用。"),
        Message(role="user", content=f"请检索《{query}》，然后给出要点。"),
    ]
    loop, api = make_loop(
        model=model,
        tools=tools,
        tool_funcs=tool_funcs,
        session_id="main",
        model_id="scripted-local-model",
        messages=messages,
        streaming=True,
    )
    run = await run_loop(loop)

    require(run.success, f"主循环未成功结束，末事件={event_summary(run.events)[-1:]}")
    require(len(api.model_calls) == 2, f"期望 2 次模型 turn，实际 {len(api.model_calls)}")
    require(len(api.tool_calls) == 1, f"期望 1 次 kb_search，实际 {len(api.tool_calls)}")
    require(api.tool_calls[0]["pid"] == os.getpid(), "工具不在当前进程执行")
    require(all(call["pid"] == os.getpid() for call in api.model_calls), "模型调用不在当前进程")
    require(all(call["session_id"] == "main" for call in api.model_calls), "模型调用 session 串线")

    first_messages = api.messages_seen[0]
    require([m.role for m in first_messages] == ["system", "user", "assistant", "user"], "首轮上下文角色顺序不对")
    require("上一轮：请介绍一下知识中枢。" in content_text(first_messages[1].content), "历史用户消息丢失")
    require("上一轮：知识中枢是一个本地知识库应用。" in content_text(first_messages[2].content), "历史助手消息丢失")

    second_messages = api.messages_seen[1]
    require(
        [m.role for m in second_messages] == ["system", "user", "assistant", "user", "assistant", "tool"],
        "第二轮上下文角色顺序不对",
    )
    require(second_messages[-1].tool_call_id == "call_step0_kb_001", "工具结果未绑定 tool_call_id")
    require(query in content_text(second_messages[-1].content), "工具结果未进入第二轮上下文")
    require(query in api.tool_calls[0]["result_preview"], "kb_search 结果未包含测试语料")

    final_text = content_text(run.final_message.content) if run.final_message else ""
    require(final_text, "最终 assistant 文本为空")
    require(query in final_text, "最终回答未包含检索主题")
    snapshots = run.updates_by_turn.get(1, [])
    require(len(snapshots) >= 2, f"最终 turn 的流式快照不足 2 个：{snapshots!r}")
    # LangBotModelAdapter/AgentLoop feed cumulative visible snapshots across turns
    # (`visible_prefix`). The final snapshot therefore contains the tool-turn
    # preamble plus the final answer, while `final_message.content` is only the
    # final assistant message. Product SSE must translate this to the legacy
    # contract at step 7; step 0 records the real core behaviour.
    require(final_text in snapshots[-1], "流式末次快照未包含最终 assistant 文本")
    require(snapshots[-1].startswith("我先查一下知识库。"), "流式快照未保留上一 turn 的可见前缀")

    return {
        "name": "core",
        "passed": True,
        "final_text": final_text,
        "model_calls": [
            {"stage": call["stage"], "model_id": call["model_id"],
             "pid": call["pid"],
             "roles": [m["role"] for m in call["messages"]]}
            for call in api.model_calls
        ],
        "tool_calls": api.tool_calls,
        "stream_snapshots_by_turn": {str(k): v for k, v in run.updates_by_turn.items()},
        "event_types": event_summary(run.events),
        "pid": os.getpid(),
    }


class CharTokenCounter:
    """仅用于第 0 步演示上下文预算，不是产品 tokenizer。"""

    async def count(self, messages: list) -> int:
        total = 0
        for message in messages:
            total += 8
            total += len(content_text(message.content))
            for tool_call in message.tool_calls or []:
                total += len(tool_call.function.arguments) + len(tool_call.function.name) + 8
        return total


async def test_context_budget(tools: list, tool_funcs: dict) -> dict:
    query = "网络安全等级保护"
    old_user = "OLD-USER " + "甲" * 400
    old_assistant = "OLD-ASSISTANT " + "乙" * 400
    counter = CharTokenCounter()
    hooks = LangBotContextHooks(
        ContextCompactor(
            ContextBudget(window_tokens=800, reserve_tokens=50, keep_recent_tokens=400, summary_tokens=100),
            token_counter=counter,
        )
    )
    model = ScriptedModel(default_query=query, chunk_delay=0.0)
    loop, api = make_loop(
        model=model,
        tools=tools,
        tool_funcs=tool_funcs,
        session_id="context-budget",
        model_id="scripted-local-model",
        messages=[
            Message(role="system", content="你是知识中枢测试助手。"),
            Message(role="user", content=old_user),
            Message(role="assistant", content=old_assistant),
            Message(role="user", content=f"请检索《{query}》，然后回答。"),
        ],
        streaming=True,
        hooks=hooks,
    )
    run = await run_loop(loop)
    require(run.success, "上下文预算场景未成功结束")
    require(len(api.model_calls) == 2, f"上下文预算场景模型调用异常：{len(api.model_calls)}")
    require(len(api.tool_calls) == 1, f"上下文预算场景工具调用异常：{len(api.tool_calls)}")
    first_prepared = api.messages_seen[0]
    require(
        any("<conversation_summary>" in content_text(m.content) for m in first_prepared),
        "上下文预算未触发压缩（模型首轮未见 summary）",
    )
    require(
        any(m.role == "user" and query in content_text(m.content) for m in first_prepared),
        "压缩后当前用户消息丢失",
    )
    require(
        any(m.role == "tool" for m in api.messages_seen[1]),
        "压缩后工具结果未进入第二轮",
    )
    final_text = content_text(run.final_message.content) if run.final_message else ""
    require(query in final_text, "上下文预算场景最终回答未包含检索主题")
    return {
        "name": "context_budget",
        "passed": True,
        "prepared_roles_turn_1": [m.role for m in first_prepared],
        "prepared_chars_turn_1": [len(content_text(m.content)) for m in first_prepared],
        "summary_present": True,
        "tool_result_retained_turn_2": True,
        "model_calls": len(api.model_calls),
        "tool_calls": len(api.tool_calls),
        "final_text": final_text,
    }


async def test_cancellation(tools: list, tool_funcs: dict) -> dict:
    model = ScriptedModel(default_query="网络安全等级保护", chunk_delay=5.0)
    loop, api = make_loop(
        model=model,
        tools=tools,
        tool_funcs=tool_funcs,
        session_id="cancel",
        model_id="scripted-local-model",
        messages=[Message(role="user", content="请检索《网络安全等级保护》。")],
        streaming=True,
    )
    task = asyncio.create_task(run_loop(loop, timeout=20.0))
    await asyncio.wait_for(model.started.wait(), timeout=5.0)
    started = time.monotonic()
    task.cancel()
    cancelled = False
    try:
        await task
    except asyncio.CancelledError:
        cancelled = True
    elapsed = time.monotonic() - started
    require(cancelled, "取消未传播为 CancelledError")
    require(elapsed < 1.5, f"取消耗时过长：{elapsed:.3f}s")
    require(len(api.tool_calls) == 0, "取消后仍执行了工具")
    require(len(api.model_calls) == 1, f"取消后模型调用次数异常：{len(api.model_calls)}")

    return {
        "name": "cancel",
        "passed": True,
        "cancel_elapsed_seconds": round(elapsed, 3),
        "tool_calls": 0,
        "model_calls": len(api.model_calls),
    }


async def test_concurrency(tools: list, tool_funcs: dict) -> dict:
    scenarios = [
        ("concurrent-a", "网络安全等级保护"),
        ("concurrent-b", "数据分类分级"),
    ]
    runs = {}
    for session_id, query in scenarios:
        model = ScriptedModel(default_query=query, chunk_delay=0.03)
        loop, api = make_loop(
            model=model,
            tools=tools,
            tool_funcs=tool_funcs,
            session_id=session_id,
            model_id="scripted-local-model",
            messages=[Message(role="user", content=f"请检索《{query}》。")],
            streaming=True,
        )
        runs[session_id] = (query, loop, api)

    started = time.monotonic()
    results = await asyncio.gather(
        *[run_loop(_loop, timeout=30.0) for _query, _loop, _api in runs.values()]
    )
    elapsed = time.monotonic() - started
    details = {}
    for (session_id, (_query, _loop, api)), run in zip(runs.items(), results):
        query = runs[session_id][0]
        require(run.success, f"{session_id} 并发运行失败")
        require(
            len(api.tool_calls) == 1,
            f"{session_id} 工具调用次数异常：{len(api.tool_calls)}；"
            f"model_calls={len(api.model_calls)}；"
            f"final={content_text(run.final_message.content) if run.final_message else None!r}",
        )
        final_text = content_text(run.final_message.content) if run.final_message else ""
        require(query in final_text, f"{session_id} 最终文本未包含自己的检索词")
        other = [q for _sid, (q, _l, _a) in runs.items() if q != query][0]
        require(other not in final_text, f"{session_id} 最终文本串入了另一会话的检索词")
        require(all(call["session_id"] == session_id for call in api.model_calls), f"{session_id} 模型记录串线")
        details[session_id] = {
            "query": query,
            "model_calls": len(api.model_calls),
            "tool_calls": len(api.tool_calls),
            "final_text": final_text,
            "tool_session_ids": [call["session_id"] for call in api.tool_calls],
        }
    return {
        "name": "concurrency",
        "passed": True,
        "elapsed_seconds": round(elapsed, 3),
        "sessions": details,
    }


async def test_real_model(tools: list, tool_funcs: dict, *, models_cfg: Path, models_secret: Path) -> dict:
    base_url, model_name, api_key = load_legacy_deepseek(str(models_cfg), str(models_secret))
    model = DeepSeekModel(base_url=base_url, model=model_name, api_key=api_key, timeout=120.0)
    query = "网络安全等级保护"
    loop, api = make_loop(
        model=model,
        tools=tools,
        tool_funcs=tool_funcs,
        session_id="real",
        model_id=model_name,
        messages=[
            Message(role="system",
                    content="你是知识中枢的原生 Agent 测试助手。"
                            "涉及知识库的问题，先调用 kb_search 再回答。"),
            Message(role="user", content=f"请必须调用 kb_search 工具检索《{query}》，然后用一句话回答要点。"),
        ],
        streaming=False,
        max_tool_iterations=3,
    )
    try:
        run = await asyncio.wait_for(run_loop(loop, timeout=130.0), timeout=140.0)
    finally:
        await model.aclose()

    require(run.success, f"真实模型运行失败：{event_summary(run.events)[-3:]}")
    final_text = content_text(run.final_message.content) if run.final_message else ""
    require(final_text, "真实模型最终回答为空")
    return {
        "name": "real_model",
        "passed": True,
        "provider_base_url": base_url,
        "model": model_name,
        "model_call_count": len(api.model_calls),
        "tool_call_count": len(api.tool_calls),
        "real_tool_used": bool(api.tool_calls),
        "final_text": final_text,
        "usage": api.model_usage,
        "pid": os.getpid(),
    }


def environment_metadata() -> dict:
    from langbot.pkg.product.version import UPSTREAM_COMMIT, UPSTREAM_VERSION

    repo_commit = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    repo_commit_value = repo_commit.stdout.strip() if repo_commit.returncode == 0 else "unknown"
    try:
        plugin_version = importlib.metadata.version("langbot-plugin")
    except importlib.metadata.PackageNotFoundError:
        plugin_version = None
    manifest = (LOCALAGENT_SRC / "manifest.yaml").read_text(encoding="utf-8")
    localagent_version = None
    for line in manifest.splitlines():
        if line.strip().startswith("version:"):
            localagent_version = line.strip().split(":", 1)[1].strip()
            break
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pid": os.getpid(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "upstream_name": "LangBot",
        "upstream_version": UPSTREAM_VERSION,
        "upstream_commit": UPSTREAM_COMMIT,
        "repo_commit": repo_commit_value,
        "localagent_src": str(LOCALAGENT_SRC),
        "localagent_version": localagent_version,
        "langbot_plugin_version": plugin_version,
        "repo_root": str(REPO_ROOT),
    }


async def run(args: argparse.Namespace) -> dict:
    kb_file = ensure_test_kb(args.kb_root)
    tool, tool_funcs = build_kb_tool(kb_file)
    tools = [tool]

    report: dict = {"metadata": environment_metadata(), "kb_file": str(kb_file), "tests": []}
    with RuntimeGuards(local_service_ports=(8765, 8766, 8767)) as guards:
        report["tests"].append(await test_scripted_core(tools, tool_funcs, kb_file))
        report["tests"].append(await test_context_budget(tools, tool_funcs))
        report["tests"].append(await test_cancellation(tools, tool_funcs))
        report["tests"].append(await test_concurrency(tools, tool_funcs))
        if args.real:
            report["tests"].append(
                await test_real_model(
                    tools,
                    tool_funcs,
                    models_cfg=args.legacy_models_config,
                    models_secret=args.legacy_models_secret,
                )
            )

    guard_summary = guards.state.summary()
    report["guards"] = guard_summary
    require(guard_summary["plugin_proxy_init_attempts"] == 0, "发生了 RunnerAPIProxy 实例化")
    require(guard_summary["ws_connection_init_attempts"] == 0, "发生了 Plugin Runtime WebSocket 初始化")
    require(guard_summary["subprocess_attempts"] == 0, "运行期间启动了子进程")
    require(guard_summary["blocked_local_service_connects"] == 0, "发生了被禁止的本机服务/MCP 连接")
    require(not guard_summary["local_connects"]
            or all(c["port"] not in (8765, 8766, 8767)
                   for c in guard_summary["local_connects"]),
            "连接了本机旧服务端口")
    old_data_writes = [p for p in guards.state.write_paths if str(p).startswith(str(DEFAULT_MODELS_CFG.parents[1]))]
    require(not old_data_writes, f"写入了旧数据目录：{old_data_writes[:3]}")
    report["guards"]["old_data_writes"] = old_data_writes
    report["passed"] = True
    return report


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-plugin-runtime", action="store_true", help="断言不使用 Plugin Runtime（第 0 步固定开启）")
    parser.add_argument("--real", action="store_true", help="额外运行一次真实 DeepSeek 模型调用")
    parser.add_argument("--kb-root", type=Path, default=DEFAULT_KB_ROOT)
    parser.add_argument("--evidence-dir", type=Path, default=REPO_ROOT / "docs" / "evidence" / "step-2")
    parser.add_argument("--legacy-models-config", type=Path, default=DEFAULT_MODELS_CFG)
    parser.add_argument("--legacy-models-secret", type=Path, default=DEFAULT_MODELS_SECRET)
    return parser.parse_args(argv)


def write_report(report: dict, evidence_dir: Path) -> Path:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    path = evidence_dir / "report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if not args.no_plugin_runtime:
        print("必须显式传入 --no-plugin-runtime（V0A 口径）", file=sys.stderr)
        return 2
    report: dict = {"metadata": environment_metadata(), "tests": [], "passed": False}
    try:
        report = asyncio.run(run(args))
    except Exception:
        report["passed"] = False
        report["traceback"] = traceback.format_exc()
        write_report(report, args.evidence_dir)
        print(report["traceback"], file=sys.stderr)
        return 1
    path = write_report(report, args.evidence_dir)
    for test in report["tests"]:
        print(f"PASS {test['name']}")
    print(f"guards: {json.dumps(report['guards'], ensure_ascii=False)}")
    print(f"report: {path}")
    print("PASS native core (V0A inherited, step 2)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
