#!/usr/bin/env python3
"""S-625：知识根整体迁移的本地接口（只负责校验/排队/查看状态）。

实际复制由 storage_relocate.py 的独立后台进程执行：它会先停写，再在旧进程
退出后继续复制；接口进程被杀掉也不影响复制和恢复。所有路径校验与旧数据保护
都在 storage_relocate 里，本模块不执行复制。
"""
from __future__ import annotations

import storage_root
import storage_relocate


def register(app):
    from flask import request, jsonify

    @app.route('/api/storage/relocate/status')
    def api_storage_relocate_status():
        try:
            return jsonify({'ok': True, **storage_relocate.public_status()})
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:300]}), 500

    @app.route('/api/storage/relocate/preview')
    def api_storage_relocate_preview():
        if not storage_relocate.supported():
            return jsonify({'ok': False, 'error': '此功能目前只在 macOS 桌面版提供'}), 400
        try:
            return jsonify({'ok': True, **storage_relocate.preview(request.args.get('path') or '')})
        except ValueError as e:
            return jsonify({'ok': False, 'error': str(e)}), 400
        except OSError as e:
            return jsonify({'ok': False, 'error': '检查目标目录失败：%s' % e}), 400
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:300]}), 500

    @app.route('/api/storage/relocate/start', methods=['POST'])
    def api_storage_relocate_start():
        if not storage_relocate.supported():
            return jsonify({'ok': False, 'error': '此功能目前只在 macOS 桌面版提供'}), 400
        d = request.get_json(silent=True) or {}
        try:
            job = storage_relocate.start_move(d.get('path') or '')
            return jsonify({'ok': True, 'job': job, 'status': storage_relocate.public_status()})
        except ValueError as e:
            return jsonify({'ok': False, 'error': str(e)}), 400
        except RuntimeError as e:
            return jsonify({'ok': False, 'error': str(e)}), 409
        except Exception as e:  # noqa: BLE001
            return jsonify({'ok': False, 'error': str(e)[:300]}), 500
