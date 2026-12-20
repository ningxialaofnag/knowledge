#!/usr/bin/env python3
"""第 4 步知识同进程冒烟。

在测试数据根上启动产品 app，直接调用 ``app.kb.search()/answer()`` 与
``/api/search``、``/api/ask``、``/api/search/stats``、``/api/get``；
同时拦截 socket.connect，断言知识调用不向 127.0.0.1:8765/8766 发请求。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

QUERY = os.environ.get("KB_SMOKE_QUERY", "网络安全等级保护")


async def run() -> dict:
    from langbot.pkg.product.settings import load_settings

    # 必须先把产品设置投影到环境，再导入 app；kb_core 路径在首次 import 时固定。
    settings = load_settings()
    settings.apply_to_env()
    settings.ensure_directories()
    from kb_core import config
    from langbot.pkg.product.app import create_app

    app = create_app(settings)
    attempts: list[tuple] = []
    original_connect = socket.socket.connect

    def guard(self, address, *args, **kwargs):
        if (
            isinstance(address, tuple)
            and len(address) >= 2
            and address[0] in ("127.0.0.1", "localhost", "::1")
            and address[1] in (8765, 8766)
        ):
            attempts.append(address)
            raise AssertionError(f"知识调用发生本机自调用：{address}")
        return original_connect(self, address, *args, **kwargs)

    started = time.monotonic()
    socket.socket.connect = guard
    try:
        direct = await app.kb.search(QUERY, top_k=5)
        direct_answer = await app.kb.answer(QUERY, k=5)
        client = app.test_client()

        search_response = await client.get(
            "/api/search", query_string={"q": QUERY, "k": "5"}
        )
        search = await search_response.get_json()
        ask_response = await client.post(
            "/api/ask", json={"q": QUERY, "k": "5"}
        )
        asked = await ask_response.get_json()
        stats_response = await client.get("/api/search/stats")
        stats = await stats_response.get_json()

        source = search["results"][0]["source"] if search.get("results") else ""
        get_response = await client.get(
            "/api/get", query_string={"source": source, "max_chars": "1200"}
        )
        document = await get_response.get_json()
    finally:
        socket.socket.connect = original_connect
        await app.kb.aclose()

    if not direct or not search.get("results"):
        raise AssertionError(f"真实查询没有结果：{QUERY!r}")
    if not direct_answer.get("ok") or not direct_answer.get("evidence"):
        raise AssertionError("app.kb.answer 没有返回证据")
    if not asked.get("ok") or not asked.get("answer"):
        raise AssertionError("POST /api/ask 没有返回答案")
    if not stats.get("index", {}).get("chunks"):
        raise AssertionError("检索统计没有分块数")
    if not document.get("found"):
        raise AssertionError("按来源取全文失败")
    if attempts:
        raise AssertionError(f"知识调用发生本机自调用：{attempts}")

    return {
        "query": QUERY,
        "elapsed_s": round(time.monotonic() - started, 2),
        "kb_root": config.KB_ROOT,
        "kb_data_root": config.KB_DATA_ROOT,
        "model_path": config.KB_MODEL_PATH,
        "onnx_model": config.KB_ONNX_MODEL_PATH,
        "direct_search_count": len(direct),
        "direct_answer_mode": direct_answer.get("mode"),
        "direct_answer_evidence": len(direct_answer.get("evidence") or []),
        "search": {
            "status": search_response.status_code,
            "count": search.get("count"),
            "mode": search.get("mode"),
            "bm25_ready": search.get("bm25_ready"),
            "source": source,
            "snippet": (search["results"][0].get("text") or "")[:160] if search.get("results") else "",
        },
        "ask": {
            "status": ask_response.status_code,
            "ok": asked.get("ok"),
            "mode": asked.get("mode"),
            "answer": (asked.get("answer") or "")[:200],
            "evidence": len(asked.get("evidence") or []),
        },
        "stats": {
            "status": stats_response.status_code,
            "chunks": stats.get("index", {}).get("chunks"),
            "ready": stats.get("index", {}).get("ready"),
        },
        "get": {
            "status": get_response.status_code,
            "found": document.get("found"),
            "chars": document.get("chars"),
        },
        "local_8765_8766_connect_attempts": len(attempts),
    }


def _apply_dev_defaults() -> None:
    """未显式传环境时复用 step-4 测试知识根与旧仓库只读向量模型。"""

    dev = ROOT.parent / "kb-next-dev"
    step4 = dev / "step-4-kb-root"
    if not os.environ.get("KB_ROOT") and step4.is_dir():
        os.environ["KB_ROOT"] = str(step4)
        os.environ.setdefault("KB_DATA_DIR", str(step4 / "data"))
        os.environ.setdefault("KB_SOURCES_DIR", str(step4 / "sources"))
    old_models = ROOT.parent / "rag-stack" / "models"
    embed = old_models / "models/AI-ModelScope--bge-small-zh-v1.5/snapshots/master"
    onnx = old_models / "onnx/bge-small-zh-v1.5.onnx"
    if not os.environ.get("KB_MODEL_PATH") and embed.is_dir():
        os.environ["KB_MODEL_PATH"] = str(embed)
    if not os.environ.get("KB_ONNX_MODEL") and onnx.is_file():
        os.environ["KB_ONNX_MODEL"] = str(onnx)


def main() -> int:
    _apply_dev_defaults()
    # kb_core 的编码器初始化会 print 推理设备；统一送到 stderr，保证 stdout 是纯 JSON。
    with contextlib.redirect_stdout(sys.stderr):
        payload = asyncio.run(run())
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
