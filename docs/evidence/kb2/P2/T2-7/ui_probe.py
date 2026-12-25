#!/usr/bin/env python3
"""T2-7：把 4 个关键路由样例的 route_plan 渲染到真实确认卡并截图。

只拦截历史/模型/素材接口，页面读取生产静态资源；不写生产数据。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
HERE = Path(__file__).resolve().parent
OUT = HERE / 'ui'
SAMPLES = json.loads((HERE / 'samples.json').read_text(encoding='utf-8'))
PROFILES = [(390, 844, 'phone'), (1440, 900, 'desktop')]
KEYS = [
    'safety_environment_notice',
    'low_confidence_tie',
    'no_candidate',
    'model_timeout',
]


def _plan(key: str) -> dict:
    sample = SAMPLES['samples'][key]
    raw = sample['result']
    plan = {
        'route_version': raw.get('route_version') or 'route-v2',
        'skills': [dict(item) for item in raw.get('skill_details') or []],
        'missing': raw.get('missing') or [],
        'unbound': raw.get('unbound') or [],
        'conflicts': raw.get('conflicts') or [],
        'needs_clarification': raw.get('needs_clarification') is True,
        'fallback': raw.get('fallback') or {'used': False, 'reason': ''},
        'tools_needed': raw.get('tools_needed') or [],
        'source': raw.get('source') or '',
        'path': raw.get('path') or '',
        'confidence': raw.get('confidence') or 0.0,
        'catalog_snapshot': raw.get('catalog_snapshot') or '',
        'catalog_size': raw.get('catalog_size') or 0,
        'model': raw.get('model') or {},
        'fallback_reason': raw.get('fallback_reason') or '',
        'route_ms': raw.get('route_ms') or 0,
    }
    return plan


def _history(key: str) -> dict:
    sample = SAMPLES['samples'][key]
    plan = _plan(key)
    text = sample['input']['text']
    return {
        'ok': True,
        'session': {
            'id': f'sid-t2-7-{key}',
            'uuid': f'sid-t2-7-{key}',
            'title': f"T2-7 路由回归：{sample['category']}",
            'workspace_uuid': 'ws-1',
            'meta': {},
        },
        'messages': [
            {'role': 'user', 'content': text},
            {
                'role': 'assistant',
                'content': '【方案已备好，确认后开始写正文】\n写什么：' + text,
            },
        ],
        'prep': {
            'prep_id': f'prep-t2-7-{key}',
            'status': 'awaiting_confirm',
            'round': 1,
            'min_rounds': 1,
            'max_rounds': 3,
            'plan_ready': True,
            'route_plan': plan,
            'skills': [item['id'] for item in plan['skills']],
            'route_version': 'route-v2',
            'need_brief': sample['input']['need_brief'],
            'brief': {'task': text},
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
        const routeRect = route ? route.getBoundingClientRect() : null;
        return {
          barOn: !!(bar && bar.classList.contains('on')),
          routeOn: !!(route && route.classList.contains('on') && !route.hidden),
          names, notes, skills,
          routeText: route ? route.innerText.slice(0, 1600) : '',
          horizontalOverflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          routeRect: routeRect ? {top: Math.round(routeRect.top), bottom: Math.round(routeRect.bottom),
                                  left: Math.round(routeRect.left), right: Math.round(routeRect.right)} : null,
          viewport: {w: innerWidth, h: innerHeight},
        };
        }"""
    )


def _expect(key: str, info: dict) -> dict:
    if key == 'safety_environment_notice':
        checks = {
            'names': info['names'] == ['公文写作', '安全环保专家', '写作'],
            'three_packages': len(info['skillLines']) == 3,
            'confidence_95': any('95%' in line for line in info['skillLines']),
            'reasons': any('文体 id 命中' in line for line in info['skillLines']),
        }
    elif key == 'low_confidence_tie':
        checks = {
            'names': info['names'] == ['公文写作', '写作'],
            'low_confidence_visible': any('42%' in line for line in info['skillLines']),
            'low_reason_visible': any('通知需求略强' in line for line in info['skillLines']),
        }
    elif key == 'no_candidate':
        checks = {
            'no_package': info['names'] == [],
            'missing_writing': any('缺少文体' in note for note in info['notes']),
            'missing_task': any('缺少任务' in note for note in info['notes']),
            'fallback_default': any('兜底：' in note and '默认写作档案' in note for note in info['notes']),
        }
    else:
        checks = {
            'names': info['names'] == ['公文写作', '写作'],
            'timeout_low_confidence': any('38%' in line for line in info['skillLines']),
            'task_95': any('95%' in line for line in info['skillLines']),
        }
    checks['bar_visible'] = bool(info['barOn'])
    checks['route_visible'] = bool(info['routeOn'])
    checks['no_horizontal_overflow'] = (
        info['horizontalOverflow'] <= 1 and info['bodyOverflow'] <= 1 and not info['off']
    )
    return checks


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
            current = {'key': KEYS[0]}

            def _history_route(route):
                url = urlparse(route.request.url)
                params = parse_qs(url.query)
                sid = (params.get('session_id') or [''])[0]
                key = next((item for item in KEYS if sid == f'sid-t2-7-{item}'), current['key'])
                route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps(_history(key), ensure_ascii=False),
                )

            page.route('**/api/chat/history*', _history_route)
            page.route('**/api/chat/models*', lambda route: route.fulfill(
                status=200,
                content_type='application/json',
                body=json.dumps({'ok': True, 'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}),
            ))
            page.route('**/api/agent/materials*', lambda route: route.fulfill(
                status=200,
                content_type='application/json',
                body=json.dumps({'ok': True, 'items': []}),
            ))
            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)

            for key in KEYS:
                current['key'] = key
                page.evaluate(f"openSession('sid-t2-7-{key}')")
                page.wait_for_selector('#prepRoute.on', timeout=30000)
                page.wait_for_timeout(350)
                page.evaluate("document.querySelector('#prepRoute').scrollIntoView({block:'center'})")
                page.wait_for_timeout(200)
                info = _info(page)
                info['skillLines'] = info.pop('skills')
                checks = _expect(key, info)
                file_name = f'{width}x{height}-{key}.png'
                page.screenshot(path=str(OUT / file_name), full_page=False)
                record = {
                    'category': SAMPLES['samples'][key]['category'],
                    'screenshot': str((OUT / file_name).relative_to(ROOT)),
                    'checks': checks,
                    'info': info,
                    'console_errors': errors[:5],
                }
                record['pass'] = all(checks.values()) and not errors
                result['profiles'][f'{width}x{height}-{key}'] = record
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
