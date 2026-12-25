#!/usr/bin/env python3
"""智能写作第二轮（22D/22F）页面验收：5 档宽度、独立/嵌入、空态/对话态/完成态。

用 Playwright 打开 /writing 与 /writing?embed=1，API 用固定测试桩（不调真实模型，
不写生产会话），检查：

- 空态去掉大标题和卡片墙，仍保留 6 个可点击示例与输入条；
- 写作页 A1–A8 流水线在 5 档宽度和独立/嵌入下均显示、无横向溢出；
- 进行中显示当前角色，完成后显示 8/8；输出物清单可下载、刷新/重开恢复；
- 真实发送路径（fetch SSE 桩）能把流水线与输出物写进页面。

运行环境：rag-stack/venv/bin/python（该 venv 已安装 playwright）。

用法：
  rag-stack/venv/bin/python tools/ui/check_writing_round2.py \
      --url http://127.0.0.1:18765 --out /tmp/kb-22-ui-shots
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

try:
    from playwright.sync_api import sync_playwright
except Exception as exc:  # noqa: BLE001
    print('缺少 playwright：请用 rag-stack/venv/bin/python 运行')
    raise SystemExit(2) from exc

ROOT = Path(__file__).resolve().parents[2]
PROFILES = [(1440, 900), (1024, 768), (768, 1024), (390, 844), (320, 844)]
SETTINGS_SELECTOR = '.side-foot a[href*="page=settings"]'

ROLE_DATA = [
    ('A1', 'interview', '需求访谈官', '访谈'),
    ('A2', 'plan', '方案架构师', '方案'),
    ('A3', 'evidence', '证据资料官', '证据'),
    ('A4', 'draft', '起草', '起草'),
    ('A5', 'initial', '结构审', '结构审'),
    ('A6', 'detailed', '事实审', '事实审'),
    ('A7', 'revise', '修订润色', '修订'),
    ('A8', 'final', '终审', '终审'),
]


def _pipeline(status: str, states: dict[str, str], outputs: list[dict[str, Any]] | None = None):
    roles = []
    for stage, role, label, short in ROLE_DATA:
        roles.append(
            {
                'id': stage,
                'role': role,
                'label': label,
                'short': short,
                'state': states.get(role, 'pending'),
                'round': 1 if role in ('draft', 'initial', 'detailed', 'revise', 'final') else 0,
                'elapsed_ms': None,
                'error': '',
            }
        )
    return {
        'version': 1,
        'status': status,
        'round': 1 if status in ('writing', 'completed') else 0,
        'started_at': '2026-12-21 10:00:00',
        'updated_at': '2026-12-21 10:01:00',
        'roles': roles,
        'outputs': outputs or [],
        'case_id': 'ui-case-1',
    }


OUTPUTS = [
    {
        'key': 'docx',
        'label': '定稿（Word）',
        'name': '冬季安全生产培训通知_定稿.docx',
        'kind': 'docx',
        'artifact_id': 'art-ui-docx',
        'path': '/tmp/冬季安全生产培训通知_定稿.docx',
        'size': 38905,
    },
    {
        'key': 'audit_xlsx',
        'label': '合规差异核查表（Excel）',
        'name': '合规差异核查表.xlsx',
        'kind': 'xlsx',
        'artifact_id': 'art-ui-xlsx',
        'path': '/tmp/合规差异核查表.xlsx',
        'size': 5492,
    },
    {
        'key': 'pending_md',
        'label': '待人工确认清单（Markdown）',
        'name': '待人工确认疑点清单.md',
        'kind': 'md',
        'artifact_id': 'art-ui-pending',
        'path': '/tmp/待人工确认疑点清单.md',
        'size': 575,
    },
    {
        'key': 'materials_md',
        'label': '素材索引清单（Markdown）',
        'name': '素材索引清单.md',
        'kind': 'md',
        'artifact_id': 'art-ui-materials',
        'path': '/tmp/素材索引清单.md',
        'size': 3434,
    },
    {
        'key': 'history_md',
        'label': '修订历史（Markdown）',
        'name': '修订历史.md',
        'kind': 'md',
        'artifact_id': 'art-ui-history',
        'path': '/tmp/修订历史.md',
        'size': 5987,
    },
]

PIPELINE_ACTIVE = _pipeline(
    'writing',
    {
        'interview': 'completed',
        'plan': 'completed',
        'evidence': 'completed',
        'draft': 'completed',
        'initial': 'running',
        'detailed': 'running',
    },
)
PIPELINE_PREP = _pipeline(
    'prepping',
    {'interview': 'waiting'},
)
PIPELINE_CONFIRM = _pipeline(
    'awaiting_confirm',
    {'interview': 'completed', 'plan': 'completed', 'evidence': 'completed'},
)
PIPELINE_DONE = _pipeline(
    'completed',
    {role: 'completed' for _stage, role, _label, _short in ROLE_DATA},
    OUTPUTS,
)
PIPELINE_FAST = _pipeline(
    'completed',
    {
        'interview': 'completed',
        'plan': 'completed',
        'evidence': 'completed',
        'draft': 'completed',
        'initial': 'skipped',
        'detailed': 'skipped',
        'revise': 'skipped',
        'final': 'completed',
    },
    OUTPUTS,
)
PIPELINE_FAST['fast'] = True
FAIL_OUTPUTS = [
    {
        'key': 'notice',
        'label': '未通过说明（Markdown）',
        'name': '未通过说明.md',
        'kind': 'md',
        'artifact_id': 'art-ui-fail-notice',
        'path': '/tmp/未通过说明.md',
        'size': 8612,
    },
    {
        'key': 'draft',
        'label': '未通过稿（Markdown）',
        'name': '未通过稿.md',
        'kind': 'md',
        'artifact_id': 'art-ui-fail-draft',
        'path': '/tmp/未通过稿.md',
        'size': 2710,
    },
    {
        'key': 'audit_xlsx',
        'label': '合规差异核查表（Excel）',
        'name': '合规差异核查表.xlsx',
        'kind': 'xlsx',
        'artifact_id': 'art-ui-fail-xlsx',
        'path': '/tmp/合规差异核查表.xlsx',
        'size': 5492,
    },
]
PIPELINE_FAILED = _pipeline(
    'failed',
    {role: 'completed' for _stage, role, _label, _short in ROLE_DATA},
    FAIL_OUTPUTS,
)

MESSAGES_PREP = [
    {'role': 'user', 'content': '以华东公司名义写一份冬季安全生产培训通知。'},
    {'role': 'assistant', 'content': '第 1 轮：这份通知主要发给哪些单位？培训时间和地点定了吗？'},
]
MESSAGES_CONFIRM = [
    {'role': 'user', 'content': '以华东公司名义写一份冬季安全生产培训通知。'},
    {'role': 'assistant', 'content': '第 1 轮：这份通知主要发给哪些单位？培训时间和地点定了吗？'},
    {'role': 'user', 'content': '各部门，12月22日上午9点，三楼会议室。'},
    {'role': 'assistant', 'content': '方案和证据资料已备好，请确认后开始写作。'},
]
MESSAGES_ACTIVE = [
    {'role': 'user', 'content': '以华东公司名义写一份冬季安全生产培训通知。'},
    {'role': 'assistant', 'content': '方案已确认，正在完成结构审与事实审；通过后进入修订和终审。'},
]
MESSAGES_DONE = [
    {'role': 'user', 'content': '以华东公司名义写一份冬季安全生产培训通知。'},
    {
        'role': 'assistant',
        'content': '《华东公司关于举办2026年冬季安全生产培训的通知》已通过终审。定稿和核查表见下方输出物。',
    },
]
MESSAGES_FAST = [
    {'role': 'user', 'content': '给客户写一份知识中枢企业版对外介绍，清楚说明是什么、能带来什么。'},
    {
        'role': 'assistant',
        'content': '《知识中枢企业版介绍》已通过独立终审。短稿快速通道完成，定稿见下方输出物。',
    },
]
MESSAGES_FAILED = [
    {'role': 'user', 'content': '以华东公司名义写一份冬季安全生产培训通知。'},
    {
        'role': 'assistant',
        'content': '两轮审查后仍有高风险项未闭环，本次终审未通过；未通过说明和核查表见下方，本包不是定稿。',
    },
]


def _new_page(browser, base: str, width: int, height: int, *, embed: bool, state: str):
    context = browser.new_context(
        viewport={'width': width, 'height': height}, device_scale_factor=1
    )
    page = context.new_page()
    errors: list[str] = []
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    sessions = [] if state == 'empty' else [
        {
            'id': 'ui-writing-test',
            # 真实会话标题经常是用户原话（30 字左右）。用长标题巡检顶栏，
            # 防止手机 320/390 顶栏把页面撑出横向滚动。
            'title': '请根据我的跟 DSH 的对话，就今天的对话，帮我总结一下咱们这个知识中枢企业版',
            'kind': 'writing',
            'source': 'web',
            'created_at': 1797818400,
            'updated_at': 1797819000,
        }
    ]
    prep_status = {
        'prep': 'interviewing',
        'confirm': 'awaiting_confirm',
        'active': 'writing',
        'done': 'completed',
        'fast': 'completed',
        'failed': 'completed',
    }.get(state, 'completed')
    message_map = {
        'prep': MESSAGES_PREP,
        'confirm': MESSAGES_CONFIRM,
        'active': MESSAGES_ACTIVE,
        'done': MESSAGES_DONE,
        'fast': MESSAGES_FAST,
        'failed': MESSAGES_FAILED,
    }
    pipeline_map = {
        'prep': PIPELINE_PREP,
        'confirm': PIPELINE_CONFIRM,
        'active': PIPELINE_ACTIVE,
        'done': PIPELINE_DONE,
        'fast': PIPELINE_FAST,
        'failed': PIPELINE_FAILED,
    }
    outputs = {'done': OUTPUTS, 'fast': OUTPUTS, 'failed': FAIL_OUTPUTS}.get(state, [])
    history = {
        'ok': True,
        'session': {
            'id': 'ui-writing-test',
            'title': '请根据我的跟 DSH 的对话，就今天的对话，帮我总结一下咱们这个知识中枢企业版',
            'kind': 'writing',
            'source': 'web',
            'meta': {},
        },
        'messages': message_map.get(state, MESSAGES_DONE),
        'prep': {
            'status': prep_status,
            'round': 1 if state == 'prep' else 2,
            'min_rounds': 1,
            'max_rounds': 3,
            'plan_ready': state == 'confirm',
            'prep_id': 'ui-prep',
        },
        'pipeline': pipeline_map.get(state, PIPELINE_DONE),
        'outputs': outputs,
    }

    def json_route(body: dict[str, Any]):
        return lambda route, request: route.fulfill(
            status=200, content_type='application/json', body=json.dumps(body, ensure_ascii=False)
        )

    page.route('**/api/chat/sessions*', json_route({'ok': True, 'sessions': sessions}))
    page.route('**/api/chat/history*', json_route(history))
    page.route(
        '**/api/chat/models*',
        json_route(
            {
                'ok': True,
                'models': [
                    {
                        'uuid': 'ui-model-1',
                        'name': '测试模型',
                        'provider_name': '本地测试',
                        'abilities': ['func_call'],
                    }
                ],
                'default_model_uuid': 'ui-model-1',
                'session_model_uuid': '',
            }
        ),
    )
    page.route(
        '**/api/skills*',
        json_route(
            {
                'ok': True,
                'skills': [
                    {'id': 'grilling', 'name': 'Grill Me 需求访谈', 'summary': '写前把需求问清楚'},
                    {'id': 'gongwen', 'name': '公文写作', 'summary': '按公文口径成稿'},
                ],
            }
        ),
    )
    page.route('**/api/model/status*', json_route({'configured': True, 'connected': True}))
    page.route('**/api/stats*', json_route({'workdocs': 3}))
    page.route(
        '**/api/ingest/progress*',
        json_route({'pending': 0, 'processing': 0, 'compile': {'backlog': 0}}),
    )
    path = '/writing?embed=1' if embed else '/writing'
    page.goto(base + path, wait_until='domcontentloaded', timeout=45000)
    page.wait_for_timeout(700)
    return context, page, errors


def _probe(page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
          const q = s => document.querySelector(s);
          const vis = e => !!e && e.getClientRects().length > 0
            && getComputedStyle(e).visibility !== 'hidden'
            && getComputedStyle(e).display !== 'none';
          const rect = e => { if (!e) return null; const r = e.getBoundingClientRect();
            return {left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top),
                    bottom: Math.round(r.bottom), width: Math.round(r.width), height: Math.round(r.height)}; };
          const dock = q('#flowDock'), comp = q('#composer'), msgs = q('#msgs');
          const stepEls = [...document.querySelectorAll('#flowDock .pf-step')];
          const outEls = [...document.querySelectorAll('#outputsPanel .ot-item')];
          return {
            heroVisible: vis(q('#welcome')),
            welcomeTitle: (q('#welcome h1') || {}).textContent || '',
            qcards: document.querySelectorAll('#welcome .qcard').length,
            emptyDockHidden: !vis(dock) || !dock || dock.hidden,
            dockHidden: !vis(dock) || !dock || dock.hidden,
            pipelineSteps: stepEls.length,
            pipelineStates: stepEls.map(el => el.dataset.state),
            currentSteps: stepEls.filter(el => el.getAttribute('aria-current') === 'step').map(el => el.dataset.role),
            pipelineSummary: (q('#pfSummary') || {}).textContent || '',
            outputsHidden: !vis(q('#outputsPanel')),
            outputLinks: outEls.length,
            outputHrefs: outEls.map(a => a.getAttribute('href') || ''),
            inputVisible: vis(q('#input')),
            sendVisible: vis(q('#sendBtn')),
            composerVisible: vis(comp),
            msgsHeight: msgs ? Math.round(msgs.getBoundingClientRect().height) : 0,
            flowDockRect: rect(dock),
            composerRect: rect(comp),
            overflow: document.documentElement.scrollWidth - window.innerWidth,
            bodyOverflow: document.body.scrollWidth - window.innerWidth,
            embedded: document.documentElement.classList.contains('embed'),
            sideVisible: vis(q('#side')),
            sideToggleVisible: vis(q('#sideToggle')),
            settingsVisible: vis(q('.side-foot a[href*="page=settings"]')),
            newBtnVisible: vis(q('#newBtn')),
            menuBtnVisible: vis(q('#menuBtn')),
            prepBarVisible: vis(q('#prepBar')),
            prepAcceptVisible: vis(q('#prepAccept')),
            prepConfirmVisible: vis(q('#prepConfirm')),
          };
        }"""
    )


