#!/usr/bin/env python3
"""隔离回归用最小服务：只注册知识根整体迁移接口，不加载真实 app/索引/模型。"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from flask import Flask, jsonify  # noqa: E402
import storage_root  # noqa: E402
import storage_web  # noqa: E402

app = Flask(__name__)
storage_web.register(app)


@app.route('/health')
def health():
    return jsonify({'status': 'ok'})


@app.route('/api/storage/status')
def storage_status():
    return jsonify(storage_root.status())


if __name__ == '__main__':
    port = int(os.environ.get('KB_LEGACY_PORT') or os.environ.get('RAG_PORT') or '0')
    app.run(host='127.0.0.1', port=port, threaded=True, use_reloader=False, debug=False)
