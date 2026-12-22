#!/usr/bin/env python3
"""A-29：WPS 轮询不能覆盖用户未保存的开关/检查间隔。

用法:
    venv/bin/python tools/smoke_a29_dirty_form.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a29_dirty_form.py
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


def status_payload(enabled: bool, interval: int) -> dict:
    return {
        'ok': True,
        'config': {'enabled': enabled, 'interval_minutes': interval,
                   'target_dir': 'WPSDCS'},
        'auth': {'state': 'waiting', 'message': '等待浏览器确认', 'url': ''},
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
        page.wait_for_timeout(150)
        if predicate():
            return True
    return predicate()


def open_wps(page) -> None:
    page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
    page.wait_for_selector('button[data-set="wps"]', timeout=30000)
    page.click('button[data-set="wps"]')
    page.wait_for_selector('.set-panel[data-set="wps"].on', timeout=10000)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        calls: list[float] = []
        saved: list[dict] = []

        def status_handler(route):
            calls.append(time.time())
            n = len(calls)
            if n <= 2:
                data = status_payload(True, 10)
            else:
                data = status_payload(True, 45)
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps(data))

        def save_handler(route):
            saved.append(route.request.post_data_json or {})
            route.fulfill(status=200, content_type='application/json',
                          body=json.dumps(status_payload(False, 30)))

        page.route('**/api/wps/status', status_handler)
        page.route('**/api/wps/settings', save_handler)
        open_wps(page)
        loaded = wait_for(
            page,
            lambda: (page.locator('#wpsInterval').input_value() == '10'
                     and page.locator('#wpsEnabled').is_checked()),
            8,
        )
        check('首次加载回填开关与检查间隔', loaded)
        if not loaded:
            browser.close()
            return 1

        before_edit_calls = len(calls)
        page.locator('#wpsEnabled').uncheck()
        page.locator('#wpsInterval').fill('30')
        page.locator('#wpsInterval').blur()
        polled = wait_for(page, lambda: len(calls) > before_edit_calls, 6)
        check('用户编辑后发生了下一次轮询', polled, f'calls={len(calls)}')
        if polled:
            page.wait_for_timeout(250)
        check('未保存的复选框未被轮询恢复',
              page.locator('#wpsEnabled').is_checked() is False,
              f'checked={page.locator("#wpsEnabled").is_checked()}')
        check('失焦后的检查间隔未被轮询覆盖',
              page.locator('#wpsInterval').input_value() == '30',
              f'value={page.locator("#wpsInterval").input_value()!r}')

        page.locator('button[onclick="saveWpsSettings()"]').click()
        save_sent = wait_for(page, lambda: len(saved) >= 1, 6)
        check('未保存值原样提交保存', save_sent, str(saved))
        if save_sent:
            posted = saved[-1]
            check('保存请求发送了用户输入 false/30',
                  posted.get('enabled') is False and posted.get('interval_minutes') == 30,
                  str(posted))
        after_save_calls = len(calls)
        refreshed = wait_for(page, lambda: len(calls) > after_save_calls, 6)
        check('保存后恢复轮询回填', refreshed, f'calls={len(calls)}')
        if refreshed:
            page.wait_for_timeout(250)
        check('保存后下一次轮询可更新表单',
              page.locator('#wpsEnabled').is_checked() is True
              and page.locator('#wpsInterval').input_value() == '45',
              f'checked={page.locator("#wpsEnabled").is_checked()} '
              f'value={page.locator("#wpsInterval").input_value()!r}')

        ctx.close()
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