def _open_settings_drawer(page, width: int, state: dict[str, Any], failures: list[str], name: str):
    # Standalone mobile hides the sidebar as a drawer; open it once for the settings entry check.
    if state['embedded'] or width > 900:
        return
    if not state['sideVisible']:
        page.locator('#menuBtn').click()
        page.wait_for_timeout(300)
        drawer = _probe(page)
        if not drawer['settingsVisible']:
            failures.append(f'{name}: 打开历史抽屉后看不到设置入口')
        page.keyboard.press('Escape')
        page.wait_for_timeout(250)


def _check_state(state: dict[str, Any], state_name: str, mode: str, width: int) -> list[str]:
    failures: list[str] = []
    name = f'{mode}-{width}-{state_name}'
    if state['overflow'] > 1.5 or state['bodyOverflow'] > 1.5:
        failures.append(f'{name}: 横向溢出 {state["overflow"]}/{state["bodyOverflow"]}')
    if not state['inputVisible'] or not state['sendVisible'] or not state['composerVisible']:
        failures.append(f'{name}: 输入条/发送按钮不可见')
    if state_name == 'empty':
        if not state['heroVisible']:
            failures.append(f'{name}: 空态没有显示')
        if '直接说' not in state['welcomeTitle']:
            failures.append(f'{name}: 空态标题不对')
        if state['qcards'] != 6:
            failures.append(f'{name}: 示例条数应为 6，实际 {state["qcards"]}')
        if not state['emptyDockHidden']:
            failures.append(f'{name}: 空态不应显示流水线')
        return failures
    expected_steps = 5 if state_name == 'fast' else 8
    if state['pipelineSteps'] != expected_steps:
        failures.append(
            f'{name}: 流水线应显示 {expected_steps} 个角色（实际 {state["pipelineSteps"]}）'
        )
    if state['dockHidden']:
        failures.append(f'{name}: 对话态流水线被隐藏')
    if state['flowDockRect'] and state['composerRect']:
        if state['flowDockRect']['bottom'] > state['composerRect']['top'] + 2:
            failures.append(f'{name}: 流水线压住输入条')
    if state_name == 'prep':
        if state['currentSteps'] != ['interview']:
            failures.append(f'{name}: 写前当前步应为 A1 访谈，实际 {state["currentSteps"]}')
        if '等你回答' not in state['pipelineSummary']:
            failures.append(f'{name}: 写前摘要不对：{state["pipelineSummary"]!r}')
        if not state['outputsHidden']:
            failures.append(f'{name}: 写前不应显示输出物')
        if not state['prepBarVisible']:
            failures.append(f'{name}: 写前轮次条未显示')
        if not state['prepAcceptVisible']:
            failures.append(f'{name}: 访谈中应显示“按推荐”按钮')
        if state['prepConfirmVisible']:
            failures.append(f'{name}: 访谈未完成时不应出现确认并开始写作按钮')
    elif state_name == 'confirm':
        if state['pipelineSummary'] != '方案已备好 · 等你确认':
            failures.append(f'{name}: 方案待确认摘要不对：{state["pipelineSummary"]!r}')
        if not state['prepBarVisible'] or not state['prepConfirmVisible']:
            failures.append(f'{name}: 方案备好后必须显示确认并开始写作按钮')
        if state['prepAcceptVisible']:
            failures.append(f'{name}: 方案待确认时不应显示“按推荐”按钮')
        if not state['outputsHidden']:
            failures.append(f'{name}: 确认前不应显示输出物')
    elif state_name == 'active':
        if state['currentSteps'] != ['initial']:
            failures.append(f'{name}: 当前步应为 A5 结构审，实际 {state["currentSteps"]}')
        if '当前：A5 结构审、A6 事实审' not in state['pipelineSummary']:
            failures.append(f'{name}: 当前步摘要不对：{state["pipelineSummary"]!r}')
        if '已完成 4/8' not in state['pipelineSummary']:
            failures.append(f'{name}: 完成数摘要不对：{state["pipelineSummary"]!r}')
        if not state['outputsHidden']:
            failures.append(f'{name}: 进行中不应显示输出物')
    elif state_name == 'done':
        if state['pipelineSummary'] != '全部完成 · 8/8':
            failures.append(f'{name}: 完成态摘要不对：{state["pipelineSummary"]!r}')
        if state['outputLinks'] != 5:
            failures.append(f'{name}: 输出物应为 5 个，实际 {state["outputLinks"]}')
        if any('/api/chat/file?' not in href for href in state['outputHrefs']):
            failures.append(f'{name}: 输出物链接格式不对')
    elif state_name == 'fast':
        if state['pipelineSummary'] != '全部完成 · 5/5':
            failures.append(f'{name}: 快速通道完成态摘要不对：{state["pipelineSummary"]!r}')
        if state['outputLinks'] != 5:
            failures.append(f'{name}: 输出物应为 5 个，实际 {state["outputLinks"]}')
        if any('/api/chat/file?' not in href for href in state['outputHrefs']):
            failures.append(f'{name}: 输出物链接格式不对')
    elif state_name == 'failed':
        if state['pipelineSummary'] != '未通过 · 已完成 8/8':
            failures.append(f'{name}: 未通过态不能显示为全部完成：{state["pipelineSummary"]!r}')
        if state['outputLinks'] != 3:
            failures.append(f'{name}: 未通过输出物应为 3 个，实际 {state["outputLinks"]}')
    if state['msgsHeight'] < 80:
        failures.append(f'{name}: 消息区高度异常 {state["msgsHeight"]}')
    return failures


