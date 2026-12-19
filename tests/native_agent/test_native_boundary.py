"""Boundary checks for the native agent kernel."""

from __future__ import annotations

from pathlib import Path

NATIVE = Path(__file__).resolve().parents[2] / "src" / "langbot" / "pkg" / "agent" / "native"


def test_native_runtime_sources_have_no_plugin_runtime_proxy_dependency():
    forbidden = ("RunnerAPIProxy", "plugin_connector", "PluginRuntimeConnector", "proxies.runner", "run_runner")
    offenders = []
    for path in sorted(NATIVE.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                offenders.append(f"{path.name}: {token}")
    assert offenders == []


def test_native_package_exports_runner_and_loop():
    import langbot.pkg.agent.native as native

    for name in (
        "AgentLoop",
        "LangBotModelAdapter",
        "LangBotToolExecutor",
        "LangBotContextHooks",
        "NativeAgentRunner",
        "ToolCallRequest",
        "ToolExecutionMode",
    ):
        assert hasattr(native, name), name
