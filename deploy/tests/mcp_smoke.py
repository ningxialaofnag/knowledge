#!/usr/bin/env python3
"""MCP 冒烟测试：起一个 mcp_kb_server.py 子进程，走一遍真实握手。

用法：
    python3 deploy/tests/mcp_smoke.py [知识中枢地址]
默认 http://127.0.0.1:8765。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(os.path.dirname(HERE)), "mcp_kb_server.py")
API = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("KB_API_URL", "http://127.0.0.1:8765")


def main():
    env = dict(os.environ, KB_API_URL=API)
    proc = subprocess.Popen(
        [sys.executable, SERVER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    next_id = [0]

    def rpc(method, params=None):
        next_id[0] += 1
        req = {"jsonrpc": "2.0", "id": next_id[0], "method": method}
        if params is not None:
            req["params"] = params
        proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            err = proc.stderr.read()
            raise SystemExit(f"服务器无响应（退出？）\n{err}")
        return json.loads(line)

    init = rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                              "clientInfo": {"name": "smoke", "version": "0"}})
    assert init["result"]["protocolVersion"] == "2024-11-05", init
    assert init["result"]["serverInfo"]["name"], init
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    proc.stdin.flush()
    print("initialize OK ->", init["result"]["serverInfo"])

    listed = rpc("tools/list")["result"]["tools"]
    names = [t["name"] for t in listed]
    assert names == ["kb_search", "kb_get", "kb_stats"], names
    print("tools/list OK ->", names)

    stats = rpc("tools/call", {"name": "kb_stats", "arguments": {}})["result"]
    assert not stats.get("isError"), stats
    print("kb_stats OK ->", stats["content"][0]["text"].splitlines()[0])

    found = rpc(
        "tools/call",
        {"name": "kb_search", "arguments": {"query": "数据贯通", "k": 2, "max_text": 200}},
    )["result"]
    assert not found.get("isError"), found
    text = found["content"][0]["text"]
    assert "命中" in text, text
    print("kb_search OK ->", text.splitlines()[0])

    # 从搜索结果里取第一个来源，验证 kb_get 全文
    source = None
    for line in text.splitlines():
        if line.startswith("[1] "):
            source = line[4:].strip()
            break
    if source:
        got = rpc("tools/call", {"name": "kb_get", "arguments": {"source": source}})["result"]
        assert not got.get("isError"), got
        body = got["content"][0]["text"]
        assert "来源：" in body, body
        print("kb_get OK ->", body.splitlines()[0], f"({len(body)} 字)")

    # 错误路径：空 query 应返回 isError 而不是崩溃
    bad = rpc("tools/call", {"name": "kb_search", "arguments": {"query": ""}})["result"]
    assert bad.get("isError") is True, bad
    print("error handling OK ->", bad["content"][0]["text"])

    proc.stdin.close()
    proc.wait(timeout=10)
    print("ALL OK")


if __name__ == "__main__":
    main()
