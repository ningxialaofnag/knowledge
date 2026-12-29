#!/usr/bin/env python3
"""知识中枢 飞牛网关桥 (unix socket -> 127.0.0.1:PRODUCT_PORT)

飞牛的应用入口 /app/<appname>/... 由 trim_http_cgi 校验登录态后,
按 entry.gateway_socket 转发到本 socket。这里把它转给真正跑着的产品核心，
同时补上 X-Forwarded-Prefix,让页面里的 /api/、/static/ 绝对路径能被
用户路由的 _apply_path_prefix 改写成外部前缀,从而在子路径下正常工作。

2026-12-20 用户要求局域网旧入口 http://<nas>:8765 恢复可访问。核心
仍只监听 127.0.0.1:8765；本进程可选地在 KB_GATEWAY_TCP_HOST:KB_GATEWAY_TCP_PORT
（生产即 NAS 局域网 IP:8765）开一个直连监听，继续按“旧站页面 + 智能写作”
混合路由，不带 /app/... 前缀。Unix socket/飞牛入口不变。

用法: python3 kb_gateway.py [socket路径] [--prefix /app/trim.knowledgehub]

环境变量：
  PRODUCT_PORT       上游产品核心端口（开发 18765，生产 8765；默认 8765）
  KB_GATEWAY_SOCKET  Unix socket 路径（默认 gateway/run/kb.sock）
  KB_GATEWAY_PREFIX  外部路径前缀（默认 /app/trim.knowledgehub）
  KB_GATEWAY_TCP_HOST 可选：额外 TCP 直连监听地址（生产设为 NAS 局域网 IP）
  KB_GATEWAY_TCP_PORT 可选：额外 TCP 直连监听端口（生产 8765）
  X-KB-Shell: 1       新壳页面自己的 API 请求标记；文档管理页的 /api/fs、/api/docs/
                      /api/agentroots、/api/dirsync 等请求只在带这个头时交给新产品，
                      旧站自己的页面（设置页上传、目录同步等）继续走旧站。

2026-12-05（T4.1 预演）：上游端口与 socket 路径以前写死为 8765 与本机
/vol2/... 绝对路径 —— 装到别处 socket 建不出来，换端口后桥接打到空处。
现在两者都由环境变量/脚本位置决定。

第 2 步迁入 kb-next 时保持协议不变；生产切换在第 20 步，继续使用原有
socket 路径/entry，系统单元届时再落盘，旧 kb-gw.service 留作回退。
"""
import argparse
import asyncio
import os
import signal
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
UPSTREAM_PORT = int(os.environ.get("PRODUCT_PORT") or 8765)
UPSTREAM = ("127.0.0.1", UPSTREAM_PORT)
LEGACY_PORT = int(os.environ.get("KB_LEGACY_PORT") or 0)
DEFAULT_SOCK = os.environ.get("KB_GATEWAY_SOCKET") or os.path.join(BASE, "run", "kb.sock")
DEFAULT_PREFIX = os.environ.get("KB_GATEWAY_PREFIX") or "/app/trim.knowledgehub"
SOCK = DEFAULT_SOCK
PREFIX = DEFAULT_PREFIX


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="知识中枢飞牛网关桥")
    parser.add_argument("socket", nargs="?", default=DEFAULT_SOCK, help="Unix socket 路径")
    parser.add_argument("--prefix", default=DEFAULT_PREFIX, help="外部路径前缀")
    return parser.parse_args(argv)


async def read_head(reader):
    try:
        return await reader.readuntil(b"\r\n\r\n")
    except asyncio.IncompleteReadError as e:
        return e.partial or b""
    except Exception:
        return b""


def header_value(head: bytes, name: bytes):
    for line in head.split(b"\r\n")[1:]:
        if b":" not in line:
            continue
        k, v = line.split(b":", 1)
        if k.strip().lower() == name:
            return v.strip()
    return None


