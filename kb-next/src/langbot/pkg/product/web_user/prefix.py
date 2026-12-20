"""子路径部署时的根路径改写。

飞牛网关通过 ``X-Forwarded-Prefix`` 告知挂载前缀。页面里写死的
``/api/``、``/static/`` 等绝对路径必须补上前缀，否则用户会被弹回网关根。
这里只改写 HTML、JS、CSS 文本响应，不碰 JSON、SSE、文件下载。
"""

from __future__ import annotations

from quart import Request

_REWRITE_BASES = (
    '/static/',
    '/api/',
    '/writing',
    '/manifest.webmanifest',
    '/favicon.ico',
    '/nebula/',
    '/?',
)


def forwarding_prefix(request: Request) -> str:
    raw = (request.headers.get('X-Forwarded-Prefix') or '').strip()
    if not raw or raw == '/':
        return ''
    if not raw.startswith('/'):
        raw = '/' + raw
    return raw.rstrip('/')


def rewrite_text(body: str, prefix: str) -> str:
    if not prefix or not body:
        return body
    for base in _REWRITE_BASES:
        for quote in ('"', "'", '(', '='):
            body = body.replace(quote + base, quote + prefix + base)
    # 页面内以空串开头的 API 常量（例如 API('/api/...')）以上规则已覆盖；
    # 仍然补一次裸写法，避免模板里出现 `href=/static` 这类未加引号的属性。
    for base in _REWRITE_BASES:
        body = body.replace('=' + base, '=' + prefix + base)
    return body


async def apply_prefix(response):
    try:
        req = request_ctx_request()
        prefix = forwarding_prefix(req)
    except Exception:
        return response
    if not prefix:
        return response
    # 只改写用户壳自己的页面/静态资源；文档预览等 HTML 正文不能被动改字。
    path = req.path or ''
    if not (path in ('/', '/writing', '/agent-settings') or path.startswith(('/static/', '/nebula/universe/'))):
        return response
    content_type = (response.content_type or '').lower()
    if not any(kind in content_type for kind in ('text/html', 'javascript', 'text/css')):
        return response
    try:
        body = await response.get_data(as_text=True)
        if not body:
            return response
        response.set_data(rewrite_text(body, prefix))
    except Exception:
        pass
    return response


def request_ctx_request():
    from quart import request

    return request
