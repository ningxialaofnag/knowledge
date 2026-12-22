#!/usr/bin/env python3
"""A-17：WPS 状态轮询失败后仍应退避重试，请求有超时且 loading 能释放。

用法:
    venv/bin/python tools/smoke_a17_polling.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a17_polling.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + (f'  {detail}' if detail else ''))


def status_payload(running: bool) -> dict:
    return {
        'ok': True,
        'config': {'enabled': False, 'interval_minutes': 10, 'target_dir': 'WPSDCS'},
        'auth': {'state': 'unauthorized', 'message': '未授权', 'url': ''},
        'sync': {
            'running': running, 'current': '模拟文件' if running else '',
            'started_at': '', 'last_run_at': '', 'last_finished_at': '',
            'last_status': 'running' if running else 'ok', 'last_error': '',
            'last_reason': 'manual', 'next_run_at': '',
            'counts': {'files': 1, 'folders': 0, 'new': 0, 'updated': 0,
                       'moved': 0, 'skipped': 0, 'failed': 0, 'seconds': 1},
        },
        'target': {'label': 'WPSDCS', 'relative': 'sources/workdocs/WPSDCS'},
    }


def wait_for(page, predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(150)
        if predicate():
            return True
    return False


def open_wps(page) -> None:
    page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_selector('button[data-set="wps"]', timeout=30000)
    page.click('button[data-set="wps"]')
    page.wait_for_selector('.set-panel[data-set="wps"].on', timeout=10000)


def scenario_retry_and_backoff(browser) -> None:
    """网络拒绝 → 500 → 成功（running）→ 成功（结束），验证 2s/4s 退避与恢复轮询。"""
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    calls: list[float] = []

    def handler(route):
        calls.append(time.time())
        n = len(calls)
        if n == 1:
            route.abort('failed')
        elif n == 2:
            route.fulfill(status=500, content_type='application/json',
                          body=json.dumps({'ok': False, 'error': '模拟 500'}))
        else:
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps(status_payload(n == 3)))

    page.route('**/api/wps/status', handler)
    open_wps(page)
    ok = wait_for(page, lambda: len(calls) >= 4, 16)
    check('网络拒绝/500 后仍有自动重试并恢复轮询', ok, f'请求次数={len(calls)}')
    if ok:
        gaps = [calls[i] - calls[i - 1] for i in range(1, 4)]
        check('第一次失败后约 2 秒重试', 1.4 <= gaps[0] <= 4.5, f'gap={gaps[0]:.2f}s')
        check('连续失败按退避拉长到约 4 秒', gaps[1] >= 3.2, f'gap={gaps[1]:.2f}s')
        check('成功后按 running 状态恢复 2.5 秒轮询', 1.5 <= gaps[2] <= 4.5,
              f'gap={gaps[2]:.2f}s')
    state_txt = page.locator('#wpsState').inner_text()
    check('恢复成功后不再停留在读取失败', '读取失败' not in state_txt, f'state={state_txt!r}')
    ctx.close()


def scenario_timeout(browser) -> None:
    """让 /api/wps/status 永不返回；请求应超时、loading 释放、随后自动重试。"""
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_selector('button[data-set="wps"]', timeout=30000)
    page.evaluate("""() => {
      window.__a17calls = 0;
      const orig = window.fetch.bind(window);
      window.fetch = (url, opt) => {
        if (!String(url).includes('/api/wps/status')) return orig(url, opt);
        window.__a17calls += 1;
        return new Promise((resolve, reject) => {
          const signal = opt && opt.signal;
          if (signal) {
            if (signal.aborted) { reject(Object.assign(new Error('aborted'), {name: 'AbortError'})); return; }
            signal.addEventListener('abort', () => reject(
              Object.assign(new Error('aborted'), {name: 'AbortError'})), {once: true});
          }
        });
      };
    }""")
    page.click('button[data-set="wps"]')
    check('慢请求已发出', wait_for(page, lambda: page.evaluate('window.__a17calls') >= 1, 3))
    timed_out = wait_for(
        page,
        lambda: '请求超时' in page.locator('#wpsState').inner_text(),
        14,
    )
    check('状态请求超时后结束 loading', timed_out,
          f'state={page.locator("#wpsState").inner_text()!r}')
    retried = wait_for(page, lambda: page.evaluate('window.__a17calls') >= 2, 6)
    check('超时后仍会继续自动重试', retried,
          f'calls={page.evaluate("window.__a17calls")}')
    ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        scenario_retry_and_backoff(browser)
        scenario_timeout(browser)
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    passed = len(CHECKS) - len(failed)
    print(f'== A-17 polling: {passed}/{len(CHECKS)} passed, FAIL: {len(failed)} ==')
    if args.before:
        return 0 if failed else 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