def is_agent_path(path: bytes) -> bool:
    """只把新界面自己的页面和接口交给新产品，其余仍由旧知识中枢处理。"""
    if path in (b"/agent", b"/agent/", b"/writing", b"/writing/", b"/agent-settings", b"/agent-settings/"):
        return True
    # 2026-12-22 用户入口（LAN / 飞牛子路径）仍先到本网关。知识图谱的新页面、
    # 脚本和 /api/nebula* 在 kb-next；不接管会让用户继续看到旧 static/universe，
    # 看不到浅色外壳、缩放和自动巡航。共享的 /api/stats 等仍留给旧站页面。
    if (
        path in (b"/nebula", b"/nebula/")
        or path.startswith(b"/nebula/")
        or path in (b"/api/nebula", b"/api/nebula.js")
        or path.startswith(b"/api/nebula/")
    ):
        return True
    # A-07：LangBot 原生管理 API、MCP、llms.txt 与管理端入口走产品核心。
    # 旧站没有 /api/v1、/mcp、/llms.txt 与 /admin，转发不会遮挡旧站功能。
    if path in (b"/api/v1", b"/api/v1/", b"/mcp", b"/mcp/", b"/llms.txt", b"/admin", b"/admin/"):
        return True
    if path.startswith((b"/api/v1/", b"/mcp/")):
        return True
    if path == b"/api/model/status":
        return True
    if path == b"/api/skills" or path.startswith(b"/api/skills/"):
        return True
    if path == b"/api/wps" or path.startswith(b"/api/wps/"):
        return True
    if path == b"/api/classify" or path.startswith(b"/api/classify/"):
        return True
    if path == b"/api/v1/platform/adapters/slack/setup/callback":
        return True
    if path in (
        b"/static/cosmos-agent.css",
        b"/static/ui-v2/agent-light.css",
        b"/static/ui-v2/agent-embed.css",
        b"/static/ui-v2/agent-premium.css",
        b"/static/ui-v2/agent-round2.css",
        b"/static/ui-v2/a11y.css",
        b"/static/ui-v2/docs.css",
        b"/static/ui-v2/settings-agent.js",
        b"/static/ui-v2/settings-wps.js",
        b"/static/ui-v2/settings-classify.js",
    ):
        return True
    return path.startswith((
        b"/api/chat/",
        b"/api/agent/materials",
        b"/api/product/",
        b"/api/writing/",
        b"/bots/",
        b"/plugins/webhooks/",
    ))


def is_shell_docs_api(path: bytes, shell: bytes) -> bool:
    """新壳文档管理页的 API 路由：必须由新壳页面带 X-KB-Shell: 1 才会命中。

    这样旧站自己的设置页上传（/api/fs/upload）和目录同步页面仍走旧站，不被
    新壳文档页的迁移顺手改掉；新壳文档页则用新的文档实现。
    """
    if (shell or b"").strip() != b"1":
        return False
    if path == b"/api/fs/all" or path.startswith(b"/api/fs/"):
        return True
    if path.startswith(b"/api/docs/"):
        return True
    if path == b"/api/agentroots" or path.startswith(b"/api/agentroots/"):
        return True
    if path == b"/api/dirsync" or path.startswith(b"/api/dirsync/"):
        return True
    if path == b"/api/workdir" or path.startswith(b"/api/workdir/"):
        return True
    if path == b"/api/ingest" or path.startswith(b"/api/ingest/"):
        return True
    if path == b"/api/reprocess":
        return True
    # 文档管理 → 外部采集（只读查看四库）：只接管带 X-KB-Shell: 1 的新壳请求，
    # 旧站外部采集页的 /api/extlib/*（含采集/审核/删除）仍走旧站。
    if path == b"/api/extlib" or path.startswith(b"/api/extlib/"):
        return True
    return False


async def _read_chunked(reader):
    """读取 Transfer-Encoding: chunked 的请求体，返回解码后的字节。"""
    body = bytearray()
    while True:
        line = await reader.readline()
        if not line:
            raise ValueError('chunked 请求体提前结束')
        size_part = line.split(b';', 1)[0].strip()
        try:
            size = int(size_part, 16)
        except ValueError as exc:
            raise ValueError('chunked 长度非法') from exc
        if size == 0:
            # 吃掉 trailer 直到空行；不把 trailer 转发给上游。
            while True:
                trailer = await reader.readline()
                if trailer in (b'\r\n', b'\n', b''):
                    break
            break
        body.extend(await reader.readexactly(size))
        if await reader.readexactly(2) != b'\r\n':
            raise ValueError('chunked 块结尾缺少 CRLF')
    return bytes(body)


def _is_websocket_upgrade(head: bytes) -> bool:
    connection = (header_value(head, b"connection") or b"").lower()
    upgrade = (header_value(head, b"upgrade") or b"").lower()
    return b"upgrade" in connection and upgrade == b"websocket"


async def _relay(reader, writer):
    """One direction of an upgraded (WebSocket) tunnel."""
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, OSError):
        pass


