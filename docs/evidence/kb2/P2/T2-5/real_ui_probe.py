#!/usr/bin/env python3
"""T2-5 真实生产页：手选结果刷新后回显、确认卡与面板一致；不发送、不修改数据。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
OUT = Path(__file__).resolve().parent / 'real'
SID = 'f1bb43e9-42c8-445b-b495-5b17f5048c24'
PROFILES = [(390, 844, '手机 390'), (1440, 900, '桌面 1440')]


def _info(page):
    return page.evaluate(
        """() => {
        const bar = document.querySelector('#skillBar');
        const panel = document.querySelector('#skillPanel');
        const list = document.querySelector('#skList');
        const route = document.querySelector('#prepRoute');
        const panelVisible = !!(panel && panel.classList.contains('show'));
        const off = [];
        if (panelVisible) {
          for (const el of panel.querySelectorAll('*')) {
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
          barText: bar ? bar.innerText.trim() : '',
          barVisible: !!(bar && getComputedStyle(bar).display !== 'none' && bar.offsetParent),
          mode: typeof skillMode === 'undefined' ? '' : skillMode,
          selected: typeof selectedSkills === 'undefined' ? [] : selectedSkills.slice(),
          payload: typeof skillChoicePayload === 'function' ? skillChoicePayload() : null,
          optionsCount: typeof SKILL_OPTIONS !== 'undefined' && Array.isArray(SKILL_OPTIONS) ? SKILL_OPTIONS.length : -1,
          panelVisible,
          panelText: panel && panelVisible ? panel.innerText.slice(0, 1800) : '',
          chosen: list ? [...list.querySelectorAll('[data-pick].on')].map(el => el.dataset.pick) : [],
          routeText: route ? route.innerText.slice(0, 1500) : '',
          routeVisible: !!(route && route.classList.contains('on') && !route.hidden),
          overflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          viewport: {w: innerWidth, h: innerHeight},
        };
        }"""
    )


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
            page.on('console', lambda m: errors.append(m.text[:200]) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:200]))
            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function("Array.isArray(SKILL_OPTIONS)", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_function("skillMode === 'manual' && selectedSkills.length === 2", timeout=30000)
            page.wait_for_selector('#prepRoute.on', timeout=30000)
            page.wait_for_timeout(400)
            base = _info(page)
            bar_ok = (
                base['barVisible']
                and '论文与研究报告' in base['barText']
                and '写作' in base['barText']
                and base['selected'] == ['lunwen', 'writing-task']
                and base['payload'] == {'skills': ['lunwen', 'writing-task'], 'skill': 'lunwen'}
                and base['routeVisible']
                and '论文与研究报告' in base['routeText']
                and '写作' in base['routeText']
                and base['overflow'] <= 1 and base['bodyOverflow'] <= 1
            )
            bar_screen = OUT / f'{width}x{height}-restored.png'
            page.screenshot(path=str(bar_screen), full_page=False)

            page.click('#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_function("document.querySelectorAll('#skList [data-pick]').length >= 20", timeout=10000)
            page.wait_for_timeout(250)
            opened = _info(page)
            panel_ok = (
                opened['panelVisible']
                and opened['optionsCount'] >= 20
                and 'lunwen' in opened['chosen']
                and 'writing-task' in opened['chosen']
                and 'gongwen' not in opened['chosen']
                and '手动多选' in opened['panelText']
                and '自动（推荐）' in opened['panelText']
                and '论文与研究报告' in opened['panelText']
                and opened['overflow'] <= 1 and opened['bodyOverflow'] <= 1
                and not opened['off']
            )
            panel_screen = OUT / f'{width}x{height}-panel.png'
            page.screenshot(path=str(panel_screen), full_page=False)
            ok = bar_ok and panel_ok and not errors
            result['profiles'][f'{width}x{height}'] = {
                'label': label,
                'pass': ok,
                'bar_ok': bar_ok,
                'panel_ok': panel_ok,
                'base': base,
                'opened': opened,
                'errors': errors[:5],
                'screenshots': [
                    str(bar_screen.relative_to(ROOT)),
                    str(panel_screen.relative_to(ROOT)),
                ],
            }
            result['pass'] = result['pass'] and ok
            context.close()
        browser.close()
    (Path(__file__).resolve().parent / 'real-ui.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    lines = [f"{key}: {'PASS' if value['pass'] else 'FAIL'}" for key, value in result['profiles'].items()]
    lines.append('PASS' if result['pass'] else 'FAIL')
    print('\n'.join(lines))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
