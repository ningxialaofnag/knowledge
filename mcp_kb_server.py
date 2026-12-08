#!/usr/bin/env python3
"""知识中枢 MCP 服务器（stdio 传输，仅用 Python 标准库）。

作用：把知识中枢的 HTTP 检索接口包装成 MCP 工具，任何支持 MCP 的
Agent（腾讯 WorkBuddy / Claude Desktop / Cursor / Dify / 自研脚本）
都能直接检索企业知识库，无需了解内部实现。

工具：
    kb_search  检索资料（返回来源 + 片段 + 相关度）
    kb_get     按来源取文档全文
    kb_stats   知识库规模与健康状态

用法：
    python3 mcp_kb_server.py
    KB_API_URL=http://192.168.1.18:<端口> python3 mcp_kb_server.py

环境变量：
    KB_API_URL   知识中枢地址，默认跟 RAG_PORT（见 kb_env.py）
    KB_USER      Basic Auth 用户名（知识中枢开启认证时）
    KB_PASS      Basic Auth 密码
    KB_TIMEOUT   HTTP 超时秒数，默认 30
    KB_NAME      MCP 服务器名，默认 kb

协议：JSON-RPC 2.0，按行分隔（MCP stdio transport）。
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

import kb_env  # 与 env.sh 同一套配置口径（端口/数据目录）

API = os.environ.get("KB_API_URL", kb_env.web_base()).rstrip("/")
USER = os.environ.get("KB_USER", "")
PASS = os.environ.get("KB_PASS", "")
TIMEOUT = float(os.environ.get("KB_TIMEOUT", "30"))
SERVER_NAME = os.environ.get("KB_NAME", "kb")
VERSION = "1.0.0"
PROTOCOL = "2024-11-05"

INSTRUCTIONS = (
    "这是「知识中枢」：本机/本网内的企业文档库（约数千份制度、方案、报告、会议材料）。"
    "写方案、报告、PPT、公文找素材时，先用 kb_search 检索，再按需 kb_get 读原文；"
    "不要凭空编造资料内容。"
)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _log(*args):
    print("[kb-mcp]", *args, file=sys.stderr, flush=True)


def http_json(path, params):
    """GET 知识中枢接口，返回解析后的 JSON。"""
    url = API + path
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    if clean:
        url += "?" + urllib.parse.urlencode(clean)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if USER:
        token = base64.b64encode(f"{USER}:{PASS}".encode("utf-8")).decode("ascii")
        req.add_header("Authorization", "Basic " + token)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        if e.code == 401:
            raise RuntimeError("知识中枢要求认证，请设置 KB_USER / KB_PASS") from None
        raise RuntimeError(f"知识中枢返回 HTTP {e.code}: {body}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"连不上知识中枢 {API}（{e.reason}）。"
            "请确认服务已启动，或用 KB_API_URL 指定正确地址"
        ) from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise RuntimeError("知识中枢返回的不是 JSON，请检查 KB_API_URL 是否指向知识中枢而不是别的服务") from None


# --------------------------------------------------------------------------
# 工具实现
# --------------------------------------------------------------------------
def _int(value, default, low, high):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, n))


def _fmt_num(v):
    try:
        return f"{float(v):.4f}"
    except (TypeError, ValueError):
        return "-"


def tool_search(args):
    query = str(args.get("query") or "").strip()
    if not query:
        raise ValueError("query 不能为空")
    k = _int(args.get("k"), 5, 1, 20)
    max_text = _int(args.get("max_text"), 800, 100, 4000)

    data = http_json(
        "/api/search",
        {"q": query, "k": k, "slim": "1", "max_text": max_text},
    )
    rows = data.get("results") or []
    head = (
        f"检索「{query}」：命中 {len(rows)} 条"
        f"｜模式 {data.get('mode', '?')}"
        f"｜耗时 {data.get('elapsed_ms', '?')}ms"
    )
    if not rows:
        return head + "\n没有命中。可换更宽泛的关键词，或确认资料已入库。"

    out = [head]
    for i, row in enumerate(rows, 1):
        source = row.get("source") or "(未知来源)"
        score = row.get("score")
        vec = row.get("vec_score")
        kw = row.get("kw_score")
        matched = row.get("matched") or ""
        metric = f"相关度 {_fmt_num(score)}"
        if vec is not None or kw is not None:
            metric += f"（向量 {_fmt_num(vec)} / 关键词 {_fmt_num(kw)}"
            metric += f"，命中 {matched}）" if matched else "）"
        text = (row.get("text") or "").replace("\r", "").strip()
        out.append(f"[{i}] {source}\n    {metric}\n    {text}")
    out.append("提示：需要读全文用 kb_get，source 传上面的来源路径。")
    return "\n".join(out)


def tool_get(args):
    source = str(args.get("source") or "").strip()
    if not source:
        raise ValueError("source 不能为空（先用 kb_search 拿到来源路径）")
    max_chars = _int(args.get("max_chars"), 20000, 500, 200000)

    data = http_json("/api/get", {"source": source, "max_chars": max_chars})
    content = data.get("content") or ""
    if not content:
        return (
            f"未找到来源「{source}」的正文。\n"
            "可能原因：来源路径不完全一致，或该文档尚未入库。建议先用 kb_search 拿到精确来源。"
        )
    truncated = content[: max_chars]
    note = "" if len(content) <= max_chars else f"\n\n（内容较长，已截断到 {max_chars} 字）"
    return f"来源：{source}\n字数：{len(content)}\n\n{truncated}{note}"


def tool_stats(_args):
    data = http_json("/api/stats", None)
    sources = data.get("sources") or data.get("docs")
    chunks = data.get("chunks")
    lines = [f"知识库规模：文档 {sources} 篇 / 分块 {chunks} 个"]
    status = data.get("doc_status")
    if isinstance(status, dict) and status:
        parts = [f"{k} {v}" for k, v in status.items() if isinstance(v, (int, float))]
        if parts:
            lines.append("文档状态：" + " / ".join(parts))
    for key, label in (("workdocs", "在库工作文档"), ("kpages", "知识页")):
        val = data.get(key)
        if isinstance(val, (int, float, str)) and val not in ("", None):
            lines.append(f"{label}：{val}")
    lines.append(f"接口：{API}")
    return "\n".join(lines)


TOOLS = [
    {
        "name": "kb_search",
        "description": (
            "在知识中枢（企业文档库：制度、方案、报告、会议材料等）中检索资料，"
            "返回相关文档片段、来源路径和相关度。写方案、报告、PPT、公文找素材时优先使用。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索词或自然语言问题"},
                "k": {
                    "type": "integer",
                    "description": "返回条数，1-20，默认 5",
                    "minimum": 1,
                    "maximum": 20,
                },
                "max_text": {
                    "type": "integer",
                    "description": "每条片段最大字符数，默认 800",
                    "minimum": 100,
                    "maximum": 4000,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "kb_get",
        "description": "按来源路径读取知识库文档全文。先用 kb_search 检索拿到来源路径。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "文档来源路径（kb_search 返回的 source）"},
                "max_chars": {
                    "type": "integer",
                    "description": "最多返回字符数，默认 20000",
                    "minimum": 500,
                    "maximum": 200000,
                },
            },
            "required": ["source"],
            "additionalProperties": False,
        },
    },
    {
        "name": "kb_stats",
        "description": "查看知识中枢的规模与健康状态（文档数、分块数、接口地址）。",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

HANDLERS = {
    "kb_search": tool_search,
    "kb_get": tool_get,
    "kb_stats": tool_stats,
}


# --------------------------------------------------------------------------
# JSON-RPC
# --------------------------------------------------------------------------
def _result(msg_id, payload):
    return {"jsonrpc": "2.0", "id": msg_id, "result": payload}


def _error(msg_id, code, message):
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle(req):
    """处理单条请求；通知类（无 id）返回 None。"""
    method = req.get("method") or ""
    msg_id = req.get("id")
    params = req.get("params") or {}

    if msg_id is None and method.startswith("notifications/"):
        return None

    if method == "initialize":
        return _result(
            msg_id,
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": VERSION},
                "instructions": INSTRUCTIONS,
            },
        )

    if method == "ping":
        return _result(msg_id, {})

    if method == "tools/list":
        return _result(msg_id, {"tools": TOOLS})

    if method == "tools/call":
        name = params.get("name") or ""
        args = params.get("arguments") or {}
        handler = HANDLERS.get(name)
        if handler is None:
            return _result(
                msg_id,
                {
                    "content": [{"type": "text", "text": f"未知工具：{name}"}],
                    "isError": True,
                },
            )
        if not isinstance(args, dict):
            args = {}
        try:
            text = handler(args)
            return _result(msg_id, {"content": [{"type": "text", "text": text}], "isError": False})
        except Exception as e:  # 工具内部错误按 MCP 约定返回 isError
            _log("tool", name, "failed:", e)
            return _result(
                msg_id,
                {"content": [{"type": "text", "text": f"调用失败：{e}"}], "isError": True},
            )

    if method == "resources/list":
        return _result(msg_id, {"resources": []})

    if method == "prompts/list":
        return _result(msg_id, {"prompts": []})

    if method in ("notifications/initialized", "notifications/cancelled", "logging/setLevel"):
        return None

    return _error(msg_id, -32601, f"Method not found: {method}")


def main():
    _log(f"started, api={API}, protocol={PROTOCOL}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            _log("bad json:", e)
            sys.stdout.write(json.dumps(_error(None, -32700, "Parse error")) + "\n")
            sys.stdout.flush()
            continue
        if not isinstance(req, dict) or "method" not in req:
            # 客户端发来的响应（我们不主动发请求），忽略
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    try:
        main()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
