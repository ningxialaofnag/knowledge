#!/usr/bin/env python3
"""A-33：写作页 SSE progress 文本含 < / & 时不显示 HTML 实体。

用法:
    venv/bin/python tools/smoke_a33_progress_text.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a33_progress_text.py
"""
from __future__ import annotations

import argparse
import os
import time

from playwright.sync_api import sync_playwright

BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + (f'  {detail}' if detail else ''))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        page.goto(BASE + '/writing', wait_until='domcontentloaded', timeout=60000)
        ready = False
        deadline = time.time() + 12
        while time.time() < deadline:
            page.wait_for_timeout(150)
            if page.evaluate('typeof handleEvent') == 'function':
                ready = True
                break
        check('写作页脚本已加载', ready)
        if ready:
            page.evaluate("handleEvent({type:'progress', text:'<x> & y'})")
            page.wait_for_timeout(200)
            live = page.locator('.tool-row.prog.live')
            check('progress 行已渲染', live.count() == 1)
            if live.count():
                text = live.text_content() or ''
                html = live.inner_html()
                check('进度文本原样显示 < 和 &',
                      text == '⋯ <x> & y', f'text={text!r}')
                check('文本没有显示成 HTML 实体',
                      '&lt;' not in text and '&amp;' not in text,
                      f'text={text!r}')
                check('没有把文本解析成 DOM 元素',
                      live.locator('x').count() == 0 and '<x>' not in html,
                      html)
        ctx.close()
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
