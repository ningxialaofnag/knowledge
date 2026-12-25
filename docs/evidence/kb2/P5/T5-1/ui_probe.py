#!/usr/bin/env python3
"""T5-1 设置页按名字搜索候选的多档 UI 探测。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
OUT = Path(__file__).resolve().parent / 'shots'
PROFILES = [(390, 844, '手机 390'), (1440, 900, '桌面 1440')]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'profiles': {}, 'pass': True}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for width, height, label in PROFILES:
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            errors: list[str] = []
            page.on(
                'console',
                lambda message: errors.append(message.text[:200])
                if message.type == 'error'
                else None,
            )
            page.on('pageerror', lambda error: errors.append('PAGEERROR ' + str(error)[:200]))
            page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_timeout(2500)
            page.evaluate("setSettingsTab('agent_ext')")
            page.wait_for_selector('#agentSkillQuery', timeout=30000)
            page.fill('#agentSkillQuery', 'find-skills')
            page.click('button[onclick="agentSearchSkillCandidates()"]')
            page.wait_for_selector('#agentSkillCandidates .agent-line', timeout=60000)
            page.wait_for_timeout(800)
            page.locator('#agentSkillCandidates').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            info = page.evaluate(
                """() => {
                const box = document.querySelector('#agentSkillCandidates');
                const rows = [...box.querySelectorAll('.agent-line')];
                const first = rows[0] || null;
                const text = box.innerText || '';
                return {
                  rows: rows.length,
                  state: (document.querySelector('#agentSkillState') || {}).textContent || '',
                  text,
                  firstText: first ? first.innerText.slice(0, 1200) : '',
                  sourceLinks: [...box.querySelectorAll('a')].map(a => a.textContent.trim()),
                  installButtons: [...box.querySelectorAll('button')].map(b => b.textContent.trim()),
                  horizontalOverflow: document.documentElement.scrollWidth - innerWidth,
                  bodyOverflow: document.body.scrollWidth - innerWidth
                };
                }"""
            )
            page.screenshot(path=str(OUT / f'{width}x{height}-skill-candidates.png'), full_page=False)
            text = info.get('text', '')
            ok = (
                info['rows'] >= 1
                and '来源 GitHub 仓库 vercel-labs/skills' in text
                and '许可 未声明' in text
                and '仓库 LICENSE 为 MIT' in text
                and '更新 2026-12-22' in text
                and '简介' in text
                and '用此链接安装' in text
                and '查看来源' in info['sourceLinks']
                and info.get('horizontalOverflow', 99) <= 1
                and info.get('bodyOverflow', 99) <= 1
                and not errors
            )
            result['profiles'][f'{width}x{height}'] = {
                'label': label,
                'pass': ok,
                'info': info,
                'errors': errors[:5],
                'screenshot': str((OUT / f'{width}x{height}-skill-candidates.png').relative_to(ROOT)),
            }
            if not ok:
                result['pass'] = False
            context.close()
        browser.close()
    (Path(__file__).resolve().parent / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print(json.dumps({'pass': result['pass'], 'profiles': {
        key: {'pass': value['pass'], 'rows': value['info']['rows']}
        for key, value in result['profiles'].items()
    }}, ensure_ascii=False))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
