#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MCP 两种 HTTP 传输的冒烟测试（只走网络，不起子进程、不依赖 SDK）

为什么要有它：2026-12-13 升级 0.0.57 时 app.py 被整段覆盖，`mcp_http` 的挂载
块悄悄消失，`/mcp` 从「能用」变成 404，客户端只报一句
`SSE error: Non-200 status code (404)`，看着像网络问题、其实是路由没了。
这个脚本把四种形态一次跑完，任何一项退化都会红。

覆盖：
    1. POST /mcp            initialize / tools/list → 200 JSON（Streamable HTTP）
    2. POST /mcp            notifications/initialized → 202 空体
    3. GET  /mcp            Accept: application/json → 405 + Allow（不是 404）
    4. GET  /mcp            Accept: text/event-stream → 200 + 首帧（挂得住）
    5. GET  /sse            → `event: endpoint` 带 session_id（HTTP+SSE 旧规范）
    6. POST /messages        → 202，响应从 3 开出的那条流里推回
    7. tools/call kb_stats   → isError=false（真打到检索 API）

用法：
    python3 deploy/tests/mcp_http_smoke.py [http://127.0.0.1:8765]
退出码：0 全通过；1 有失败（逐条打明细）。
"""
import json
import re
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765").rstrip("/")
TIMEOUT = 40


def post(path, payload, accept="application/json, text/event-stream"):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", accept)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def get(path, accept):
    req = urllib.request.Request(BASE + path, method="GET")
    req.add_header("Accept", accept)
    try:
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        return resp
    except urllib.error.HTTPError as e:
        return e


FAILS = []


def check(name, ok, detail=""):
    print(("  ✓ " if ok else "  ✗ ") + name + (("  —— " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name + ("：" + detail if detail else ""))


def main():
    print("MCP HTTP 冒烟 @ %s" % BASE)

    print("[1] POST /mcp initialize（Streamable HTTP）")
    code, body = post("/mcp", {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "smoke", "version": "1"}}})
    check("HTTP 200", code == 200, "实际 %s" % code)
    try:
        info = json.loads(body)["result"]["serverInfo"]
    except Exception as e:                                   # noqa: BLE001
        info = None
        check("返回是 JSON-RPC result", False, "%s / %s" % (e, body[:120]))
    check("serverInfo.name=knowledgehub",
          bool(info) and info.get("name") == "knowledgehub",
          json.dumps(info, ensure_ascii=False) if info else "")

    print("[2] POST /mcp notifications/initialized")
    code, body = post("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})
    check("HTTP 202 且空体", code == 202 and not body.strip(), "实际 %s %r" % (code, body[:60]))

    print("[3] POST /mcp tools/list")
    code, body = post("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = []
    try:
        names = [t["name"] for t in json.loads(body)["result"]["tools"]]
    except Exception:                                        # noqa: BLE001
        pass
    for want in ("kb_search", "kb_get", "kb_stats"):
        check("工具 %s 在列表里" % want, want in names, "实际 %s" % names)

    print("[4] GET /mcp  Accept: application/json  → 期望 405（不是 404）")
    resp = get("/mcp", "application/json")
    check("HTTP 405", resp.status == 405, "实际 %s" % resp.status)
    check("带 Allow 头", bool(resp.headers.get("Allow")), "缺少 Allow")

    print("[5] GET /mcp  Accept: text/event-stream  → 期望 200，且立刻拿到首帧")
    resp = get("/mcp", "text/event-stream")
    check("HTTP 200", resp.status == 200, "实际 %s" % resp.status)
    check("Content-Type 是 text/event-stream",
          "text/event-stream" in (resp.headers.get("Content-Type") or ""),
          resp.headers.get("Content-Type") or "")
    first = resp.readline().decode("utf-8", "replace").strip()
    check("首帧已到达（响应头已 flush）", bool(first), "3 秒内没收到任何字节")
    resp.close()

    print("[6] GET /sse  → endpoint 帧  →  POST /messages  →  响应从流里推回")
    stream = get("/sse", "text/event-stream")
    check("HTTP 200", stream.status == 200, "实际 %s" % stream.status)
    endpoint = ""
    for _ in range(6):
        line = stream.readline().decode("utf-8", "replace").strip()
        if line.startswith("data:"):
            endpoint = line[5:].strip()
            break
    check("首帧是 endpoint 且带 session_id",
          bool(endpoint) and "session_id=" in endpoint, "实际 %r" % endpoint)
    sid = re.search(r"session_id=([0-9a-f]+)", endpoint)
    if not sid:
        stream.close()
        return report()
    # endpoint 帧可能是相对路径，也可能是绝对 URL；两种都认，查询串必须原样带着
    path = endpoint[endpoint.index("/messages"):] if "/messages" in endpoint \
        else "/messages?session_id=" + sid.group(1)

    code, _ = post(path, {"jsonrpc": "2.0", "id": 10, "method": "initialize",
                          "params": {"protocolVersion": "2024-11-05", "capabilities": {}}})
    check("initialize POST 回 202", code == 202, "实际 %s" % code)
    code, _ = post(path, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    check("notifications 回 202", code == 202, "实际 %s" % code)
    code, _ = post(path, {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                          "params": {"name": "kb_stats", "arguments": {}}})
    check("tools/call POST 回 202", code == 202, "实际 %s" % code)

    want = '"id": 11'
    got = ""
    for _ in range(60):
        raw = stream.readline()          # 空行是帧分隔符，不是 EOF；EOF 才是 b""
        if not raw:
            break
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:") and want in line:
            got = line
            break
    stream.close()
    if not got:
        check("响应从 SSE 流推回", False, "流里没等到 id=11")
    else:
        payload = json.loads(got[5:].strip())
        check("响应从 SSE 流推回", True)
        check("tools/call 没报 isError",
              payload.get("result", {}).get("isError") is False,
              json.dumps(payload, ensure_ascii=False)[:200])

    return report()


def report():
    print()
    if FAILS:
        print("FAIL: %d 项" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("OK: 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
