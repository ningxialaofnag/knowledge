"""用户壳路由共用的小工具。"""

from __future__ import annotations

import os
from datetime import datetime


def has_rule(app, rule: str, method: str = 'GET') -> bool:
    """避免在最小产品壳与完整 LangBot boot 重复注册同一路由。"""
    try:
        for existing in app.url_map.iter_rules():
            if existing.rule == rule and method.upper() in (existing.methods or set()):
                return True
    except Exception:  # noqa: BLE001 - 测试替身可能没有 url_map
        return False
    return False


def knowledge(app, ap=None):
    service = getattr(ap, 'kb', None) if ap is not None else None
    return service if service is not None else getattr(app, 'kb', None)


def now_text() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def json_error(message: str, status: int = 400):
    from quart import jsonify

    return jsonify({'ok': False, 'error': message}), status


def pid() -> int:
    return os.getpid()


def uptime() -> float:
    return 0.0
