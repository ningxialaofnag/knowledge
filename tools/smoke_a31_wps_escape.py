#!/usr/bin/env python3
"""A-31：WPS 上次同步结果里的状态/时间字段不能注入 DOM。

用法:
    venv/bin/python tools/smoke_a31_wps_escape.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a31_wps_escape.py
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


def wait_for(page, predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(100)
        if predicate():
            return True
    return predicate()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    payload = {
        'ok': True,
        'config': {'enabled': True, 'interval_minutes': 10, 'target_dir': 'WPSDCS'},
        'auth': {'state': 'unauthorized', 'message': '未授权', 'url': ''},
        'sync': {
            'running': False, 'current': '', 'started_at': '',
            'last_status': '<img data-a31="status" src="x" '
                           'onerror="window.__a31=1">A31PROBE-status',
            'last_run_at': '',
            'last_finished_at': '<img data-a31="time" src="y" '
                                'onerror="window.__a31=2">A31PROBE-time',
            'last_error': '', 'last_reason': 'manual', 'next_run_at': '',
            'counts': {'files': 1, 'folders': 0, 'new': 0, 'updated': 0,
                       'moved': 0, 'skipped': 0, 'failed': 0, 'seconds': 1},
        },
        'target': {'label': 'WPSDCS', 'relative': 'sources/workdocs/WPSDCS'},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        page.route(
            '**/api/wps/status',
            lambda route: route.fulfill(
                status=200, content_type='application/json', body=json.dumps(payload)
            ),
        )
        page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
        page.wait_for_selector('button[data-set="wps"]', timeout=30000)
        page.click('button[data-set="wps"]')
        page.wait_for_selector('.set-panel[data-set="wps"].on', timeout=10000)
        rendered = wait_for(
            page,
            lambda: ('A31PROBE-status' in page.locator('#wpsLast').inner_text()
                     and 'A31PROBE-time' in page.locator('#wpsLast').inner_text()),
            8,
        )
        check('上次同步结果已渲染', rendered, page.locator('#wpsLast').inner_text())
        page.wait_for_timeout(300)
        check('状态字段没有生成 img DOM',
              page.locator('#wpsLast img[data-a31="status"]').count() == 0)
        check('时间字段没有生成 img DOM',
              page.locator('#wpsLast img[data-a31="time"]').count() == 0)
        check('注入脚本没有执行', page.evaluate('window.__a31') is None)
        text = page.locator('#wpsLast').inner_text()
        check('恶意文本按字面显示',
              'A31PROBE-status' in text and 'A31PROBE-time' in text, text[:120])
        ctx.close()
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
