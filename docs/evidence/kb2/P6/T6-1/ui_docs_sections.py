#!/usr/bin/env python3
"""T6-1 文档管理四分区 UI 实测（文章/目录/WPS 文档/上传）。

只读隔离 dev（18765）；两档视口检查四分区 tab 渲染、面板与关键元素、无横向溢出、无控制台错误。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
BASE = os.environ.get('KB_BASE', 'http://127.0.0.1:18765').rstrip('/')
OUT = HERE / 'shots'
OUT.mkdir(parents=True, exist_ok=True)
TABS = [
    ('files', 'docsTabFiles', 'docsPaneFiles', '文章管理'),
    ('dirs', 'docsTabDirs', 'docsPaneDirs', '目录管理'),
    ('wps', 'docsTabWps', 'docsPaneWps', 'WPS文档'),
    ('upload', 'docsTabUpload', 'docsPaneUpload', '上传文章'),
]


def main() -> int:
    report = {'base': BASE, 'profiles': {}, 'errors': []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        try:
            for width, height in ((1440, 900), (390, 844)):
                key = f'{width}x{height}'
                page = browser.new_page(viewport={'width': width, 'height': height})
                errors: list[str] = []
                page.on('console', lambda msg, errors=errors: errors.append(msg.text) if msg.type == 'error' else None)
                page.on('pageerror', lambda exc, errors=errors: errors.append(str(exc)))
                page.goto(BASE + '/?page=docs', wait_until='networkidle', timeout=60000)
                page.wait_for_timeout(1500)
                tab_info = page.evaluate("""() => [...document.querySelectorAll('.docs-tab')].map(el => ({
                    id: el.id, tab: el.dataset.docsTab, hidden: el.hidden,
                    text: el.innerText.replace(/\\s+/g, ' ').trim(),
                    display: getComputedStyle(el).display,
                }))""")
                panes = {}
                for tab, button_id, pane_id, label in TABS:
                    page.evaluate(f"() => docsTab('{tab}')")
                    page.wait_for_timeout(1200)
                    panes[tab] = page.evaluate(
                        """([paneId]) => {
                            const pane = document.getElementById(paneId);
                            const active = [...document.querySelectorAll('.docs-pane')].filter(el => el.classList.contains('active')).map(el => el.id);
                            const btn = [...document.querySelectorAll('.docs-tab')].filter(el => el.classList.contains('active')).map(el => el.dataset.docsTab);
                            const visible = el => {
                                if (!el) return false;
                                const r = el.getBoundingClientRect();
                                return r.width > 2 && r.height > 2 && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden';
                            };
                            const txt = el => (el ? (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim() : '');
                            const doc = document.documentElement;
                            return {
                                pane_visible: visible(pane), active_panes: active, active_tabs: btn,
                                files_rows: document.querySelectorAll('#fsBody tr').length,
                                dirs_rows: document.querySelectorAll('#dirBody tr.fs-row-dir').length,
                                dirs_text: txt(document.querySelector('#dirCount')),
                                tree_nodes: document.querySelectorAll('#fsTree .fs-node').length,
                                wps_state: txt(document.querySelector('#wpsTabState')),
                                wps_hidden: !!(document.querySelector('#docsTabWps') || {}).hidden,
                                upload_target: txt(document.querySelector('#upTargetPath')),
                                upload_visible: visible(document.querySelector('#uploadWrap')),
                                overflow: doc.scrollWidth - window.innerWidth,
                            };
                        }""",
                        [pane_id],
                    )
                    page.screenshot(path=str(OUT / f'{key}-docs-{tab}.png'))
                # 写文件用 UTF-8 与默认编码无关
                report['profiles'][key] = {
                    'tabs': tab_info,
                    'panes': panes,
                    'console_errors': errors,
                }
                page.close()
        finally:
            browser.close()
    checks = {}
    for key, row in report['profiles'].items():
        visible_tabs = [t['tab'] for t in row['tabs'] if t['hidden'] is False and t['display'] != 'none']
        checks[f'{key}_four_tabs_visible'] = visible_tabs == ['files', 'dirs', 'wps', 'upload']
        panes = row['panes']
        checks[f'{key}_files_pane'] = bool(panes['files']['pane_visible'] and panes['files']['files_rows'] > 0)
        checks[f'{key}_dirs_pane'] = bool(panes['dirs']['pane_visible'] and panes['dirs']['dirs_rows'] > 0)
        checks[f'{key}_wps_pane'] = bool(
            panes['wps']['pane_visible'] and panes['wps']['wps_state'] and panes['wps']['wps_state'] != '读取中…'
        )
        checks[f'{key}_upload_pane'] = bool(panes['upload']['pane_visible'] and panes['upload']['upload_visible'])
        checks[f'{key}_no_overflow'] = all(panes[t]['overflow'] <= 1 for t in panes)
        checks[f'{key}_no_console_errors'] = not row['console_errors']
    report['checks'] = checks
    report['all'] = all(checks.values())
    out = HERE / 'ui-docs-sections.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    print('RESULT:', 'PASS' if report['all'] else 'FAIL', '->', out)
    return 0 if report['all'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
