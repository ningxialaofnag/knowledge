"""系统设置 → WPS同步：个人 WPS 云文档的长期同步设置与状态接口。"""

from __future__ import annotations

import asyncio
import os

from quart import jsonify, request

from ..params import coerce_bool
from ..settings.audit import record as audit_record
from ..wps_sync import WpsError, WpsSyncManager
from .common import has_rule, json_error

ROUTE_EXTENSION = "product_user_wps_routes"


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def _manager(app):
    manager = app.extensions.get("wps_sync")
    if manager is None:
        return None
    return manager


def _write_guard():
    """WPS 写接口的同源/自定义头守卫（跨站简单表单 POST 必须被挡掉）。"""
    headers = request.headers
    if (headers.get("X-KB-Shell") or "").strip() == "1":
        return None
    if (headers.get("X-Requested-With") or "").strip() in {"kb-wps", "XMLHttpRequest"}:
        return None
    base = request.host_url.rstrip("/")
    origin = (headers.get("Origin") or "").strip().rstrip("/")
    if origin and origin == base:
        return None
    referer = (headers.get("Referer") or "").strip()
    if referer and (referer == base or referer.startswith(base + "/")):
        return None
    return json_error("缺少写操作标记，请从系统内 WPS 同步页面操作", 403)


def _audit(ap, action, fields=()):
    try:
        audit_record(ap, action=action, object_id="wps", fields=fields)
    except Exception:  # noqa: BLE001 - 审计失败不阻断操作
        pass


def register_routes(app, ap=None, *, settings=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    if settings is None:
        from ..settings import load_settings

        settings = load_settings()
    manager = WpsSyncManager(settings)
    app.extensions["wps_sync"] = manager
    # 只有生产 profile 自动拉 WPS（测试/开发不碰真实个人云盘）；生产也可用环境变量显式关闭。
    # 后台线程在知识中枢同一进程内，没有新服务/新端口。
    autostart = os.environ.get("KB_WPS_AUTOSTART", "1").strip().lower() not in ("0", "false", "no", "off")
    if autostart and settings.profile == "prod":
        manager.start_scheduler()

    if not has_rule(app, "/api/wps/status"):
        @app.get("/api/wps/status")
        async def user_wps_status():
            mgr = _manager(app)
            if mgr is None:
                return json_error("WPS 同步服务未就绪", 503)
            try:
                return jsonify(await _run(mgr.status))
            except Exception as exc:  # noqa: BLE001
                return json_error(f"读取 WPS 同步状态失败：{str(exc)[:180]}", 500)

    if not has_rule(app, "/api/wps/settings", "POST"):
        @app.post("/api/wps/settings")
        async def user_wps_settings():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            body = await request.get_json(silent=True)
            if not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象")
            enabled = body.get("enabled") if "enabled" in body else None
            interval = body.get("interval_minutes")
            mgr = _manager(app)
            if mgr is None:
                return json_error("WPS 同步服务未就绪", 503)
            try:
                if enabled is not None:
                    enabled = coerce_bool(enabled, field="enabled")
                status = await _run(mgr.save_config, enabled=enabled, interval_minutes=interval)
            except ValueError as exc:
                return json_error(str(exc))
            except WpsError as exc:
                return json_error(str(exc))
            except Exception as exc:  # noqa: BLE001
                return json_error(f"保存 WPS 同步设置失败：{str(exc)[:180]}", 500)
            _audit(ap, "wps.settings", ("enabled", "interval_minutes"))
            return jsonify(status)

    if not has_rule(app, "/api/wps/sync", "POST"):
        @app.post("/api/wps/sync")
        async def user_wps_sync():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            mgr = _manager(app)
            if mgr is None:
                return json_error("WPS 同步服务未就绪", 503)
            body = await request.get_json(silent=True)
            if body is not None and not isinstance(body, dict):
                return json_error("请求体必须是 JSON 对象")
            try:
                result = await _run(mgr.trigger_sync, "manual")
            except WpsError as exc:
                return json_error(str(exc), 409)
            except Exception as exc:  # noqa: BLE001
                return json_error(f"启动 WPS 同步失败：{str(exc)[:180]}", 500)
            if not result.get("ok"):
                return json_error(str(result.get("error") or "WPS 尚未授权"), 409)
            state = await _run(mgr.status)
            _audit(ap, "wps.sync", ("reason",))
            return jsonify({**result, "state": state})

    if not has_rule(app, "/api/wps/auth/start", "POST"):
        @app.post("/api/wps/auth/start")
        async def user_wps_auth_start():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            mgr = _manager(app)
            if mgr is None:
                return json_error("WPS 同步服务未就绪", 503)
            try:
                auth = await _run(mgr.start_auth)
            except WpsError as exc:
                return json_error(str(exc), 400)
            except Exception as exc:  # noqa: BLE001
                return json_error(f"启动 WPS 授权失败：{str(exc)[:180]}", 500)
            _audit(ap, "wps.auth.start", ("auth",))
            return jsonify({"ok": True, "auth": auth, "state": await _run(mgr.status)})

    if not has_rule(app, "/api/wps/auth/cancel", "POST"):
        @app.post("/api/wps/auth/cancel")
        async def user_wps_auth_cancel():
            blocked = _write_guard()
            if blocked is not None:
                return blocked
            mgr = _manager(app)
            if mgr is None:
                return json_error("WPS 同步服务未就绪", 503)
            try:
                state = await _run(mgr.cancel_auth)
            except Exception as exc:  # noqa: BLE001
                return json_error(f"取消 WPS 授权失败：{str(exc)[:180]}", 500)
            _audit(ap, "wps.auth.cancel", ("auth",))
            return jsonify({"ok": True, "state": state})

    @app.after_serving
    async def _stop_wps_scheduler():
        manager.stop_scheduler()
