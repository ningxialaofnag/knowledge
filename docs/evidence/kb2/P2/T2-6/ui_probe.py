#!/usr/bin/env python3
"""T2-6 写后换技能确认、历史版本、刷新恢复与写前直接改的浏览器实测。"""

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
SID_MAIN = 'sid-ui-t26-main'
SID_PRE = 'sid-ui-t26-prewrite'
OLD_ROUTE = ['lunwen', 'writing-task']
NEW_ROUTE = ['gongwen', 'ehs-expert', 'writing-task']
ROLE = {
    'gongwen': 'writing',
    'lunwen': 'writing',
    'shige': 'writing',
    'ehs-expert': 'domain',
    'writing-task': 'task',
    'revise-task': 'task',
}
NAME = {
    'gongwen': '公文写作',
    'lunwen': '论文与研究报告',
    'shige': '诗歌写作',
    'ehs-expert': '安全环保专家',
    'writing-task': '写作',
    'revise-task': '修改',
}
OPTIONS = [
    {'id': 'gongwen', 'role': 'writing', 'name': '公文写作', 'enabled': True,
     'summary': '正式公文的通知、请示、报告与函', 'triggers': ['通知', '公文'], 'aliases': ['公文'], 'legacy_id': ''},
    {'id': 'lunwen', 'role': 'writing', 'name': '论文与研究报告', 'enabled': True,
     'summary': '一个硬论点、方法可复现', 'triggers': ['论文', '研究报告'], 'aliases': [], 'legacy_id': ''},
    {'id': 'shige', 'role': 'writing', 'name': '诗歌写作', 'enabled': False,
     'summary': '具体意象与节奏控制', 'triggers': ['诗', '诗歌'], 'aliases': [], 'legacy_id': ''},
    {'id': 'ehs-expert', 'role': 'domain', 'name': '安全环保专家', 'enabled': True,
     'summary': '安全与环保方向的要点和审校清单', 'triggers': ['安全环保'], 'aliases': [], 'legacy_id': ''},
    {'id': 'writing-task', 'role': 'task', 'name': '写作', 'enabled': True,
     'summary': '从需求到成稿的新写任务', 'triggers': ['写一篇', '写一份'], 'aliases': [], 'legacy_id': ''},
]
SKILLS = [
    {'id': row['id'], 'name': row['name'], 'summary': row['summary'], 'triggers': row['triggers'],
     'enabled': row['enabled'], 'kind': row['role']}
    for row in OPTIONS
]


def _plan_for(ids: list[str]) -> dict:
    return {
        'route_version': 'route-v2',
        'skills': [
            {
                'id': skill_id,
                'role': ROLE.get(skill_id, 'writing'),
                'name': NAME.get(skill_id, skill_id),
                'revision': 'r1',
                'digest': 'd1',
                'enabled': True,
                'reason': '用户指定',
                'confidence': 1.0,
                'source': 'user',
            }
            for skill_id in ids
        ],
        'missing': [],
        'unbound': [],
        'conflicts': [],
        'needs_clarification': False,
        'fallback': {'used': False, 'role': 'writing', 'reason': ''},
        'tools_needed': [],
        'source': 'user',
        'path': 'manual',
        'confidence': 0.9,
        'model': {'status': 'not_called'},
    }


def _output():
    return {
        'key': 'docx',
        'label': '定稿（Word）',
        'name': '知识中枢企业版_定稿.docx',
        'kind': 'docx',
        'artifact_id': 'art-old-t26',
        'path': '/vol2/1000/输出文件/旧版定稿.docx',
    }


def _version(version: int, reason: str, plan: dict, *, text: str) -> dict:
    return {
        'version': version,
        'created_at': '2026-12-24 20:30:00',
        'archived_at': '2026-12-24 20:40:00',
        'archived_reason': reason,
        'status': 'completed',
        'route_version': 'route-v2',
        'route_plan': plan,
        'skills': [item['id'] for item in plan['skills']],
        'skill_names': [item['name'] for item in plan['skills']],
        'requested_skills': [item['id'] for item in plan['skills']],
        'case_id': f'case-old-v{version}',
        'outputs': [_output()],
        'body_excerpt': text[:240],
        'body_chars': len(text),
    }


