from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from langbot.pkg.product.version import PRODUCT_VERSION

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
    assert module.is_agent_path(b'/bots/00000000-0000-0000-0000-000000000000')
    assert module.is_agent_path(b'/bots/00000000-0000-0000-0000-000000000000/onebot/v11/ws')
    assert module.is_agent_path(b'/plugins/webhooks/installation-1/demo-hook')
    assert module.is_agent_path(b'/api/v1/platform/adapters/slack/setup/callback')
    assert not module.is_agent_path(b'/api/skills-export')
    assert not module.is_agent_path(b'/api/conversations')
    assert module.is_agent_path(b'/static/ui-v2/docs.css')
    assert module.is_agent_path(b'/static/ui-v2/agent-round2.css')
    # 用户入口仍先到本网关：图谱页面、脚本和专用 API 必须交给新产品，
    # 否则会继续返回旧 static/universe（没有浅色外壳/缩放/巡航）。
    assert module.is_agent_path(b'/nebula')
    assert module.is_agent_path(b'/nebula/universe/')
    assert module.is_agent_path(b'/nebula/universe/universe.js')
    assert module.is_agent_path(b'/api/nebula')
    assert module.is_agent_path(b'/api/nebula.js')
    assert module.is_agent_path(b'/api/nebula/meta')
    assert not module.is_agent_path(b'/api/nebula-meta')
    # 旧壳的共享数据接口继续走旧站，不能因图谱路由被整体接管。
    assert not module.is_agent_path(b'/api/stats')
    assert not module.is_agent_path(b'/api/topics')


def test_gateway_routes_new_shell_docs_api_only_with_shell_header() -> None:
    spec = importlib.util.spec_from_file_location(
        'kb_gateway_docs_routing', str(ROOT / 'gateway' / 'kb_gateway.py')
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for path in (
        b'/api/fs/all', b'/api/fs/list', b'/api/fs/upload', b'/api/fs/rmdir',
        b'/api/docs/delete', b'/api/docs/unlisted', b'/api/agentroots',
        b'/api/agentroots/add', b'/api/dirsync', b'/api/dirsync/scan',
        b'/api/ingest/progress', b'/api/reprocess',
        b'/api/extlib/docs', b'/api/extlib/stats', b'/api/extlib/doc',
    ):
        assert module.is_shell_docs_api(path, b'1'), path
        assert not module.is_shell_docs_api(path, b''), path
    # 旧站自己的 /api/docs 精确路径与设置页上传，不带标记时不能被误接管。
    assert not module.is_shell_docs_api(b'/api/docs', b'1')
    assert not module.is_shell_docs_api(b'/api/fs/upload', b'0')


def test_gateway_routes_every_writing_stylesheet_to_product() -> None:
    """S-629：/writing 的样式不能一半来自旧站、一半来自新产品。"""
    spec = importlib.util.spec_from_file_location(
        'kb_gateway_writing_css_routing', str(ROOT / 'gateway' / 'kb_gateway.py')
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    template = (
        ROOT / 'src' / 'langbot' / 'templates_user' / 'writing.html'
    ).read_text(encoding='utf-8')
    assets = re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="(static/[^"?]+)', template)
    assert assets, 'writing.html 里没有找到样式表'
    missing = [a for a in assets if not module.is_agent_path(('/' + a).encode())]
    assert not missing, f'这些样式仍会被旧站接管：{missing}'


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


