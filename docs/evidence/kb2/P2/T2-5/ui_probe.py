#!/usr/bin/env python3
"""T2-5 输入条自动/手动多选、刷新恢复与不可用提示的浏览器实测。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
SID = 'sid-ui-t25'
SID_REFRESH = 'sid-ui-t25-refresh'
SID_MISSING = 'sid-ui-t25-missing'
OPTIONS = [
    {
        'id': 'gongwen',
        'role': 'writing',
        'name': '公文写作',
        'enabled': True,
        'summary': '正式公文的通知、请示、报告与函',
        'triggers': ['通知', '公文', '请示'],
        'aliases': ['公文'],
        'legacy_id': '',
    },
    {
        'id': 'lunwen',
        'role': 'writing',
        'name': '论文与研究报告',
        'enabled': True,
        'summary': '一个硬论点、方法可复现',
        'triggers': ['论文', '研究报告'],
        'aliases': [],
        'legacy_id': '',
    },
    {
        'id': 'shige',
        'role': 'writing',
        'name': '诗歌写作',
        'enabled': False,
        'summary': '具体意象与节奏控制',
        'triggers': ['诗', '诗歌'],
        'aliases': [],
        'legacy_id': '',
    },
    {
        'id': 'ehs-expert',
        'role': 'domain',
        'name': '安全环保专家',
        'enabled': True,
        'summary': '安全与环保方向的要点和审校清单',
        'triggers': ['安全环保', '安全'],
        'aliases': [],
        'legacy_id': '',
    },
    {
        'id': 'writing-task',
        'role': 'task',
        'name': '写作',
        'enabled': True,
        'summary': '从需求到成稿的新写任务',
        'triggers': ['写一篇', '写一份'],
        'aliases': [],
        'legacy_id': '',
    },
]
SKILLS = [
    {
        'id': row['id'],
        'name': row['name'],
        'summary': row['summary'],
        'triggers': row['triggers'],
        'enabled': row['enabled'],
        'kind': row['role'],
    }
    for row in OPTIONS
]


def _history(sid: str, *, title: str = 'T2-5 手动多选实测', prep=None):
    return {
        'ok': True,
        'session': {
            'id': sid,
            'uuid': sid,
            'title': title,
            'workspace_uuid': 'ws-1',
            'meta': {},
        },
        'messages': [
            {'role': 'user', 'content': '写一份冬季安全生产培训通知'},
            {'role': 'assistant', 'content': '收到，先确认需求。'},
        ],
        'prep': prep,
        'pipeline': None,
        'outputs': [],
    }


def _prep(*, requested=None, status: str = 'interviewing'):
    plan = None
    if status == 'awaiting_confirm':
        plan = {
            'route_version': 'route-v2',
            'skills': [],
            'missing': [],
            'unbound': [],
            'conflicts': [],
            'needs_clarification': False,
            'fallback': {'used': True, 'role': 'writing', 'reason': ''},
            'source': 'user',
            'path': 'manual',
            'model': {'status': 'not_called'},
        }
    return {
        'prep_id': 'prep-ui-t25',
        'status': status,
        'round': 2,
        'min_rounds': 1,
        'max_rounds': 3,
        'plan_ready': status == 'awaiting_confirm',
        'skill': (requested or [''])[0],
        'requested_skills': list(requested or []),
        'skills': [],
        'route_plan': plan,
        'route_version': 'route-v2',
    }


def _info(page):
    return page.evaluate(
        """() => {
        const bar = document.querySelector('#skillBar');
        const panel = document.querySelector('#skillPanel');
        const list = document.querySelector('#skList');
        const panelVisible = !!(panel && panel.classList.contains('show'));
        const picks = list ? [...list.querySelectorAll('[data-pick]')].map(el => ({
          id: el.dataset.pick, on: el.classList.contains('on'),
        })) : [];
        const notes = list ? [...list.querySelectorAll('.sk-note')].map(el => el.textContent.trim()) : [];
        const off = [];
        if (panelVisible) {
          for (const el of panel.querySelectorAll('*')) {
            const b = el.getBoundingClientRect();
            if (!b.width && !b.height) continue;
            if (b.right > innerWidth + 2 || b.left < -2) {
              off.push({tag: el.tagName, cls: String(el.className || '').slice(0, 40),
                        text: (el.textContent || '').trim().slice(0, 30),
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
          optionsLoaded: typeof SKILL_OPTIONS !== 'undefined' && Array.isArray(SKILL_OPTIONS),
          optionsCount: typeof SKILL_OPTIONS !== 'undefined' && Array.isArray(SKILL_OPTIONS) ? SKILL_OPTIONS.length : -1,
          panelVisible,
          panelText: panel && panelVisible ? panel.innerText.slice(0, 1600) : '',
          modeRows: list ? [...list.querySelectorAll('[data-mode]')].map(el => el.innerText.trim()) : [],
          picks,
          notes,
          chosen: list ? [...list.querySelectorAll('[data-pick].on')].map(el => el.dataset.pick) : [],
          countText: (document.querySelector('#skCount') || {}).textContent || '',
          overflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          viewport: {w: innerWidth, h: innerHeight},
        };
        }"""
    )


def _history_for(sid: str):
    if sid == SID_REFRESH:
        return _history(sid, title='T2-5 刷新恢复', prep=_prep(requested=['gongwen', 'writing-task']))
    if sid == SID_MISSING:
        return _history(
            sid,
            title='T2-5 不存在包恢复',
            prep=_prep(requested=['ghost-skill', 'gongwen']),
        )
    return _history(sid)


def _click(page, selector: str):
    page.click(selector)


def _pick(page, option_id: str, *, apply: bool = False):
    page.click(f'#skList [data-pick="{option_id}"]')
    page.wait_for_timeout(120)
    if apply:
        page.click('#skApply')
        page.wait_for_timeout(250)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'profiles': {}, 'interactions': {}, 'pass': True}
    captures: list[dict] = []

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

            page.route('**/api/skills*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'skills': SKILLS}, ensure_ascii=False),
            ))
            page.route('**/api/chat/prep/route/options*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'options': OPTIONS}, ensure_ascii=False),
            ))
            page.route('**/api/chat/history*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps(
                    _history_for(parse_qs(urlparse(route.request.url).query).get('session_id', [''])[0]),
                    ensure_ascii=False,
                ),
            ))
            page.route('**/api/chat/sessions*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'sessions': []}),
            ))
            page.route('**/api/chat/models*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}),
            ))
            page.route('**/api/agent/materials*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'items': []}),
            ))

            def _stream(route):
                body = route.request.post_data_json or {}
                captures.append({'url': route.request.url, 'body': body})
                route.fulfill(
                    status=200,
                    content_type='text/event-stream',
                    body='data: {"type":"run_end","run_id":"","status":"completed","reason":"","steps":0,"elapsed_ms":1}\n\n',
                )

            page.route('**/api/chat/stream*', _stream)

            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function("Array.isArray(SKILL_OPTIONS) && SKILL_OPTIONS.length > 0", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_function("document.querySelector('#skillBar .sk-cur')", timeout=30000)
            page.wait_for_timeout(300)

            initial = _info(page)
            auto_ok = (
                initial['barVisible']
                and '自动（推荐）' in initial['barText']
                and initial['mode'] == 'auto'
                and initial['selected'] == []
                and initial['overflow'] <= 1 and initial['bodyOverflow'] <= 1
            )

            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(250)
            opened = _info(page)
            panel_ok = (
                opened['panelVisible']
                and any('自动（推荐）' in row for row in opened['modeRows'])
                and any('手动多选' in row for row in opened['modeRows'])
                and opened['overflow'] <= 1 and opened['bodyOverflow'] <= 1
                and not opened['off']
            )

            _click(page, '#skList [data-mode="manual"]')
            page.wait_for_selector('#skList [data-pick="gongwen"]', timeout=10000)
            page.wait_for_timeout(200)
            manual_open = _info(page)
            for option_id in ('gongwen', 'ehs-expert', 'writing-task'):
                _pick(page, option_id)
            page.wait_for_timeout(150)
            selected_panel = _info(page)
            panel_screen = OUT / f'{width}x{height}-manual-panel.png'
            page.screenshot(path=str(panel_screen), full_page=False)

            _click(page, '#skApply')
            page.wait_for_function(
                "!document.querySelector('#skillPanel').classList.contains('show')",
                timeout=10000,
            )
            page.wait_for_timeout(250)
            applied = _info(page)
            applied_ok = (
                applied['mode'] == 'manual'
                and '公文写作' in applied['barText']
                and '安全环保专家' in applied['barText']
                and '写作' in applied['barText']
                and applied['payload'] == {
                    'skills': ['gongwen', 'ehs-expert', 'writing-task'],
                    'skill': 'gongwen',
                }
            )
            bar_screen = OUT / f'{width}x{height}-manual-bar.png'
            page.screenshot(path=str(bar_screen), full_page=False)

            # 同角色只能留一个：选论文应把公文顶掉。
            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(250)
            _pick(page, 'lunwen')
            replace_view = _info(page)
            replace_ok = (
                'lunwen' in replace_view['chosen']
                and 'gongwen' not in replace_view['chosen']
                and 'ehs-expert' in replace_view['chosen']
            )
            _click(page, '#skApply')
            page.wait_for_timeout(250)
            replaced = _info(page)
            replaced_ok = '论文与研究报告' in replaced['barText'] and '公文写作' not in replaced['barText']

            # 停用项可被看见，选择后给出明确提示；关闭不应用。
            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(250)
            _pick(page, 'shige')
            off_view = _info(page)
            off_ok = (
                any('停用' in row for row in off_view['notes'])
                and 'shige' in off_view['chosen']
                and '已停用' in off_view['panelText']
            )
            off_screen = OUT / f'{width}x{height}-disabled-warning.png'
            page.screenshot(path=str(off_screen), full_page=False)
            _click(page, '#skillPanel .sk-x')
            page.wait_for_timeout(250)
            off_closed = _info(page)
            off_closed_ok = 'shige' not in off_closed['selected'] and '诗歌写作' not in off_closed['barText']

            # 恢复为三包后真正发送，抓到 skills 与 skill 兼容字段。
            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(200)
            _pick(page, 'gongwen', apply=True)
            page.wait_for_timeout(250)
            sent_before = len(captures)
            page.fill('#input', '写一份秋季安全检查通知')
            _click(page, '#sendBtn')
            for _ in range(50):
                page.wait_for_timeout(120)
                if len(captures) > sent_before:
                    break
            page.wait_for_timeout(250)
            sent = captures[-1]['body'] if len(captures) > sent_before else {}
            send_ok = (
                sent.get('skills') == ['gongwen', 'ehs-expert', 'writing-task']
                and sent.get('skill') == 'gongwen'
            )

            # 自动模式发送：skills 空数组、skill 空串；不传也默认自动由后端用例覆盖。
            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(200)
            _click(page, '#skList [data-mode="auto"]')
            page.wait_for_timeout(200)
            _click(page, '#skApply')
            page.wait_for_timeout(250)
            auto_view = _info(page)
            auto_apply_ok = auto_view['mode'] == 'auto' and '自动（推荐）' in auto_view['barText']
            auto_before = len(captures)
            page.fill('#input', '再按自动选一次')
            _click(page, '#sendBtn')
            for _ in range(50):
                page.wait_for_timeout(120)
                if len(captures) > auto_before:
                    break
            page.wait_for_timeout(250)
            auto_sent = captures[-1]['body'] if len(captures) > auto_before else {}
            auto_send_ok = auto_sent.get('skills') == [] and auto_sent.get('skill') == ''

            # 刷新恢复：历史 prep 的 requested_skills 应还原成手动多选。
            page.evaluate(f"openSession('{SID_REFRESH}')")
            page.wait_for_function("skillMode === 'manual'", timeout=30000)
            page.wait_for_timeout(250)
            restored = _info(page)
            refresh_ok = (
                '公文写作' in restored['barText']
                and '写作' in restored['barText']
                and restored['selected'] == ['gongwen', 'writing-task']
                and restored['payload'] == {
                    'skills': ['gongwen', 'writing-task'],
                    'skill': 'gongwen',
                }
            )
            refresh_screen = OUT / f'{width}x{height}-refresh.png'
            page.screenshot(path=str(refresh_screen), full_page=False)

            # 旧选择里含目录中不存在的包：刷新后仍可见，打开面板有明确提示。
            page.evaluate(f"openSession('{SID_MISSING}')")
            page.wait_for_function(
                "skillMode === 'manual' && selectedSkills.includes('ghost-skill')",
                timeout=30000,
            )
            page.wait_for_timeout(200)
            missing_bar = _info(page)
            _click(page, '#skillBtn')
            page.wait_for_selector('#skillPanel.show', timeout=10000)
            page.wait_for_timeout(250)
            missing = _info(page)
            missing_ok = (
                'ghost-skill' in missing_bar['barText']
                and any('不在当前目录' in row for row in missing['notes'])
                and 'ghost-skill' in missing['chosen']
                and missing['overflow'] <= 1 and missing['bodyOverflow'] <= 1
            )
            missing_screen = OUT / f'{width}x{height}-missing.png'
            page.screenshot(path=str(missing_screen), full_page=False)

            ok = all((
                auto_ok, panel_ok, applied_ok, replace_ok, replaced_ok, off_ok,
                off_closed_ok, send_ok, auto_apply_ok, auto_send_ok,
                refresh_ok, missing_ok, not errors,
            ))
            entry = {
                'label': label,
                'pass': ok,
                'checks': {
                    'auto_default': auto_ok,
                    'panel_modes': panel_ok,
                    'panel_options_loaded': manual_open['optionsCount'],
                    'manual_apply': applied_ok,
                    'same_role_replace': replace_ok,
                    'replaced_bar': replaced_ok,
                    'disabled_warning': off_ok,
                    'disabled_discard': off_closed_ok,
                    'manual_send': send_ok,
                    'auto_apply': auto_apply_ok,
                    'auto_send': auto_send_ok,
                    'refresh_restore': refresh_ok,
                    'missing_warning': missing_ok,
                },
                'info': {
                    'initial': initial,
                    'opened': opened,
                    'selected': selected_panel,
                    'applied': applied,
                    'off': off_view,
                    'restored': restored,
                    'missing': missing,
                },
                'captures': captures[-4:],
                'errors': errors[:8],
                'screenshots': [
                    str(panel_screen.relative_to(ROOT)),
                    str(bar_screen.relative_to(ROOT)),
                    str(off_screen.relative_to(ROOT)),
                    str(refresh_screen.relative_to(ROOT)),
                    str(missing_screen.relative_to(ROOT)),
                ],
            }
            result['profiles'][f'{width}x{height}'] = entry
            result['pass'] = result['pass'] and ok
            result['interactions'][f'{width}x{height}'] = {
                'manual_send': send_ok,
                'auto_send': auto_send_ok,
                'refresh_restore': refresh_ok,
                'missing_warning': missing_ok,
            }
            context.close()
        browser.close()

    result['captures'] = captures
    (Path(__file__).resolve().parent / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    lines = [f"{key}: {'PASS' if value['pass'] else 'FAIL'}" for key, value in result['profiles'].items()]
    lines.append('PASS' if result['pass'] else 'FAIL')
    print('\n'.join(lines))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
