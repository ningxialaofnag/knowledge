#!/usr/bin/env python3
"""智能写作输入条巡检：模型选择移入输入条、素材后技能选择、发送携带技能。

覆盖独立页和嵌入页的 1440/1024/768/390/320 视口；发送请求被拦截为测试桩，
不调用真实模型，也不写生产会话。需要 playwright（rag-stack/venv/bin/python）。
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except Exception as exc:  # noqa: BLE001
    print('缺少 playwright：请用带 playwright 的 Python 运行（如 rag-stack/venv/bin/python）')
    raise SystemExit(2) from exc

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / 'docs' / 'shots' / 'ui-writing-composer'

STATE_JS = """() => {
  const q = s => document.querySelector(s);
  const r = e => { const b = e.getBoundingClientRect();
    return {left: Math.round(b.left), top: Math.round(b.top), right: Math.round(b.right),
            bottom: Math.round(b.bottom), width: Math.round(b.width), height: Math.round(b.height)}; };
  const bar = q('.bar'), mat = q('#matBtn'), skill = q('#skillBtn');
  const model = q('#modelBar'), send = q('#sendBtn'), select = q('#modelSelect');
  const inBar = e => !!bar && !!e && bar.contains(e);
  return {
    bar: bar ? r(bar) : null,
    model: model ? r(model) : null,
    send: send ? r(send) : null,
    mat: mat ? r(mat) : null,
    skill: skill ? r(skill) : null,
    modelInBar: inBar(model),
    skillInBar: inBar(skill),
    modelBeforeSend: !!(model && send && model.compareDocumentPosition(send)
      & Node.DOCUMENT_POSITION_FOLLOWING),
    skillAfterMat: !!(mat && skill && mat.compareDocumentPosition(skill)
      & Node.DOCUMENT_POSITION_FOLLOWING),
    modelVisible: !!select && select.getClientRects().length > 0,
    skillVisible: !!skill && skill.getClientRects().length > 0,
    selectDisabled: !!select && select.disabled,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
  };
}"""

FOCUS_STATE_JS = """async () => {
  const input = document.querySelector('#input');
  const box = document.querySelector('#box');
  if (!input || !box) return {ok: false, reason: 'missing #input/#box'};
  input.blur();
  await new Promise(resolve => setTimeout(resolve, 200));
  const before = getComputedStyle(box).boxShadow;
  input.focus();
  await new Promise(resolve => setTimeout(resolve, 220));
  const after = getComputedStyle(box).boxShadow;
  const style = getComputedStyle(input);
  return {
    ok: true,
    focused: document.activeElement === input,
    inputOutlineStyle: style.outlineStyle,
    inputOutlineWidth: style.outlineWidth,
    inputOutlineOffset: style.outlineOffset,
    boxShadowBefore: before,
    boxShadowAfter: after,
    boxFocusRing: after !== before && after !== 'none',
  };
}"""


def _chromium(playwright):
    candidates = [os.environ.get('KB_CHROMIUM'), '/usr/bin/chromium',
                  '/usr/bin/chromium-browser', '/usr/bin/google-chrome']
    executable = next((p for p in candidates if p and os.path.exists(p)), None)
    if not executable:
        raise RuntimeError('找不到 chromium（可用 KB_CHROMIUM 指定路径）')
    return playwright.chromium.launch(headless=True, executable_path=executable, args=['--no-sandbox'])


def _case(browser, base: str, width: int, embed: bool, out: Path,
          stale_css: bool = False) -> dict:
    height = 900 if width >= 1024 else (1024 if width >= 768 else 844)
    mode = 'embed' if embed else 'standalone'
    path = '/writing?embed=1' if embed else '/writing'
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1)
    page = context.new_page()
    errors: list[str] = []
    sent: list[dict] = []
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda exc: errors.append(str(exc)))

    def session_stub(route, request):
        route.fulfill(status=200, content_type='application/json',
                      body='{"ok":true,"session":{"id":"ui-composer-test"}}')

    def stream_stub(route, request):
        try:
            sent.append(request.post_data_json or {})
        finally:
            events = [
                {'type': 'session', 'session_id': 'ui-composer-test', 'conversation': {}},
                {'type': 'route', 'kind': 'chat'},
                {'type': 'text', 'text': '测试回执'},
                {'type': 'run_end', 'run_id': 'ui-composer', 'status': 'completed',
                 'steps': 0, 'elapsed_ms': 1},
            ]
            body = '\n\n'.join('data: ' + json.dumps(e, ensure_ascii=False) for e in events) + '\n\n'
            route.fulfill(status=200, content_type='text/event-stream', body=body)

    page.route('**/api/chat/session', session_stub)
    page.route('**/api/chat/stream', stream_stub)
    if stale_css:
        # 模拟 WebKit 仍拿着旧站 2087 字节 a11y.css 的缓存：外部 CSS 给旧规则，
        # 页面内联的透明焦点兜底必须仍然压住它（WKWebView 实测曾踩到缓存）。
        old_path = ROOT.parent / 'static' / 'ui-v2' / 'a11y.css'
        old_body = old_path.read_text(encoding='utf-8') if old_path.is_file() else ''
        page.route(
            '**/static/ui-v2/a11y.css*',
            lambda route: route.fulfill(status=200, content_type='text/css', body=old_body),
        )
    name = f'{mode}-{width}' + ('-stale-a11y' if stale_css else '')
    result = {'name': name, 'staleCss': stale_css, 'ok': False,
              'failures': [], 'errors': errors}
    try:
        page.goto(base + path, wait_until='domcontentloaded', timeout=45000)
        page.wait_for_timeout(800)
        before = page.evaluate(STATE_JS)
        result['initial'] = before
        focus = page.evaluate(FOCUS_STATE_JS)
        result['focus'] = focus
        if not focus.get('ok'):
            result['failures'].append('无法验证输入框焦点样式：' + str(focus.get('reason')))
        else:
            if not focus.get('focused'):
                result['failures'].append('输入框没有获得焦点')
            if focus.get('inputOutlineStyle') != 'none' and focus.get('inputOutlineWidth') != '0px':
                result['failures'].append(
                    '输入框聚焦仍画了内层方框：outline=%s/%s offset=%s'
                    % (focus.get('inputOutlineStyle'), focus.get('inputOutlineWidth'),
                       focus.get('inputOutlineOffset'))
                )
            if not focus.get('boxFocusRing'):
                result['failures'].append('圆角输入卡聚焦时没有可见的焦点环')
        for cond, label in [
            (before['modelInBar'], '模型选择不在输入条内'),
            (before['skillInBar'], '技能按钮不在输入条内'),
            (before['modelBeforeSend'], '模型选择不在发送按钮之前'),
            (before['skillAfterMat'], '技能按钮不在素材按钮之后'),
            (before['modelVisible'], '模型选择不可见'),
            (before['skillVisible'], '技能按钮不可见'),
            (before['overflow'] <= 1.5, '输入条导致横向溢出'),
        ]:
            if not cond:
                result['failures'].append(label)
        if width > 900 and before['model'] and before['send']:
            if not before['model']['right'] <= before['send']['left'] + 1:
                result['failures'].append('桌面端模型控件没有排在发送按钮左侧')
        if width == 1440 and embed:
            page.locator('#input').focus()
            page.wait_for_timeout(120)
            page.screenshot(path=str(out / 'composer-1440.png'), full_page=False)
        page.locator('#skillBtn').click()
        page.wait_for_timeout(300)
        try:
            page.wait_for_function(
                "document.querySelectorAll('#skList .sk-row[data-mode]').length >= 2",
                timeout=5000,
            )
            page.locator('#skList .sk-row[data-mode="manual"]').click()
            page.wait_for_timeout(150)
            page.wait_for_function(
                "document.querySelectorAll('#skList .sk-row[data-pick]').length >= 2",
                timeout=5000,
            )
        except Exception:  # noqa: BLE001 - 由下面的数量断言给出明确失败原因
            pass
        options = page.locator('#skList .sk-row[data-pick]')
        count = options.count()
        result['skillOptions'] = count
        if count < 2:
            result['failures'].append('技能列表没有可用技能')
        chosen = None
        if count >= 2:
            chosen_el = options.nth(1)
            chosen = chosen_el.get_attribute('data-pick')
            chosen_el.click()
            page.wait_for_timeout(150)
            page.locator('#skApply').click()
            page.wait_for_timeout(250)
            chip = page.locator('#skillBar .sk-cur')
            if not chip.is_visible():
                result['failures'].append('选择技能后未显示技能提示')
            else:
                result['chip'] = chip.inner_text().strip()
        else:
            page.locator('#skillPanel .sk-x').click()
        if width == 1440 and embed:
            page.screenshot(path=str(out / 'composer-1440-selected.png'), full_page=False)
        page.locator('#input').fill('帮我整理一下这段内容')
        page.locator('#sendBtn').click()
        for _ in range(60):
            if sent:
                break
            page.wait_for_timeout(100)
        if not sent:
            result['failures'].append('未捕获到发送请求')
        else:
            payload = sent[-1]
            result['sentSkill'] = payload.get('skill')
            result['sentSkills'] = payload.get('skills')
            sent_skills = payload.get('skills') or []
            if chosen and chosen not in sent_skills:
                result['failures'].append('发送请求没有携带所选 skills')
            if payload.get('skill') and payload.get('skill') not in sent_skills:
                result['failures'].append('发送请求 skill 不在 skills 列表中')
        if width == 390 and embed:
            page.screenshot(path=str(out / 'composer-390.png'), full_page=False)
        if errors:
            result['failures'].append('console/page error: ' + '; '.join(errors[:3]))
        result['ok'] = not result['failures']
    except Exception as exc:  # noqa: BLE001
        result['failures'].append('exception: %r' % (exc,))
    finally:
        context.close()
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description='智能写作输入条巡检')
    ap.add_argument('--url', default='http://127.0.0.1:18765')
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--widths', default='1440,1024,768,390,320')
    args = ap.parse_args()
    base = args.url.rstrip('/')
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    widths = [int(x) for x in args.widths.split(',') if x.strip()]
    cases = []
    with sync_playwright() as playwright:
        browser = _chromium(playwright)
        try:
            for width in widths:
                for embed in (True, False):
                    cases.append(_case(browser, base, width, embed, out))
            if 1440 in widths:
                cases.append(_case(browser, base, 1440, True, out, stale_css=True))
        finally:
            browser.close()
    failures = [f for c in cases for f in c['failures']]
    result = {
        'url': base,
        'passed': sum(1 for c in cases if c['ok']),
        'failed': sum(1 for c in cases if not c['ok']),
        'cases': cases,
        'failures': failures,
    }
    (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    for case in cases:
        print(('PASS' if case['ok'] else 'FAIL'), case['name'],
              '|', '; '.join(case['failures']) if case['failures'] else 'ok')
    print('RESULT', 'PASS' if not failures else 'FAIL', f"({result['passed']}/{len(cases)})")
    return 0 if not failures else 1


if __name__ == '__main__':
    raise SystemExit(main())
