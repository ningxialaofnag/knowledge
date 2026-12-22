#!/usr/bin/env python3
"""A-42：WPS 授权链接只允许 https，且新窗口链接带 noopener noreferrer。

用法：
    venv/bin/python tools/smoke_a42_wps_link.py            # 修复后应全过
    venv/bin/python tools/smoke_a42_wps_link.py --before   # 修复前应失败
"""
from __future__ import annotations

import argparse
import json
import os
import time

from playwright.sync_api import sync_playwright

BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + (f'  {detail}' if detail else ''))


def payload(url: str) -> dict:
    return {
        'ok': True,
        'config': {'enabled': False, 'interval_minutes': 10, 'target_dir': 'WPSDCS'},
        'auth': {'state': 'waiting', 'message': '等待浏览器确认', 'url': url},
        'sync': {
            'running': False, 'current': '', 'started_at': '',
            'last_run_at': '', 'last_finished_at': '',
            'last_status': 'never', 'last_error': '', 'last_reason': '',
            'next_run_at': '',
            'counts': {'files': 0, 'folders': 0, 'new': 0, 'updated': 0,
                       'moved': 0, 'skipped': 0, 'failed': 0, 'seconds': 0},
        },
        'target': {'label': 'WPSDCS', 'relative': 'sources/workdocs/WPSDCS'},
    }


def wait_for(page, predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(150)
        if predicate():
            return True
    return predicate()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        errs: list[str] = []
        page.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        page.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        state = {'url': 'http://insecure.example/auth'}

        def status_handler(route):
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps(payload(state['url'])))

        page.route('**/api/wps/status', status_handler)
        page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
        page.wait_for_selector('button[data-set="wps"]', timeout=30000)
        page.click('button[data-set="wps"]')
        page.wait_for_selector('.set-panel[data-set="wps"].on', timeout=10000)
        wait_for(page, lambda: page.locator('#wpsAuthLink').is_hidden(), 6)

        def link_state():
            return page.evaluate("""() => {
              const a = document.querySelector('#wpsAuthLink');
              return {hidden: a.hidden, href: a.getAttribute('href'), rel: a.getAttribute('rel'),
                      target: a.getAttribute('target'), display: getComputedStyle(a).display};
            }""")

        bad = link_state()
        check('http 授权链接不生成可点链接', bad['hidden'] and not bad['href'], str(bad))

        for url in ('javascript:alert(1)', '//evil.example/auth', 'data:text/html,hi'):
            state['url'] = url
            page.evaluate('() => window.loadWps()')
            wait_for(page, lambda: page.evaluate(
                "() => { const a=document.querySelector('#wpsAuthLink'); return a.hidden && !a.getAttribute('href'); }"), 4)
            st = link_state()
            check(f'非 https（{url[:22]}）被拒', st['hidden'] and not st['href'], str(st))

        good = 'https://auth.wps.example/authorize?state=abc'
        state['url'] = good
        page.evaluate('() => window.loadWps()')
        wait_for(page, lambda: page.evaluate(
            "() => !!document.querySelector('#wpsAuthLink').getAttribute('href')"), 4)
        st = link_state()
        check('https 授权链接正常显示', not st['hidden'] and st['href'] == good, str(st))
        check('授权链接带 noopener noreferrer',
              st['rel'] is not None and 'noopener' in st['rel'] and 'noreferrer' in st['rel'], str(st))
        check('授权链接新窗口打开', st['target'] == '_blank', str(st))
        check('无控制台报错', not errs, str(errs[:3]))
        browser.close()

    failed = [c for c in CHECKS if not c[1]]
    print()
    if failed:
        print(f'FAILED {len(failed)}: {[c[0] for c in failed]}')
        return 1
    print(f'ALL OK ({len(CHECKS)})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
