#!/usr/bin/env python3
"""T2-4 确认卡多档 UI 实测（拦截接口，不写生产数据）。"""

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
SID = 'sid-ui-route'
SKILLS = [
    {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'enabled': True},
    {'id': 'lunwen', 'role': 'writing', 'name': '论文与研究报告', 'enabled': True},
    {'id': 'shige', 'role': 'writing', 'name': '诗歌', 'enabled': False},
    {'id': 'ehs-expert', 'role': 'domain', 'name': '安全环保专家', 'enabled': False},
    {'id': 'writing-task', 'role': 'task', 'name': '写作', 'enabled': True},
]
ROLE_LABELS = {'writing': '文体', 'domain': '领域', 'task': '任务'}


def _normal_plan():
    return {
        'route_version': 'route-v2',
        'skills': [
            {
                'id': 'gongwen',
                'role': 'writing',
                'name': '公文写作',
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
                'reason': '用户要写正式通知',
                'confidence': 0.92,
                'source': 'rule',
            }
        ],
        'missing': [
            {
                'role': 'task',
                'reason': '没有可用的任务包，请到设置里安装或启用',
                'kind': 'no_candidate',
            }
        ],
        'unbound': [
            {
                'id': 'ehs-expert',
                'role': 'domain',
                'name': '安全环保专家',
                'reason': '选中的「安全环保专家」已停用，启用后才会生效；未静默换用其它包。',
                'enable': {'label': '启用该技能', 'method': 'POST', 'url': '/x'},
            }
        ],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {'used': False, 'role': 'writing', 'reason': ''},
        'tools_needed': [],
        'source': 'rule',
        'path': 'fast_rule',
        'confidence': 0.92,
        'catalog_snapshot': 'snap-ui',
        'catalog_size': 5,
        'model': {'status': 'not_called', 'reason': '规则快路径命中', 'elapsed_ms': 0, 'attempts': 0},
        'route_ms': 3,
    }


def _fallback_plan():
    return {
        'route_version': 'route-v2',
        'skills': [],
        'missing': [
            {'role': 'writing', 'reason': '没有可用的文体包，请到设置里安装或启用', 'kind': 'no_candidate'},
            {'role': 'task', 'reason': '没有可用的任务包，请到设置里安装或启用', 'kind': 'no_candidate'},
        ],
        'unbound': [],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {
            'used': True,
            'role': 'writing',
            'kind': 'default_profile',
            'reason': '没有匹配到可用的文体包，写作暂按现有默认写作档案继续；建议安装或启用合适的文体包。',
        },
        'tools_needed': [],
        'source': 'rule',
        'path': 'fast_rule',
        'confidence': 0.0,
        'catalog_snapshot': 'snap-ui',
        'catalog_size': 5,
        'model': {'status': 'not_called', 'reason': '规则快路径命中', 'elapsed_ms': 0, 'attempts': 0},
        'route_ms': 3,
    }


def _prep(kind: str):
    plan = _fallback_plan() if kind == 'fallback' else _normal_plan()
    return {
        'prep_id': f'prep-ui-{kind}',
        'status': 'awaiting_confirm',
        'round': 1,
        'min_rounds': 1,
        'max_rounds': 3,
        'plan_ready': True,
        'route_plan': plan,
        'skills': [item['id'] for item in plan['skills']],
        'route_version': 'route-v2',
    }


def _history_payload(kind: str):
    return {
        'ok': True,
        'session': {
            'id': SID,
            'uuid': SID,
            'title': 'T2-4 确认卡实测',
            'workspace_uuid': 'ws-1',
            'meta': {},
        },
        'messages': [
            {'role': 'user', 'content': '写一份冬季安全生产培训通知'},
            {'role': 'assistant', 'content': '【方案已备好，确认后开始写正文】\n写什么：冬季安全生产培训通知'},
        ],
        'prep': _prep(kind),
        'pipeline': None,
        'outputs': [],
    }


def _options(domain_enabled: bool):
    rows = []
    for item in SKILLS:
        row = dict(item)
        if row['id'] == 'ehs-expert':
            row['enabled'] = domain_enabled
        rows.append(row)
    return rows


def _plan_from_ids(ids, domain_enabled: bool):
    options = {row['id']: row for row in _options(domain_enabled)}
    skills = []
    for skill_id in ids:
        row = options.get(skill_id)
        if not row:
            continue
        skills.append(
            {
                'id': row['id'],
                'role': row['role'],
                'name': row['name'],
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
                'reason': '用户指定',
                'confidence': 1.0,
                'source': 'user',
            }
        )
    return {
        'route_version': 'route-v2',
        'skills': skills,
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {'used': not any(item['role'] == 'writing' for item in skills), 'role': 'writing', 'reason': ''},
        'tools_needed': [],
        'source': 'user',
        'path': 'manual',
        'confidence': 1.0,
        'catalog_snapshot': 'snap-ui',
        'catalog_size': 5,
        'model': {'status': 'not_called', 'reason': '确认前手动调整，未调用模型', 'elapsed_ms': 0, 'attempts': 0},
        'route_ms': 1,
        'edited_by_user': True,
    }


