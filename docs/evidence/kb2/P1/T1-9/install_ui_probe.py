#!/usr/bin/env python3
"""T1-9 页面安装/确认流程（Playwright 拦截 API，不写生产数据）。"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
URL = 'http://127.0.0.1:8765/?page=settings'
OUT = Path(__file__).resolve().parent / 'ui'
TRANSFORM_ID = 'a' * 24


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    calls: list[dict] = []
    dialogs: list[str] = []
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
        page.on(
            'console',
            lambda message: errors.append(message.text[:200])
            if message.type == 'error'
            else None,
        )
        page.on('pageerror', lambda error: errors.append('PAGEERROR ' + str(error)[:200]))

        def handle(route):
            path = urlparse(route.request.url).path
            body = route.request.post_data_json or {}
            calls.append({'path': path, 'body': body})
            if path.endswith('/skills/install-url'):
                if body.get('confirm_local_use'):
                    route.fulfill(
                        status=200,
                        content_type='application/json',
                        body=json.dumps(
                            {
                                'ok': True,
                                'installed': True,
                                'decision': 'installed',
                                'skill': {
                                    'name': 'license-mock',
                                    'display_name': '许可确认模拟技能',
                                },
                                'naming': {
                                    'suggested_name': '许可确认模拟技能',
                                    'name_confirmed': False,
                                },
                            },
                            ensure_ascii=False,
                        ),
                    )
                    return
                if 'transform' in str(body.get('url') or ''):
                    route.fulfill(
                        status=400,
                        content_type='application/json',
                        body=json.dumps(
                            {
                                'ok': False,
                                'code': 'invalid_package',
                                'error': 'SKILL.md 缺少必需的 description',
                            },
                            ensure_ascii=False,
                        ),
                    )
                    return
                route.fulfill(
                    status=400,
                    content_type='application/json',
                    body=json.dumps(
                        {
                            'ok': False,
                            'code': 'license_missing',
                            'error': '技能缺少许可证声明；外部技能需用户确认本地自用后才能安装',
                        },
                        ensure_ascii=False,
                    ),
                )
                return
            if path.endswith('/skills/transform'):
                route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps(
                        {
                            'ok': True,
                            'installed': False,
                            'decision': 'needs_transform',
                            'requires_confirmation': True,
                            'transform_id': TRANSFORM_ID,
                            'name': 'transform-mock',
                            'changes': [
                                {
                                    'field': 'description',
                                    'action': 'added',
                                    'after': '由智能体补写：用于验证改造流程。',
                                }
                            ],
                            'license_missing': False,
                        },
                        ensure_ascii=False,
                    ),
                )
                return
            if path.endswith(f'/transforms/{TRANSFORM_ID}/install'):
                route.fulfill(
                    status=200,
                    content_type='application/json',
                    body=json.dumps(
                        {
                            'ok': True,
                            'installed': True,
                            'decision': 'installed',
                            'skill': {'name': 'transform-mock', 'display_name': '改造模拟技能'},
                            'naming': {
                                'suggested_name': '改造模拟技能',
                                'name_confirmed': False,
                            },
                            'transform': {'transform_id': TRANSFORM_ID, 'changes': []},
                        },
                        ensure_ascii=False,
                    ),
                )
                return
            route.continue_()

        page.route('**/api/product/settings/extensions/skills/**', handle)
        page.goto(URL, wait_until='domcontentloaded', timeout=90000)
        page.wait_for_timeout(2800)
        page.evaluate("setSettingsTab('agent_ext')")
        page.wait_for_selector('#agentSkills .agent-line', timeout=30000)

        page.locator('#agentSkillUrl').fill('https://example.com/license.zip')
        page.get_by_role('button', name='安装链接').click()
        page.wait_for_function(
            "() => (document.querySelector('#agentSkillState')?.textContent || '').includes('已安装：许可确认模拟技能')",
            timeout=30000,
        )
        license_state = page.locator('#agentSkillState').inner_text()

        page.locator('#agentSkillUrl').fill('https://example.com/needs-transform.zip')
        page.get_by_role('button', name='安装链接').click()
        page.wait_for_function(
            "() => (document.querySelector('#agentSkillState')?.textContent || '').includes('已安装：改造模拟技能')",
            timeout=30000,
        )
        transform_state = page.locator('#agentSkillState').inner_text()
        page.screenshot(path=str(OUT / '1440x900-agent-ext-install-flow.png'))
        browser.close()

    confirm_install = [
        call for call in calls
        if call['path'].endswith('/skills/install-url')
        and call['body'].get('confirm_local_use') is True
    ]
    transform_preview = [
        call for call in calls if call['path'].endswith('/skills/transform')
    ]
    transform_install = [
        call for call in calls
        if call['path'].endswith(f'/transforms/{TRANSFORM_ID}/install')
    ]
    unexpected_errors = [
        item for item in errors
        if not item.startswith(
            'Failed to load resource: the server responded with a status of 400'
        )
    ]
    result = {
        'pass': (
            len(confirm_install) >= 1
            and len(transform_preview) >= 1
            and len(transform_install) >= 1
            and '许可确认模拟技能' in license_state
            and '建议名：许可确认模拟技能' in license_state
            and '改造模拟技能' in transform_state
            and not unexpected_errors
        ),
        'license_state': license_state,
        'transform_state': transform_state,
        'dialogs': dialogs,
        'calls': calls,
        'errors': errors[:5],
        'unexpected_errors': unexpected_errors,
        'screenshot': str(
            (OUT / '1440x900-agent-ext-install-flow.png').relative_to(ROOT)
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
