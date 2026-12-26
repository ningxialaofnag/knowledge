#!/usr/bin/env python3
"""A-20：整理库浏览、手动重分类、待确认重试与撤销的本地接口。

只操作 <知识根>/整理库 内由 organizer 台账管理的副本；原件库、对话原文件和
知识根外路径都不改。所有写操作由 organizer 的文件锁串行化。
"""
from __future__ import annotations

import organizer


def register(app):
    from flask import request, jsonify

    def _error(e):
        if isinstance(e, (ValueError, FileExistsError)):
            return jsonify({'ok': False, 'error': str(e)[:300]}), 400
        if isinstance(e, RuntimeError):
            return jsonify({'ok': False, 'error': str(e)[:300]}), 409
        return jsonify({'ok': False, 'error': str(e)[:300]}), 500

    @app.route('/api/organized/summary')
    def api_organized_summary():
        try:
            return jsonify({'ok': True, **organizer.organization_summary()})
        except Exception as e:  # noqa: BLE001
            return _error(e)

    @app.route('/api/organized/list')
    def api_organized_list():
        try:
            return jsonify(organizer.list_organizations(
                state=request.args.get('state') or '',
                category=request.args.get('category') or '',
                q=request.args.get('q') or '',
                offset=request.args.get('offset') or 0,
                limit=request.args.get('limit') or 50))
        except Exception as e:  # noqa: BLE001
            return _error(e)

    @app.route('/api/organized/reclassify', methods=['POST'])
    def api_organized_reclassify():
        d = request.get_json(silent=True) or {}
        try:
            return jsonify(organizer.reclassify_document(
                d.get('doc_id') or '', d.get('category') or ''))
        except Exception as e:  # noqa: BLE001
            return _error(e)

    @app.route('/api/organized/retry', methods=['POST'])
    def api_organized_retry():
        d = request.get_json(silent=True) or {}
        try:
            if d.get('all') is True:
                return jsonify(organizer.retry_all_pending())
            return jsonify(organizer.retry_pending(d.get('doc_id') or ''))
        except Exception as e:  # noqa: BLE001
            return _error(e)

    @app.route('/api/organized/undo', methods=['POST'])
    def api_organized_undo():
        d = request.get_json(silent=True) or {}
        try:
            return jsonify(organizer.undo_document(d.get('doc_id') or ''))
        except Exception as e:  # noqa: BLE001
            return _error(e)