async def _unix_get_location(sock_path: Path, path: str) -> tuple[int, str, bytes]:
    reader, writer = await asyncio.open_unix_connection(str(sock_path))
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: external.example\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        data = await reader.read()
    finally:
        writer.close()
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split(b" ", 2)[1])
    location = ""
    for line in head.split(b"\r\n")[1:]:
        if line.lower().startswith(b"location:"):
            location = line.split(b":", 1)[1].strip().decode("latin-1")
            break
    return status, location, body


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
async def test_gateway_tunnels_websocket_upgrade_to_product(tmp_path: Path) -> None:
    upstream_port = _free_port()
    tcp_port = _free_port()
    # macOS 的 AF_UNIX 路径上限约 104 字节；pytest tmp_path 在 macOS 上常超限。
    sock_dir = Path(tempfile.mkdtemp(prefix="kbgws-", dir="/tmp"))
    socket_path = sock_dir / "kb.sock"
    seen_headers: list[bytes] = []

    async def echo_upstream(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            seen_headers.append(head)
            writer.write(
                b"HTTP/1.1 101 Switching Protocols\r\n"
                b"Upgrade: websocket\r\n"
                b"Connection: Upgrade\r\n"
                b"Sec-WebSocket-Accept: test\r\n\r\n"
            )
            await writer.drain()
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()

    upstream = await asyncio.start_server(echo_upstream, "127.0.0.1", upstream_port)
    env = os.environ.copy()
    env.update(
        {
            "PRODUCT_PORT": str(upstream_port),
            "KB_LEGACY_PORT": "0",
            "KB_GATEWAY_SOCKET": str(socket_path),
            "KB_GATEWAY_TCP_HOST": "127.0.0.1",
            "KB_GATEWAY_TCP_PORT": str(tcp_port),
        }
    )
    gateway_log = (tmp_path / "gateway-ws.log").open("wb")
    gateway = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "gateway" / "kb_gateway.py"),
            str(socket_path),
        ],
        cwd=ROOT,
        env=env,
        stdout=gateway_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        for _ in range(100):
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", tcp_port)
                break
            except (ConnectionError, OSError):
                await asyncio.sleep(0.05)
        else:
            pytest.fail(f"网关未启动：{gateway_log.name}")
        try:
            writer.write(
                b"GET /bots/test-bot/onebot/v11/ws HTTP/1.1\r\n"
                b"Host: 127.0.0.1\r\n"
                b"Connection: Upgrade\r\n"
                b"Upgrade: websocket\r\n"
                b"Sec-WebSocket-Version: 13\r\n"
                b"Sec-WebSocket-Key: dGVzdA==\r\n"
                b"Authorization: Bearer test\r\n\r\n"
            )
            await writer.drain()
            response_head = await reader.readuntil(b"\r\n\r\n")
            assert response_head.startswith(b"HTTP/1.1 101 ")
            writer.write(b"tunnel-test")
            await writer.drain()
            assert await reader.readexactly(11) == b"tunnel-test"
        finally:
            writer.close()
    finally:
        _stop(gateway)
        gateway_log.close()
        upstream.close()
        await upstream.wait_closed()
        shutil.rmtree(sock_dir, ignore_errors=True)

    forwarded = seen_headers[0].lower()
    assert b"upgrade: websocket" in forwarded
    assert b"connection: upgrade" in forwarded
    assert b"authorization: bearer test" in forwarded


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
        assert PRODUCT_VERSION.encode() in body

        for _ in range(80):
            try:
                status, body = await _http_get(tcp_port, "/api/version")
                if status == 200 and PRODUCT_VERSION.encode() in body:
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

        # A-07：原生控制面经网关转发；直连根路径和飞牛子路径都可用。
        status, body = await _unix_get(socket_path, "/app/trim.knowledgehub/api/v1")
        assert status == 200
        assert b'"version":"v1"' in body
        for path in (
            "/app/trim.knowledgehub/api/v1/mcp/servers",
            "/app/trim.knowledgehub/mcp",
        ):
            status, _body = await _unix_get(socket_path, path)
            assert status == 401, path

        # 管理端收敛到产品系统设置；飞牛子路径下的跳转必须保留前缀。
        status, location, _body = await _unix_get_location(socket_path, "/admin")
        assert status == 302
        assert location == "/app/trim.knowledgehub/?page=settings"
        status, location, _body = await _unix_get_location(
            socket_path, "/app/trim.knowledgehub/admin"
        )
        assert status == 302
        assert location == "/app/trim.knowledgehub/?page=settings"
    finally:
        _stop(gateway)
        _stop(core)
        gateway_log.close()
        core_log.close()
        shutil.rmtree(sock_dir, ignore_errors=True)

