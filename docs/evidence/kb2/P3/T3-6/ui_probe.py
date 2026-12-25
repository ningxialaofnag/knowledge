"""T3-6 组件级界面探针：本地模板 + 真实内联样式，不启服务、不写生产。

检查缺工具提示卡与确认卡的安装入口在 320/390/768/1024/1440/1920 六档宽度下：
可见、无横向溢出、动作链接可达。整站 UI 巡检需部署后由 T6-3 复跑。
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[5]
TEMPLATE = ROOT / 'kb-next/src/langbot/templates_user/writing.html'
OUT = Path(__file__).resolve().parent
SHOTS = OUT / 'shots'
WIDTHS = [(320, 700), (390, 844), (768, 1024), (1024, 768), (1440, 900), (1920, 1080)]
READINESS = {
    'blocking': True,
    'title': '还不能开始写作',
    'summary': '本轮写作有 2 项能力未就绪',
    'issues': [
        {
            'kind': 'tool',
            'blocking': True,
            'tool': 'web_search',
            'stage': 'A5',
            'code': 'host_not_selected',
            'message': 'A5（结构审）：角色 A5 本次基础工具里没有内置工具「web_search」',
            'fix': '到流程与角色启用对应只读工具后重试',
            'action': {'label': '去流程与角色', 'url': '/?page=settings#agent_flow'},
        },
        {
            'kind': 'tool',
            'blocking': True,
            'tool': 'demo_search',
            'stage': 'A6',
            'code': 'plugin_disabled',
            'message': 'A6（事实审）：工具「demo_search」所属插件未启用：acme/demo',
            'fix': '到扩展中心启用该插件后重试',
            'action': {'label': '去插件与技能', 'url': '/?page=settings#agent_ext'},
        },
    ],
}
PREP = {
    'status': 'awaiting_confirm',
    'route_plan': {
        'skills': [
            {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'confidence': 1, 'reason': '通知'},
            {'id': 'writing-task', 'role': 'task', 'name': '写作', 'confidence': 1, 'reason': '新写'},
        ],
        'missing': [
            {
                'id': 'ghost-domain',
                'role': 'domain',
                'name': '缺失的领域包',
                'reason': '不在当前目录中',
                'install': {
                    'label': '去安装技能',
                    'url': '/?page=settings#agent_ext',
                    'target': '_top',
                },
            }
        ],
        'unbound': [],
        'conflicts': [],
    },
}


def _card_check(page, width: int) -> dict:
    page.goto(TEMPLATE.as_uri())
    page.wait_for_function("typeof showReadiness === 'function' && typeof renderPrepRoute === 'function'")
    page.evaluate('(payload) => showReadiness(payload)', READINESS)
    page.wait_for_selector('.ready-card')
    box = page.locator('.ready-card').last.bounding_box()
    links = page.locator('.ready-card a')
    hrefs = [links.nth(i).get_attribute('href') for i in range(links.count())]
    overflow = page.evaluate('() => document.documentElement.scrollWidth - innerWidth')
    fails = []
    if not box or box['x'] < -1 or box['x'] + box['width'] > width + 1:
        fails.append('card_overflow')
    if overflow > 1:
        fails.append('page_horizontal_overflow')
    if len(hrefs) != 2:
        fails.append('action_links')
    if '/?page=settings#agent_flow' not in hrefs or '/?page=settings#agent_ext' not in hrefs:
        fails.append('action_targets')
    return {
        'width': width,
        'card': box,
        'links': hrefs,
        'page_overflow_px': overflow,
        'fails': fails,
    }


def _route_check(page, width: int) -> dict:
    page.goto(TEMPLATE.as_uri())
    page.wait_for_function("typeof renderPrepRoute === 'function'")
    page.evaluate(
        """(prep) => {
          PREP = prep;
          const bar = document.querySelector('#prepBar');
          if (bar) bar.classList.add('on');
          renderPrepRoute(prep);
        }""",
        PREP,
    )
    page.wait_for_selector('#prepRoute a.pr-link')
    link = page.locator('#prepRoute a.pr-link').first
    href = link.get_attribute('href')
    box = page.locator('#prepRoute').bounding_box()
    overflow = page.evaluate('() => document.documentElement.scrollWidth - innerWidth')
    fails = []
    if href != '/?page=settings#agent_ext':
        fails.append('install_href')
    if not box or box['x'] < -1 or box['x'] + box['width'] > width + 1:
        fails.append('route_overflow')
    if overflow > 1:
        fails.append('page_horizontal_overflow')
    return {
        'width': width,
        'install_href': href,
        'route_box': box,
        'page_overflow_px': overflow,
        'fails': fails,
    }


def main() -> None:
    executable = os.environ.get('KB_CHROMIUM', '/usr/bin/chromium')
    SHOTS.mkdir(parents=True, exist_ok=True)
    results = {'readiness': [], 'route': [], 'shots': [], 'captured_at': ''}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        for width, height in WIDTHS:
            page = browser.new_page(viewport={'width': width, 'height': height})
            results['readiness'].append(_card_check(page, width))
            if width in (390, 1440):
                shot = SHOTS / f'{width}-readiness.png'
                page.screenshot(path=str(shot))
                results['shots'].append(str(shot.relative_to(OUT)))
            page.close()
        for width, height in [(390, 844), (1440, 900)]:
            page = browser.new_page(viewport={'width': width, 'height': height})
            results['route'].append(_route_check(page, width))
            shot = SHOTS / f'{width}-route-missing.png'
            page.screenshot(path=str(shot))
            results['shots'].append(str(shot.relative_to(OUT)))
            page.close()
        browser.close()
    fails = [row for row in results['readiness'] + results['route'] if row['fails']]
    results['fails'] = fails
    results['pass'] = not fails
    results['note'] = '本地模板组件探针；依赖后端的数据与整站巡检由部署后的 T6-3 复跑。'
    results['captured_at'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    (OUT / 'ui-probe.json').write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    print('readiness', len(results['readiness']), 'route', len(results['route']))
    print('FAIL:', len(fails))


if __name__ == '__main__':
    main()
