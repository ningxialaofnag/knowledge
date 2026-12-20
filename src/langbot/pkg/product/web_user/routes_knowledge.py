"""用户壳知识接口：检索/问答/文档/知识页/主题/图谱概览。

完整 boot 的 ``http_ctrl.quart_app`` 原本没有产品知识接口，只注册了对话与设置；
第 16 步在此补齐用户壳需要的只读/检索接口。业务逻辑全部走 ``KnowledgeService``
与 ``kb_core``，路由只做参数校验和序列化。
"""

from __future__ import annotations

import os
import time

from quart import jsonify, request

from .common import has_rule, json_error, knowledge, now_text

ROUTE_EXTENSION = 'product_user_knowledge_routes'


def _page_payload(page: dict) -> dict:
    rows = dict(page or {})
    rows.setdefault('quality', {})
    tags = rows.get('tags')
    if isinstance(tags, str):
        rows['tags'] = []
    return rows


def register_routes(app, ap=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True

    def service():
        return knowledge(app, ap)

    if not has_rule(app, '/api/search'):
        @app.get('/api/search')
        async def user_knowledge_search():
            q = (request.args.get('q') or '').strip()
            if len(q) > 200:
                return json_error('查询过长(最多200字)')
            try:
                k = int(request.args.get('k', 8))
            except (TypeError, ValueError):
                return json_error('k 必须是整数')
            if not 1 <= k <= 50:
                return json_error('k 需在 1~50 之间')
            if not q:
                return jsonify({'ok': True, 'query': q, 'results': [], 'mode': 'empty', 'count': 0})
            svc = service()
            if svc is None:
                return json_error('知识服务未就绪', 503)
            nocache = (request.args.get('nocache') or '').lower() in ('1', 'true', 'yes', 'on')
            try:
                raw_min_sim = request.args.get('min_sim')
                min_sim = float(raw_min_sim) if raw_min_sim not in (None, '') else None
                raw_min_bm25 = request.args.get('min_bm25')
                min_bm25 = float(raw_min_bm25) if raw_min_bm25 not in (None, '') else None
            except (TypeError, ValueError):
                return json_error('min_sim/min_bm25 必须是数字')
            started = time.monotonic()
            try:
                meta = await svc.search_ex(
                    q, top_k=k, min_sim=min_sim, min_bm25=min_bm25, use_cache=not nocache
                )
            except Exception as exc:  # noqa: BLE001
                return json_error(f'知识检索失败：{str(exc)[:160]}', 503)
            results = list(meta.get('results') or [])
            slim = (request.args.get('slim') or '').lower() in ('1', 'true', 'yes', 'on')
            try:
                max_text = int(request.args.get('max_text', 1200))
            except (TypeError, ValueError):
                max_text = 1200
            max_text = max(100, min(4000, max_text))
            if slim:
                results = [
                    {
                        'source': item.get('source'),
                        'text': (item.get('text') or '')[:max_text],
                        'score': item.get('score'),
                        'vec_score': item.get('vec_score'),
                        'kw_score': item.get('kw_score'),
                        'matched': item.get('matched'),
                        'exact': item.get('exact', False),
                    }
                    for item in results
                ]
            response = jsonify(
                {
                    'ok': True,
                    'query': q,
                    'results': results,
                    'mode': meta.get('mode') or 'hybrid',
                    'count': len(results),
                    'reason': meta.get('reason'),
                    'elapsed_ms': round((time.monotonic() - started) * 1000, 1),
                    'cached': bool(meta.get('cached')),
                    'bm25_ready': bool(meta.get('bm25_ready')),
                    'index_size': meta.get('index_size'),
                }
            )
            response.headers['X-KB-Cache'] = 'HIT' if meta.get('cached') else 'MISS'
            return response

    if not has_rule(app, '/api/get'):
        @app.get('/api/get')
        async def user_knowledge_get():
            source = (request.args.get('source') or '').strip()
            if not source or len(source) > 500:
                return json_error('source 非法')
            try:
                max_chars = int(request.args.get('max_chars', 20000))
            except (TypeError, ValueError):
                return json_error('max_chars 必须是整数')
            max_chars = max(500, min(200000, max_chars))
            svc = service()
            if svc is None:
                return json_error('知识服务未就绪', 503)
            started = time.monotonic()
            try:
                content = await svc.get(source, max_chars=max_chars)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取原文失败：{str(exc)[:160]}', 503)
            text = content or ''
            return jsonify(
                {
                    'ok': True,
                    'source': source,
                    'found': bool(text),
                    'chars': len(text),
                    'content': text,
                    'elapsed_ms': round((time.monotonic() - started) * 1000, 1),
                }
            )

    if not has_rule(app, '/api/ask', 'POST'):
        @app.post('/api/ask')
        async def user_knowledge_ask():
            body = await request.get_json(silent=True) or {}
            if not isinstance(body, dict):
                body = {}
            q = str(body.get('q') or '').strip()
            if not q:
                return json_error('问题不能为空')
            if len(q) > 500:
                return json_error('问题过长(最多500字)')
            try:
                k = int(body.get('k', 8))
            except (TypeError, ValueError):
                return json_error('k 必须是整数')
            k = max(3, min(k, 14))
            raw_history = body.get('history')
            history = [x for x in raw_history if isinstance(x, dict)][-12:] if isinstance(raw_history, list) else []
            filters = body.get('filters') if isinstance(body.get('filters'), dict) else None
            raw_provided = body.get('provided')
            provided = [x for x in raw_provided if isinstance(x, dict)][:20] if isinstance(raw_provided, list) else []
            svc = service()
            if svc is None:
                return json_error('知识服务未就绪', 503)
            try:
                result = await svc.answer(q, k=k, history=history, filters=filters, provided=provided)
            except Exception as exc:  # noqa: BLE001
                return json_error(f'问答失败：{str(exc)[:200]}', 503)
            if not isinstance(result, dict):
                result = {'ok': True, 'answer': str(result)}
            result.setdefault('flow', 'ask')
            return jsonify(result)

    if not has_rule(app, '/api/search/stats'):
        @app.get('/api/search/stats')
        async def user_knowledge_search_stats():
            svc = service()
            if svc is None:
                return json_error('知识服务未就绪', 503)
            try:
                return jsonify({'ok': True, **(await svc.search_stats())})
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取检索统计失败：{str(exc)[:160]}', 503)

    if not has_rule(app, '/api/knowledge/stats'):
        @app.get('/api/knowledge/stats')
        async def user_knowledge_stats():
            svc = service()
            if svc is None:
                return json_error('知识服务未就绪', 503)
            try:
                return jsonify({'ok': True, **(await svc.stats())})
            except Exception as exc:  # noqa: BLE001
                return json_error(f'读取知识统计失败：{str(exc)[:160]}', 503)

    @app.get('/api/docs')
    async def user_knowledge_docs():
        svc = service()
        if svc is None:
            return json_error('知识服务未就绪', 503)
        try:
            inv = await svc.inventory()
            vector = await svc.search_stats()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取文档清单失败：{str(exc)[:160]}', 503)
        rows = list(inv.get('docs') or [])
        q = (request.args.get('q') or '').strip().lower()
        status = (request.args.get('status') or '').strip()
        if q:
            rows = [x for x in rows if q in str(x.get('path') or '').lower() or q in str(x.get('name') or '').lower()]
        if status in ('completed', 'processing', 'pending', 'failed'):
            rows = [x for x in rows if x.get('status') == status]
        try:
            limit = max(1, min(500, int(request.args.get('limit', 50))))
        except (TypeError, ValueError):
            limit = 50
        try:
            offset = max(0, int(request.args.get('offset', 0)))
        except (TypeError, ValueError):
            offset = 0
        rows.sort(key=lambda x: float(x.get('mtime') or 0), reverse=True)
        page = rows[offset : offset + limit]
        keys = ('path', 'name', 'ext', 'size', 'mtime', 'status')
        payload_rows = [{k: row.get(k) for k in keys} for row in page]
        return jsonify(
            {
                'total': int(inv.get('total') or 0),
                'filtered': len(rows),
                'chunks': int((vector.get('index') or {}).get('chunks') or 0),
                'counts': inv.get('counts') or {},
                'workdocs_total': int(inv.get('total') or 0),
                'workdocs': int(inv.get('total') or 0),
                'kpage_covered': 0,
                'kpage_total': int(inv.get('kpage_total') or 0),
                'index_sources': int(inv.get('vector_sources') or 0),
                'offset': offset,
                'limit': limit,
                'list': payload_rows,
            }
        )

    @app.get('/api/doc_inventory')
    async def user_knowledge_doc_inventory():
        svc = service()
        if svc is None:
            return json_error('知识服务未就绪', 503)
        try:
            inv = await svc.inventory()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取文档清单失败：{str(exc)[:160]}', 503)
        rows = inv.get('docs') or []
        domains: dict[str, int] = {}
        types: dict[str, int] = {}
        for row in rows:
            rel = str(row.get('path') or '')
            domain = rel.split('/', 1)[0] if '/' in rel else '未归类'
            domains[domain] = domains.get(domain, 0) + 1
            ext = str(row.get('ext') or '')
            types[ext] = types.get(ext, 0) + 1
        return jsonify(
            {
                'total': int(inv.get('total') or 0),
                'by_domain': sorted(domains.items(), key=lambda x: -x[1]),
                'by_type': types,
                'counts': inv.get('counts') or {},
                'generated_at': inv.get('generated_at'),
            }
        )

    @app.get('/api/kpages')
    async def user_knowledge_kpages():
        svc = service()
        if svc is None:
            return json_error('知识服务未就绪', 503)
        try:
            pages = await svc.kpages()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取知识页失败：{str(exc)[:160]}', 503)
        category = (request.args.get('category') or '').strip()
        q = (request.args.get('q') or '').strip().lower()
        scope = (request.args.get('scope') or '').strip()
        rows = [_page_payload(p) for p in pages]
        if scope == 'private':
            docs = await svc.inventory()
            paths = {str(d.get('path') or '') for d in docs.get('docs') or []}
            rows = [p for p in rows if str(p.get('source') or '') in paths]
        all_total = len(rows)
        if category:
            rows = [p for p in rows if (p.get('category') or '其他') == category]
        if q:
            rows = [
                p
                for p in rows
                if q in str(p.get('title') or '').lower()
                or q in str(p.get('summary') or '').lower()
                or any(q in str(t).lower() for t in (p.get('tags') or []))
            ]
        total = len(rows)
        try:
            limit = int(request.args.get('limit', 0))
        except (TypeError, ValueError):
            limit = 0
        if limit > 0:
            rows = rows[:limit]
        categories: dict[str, int] = {}
        for p in rows:
            cat = str(p.get('category') or '其他')
            categories[cat] = categories.get(cat, 0) + 1
        return jsonify(
            {
                'total': total,
                'all_total': all_total,
                'pages': rows,
                'categories': categories,
                'stats': {'total': all_total, 'categories': categories},
            }
        )

    @app.get('/api/kpages/<path:page_id>')
    async def user_knowledge_kpage_detail(page_id):
        svc = service()
        if svc is None:
            return json_error('知识服务未就绪', 503)
        safe = os.path.basename(str(page_id or ''))
        try:
            pages = await svc.kpages()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取知识页失败：{str(exc)[:160]}', 503)
        for page in pages:
            if str(page.get('id') or '') == safe:
                return jsonify({'ok': True, 'page': _page_payload(page)})
        return json_error('知识页不存在', 404)

    @app.get('/api/topics')
    async def user_knowledge_topics():
        svc = service()
        if svc is None:
            return jsonify({'topics': []})
        try:
            graph = await svc.graph()
        except Exception:  # noqa: BLE001
            return jsonify({'topics': []})
        degree: dict[str, int] = {}
        for edge in graph.get('edges') or []:
            src, dst = edge.get('from'), edge.get('to')
            if src:
                degree[src] = degree.get(src, 0) + 1
            if dst:
                degree[dst] = degree.get(dst, 0) + 1
        rows = []
        for nid, node in (graph.get('nodes') or {}).items():
            if (node or {}).get('type') == 'concept':
                rows.append({'name': (node or {}).get('label', ''), 'count': degree.get(nid, 0)})
        rows.sort(key=lambda item: -item['count'])
        return jsonify({'topics': rows[:20]})

    @app.get('/api/graph')
    async def user_knowledge_graph():
        svc = service()
        if svc is None:
            return jsonify({'nodes': {}, 'edges': []})
        try:
            return jsonify(await svc.graph())
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取图谱失败：{str(exc)[:160]}', 503)

    @app.get('/api/conversations')
    async def user_knowledge_conversations():
        # 旧对话归档不在本步迁移范围；保留入口并诚实返回空汇总。
        return jsonify({'total': 0, 'days': [], 'sources': {}, 'keys': []})

    @app.get('/api/eval')
    async def user_knowledge_eval():
        svc = service()
        if svc is None:
            return json_error('知识服务未就绪', 503)
        try:
            data = await svc.overview()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取评估数据失败：{str(exc)[:160]}', 503)
        counts = data.get('counts') or {}
        total = max(1, int(data.get('docs') or 0))
        coverage = round(100 * int(counts.get('completed') or 0) / total)
        metrics = [
            {'key': 'a1', 'name': 'a1 回答完成', 'label': '文档覆盖率', 'value': coverage,
             'formula': f'已入库 {counts.get("completed", 0)} / 有效文档 {data.get("docs", 0)}'},
            {'key': 'a2', 'name': 'a2 检索命中', 'label': '检索命中率', 'value': 0, 'formula': '未运行评估'},
            {'key': 'a3', 'name': 'a3 证据覆盖', 'label': '证据覆盖率', 'value': 0, 'formula': '未运行评估'},
            {'key': 'a4', 'name': 'a4 引用有效', 'label': '引用有效率', 'value': 0, 'formula': '未运行评估'},
            {'key': 'a5', 'name': 'a5 忠于证据', 'label': '证据忠实度', 'value': 0, 'formula': '未运行评估'},
            {'key': 'a6', 'name': 'a6 诚实拒答', 'label': '拒答正确率', 'value': 0, 'formula': '未运行评估'},
            {'key': 'a7', 'name': 'a7 异常稳健', 'label': '服务稳健度', 'value': 100, 'formula': '图谱统计可用'},
        ]
        weights = {'a1': 0.22, 'a2': 0.18, 'a3': 0.15, 'a4': 0.12, 'a5': 0.14, 'a6': 0.09, 'a7': 0.10}
        score = round(sum(m['value'] * weights[m['key']] for m in metrics))
        return jsonify(
            {
                'ok': True,
                'total_score': score,
                'grade': '优秀' if score >= 85 else '良好' if score >= 70 else '合格' if score >= 55 else '待改进',
                'metrics': metrics,
                'weights': weights,
                'risks': [],
                'problem_docs': [],
                'missing_kpages': [],
                'workdocs': data.get('docs', 0),
                'docs': int(counts.get('completed') or 0),
                'kpages': data.get('kpages', 0),
                'total_nodes': data.get('nodes', 0),
                'edges': data.get('edges', 0),
                'generated_at': now_text(),
                'note': '第 16 步只提供用户壳；完整评估器迁移在第 19 步回归时补齐。',
            }
        )

    @app.get('/api/docs/unlisted')
    async def user_knowledge_docs_unlisted():
        return jsonify({'ok': True, 'items': [], 'total': 0})
