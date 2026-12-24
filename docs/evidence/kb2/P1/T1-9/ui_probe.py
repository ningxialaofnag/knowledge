#!/usr/bin/env python3
"""T1-9 设置页“插件与技能”多档实测（只读，不改生产数据）。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
OUT = Path(__file__).resolve().parent / 'ui'
PROFILES = [
    (320, 568, '手机 320'),
    (390, 844, '手机 390'),
    (768, 1024, '平板 768'),
    (1024, 768, '平板横 1024'),
    (1440, 900, '桌面 1440'),
    (1920, 1080, '全高清 1920'),
]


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
            page.on(
                'console',
                lambda message: errors.append(message.text[:200])
                if message.type == 'error'
                else None,
            )
            page.on('pageerror', lambda error: errors.append('PAGEERROR ' + str(error)[:200]))
            page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_timeout(2800)
            page.evaluate("setSettingsTab('agent_ext')")
            page.wait_for_selector('#agentSkills .agent-line', timeout=30000)
            page.wait_for_timeout(700)
            info = page.evaluate(
                """() => {
                const panel = document.querySelector('.set-panel[data-set="agent_ext"]');
                const rows = [...document.querySelectorAll('#agentSkills .agent-line')];
                const controls = {
                  auto: !!document.querySelector('#agentSkillAutoInstall'),
                  ask: !!document.querySelector('#agentSkillAskName'),
                  url: !!document.querySelector('#agentSkillUrl'),
                  query: !!document.querySelector('#agentSkillQuery'),
                  candidates: !!document.querySelector('#agentSkillCandidates'),
                  autoInstallButton: [...document.querySelectorAll('button')]
                    .some(b => (b.textContent || '').includes('安装链接')),
                  searchButton: [...document.querySelectorAll('button')]
                    .some(b => (b.textContent || '').includes('搜索候选')),
                  localZip: !!document.querySelector('#agentSkillFile'),
                  pluginUpload: !!document.querySelector('#agentPluginFile')
                };
                const off = [];
                if (panel) {
                  for (const el of panel.querySelectorAll('*')) {
                    const r = el.getBoundingClientRect();
                    if (!r.width && !r.height) continue;
                    if (r.right > innerWidth + 2 || r.left < -2) {
                      off.push({
                        tag: el.tagName,
                        cls: el.className && String(el.className).slice(0, 40),
                        left: Math.round(r.left),
                        right: Math.round(r.right),
                        text: (el.textContent || '').trim().slice(0, 30)
                      });
                      if (off.length >= 5) break;
                    }
                  }
                }
                const first = rows[0] || null;
                return {
                  controls,
                  rows: rows.length,
                  firstText: first ? first.innerText.slice(0, 300) : '',
                  firstButtons: first ? [...first.querySelectorAll('button')].map(b => b.textContent.trim()) : [],
                  horizontalOverflow: document.documentElement.scrollWidth - innerWidth,
                  bodyOverflow: document.body.scrollWidth - innerWidth,
                  off: off,
                  panelText: panel ? panel.innerText.slice(0, 400) : ''
                };
                }"""
            )
            screenshot = OUT / f'{width}x{height}-agent-ext.png'
            page.screenshot(path=str(screenshot), full_page=False)
            skills_screenshot = OUT / f'{width}x{height}-agent-ext-skills.png'
            page.locator('#agentSkills').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(skills_screenshot), full_page=False)
            controls_screenshot = OUT / f'{width}x{height}-agent-ext-controls.png'
            page.locator('#agentSkillUrl').scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(controls_screenshot), full_page=False)
            ok = (
                all(info['controls'].values())
                and info['rows'] == 22
                and info['horizontalOverflow'] <= 1
                and info['bodyOverflow'] <= 1
                and not info['off']
                and not errors
                and '改名' in info['firstButtons']
            )
            result['profiles'][f'{width}x{height}'] = {
                'label': label,
                'pass': ok,
                'info': info,
                'errors': errors[:5],
                'screenshot': str(screenshot.relative_to(ROOT)),
                'skills_screenshot': str(skills_screenshot.relative_to(ROOT)),
                'controls_screenshot': str(controls_screenshot.relative_to(ROOT)),
            }
            if not ok:
                result['pass'] = False
            print(
                f'{width}x{height}: rows={info["rows"]} overflow={info["horizontalOverflow"]} '
                f'off={len(info["off"])} errors={len(errors)} pass={ok}'
            )
            context.close()
        browser.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
