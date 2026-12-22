#!/usr/bin/env python3
"""A-16：用真实模板与静态资源核对 [hidden] 的计算样式。

用法:
    venv/bin/python tools/smoke_a16_hidden.py            # 核对当前模板
    venv/bin/python tools/smoke_a16_hidden.py --before   # 修复前应失败

不启动服务、不访问网络：Playwright 在进程内拦截请求，`/` 返回实际模板，
`/static/*` 读取实际静态资源，外部 JS 不执行，专查 CSS 对 hidden 的处理。
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'kb-next/src/langbot/templates_user/main.html'
STATIC = ROOT / 'kb-next/src/langbot/static_user'
ORIGIN = 'http://a16.local'
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, ok))
    print(('  ok   ' if ok else '  FAIL ') + name + (f'  {detail}' if detail else ''))


def handler(route):
    path = urlparse(route.request.url).path
    if route.request.resource_type == 'script' or path.endswith('.js'):
        route.abort()
        return
    if path in ('', '/'):
        route.fulfill(status=200, content_type='text/html; charset=utf-8',
                      body=TEMPLATE.read_bytes())
        return
    if path == '/manifest.webmanifest':
        route.fulfill(status=200, content_type='application/manifest+json', body='{}')
        return
    if path.startswith('/static/'):
        target = (STATIC / path[len('/static/'):]).resolve()
        try:
            target.relative_to(STATIC.resolve())
        except ValueError:
            route.abort()
            return
        if target.is_file():
            ctype = mimetypes.guess_type(str(target))[0] or 'application/octet-stream'
            route.fulfill(status=200, content_type=ctype, body=target.read_bytes())
            return
    route.abort()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.route('**/*', handler)
        page.goto(ORIGIN + '/', wait_until='domcontentloaded')

        def disp(sel: str) -> str:
            return page.eval_on_selector(sel, 'e => getComputedStyle(e).display')

        def hidden(sel: str, value: bool) -> None:
            page.eval_on_selector(sel, '(e, v) => { e.hidden = v; }', value)

        # 1) 初始：WPS 连接/取消按钮、QR 空框与「前往平台授权」都应隐藏。
        for sel, label in [('#wpsAuthLink', 'WPS 授权链接初始隐藏'),
                           ('#wpsAuthCancel', 'WPS 取消授权初始隐藏'),
                           ('#agentQrLink', '平台授权链接初始隐藏'),
                           ('#agentQrBox', '二维码区域初始隐藏')]:
            got = disp(sel)
            check(label, got == 'none', f'display={got}')

        # 2) 二维码结束后：图片和链接在 hidden=true 时不能留下空框/空按钮。
        hidden('#agentQrImg', True)
        got_img = disp('#agentQrImg')
        check('二维码图片隐藏后不显示', got_img == 'none', f'display={got_img}')
        got_link = disp('#agentQrLink')
        check('授权链接隐藏后不显示', got_link == 'none', f'display={got_link}')

        # 3) 正常出码：解除 hidden 后图片应恢复显示，不能一律藏死。
        hidden('#agentQrBox', False)
        hidden('#agentQrImg', False)
        got_box = disp('#agentQrBox')
        got_img = disp('#agentQrImg')
        check('二维码可见时图片正常显示', got_box != 'none' and got_img == 'block',
              f'box={got_box}, img={got_img}')

        # 4) WPS 等待授权：链接/取消按钮解除 hidden 后应可点；失败后重新隐藏。
        hidden('#wpsAuthLink', False)
        hidden('#wpsAuthCancel', False)
        got_link = disp('#wpsAuthLink')
        got_cancel = disp('#wpsAuthCancel')
        check('WPS 授权等待时链接与取消按钮可见',
              got_link != 'none' and got_cancel != 'none',
              f'link={got_link}, cancel={got_cancel}')
        hidden('#wpsAuthLink', True)
        hidden('#wpsAuthCancel', True)
        got_link = disp('#wpsAuthLink')
        got_cancel = disp('#wpsAuthCancel')
        check('WPS 失败后两个按钮重新隐藏',
              got_link == 'none' and got_cancel == 'none',
              f'link={got_link}, cancel={got_cancel}')

        browser.close()

    failed = [name for name, ok in CHECKS if not ok]
    print(f'== A-16 hidden: {len(CHECKS) - len(failed)}/{len(CHECKS)} passed, FAIL: {len(failed)} ==')
    if args.before:
        return 0 if failed else 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
