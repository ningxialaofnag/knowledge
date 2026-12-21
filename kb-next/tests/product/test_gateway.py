from __future__ import annotations

import asyncio
import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_gateway_routes_skill_catalog_to_product() -> None:
    spec = importlib.util.spec_from_file_location(
        'kb_gateway_skill_routing', str(ROOT / 'gateway' / 'kb_gateway.py')
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.is_agent_path(b'/api/skills')
    assert module.is_agent_path(b'/api/skills/get')
    assert not module.is_agent_path(b'/api/skills-export')
    assert not module.is_agent_path(b'/api/conversations')
    # 22D/22F 写作页新增的第二轮样式只存在于 kb-next；
    # 漏掉这条会被旧站以 HTML 404 应答，页面触发严格 MIME 报错并退回旧样式。
    assert module.is_agent_path(b'/static/ui-v2/agent-round2.css')


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _http_get(port: int, path: str) -> tuple[int, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        data = await reader.read()
    finally:
        writer.close()
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split(b" ", 2)[1])
    return status, body


async def _unix_get(sock_path: Path, path: str) -> tuple[int, bytes]:
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: external.example\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        data = await reader.read()
    finally:
        writer.close()
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split(b" ", 2)[1])
    return status, body


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        proc.wait(timeout=5)


@pytest.mark.asyncio
async def test_gateway_forwards_prefix_to_dev_core(tmp_path: Path) -> None:
    port = _free_port()
    tcp_port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "KB_PROFILE": "dev",
            "KB_ROOT": str(tmp_path / "kb-root"),
            "KB_OUTPUT_DIR": str(tmp_path / "outputs"),
            "LANGBOT_DATA_ROOT": str(tmp_path / "langbot-data"),
            "PRODUCT_HOST": "127.0.0.1",
            "PRODUCT_PORT": str(port),
            "KB_GATEWAY_TCP_HOST": "127.0.0.1",
            "KB_GATEWAY_TCP_PORT": str(tcp_port),
        }
    )
    core_log = (tmp_path / "core.log").open("wb")
    gateway_log = (tmp_path / "gateway.log").open("wb")
    core = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "main.py"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--profile",
            "dev",
        ],
        cwd=ROOT,
        env=env,
        stdout=core_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    # macOS 的 AF_UNIX 路径上限约 104 字节；pytest 的 tmp_path 在 macOS 上
    # 常超过上限。socket 放到短临时目录，日志和测试数据仍留在 tmp_path。
    sock_dir = Path(tempfile.mkdtemp(prefix="kbg-", dir="/tmp"))
    socket_path = sock_dir / "kb.sock"
    gateway = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "gateway" / "kb_gateway.py"),
            str(socket_path),
            "--prefix",
            "/app/trim.knowledgehub",
        ],
        cwd=ROOT,
        env=env,
        stdout=gateway_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        # 第 16 步起 main.py 走完整 LangBot boot（冷启动约 9~15s），不再是 4 秒级最小壳。
        for _ in range(600):
            try:
                status, _body = await _http_get(port, "/healthz")
                if status == 200:
                    break
            except (ConnectionError, OSError):
                pass
            await asyncio.sleep(0.05)
        else:
            pytest.fail(f"核心未启动：{(tmp_path / 'core.log').read_text(errors='replace')[-2000:]}")

        for _ in range(80):
            try:
                status, body = await _unix_get(socket_path, "/healthz")
                if status == 200 and b"kb-next" in body:
                    break
            except (ConnectionError, OSError):
                pass
            await asyncio.sleep(0.05)
        else:
            pytest.fail(f"网关未启动：{(tmp_path / 'gateway.log').read_text(errors='replace')[-2000:]}")

        status, body = await _unix_get(socket_path, "/app/trim.knowledgehub/api/version")
        assert status == 200
        assert b"1.0.1" in body

        for _ in range(80):
            try:
                status, body = await _http_get(tcp_port, "/api/version")
                if status == 200 and b"1.0.1" in body:
                    break
            except (ConnectionError, OSError):
                pass
            await asyncio.sleep(0.05)
        else:
            pytest.fail(f"网关直连监听未启动：{(tmp_path / 'gateway.log').read_text(errors='replace')[-2000:]}")

        # TCP 直连是根路径访问，不能把飞牛子路径前缀带进页面。
        status, body = await _http_get(tcp_port, "/agent-settings?embed=1&only=agent")
        assert status == 200
        assert b"ONLY_AGENT" in body
        assert b"/app/trim.knowledgehub/static/ui-v2/settings-agent.js" not in body
        assert b"/static/ui-v2/settings-agent.js" in body

        status, body = await _unix_get(
            socket_path, "/app/trim.knowledgehub/agent-settings?embed=1&only=agent"
        )
        assert status == 200
        assert b"ONLY_AGENT" in body
        assert b"/app/trim.knowledgehub/static/ui-v2/settings-agent.js" in body

        status, body = await _unix_get(
            socket_path, "/app/trim.knowledgehub/static/ui-v2/settings-agent.js"
        )
        assert status == 200
        assert b"/app/trim.knowledgehub/api/product/settings/models/llm" in body

        status, _body = await _unix_get(socket_path, "/admin")
        assert status == 404
        status, _body = await _unix_get(socket_path, "/app/trim.knowledgehub/admin")
        assert status == 404
    finally:
        _stop(gateway)
        _stop(core)
        gateway_log.close()
        core_log.close()
        shutil.rmtree(sock_dir, ignore_errors=True)
