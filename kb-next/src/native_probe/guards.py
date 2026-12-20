"""第 0 步的运行边界守卫。

目标不是“禁止所有网络”：真实模型供应商需要外网。目标是证明主 Agent
不走 Plugin Runtime RPC，也不把本机旧服务 8765/8766/8767 或 MCP 当后端。
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import patch


@dataclass
class GuardState:
    local_service_ports: set[int]
    local_connects: list[Any] = field(default_factory=list)
    all_connects: list[Any] = field(default_factory=list)
    write_paths: list[str] = field(default_factory=list)
    plugin_proxy_init_attempts: int = 0
    ws_connection_init_attempts: int = 0
    subprocess_attempts: int = 0
    blocked_local_service_connects: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "local_service_ports_denied": sorted(self.local_service_ports),
            "local_connects": self.local_connects,
            "all_connect_count": len(self.all_connects),
            "write_paths_outside_allowed_roots": [
                p for p in self.write_paths if not any(
                    p.startswith(root) for root in (
                        "/vol2/@appdata/trim.knowledgehub/kb-next",
                        "/vol2/@appdata/trim.knowledgehub/kb-next-step0",
                        "/vol2/@appdata/trim.knowledgehub/kb-next-dev",
                    )
                )
            ],
            "plugin_proxy_init_attempts": self.plugin_proxy_init_attempts,
            "ws_connection_init_attempts": self.ws_connection_init_attempts,
            "subprocess_attempts": self.subprocess_attempts,
            "blocked_local_service_connects": self.blocked_local_service_connects,
        }


class RuntimeGuards:
    """Context manager：装好边界守卫，退出时卸掉 patch。"""

    def __init__(self, local_service_ports: tuple[int, ...] = (8765, 8766, 8767)):
        self.state = GuardState(set(local_service_ports))
        self._patches: list[Any] = []
        self._original_connect = socket.socket.connect
        self._original_open: Any = None

    def _classify_address(self, address: Any) -> tuple[str, int | None, str]:
        if isinstance(address, tuple) and len(address) >= 2:
            host, port = address[0], address[1]
            return str(host), int(port) if isinstance(port, int) else None, ""
        if isinstance(address, bytes):
            address = address.decode("utf-8", "replace")
        if isinstance(address, str):
            return "", None, address
        return "", None, str(address)

    def __enter__(self) -> "RuntimeGuards":
        state = self.state

        from langbot_plugin.api.proxies.runner import RunnerAPIProxy
        from langbot_plugin.runtime.io.connections.ws import WebSocketConnection

        def proxy_init(_self, *args, **kwargs):  # noqa: ANN001
            state.plugin_proxy_init_attempts += 1
            raise RuntimeError("第 0 步禁止实例化 RunnerAPIProxy（Plugin Runtime RPC 代理）")

        def ws_init(_self, *args, **kwargs):  # noqa: ANN001
            state.ws_connection_init_attempts += 1
            raise RuntimeError("第 0 步禁止建立 Plugin Runtime WebSocket 连接")

        def popen(*args, **kwargs):  # noqa: ANN002, ANN003
            state.subprocess_attempts += 1
            raise RuntimeError("第 0 步不允许启动子进程（包括 Plugin Runtime）")

        def guarded_connect(sock, address):  # noqa: ANN001
            host, port, path = self._classify_address(address)
            rendered = {"host": host, "port": port, "path": path or None}
            state.all_connects.append(rendered)
            is_local = host in ("127.0.0.1", "localhost", "::1") or bool(path)
            if is_local:
                state.local_connects.append(rendered)
            if port in state.local_service_ports or path:
                state.blocked_local_service_connects += 1
                raise AssertionError(
                    f"第 0 步禁止访问本机旧服务/MCP：{rendered}；"
                    "主 Agent 必须同进程直调工具"
                )
            return self._original_connect(sock, address)

        self._patches.append(patch.object(RunnerAPIProxy, "__init__", proxy_init))
        self._patches.append(patch.object(WebSocketConnection, "__init__", ws_init))
        self._patches.append(patch.object(subprocess, "Popen", popen))
        self._patches.append(patch.object(socket.socket, "connect", guarded_connect))
        for p in self._patches:
            p.start()

        def audit(event: str, args: tuple[Any, ...]) -> None:
            if event == "open":
                path, mode, flags = (list(args) + [None, None, None])[:3]
                is_write = False
                if isinstance(mode, str) and any(ch in mode for ch in ("w", "a", "x", "+")):
                    is_write = True
                if isinstance(flags, int) and (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                    is_write = True
                if is_write and isinstance(path, (str, bytes)):
                    try:
                        state.write_paths.append(os.fspath(path))
                    except TypeError:
                        pass

        sys.addaudithook(audit)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        for p in reversed(self._patches):
            p.stop()
        self._patches.clear()
