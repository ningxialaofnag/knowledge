#!/usr/bin/env python3
"""T2-6 真实生产页：写后换技能需确认、刷新恢复、取消恢复；不确认、不写成稿。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
API = 'http://127.0.0.1:8765'
OUT = Path(__file__).resolve().parent / 'real'
SID = '5f4053e5-4ca8-49f3-8ff7-2a11931d3997'
PROFILES = [(390, 844, '手机 390'), (1440, 900, '桌面 1440')]


def _info(page):
    return page.evaluate(
        """() => {
        const box = document.querySelector('#switchBox');
        const bar = document.querySelector('#prepBar');
        const visible = !!(box && box.classList.contains('on'));
        const off = [];
        if (visible) {
          for (const el of box.querySelectorAll('*')) {
            const b = el.getBoundingClientRect();
            if (!b.width && !b.height) continue;
            if (b.right > innerWidth + 2 || b.left < -2) {
              off.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40),
                        left: Math.round(b.left), right: Math.round(b.right)});
              if (off.length >= 5) break;
            }
          }
        }
        return {
          boxVisible: visible,
          boxText: visible ? box.innerText.slice(0, 1800) : '',
          buttons: visible ? [...box.querySelectorAll('[data-switch]')].map(el => el.dataset.switch) : [],
          barOn: !!(bar && bar.classList.contains('on')),
          barText: bar ? bar.innerText.trim().slice(0, 400) : '',
          prepStatus: typeof PREP !== 'undefined' && PREP ? PREP.status : '',
          prepSwitch: typeof PREP !== 'undefined' && PREP && PREP.switch ? PREP.switch.status : '',
          prepVersion: typeof PREP !== 'undefined' && PREP ? PREP.version_no : 0,
          skillBarText: (document.querySelector('#skillBar') || {}).innerText || '',
          overflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          viewport: {w: innerWidth, h: innerHeight},
        };
        }"""
    )


def _history() -> dict:
    response = requests.get(f'{API}/api/chat/history', params={'session_id': SID}, timeout=30)
    response.raise_for_status()
    return response.json()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'session_id': SID, 'profiles': {}, 'pass': True}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for width, height, label in PROFILES:
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            errors: list[str] = []
            requests_seen: list[dict] = []
            page.on('console', lambda m: errors.append(m.text[:200]) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:200]))
            page.on(
                'request',
                lambda req: requests_seen.append({'url': req.url, 'method': req.method})
                if '/api/chat/' in req.url else None,
            )

            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function("Array.isArray(SKILL_OPTIONS)", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_function(
                "typeof PREP !== 'undefined' && PREP && PREP.body_written === true",
                timeout=30000,
            )
            page.wait_for_timeout(400)
            initial = _info(page)

            # 真实页面：从自动改手动，选公文写作 + 安全环保专家 + 写作，应用即触发后端确认。
            page.click('#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_function(
                "document.querySelectorAll('#skList [data-mode]').length >= 2",
                timeout=10000,
            )
            page.wait_for_timeout(200)
            page.click('#skList [data-mode="manual"]')
            page.wait_for_function(
                "document.querySelectorAll('#skList [data-pick]').length >= 20",
                timeout=10000,
            )
            page.wait_for_selector('#skList [data-pick="gongwen"]', timeout=10000)
            page.wait_for_timeout(150)
            for option_id in ('gongwen', 'ehs-expert', 'writing-task'):
                page.click(f'#skList [data-pick="{option_id}"]')
                page.wait_for_timeout(100)
            page.click('#skApply')
            page.wait_for_selector('#switchBox.on', timeout=30000)
            page.wait_for_timeout(300)
            prompt = _info(page)

            before_cancel = _history()
            prep = before_cancel.get('prep') or {}
            pending_ok = bool(
                prep.get('status') == 'completed'
                and prep.get('body_written') is True
                and (prep.get('switch') or {}).get('status') == 'pending'
                and [s.get('id') for s in (prep.get('route_plan') or {}).get('skills') or []] == []
            )
            prompt_screen = OUT / f'{width}x{height}-switch-prompt.png'
            page.screenshot(path=str(prompt_screen), full_page=False)

            # 刷新：待确认切换仍在。
            page.reload(wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function("Array.isArray(SKILL_OPTIONS)", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_selector('#switchBox.on', timeout=30000)
            page.wait_for_timeout(300)
            refreshed = _info(page)
            refresh_ok = bool(
                refreshed['boxVisible'] and refreshed['buttons'] == ['rewrite', 'keep', 'cancel']
            )

            # 取消：不触发写作，原会话回到完成态，没有 route_plan/skills 被换掉。
            page.click('#switchBox [data-switch="cancel"]')
            page.wait_for_function(
                "!document.querySelector('#switchBox').classList.contains('on')",
                timeout=10000,
            )
            page.wait_for_timeout(300)
            cancelled = _info(page)
            after_cancel = _history()
            prep_after = after_cancel.get('prep') or {}
            cancel_ok = bool(
                prep_after.get('status') == 'completed'
                and prep_after.get('body_written') is True
                and prep_after.get('switch') is None
                and cancelled['prepSwitch'] == ''
            )
            stream_calls = [item for item in requests_seen if '/api/chat/stream' in item['url']]

            page_pass = bool(
                initial['barOn']
                and '第 1 版已生成' in initial['barText']
                and prompt['boxVisible']
                and prompt['buttons'] == ['rewrite', 'keep', 'cancel']
                and '按新包重写' in prompt['boxText']
                and '保留已写继续' in prompt['boxText']
                and '公文写作' in prompt['boxText']
                and '安全环保专家' in prompt['boxText']
                and prompt['overflow'] <= 1 and prompt['bodyOverflow'] <= 1
                and not prompt['off']
                and pending_ok
                and refresh_ok
                and cancel_ok
                and not stream_calls
                and not errors
            )
            result['profiles'][f'{width}x{height}'] = {
                'label': label,
                'pass': page_pass,
                'initial': initial,
                'prompt': prompt,
                'refreshed': refreshed,
                'cancelled': cancelled,
                'pending_ok': pending_ok,
                'refresh_ok': refresh_ok,
                'cancel_ok': cancel_ok,
                'stream_calls': stream_calls,
                'errors': errors[:5],
                'before_cancel_status': prep.get('status'),
                'after_cancel': {
                    'status': prep_after.get('status'),
                    'body_written': prep_after.get('body_written'),
                    'switch': prep_after.get('switch'),
                },
                'screenshot': str(prompt_screen.relative_to(Path(__file__).resolve().parent)),
            }
            result['pass'] = result['pass'] and page_pass
            context.close()
        browser.close()
    (Path(__file__).resolve().parent / 'real-ui.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    lines = [
        f"{key}: {'PASS' if value['pass'] else 'FAIL'}"
        for key, value in result['profiles'].items()
    ]
    lines.append('PASS' if result['pass'] else 'FAIL')
    print('\n'.join(lines))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