def _view(state: dict) -> dict:
    plan = state.get('route_plan')
    switch = state.get('switch')
    if isinstance(switch, dict) and switch.get('status') == 'pending':
        to_ids = [str(item or '') for item in switch.get('to_skills') or []]
        switch = {
            'status': 'pending',
            'asked_at': switch.get('asked_at') or '2026-12-24 21:00:00',
            'from_version': int(state.get('version_no') or 1),
            'from_skills': list(state.get('skills') or []),
            'from_skill_names': [NAME.get(item, item) for item in state.get('skills') or []],
            'to_skills': to_ids,
            'to_skill_names': [NAME.get(item, item) for item in to_ids],
            'route_version': 'route-v2',
            'message': '这篇稿已有正文，换技能前请确认：按新包重写，或保留已写继续。旧版本会保留。',
            'actions': [
                {'id': 'rewrite', 'label': '按新包重写'},
                {'id': 'keep', 'label': '保留已写继续'},
                {'id': 'cancel', 'label': '取消'},
            ],
        }
    else:
        switch = None
    return {
        'status': state.get('status') or '',
        'round': 3,
        'min_rounds': 2,
        'max_rounds': 5,
        'plan_ready': state.get('status') == 'awaiting_confirm',
        'prep_id': state.get('prep_id') or 'prep-ui-t26',
        'task_type': 'write',
        'need_brief': {},
        'route_plan': plan,
        'skills': list(state.get('skills') or []),
        'requested_skills': list(state.get('requested_skills') or []),
        'route_version': 'route-v2',
        'body_written': bool(state.get('body_written')),
        'version_no': int(state.get('version_no') or 1),
        'versions': list(state.get('versions') or []),
        'switch': switch,
    }


def _main_state() -> dict:
    old_plan = _plan_for(['gongwen', 'ehs-expert', 'writing-task'])
    return {
        'prep_id': 'prep-ui-t26',
        'status': 'completed',
        'body_written': True,
        'version_no': 2,
        'skill': 'lunwen',
        'profile_id': 'promo',
        'skills': list(OLD_ROUTE),
        'requested_skills': list(OLD_ROUTE),
        'route_plan': _plan_for(OLD_ROUTE),
        'route_version': 'route-v2',
        'versions': [
            _version(1, 'switch_rewrite', old_plan, text='上一版旧稿正文：知识中枢企业版让企业知识能被找到、被用上。' * 4)
        ],
        'switch': None,
        'messages': [
            {'role': 'user', 'content': '写一份给客户看的企业版介绍'},
            {'role': 'assistant', 'content': '已生成第 2 版，旧版本保留。'},
        ],
    }


def _pre_state() -> dict:
    return {
        'prep_id': 'prep-ui-t26-pre',
        'status': 'awaiting_confirm',
        'body_written': False,
        'version_no': 1,
        'skill': 'lunwen',
        'profile_id': 'promo',
        'skills': list(OLD_ROUTE),
        'requested_skills': list(OLD_ROUTE),
        'route_plan': _plan_for(OLD_ROUTE),
        'route_version': 'route-v2',
        'versions': [],
        'switch': None,
        'messages': [
            {'role': 'user', 'content': '写一份通知'},
            {'role': 'assistant', 'content': '写作方案已备好。'},
        ],
    }


STATES: dict[str, dict] = {}


def _history(sid: str) -> dict:
    state = STATES[sid]
    return {
        'ok': True,
        'session': {'id': sid, 'uuid': sid, 'title': 'T2-6 换技能实测', 'workspace_uuid': 'ws-1', 'meta': {}},
        'messages': state.get('messages') or [],
        'prep': _view(state),
        'pipeline': None,
        'outputs': [],
    }


def _json(route, payload: dict, status: int = 200):
    route.fulfill(status=status, content_type='application/json', body=json.dumps(payload, ensure_ascii=False))