def _live_prep_check(browser, base: str, out: Path) -> dict[str, Any]:
    """通过真实 send() 路径的 SSE 桩，验证流水线/输出物能随事件出现。"""

    context, page, errors = _new_page(browser, base, 1440, 900, embed=False, state='empty')
    events = [
        {
            'type': 'session',
            'session_id': 'ui-live',
            'conversation': {'id': 'ui-live', 'title': '真实发送路径', 'meta': {}},
            'prep': None,
            'pipeline': _pipeline(
                'prepping',
                {'interview': 'running'},
            ),
        },
        {'type': 'route', 'kind': 'writing'},
        {
            'type': 'role_progress',
            'role': 'interview',
            'label': '需求访谈官',
            'state': 'started',
        },
        {'type': 'text', 'text': '先确认一下：这份通知发给谁？'},
        {
            'type': 'pipeline',
            'pipeline': _pipeline(
                'prepping',
                {'interview': 'waiting'},
            ),
        },
        {
            'type': 'run_end',
            'run_id': '',
            'status': 'completed',
            'reason': '',
            'steps': 1,
            'elapsed_ms': 10,
        },
    ]
    page.route(
        '**/api/chat/session',
        lambda route, request: route.fulfill(
            status=200,
            content_type='application/json',
            body='{"ok":true,"session":{"id":"ui-live"}}',
        ),
    )
    page.route(
        '**/api/chat/stream',
        lambda route, request: route.fulfill(
            status=200,
            content_type='text/event-stream',
            body='\n\n'.join(
                'data: ' + json.dumps(event, ensure_ascii=False) for event in events
            )
            + '\n\n',
        ),
    )
    page.locator('#input').fill('写一份冬季安全生产培训通知')
    page.locator('#sendBtn').click()
    page.wait_for_timeout(1200)
    state = _probe(page)
    failures: list[str] = []
    if state['currentSteps'] != ['interview']:
        failures.append(f'live: 当前步应为 A1 访谈，实际 {state["currentSteps"]}')
    if '等你回答' not in state['pipelineSummary']:
        failures.append(f'live: 摘要应为等你回答，实际 {state["pipelineSummary"]!r}')
    if errors:
        failures.append('live: console/page error: ' + '; '.join(errors[:3]))
    page.screenshot(path=str(out / 'live-prep-1440.png'), full_page=False)
    result = {'name': 'live-prep', 'ok': not failures, 'failures': failures, 'state': state}
    context.close()
    return result


