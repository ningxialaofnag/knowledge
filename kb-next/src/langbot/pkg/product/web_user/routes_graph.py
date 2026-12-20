"""知识星图（深色）与星云数据接口。

图谱样式按要求保持深色、本轮不做视觉改版。页面继续使用旧 ``universe`` 静态页，
数据换成本仓库的 ``kb_core`` 图谱与知识统计；所有同步重计算都放进线程池。
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re

from quart import Response, jsonify, redirect, request, send_from_directory

from . import doc_preview, nebula_data, nebula_tree, templates
from .common import json_error

ROUTE_EXTENSION = 'product_user_graph_routes'
UNIVERSE_DIR = templates.STATIC_DIR / 'universe'


def _json_bytes(payload, status: int = 200):
    return Response(
        json.dumps(payload, ensure_ascii=False),
        status=status,
        mimetype='application/json',
    )


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    @app.get('/neural')
    async def user_graph_neural():
        return redirect('nebula/universe/', code=302)

    @app.get('/nebula')
    async def user_graph_nebula():
        return redirect('nebula/universe/', code=302)

    @app.get('/nebula/mock')
    async def user_graph_mock():
        return redirect('universe/', code=302)

    @app.get('/nebula/nexus')
    async def user_graph_nexus():
        return redirect('universe/', code=302)

    @app.get('/nebula/universe/')
    async def user_graph_universe():
        target = UNIVERSE_DIR / 'universe.html'
        try:
            text = target.read_text(encoding='utf-8')
        except OSError:
            return json_error('星图页面缺失', 500)
        response = Response(text, mimetype='text/html')
        response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

    @app.get('/nebula/universe/<path:fn>')
    async def user_graph_universe_asset(fn):
        try:
            response = await send_from_directory(str(UNIVERSE_DIR), fn, conditional=True)
        except Exception:
            return json_error('not_found', 404)
        response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

    async def _nebula_payload():
        return await asyncio.to_thread(nebula_data.payload)

    @app.get('/api/nebula.js')
    async def user_graph_nebula_js():
        try:
            blob, etag = await asyncio.to_thread(nebula_data.payload_js)
        except Exception:  # noqa: BLE001
            empty = 'window.__NEBULA_DATA__={clusters:[],nodes:[],links:[]};'
            return Response(empty, mimetype='application/javascript')
        response = Response('window.__NEBULA_DATA__=' + blob + ';', mimetype='application/javascript')
        try:
            response.set_etag(etag)
        except Exception:
            pass
        response.headers['Cache-Control'] = 'private, max-age=120'
        try:
            return await response.make_conditional(request)
        except Exception:
            return response

    @app.get('/api/nebula')
    async def user_graph_nebula_data():
        try:
            data = await _nebula_payload()
        except Exception:  # noqa: BLE001
            return json_error('nebula unavailable', 503)
        response = jsonify(data)
        response.headers['Cache-Control'] = 'private, max-age=60'
        return response

    @app.get('/api/nebula/meta')
    async def user_graph_nebula_meta():
        try:
            data = await _nebula_payload()
            meta = dict(data.get('meta') or {})
            meta['sig'] = data.get('sig') or ''
            meta['ts'] = data.get('ts') or 0
        except Exception:  # noqa: BLE001
            return json_error('nebula meta unavailable', 503)
        return jsonify(meta)

    @app.get('/api/nebula/search')
    async def user_graph_nebula_search():
        q = (request.args.get('q') or '').strip()
        try:
            data = await asyncio.to_thread(
                nebula_data.search, q, request.args.get('limit') or 12
            )
        except Exception:  # noqa: BLE001
            return jsonify({'q': q, 'total': 0, 'items': [], 'error': 1})
        return jsonify(data)

    @app.get('/api/nebula/tree')
    async def user_graph_nebula_tree():
        try:
            data = await asyncio.to_thread(nebula_tree.build)
        except Exception:  # noqa: BLE001
            return json_error('nebula tree unavailable', 503)
        response = jsonify(data)
        response.headers['Cache-Control'] = 'private, max-age=120'
        return response

    @app.get('/api/nebula/list')
    async def user_graph_nebula_list():
        node = (request.args.get('node') or '').strip()
        if not re.fullmatch(r'[a-z]+(?:/[^/]{1,80}){0,2}', node or ''):
            return jsonify({'error': 'node 不合法', 'items': [], 'total': 0}), 400
        try:
            offset = max(0, int(request.args.get('offset') or 0))
            limit = min(120, max(1, int(request.args.get('limit') or 40)))
        except (TypeError, ValueError):
            offset, limit = 0, 40
        q = (request.args.get('q') or '')[:60]
        try:
            data = await asyncio.to_thread(nebula_tree.list_docs, node, q, offset, limit)
        except Exception:  # noqa: BLE001
            return json_error('文档列表读取失败', 503)
        return jsonify(data)

    @app.get('/api/nebula/doc')
    async def user_graph_nebula_doc():
        src = (request.args.get('src') or '')[:400]
        try:
            data = await asyncio.to_thread(nebula_tree.doc_meta, src)
        except Exception:  # noqa: BLE001
            return json_error('文档卡片读取失败', 503)
        return jsonify(data)

    @app.get('/api/nebula/detail')
    async def user_graph_nebula_detail():
        src = (request.args.get('src') or '')[:400]
        if not src:
            return json_error('src 必填')
        try:
            data = await asyncio.to_thread(nebula_tree.doc_detail, src)
        except Exception:  # noqa: BLE001
            return json_error('文档详情读取失败', 503)
        return jsonify(data)

    @app.get('/api/nebula/entity')
    async def user_graph_nebula_entity():
        eid = (request.args.get('id') or '')[:200]
        try:
            data = await asyncio.to_thread(nebula_tree.entity_docs, eid, 40)
        except Exception:  # noqa: BLE001
            return jsonify({'error': 1, 'items': [], 'total': 0}), 503
        return jsonify(data)

    @app.get('/api/nebula/doc/view')
    async def user_graph_nebula_doc_view():
        src = (request.args.get('src') or '')[:400]
        p = await asyncio.to_thread(nebula_tree.doc_file, src)
        if not p:
            txt = await asyncio.to_thread(nebula_tree.doc_text, src) if src else ''
            if not txt:
                return Response(
                    '<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                    '这篇文档只进了索引（向量库），没有可打开的副本。</p>',
                    status=404,
                    mimetype='text/html',
                )
            body = (
                '<meta charset="utf-8"><style>'
                'body{margin:0;padding:24px 22px 60px;background:#fff;color:#1b2430;'
                'font:15px/1.85 -apple-system,"PingFang SC","Noto Sans SC",sans-serif}'
                'h1{font-size:17px;margin:0 0 14px;color:#0f1a2a}'
                '.kbt{white-space:pre-wrap;word-break:break-word}'
                '.note{font-size:12px;color:#7a8ba3;margin:0 0 16px}</style>'
                f'<h1>{html.escape(os.path.basename(src))}</h1>'
                '<p class="note">索引里的原文（没有独立文件）：会话日志按 chunk 顺序拼回。</p>'
                f'<div class="kbt">{html.escape(txt)}</div>'
            )
            return Response(body, mimetype='text/html')
        try:
            inner, _text = await asyncio.to_thread(doc_preview.render, p)
        except ValueError as exc:
            return Response(
                '<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                f'这种格式暂不支持网页预览：{str(exc)[:120]}</p>',
                status=415,
                mimetype='text/html',
            )
        except Exception as exc:  # noqa: BLE001
            return Response(
                '<meta charset="utf-8"><p style="font:15px sans-serif;padding:24px">'
                f'转换失败：{str(exc)[:160]}</p>',
                status=500,
                mimetype='text/html',
            )
        return Response(
            doc_preview.paper(os.path.basename(p), inner, '在线预览 · 原文在知识中枢本机'),
            mimetype='text/html',
        )

    @app.get('/api/nebula/relations')
    async def user_graph_nebula_relations():
        try:
            data = await asyncio.to_thread(nebula_tree.relations)
        except Exception:  # noqa: BLE001
            return jsonify({'docs': [], 'edges': [], 'error': 1}), 503
        return jsonify(data)

    async def _alias_data_tree():
        return await user_graph_nebula_tree()

    @app.get('/nebula/data/tree.json')
    async def user_graph_alias_tree():
        return await _alias_data_tree()

    @app.get('/nebula/data/list')
    async def user_graph_alias_list():
        return await user_graph_nebula_list()

    @app.get('/nebula/data/detail')
    async def user_graph_alias_detail():
        return await user_graph_nebula_detail()

    @app.get('/nebula/data/entity')
    async def user_graph_alias_entity():
        return await user_graph_nebula_entity()

    @app.get('/nebula/data/graph.json')
    async def user_graph_alias_graph():
        return await user_graph_nebula_data()

    @app.get('/nebula/data/doc')
    async def user_graph_alias_doc():
        return await user_graph_nebula_doc()

    @app.get('/nebula/data/view')
    async def user_graph_alias_view():
        return await user_graph_nebula_doc_view()

    @app.get('/nebula/data/relations.json')
    async def user_graph_alias_relations():
        return await user_graph_nebula_relations()

    @app.get('/nebula/tree')
    async def user_graph_two_tree():
        return await _alias_data_tree()

    @app.get('/nebula/list')
    async def user_graph_two_list():
        return await user_graph_nebula_list()

    @app.get('/nebula/detail')
    async def user_graph_two_detail():
        return await user_graph_nebula_detail()

    @app.get('/nebula/entity')
    async def user_graph_two_entity():
        return await user_graph_nebula_entity()

    @app.get('/nebula/graph')
    async def user_graph_two_graph():
        return await user_graph_nebula_data()

    @app.get('/nebula/doc')
    async def user_graph_two_doc():
        return await user_graph_nebula_doc()

    @app.get('/nebula/view')
    async def user_graph_two_view():
        return await user_graph_nebula_doc_view()