def _info(page):
    return page.evaluate(
        """() => {
        const box = document.querySelector('#switchBox');
        const bar = document.querySelector('#prepBar');
        const visible = !!(box && box.classList.contains('on'));
        const off = [];
        if (visible) {
          for (const el of box.querySelectorAll('*')) {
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
          boxVisible: visible,
          boxText: visible ? box.innerText.slice(0, 1600) : '',
          buttons: visible ? [...box.querySelectorAll('[data-switch]')].map(el => el.dataset.switch) : [],
          historyCards: visible ? box.querySelectorAll('.sw-ver').length : 0,
          oldLinks: visible ? box.querySelectorAll('.sw-ver-out a').length : 0,
          barOn: !!(bar && bar.classList.contains('on')),
          barText: bar ? bar.innerText.trim().slice(0, 400) : '',
          skillBarText: (document.querySelector('#skillBar') || {}).innerText || '',
          routeText: (document.querySelector('#prepRoute') || {}).innerText || '',
          prepStatus: typeof PREP !== 'undefined' && PREP ? PREP.status : '',
          prepVersion: typeof PREP !== 'undefined' && PREP ? PREP.version_no : 0,
          prepSwitch: typeof PREP !== 'undefined' && PREP && PREP.switch ? PREP.switch.status : '',
          overflow: document.documentElement.scrollWidth - innerWidth,
          bodyOverflow: document.body.scrollWidth - innerWidth,
          off,
          viewport: {w: innerWidth, h: innerHeight},
        };
        }"""
    )


def _open(page, sid: str):
    page.evaluate(f"openSession('{sid}')")
    page.wait_for_function(
        "typeof PREP !== 'undefined' && PREP && PREP.prep_id",
        timeout=30000,
    )
    page.wait_for_timeout(250)