def _live_writing_check(browser, base: str, out: Path) -> dict[str, Any]:
    """通过真实 send() 路径的 SSE 桩，验证完成态流水线和输出物能随事件出现。"""

    context, page, errors = _new_page(browser, base, 1440, 900, embed=False, state='empty')
    initial = _pipeline('writing', {'interview': 'completed', 'plan': 'completed', 'evidence': 'completed'})
    final = _pipeline(
        'completed',
        {role: 'completed' for _stage, role, _label, _short in ROLE_DATA},
        OUTPUTS[:2],
    )
    events = [
        {
            'type': 'session',
            'session_id': 'ui-live-done',
            'conversation': {'id': 'ui-live-done', 'title': '真实发送完成态', 'meta': {}},
            'prep': None,
            'pipeline': initial,
        },
        {'type': 'route', 'kind': 'writing'},
        {
            'type': 'role_progress',
            'role': 'draft',
            'label': '起草',
            'state': 'started',
            'round': 1,
        },
        {
            'type': 'file',
            'path': '/tmp/冬季安全生产培训通知_定稿.docx',
            'name': '冬季安全生产培训通知_定稿.docx',
            'kind': 'docx',
            'artifact_id': 'art-live-docx',
        },
        {
            'type': 'file',
            'path': '/tmp/合规差异核查表.xlsx',
            'name': '合规差异核查表.xlsx',
            'kind': 'xlsx',
            'artifact_id': 'art-live-xlsx',
        },
        {'type': 'text', 'text': '已生成通知定稿。'},
        {'type': 'pipeline', 'pipeline': final},
        {
            'type': 'run_end',
            'run_id': 'ui-live-done',
            'status': 'completed',
            'reason': '',
            'steps': 1,
            'elapsed_ms': 10,
        },
    ]
    page.route(
        '**/api/chat/session',
        lambda route, request: route.fulfill(
            status=200,
            content_type='application/json',
            body='{"ok":true,"session":{"id":"ui-live-done"}}',
        ),
    )
    page.route(
        '**/api/chat/stream',
        lambda route, request: route.fulfill(
            status=200,
            content_type='text/event-stream',
            body='\n\n'.join(
                'data: ' + json.dumps(event, ensure_ascii=False) for event in events
            )
            + '\n\n',
        ),
    )
    page.locator('#input').fill('写一份冬季安全生产培训通知')
    page.locator('#sendBtn').click()
    page.wait_for_timeout(1200)
    state = _probe(page)
    failures: list[str] = []
    if state['pipelineSummary'] != '全部完成 · 8/8':
        failures.append(f'live-writing: 摘要应为全部完成，实际 {state["pipelineSummary"]!r}')
    if state['outputLinks'] != 2:
        failures.append(f'live-writing: 输出物应为 2 个，实际 {state["outputLinks"]}')
    if errors:
        failures.append('live-writing: console/page error: ' + '; '.join(errors[:3]))
    page.screenshot(path=str(out / 'live-writing-1440.png'), full_page=False)
    result = {'name': 'live-writing', 'ok': not failures, 'failures': failures, 'state': state}
    context.close()
    return result


