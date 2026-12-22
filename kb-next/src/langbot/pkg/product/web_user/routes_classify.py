"""系统设置 → 分类设置：一键分类、草稿命名、应用、改名、回滚与体检。"""

from __future__ import annotations

import asyncio

from quart import jsonify, request

from ..classify import ClassifyError, ClassifyService
from ..settings.audit import record as audit_record
from .common import has_rule, json_error

ROUTE_EXTENSION = "product_user_classify_routes"


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def _write_guard():
    """写接口同源/自定义头守卫（与 WPS 写接口同一口径）。"""
    headers = request.headers
    if (headers.get("X-KB-Shell") or "").strip() == "1":
        return None
    if (headers.get("X-Requested-With") or "").strip() in {"kb-classify", "XMLHttpRequest"}:
        return None
    base = request.host_url.rstrip("/")
    origin = (headers.get("Origin") or "").strip().rstrip("/")
    if origin and origin == base:
        return None
    referer = (headers.get("Referer") or "").strip()
    if referer and (referer == base or referer.startswith(base + "/")):
        return None
    return json_error("缺少写操作标记，请从系统内分类设置页面操作", 403)


def _audit(ap, action: str, fields=()) -> None:
    try:
        audit_record(ap, action=action, object_id="classify", fields=fields)
    except Exception:  # noqa: BLE001
        pass


def _service(app):
    return app.extensions.get("classify_service")


def register_routes(app, ap=None, *, settings=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    if settings is None:
        from ..settings import load_settings

        settings = load_settings()
    bridge = getattr(ap, "product_model_bridge", None) if ap is not None else None
    service = ClassifyService(settings, model_bridge=bridge)
    app.extensions["classify_service"] = service

    if not has_rule(app, "/api/classify/status"):
        @app.get("/api/classify/status")
        async def user_classify_status():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            return jsonify(await _run(svc.status))

    if not has_rule(app, "/api/classify/run", "POST"):
        @app.post("/api/classify/run")
        async def user_classify_run():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象", 400)
            try:
                result = await _run(svc.run, body.get("mechanism") or "fast",
                                    body.get("k_mode") or "auto", body.get("k"))
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            except Exception as exc:  # noqa: BLE001
                return json_error(f"启动分类失败：{str(exc)[:160]}", 500)
            _audit(ap, "classify.run", {"mechanism": body.get("mechanism") or "fast",
                                        "k_mode": body.get("k_mode") or "auto"})
            return jsonify(result)

    if not has_rule(app, "/api/classify/apply", "POST"):
        @app.post("/api/classify/apply")
        async def user_classify_apply():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            try:
                result = await _run(svc.apply)
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            _audit(ap, "classify.apply", {"version": (result.get("current") or {}).get("version")})
            return jsonify(result)

    if not has_rule(app, "/api/classify/discard", "POST"):
        @app.post("/api/classify/discard")
        async def user_classify_discard():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            return jsonify(await _run(svc.discard_draft))

    if not has_rule(app, "/api/classify/rename", "POST"):
        @app.post("/api/classify/rename")
        async def user_classify_rename():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象", 400)
            draft = body.get("draft", False)
            if not isinstance(draft, bool):
                return json_error("draft 必须是布尔值", 400)
            try:
                result = await _run(svc.rename, str(body.get("galaxy_id") or ""),
                                    body.get("name"), draft=draft)
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            _audit(ap, "classify.rename", {"galaxy_id": body.get("galaxy_id")})
            return jsonify(result)

    if not has_rule(app, "/api/classify/restore", "POST"):
        @app.post("/api/classify/restore")
        async def user_classify_restore():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象", 400)
            draft = body.get("draft", False)
            if not isinstance(draft, bool):
                return json_error("draft 必须是布尔值", 400)
            try:
                result = await _run(svc.restore_name, str(body.get("galaxy_id") or ""),
                                    draft=draft)
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            _audit(ap, "classify.restore", {"galaxy_id": body.get("galaxy_id")})
            return jsonify(result)

    if not has_rule(app, "/api/classify/draft/names", "POST"):
        @app.post("/api/classify/draft/names")
        async def user_classify_draft_names():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象", 400)
            try:
                result = await _run(svc.save_draft_names, body.get("names") or {})
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            _audit(ap, "classify.draft_names", {"count": len(body.get("names") or {})})
            return jsonify(result)

    if not has_rule(app, "/api/classify/rollback", "POST"):
        @app.post("/api/classify/rollback")
        async def user_classify_rollback():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            denied = _write_guard()
            if denied is not None:
                return denied
            try:
                result = await _run(svc.rollback)
            except ClassifyError as exc:
                return json_error(str(exc), 400)
            _audit(ap, "classify.rollback", {"version": (result.get("current") or {}).get("version")})
            return jsonify(result)

    if not has_rule(app, "/api/classify/history"):
        @app.get("/api/classify/history")
        async def user_classify_history():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            return jsonify({"ok": True, "items": await _run(svc.history)})

    if not has_rule(app, "/api/classify/health"):
        @app.get("/api/classify/health")
        async def user_classify_health():
            svc = _service(app)
            if svc is None:
                return json_error("分类服务未就绪", 503)
            return jsonify(await _run(svc.health))
