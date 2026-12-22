#!/usr/bin/env python3
"""A-32：新旧外壳的“知识页”入口改用 data-*，引号/反斜杠 ID 不再注入。

用法:
    venv/bin/python tools/smoke_a32_template_ids.py
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
NEW_BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
OLD_BASE = (os.environ.get('KB_OLD_WEB_BASE') or 'http://127.0.0.1:8770').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool, str]] = []
BAD = "x\\y');window.__a32Injected=1;//"
TEMPLATE_REV = os.environ.get('KB_A32_TEMPLATE_REV', '').strip()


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


def template_text(rel: str) -> str:
    if TEMPLATE_REV:
        return subprocess.check_output(
            ['git', '-C', str(ROOT), 'show', f'{TEMPLATE_REV}:{rel}'],
            text=True,
        )
    return (ROOT / rel).read_text(encoding='utf-8')


def row() -> dict:
    return {
        'path': 'bad.md', 'name': 'bad.md', 'type': 'Markdown', 'ext': 'md',
        'size_text': '1 B', 'status': 'ok', 'progress': 0, 'status_note': '',
        'updated': '', 'kpage': {'id': BAD, 'title': 'K'},
    }


def open_modal_and_click(page) -> None:
    page.evaluate('window.__a32Injected = undefined')
    page.evaluate("""() => {
      const a = document.querySelector('#modalBody a');
      if (!a) throw new Error('knowledge page link not found');
      a.click();
    }""")
    page.wait_for_timeout(100)
    check('知识页入口不执行注入', page.evaluate('window.__a32Injected') is None)
    calls = page.evaluate('window.__a32Calls || []')
    check('知识页回调收到完整 ID', BAD in calls, str(calls))


def scenario_new_shell(browser) -> None:
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    payload = {
        'files': [row()], 'total': 1, 'all_total': 1, 'counts': {},
        'has_more': False,
    }
    page.route(
        '**/api/fs/all*',
        lambda route, _request: route.fulfill(
            status=200, content_type='application/json', body=json.dumps(payload)
        ),
    )
    page.goto(NEW_BASE + '/robots.txt', wait_until='domcontentloaded', timeout=60000)
    html = template_text('kb-next/src/langbot/templates_user/main.html')
    page.set_content(html, wait_until='domcontentloaded')
    ready = wait_for(
        page,
        lambda: page.evaluate(
            "typeof window.fileLoad === 'function' && typeof window.openDocDetail === 'function'"
        ),
        10,
    )
    check('新外壳文档脚本已加载', ready)
    if ready:
        page.evaluate("""() => {
          window.__a32Injected = undefined;
          window.__a32Calls = [];
          window.openWikiById = (id) => window.__a32Calls.push(id);
        }""")
        page.evaluate('window.fileLoad(true)')
        page.wait_for_timeout(300)
        page.evaluate("window.openDocDetail('bad.md')")
        page.wait_for_timeout(200)
        check('新外壳文档详情已打开', page.locator('#modalBody').count() > 0)
        if page.locator('#modalBody a').count():
            open_modal_and_click(page)
        else:
            check('新外壳知识页入口已生成', False)
    ctx.close()


def scenario_old_shell(browser) -> None:
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    page = ctx.new_page()
    list_payload = {
        'path': '', 'dirs': [], 'trail': [], 'files': [row()],
        'total_files': 1, 'dir_files': 1, 'total_size': 1, 'has_more': False,
    }
    work_payload = {
        'doc': {
            'id': 'bad', 'title': 'bad', 'kind': 'material', 'chars': 1,
            'chunks': 1, 'created': '', 'work_id': '', 'task': '', 'kpage': BAD,
        },
        'page': {'summary': '', 'points': [], 'related': {'materials': [], 'outputs': []}},
    }
    page.route(
        '**/api/fs/list*',
        lambda route, _request: route.fulfill(
            status=200, content_type='application/json', body=json.dumps(list_payload)
        ),
    )
    page.route(
        '**/api/worklib/doc*',
        lambda route, _request: route.fulfill(
            status=200, content_type='application/json', body=json.dumps(work_payload)
        ),
    )
    page.goto(OLD_BASE + '/robots.txt', wait_until='domcontentloaded', timeout=60000)
    html = template_text('templates/main.html')
    page.set_content(html, wait_until='domcontentloaded')
    ready = wait_for(
        page,
        lambda: page.evaluate(
            "typeof window.fsLoad === 'function' && typeof window.openDocDetail === 'function'"
            " && typeof window.showWorkDoc === 'function'"
        ),
        10,
    )
    check('旧外壳脚本已加载', ready)
    if not ready:
        ctx.close()
        return
    page.evaluate("""() => {
      window.__a32Injected = undefined;
      window.__a32Calls = [];
      window.openWikiById = (id) => window.__a32Calls.push(id);
    }""")
    page.evaluate('window.fsLoad(true)')
    page.wait_for_timeout(300)
    page.evaluate("window.openDocDetail('bad.md')")
    page.wait_for_timeout(200)
    check('旧外壳文档详情已打开', page.locator('#modalBody').count() > 0)
    if page.locator('#modalBody a').count():
        open_modal_and_click(page)
    else:
        check('旧外壳知识页入口已生成', False)

    page.evaluate('window.fsLoad(true)')
    page.wait_for_timeout(200)
    page.evaluate("window.showWorkDoc('bad')")
    page.wait_for_timeout(300)
    check('旧外壳素材详情已打开', page.locator('#wikiMain').count() > 0)
    if page.locator('#wikiMain button').count():
        page.evaluate('window.__a32Injected = undefined')
        page.evaluate("""() => {
          const b = [...document.querySelectorAll('#wikiMain button')]
            .find(x => (x.textContent || '').includes('看知识页'));
          if (!b) throw new Error('knowledge page button not found');
          b.click();
        }""")
        page.wait_for_timeout(100)
        check('旧外壳素材页知识页按钮不执行注入',
              page.evaluate('window.__a32Injected') is None)
        calls = page.evaluate('window.__a32Calls || []')
        check('旧外壳素材页知识页回调收到完整 ID', BAD in calls, str(calls))
    else:
        check('旧外壳素材页知识页按钮已生成', False)
    ctx.close()


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        scenario_new_shell(browser)
        scenario_old_shell(browser)
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