def run(base: str, out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    cases = 0
    with sync_playwright() as playwright:
        executable = next(
            (
                path
                for path in (
                    os.environ.get('KB_CHROMIUM'),
                    '/usr/bin/chromium',
                    '/usr/bin/chromium-browser',
                    '/usr/bin/google-chrome',
                )
                if path and os.path.exists(path)
            ),
            None,
        )
        if not executable:
            raise RuntimeError('找不到 chromium（可用 KB_CHROMIUM 指定路径）')
        browser = playwright.chromium.launch(
            headless=True, executable_path=executable, args=['--no-sandbox']
        )
        try:
            for width, height in PROFILES:
                for mode, embed in (('standalone', False), ('embed', True)):
                    for state_name in ('empty', 'prep', 'confirm', 'active', 'done', 'fast', 'failed'):
                        context, page, errors = _new_page(
                            browser, base, width, height, embed=embed, state=state_name
                        )
                        try:
                            if state_name != 'empty':
                                page.evaluate(
                                    "() => window.openSession('ui-writing-test')"
                                )
                                page.wait_for_timeout(700)
                            state = _probe(page)
                            case_failures = _check_state(state, state_name, mode, width)
                            _open_settings_drawer(page, width, state, case_failures, mode)
                            if errors:
                                case_failures.append(
                                    f'{mode}-{width}-{state_name}: console/page error: '
                                    + '; '.join(errors[:3])
                                )
                            for failure in case_failures:
                                failures.append(failure)
                            cases += 1
                            page.screenshot(
                                path=str(out / f'{state_name}-{mode}-{width}.png'),
                                full_page=False,
                            )
                        except Exception as exc:  # noqa: BLE001
                            failures.append(
                                f'{mode}-{width}-{state_name}: exception: {type(exc).__name__}: {exc}'
                            )
                        finally:
                            context.close()
            live = [
                _live_prep_check(browser, base, out),
                _live_writing_check(browser, base, out),
            ]
            for item in live:
                if not item['ok']:
                    failures.extend(item['failures'])
        finally:
            browser.close()
    result = {
        'url': base,
        'cases': cases + len(live) if 'live' in locals() else cases,
        'failures': failures,
        'pass': not failures,
        'live': live if 'live' in locals() else [],
    }
    (out / 'report.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:18765')
    parser.add_argument('--out', default=str(ROOT / 'docs' / 'evidence' / 'step-22' / 'writing-ui'))
    args = parser.parse_args()
    result = run(args.url.rstrip('/'), Path(args.out))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print('== FAIL:', len(result['failures']), '==')
    return 0 if result['pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
