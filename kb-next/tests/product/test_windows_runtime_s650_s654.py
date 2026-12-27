"""QA 新发现的 Windows/跨平台运行阻断（S-649~S-654）回归。

这些不是 fcntl/os.kill：都是 Windows 缺失的 Linux-only API 或 POSIX 假设。
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
KB_SRC = ROOT / "kb-next" / "src"
if str(KB_SRC) not in sys.path:
    sys.path.insert(0, str(KB_SRC))


def test_bulk_ingest_imports_without_os_sysconf():
    code = "\n".join([
        "import os, sys",
        f"sys.path.insert(0, {str(ROOT)!r})",
        "if hasattr(os, 'sysconf'): del os.sysconf",
        "import bulk_ingest",
        "print('IMPORT_OK')",
    ])
    r = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    assert "IMPORT_OK" in r.stdout


def test_product_file_service_store_survives_dir_fsync_denied(tmp_path, monkeypatch):
    from langbot.pkg.product import files as pf

    root = tmp_path / "product-data"
    svc = pf.ProductFileService(root, env={"KB_PROFILE": "dev",
                                            "LANGBOT_DATA_ROOT": str(root)})
    real_open = os.open

    def no_dir_open(path, *args, **kwargs):
        if os.fspath(path) == str(svc._index_dir):
            raise PermissionError(13, "Windows: cannot os.open a directory")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", no_dir_open)
    svc._store([])  # 旧代码在这里 PermissionError；修复后索引仍写好
    assert svc.index_path.is_file()


def test_dirsync_process_inbox_tolerates_missing_os_nice(monkeypatch):
    import dirsync

    monkeypatch.delattr(dirsync.os, "nice", raising=False)
    assert dirsync._process_inbox(rounds=0) == 0


def test_gateway_windows_skips_unix_socket_and_starts_tcp(monkeypatch):
    path = ROOT / "kb-next" / "gateway" / "kb_gateway.py"
    spec = importlib.util.spec_from_file_location("kb_gateway_winprobe", path)
    gw = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(gw)

    calls = {}

    async def no_unix(*a, **k):
        calls["unix"] = True
        raise AssertionError("Windows must not call start_unix_server")

    class Srv:
        def close(self):
            pass

        async def wait_closed(self):
            pass

    async def fake_start_server(handler, host, port):
        calls["tcp"] = (host, port)
        return Srv()

    class Stop:
        def set(self):
            pass

        async def wait(self):
            return None

    class Loop:
        def add_signal_handler(self, *a, **k):
            pass

    # Windows 的真实 asyncio 没有 start_unix_server 属性；raising=False
    # 让这条“不得调用”的哨兵在两类平台上都能安装。
    monkeypatch.setattr(gw.asyncio, "start_unix_server", no_unix, raising=False)
    monkeypatch.setattr(gw.asyncio, "start_server", fake_start_server)
    monkeypatch.setattr(gw.asyncio, "Event", lambda: Stop())
    monkeypatch.setattr(gw.asyncio, "get_event_loop", lambda: Loop())
    monkeypatch.setattr(gw.os, "name", "nt")
    monkeypatch.setenv("KB_GATEWAY_TCP_HOST", "127.0.0.1")
    monkeypatch.setenv("KB_GATEWAY_TCP_PORT", "19999")
    monkeypatch.setattr(sys, "argv", ["kb_gateway.py"])

    asyncio.run(gw.main())
    assert "unix" not in calls
    assert calls["tcp"] == ("127.0.0.1", 19999)


def test_kook_does_not_write_hardcoded_tmp_debug_file():
    src = (ROOT / "kb-next" / "src" / "langbot" / "pkg" / "platform"
           / "sources" / "kook.py").read_text(encoding="utf-8")
    assert "open('/tmp/kook_adapter_run.txt'" not in src


def test_night_run_portable_for_macos_layout():
    src = (ROOT / "night_run.sh").read_text(encoding="utf-8")
    assert "if ! flock -n 8" not in src, "macOS 没有 flock 命令"
    assert "stat -c %Y" not in src, "BSD/macOS stat 不支持 -c"
    assert '"$DATA_DIR/.compile_kick"' in src
    assert 'runtime/venv/bin/python' in src
    assert "night_worker.py" in src
    assert "lockdir" in src
