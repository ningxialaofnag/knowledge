#!/usr/bin/env python3
"""知识中枢 · 自动升级 HTTP 接口。

GET  /api/update/status    当前版本、Gitee 最新版本、检查/升级进度
POST /api/update/check     异步检查 Gitee 版本标签（不阻塞页面）
POST /api/update/apply     启动升级（独立进程；会重启本服务）
POST /api/update/settings  保存自动升级开关

所有写操作要求 X-Requested-With: kb-update 请求头，避免被跨站表单误触发。
"""
from __future__ import annotations

import logging

from flask import jsonify, request

import update_engine as ue

log = logging.getLogger(__name__)


def _no_store(resp):
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    return resp


def _guard():
    if request.headers.get('X-Requested-With') != 'kb-update':
        return jsonify({'ok': False, 'error': '缺少更新请求标记，请从系统内更新面板操作'}), 400
    return None


def register(app, running_commit=''):
    @app.route('/api/update/status')
    def api_update_status():
        try:
            data = ue.get_snapshot(current_version=None, running_commit=running_commit)
        except Exception as e:  # noqa: BLE001
            log.exception('读取更新状态失败')
            return _no_store(jsonify({'ok': False, 'error': str(e)[:300]})), 500
        return _no_store(jsonify(data))

    @app.route('/api/update/check', methods=['POST'])
    def api_update_check():
        bad = _guard()
        if bad:
            return bad
        try:
            r = ue.trigger_check(force=True)
            return _no_store(jsonify({'ok': True, **r}))
        except Exception as e:  # noqa: BLE001
            log.exception('检查更新失败')
            return _no_store(jsonify({'ok': False, 'error': str(e)[:300]})), 500

    @app.route('/api/update/apply', methods=['POST'])
    def api_update_apply():
        bad = _guard()
        if bad:
            return bad
        body = request.get_json(silent=True) or {}
        if body.get('confirm') is not True:
            return _no_store(jsonify({'ok': False, 'error': '需要确认后才能升级'})), 400
        try:
            data = ue.trigger_apply(reason='manual')
            return _no_store(jsonify(data))
        except ue.UpdateError as e:
            return _no_store(jsonify({'ok': False, 'error': str(e)[:400]})), 409
        except Exception as e:  # noqa: BLE001
            log.exception('启动升级失败')
            return _no_store(jsonify({'ok': False, 'error': str(e)[:300]})), 500

    @app.route('/api/update/settings', methods=['POST'])
    def api_update_settings():
        bad = _guard()
        if bad:
            return bad
        body = request.get_json(silent=True) or {}
        if 'auto_apply' not in body or not isinstance(body.get('auto_apply'), bool):
            return _no_store(jsonify({'ok': False, 'error': 'auto_apply 必须是布尔值'})), 400
        try:
            s = ue.set_auto_apply(body['auto_apply'])
            return _no_store(jsonify({'ok': True, 'settings': s}))
        except Exception as e:  # noqa: BLE001
            log.exception('保存更新设置失败')
            return _no_store(jsonify({'ok': False, 'error': str(e)[:300]})), 500

    try:
        ue.start_daemon()
    except Exception:  # noqa: BLE001
        log.exception('启动更新检查线程失败')
