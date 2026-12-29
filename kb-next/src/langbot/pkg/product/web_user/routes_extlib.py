"""文档管理 → 外部采集：只读查看四个外部库。

数据与旧站「外部采集」页是同一份知识根：采集/审核/归档仍由 ``extlib.store``
维护，这里只读取列表、统计和条目原文，不提供任何写操作。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from quart import jsonify, request

from .common import json_error

ROUTE_EXTENSION = 'product_user_extlib_routes'

# 与 extlib.config.CATEGORIES 的 key 一致，前端二级分栏按这个顺序展示。
CATS = ('std', 'lit', 'law', 'spec')


def _ensure_extlib_path() -> None:
    """外部采集模块在仓库/安装根目录，而 kb-next 只把自己的 src 放进 sys.path。"""
    from ..settings import repo_root

    root = str(Path(repo_root()).resolve().parent)
    if root not in sys.path:
        sys.path.append(root)


def _store():
    _ensure_extlib_path()
    from extlib import store

    return store


def _fulltext():
    _ensure_extlib_path()
    from extlib import fulltext

    return fulltext


async def _run(function, *args, **kwargs):
    return await asyncio.to_thread(function, *args, **kwargs)


def _read_failed(exc: Exception):
    return json_error('外部采集库读取失败：%s' % exc, 503)


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/api/extlib/docs')
    async def user_extlib_docs():
        cat = (request.args.get('cat') or '').strip() or 'std'
        if cat not in CATS:
            return json_error('未知分类：%s' % cat)
        try:
            limit = int(request.args.get('limit') or 200)
        except (TypeError, ValueError):
            return json_error('limit 必须是整数')
        limit = max(1, min(500, limit))
        try:
            store = _store()
            docs = await _run(store.list_docs, cat=cat, limit=limit)
        except Exception as exc:  # noqa: BLE001 - 外部库故障只返回可读错误
            return _read_failed(exc)
        docs = docs or []
        return jsonify(
            {
                'ok': True,
                'cat': cat,
                'docs': docs,
                'count': len(docs),
                'limit': limit,
            }
        )

    @app.get('/api/extlib/stats')
    async def user_extlib_stats():
        try:
            store = _store()
            stats = await _run(store.stats)
        except Exception as exc:  # noqa: BLE001
            return _read_failed(exc)
        return jsonify({'ok': True, 'stats': stats or {}})

    @app.get('/api/extlib/doc')
    async def user_extlib_doc():
        doc_id = str(request.args.get('id') or request.args.get('doc_id') or '').strip()
        if not doc_id:
            return json_error('缺少 id')
        cat = (request.args.get('cat') or '').strip() or None
        if cat and cat not in CATS:
            return json_error('未知分类：%s' % cat)
        try:
            store = _store()
            detail = await _run(store.doc_detail, doc_id, cat=cat)
        except Exception as exc:  # noqa: BLE001
            return _read_failed(exc)
        if not isinstance(detail, dict):
            return json_error('外部采集库返回异常', 503)
        if detail.get('ok'):
            try:
                fulltext = _fulltext()
                real_cat = (detail.get('doc') or {}).get('cat') or cat
                detail['fulltext'] = await _run(fulltext.status, real_cat, doc_id)
            except Exception:  # noqa: BLE001 - 全文状态读不到不影响详情
                pass
        return jsonify(detail)

    @app.get('/api/extlib/fulltext')
    async def user_extlib_fulltext_get():
        doc_id = str(request.args.get('id') or request.args.get('doc_id') or '').strip()
        if not doc_id:
            return json_error('缺少 id')
        cat = (request.args.get('cat') or '').strip() or None
        if cat and cat not in CATS:
            return json_error('未知分类：%s' % cat)
        try:
            fulltext = _fulltext()
            data = await _run(fulltext.full, cat, doc_id)
            st = await _run(fulltext.status, cat, doc_id)
        except Exception as exc:  # noqa: BLE001
            return _read_failed(exc)
        return jsonify({'ok': True, 'id': doc_id, 'fulltext': data, 'status': st})

    @app.post('/api/extlib/fulltext')
    async def user_extlib_fulltext_post():
        payload = await request.get_json(silent=True) or {}
        doc_id = str(payload.get('doc_id') or payload.get('id') or '').strip()
        if not doc_id:
            return json_error('缺少 doc_id')
        cat = str(payload.get('cat') or '').strip() or None
        if cat and cat not in CATS:
            return json_error('未知分类：%s' % cat)
        refresh = bool(payload.get('refresh'))
        try:
            fulltext = _fulltext()
            out = await _run(fulltext.start, cat, doc_id, refresh)
        except Exception as exc:  # noqa: BLE001
            return _read_failed(exc)
        if not out.get('ok'):
            return json_error(out.get('error') or '无法启动全文翻译', 400)
        return jsonify(out)