class _CollectWriter:
    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)

    async def drain(self):
        return None

    def close(self):
        return None

    async def wait_closed(self):
        return None


async def _load_gateway(name: str):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / 'gateway' / 'kb_gateway.py'))
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.LEGACY_PORT = 0
    return module


@pytest.mark.asyncio
async def test_gateway_decodes_chunked_post_body() -> None:
    seen = []

    async def upstream(reader, writer):
        head = await reader.readuntil(b'\r\n\r\n')
        clen = 0
        for line in head.split(b'\r\n')[1:]:
            if line.lower().startswith(b'content-length:'):
                clen = int(line.split(b':', 1)[1].strip())
        body = await reader.readexactly(clen) if clen else b''
        seen.append((head, body))
        resp = b'ok:' + body
        writer.write(
            b'HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n' % len(resp)
            + resp
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(upstream, '127.0.0.1', 0)
    port = server.sockets[0].getsockname()[1]
    module = await _load_gateway('kb_gateway_a13_chunked')
    module.UPSTREAM = ('127.0.0.1', port)
    try:
        req = (
            b'POST /api/wps/sync HTTP/1.1\r\n'
            b'Host: test\r\n'
            b'Transfer-Encoding: chunked\r\n'
            b'Content-Type: application/json\r\n'
            b'\r\n'
            b'5\r\nhello\r\n'
            b'6\r\n world\r\n'
            b'0\r\n\r\n'
        )
        reader = asyncio.StreamReader()
        reader.feed_data(req)
        reader.feed_eof()
        out = _CollectWriter()
        await module.handle(reader, out)
    finally:
        server.close()
        await server.wait_closed()

    assert seen, '上游没有收到请求'
    head, body = seen[0]
    assert body == b'hello world'
    assert b'transfer-encoding' not in head.lower()
    assert b'content-length: 11' in head.lower()
    assert out.data.startswith(b'HTTP/1.1 200 OK')
    assert out.data.endswith(b'ok:hello world')


@pytest.mark.asyncio
async def test_gateway_502_content_length_matches_body() -> None:
    module = await _load_gateway('kb_gateway_a13_502')
    module.UPSTREAM = ('127.0.0.1', _free_port())  # 无监听，连接失败
    reader = asyncio.StreamReader()
    reader.feed_data(b'GET /healthz HTTP/1.1\r\nHost: test\r\nConnection: close\r\n\r\n')
    reader.feed_eof()
    out = _CollectWriter()
    await module.handle(reader, out)
    head, _, body = bytes(out.data).partition(b'\r\n\r\n')
    assert head.startswith(b'HTTP/1.1 502 Bad Gateway')
    declared = None
    for line in head.split(b'\r\n')[1:]:
        if line.lower().startswith(b'content-length:'):
            declared = int(line.split(b':', 1)[1].strip())
    assert declared == len(body), (declared, len(body))
def test_gateway_requires_shell_header_for_product_writes() -> None:
    spec = importlib.util.spec_from_file_location(
        'kb_gateway_product_guard', str(ROOT / 'gateway' / 'kb_gateway.py')
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.is_product_write_request(b'POST', b'/api/product/settings/policy')
    assert module.is_product_write_request(b'PUT', b'/api/product/settings/extensions/install')
    assert module.is_product_write_request(b'DELETE', b'/api/product/settings/models/x')
    assert not module.is_product_write_request(b'GET', b'/api/product/settings/policy')
    assert not module.is_product_write_request(b'POST', b'/api/libraries')
    assert not module.is_product_write_request(b'POST', b'/api/productx')
