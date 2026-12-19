"""产品核心的 Quart 应用。

第 4 步在最小开发核心上接入同进程 ``kb_core``：检索、问答、统计与取原文
都直接调用产品层 ``KnowledgeService``，不启动或调用 8766/MCP。
用户壳仍按计划在第 16 步迁入；管理端（/admin）和旧 LangBot API
（/api/v1、/mcp）在本 fork 中不挂载。
"""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime

from quart import Quart, Response, jsonify, request

from .knowledge import KnowledgeService, KnowledgeServiceError
from .settings import ProductSettings, load_settings
from .version import (
    PRODUCT_EDITION,
    PRODUCT_NAME,
    PRODUCT_VERSION,
    UPSTREAM_COMMIT,
    UPSTREAM_LICENSE,
    UPSTREAM_NAME,
    UPSTREAM_VERSION,
)


def _git_commit(repo_root: str) -> str:
    env_commit = os.environ.get("KB_COMMIT", "").strip()
    if env_commit:
        return env_commit
    try:
        completed = subprocess.run(
            ["git", "-C", repo_root, "rev-parse", "--short", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
        return completed.stdout.strip() if completed.returncode == 0 else "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def create_app(settings: ProductSettings | None = None, *, knowledge=None) -> Quart:
    settings = settings or load_settings()
    settings.validate()
    app = Quart(__name__)
    app.config["KB_SETTINGS"] = settings
    started_at = time.monotonic()
    commit = _git_commit(str(settings.repo_root))

    # 产品核心启动即初始化 kb_core。测试/工具可注入假服务；真实运行必须给出
    # KnowledgeService，由它把同步 kb_core 调用放进有界线程池。
    if knowledge is None:
        service = KnowledgeService(settings)
        service.start()
    else:
        service = knowledge
    app.kb = service
    app.extensions["kb"] = service

    def health_payload() -> dict:
        return {
            "status": "ok",
            "service": "kb-next",
            "version": PRODUCT_VERSION,
            "profile": settings.profile,
            "pid": os.getpid(),
            "uptime_s": round(time.monotonic() - started_at, 3),
            "time": _now(),
            "knowledge_ready": bool(getattr(service, "ready", False)),
        }

    @app.get("/")
    async def index() -> Response:
        body = (
            "<!doctype html>\n"
            '<html lang="zh-CN"><head><meta charset="utf-8">'
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{PRODUCT_NAME} · 新核心</title></head><body>"
            f"<h1>{PRODUCT_NAME}</h1>"
            f"<p>新核心 {PRODUCT_VERSION} · 开发阶段（{settings.profile}）</p>"
            "<p>知识检索、问答与统计已同进程接入；用户界面将在第 16 步迁入。</p>"
            '<p><a href="/api/version">/api/version</a> · '
            '<a href="/healthz">/healthz</a> · '
            '<a href="/api/search?q=网络安全等级保护">/api/search</a> · '
            '<a href="/api/search/stats">/api/search/stats</a></p>'
            "</body></html>"
        )
        return Response(body, mimetype="text/html")

    @app.get("/healthz")
    async def healthz():
        payload = health_payload()
        payload.update({"code": 0, "msg": "ok", "resources": {}})
        return jsonify(payload)

    @app.get("/health")
    @app.get("/api/health")
    async def health():
        return jsonify(health_payload())

    @app.get("/api/version")
    async def api_version():
        return jsonify(
            {
                "ok": True,
                "product": PRODUCT_NAME,
                "version": PRODUCT_VERSION,
                "edition": PRODUCT_EDITION,
                "owner": "方志宁",
                "commit": commit,
                "profile": settings.profile,
                "time": _now(),
            }
        )

    @app.get("/api/about")
    async def api_about():
        return jsonify(
            {
                "ok": True,
                "owner": "方志宁",
                "org": PRODUCT_NAME,
                "product": PRODUCT_NAME,
                "version": PRODUCT_VERSION,
                "copyright": "© 2026 方志宁",
                "license": "MIT",
                "edition": PRODUCT_EDITION,
                "commit": commit,
                "endpoints": [
                    "/healthz",
                    "/api/health",
                    "/api/version",
                    "/api/about",
                    "/api/product/status",
                    "/api/search",
                    "/api/search/stats",
                    "/api/get",
                    "/api/ask",
                    "/api/knowledge/stats",
                ],
                "third_party": [
                    {
                        "name": UPSTREAM_NAME,
                        "version": UPSTREAM_VERSION,
                        "commit": UPSTREAM_COMMIT,
                        "license": UPSTREAM_LICENSE,
                        "notice": "THIRD-PARTY-NOTICES.md / LICENSES/LangBot-Apache-2.0.txt",
                    }
                ],
            }
        )

    @app.get("/api/product/status")
    async def api_product_status():
        payload = health_payload()
        payload.update(
            {
                "ok": True,
                "edition": PRODUCT_EDITION,
                "stage": "step-4-knowledge-service",
                "storage": settings.public_status(),
                "capabilities": {
                    "knowledge": True,
                    "agent": False,
                    "writing": False,
                    "channels": False,
                },
                "knowledge": service.status() if callable(getattr(service, "status", None)) else {},
            }
        )
        return jsonify(payload)

    def _bad(error: str, status: int = 400):
        return jsonify({"ok": False, "error": error}), status

    def _service_failure(action: str, exc: Exception):
        status = 503 if isinstance(exc, KnowledgeServiceError) else 500
        app.logger.warning("知识%s失败: %s", action, exc)
        return jsonify({"ok": False, "error": f"知识{action}失败：{str(exc)[:200]}"}), status

    @app.get("/api/search")
    async def api_search():
        q = (request.args.get("q") or "").strip()
        if len(q) > 200:
            return _bad("查询过长(最多200字)")
        try:
            k = int(request.args.get("k", 8))
        except (TypeError, ValueError):
            return _bad("k 必须是整数")
        if not 1 <= k <= 50:
            return _bad("k 需在 1~50 之间")
        if not q:
            return jsonify(
                {
                    "ok": True,
                    "query": q,
                    "results": [],
                    "mode": "empty",
                    "count": 0,
                    "elapsed_ms": 0,
                    "cached": False,
                }
            )

        slim = (request.args.get("slim") or "").lower() in ("1", "true", "yes", "on")
        nocache = (request.args.get("nocache") or "").lower() in ("1", "true", "yes", "on")
        try:
            max_text = int(request.args.get("max_text", 1200))
        except (TypeError, ValueError):
            max_text = 1200
        max_text = max(100, min(4000, max_text))
        try:
            raw_min_sim = request.args.get("min_sim")
            min_sim = float(raw_min_sim) if raw_min_sim not in (None, "") else None
            raw_min_bm25 = request.args.get("min_bm25")
            min_bm25 = float(raw_min_bm25) if raw_min_bm25 not in (None, "") else None
        except (TypeError, ValueError):
            return _bad("min_sim/min_bm25 必须是数字")

        started = time.monotonic()
        try:
            meta = await service.search_ex(
                q,
                top_k=k,
                min_sim=min_sim,
                min_bm25=min_bm25,
                use_cache=not nocache,
            )
        except Exception as e:  # noqa: BLE001
            return _service_failure("检索", e)

        results = list(meta.get("results") or [])
        if slim:
            results = [
                {
                    "source": item.get("source"),
                    "text": (item.get("text") or "")[:max_text],
                    "score": item.get("score"),
                    "vec_score": item.get("vec_score"),
                    "kw_score": item.get("kw_score"),
                    "matched": item.get("matched"),
                    "exact": item.get("exact", False),
                }
                for item in results
            ]
        payload = {
            "ok": True,
            "query": q,
            "results": results,
            "mode": meta.get("mode") or "hybrid",
            "count": len(results),
            "reason": meta.get("reason"),
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cached": bool(meta.get("cached")),
            "bm25_ready": bool(meta.get("bm25_ready")),
            "index_size": meta.get("index_size"),
        }
        response = jsonify(payload)
        response.headers["X-KB-Cache"] = "HIT" if payload["cached"] else "MISS"
        return response

    @app.get("/api/search/stats")
    async def api_search_stats():
        try:
            payload = await service.search_stats()
        except Exception as e:  # noqa: BLE001
            return _service_failure("统计", e)
        return jsonify({"ok": True, **payload})

    @app.get("/api/knowledge/stats")
    async def api_knowledge_stats():
        try:
            payload = await service.stats()
        except Exception as e:  # noqa: BLE001
            return _service_failure("统计", e)
        return jsonify({"ok": True, **payload})

    @app.get("/api/get")
    async def api_get():
        source = (request.args.get("source") or "").strip()
        if not source or len(source) > 500:
            return _bad("source 非法")
        try:
            max_chars = int(request.args.get("max_chars", 20000))
        except (TypeError, ValueError):
            return _bad("max_chars 必须是整数")
        max_chars = max(500, min(200000, max_chars))
        started = time.monotonic()
        try:
            content = await service.get(source, max_chars=max_chars)
        except Exception as e:  # noqa: BLE001
            return _service_failure("读取原文", e)
        text = content or ""
        return jsonify(
            {
                "ok": True,
                "source": source,
                "found": bool(text),
                "chars": len(text),
                "content": text,
                "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            }
        )

    @app.post("/api/ask")
    async def api_ask():
        """第 4 步只做知识问答；写作分流与资料提供区在第 7 步接入。"""
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {}
        q = str(body.get("q") or "").strip()
        if not q:
            return _bad("问题不能为空")
        if len(q) > 500:
            return _bad("问题过长(最多500字)")
        try:
            k = int(body.get("k", 8))
        except (TypeError, ValueError):
            return _bad("k 必须是整数")
        k = max(3, min(k, 14))
        raw_history = body.get("history")
        history = (
            [item for item in raw_history if isinstance(item, dict)][-12:]
            if isinstance(raw_history, list)
            else []
        )
        filters = body.get("filters") if isinstance(body.get("filters"), dict) else None
        raw_provided = body.get("provided")
        provided = (
            [item for item in raw_provided if isinstance(item, dict)][:20]
            if isinstance(raw_provided, list)
            else []
        )
        try:
            result = await service.answer(
                q,
                k=k,
                history=history,
                filters=filters,
                provided=provided,
            )
        except Exception as e:  # noqa: BLE001
            return _service_failure("问答", e)
        if not isinstance(result, dict):
            result = {"ok": True, "answer": str(result)}
        result.setdefault("flow", "ask")
        return jsonify(result)

    @app.after_serving
    async def close_knowledge():
        close = getattr(service, "aclose", None)
        if callable(close):
            await close()

    @app.errorhandler(404)
    async def not_found(error):
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "not_found",
                    "path": request.path,
                    "message": "该入口在 kb-next 中不存在（管理端不挂载；旧 /api/v1 与 /mcp 不挂载）。",
                }
            ),
            404,
        )

    return app


__all__ = ["create_app"]

