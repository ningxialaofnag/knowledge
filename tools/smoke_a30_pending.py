#!/usr/bin/env python3
"""A-30：WPS 保存/立即同步/取消请求中禁用按钮；unavailable 禁用“连接 WPS”。

用法:
    venv/bin/python tools/smoke_a30_pending.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a30_pending.py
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


def status_payload(auth_state: str = 'waiting') -> dict:
    messages = {
        'waiting': '等待浏览器确认',
        'unauthorized': '未授权',
        'unavailable': '同步组件未安装',
    }
    return {
        'ok': True,
        'config': {'enabled': True, 'interval_minutes': 10, 'target_dir': 'WPSDCS'},
        'auth': {
            'state': auth_state,
            'message': messages.get(auth_state, ''),
            'url': 'https://mcp-center.wps.cn/kdocs-auth/auth-guide?auth_code=unit-test'
            if auth_state == 'waiting' else '',
            'started_at': '2026-12-22 16:00:00' if auth_state == 'waiting' else '',
        },
        'sync': {
            'running': False, 'current': '', 'started_at': '',
            'last_run_at': '', 'last_finished_at': '',
            'last_status': 'ok', 'last_error': '', 'last_reason': 'manual',
            'next_run_at': '',
            'counts': {'files': 1, 'folders': 0, 'new': 0, 'updated': 0,
                       'moved': 0, 'skipped': 0, 'failed': 0, 'seconds': 1},
        },
        'target': {'label': 'WPSDCS', 'relative': 'sources/workdocs/WPSDCS'},
    }


def wait_for(page, predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(100)
        if predicate():
            return True
    return predicate()


def open_wps(page) -> None:
    page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_selector('button[data-set="wps"]', timeout=30000)
    page.click('button[data-set="wps"]')
    page.wait_for_selector('.set-panel[data-set="wps"].on', timeout=10000)


def install_delayed_posts(page) -> None:
    payloads = {
        'save': status_payload('waiting'),
        'sync': {'ok': True, 'message': '同步已开始', 'state': status_payload('waiting')},
        'cancel': {'ok': True, 'state': status_payload('unauthorized')},
    }
    page.evaluate(
        """(payloads) => {
          const orig = window.fetch.bind(window);
          const make = (body) => new Promise((resolve) => {
            setTimeout(() => resolve(new Response(JSON.stringify(body), {
              status: 200, headers: {'Content-Type': 'application/json'}
            })), 900);
          });
          window.fetch = (url, opt) => {
            const u = String(url);
            const method = (opt && opt.method) || 'GET';
            if (method === 'POST' && u.endsWith('/api/wps/settings')) return make(payloads.save);
            if (method === 'POST' && u.endsWith('/api/wps/sync')) return make(payloads.sync);
            if (method === 'POST' && u.endsWith('/api/wps/auth/cancel')) return make(payloads.cancel);
            return orig(url, opt);
          };
        }""",
        payloads,
    )


def scenario_unavailable(browser) -> None:
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    page.route(
        '**/api/wps/status',
        lambda route: route.fulfill(
            status=200, content_type='application/json',
            body=json.dumps(status_payload('unavailable')),
        ),
    )
    open_wps(page)
    ready = wait_for(
        page,
        lambda: '同步组件未安装' in page.locator('#wpsAuth').inner_text(),
        8,
    )
    check('unavailable 状态已渲染', ready,
          page.locator('#wpsAuth').inner_text())
    check('unavailable 时连接 WPS 按钮禁用',
          page.locator('#wpsAuthStart').is_disabled())
    ctx.close()


def scenario_pending(browser) -> None:
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    page.route(
        '**/api/wps/status',
        lambda route: route.fulfill(
            status=200, content_type='application/json',
            body=json.dumps(status_payload('waiting')),
        ),
    )
    open_wps(page)
    cancel = page.locator('#wpsAuthCancel')
    wait_for(page, lambda: cancel.is_visible() and cancel.is_enabled(), 8)
    install_delayed_posts(page)

    save = page.locator('button[onclick="saveWpsSettings()"]')
    wait_for(page, lambda: save.is_enabled(), 3)
    save.click()
    page.wait_for_timeout(150)
    check('保存请求中保存按钮禁用', save.is_disabled())
    check('保存请求结束后恢复可用', wait_for(page, lambda: save.is_enabled(), 4))

    sync = page.locator('button[onclick="wpsSyncNow()"]')
    sync.click()
    page.wait_for_timeout(150)
    check('立即同步请求中按钮禁用', sync.is_disabled())
    check('立即同步请求结束后恢复可用', wait_for(page, lambda: sync.is_enabled(), 4))

    cancel.click()
    page.wait_for_timeout(150)
    check('取消授权请求中按钮禁用', cancel.is_disabled())
    check('取消完成进入已取消状态',
          wait_for(page, lambda: '已取消' in page.locator('#wpsAuthState').inner_text(), 4),
          page.locator('#wpsAuthState').inner_text())
    ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        scenario_unavailable(browser)
        scenario_pending(browser)
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