def is_product_write_request(method: bytes, path: bytes) -> bool:
    """产品设置/扩展写接口：经 LAN/飞牛入口时必须带 X-KB-Shell: 1。"""
    if (method or b'').upper() in (b'GET', b'HEAD', b'OPTIONS'):
        return False
    return path == b'/api/product' or path.startswith(b'/api/product/')


async def handle(ureader, uwriter, prefix=None):
    try:
        head = await read_head(ureader)
        if not head:
            return
        # Unix socket 走飞牛子路径，需要保留并补 X-Forwarded-Prefix；
        # TCP 直连是根路径访问，不能把 /app/... 前缀带进页面。
        active_prefix = PREFIX if prefix is None else prefix
        lines = head.split(b"\r\n")
        method, path, version = (lines[0].split(b" ") + [b"", b"", b""])[:3]

        # 网关可能把 /app/trim.knowledgehub 前缀原样送来，也可能已经剥掉；
        # 两种都兼容：带前缀就删掉，交给后面的 Flask 处理。
        raw_path = path or b"/"
        query = b""
        if b"?" in raw_path:
            raw_path, query = raw_path.split(b"?", 1)
            query = b"?" + query
        if active_prefix and raw_path.startswith(active_prefix.encode()):
            raw_path = raw_path[len(active_prefix):] or b"/"
            if not raw_path.startswith(b"/"):
                raw_path = b"/" + raw_path
        path = raw_path + query

        # B-20：产品设置/扩展写接口经网关转发时必须有 X-KB-Shell: 1。
        # 浏览器跨站表单/脚本无法伪造该自定义头，避免 LAN 无登录入口被跨站
        # 改设置或安装 .lbpkg 插件。
        if is_product_write_request(method, raw_path):
            shell = (header_value(head, b'x-kb-shell') or b'').strip()
            if shell != b'1':
                msg = (
                    b'{"ok":false,"error":"missing_write_marker",'
                    b'"message":"\xe7\xbc\xba\xe5\xb0\x91\xe5\x86\x99\xe6\x93\x8d'
                    b'\xe4\xbd\x9c\xe6\xa0\x87\xe8\xae\xb0"}'
                )
                uwriter.write(
                    b"HTTP/1.1 403 Forbidden\r\nContent-Type: application/json\r\n"
                    b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(msg) + msg
                )
                await uwriter.drain()
                return

        # 纠偏后的混合部署：旧知识中枢负责全部旧页面；智能体只接回
        # “智能写作”入口。设置 KB_LEGACY_PORT 后，非智能体路径全部走旧站。
        upstream = UPSTREAM
        if LEGACY_PORT:
            shell = header_value(head, b"x-kb-shell") or b""
            if is_agent_path(raw_path) or is_shell_docs_api(raw_path, shell):
                if raw_path in (b"/agent", b"/agent/"):
                    path = b"/writing" + query
                upstream = ("127.0.0.1", UPSTREAM_PORT)
            else:
                upstream = ("127.0.0.1", LEGACY_PORT)

        clen = header_value(head, b"content-length")
        transfer = header_value(head, b"transfer-encoding")
        body = b""
        body_present = False
        if transfer is not None:
            # 客户端按 chunked 发来的请求体必须在这里解码；旧实现只认 Content-Length，
            # 既丢 body 又把 Transfer-Encoding 原样带给上游，导致上游一直等块/误解析。
            if b"chunked" not in transfer.lower():
                msg = b"only chunked transfer-encoding is supported"
                uwriter.write(
                    b"HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain\r\n"
                    b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(msg) + msg
                )
                await uwriter.drain()
                return
            try:
                body = await _read_chunked(ureader)
            except Exception:
                msg = b"invalid chunked request body"
                uwriter.write(
                    b"HTTP/1.1 400 Bad Request\r\nContent-Type: text/plain\r\n"
                    b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(msg) + msg
                )
                await uwriter.drain()
                return
            body_present = True
        elif clen and clen.isdigit():
            body = await ureader.readexactly(int(clen))
            body_present = True

        # 收原始 Host（外部访问域名），用于 X-Forwarded-Host
        orig_host = header_value(head, b"host") or b""
        proto = header_value(head, b"x-forwarded-proto") or b"http"
        websocket_upgrade = _is_websocket_upgrade(head)

        keep = [line for line in lines[1:] if line.strip()]
        drop = {b"keep-alive", b"proxy-connection",
                b"x-forwarded-prefix", b"host", b"content-length",
                b"transfer-encoding"}
        if not websocket_upgrade:
            drop.add(b"connection")
        out = [b"%s %s %s" % (method or b"GET", path or b"/", b"HTTP/1.1")]
        for line in keep:
            name = line.split(b":", 1)[0].strip().lower()
            if name in drop:
                continue
            out.append(line)
        out.append(b"Host: %s:%d" % (upstream[0].encode(), upstream[1]))
        if not websocket_upgrade:
            out.append(b"Connection: close")
        if active_prefix:
            out.append(b"X-Forwarded-Prefix: " + active_prefix.encode())
        if orig_host:
            out.append(b"X-Forwarded-Host: " + orig_host)
        out.append(b"X-Forwarded-Proto: " + proto)
        if body_present:
            out.append(b"Content-Length: %d" % len(body))
        out.append(b"")
        out.append(b"")

        try:
            r, w = await asyncio.open_connection(*upstream)
        except Exception:
            bad_msg = b"knowledgehub-502-bad-gw"
            uwriter.write(
                b"HTTP/1.1 502 Bad Gateway\r\nContent-Type: text/plain\r\n"
                b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(bad_msg) + bad_msg
            )
            await uwriter.drain()
            return

        w.write(b"\r\n".join(out))
        if body:
            w.write(body)
        await w.drain()

        if websocket_upgrade:
            # WebSocket 升级后协议不再是请求/响应；双向原样转发字节，直到任一端关闭。
            tasks = {
                asyncio.create_task(_relay(ureader, w)),
                asyncio.create_task(_relay(r, uwriter)),
            }
            _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        else:
            while True:
                chunk = await r.read(65536)
                if not chunk:
                    break
                uwriter.write(chunk)
                await uwriter.drain()

        w.close()
        try:
            await w.wait_closed()
        except Exception:
            pass
    except (BrokenPipeError, ConnectionResetError):
        pass
    except Exception as e:  # noqa
        sys.stderr.write("kb-gateway err: %r\n" % (e,))
    finally:
        try:
            uwriter.close()
        except Exception:
            pass


