#!/usr/bin/env python3
"""T5-4：把新装外部包的 route_plan 渲染到真实确认卡，检查列表/卡片可见与多档版式。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:18765').rstrip('/')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'shots'
PLAN = json.loads((HERE / 'route-plan.json').read_text(encoding='utf-8'))
OPTIONS = json.loads((HERE / 'route-options.json').read_text(encoding='utf-8'))['options']
PROFILES = [(390, 844, 'phone'), (1440, 900, 'desktop')]
SID = 'sid-t5-4-new-package'


def _history() -> dict:
    text = '写一篇星际探险故事，主角在火星轨道站发现异常。'
    return {
        'ok': True,
        'session': {
            'id': SID,
            'uuid': SID,
            'title': 'T5-4 新包接入确认卡',
            'workspace_uuid': 'ws-1',
            'meta': {},
        },
        'messages': [
            {'role': 'user', 'content': text},
            {'role': 'assistant', 'content': '【方案已备好，确认后开始写正文】\n' + text},
        ],
        'prep': {
            'prep_id': 'prep-t5-4-new-package',
            'status': 'awaiting_confirm',
            'round': 1,
            'min_rounds': 1,
            'max_rounds': 3,
            'plan_ready': True,
            'route_plan': PLAN,
            'skills': [row['id'] for row in PLAN['skills']],
            'route_version': PLAN.get('route_version') or 'route-v2',
            'need_brief': {
                'genre': {'id': 'ext-route-demo', 'name': '星际探险写作', 'confidence': 0.9},
                'domains': [],
                'task': {'id': 'write', 'name': '写作'},
                'format': 'docx',
            },
            'brief': {'task': text, 'doc_type': '星际探险写作'},
        },
        'pipeline': None,
        'outputs': [],
    }


def _info(page) -> dict:
    return page.evaluate(
        """() => {
        const bar = document.querySelector('#prepBar');
        const route = document.querySelector('#prepRoute');
        const names = [...document.querySelectorAll('#prepRoute .pr-name')].map(el => el.textContent.trim());
        const notes = [...document.querySelectorAll('#prepRoute .pr-note')].map(el => el.textContent.trim());
        const skills = [...document.querySelectorAll('#prepRoute .pr-skill')].map(el => el.innerText);
        const off = [];
        if (route) for (const el of route.querySelectorAll('*')) {
          const b = el.getBoundingClientRect();
          if (!b.width && !b.height) continue;
          if (b.right > innerWidth + 2 || b.left < -2) {
            off.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40),
                      text: (el.textContent || '').trim().slice(0, 30), left: Math.round(b.left), right: Math.round(b.right)});
            if (off.length >= 5) break;
          }
        }
        return {
          barOn: !!(bar && bar.classList.contains('on')),
          routeOn: !!(route && route.classList.contains('on') && !route.hidden),
          names, notes, skills,
          routeText: route ? route.innerText.slice(0, 1600) : '',
          horizontalOverflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
        };
        }"""
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'profiles': {}, 'pass': True}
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
            page.route(
                '**/api/chat/history*',
                lambda route: route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps(_history(), ensure_ascii=False),
                ),
            )
            page.route(
                '**/api/chat/models*',
                lambda route: route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps({'ok': True, 'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}),
                ),
            )
            page.route(
                '**/api/agent/materials*',
                lambda route: route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps({'ok': True, 'items': []}),
                ),
            )
            page.route(
                '**/api/chat/prep/route/options*',
                lambda route: route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps({'ok': True, 'options': OPTIONS}, ensure_ascii=False),
                ),
            )
            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_selector('#prepRoute.on', timeout=30000)
            page.wait_for_timeout(350)
            page.evaluate("document.querySelector('#prepRoute').scrollIntoView({block:'center'})")
            page.wait_for_timeout(200)
            info = _info(page)
            checks = {
                'bar_visible': bool(info['barOn']),
                'route_visible': bool(info['routeOn']),
                'new_package_visible': '星际探险写作' in info['names'],
                'new_package_reason_visible': any('文体 id 命中' in line for line in info['skills']),
                'task_package_visible': '写作' in info['names'],
                'list_has_new_package': 'ext-route-demo' in [row['id'] for row in OPTIONS],
                'no_horizontal_overflow': (
                    info['horizontalOverflow'] <= 1 and info['bodyOverflow'] <= 1 and not info['off']
                ),
            }
            name = f'{width}x{height}-new-package-confirm.png'
            page.screenshot(path=str(OUT / name), full_page=False)
            record = {
                'profile': label,
                'screenshot': str((OUT / name).relative_to(ROOT)),
                'checks': checks,
                'info': info,
                'console_errors': errors[:5],
            }
            record['pass'] = all(checks.values()) and not errors
            result['profiles'][f'{width}x{height}'] = record
            result['pass'] = result['pass'] and record['pass']
            context.close()
        browser.close()
    (HERE / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    for key, value in result['profiles'].items():
        print(f"{key}: {'PASS' if value['pass'] else 'FAIL'}")
        if not value['pass']:
            print('  checks', value['checks'])
            print('  errors', value['console_errors'])
    print('PASS' if result['pass'] else 'FAIL')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
