#!/usr/bin/env python3
"""T2-4 真实生产确认卡：390/1440 读取 T2-4 测试会话，刷新恢复并截图（不确认）。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
OUT = Path(__file__).resolve().parent / 'real' / 'ui'
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
SESSION = json.loads(
    (Path(__file__).resolve().parent / 'real' / 'real-continue.json').read_text(encoding='utf-8')
)['session_id']
PROFILES = [(390, 844, '手机 390'), (1440, 900, '桌面 1440')]


def _info(page):
    return page.evaluate(
        """() => {
        const bar = document.querySelector('#prepBar');
        const route = document.querySelector('#prepRoute');
        const r = bar ? bar.getBoundingClientRect() : null;
        const rr = route ? route.getBoundingClientRect() : null;
        return {
          barOn: !!(bar && bar.classList.contains('on')),
          routeOn: !!(route && route.classList.contains('on') && !route.hidden),
          names: [...document.querySelectorAll('#prepRoute .pr-name')].map(el => el.textContent.trim()),
          skills: [...document.querySelectorAll('#prepRoute .pr-skill')].map(el => el.innerText),
          notes: [...document.querySelectorAll('#prepRoute .pr-note')].map(el => el.textContent.trim()),
          adjustVisible: !!document.querySelector('#prepAdjust') && !document.querySelector('#prepAdjust').hidden,
          overflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          barRect: r ? {top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), right: Math.round(r.right)} : null,
          routeRect: rr ? {top: Math.round(rr.top), bottom: Math.round(rr.bottom), left: Math.round(rr.left), right: Math.round(rr.right)} : null,
        };
        }"""
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result = {'session_id': SESSION, 'profiles': {}, 'pass': True}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for width, height, label in PROFILES:
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            errors: list[str] = []
            page.on('console', lambda m: errors.append(m.text[:200]) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:200]))
            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.evaluate(f"openSession('{SESSION}')")
            page.wait_for_selector('#prepRoute.on', timeout=30000)
            page.wait_for_timeout(600)
            info = _info(page)
            shot = OUT / f'{width}x{height}-real-route.png'
            page.screenshot(path=str(shot), full_page=False)
            # 刷新后只靠 history 恢复，确认 route_plan 不丢。
            page.reload(wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.evaluate(f"openSession('{SESSION}')")
            page.wait_for_selector('#prepRoute.on', timeout=30000)
            page.wait_for_timeout(600)
            refreshed = _info(page)
            ok = (
                info['barOn'] and info['routeOn']
                and info['names'] == ['公文写作', '安全环保专家', '写作']
                and any('安全环保' in text for text in info['skills'])
                and any('100%' in text for text in info['skills'])
                and any('95%' in text for text in info['skills'])
                and not info['notes']
                and info['adjustVisible']
                and info['overflow'] <= 1 and info['bodyOverflow'] <= 1
                and info['barRect'] and info['barRect']['left'] >= -2 and info['barRect']['right'] <= width + 2
                and info['routeRect'] and info['routeRect']['top'] >= 0 and info['routeRect']['bottom'] <= height + 2
                and refreshed['names'] == info['names'] and refreshed['routeOn']
                and not errors
            )
            result['profiles'][f'{width}x{height}'] = {
                'label': label,
                'pass': ok,
                'info': info,
                'refreshed': refreshed,
                'errors': errors[:5],
                'screenshot': str(shot.relative_to(ROOT)),
            }
            result['pass'] = result['pass'] and ok
            context.close()
        browser.close()
    (Path(__file__).resolve().parent / 'real' / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    for key, value in result['profiles'].items():
        print(f"{key}: {'PASS' if value['pass'] else 'FAIL'}")
    print('PASS' if result['pass'] else 'FAIL')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
