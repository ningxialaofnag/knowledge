"""S-710：同一台机器上的第二个实例不能再撞 Plugin Runtime 的固定调试端口。

Windows 两个用户各自用不同 876x 服务端口同时运行时，Runtime 子进程仍默认
监听 0.0.0.0:5401；第二个 Runtime 绑定失败后 host 工具全部不可见。stdin
stdio 启动路径需要在首选端口被占用时换一个空闲端口，并保持显示 URL 一致。
"""
from __future__ import annotations

import socket
from types import SimpleNamespace

from langbot.pkg.plugin.connector import PluginRuntimeConnector


def _connector(url: str = "ws://localhost:5401/plugin/debug/ws"):
    connector = object.__new__(PluginRuntimeConnector)
    warnings = []
    connector.ap = SimpleNamespace(
        instance_config=SimpleNamespace(
            data={"plugin": {"display_plugin_debug_url": url}}
        ),
        logger=SimpleNamespace(warning=lambda *args, **kwargs: warnings.append(args)),
    )
    return connector, warnings


def test_debug_port_falls_back_when_configured_port_is_busy(monkeypatch):
    connector, warnings = _connector()
    monkeypatch.setattr(
        PluginRuntimeConnector,
        "_runtime_debug_port_available",
        staticmethod(lambda port: port == 5402),
    )

    assert connector._managed_runtime_debug_port() == 5402
    assert (
        connector.ap.instance_config.data["plugin"]["display_plugin_debug_url"]
        == "ws://localhost:5402/plugin/debug/ws"
    )
    assert warnings


def test_debug_port_is_kept_when_configured_port_is_free(monkeypatch):
    connector, warnings = _connector()
    monkeypatch.setattr(
        PluginRuntimeConnector,
        "_runtime_debug_port_available",
        staticmethod(lambda port: port == 5401),
    )

    assert connector._managed_runtime_debug_port() == 5401
    assert (
        connector.ap.instance_config.data["plugin"]["display_plugin_debug_url"]
        == "ws://localhost:5401/plugin/debug/ws"
    )
    assert warnings == []


def test_debug_port_availability_checks_what_runtime_binds():
    # Runtime 的 WebSocketServerController 固定绑定 0.0.0.0。Windows 上
    # 0.0.0.0 已被占用时，127.0.0.1 仍可能探测成功，不能拿它来判断可用性。
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.bind(("0.0.0.0", 0))
        held.listen(1)
        port = held.getsockname()[1]
        assert not PluginRuntimeConnector._runtime_debug_port_available(port)


def test_debug_port_availability_uses_wildcard_address(monkeypatch):
    calls = []

    class _FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def bind(self, address):
            calls.append(address)

    monkeypatch.setattr(
        "langbot.pkg.plugin.connector.socket.socket",
        lambda *args, **kwargs: _FakeSocket(),
    )

    assert PluginRuntimeConnector._runtime_debug_port_available(5401)
    assert calls == [("0.0.0.0", 5401)]