def _apply_new_skills(page):
    page.click('#skillBtn')
    page.wait_for_selector('#skillPanel.show', timeout=10000)
    page.wait_for_function(
        "Array.isArray(SKILL_OPTIONS) && SKILL_OPTIONS.some(o => o.id === 'gongwen')",
        timeout=30000,
    )
    page.wait_for_timeout(200)
    page.click('#skList [data-pick="gongwen"]')
    page.wait_for_timeout(100)
    page.click('#skList [data-pick="ehs-expert"]')
    page.wait_for_timeout(100)
    page.click('#skApply')
    page.wait_for_function(
        "!document.querySelector('#skillPanel').classList.contains('show')",
        timeout=10000,
    )
    page.wait_for_timeout(300)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    result: dict = {'profiles': {}, 'interactions': {}, 'pass': True, 'captures': {}}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path='/usr/bin/chromium',
            args=['--no-sandbox', '--disable-dev-shm-usage'],
        )
        for width, height, label in PROFILES:
            STATES.clear()
            STATES[SID_MAIN] = _main_state()
            STATES[SID_PRE] = _pre_state()
            captures: dict = {'switch': [], 'decide': [], 'stream': []}
            case = {
                'label': label, 'width': width, 'height': height,
                'checks': {}, 'errors': [],
            }
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            errors: list[str] = []
            page.on('console', lambda m: errors.append(m.text[:200]) if m.type == 'error' else None)
            page.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:200]))

            page.route('**/api/skills*', lambda route: _json(route, {'ok': True, 'skills': SKILLS}))
            page.route('**/api/chat/prep/route/options*', lambda route: _json(route, {'ok': True, 'options': OPTIONS}))
            page.route('**/api/chat/prep/switch/decide*', lambda route: _switch_decide(route, captures))
            page.route('**/api/chat/prep/switch*', lambda route: _switch_request(route, captures))
            page.route('**/api/chat/stream*', lambda route: _stream(route, captures))
            page.route('**/api/chat/history*', lambda route: _json(
                route, _history(parse_qs(urlparse(route.request.url).query).get('session_id', [''])[0])
            ))
            page.route('**/api/chat/sessions*', lambda route: _json(
                route,
                {'ok': True, 'sessions': [
                    {'id': SID_MAIN, 'title': 'T2-6 换技能实测', 'updated_at': 1766570000, 'channel': 'web'},
                    {'id': SID_PRE, 'title': 'T2-6 写前直接改', 'updated_at': 1766570000, 'channel': 'web'},
                ]},
            ))
            page.route('**/api/chat/models*', lambda route: _json(
                route, {'ok': True, 'models': [], 'default_model_uuid': '', 'session_model_uuid': ''}
            ))
            page.route('**/api/agent/materials*', lambda route: _json(route, {'ok': True, 'items': []}))

            page.goto(BASE + '/writing?embed=1', wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function(
                "Array.isArray(SKILL_OPTIONS) && SKILL_OPTIONS.length > 0", timeout=30000
            )

            _open(page, SID_MAIN)
            opened = _info(page)
            case['checks']['initial_written_ui'] = bool(
                opened['barOn'] and '第 2 版已生成' in opened['barText']
                and opened['boxVisible'] is False
            )

            # 历史版本：旧正文与旧产物可见。
            page.click('#prepHistory')
            page.wait_for_selector('#switchBox.on', timeout=10000)
            page.wait_for_timeout(200)
            history = _info(page)
            case['checks']['history_list'] = bool(
                history['boxVisible'] and history['historyCards'] == 1
                and history['oldLinks'] >= 1 and '第 1 版' in history['boxText']
                and '公文写作' in history['boxText']
            )
            page.screenshot(path=str(OUT / f'{width}x{height}-history.png'), full_page=False)
            page.click('#prepHistory')
            page.wait_for_timeout(150)

            # 选择新技能 -> 后端登记待确认，页面给出“重写/保留/取消”。
            _apply_new_skills(page)
            page.wait_for_selector('#switchBox.on', timeout=10000)
            page.wait_for_timeout(200)
            prompt = _info(page)
            case['checks']['switch_prompt'] = bool(
                prompt['boxVisible']
                and prompt['buttons'] == ['rewrite', 'keep', 'cancel']
                and '按新包重写' in prompt['boxText']
                and '保留已写继续' in prompt['boxText']
                and '第 2 版' in prompt['boxText']
                and '公文写作' in prompt['boxText']
                and '安全环保专家' in prompt['boxText']
                and prompt['overflow'] <= 1 and prompt['bodyOverflow'] <= 1
                and not prompt['off']
            )
            page.screenshot(path=str(OUT / f'{width}x{height}-switch-prompt.png'), full_page=False)

            # 刷新恢复：待确认切换与旧版本仍在。
            page.reload(wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("typeof openSession === 'function'", timeout=30000)
            page.wait_for_function("Array.isArray(SKILL_OPTIONS) && SKILL_OPTIONS.length > 0", timeout=30000)
            _open(page, SID_MAIN)
            page.wait_for_selector('#switchBox.on', timeout=10000)
            page.wait_for_timeout(200)
            refreshed = _info(page)
            case['checks']['refresh_restores_switch'] = bool(
                refreshed['boxVisible'] and '第 2 版' in refreshed['boxText']
                and refreshed['buttons'] == ['rewrite', 'keep', 'cancel']
            )

            if (width, height) == (390, 844):
                page.evaluate("document.querySelector('#newBtn').click()")
                page.wait_for_timeout(200)
                reset = _info(page)
                case['checks']['new_conversation_resets'] = bool(
                    reset['boxVisible'] is False and reset['prepStatus'] == ''
                )
                _open(page, SID_MAIN)
                page.wait_for_selector('#switchBox.on', timeout=10000)
                page.wait_for_timeout(200)

            # 取消：回到原技能、原路线，不触发写作。
            page.click('#switchBox [data-switch="cancel"]')
            page.wait_for_function(
                "!document.querySelector('#switchBox').classList.contains('on')",
                timeout=10000,
            )
            page.wait_for_timeout(200)
            cancelled = _info(page)
            case['checks']['cancel_restores'] = bool(
                cancelled['boxVisible'] is False
                and cancelled['prepStatus'] == 'completed'
                and '论文与研究报告' in cancelled['skillBarText']
            )

            # 写前（无正文）直接改：不弹重写/保留确认，直接换到新路线。
            _open(page, SID_PRE)
            page.wait_for_function(
                "PREP && PREP.status === 'awaiting_confirm'", timeout=10000
            )
            page.wait_for_timeout(200)
            pre_open = _info(page)
            case['checks']['prewrite_before'] = bool(
                pre_open['boxVisible'] is False and '写作方案已备好' in pre_open['barText']
            )
            _apply_new_skills(page)
            page.wait_for_function(
                "PREP && PREP.route_plan && PREP.route_plan.skills.some(s => s.id === 'gongwen')",
                timeout=10000,
            )
            page.wait_for_timeout(250)
            pre_after = _info(page)
            case['checks']['prewrite_direct_change'] = bool(
                pre_after['boxVisible'] is False
                and pre_after['prepStatus'] == 'awaiting_confirm'
                and '公文写作' in pre_after['routeText']
                and '安全环保专家' in pre_after['routeText']
            )
            if (width, height) == (390, 844):
                page.screenshot(path=str(OUT / f'{width}x{height}-prewrite-direct.png'), full_page=False)

            # 按新包重写（390/1440）：一键确认后自动进入确认写作，旧版本仍保留。
            if (width, height) in ((390, 844), (1440, 900)):
                _open(page, SID_MAIN)
                page.wait_for_timeout(200)
                _apply_new_skills(page)
                page.wait_for_selector('#switchBox.on', timeout=10000)
                page.click('#switchBox [data-switch="rewrite"]')
                page.wait_for_timeout(1000)
                page.wait_for_function(
                    "captures => true", timeout=10000
                )
                page.wait_for_timeout(500)
                after_action = _info(page)
                last_stream = captures['stream'][-1]['body'] if captures['stream'] else {}
                last_decide = captures['decide'][-1]['body'] if captures['decide'] else {}
                case['checks']['rewrite_autostart'] = bool(
                    last_decide.get('action') == 'rewrite'
                    and last_stream.get('prep_action') == 'confirm'
                    and last_stream.get('text') == '按新包重写'
                    and '第 3 版已生成' in after_action['barText']
                )

            # 保留已写继续（1440）：同样一键确认，但标签与请求体是“保留已写继续”。
            if (width, height) == (1440, 900):
                STATES[SID_MAIN] = _main_state()
                captures['switch'].clear(); captures['decide'].clear(); captures['stream'].clear()
                _open(page, SID_MAIN)
                page.wait_for_timeout(200)
                _apply_new_skills(page)
                page.wait_for_selector('#switchBox.on', timeout=10000)
                page.click('#switchBox [data-switch="keep"]')
                page.wait_for_timeout(1000)
                page.wait_for_timeout(500)
                last_stream = captures['stream'][-1]['body'] if captures['stream'] else {}
                last_decide = captures['decide'][-1]['body'] if captures['decide'] else {}
                case['checks']['keep_autostart'] = bool(
                    last_decide.get('action') == 'keep'
                    and last_stream.get('prep_action') == 'confirm'
                    and last_stream.get('text') == '保留已写继续'
                )

            case['overflow_final'] = _info(page)['overflow']
            case['errors'] = errors
            case['pass'] = bool(all(case['checks'].values()) and not errors)
            result['profiles'][str(width)] = case
            result['interactions'][str(width)] = {
                'switch_posts': len(captures['switch']),
                'decide_posts': len(captures['decide']),
                'stream_posts': len(captures['stream']),
            }
            context.close()
            if not case['pass']:
                result['pass'] = False

        browser.close()
    (Path(__file__).resolve().parent / 'ui-probe.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    lines = [f'T2-6 UI 探针：{"PASS" if result["pass"] else "FAIL"}']
    for width, case in result['profiles'].items():
        failed = [name for name, ok in case['checks'].items() if not ok]
        lines.append(
            f'{width}: {"PASS" if case["pass"] else "FAIL"} '
            f'checks={len(case["checks"])} errors={len(case["errors"])}'
            + (f' failed={failed}' if failed else '')
        )
    text = '\n'.join(lines) + '\n'
    (Path(__file__).resolve().parent / 'ui-probe.txt').write_text(text, encoding='utf-8')
    print(text)
    return 0 if result['pass'] else 1


def _switch_request(route, captures: dict):
    body = route.request.post_data_json or {}
    sid = str(body.get('session_id') or '')
    wanted = [str(item) for item in (body.get('skills') or [])]
    captures['switch'].append({'url': route.request.url, 'body': body})
    state = STATES.get(sid)
    if state is None:
        _json(route, {'ok': False, 'error': '会话不存在'}, 404)
        return
    if state.get('body_written'):
        state['switch'] = {
            'status': 'pending',
            'asked_at': '2026-12-24 21:00:00',
            'to_skills': wanted,
        }
    else:
        state['route_plan'] = _plan_for(wanted)
        state['skills'] = wanted
        state['requested_skills'] = wanted
        state['skill'] = wanted[0] if wanted else ''
        state['switch'] = None
    _json(route, {'ok': True, 'prep': _view(state)})


def _switch_decide(route, captures: dict):
    body = route.request.post_data_json or {}
    sid = str(body.get('session_id') or '')
    action = str(body.get('action') or '')
    captures['decide'].append({'url': route.request.url, 'body': body})
    state = STATES.get(sid)
    if state is None or not isinstance(state.get('switch'), dict):
        _json(route, {'ok': False, 'error': '没有待确认的技能切换'}, 400)
        return
    if action == 'cancel':
        state['switch'] = None
        _json(route, {'ok': True, 'prep': _view(state), 'start': False})
        return
    if action not in ('rewrite', 'keep'):
        _json(route, {'ok': False, 'error': 'action 无效'}, 400)
        return
    target = [str(item) for item in (state['switch'].get('to_skills') or [])]
    old_plan = state.get('route_plan') or _plan_for(list(state.get('skills') or []))
    versions = list(state.get('versions') or [])
    versions.append(_version(
        int(state.get('version_no') or 1),
        'switch_rewrite' if action == 'rewrite' else 'switch_keep',
        old_plan,
        text='当前版旧稿正文：知识中枢企业版让知识能被找到、被用上。' * 4,
    ))
    state['versions'] = versions
    state['version_no'] = int(state.get('version_no') or 1) + 1
    state['status'] = 'awaiting_confirm'
    state['body_written'] = False
    state['route_plan'] = _plan_for(target)
    state['skills'] = target
    state['requested_skills'] = target
    state['skill'] = target[0] if target else ''
    state['switch'] = None
    state['prep_id'] = 'prep-ui-t26-v' + str(state['version_no'])
    _json(route, {'ok': True, 'prep': _view(state), 'start': True})


def _stream_events(prep: dict) -> str:
    events = [
        {'type': 'writing_prep', 'prep': prep},
        {'type': 'text', 'text': '新版正文已完成。'},
        {'type': 'writing_prep', 'prep': prep},
        {'type': 'run_end', 'run_id': 'run-ui', 'status': 'completed',
         'reason': '', 'steps': 1, 'elapsed_ms': 1},
    ]
    return ''.join(
        'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n' for event in events
    )


def _stream(route, captures: dict):
    body = route.request.post_data_json or {}
    captures['stream'].append({'url': route.request.url, 'body': body})
    sid = str(body.get('session_id') or '')
    state = STATES.get(sid)
    if state is None:
        _json(route, {'ok': False, 'error': '会话不存在'}, 404)
        return
    writing = dict(state)
    writing['status'] = 'writing'
    writing['body_written'] = False
    event_writing = _view(writing)
    completed = dict(state)
    completed['status'] = 'completed'
    completed['body_written'] = True
    completed['last_body'] = '新版正文已完成。'
    completed['messages'] = list(state.get('messages') or []) + [
        {'role': 'user', 'content': str(body.get('text') or '')},
        {'role': 'assistant', 'content': '新版正文已完成。'},
    ]
    # 用同一个 prep 状态模拟前后两个 SSE 快照；最后补正文状态。
    state['status'] = 'completed'
    state['body_written'] = True
    state['messages'] = completed['messages']
    final = _view(state)
    events = [
        {'type': 'writing_prep', 'prep': event_writing},
        {'type': 'text', 'text': '新版正文已完成。'},
        {'type': 'writing_prep', 'prep': final},
        {'type': 'run_end', 'run_id': 'run-ui', 'status': 'completed',
         'reason': '', 'steps': 1, 'elapsed_ms': 1},
    ]
    payload = ''.join(
        'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n' for event in events
    )
    route.fulfill(status=200, content_type='text/event-stream', body=payload)


if __name__ == '__main__':
    raise SystemExit(main())
