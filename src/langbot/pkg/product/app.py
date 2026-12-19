"""最小开发核心的 Quart 应用。

第 2 步只提供健康检查与产品 API；用户壳在第 16 步迁入。
管理端（/admin）和旧 LangBot API（/api/v1、/mcp）在本 fork 中不挂载。
"""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime

from quart import Quart, Response, jsonify, request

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


def create_app(settings: ProductSettings | None = None) -> Quart:
    settings = settings or load_settings()
    settings.validate()
    app = Quart(__name__)
    app.config["KB_SETTINGS"] = settings
    started_at = time.monotonic()
    commit = _git_commit(str(settings.repo_root))

    def health_payload() -> dict:
        return {
            "status": "ok",
            "service": "kb-next",
            "version": PRODUCT_VERSION,
            "profile": settings.profile,
            "pid": os.getpid(),
            "uptime_s": round(time.monotonic() - started_at, 3),
            "time": _now(),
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
            "<p>当前只提供健康检查和产品 API；用户界面将在第 16 步迁入。</p>"
            '<p><a href="/api/version">/api/version</a> · '
            '<a href="/healthz">/healthz</a></p>'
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
                "endpoints": ["/healthz", "/api/health", "/api/version", "/api/about", "/api/product/status"],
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
                "stage": "step-2-minimal-core",
                "storage": settings.public_status(),
                "capabilities": {
                    "knowledge": False,
                    "agent": False,
                    "writing": False,
                    "channels": False,
                },
            }
        )
        return jsonify(payload)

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

