"""用户壳：首页、智能写作页、静态资源、兼容概览接口。"""

from __future__ import annotations

import asyncio
import os
import subprocess

from quart import (
    Response,
    has_request_context,
    has_websocket_context,
    jsonify,
    redirect,
    request,
    send_from_directory,
    websocket,
)

from .. import knowledge_settings
from ..labels import SKILL_KIND_LABELS, SKILL_SOURCE_LABELS
from ..version import (
    PRODUCT_EDITION,
    PRODUCT_NAME,
    PRODUCT_VERSION,
    UPSTREAM_COMMIT,
    UPSTREAM_LICENSE,
    UPSTREAM_NAME,
    UPSTREAM_VERSION,
)
from . import templates
from .common import has_rule, json_error, knowledge, now_text
from .prefix import apply_prefix, forwarding_prefix


def _commit_hash(settings=None) -> str:
    env_commit = os.environ.get('KB_COMMIT', '').strip()
    if env_commit:
        return env_commit
    root = str(getattr(settings, 'repo_root', '') or os.getcwd())
    try:
        completed = subprocess.run(
            ['git', '-C', root, 'rev-parse', '--short', 'HEAD'],
            check=False,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 'unknown'
    return completed.stdout.strip() if completed.returncode == 0 else 'unknown'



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
                    'aliases': row.get('aliases') or [],
                    'name_confirmed': bool(row.get('name_confirmed', True)),
                    'suggested_name': row.get('suggested_name') or '',
                    'purpose': row.get('purpose') or '',
                    'applicable': row.get('applicable') or '',
                    'not_applicable': row.get('not_applicable') or '',
                    'source_label': SKILL_SOURCE_LABELS.get(str(row.get('source') or ''), ''),
                    'kind_label': SKILL_KIND_LABELS.get(str(row.get('kind') or ''), ''),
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
                'source_label': SKILL_SOURCE_LABELS.get(str(spec['source'] or ''), ''),
                'kind_label': SKILL_KIND_LABELS.get(str(spec['kind'] or ''), ''),
            }
        )
    return rows


