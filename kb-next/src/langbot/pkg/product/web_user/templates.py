"""用户壳模板与静态资源定位。

模板与静态资源直接从仓库内置的 ``templates_user`` / ``static_user`` 读取；
写入时按 mtime 缓存，改页面无需重启（开发时方便，生产也只读一个文件）。
"""

from __future__ import annotations

from pathlib import Path

from quart import Response

PACKAGE_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES_DIR = PACKAGE_ROOT / 'templates_user'
STATIC_DIR = PACKAGE_ROOT / 'static_user'

_cache: dict[str, tuple[int, str]] = {}


def template_path(name: str) -> Path:
    target = (TEMPLATES_DIR / name).resolve()
    if TEMPLATES_DIR.resolve() not in target.parents:
        raise ValueError('模板路径非法')
    return target


def static_path(relative: str) -> Path:
    target = (STATIC_DIR / relative.lstrip('/')).resolve()
    if STATIC_DIR.resolve() not in target.parents:
        raise ValueError('静态资源路径非法')
    return target


def render(name: str, *, replacements: dict[str, str] | None = None) -> Response:
    target = template_path(name)
    try:
        mtime = target.stat().st_mtime_ns
    except OSError:
        return Response('<!doctype html><meta charset="utf-8"><h1>模板缺失</h1>', status=500, mimetype='text/html')
    cached = _cache.get(name)
    if cached is None or cached[0] != mtime:
        text = target.read_text(encoding='utf-8')
        _cache[name] = (mtime, text)
    else:
        text = cached[1]
    for old, new in (replacements or {}).items():
        text = text.replace(old, new)
    response = Response(text, mimetype='text/html')
    response.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return response
