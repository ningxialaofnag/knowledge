#!/usr/bin/env python3
"""T4-3 关键页面回归：智能写作最近对话、页面刷新恢复、多档无 console error。

只读访问隔离 dev（默认 18765）的已有 T4-2 会话，不发送新消息、不改会话。
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
SHOTS = HERE / 'shots'
SHOTS.mkdir(parents=True, exist_ok=True)
PROFILES = [
    (1440, 900, '桌面'),
    (390, 844, '手机'),
]


def _chromium() -> str:
    for path in (
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ):
        if path and os.path.exists(path):
            return path
    return '/usr/bin/chromium'


def _agent_frame(page):
    for _ in range(60):
        frame = page.frame(
            url=lambda url: ('/writing' in url or '/agent' in url) and 'embed=1' in url
        )
        if frame:
            return frame
        page.wait_for_timeout(250)
    raise RuntimeError('智能写作 iframe 没有加载')


def _snapshot(frame) -> dict:
    return frame.evaluate(
        """() => {
          const card = document.querySelector('#continueCard');
          const panel = document.querySelector('#outputsPanel');
          const list = document.querySelector('#otList');
          return {
            continueVisible: !!(card && getComputedStyle(card).display !== 'none'),
            continueTitle: (document.querySelector('#ccTitle') || {}).textContent || '',
            continueMeta: (document.querySelector('#ccMeta') || {}).textContent || '',
            sessionCount: document.querySelectorAll('#sessList .sess').length,
            topTitle: (document.querySelector('#topTitle') || {}).textContent || '',
            messages: document.querySelectorAll('#msgs .msg').length,
            userMessages: document.querySelectorAll('#msgs .msg.user').length,
            aiMessages: document.querySelectorAll('#msgs .msg.ai').length,
            outputsVisible: !!(panel && !panel.hidden),
            outputs: list ? list.querySelectorAll('.ot-item').length : 0,
            overflow: Math.max(0, document.documentElement.scrollWidth - innerWidth),
            SID: typeof SID === 'undefined' ? null : SID,
          };
        }"""
    )


def main() -> int:
    report = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'base': BASE,
        'checks': [],
        'profiles': {},
    }
    all_ok = True
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=_chromium(),
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for width, height, label in PROFILES:
            key = f'{width}x{height}'
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            errors: list[str] = []
            page.on(
                'console',
                lambda msg: errors.append(msg.text[:200]) if msg.type == 'error' else None,
            )
            page.on('pageerror', lambda err: errors.append('PAGEERROR ' + str(err)[:200]))
            record: dict = {'label': label, 'errors': errors}
            try:
                page.goto(BASE + '/?page=agent', wait_until='domcontentloaded', timeout=90000)
                frame = _agent_frame(page)
                frame.wait_for_selector('#continueCard', state='visible', timeout=45000)
                frame.wait_for_function(
                    "() => document.querySelectorAll('#sessList .sess').length >= 1",
                    timeout=45000,
                )
                first_card = _snapshot(frame)
                record['initial'] = first_card
                if not first_card['continueVisible']:
                    raise RuntimeError('首屏没有「继续上次」入口')
                frame.click('#continueCard')
                frame.wait_for_function(
                    "() => document.querySelectorAll('#msgs .msg').length >= 2",
                    timeout=45000,
                )
                first = _snapshot(frame)
                record['after_open'] = first
                page.screenshot(path=str(SHOTS / f'{key}-agent-restored.png'))

                page.reload(wait_until='domcontentloaded', timeout=90000)
                frame = _agent_frame(page)
                frame.wait_for_selector('#continueCard', state='visible', timeout=45000)
                frame.wait_for_function(
                    "() => document.querySelectorAll('#sessList .sess').length >= 1",
                    timeout=45000,
                )
                reload_card = _snapshot(frame)
                record['after_reload_card'] = reload_card
                frame.click('#continueCard')
                frame.wait_for_function(
                    "() => document.querySelectorAll('#msgs .msg').length >= 2",
                    timeout=45000,
                )
                second = _snapshot(frame)
                record['after_reload_open'] = second
                page.screenshot(path=str(SHOTS / f'{key}-agent-reloaded.png'))

                checks = {
                    'recent_session_entry': first_card['continueVisible']
                    and bool(first_card['continueTitle'])
                    and first_card['sessionCount'] >= 1,
                    'opened_recent_session': first['sessionCount'] >= 1
                    and first['topTitle'] not in ('', '新对话')
                    and first['messages'] >= 2
                    and first['userMessages'] >= 1
                    and first['aiMessages'] >= 1,
                    'outputs_restored': first['outputsVisible'] and first['outputs'] >= 1,
                    'refresh_keeps_recent_entry': reload_card['continueVisible']
                    and reload_card['continueTitle'] == first_card['continueTitle'],
                    'refresh_restores_same_session': second['topTitle'] == first['topTitle']
                    and second['messages'] == first['messages']
                    and second['outputs'] == first['outputs'],
                    'no_horizontal_overflow': first['overflow'] <= 1 and second['overflow'] <= 1,
                    'no_console_error': not errors,
                }
                record['checks'] = checks
                ok = all(checks.values())
                record['ok'] = ok
                all_ok = all_ok and ok
                print(
                    f'{key} {"PASS" if ok else "FAIL"} '
                    f'title={second["topTitle"]!r} msgs={second["messages"]} '
                    f'outputs={second["outputs"]} consoleErrors={len(errors)}'
                )
                if not ok:
                    print(json.dumps(checks, ensure_ascii=False))
                    print(json.dumps(record, ensure_ascii=False, indent=2))
            except Exception as exc:  # noqa: BLE001 - 记录失败继续下一档
                record['ok'] = False
                record['error'] = f'{type(exc).__name__}: {exc}'
                all_ok = False
                print(f'{key} FAIL {record["error"]}')
            finally:
                report['profiles'][key] = record
                context.close()
        browser.close()

    report['all'] = all_ok
    out = HERE / 'ui-probe.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('RESULT:', 'PASS' if all_ok else 'FAIL', '->', out)
    return 0 if all_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
