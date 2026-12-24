#!/usr/bin/env python3
"""T1-9 候选搜索页面实测（只读联网检索，不安装）。"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
URL = 'http://127.0.0.1:8765/?page=settings'
OUT = Path(__file__).resolve().parent / 'ui'


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.on(
            'console',
            lambda message: errors.append(message.text[:200])
            if message.type == 'error'
            else None,
        )
        page.on('pageerror', lambda error: errors.append('PAGEERROR ' + str(error)[:200]))
        page.goto(URL, wait_until='domcontentloaded', timeout=90000)
        page.wait_for_timeout(2800)
        page.evaluate("setSettingsTab('agent_ext')")
        page.wait_for_selector('#agentSkills .agent-line', timeout=30000)
        page.locator('#agentSkillQuery').fill('公文写作')
        page.locator('#agentSkillQuery').scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.get_by_role('button', name='搜索候选').click()
        page.wait_for_timeout(8000)
        info = page.evaluate(
            """() => {
            const box = document.querySelector('#agentSkillCandidates');
            return {
              rows: box ? box.querySelectorAll('.agent-line').length : 0,
              state: (document.querySelector('#agentSkillState') || {}).textContent || '',
              openLinks: box ? box.querySelectorAll('a').length : 0,
              installButtons: box ? box.querySelectorAll('button').length : 0,
              text: box ? box.innerText.slice(0, 500) : ''
            };
            }"""
        )
        screenshot = OUT / '1440x900-agent-ext-search.png'
        page.screenshot(path=str(screenshot), full_page=False)
        browser.close()
    result = {
        'pass': (
            info['rows'] > 0
            and '不会自动安装' in info['state']
            and info['installButtons'] + info['openLinks'] > 0
            and not errors
        ),
        'info': info,
        'errors': errors[:5],
        'screenshot': str(screenshot.relative_to(ROOT)),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
