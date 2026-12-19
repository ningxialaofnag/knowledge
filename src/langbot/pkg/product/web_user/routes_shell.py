"""用户壳：首页、智能写作页、静态资源、兼容概览接口。"""

from __future__ import annotations

from quart import Response, jsonify, redirect, request, send_from_directory

from .. import knowledge_settings
from ..version import PRODUCT_NAME, PRODUCT_VERSION
from . import templates
from .common import has_rule, json_error, knowledge, now_text
from .prefix import apply_prefix

ROUTE_EXTENSION = 'product_user_shell_routes'


def _skills_payload(ap) -> list[dict]:
    skills = getattr(ap, 'product_skills', None) if ap is not None else None
    if skills is not None:
        cached = skills.cached_catalog()
        if cached:
            return [
                {
                    'id': row.get('id'),
                    'name': row.get('name'),
                    'summary': row.get('summary'),
                    'triggers': row.get('triggers') or [],
                    'enabled': row.get('enabled', True),
                    'source': row.get('source'),
                    'kind': row.get('kind'),
                    'legacy_id': row.get('legacy_id'),
                }
                for row in cached.values()
            ]
    # 完整 boot 还没发布仓库快照时，退到内置种子目录展示；仍只读。
    from ..skills import builtin_skill_specs

    rows = []
    for spec in builtin_skill_specs():
        rows.append(
            {
                'id': spec['name'],
                'name': spec['display_name'],
                'summary': spec['summary'],
                'triggers': spec['triggers'],
                'enabled': True,
                'source': spec['source'],
                'kind': spec['kind'],
            }
        )
    return rows


