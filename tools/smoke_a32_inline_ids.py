#!/usr/bin/env python3
"""A-32：设置页里内联 onclick/onchange 的 ID 不能因引号/反斜杠跳出字符串。

用法:
    venv/bin/python tools/smoke_a32_inline_ids.py --before   # 修复前应失败
    venv/bin/python tools/smoke_a32_inline_ids.py
"""
from __future__ import annotations

import argparse
import json
import os
import time

from playwright.sync_api import sync_playwright

BASE = (os.environ.get('KB_WEB_BASE') or 'http://127.0.0.1:8765').rstrip('/')
CHROMIUM = os.environ.get('KB_CHROMIUM') or '/usr/bin/chromium'
CHECKS: list[tuple[str, bool, str]] = []
BAD = "x\\y');window.__a32Injected=1;//"


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, ok, detail))
    print(('  ok   ' if ok else '  FAIL ') + name + (f'  {detail}' if detail else ''))


def wait_for(page, predicate, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        page.wait_for_timeout(100)
        if predicate():
            return True
    return predicate()


def click_and_check(page, selector: str, text: str, label: str) -> None:
    page.evaluate('window.__a32Injected = undefined')
    page.evaluate(
        """([selector, text]) => {
          const nodes = [...document.querySelectorAll(selector)];
          const el = nodes.find(n => (n.textContent || '').trim() === text)
            || nodes.find(n => (n.textContent || '').trim().startsWith(text));
          if (!el) throw new Error('not found: ' + selector + ' / ' + text);
          el.click();
        }""",
        [selector, text],
    )
    page.wait_for_timeout(80)
    check(f'{label} 不执行注入', page.evaluate('window.__a32Injected') is None)


def change_and_check(page, selector: str, value: str, label: str) -> None:
    page.evaluate('window.__a32Injected = undefined')
    page.evaluate(
        """([selector, value]) => {
          const el = document.querySelector(selector);
          if (!el) throw new Error('not found: ' + selector);
          el.value = value;
          el.dispatchEvent(new Event('change', {bubbles: true}));
        }""",
        [selector, value],
    )
    page.wait_for_timeout(80)
    check(f'{label} 不执行注入', page.evaluate('window.__a32Injected') is None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--before', action='store_true', help='修复前运行，预期失败')
    args = ap.parse_args()

    providers = {'providers': [{
        'uuid': BAD, 'name': 'P', 'requester': 'openai', 'base_url': '',
        'api_keys_set': True,
    }]}
    models = {'models': [{
        'uuid': BAD, 'name': 'M', 'provider_uuid': BAD,
        'abilities': ['reasoning'], 'context_length': 1024,
    }], 'default_model_uuid': ''}
    schema = {'meta': {}}
    channels = {
        'channels': [{
            'uuid': BAD, 'name': 'C', 'platform': 'testplatform',
            'platform_label': '测试平台', 'enabled': True, 'status': 'running',
            'runtime': {'running': True, 'reason': ''}, 'allowlist_count': 0,
        }],
        'platforms': [{
            'id': 'testplatform', 'label': '测试平台', 'platform_key': 'testplatform',
            'setup_kind': BAD, 'adapter': 'test', 'channel_name': '',
            'enabled': False, 'config_public': {}, 'config_secrets_set': {},
            'schema': [{'name': 'token', 'label': 'Token', 'type': 'secret', 'secret': True}],
        }],
        'inbound_logs': [], 'legacy_bridge': {}, 'pollers': [], 'inbound_allowlist': {},
    }
    workflow = {
        'roles': [{
            'role': BAD, 'label': '角色A', 'instructions': '',
            'tools': [], 'timeout_seconds': 1800, 'model_uuid': '',
        }],
        'allowed_tools': [], 'models': [], 'tool_labels': {},
        'role_group_labels': {'workflow': '流程'}, 'role_labels': {},
        'prep_roles': [], 'prep_allowed_tools': {}, 'prep_role_labels': {},
        'recent_runs': {}, 'policy': {},
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROMIUM)
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = ctx.new_page()
        for url, payload in (
            ('**/api/product/settings/models/providers', providers),
            ('**/api/product/settings/models/llm', models),
            ('**/api/product/settings/schema', schema),
            ('**/api/product/settings/channels', channels),
            ('**/api/product/settings/workflow', workflow),
        ):
            page.route(url, lambda route, _request, payload=payload: route.fulfill(
                status=200, content_type='application/json', body=json.dumps(payload)))

        page.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=60000)
        ready = wait_for(
            page,
            lambda: page.evaluate("typeof window.KB_AGENT_LOAD === 'function'"),
            15,
        )
        check('设置脚本已加载', ready)
        if not ready:
            browser.close()
            return 1
        page.evaluate(
            """() => {
              window.__a32Injected = undefined;
              window.__a32Calls = [];
              const spy = (name) => (...args) => window.__a32Calls.push([name, ...args]);
              window.agentEditProvider = spy('edit');
              window.agentDeleteProvider = spy('delete');
              window.agentTestModel = spy('testModel');
              window.agentSetDefaultTo = spy('defaultModel');
              window.agentDeleteModel = spy('deleteModel');
              window.agentSetReasoning = spy('reasoning');
              window.agentToggleChannel = spy('toggleChannel');
              window.agentStartSetup = spy('startSetup');
              window.saveAgentRole = spy('saveRole');
            }"""
        )

        page.evaluate("window.KB_AGENT_LOAD('agent_model')")
        model_ready = wait_for(
            page,
            lambda: (page.locator('#agentProviders .agent-line').count() > 0
                     and page.locator('#agentModels .agent-line').count() > 0),
            8,
        )
        check('Provider/模型列表渲染完成', model_ready)
        if model_ready:
            click_and_check(page, '#agentProviders button', '编辑', 'Provider 编辑')
            click_and_check(page, '#agentProviders button', '删除', 'Provider 删除')
            click_and_check(page, '#agentModels button', '测试', '模型测试')
            click_and_check(page, '#agentModels button', '设为默认', '设为默认模型')
            click_and_check(page, '#agentModels button', '删除', '模型删除')
            change_and_check(page, '#agentModels select', 'high', '思考档位切换')

        page.evaluate("window.KB_AGENT_LOAD('agent_channels')")
        channel_ready = wait_for(
            page,
            lambda: (page.locator('#agentChannels .agent-line').count() > 0
                     and page.locator('#agentChannelForm button').count() > 0),
            8,
        )
        check('渠道/授权表单渲染完成', channel_ready)
        if channel_ready:
            click_and_check(page, '#agentChannels button', '停用', '渠道停用')
            click_and_check(page, '#agentChannelForm button', '开始授权', '平台授权')

        page.evaluate("window.KB_AGENT_LOAD('agent_flow')")
        flow_ready = wait_for(
            page,
            lambda: page.locator('#agentFlowRoles .agent-role').count() > 0,
            8,
        )
        check('写作角色渲染完成', flow_ready)
        if flow_ready:
            click_and_check(page, '#agentFlowRoles .agent-role button', '保存', '角色保存')

        calls = page.evaluate('window.__a32Calls')
        check('编辑回调收到完整 ID', ['edit', BAD] in calls, str(calls))
        check('删除回调收到完整 ID', ['delete', BAD] in calls, str(calls))
        check('模型测试收到完整 ID', ['testModel', BAD] in calls, str(calls))
        check('模型默认收到完整 ID', ['defaultModel', BAD] in calls, str(calls))
        check('模型删除收到完整 ID', ['deleteModel', BAD] in calls, str(calls))
        check('思考档位收到完整 ID 和值', ['reasoning', BAD, 'high'] in calls, str(calls))
        check('渠道切换收到完整 ID', ['toggleChannel', BAD, False] in calls, str(calls))
        check('平台授权收到完整 setupKind', ['startSetup', BAD] in calls, str(calls))
        check('角色保存收到完整 role/group', ['saveRole', BAD, 'workflow'] in calls, str(calls))

        ctx.close()
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f'{"FAIL: %d" % len(failed) if failed else "PASS"}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