async def main():
    global SOCK, PREFIX
    parsed = parse_args(sys.argv[1:])
    SOCK = parsed.socket
    PREFIX = parsed.prefix.rstrip("/")
    servers = []
    if os.name == "nt":
        # Windows 的 ProactorEventLoop 没有 create_unix_server；原先第一行就抛
        # NotImplementedError，后面的 TCP 监听永远到不了（S-649）。Windows 直接
        # 走 TCP（KB_GATEWAY_TCP_HOST/PORT），不再创建 Unix socket。
        sys.stderr.write("kb-gateway: Windows 无 asyncio Unix socket 支持，只用 TCP 监听\n")
    else:
        os.makedirs(os.path.dirname(SOCK) or ".", exist_ok=True)
        if os.path.exists(SOCK):
            os.unlink(SOCK)
        server = await asyncio.start_unix_server(handle, path=SOCK)
        os.chmod(SOCK, 0o666)
        servers.append(server)
        sys.stderr.write("kb-gateway listening on %s -> product=%s:%d legacy=%s prefix=%s\n"
                         % (SOCK, UPSTREAM[0], UPSTREAM[1], LEGACY_PORT or "off", PREFIX))
        sys.stderr.flush()
    # 可选的局域网直连监听：与 Unix socket、飞牛入口并存，不新增进程/端口；
    # 生产用 NAS 局域网 IP:8765，核心仍占 127.0.0.1:8765，因此同端口不冲突。
    tcp_host = (os.environ.get("KB_GATEWAY_TCP_HOST") or "").strip()
    tcp_port = int(os.environ.get("KB_GATEWAY_TCP_PORT") or 0)
    if tcp_host and tcp_port:
        try:
            tcp_server = await asyncio.start_server(
                lambda r, w: handle(r, w, prefix=""), tcp_host, tcp_port
            )
        except OSError as exc:
            sys.stderr.write("kb-gateway tcp listener failed on %s:%d: %r\n"
                             % (tcp_host, tcp_port, exc))
            sys.stderr.flush()
        else:
            servers.append(tcp_server)
            sys.stderr.write("kb-gateway direct listening on %s:%d (no prefix)\n"
                             % (tcp_host, tcp_port))
            sys.stderr.flush()
    if not servers:
        raise SystemExit(
            "kb-gateway: Windows 需要设置 KB_GATEWAY_TCP_HOST/KB_GATEWAY_TCP_PORT"
            "（并设 PRODUCT_PORT 指向上游端口）")
    stop = asyncio.Event()
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    try:
        await stop.wait()
    finally:
        for srv in servers:
            srv.close()
        for srv in servers:
            await srv.wait_closed()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