def register_routes(app, ap=None, *, settings=None) -> None:
    if ROUTE_EXTENSION in app.extensions:
        return
    app.extensions[ROUTE_EXTENSION] = True
    # Quart 默认静态路由先于后注册的路由匹配；把默认静态目录指向用户壳资源，
    # 这样 /static/* 与旧模板里的引用保持一致，也不需要再挂第二套静态路由。
    app.static_folder = str(templates.STATIC_DIR)
    app.after_request(apply_prefix)

    @app.after_request
    async def user_shell_static_cache(response):
        if request.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

    @app.get('/')
    async def user_shell_index():
        if request.args.get('page') == 'graph':
            return redirect('nebula', code=302)
        return templates.render('main.html')

    @app.get('/writing')
    async def user_shell_writing():
        return templates.render('agent.html')

    @app.get('/agent')
    async def user_shell_legacy_agent():
        return redirect('writing', code=302)

    @app.get('/manifest.webmanifest')
    async def user_shell_manifest():
        payload = {
            'name': PRODUCT_NAME,
            'short_name': PRODUCT_NAME,
            'description': '知识中枢 · 检索、知识星图与智能写作',
            'start_url': './',
            'scope': './',
            'display': 'standalone',
            'background_color': '#F3F0E9',
            'theme_color': '#F3F0E9',
            'lang': 'zh-CN',
            'icons': [
                {'src': 'static/icon-192.png', 'sizes': '192x192', 'type': 'image/png'},
                {'src': 'static/icon-512.png', 'sizes': '512x512', 'type': 'image/png'},
            ],
        }
        return Response(
            __import__('json').dumps(payload, ensure_ascii=False),
            mimetype='application/manifest+json',
        )

    @app.get('/favicon.ico')
    async def user_shell_favicon():
        try:
            return await send_from_directory(str(templates.STATIC_DIR), 'icon-192.png', conditional=True)
        except Exception:
            return Response(status=404)

    @app.get('/donate/<path:fn>')
    async def user_shell_donate(fn):
        # 第 16 步只保留入口形态；打赏资源不随用户壳交付。目录里存在就发，否则 404。
        try:
            return await send_from_directory(str(templates.STATIC_DIR), 'donate/' + fn, conditional=True)
        except Exception:
            return json_error('not_found', 404)

    if not has_rule(app, '/api/about'):
        @app.get('/api/about')
        async def user_shell_about():
            return jsonify(
                {
                    'ok': True,
                    'owner': '方志宁',
                    'org': PRODUCT_NAME,
                    'product': PRODUCT_NAME,
                    'version': PRODUCT_VERSION,
                    'copyright': '© 2026 方志宁',
                    'copyright_line': '© 2026 方志宁 · 知识中枢',
                    'license': 'MIT',
                    'endpoints': ['/api/health', '/api/version', '/api/about', '/api/knowledge/overview'],
                }
            )

    if not has_rule(app, '/api/version'):
        @app.get('/api/version')
        async def user_shell_version():
            return jsonify(
                {
                    'ok': True,
                    'product': PRODUCT_NAME,
                    'version': PRODUCT_VERSION,
                    'time': now_text(),
                }
            )

    if not has_rule(app, '/health'):
        @app.get('/health')
        @app.get('/api/health')
        async def user_shell_health():
            return jsonify(
                {
                    'status': 'ok',
                    'service': 'kb-next',
                    'version': PRODUCT_VERSION,
                    'time': now_text(),
                }
            )

    @app.get('/api/knowledge/overview')
    async def user_shell_overview():
        service = knowledge(app, ap)
        if service is None:
            return json_error('知识服务未就绪', 503)
        try:
            data = await service.overview()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取知识概览失败：{str(exc)[:160]}', 503)
        return jsonify({'ok': True, **data, 'time': now_text()})

    @app.get('/api/stats')
    async def user_shell_stats():
        """旧用户壳概览字段的兼容入口。"""
        service = knowledge(app, ap)
        if service is None:
            return json_error('知识服务未就绪', 503)
        try:
            data = await service.overview()
        except Exception as exc:  # noqa: BLE001
            return json_error(f'读取知识统计失败：{str(exc)[:160]}', 503)
        pages = await service.kpages()
        return jsonify(
            {
                'docs': data['docs'],
                'workdocs': data['workdocs'],
                'index_sources': data['index_sources'],
                'chunks': data['chunks'],
                'nodes': data['nodes'],
                'edges': data['edges'],
                'types': {},
                'conv_days': 0,
                'conv_msgs': 0,
                'nightly': {'compiled': 0, 'failed': 0, 'total': 0},
                'compiled': int((data.get('counts') or {}).get('processing') or 0),
                'kpages': len(pages),
                'kpage_covered': 0,
                'doc_status': data.get('counts') or {},
                'uptime_s': 0,
            }
        )

    @app.get('/api/ingest/progress')
    async def user_shell_ingest_progress():
        service = knowledge(app, ap)
        if service is None:
            return jsonify({'ok': True, 'pending': 0, 'processing': 0, 'completed': 0, 'failed': 0})
        try:
            data = await service.overview()
        except Exception:  # noqa: BLE001
            data = {}
        counts = data.get('counts') or {}
        return jsonify(
            {
                'ok': True,
                'pending': int(counts.get('pending') or 0),
                'processing': int(counts.get('processing') or 0),
                'completed': int(counts.get('completed') or 0),
                'failed': int(counts.get('failed') or 0),
                'total': int(data.get('docs') or 0),
                'compile': {'backlog': max(0, int(data.get('docs') or 0) - int(data.get('kpages') or 0))},
            }
        )

    @app.get('/api/model/status')
    async def user_shell_model_status():
        """只读探针：报告工作区默认模型是否已配置。不发起模型调用。"""
        models = getattr(ap, 'product_models', None) if ap is not None else None
        configured = False
        model_name = ''
        if models is not None:
            try:
                rows, default_uuid = await models.list_models()
                for row in rows:
                    if str(row.get('uuid') or '') == str(default_uuid or ''):
                        configured = True
                        model_name = str(row.get('name') or row.get('model') or '')
                        break
            except Exception:  # noqa: BLE001 - 未登录/未配置时诚实返回未配置
                configured = False
        return jsonify(
            {
                'ok': True,
                'configured': configured,
                'connected': configured,
                'model': model_name or ('已配置' if configured else '未配置'),
                'note': '按工作区默认模型判断；未发起真实模型调用',
            }
        )

    @app.get('/api/skills')
    async def user_shell_skills():
        return jsonify({'ok': True, 'skills': _skills_payload(ap)})

    @app.get('/api/skills/get')
    async def user_shell_skill_get():
        wanted = (request.args.get('sid') or request.args.get('name') or '').strip()
        rows = _skills_payload(ap)
        hit = None
        for row in rows:
            if wanted in {str(row.get('id')), str(row.get('name')), str(row.get('legacy_id'))}:
                hit = row
                break
        if hit is None:
            return json_error('技能不存在', 404)
        return jsonify({'ok': True, 'skill': hit})

    @app.get('/api/config')
    async def user_shell_config_get():
        return jsonify(knowledge_settings.public_config())

    @app.post('/api/config')
    async def user_shell_config_set():
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return json_error('请求体必须是 JSON 对象')
        try:
            cfg = knowledge_settings.apply_patch(body)
        except ValueError as exc:
            return json_error(str(exc))
        except Exception as exc:  # noqa: BLE001
            return json_error(f'配置写入失败：{str(exc)[:160]}', 500)
        return jsonify({'ok': True, 'config': cfg})

    @app.get('/api/settings/status')
    async def user_shell_settings_status():
        service = knowledge(app, ap)
        data = await service.overview() if service is not None else {}
        cfg = knowledge_settings.load()
        return jsonify(
            {
                'ok': True,
                'inventory': {
                    'total': int(data.get('docs') or 0),
                    'counts': data.get('counts') or {},
                    'kpage_covered': 0,
                    'kpage_total': int(data.get('kpages') or 0),
                },
                'kpages': {'total': int(data.get('kpages') or 0), 'categories': {}},
                'graph': data.get('graph') or {},
                'services': {'knowledge': bool(service and getattr(service, 'ready', False))},
                'scheduler': {},
                'running_tasks': {},
                'effects': knowledge_settings.effects(),
                'config_saved_at': (cfg or {}).get('_saved_at'),
                'generated_at': now_text(),
            }
        )