def _info(page):
    return page.evaluate(
        """() => {
        const bar = document.querySelector('#prepBar');
        const route = document.querySelector('#prepRoute');
        const adjust = document.querySelector('#prepAdjust');
        const r = bar ? bar.getBoundingClientRect() : null;
        const names = [...document.querySelectorAll('#prepRoute .pr-name')].map(el => el.textContent.trim());
        const notes = [...document.querySelectorAll('#prepRoute .pr-note')].map(el => el.textContent.trim());
        const skills = [...document.querySelectorAll('#prepRoute .pr-skill')].map(el => el.innerText);
        const off = [];
        if (bar) for (const el of bar.querySelectorAll('*')) {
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
          adjustVisible: !!(adjust && !adjust.hidden),
          names, notes, skills,
          routeText: route ? route.innerText.slice(0, 1400) : '',
          barText: bar ? bar.innerText.slice(0, 800) : '',
          horizontalOverflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          barRect: r ? {top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), right: Math.round(r.right)} : null,
          routeRect: routeRect ? {top: Math.round(routeRect.top), bottom: Math.round(routeRect.bottom), left: Math.round(routeRect.left), right: Math.round(routeRect.right)} : null,
          viewport: {w: innerWidth, h: innerHeight},
          saveVisible: !!document.querySelector('#prepRouteSave'),
          selects: [...document.querySelectorAll('#prepRoute select[data-role]')].map(s => ({role: s.dataset.role, value: s.value})),
          enableVisible: [...document.querySelectorAll('#prepRoute .pr-enable')].map(b => ({text: b.textContent.trim(), visible: !!b.offsetParent})),
        };
        }"""
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    state = {'kind': 'normal', 'domain_enabled': False, 'saved': [], 'toggle': 0}
    result: dict = {'profiles': {}, 'interactions': {}, 'pass': True}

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

            page.route('**/api/chat/history*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps(_history_payload(state['kind']), ensure_ascii=False),
            ))
            page.route('**/api/chat/models*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}),
            ))
            page.route('**/api/agent/materials*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'items': []}),
            ))
            page.route('**/api/chat/prep/route/options*', lambda route: route.fulfill(
                status=200, content_type='application/json',
                body=json.dumps({'ok': True, 'options': _options(state['domain_enabled'])}, ensure_ascii=False),
            ))

            def _save(route):
                body = route.request.post_data_json or {}
                ids = [str(x) for x in (body.get('skills') or [])]
                state['saved'].append({'url': route.request.url, 'body': body})
                prep = _prep('normal')
                prep['route_plan'] = _plan_from_ids(ids, state['domain_enabled'])
                prep['skills'] = ids
                route.fulfill(
                    status=200, content_type='application/json',
                    body=json.dumps({'ok': True, 'prep': prep}, ensure_ascii=False),
                )

            page.route('**/api/chat/prep/route', _save)

            def _toggle(route):
                state['toggle'] += 1
                state['domain_enabled'] = True
                route.fulfill(
                    status=200, content_type='application/json',
                    body=json.dumps({'ok': True}),
                )

            page.route('**/api/product/settings/extensions/skills/*/toggle', _toggle)

            state['kind'] = 'normal'
            state['domain_enabled'] = False
            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.evaluate(f"openSession('{SID}')")
            page.wait_for_selector('#prepRoute.on', timeout=30000)
            page.wait_for_timeout(400)
            info = _info(page)
            normal_screen = OUT / f'{width}x{height}-confirm-route.png'
            page.screenshot(path=str(normal_screen), full_page=False)
            visible = bool(
                info['barOn'] and info['routeOn'] and info['names'] == ['公文写作']
                and any('用户要写正式通知' in text for text in info['skills'])
                and any('92%' in text for text in info['skills'])
                and any('缺少任务' in text for text in info['notes'])
                and any('未启用领域' in text for text in info['notes'])
                and any(b['visible'] for b in info['enableVisible'])
                and info['adjustVisible']
                and info['horizontalOverflow'] <= 1 and info['bodyOverflow'] <= 1 and not info['off']
                and info['barRect'] and info['barRect']['left'] >= -2
                and info['barRect']['right'] <= width + 2
                and info['routeRect'] and info['routeRect']['top'] >= 0
                and info['routeRect']['bottom'] <= height + 2
            )
            ok = visible and not errors
            entry = {
                'label': label,
                'pass': ok,
                'info': info,
                'errors': errors[:5],
                'screenshot': str(normal_screen.relative_to(ROOT)),
            }
            if width in (390, 1440):
                # 未启用项启用 → 打开调整面板 → 换成论文、加回领域与任务 → 保存。
                page.click('#prepRoute .pr-enable')
                page.wait_for_timeout(700)
                page.wait_for_selector('#prepRouteSave', timeout=10000)
                enabled_info = _info(page)
                editor_screen = OUT / f'{width}x{height}-route-editor.png'
                page.screenshot(path=str(editor_screen), full_page=False)
                page.select_option('#prepRoute select[data-role="writing"]', 'lunwen')
                page.select_option('#prepRoute select[data-role="domain"]', 'ehs-expert')
                page.select_option('#prepRoute select[data-role="task"]', 'writing-task')
                before = len(state['saved'])
                page.click('#prepRouteSave')
                for _ in range(30):
                    page.wait_for_timeout(150)
                    if len(state['saved']) > before:
                        break
                page.wait_for_timeout(400)
                after_save = _info(page)
                saved_one = state['saved'][-1] if len(state['saved']) > before else {}
                save_ok = (
                    enabled_info['saveVisible']
                    and any(s['role'] == 'domain' and s['value'] == '' for s in enabled_info['selects'])
                    and saved_one.get('body', {}).get('skills') == ['lunwen', 'ehs-expert', 'writing-task']
                    and after_save['names'] == ['论文与研究报告', '安全环保专家', '写作']
                    and after_save['saveVisible'] is False
                )
                adjusted_screen = OUT / f'{width}x{height}-route-adjusted.png'
                page.screenshot(path=str(adjusted_screen), full_page=False)

                # 再次打开调整，删掉领域再保存。
                page.click('#prepAdjust')
                page.wait_for_timeout(600)
                page.wait_for_selector('#prepRouteSave', timeout=10000)
                page.select_option('#prepRoute select[data-role="domain"]', '')
                before2 = len(state['saved'])
                page.click('#prepRouteSave')
                for _ in range(30):
                    page.wait_for_timeout(150)
                    if len(state['saved']) > before2:
                        break
                page.wait_for_timeout(400)
                removed = _info(page)
                saved_two = state['saved'][-1] if len(state['saved']) > before2 else {}
                remove_ok = (
                    saved_two.get('body', {}).get('skills') == ['lunwen', 'writing-task']
                    and removed['names'] == ['论文与研究报告', '写作']
                )
                removed_screen = OUT / f'{width}x{height}-route-removed.png'
                page.screenshot(path=str(removed_screen), full_page=False)

                # 兜底场景：没有可用文体包时确认卡必须明示沿用默认档案。
                state['kind'] = 'fallback'
                page.evaluate(f"openSession('{SID}')")
                page.wait_for_selector('#prepRoute.on', timeout=30000)
                page.wait_for_timeout(400)
                fallback_info = _info(page)
                fallback_ok = (
                    fallback_info['names'] == []
                    and any('兜底：' in note and '默认写作档案' in note for note in fallback_info['notes'])
                    and any('缺少文体' in note for note in fallback_info['notes'])
                    and any('缺少任务' in note for note in fallback_info['notes'])
                )
                fallback_screen = OUT / f'{width}x{height}-route-fallback.png'
                page.screenshot(path=str(fallback_screen), full_page=False)
                entry['interactions'] = {
                    'enable_open_editor': enabled_info['saveVisible'],
                    'save': save_ok,
                    'remove': remove_ok,
                    'fallback': fallback_ok,
                    'saved_payloads': [item['body'] for item in state['saved']],
                    'screenshots': [
                        str(editor_screen.relative_to(ROOT)),
                        str(adjusted_screen.relative_to(ROOT)),
                        str(removed_screen.relative_to(ROOT)),
                        str(fallback_screen.relative_to(ROOT)),
                    ],
                }
                entry['pass'] = ok and save_ok and remove_ok and fallback_ok
            result['profiles'][f'{width}x{height}'] = entry
            result['pass'] = result['pass'] and entry['pass']
            context.close()
        browser.close()

    result['toggle_count'] = state['toggle']
    result['saved_payloads'] = [item['body'] for item in state['saved']]
    (Path(__file__).resolve().parent / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    lines = [f"{key}: {'PASS' if value['pass'] else 'FAIL'}" for key, value in result['profiles'].items()]
    lines.append('PASS' if result['pass'] else 'FAIL')
    print('\n'.join(lines))
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
