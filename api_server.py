#!/usr/bin/env python3
"""memory-wiki 常驻API服务 - 模型常驻内存, 零加载延迟"""
import os, sys, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')

import config
import wiki_engine as wiki
import rag_utils as ru
from flask import Flask, request, jsonify

app = Flask(__name__)
_cors = os.environ.get('RAG_CORS_ORIGINS', '').strip()
ru.secure_flask_app(app, service='rag-api', open_paths=('/health',),
                    cors_origins=[x.strip() for x in _cors.split(',') if x.strip()] or None)

print('[api] warming up...', flush=True)
_t0 = time.time()
wiki.get_model()
try:
    wiki.get_model().encode(['预热'], batch_size=1, show_progress_bar=False)
except Exception as e:      # noqa: BLE001
    print(f'[api] 编码器预热失败(不影响服务): {e}', flush=True)
wiki.get_db()
print(f'[api] ready in {time.time() - _t0:.2f}s', flush=True)


@app.route('/health')
def health():
    try:
        s = wiki.stats()
        return jsonify({'status': 'ok', 'sources': s['sources'], 'chunks': s['chunks'],
                        'model': 'bge-small-zh-v1.5', 'backend': 'lancedb'})
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)[:200]}), 500


@app.route('/api/search')
def api_search():
    q = (request.args.get('q') or '').strip()
    if len(q) > 200:
        return jsonify({'ok': False, 'error': '查询过长'}), 400
    try:
        k = int(request.args.get('k', 5))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'k 必须是整数'}), 400
    if not (1 <= k <= 50):
        return jsonify({'ok': False, 'error': 'k 需在 1~50'}), 400
    if not q:
        return jsonify({'results': []})
    t = time.time()
    r = wiki.search(q, k)
    return jsonify({'query': q, 'results': r, 'elapsed_ms': round((time.time() - t) * 1000, 1)})


@app.route('/api/ingest', methods=['POST'])
def api_ingest():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return jsonify({'ok': False, 'error': '请求体必须是 JSON'}), 400
    path = d.get('path')
    if not path:
        return jsonify({'ok': False, 'error': '缺少path'}), 400
    # 只允许项目内的资料目录, 防止任意文件读取/入库
    try:
        real = os.path.realpath(os.path.abspath(path))
        allowed = {os.path.realpath(config.SOURCES_DIR), os.path.realpath(config.INBOX_DIR)}
        if not any(real == a or real.startswith(a + os.sep) for a in allowed):
            return jsonify({'ok': False, 'error': '路径必须位于 sources/ 或 inbox/ 内'}), 403
    except (OSError, ValueError):
        return jsonify({'ok': False, 'error': '非法路径'}), 400
    t = time.time()
    import doc_pipeline
    r = doc_pipeline.ingest_dir(real) if os.path.isdir(real) else doc_pipeline.ingest_file(real)
    r['elapsed_ms'] = round((time.time() - t) * 1000, 1)
    return jsonify(r)


@app.route('/api/get')
def api_get():
    src = (request.args.get('source') or '').strip()
    if not src or len(src) > 500:
        return jsonify({'ok': False, 'error': 'source 非法'}), 400
    import wiki_tools
    return jsonify({'source': src, 'content': wiki_tools.wiki_get(src)})


@app.route('/api/stats')
def api_stats():
    return jsonify(wiki.stats())


if __name__ == '__main__':
    # 记下自己的 PID：守护要用「这个进程活了多久」判断是「冷启动加载中」
    # 还是「真挂了」。没有它，慢机器上守护每 2 分钟就会杀掉一个正在加载的
    # API 再起一个，永远到不了就绪（2026-12-05 预演时见过）。
    try:
        # S-616/S-627：pid 也必须跟随知识根日志目录；写死相对 logs/ 会让已配置
        # 知识根的安装每启动一次又在程序目录里重建 logs/api.pid。
        log_dir = config.LOG_DIR or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, 'api.pid'), 'w', encoding='utf-8') as _f:
            _f.write(str(os.getpid()))
    except Exception:
        pass
    app.run(host=config.HOST, port=config.API_PORT, threaded=True, debug=False)