async def _skills_payload_for_api(ap) -> list[dict]:
    """S-555：缓存为空时重载真实目录；失败由调用方显式返回错误。"""

    skills = getattr(ap, 'product_skills', None) if ap is not None else None
    if skills is not None and not skills.cached_catalog():
        await skills.catalog(force=True)
        if not skills.cached_catalog():
            raise RuntimeError('技能目录加载完成但为空')
    return _skills_payload(ap)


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

    @app.after_request
    async def user_shell_security_headers(response):
        # 同源产品壳不需要通配 CORS；补回旧壳的基础安全头。
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('Referrer-Policy', 'same-origin')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        response.headers.pop('Access-Control-Allow-Origin', None)
        return response

    @app.get('/')
    async def user_shell_index():
        if request.args.get('page') == 'graph':
            return redirect('nebula', code=302)
        return templates.render('main.html')

    @app.get('/writing')
    async def user_shell_writing():
        return templates.render('writing.html')

    @app.get('/admin')
    @app.get('/admin/')
    async def user_shell_admin_console():
        # A-07：管理端收敛到知识中枢自己的系统设置页，不再打开第二套后台。
        prefix = forwarding_prefix(request)
        return redirect(f'{prefix}/?page=settings', code=302)

    @app.get('/agent-settings')
    async def user_shell_agent_settings():
        # 旧知识中枢系统设置内嵌用的设置页；页面本身按 ?embed=1&only=agent
        # 收起新壳导航，只显示智能写作六个设置节之一。入口由旧站 iframe 使用。
        return templates.render('main.html')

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
                    'edition': PRODUCT_EDITION,
                    'commit': _commit_hash(settings),
                    'copyright': '© 2026 方志宁',
                    'copyright_line': '© 2026 方志宁 · 知识中枢',
                    'license': 'MIT',
                    'endpoints': [
                        '/healthz', '/api/health', '/api/version', '/api/about',
                        '/api/product/status', '/api/knowledge/overview',
                    ],
                    'third_party': [
                        {
                            'name': UPSTREAM_NAME,
                            'version': UPSTREAM_VERSION,
                            'commit': UPSTREAM_COMMIT,
                            'license': UPSTREAM_LICENSE,
                            'notice': 'THIRD-PARTY-NOTICES.md / LICENSES/LangBot-Apache-2.0.txt',
                        }
                    ],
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
                    'edition': PRODUCT_EDITION,
                    'commit': _commit_hash(settings),
                    'profile': (getattr(settings, 'profile', '') or os.environ.get('KB_PROFILE', '')),
                    'time': now_text(),
                }
            )

    if not has_rule(app, '/api/product/status'):
        @app.get('/api/product/status')
        async def user_shell_product_status():
            service = knowledge(app, ap)
            try:
                knowledge_status = service.status() if service is not None else {}
            except Exception:  # noqa: BLE001
                knowledge_status = {}
            storage = (
                settings.public_status()
                if settings is not None
                else {
                    'edition': PRODUCT_EDITION,
                    'profile': os.environ.get('KB_PROFILE', ''),
                    'data_roots_configured': True,
                }
            )
            return jsonify(
                {
                    'ok': True,
                    'product': PRODUCT_NAME,
                    'version': PRODUCT_VERSION,
                    'edition': PRODUCT_EDITION,
                    'stage': 'step-16-user-shell',
                    'storage': storage,
                    'capabilities': {
                        'knowledge': service is not None,
                        'agent': bool(getattr(ap, 'agent_service', None)) if ap is not None else False,
                        'writing': True,
                        'channels': bool(getattr(ap, 'platform_mgr', None)) if ap is not None else False,
                    },
                    'knowledge': knowledge_status,
                    'time': now_text(),
                }
            )

    @app.errorhandler(404)
    async def user_shell_not_found(error):
        # Quart 的 websocket 路由失败时没有 request context，访问 request.path
        # 会抛 “Not within a request context”，把正常的 404 变成 500。
        if has_request_context():
            path = request.path
        elif has_websocket_context():
            path = websocket.path
        else:
            path = ''
        return (
            jsonify(
                {
                    'ok': False,
                    'error': 'not_found',
                    'path': path,
                    'message': (
                        '该入口在 kb-next 中不存在；管理端入口为 /admin（产品系统设置），'
                        '原生 /api/v1 与 /mcp 已挂载。'
                    ),
                }
            ),
            404,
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
        """入库与编译进度全景：文档管理页与概览共用旧 worker 的真实状态文件。"""
        try:
            from kb_core.knowledge import ingest_progress

            force = (request.args.get('force') or '').lower() in ('1', 'true', 'yes')
            data = await asyncio.to_thread(ingest_progress.snapshot, force)
            if isinstance(data, dict) and data.get('ok'):
                return jsonify(data)
            if isinstance(data, dict):
                return jsonify(data), 200
        except Exception:  # noqa: BLE001
            pass
        service = knowledge(app, ap)
        if service is None:
            return jsonify({'ok': True, 'pending': 0, 'processing': 0, 'completed': 0, 'failed': 0})
        try:
            overview = await service.overview()
        except Exception:  # noqa: BLE001
            overview = {}
        counts = overview.get('counts') or {}
        return jsonify(
            {
                'ok': True,
                'pending': int(counts.get('pending') or 0),
                'processing': int(counts.get('processing') or 0),
                'completed': int(counts.get('completed') or 0),
                'failed': int(counts.get('failed') or 0),
                'total': int(overview.get('docs') or 0),
                'compile': {'backlog': max(0, int(overview.get('docs') or 0) - int(overview.get('kpages') or 0))},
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
        try:
            rows = await _skills_payload_for_api(ap)
        except Exception as exc:  # noqa: BLE001 - 必须显式报错，不能静默只剩种子
            return jsonify({
                'ok': False,
                'error': f'技能目录暂时不可用：{str(exc)[:200]}',
            }), 503
        return jsonify({'ok': True, 'skills': rows})

    @app.get('/api/skills/get')
    async def user_shell_skill_get():
        wanted = (request.args.get('sid') or request.args.get('name') or '').strip()
        try:
            rows = await _skills_payload_for_api(ap)
        except Exception as exc:  # noqa: BLE001
            return jsonify({
                'ok': False,
                'error': f'技能目录暂时不可用：{str(exc)[:200]}',
            }), 503
        hit = None
        for row in rows:
            names = {
                str(row.get('id') or ''),
                str(row.get('name') or ''),
                str(row.get('legacy_id') or ''),
            }
            aliases = {str(alias) for alias in (row.get('aliases') or [])}
            if wanted.casefold() in {value.casefold() for value in names | aliases if value}:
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
        return jsonify({'ok': True, 'config': knowledge_settings.public_config(cfg)})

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
